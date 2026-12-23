"""Local-only reading memory, saved dispatches, and living Story Arcs (~/.config/broadsheet/memory.json).

Strict privacy invariant: stores only canonical URL hashes, compact plain-text dispatch
summaries, verified stat cards, canonical http(s) source links, and Story Arc milestones.
Never stores email bodies, raw inbox metadata, OAuth tokens, or API keys.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html as html_lib
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from .sanitize import is_safe_http_url
from .urls import publisher_from_url, unwrap_url

MEMORY_SCHEMA_VERSION = "1.0"
DEFAULT_MEMORY_PATH = Path.home() / ".config" / "broadsheet" / "memory.json"

MAX_SEEN_URLS = 500
MAX_SAVED_DISPATCHES = 300
MAX_STORY_ARCS = 100
MAX_MILESTONES_PER_ARC = 25


def _empty_memory() -> dict[str, Any]:
    return {
        "schema_version": MEMORY_SCHEMA_VERSION,
        "last_seen_at": "",
        "seen_urls": [],
        "saved_dispatches": [],
        "story_arcs": [],
    }


def resolve_memory_path(explicit_path: str | Path | None = None) -> Path:
    """Resolve memory JSON path (explicit > BROADSHEET_MEMORY env > ~/.config/broadsheet/memory.json)."""
    if explicit_path:
        return Path(explicit_path).expanduser()
    env_path = os.environ.get("BROADSHEET_MEMORY")
    if env_path:
        return Path(env_path).expanduser()
    return DEFAULT_MEMORY_PATH


def _utc_now_iso(timestamp_iso: str | None = None) -> str:
    if timestamp_iso:
        try:
            parsed = dt.datetime.fromisoformat(timestamp_iso.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return parsed.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError:
            pass
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(raw))
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _norm_text(raw: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _strip_html(raw).lower()).strip()


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:64] or f"arc-{uuid.uuid4().hex[:8]}"


def _clean_source(raw: dict[str, Any]) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    url = unwrap_url(str(raw.get("url") or ""))
    if not is_safe_http_url(url):
        return None
    label = _strip_html(str(raw.get("label") or ""))[:140]
    domain = _strip_html(str(raw.get("domain") or "")) or publisher_from_url(url)
    role = _strip_html(str(raw.get("role") or ""))[:24]
    return {
        "label": label or domain,
        "url": url,
        "domain": domain,
        "role": role,
    }


def _clean_sources(entries: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in entries or []:
        cleaned = _clean_source(item)
        if cleaned and cleaned["url"] not in seen:
            seen.add(cleaned["url"])
            out.append(cleaned)
    return out


def canonical_url_hash(url: str) -> str:
    """Return a 16-hex SHA-256 hash of a canonicalized public URL (empty string if unsafe)."""
    cleaned = unwrap_url(str(url or ""))
    if not is_safe_http_url(cleaned):
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def load_memory(path: str | Path | None = None) -> dict[str, Any]:
    """Load local reading memory merged over a clean empty schema."""
    target = resolve_memory_path(path)
    if not target.exists():
        return _empty_memory()
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return _empty_memory()
    mem = _empty_memory()
    mem["last_seen_at"] = str(raw.get("last_seen_at") or "")
    if isinstance(raw.get("seen_urls"), list):
        mem["seen_urls"] = [e for e in raw["seen_urls"] if isinstance(e, dict) and e.get("url_hash")]
    if isinstance(raw.get("saved_dispatches"), list):
        mem["saved_dispatches"] = [e for e in raw["saved_dispatches"] if isinstance(e, dict)]
    if isinstance(raw.get("story_arcs"), list):
        mem["story_arcs"] = [e for e in raw["story_arcs"] if isinstance(e, dict) and e.get("title")]
    return mem


def save_memory(data: dict[str, Any], path: str | Path | None = None) -> Path:
    """Persist bounded local reading memory JSON."""
    target = resolve_memory_path(path)
    mem = _empty_memory()
    mem["last_seen_at"] = str(data.get("last_seen_at") or "")
    mem["seen_urls"] = list(data.get("seen_urls") or [])[-MAX_SEEN_URLS:]
    mem["saved_dispatches"] = list(data.get("saved_dispatches") or [])[-MAX_SAVED_DISPATCHES:]
    arcs = list(data.get("story_arcs") or [])[-MAX_STORY_ARCS:]
    for arc in arcs:
        if isinstance(arc.get("milestones"), list):
            arc["milestones"] = arc["milestones"][-MAX_MILESTONES_PER_ARC:]
    mem["story_arcs"] = arcs

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(mem, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def clear_memory(path: str | Path | None = None) -> bool:
    """Delete local memory.json cleanly if it exists."""
    target = resolve_memory_path(path)
    if target.exists():
        target.unlink()
        return True
    return False


def filter_unseen_urls(
    urls: list[str],
    *,
    memory_path: str | Path | None = None,
) -> dict[str, list[str]]:
    """Split input URLs into unseen vs already-seen based on canonical URL hashes."""
    mem = load_memory(memory_path)
    known = {str(item.get("url_hash")) for item in mem["seen_urls"]}
    unseen: list[str] = []
    seen: list[str] = []
    for raw_url in urls:
        h = canonical_url_hash(raw_url)
        if not h:
            continue
        if h in known:
            seen.append(raw_url)
        else:
            unseen.append(raw_url)
    return {"unseen": unseen, "seen": seen}


def _upsert_arc_in_memory(
    mem: dict[str, Any],
    *,
    title: str,
    milestone_headline: str = "",
    delta: str = "",
    sources: list[dict[str, Any]] | None = None,
    rubric: str = "",
    date_iso: str = "",
    status: str = "active",
    now_iso: str,
) -> dict[str, Any]:
    clean_title = _strip_html(title)[:140]
    if not clean_title:
        raise ValueError("Story Arc title must be non-empty.")
    arc_id = _slugify(clean_title)
    clean_status = "archived" if str(status).lower() == "archived" else "active"

    existing: dict[str, Any] | None = None
    for item in mem["story_arcs"]:
        if item.get("arc_id") == arc_id or _norm_text(item.get("title")) == _norm_text(clean_title):
            existing = item
            break

    if existing is None:
        existing = {
            "arc_id": arc_id,
            "title": clean_title,
            "rubric": _strip_html(rubric).upper()[:60],
            "status": clean_status,
            "created_at": now_iso,
            "updated_at": now_iso,
            "milestones": [],
        }
        mem["story_arcs"].append(existing)
    else:
        existing["updated_at"] = now_iso
        if rubric:
            existing["rubric"] = _strip_html(rubric).upper()[:60]
        if status in ("active", "archived"):
            existing["status"] = clean_status

    clean_hl = _strip_html(milestone_headline)[:200]
    if clean_hl:
        m_date = (date_iso or now_iso[:10])[:10]
        m_delta = _strip_html(delta)[:360]
        m_sources = _clean_sources(sources)
        norm_hl = _norm_text(clean_hl)
        duplicate = any(
            m.get("date") == m_date and _norm_text(m.get("headline")) == norm_hl
            for m in existing["milestones"]
        )
        if not duplicate:
            existing["milestones"].append(
                {
                    "date": m_date,
                    "headline": clean_hl,
                    "delta": m_delta,
                    "sources": m_sources,
                }
            )
            existing["milestones"] = existing["milestones"][-MAX_MILESTONES_PER_ARC:]

    return existing


def upsert_story_arc(
    title: str,
    *,
    milestone_headline: str = "",
    delta: str = "",
    sources: list[dict[str, Any]] | None = None,
    rubric: str = "",
    date_iso: str = "",
    status: str = "active",
    memory_path: str | Path | None = None,
    timestamp_iso: str | None = None,
) -> dict[str, Any]:
    """Create or update a living Story Arc and optionally append an idempotent milestone."""
    mem = load_memory(memory_path)
    now_iso = _utc_now_iso(timestamp_iso)
    arc = _upsert_arc_in_memory(
        mem,
        title=title,
        milestone_headline=milestone_headline,
        delta=delta,
        sources=sources,
        rubric=rubric,
        date_iso=date_iso,
        status=status,
        now_iso=now_iso,
    )
    save_memory(mem, memory_path)
    return arc


def list_story_arcs(
    *,
    status: str = "active",
    memory_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List local Story Arcs filtered by status ('active', 'archived', or 'all')."""
    mem = load_memory(memory_path)
    want = (status or "active").lower()
    arcs = mem["story_arcs"]
    if want != "all":
        arcs = [a for a in arcs if str(a.get("status") or "active").lower() == want]
    return sorted(arcs, key=lambda a: str(a.get("updated_at") or ""), reverse=True)


def mark_edition_seen(
    bundle: dict[str, Any],
    *,
    memory_path: str | Path | None = None,
    timestamp_iso: str | None = None,
) -> dict[str, Any]:
    """Record canonical URL hashes from an Issue Bundle, update last_seen_at, and sync Story Arcs."""
    mem = load_memory(memory_path)
    now_iso = _utc_now_iso(timestamp_iso)
    seen_index = {str(item.get("url_hash")): item for item in mem["seen_urls"]}

    urls_added = 0
    arcs_updated: list[str] = []

    for ed in bundle.get("editions") or []:
        if not isinstance(ed, dict):
            continue
        ed_date = str(ed.get("date_iso") or now_iso[:10])[:10]
        for st in ed.get("stories") or []:
            if not isinstance(st, dict):
                continue
            headline = _strip_html(str(st.get("headline") or ""))[:180]
            clean_links = _clean_sources(st.get("links") or [])
            for lk in clean_links:
                h = canonical_url_hash(lk["url"])
                if not h or h in seen_index:
                    continue
                entry = {
                    "url_hash": h,
                    "domain": lk["domain"],
                    "headline": headline,
                    "seen_at": now_iso,
                }
                mem["seen_urls"].append(entry)
                seen_index[h] = entry
                urls_added += 1

            arc_title = _strip_html(str(st.get("arc") or ""))
            if arc_title:
                delta_text = _strip_html(str(st.get("tldr_md") or st.get("tldr_html") or ""))[:360]
                arc = _upsert_arc_in_memory(
                    mem,
                    title=arc_title,
                    milestone_headline=headline,
                    delta=delta_text,
                    sources=clean_links,
                    rubric=str(st.get("rubric") or ""),
                    date_iso=ed_date,
                    now_iso=now_iso,
                )
                if arc["arc_id"] not in arcs_updated:
                    arcs_updated.append(arc["arc_id"])

    mem["last_seen_at"] = now_iso
    saved_path = save_memory(mem, memory_path)
    return {
        "memory_path": str(saved_path),
        "last_seen_at": now_iso,
        "urls_added": urls_added,
        "total_seen_urls": len(mem["seen_urls"][-MAX_SEEN_URLS:]),
        "arcs_updated": arcs_updated,
    }


def save_dispatch(
    story: dict[str, Any],
    *,
    issue_date: str = "",
    tags: list[str] | None = None,
    arc_title: str = "",
    memory_path: str | Path | None = None,
    timestamp_iso: str | None = None,
) -> dict[str, Any]:
    """Save a dispatch's concise plain-text evidence, stats, and canonical links for later recall."""
    mem = load_memory(memory_path)
    now_iso = _utc_now_iso(timestamp_iso)

    headline = _strip_html(str(story.get("headline") or ""))[:200]
    if not headline:
        raise ValueError("Cannot save a dispatch without a headline.")

    clean_links = _clean_sources(story.get("links") or [])
    primary_hash = canonical_url_hash(clean_links[0]["url"]) if clean_links else ""
    norm_hl = _norm_text(headline)

    stats: list[dict[str, str]] = []
    for st_item in story.get("stats") or []:
        if isinstance(st_item, dict) and str(st_item.get("value") or "").strip():
            stats.append(
                {
                    "value": _strip_html(str(st_item["value"]))[:40],
                    "label": _strip_html(str(st_item.get("label") or ""))[:80],
                }
            )

    clean_tags = sorted({t.strip().lower()[:32] for t in (tags or []) if t and t.strip()})
    effective_arc_title = _strip_html(arc_title or str(story.get("arc") or ""))[:140]
    arc_id = ""
    if effective_arc_title:
        arc = _upsert_arc_in_memory(
            mem,
            title=effective_arc_title,
            milestone_headline=headline,
            delta=_strip_html(str(story.get("tldr_md") or story.get("tldr_html") or ""))[:360],
            sources=clean_links,
            rubric=str(story.get("rubric") or ""),
            date_iso=issue_date or now_iso[:10],
            now_iso=now_iso,
        )
        arc_id = arc["arc_id"]

    tldr = _strip_html(str(story.get("tldr_md") or story.get("tldr_html") or ""))[:600]
    why = _strip_html(str(story.get("why_md") or story.get("why_html") or ""))[:600]
    rubric = _strip_html(str(story.get("rubric") or "")).upper()[:60]
    clean_date = (issue_date or now_iso[:10])[:10]

    existing: dict[str, Any] | None = None
    for item in mem["saved_dispatches"]:
        item_sources = item.get("sources") or []
        item_hash = canonical_url_hash(item_sources[0]["url"]) if item_sources else ""
        if (primary_hash and item_hash == primary_hash) or _norm_text(item.get("headline")) == norm_hl:
            existing = item
            break

    if existing is not None:
        existing["headline"] = headline
        existing["rubric"] = rubric or existing.get("rubric", "")
        existing["tldr"] = tldr or existing.get("tldr", "")
        existing["why"] = why or existing.get("why", "")
        existing["stats"] = stats or existing.get("stats", [])
        existing["sources"] = clean_links or existing.get("sources", [])
        existing["arc_id"] = arc_id or existing.get("arc_id", "")
        existing["tags"] = sorted(set(existing.get("tags") or []) | set(clean_tags))
        existing["issue_date"] = clean_date
        existing["saved_at"] = now_iso
        record = existing
    else:
        record = {
            "id": f"saved-{uuid.uuid4().hex[:8]}",
            "headline": headline,
            "rubric": rubric,
            "tldr": tldr,
            "why": why,
            "stats": stats,
            "sources": clean_links,
            "arc_id": arc_id,
            "tags": clean_tags,
            "issue_date": clean_date,
            "saved_at": now_iso,
        }
        mem["saved_dispatches"].append(record)

    save_memory(mem, memory_path)
    return record


def _score_match(query: str, tokens: list[str], haystacks: list[str]) -> int:
    combined = " ".join(_norm_text(h) for h in haystacks if h)
    if not combined:
        return 0
    if not query.strip():
        return 1
    score = 0
    norm_q = _norm_text(query)
    if norm_q and norm_q in combined:
        score += 10
    tok_set = set(combined.split())
    for tok in tokens:
        if tok in tok_set:
            score += 3
        elif tok in combined:
            score += 1
    return score


def recall_memory(
    query: str = "",
    *,
    kind: str = "all",
    limit: int = 10,
    memory_path: str | Path | None = None,
) -> dict[str, Any]:
    """Search saved dispatches and living Story Arcs by exact phrase and keyword overlap."""
    mem = load_memory(memory_path)
    want_kind = (kind or "all").lower()
    cap = max(1, min(50, int(limit or 10)))
    tokens = [t for t in _norm_text(query).split() if len(t) >= 2]

    saved_hits: list[tuple[int, str, dict[str, Any]]] = []
    if want_kind in ("all", "saved"):
        for item in mem["saved_dispatches"]:
            stats_text = " ".join(f"{s.get('value', '')} {s.get('label', '')}" for s in item.get("stats") or [])
            tags_text = " ".join(item.get("tags") or [])
            score = _score_match(
                query,
                tokens,
                [
                    str(item.get("headline") or ""),
                    str(item.get("rubric") or ""),
                    str(item.get("tldr") or ""),
                    str(item.get("why") or ""),
                    str(item.get("arc_id") or ""),
                    stats_text,
                    tags_text,
                ],
            )
            if score > 0:
                saved_hits.append((score, str(item.get("saved_at") or ""), item))
        saved_hits.sort(key=lambda t: (t[0], t[1]), reverse=True)

    arc_hits: list[tuple[int, str, dict[str, Any]]] = []
    if want_kind in ("all", "arcs"):
        for arc in mem["story_arcs"]:
            m_text = " ".join(
                f"{m.get('headline', '')} {m.get('delta', '')}" for m in arc.get("milestones") or []
            )
            score = _score_match(
                query,
                tokens,
                [
                    str(arc.get("title") or ""),
                    str(arc.get("rubric") or ""),
                    m_text,
                ],
            )
            if score > 0:
                arc_hits.append((score, str(arc.get("updated_at") or ""), arc))
        arc_hits.sort(key=lambda t: (t[0], t[1]), reverse=True)

    return {
        "query": query,
        "last_seen_at": mem.get("last_seen_at", ""),
        "saved_dispatches": [item for _, _, item in saved_hits[:cap]],
        "story_arcs": [arc for _, _, arc in arc_hits[:cap]],
    }
