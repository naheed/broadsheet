"""Local user personalization profile loader (keeps personal preferences outside the repo)."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .schema import DEFAULT_PUBLICATION, DEFAULT_READER_LENS, DEFAULT_SUBTITLE

DEFAULT_PROFILE_PATHS = (
    Path(".broadsheet.json"),
    Path.home() / ".config" / "broadsheet" / "profile.json",
)

# Catch-up windows. Up to 14 days away is a normal issue, up to 60 covers the whole gap but
# keeps only what lasted, and beyond that the reader gets the current state plus the latest week.
NORMAL_GAP_DAYS = 14
LONG_GAP_DAYS = 60
RESTART_DAYS = 7

DEFAULT_PROFILE: dict[str, Any] = {
    "publication": DEFAULT_PUBLICATION,
    "subtitle": DEFAULT_SUBTITLE,
    "reader_lens": DEFAULT_READER_LENS,
    "theme": "editorial",
    "gmail_query": "(newsletter OR Substack OR digest) -category:promotions",
    "digested_label": "",
    "priority_sources": [],
    "rss_feeds": [],
    "gemini_share_url": "",
    "issue_count": 5,
    "story_history": True,
    "last_seen_at": "",
}


def validate_priority_sources(sources: list[str] | tuple[str, ...] | None) -> list[str]:
    """Normalize publication names and reject raw email addresses or angle-bracket headers."""
    if not sources:
        return []
    cleaned: list[str] = []
    seen_lower: set[str] = set()
    for raw in sources:
        name = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not name:
            continue
        if "@" in name or "<" in name or ">" in name:
            raise ValueError(
                f"Priority source '{name}' looks like an email address. "
                "Store publication names only (never email addresses or raw sender headers)."
            )
        if len(name) > 100:
            name = name[:100].strip()
        key = name.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            cleaned.append(name)
    return cleaned


def resolve_profile_path(explicit_path: str | None = None) -> Path | None:
    """Return the first existing profile JSON path (explicit > env > local > ~/.config)."""
    if explicit_path:
        p = Path(explicit_path).expanduser()
        return p if p.exists() else None

    env_path = os.environ.get("BROADSHEET_PROFILE")
    if env_path:
        p = Path(env_path).expanduser()
        if p.exists():
            return p

    for candidate in DEFAULT_PROFILE_PATHS:
        if candidate.exists():
            return candidate
    return None


def profile_exists(explicit_path: str | None = None) -> bool:
    """Return True when a local Broadsheet profile file exists on disk."""
    return resolve_profile_path(explicit_path) is not None


def load_profile(explicit_path: str | None = None) -> dict[str, Any]:
    """Load personalization preferences merged over safe generic defaults."""
    merged = dict(DEFAULT_PROFILE)
    path = resolve_profile_path(explicit_path)
    if path is None:
        return merged

    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is not None:
                merged[k] = v
    return merged


def write_profile_template(
    target_path: Path,
    overrides: dict[str, Any] | None = None,
    *,
    merge: bool = True,
) -> Path:
    """Write a clean personalization profile JSON file (merging existing fields by default)."""
    target_path = target_path.expanduser()
    data = dict(DEFAULT_PROFILE)
    if merge and target_path.exists():
        raw = json.loads(target_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"{target_path} is not a Broadsheet profile, so it was left unchanged.")
        data.update({k: v for k, v in raw.items() if v is not None})
    elif target_path.exists():
        # Resetting other preferences must not quietly turn story history back on.
        try:
            old = json.loads(target_path.read_text(encoding="utf-8"))
        except ValueError:
            old = None
        if isinstance(old, dict) and old.get("story_history") is False:
            data["story_history"] = False
    if overrides:
        for k, v in overrides.items():
            if v is None:
                continue
            if k == "priority_sources":
                data[k] = validate_priority_sources(list(v))
            else:
                data[k] = v
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target_path


def _parse_iso_utc(raw: str | None) -> dt.datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def compute_catchup_window(
    profile: dict[str, Any],
    *,
    memory_last_seen: str = "",
    now: dt.datetime | None = None,
    min_hours: int = 24,
    first_run_hours: int = 48,
    max_days: int = NORMAL_GAP_DAYS,
) -> dict[str, Any]:
    """Compute a guilt-free catch-up window since the reader's last check-in.

    `issue_style` tells the writer what kind of issue fits the gap: "first-issue", "catch-up",
    "what-still-matters" (15 to 60 days) or "where-things-stand" (longer). When the window is
    shorter than the gap, `window_label` says so.
    """
    now_utc = (now or dt.datetime.now(dt.timezone.utc))
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=dt.timezone.utc)
    else:
        now_utc = now_utc.astimezone(dt.timezone.utc)

    candidates = [
        d for d in (_parse_iso_utc(memory_last_seen), _parse_iso_utc(str(profile.get("last_seen_at") or "")))
        if d is not None
    ]
    latest = max(candidates) if candidates else None

    if latest is None:
        since_hours = max(min_hours, first_run_hours)
        days = max(1, math.ceil(since_hours / 24))
        days_away = 0
        issue_style = "first-issue"
        is_first_run = True
        window_label = f"last {days} days"
        last_seen_iso = ""
    else:
        elapsed_hours = max(0.0, (now_utc - latest).total_seconds() / 3600.0)
        days_away = math.ceil(elapsed_hours / 24)
        if days_away > LONG_GAP_DAYS:
            issue_style = "where-things-stand"
            since_hours = RESTART_DAYS * 24
        else:
            issue_style = "catch-up" if days_away <= max_days else "what-still-matters"
            since_hours = int(math.ceil(max(float(min_hours), elapsed_hours)))
        days = max(1, math.ceil(since_hours / 24))
        is_first_run = False
        if issue_style == "where-things-stand":
            window_label = f"last {days} days, after {days_away} days away"
        elif days == 1:
            window_label = "last 24 hours"
        else:
            window_label = f"since last check-in ({days} days)"
        last_seen_iso = latest.isoformat().replace("+00:00", "Z")

    base_query = str(profile.get("gmail_query") or DEFAULT_PROFILE["gmail_query"]).strip()
    if re.search(r"\bafter:\S+", base_query):
        gmail_query = base_query
    else:
        stripped = re.sub(r"\bnewer_than:\S+\s*", "", base_query).strip()
        gmail_query = f"newer_than:{days}d {stripped}".strip() if stripped else f"newer_than:{days}d"

    return {
        "last_seen_at": last_seen_iso,
        "now": now_utc.isoformat().replace("+00:00", "Z"),
        "since_hours": since_hours,
        "days": days,
        "days_away": days_away,
        "issue_style": issue_style,
        "is_first_run": is_first_run,
        "window_label": window_label,
        "gmail_query": gmail_query,
    }


def update_last_seen(
    profile_path: Path | None = None,
    *,
    timestamp_iso: str | None = None,
) -> tuple[Path | None, str]:
    """Update `last_seen_at` in an existing/explicit profile without clobbering other fields."""
    ts_dt = _parse_iso_utc(timestamp_iso) if timestamp_iso else dt.datetime.now(dt.timezone.utc)
    if ts_dt is None:
        ts_dt = dt.datetime.now(dt.timezone.utc)
    ts_str = ts_dt.isoformat().replace("+00:00", "Z")

    target: Path | None
    if profile_path is not None:
        target = Path(profile_path).expanduser()
    else:
        target = resolve_profile_path()
    if target is None:
        return None, ts_str

    current = dict(DEFAULT_PROFILE)
    if target.exists():
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            current.update(raw)
    current["last_seen_at"] = ts_str
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target, ts_str


def drop_profile_page_feeds(updates: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Leave out Substack profile pages, which have no feed, and say what to add instead."""
    out = dict(updates)
    warnings: list[str] = []
    for field in ("rss_feeds", "add_rss_feeds"):
        feeds = out.get(field)
        if not isinstance(feeds, list):
            continue
        kept = []
        for feed in feeds:
            parts = urlsplit(str(feed).strip())
            if (parts.hostname or "").lower().removeprefix("www.") == "substack.com" and parts.path.startswith("/@"):
                warnings.append(
                    f"Not saved: {str(feed)[:200]} is a profile page with no feed. "
                    "Open the publication from that page, and add its address with /feed at the end."
                )
            else:
                kept.append(feed)
        out[field] = kept
    return out, warnings
