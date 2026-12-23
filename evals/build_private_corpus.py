#!/usr/bin/env python3
"""Build a local, PII-scrubbed private eval corpus from Gmail newsletter labels.

NEVER commit generated files (``evals/private_corpus/`` is gitignored).
All labels are supplied via CLI flags — no personal labels are hardcoded here.

Examples:
  python3 evals/build_private_corpus.py --labels "label:Newsletters" --days 60 --dry-run
  python3 evals/build_private_corpus.py --labels "label:My-AI,label:My-Strategy" --days 60 --max-per-label 60
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "evals" / "private_corpus"

MSG_BLOCK_RE = re.compile(r"(?m)^---\s*Message\s+\d+\s*---\s*$")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
VIEW_IMAGE_RE = re.compile(r"(?im)^View image:\s*\([^)]+\).*$")
CAPTION_EMPTY_RE = re.compile(r"(?im)^Caption:\s*$")
UNSUB_LINE_RE = re.compile(
    r"(?im)^.*(unsubscribe|manage\s+(?:your\s+)?(?:preferences|subscription)|"
    r"update\s+(?:your\s+)?email\s+preferences|view\s+(?:this\s+)?(?:email\s+)?in\s+(?:your\s+)?browser|"
    r"email\s+sent\s+to|forwarded\s+this\s+email|privacy\s+policy\s*\||opt[- ]out).*$"
)
MAILTO_RE = re.compile(r"mailto:[^\s)\]>]+", re.I)
URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
TRACKING_URL_SUBSTR = ("unsubscribe", "open.gif", "pixel", "track.", "tracking.", "email-prefs", "list-manage")

PAYWALL_RE = re.compile(r"(🔒|subscribe\s+to\s+(?:continue|read)|paid\s+subscribers\s+only|unlock\s+this\s+article|members[- ]only)", re.I)
PROMO_RE = re.compile(r"(sponsored\s+by|advertise\s+(?:to|with)|webinar|register\s+for|watch:\s|referral\s+program|limited[- ]time\s+offer)", re.I)
HOUSEKEEPING_RE = re.compile(r"(thank\s+you\s+for\s+an\s+unforgettable\s+year|year\s+in\s+review|holiday\s+schedule|subscription\s+update|housekeeping)", re.I)
GUILT_RE = re.compile(r"(you\s+missed|don'?t\s+miss|must[- ]read|falling\s+behind)", re.I)


def _extract_publisher(raw_from: str) -> str:
    """Keep only the publisher display name; drop email addresses and aliases."""
    name, addr = email.utils.parseaddr(raw_from.strip())
    cleaned = name.strip().strip('"').strip("'")
    if cleaned:
        cleaned = re.sub(r"\s*<[^>]+>", "", cleaned).strip()
        return cleaned[:80]
    if "@" in addr:
        domain = addr.split("@", 1)[1].split(".", 1)[0]
        return domain.replace("-", " ").title()[:40]
    return "Unknown Publisher"


def _parse_date_iso(raw_date: str) -> str:
    try:
        parsed = email.utils.parsedate_to_datetime(raw_date.strip())
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).isoformat()
    except (TypeError, ValueError):
        return ""


def _scrub_text(text: str, *, max_chars: int = 4500) -> str:
    s = VIEW_IMAGE_RE.sub("", text)
    s = CAPTION_EMPTY_RE.sub("", s)
    s = UNSUB_LINE_RE.sub("", s)
    s = MAILTO_RE.sub("[redacted-mailto]", s)
    s = EMAIL_RE.sub("[redacted-email]", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    if len(s) > max_chars:
        cut = s[:max_chars].rsplit(" ", 1)[0]
        # Avoid leaving a broken mid-URL fragment when truncating
        cut = re.sub(r"\s*\(?https?://\S*$", "", cut)
        s = cut.rstrip() + " [truncated]"
    return s


def _extract_clean_links(text: str, limit: int = 12) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in URL_RE.findall(text):
        u = raw.rstrip(".,;:!?\"')")
        ul = u.lower()
        if any(tok in ul for tok in TRACKING_URL_SUBSTR):
            continue
        if u not in seen:
            seen.add(u)
            out.append(u)
            if len(out) >= limit:
                break
    return out


def parse_gmail_read_output(raw_output: str, *, bucket: str) -> list[dict[str, Any]]:
    """Parse `gmail readonly read` plain-text output into scrubbed message dicts."""
    chunks = MSG_BLOCK_RE.split(raw_output)
    items: list[dict[str, Any]] = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk or "\n---\n" not in chunk:
            continue
        header_part, body_part = chunk.split("\n---\n", 1)
        headers: dict[str, str] = {}
        for line in header_part.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        publisher = _extract_publisher(headers.get("from", ""))
        subject = _scrub_text(headers.get("subject", ""), max_chars=240)
        date_iso = _parse_date_iso(headers.get("date", ""))
        body = _scrub_text(body_part, max_chars=4500)
        links = _extract_clean_links(body)

        combined = f"{subject}\n{body}"
        flags = {
            "is_paywalled": bool(PAYWALL_RE.search(combined)),
            "is_promo": bool(PROMO_RE.search(subject) or (len(body) < 1200 and PROMO_RE.search(body))),
            "is_housekeeping": bool(HOUSEKEEPING_RE.search(subject)),
            "has_guilt_subject": bool(GUILT_RE.search(subject)),
        }

        items.append(
            {
                "id": f"{bucket}-{len(items) + 1:03d}",
                "bucket": bucket,
                "source": publisher,
                "title": subject,
                "date_iso": date_iso,
                "body": body,
                "links": links,
                "flags": flags,
            }
        )
    return items


def _fetch_label(label: str, *, days: int, max_msgs: int) -> list[dict[str, Any]]:
    query = f"{label} newer_than:{days}d"
    cmd = ["gmail", "readonly", "read", query, "--max", str(max_msgs)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"gmail read failed for '{query}': {proc.stderr.strip()}")
    bucket_name = re.sub(r"[^a-z0-9]+", "_", label.lower().replace("label:", "")).strip("_") or "bucket"
    return parse_gmail_read_output(proc.stdout, bucket=bucket_name)


def _find_overlap_pairs(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect simple cross-item topic overlaps (shared non-trivial title tokens within 3 days)."""
    stop = {"the", "and", "for", "with", "that", "this", "from", "into", "your", "what", "how", "why", "are", "was", "new", "just", "will", "not", "can"}
    pairs: list[dict[str, Any]] = []

    def _toks(t: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9]{4,}", t.lower()) if w not in stop}

    for i in range(len(items)):
        ti = _toks(items[i]["title"])
        if len(ti) < 2:
            continue
        for j in range(i + 1, len(items)):
            if items[i]["source"] == items[j]["source"]:
                continue
            tj = _toks(items[j]["title"])
            shared = sorted(ti & tj)
            if len(shared) >= 2:
                pairs.append(
                    {
                        "a_id": items[i]["id"],
                        "b_id": items[j]["id"],
                        "a_source": items[i]["source"],
                        "b_source": items[j]["source"],
                        "shared_tokens": shared[:5],
                    }
                )
    return pairs[:25]


def _slice_by_days(items: list[dict[str, Any]], *, days: int, now: dt.datetime) -> list[dict[str, Any]]:
    cutoff = now - dt.timedelta(days=days)
    out = []
    for it in items:
        d = it.get("date_iso", "")
        if not d:
            continue
        try:
            parsed = dt.datetime.fromisoformat(d.replace("Z", "+00:00"))
        except ValueError:
            continue
        if parsed >= cutoff:
            out.append(it)
    return out


def _write_pack(path: Path, pack_id: str, description: str, items: list[dict[str, Any]]) -> None:
    payload = {
        "pack_id": pack_id,
        "description": description,
        "item_count": len(items),
        "primary_items": items,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build local PII-scrubbed private newsletter corpus from Gmail.")
    parser.add_argument("--labels", default="label:Newsletters", help="Comma-separated Gmail label queries.")
    parser.add_argument("--days", type=int, default=60, help="Lookback window in days (default: 60).")
    parser.add_argument("--max-per-label", type=int, default=60, help="Max messages per label (default: 60).")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory (must stay gitignored).")
    parser.add_argument("--dry-run", action="store_true", help="Print summary stats without writing files.")
    args = parser.parse_args(argv)

    labels = [x.strip() for x in args.labels.split(",") if x.strip()]
    all_items: list[dict[str, Any]] = []
    bucket_counts: dict[str, int] = {}

    for lbl in labels:
        fetched = _fetch_label(lbl, days=args.days, max_msgs=args.max_per_label)
        bucket_counts[lbl] = len(fetched)
        all_items.extend(fetched)

    # Sort newest first
    all_items.sort(key=lambda x: x.get("date_iso", ""), reverse=True)
    pub_counts = Counter(x["source"] for x in all_items)
    flag_counts = {
        k: sum(1 for x in all_items if x["flags"].get(k))
        for k in ("is_paywalled", "is_promo", "is_housekeeping", "has_guilt_subject")
    }
    overlaps = _find_overlap_pairs(all_items)

    dates = [x["date_iso"] for x in all_items if x.get("date_iso")]
    summary = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "lookback_days": args.days,
        "total_messages": len(all_items),
        "date_range": {"oldest": min(dates) if dates else "", "newest": max(dates) if dates else ""},
        "bucket_counts": bucket_counts,
        "top_publishers": pub_counts.most_common(12),
        "flag_counts": flag_counts,
        "overlap_candidates": len(overlaps),
    }

    print(json.dumps(summary, indent=2))
    if args.dry_run:
        return 0

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    if dates:
        try:
            now = dt.datetime.fromisoformat(max(dates).replace("Z", "+00:00"))
        except ValueError:
            pass

    slices = {
        "pack_24h.json": ("private-24h", "Most recent 48h slice (Morning Brief / daily).", _slice_by_days(all_items, days=2, now=now)),
        "pack_4d.json": ("private-4d", "4-day backlog slice (Monday catch-up).", _slice_by_days(all_items, days=4, now=now)),
        "pack_14d.json": ("private-14d", "14-day clamp heavy backlog slice.", _slice_by_days(all_items, days=14, now=now)),
        "pack_60d_all.json": ("private-60d-all", f"Full {args.days}-day sanitized archive across configured labels.", all_items),
        "pack_cross_bucket.json": ("private-cross-bucket", "Cross-bucket overlap slice for multi-domain dedupe.", _slice_by_days(all_items, days=14, now=now)),
    }
    for fname, (pid, desc, slice_items) in slices.items():
        _write_pack(out_dir / fname, pid, desc, slice_items)

    manifest = {**summary, "overlaps": overlaps, "packs": {k: len(v[2]) for k, v in slices.items()}}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote PII-scrubbed private corpus ({len(all_items)} messages) -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
