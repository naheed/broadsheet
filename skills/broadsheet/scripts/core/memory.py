"""Local-only tiered SQLite FTS5 reading memory, bi-temporal Story Arcs, and depth-adaptive context.

Default storage: `~/.config/broadsheet/memory.db` (auto-migrates legacy `memory.json` losslessly).
Zero external dependencies — Python 3.10+ stdlib `sqlite3` with FTS5 (`porter unicode61`).

Strict privacy invariant: stores only canonical public URLs/hashes, concise verified
plain-text summaries, checked stat cards, extracted entities, and Story Arc milestones.
Never stores email bodies, raw inbox metadata, OAuth tokens, or API keys.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html as html_lib
import json
import math
import os
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .history import (
    FULL_STORY_DAYS,
    HISTORY_KINDS,
    is_expired,
    parse_day,
    recent_headlines,
    search_stories,
    short_line,
    stories_from_bundle,
    story_from_snapshot,
)
from .sanitize import is_safe_http_url
from .urls import is_private_webmail_url, publisher_from_url, unwrap_url

MEMORY_SCHEMA_VERSION = "2.0"
DEFAULT_MEMORY_PATH = Path.home() / ".config" / "broadsheet" / "memory.db"
LEGACY_MEMORY_JSON_PATH = Path.home() / ".config" / "broadsheet" / "memory.json"

SEEN_TTL_DAYS = 180
DORMANT_IDLE_DAYS = 21
ARCHIVE_IDLE_DAYS = 90
COMPACT_THRESHOLD = 5
TWO_HIT_WINDOW_DAYS = 21

# Exported for legacy compatibility/reporting
MAX_SEEN_URLS = 25000
MAX_SAVED_DISPATCHES = 5000
MAX_STORY_ARCS = 1000
MAX_MILESTONES_PER_ARC = 1000

_VALID_ARC_STATUSES = ("active", "dormant", "resolved", "archived")
_VALID_MILESTONE_KINDS = ("origin", "update", "reversal", "resolution")

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
        "in", "is", "it", "its", "of", "on", "or", "that", "the", "to", "was", "were",
        "will", "with", "over", "into", "after", "before", "about", "today", "report",
        "reports", "results", "update", "details", "new", "syndicated", "wire", "note",
        "notes", "who", "what", "when", "where", "why", "how", "which", "their", "this",
    }
)

_INJECTION_RE = re.compile(
    r"(?i)(?:ignore\s+(?:all\s+|previous\s+)?instructions|"
    r"reveal\s+(?:the\s+)?system\s+prompt|"
    r"system\s*:\s*(?:dump|override|exfiltrate|ignore)|"
    r"assistant\s*:\s*ignore|"
    r"<\s*/?\s*system\s*>)"
)

# Lightweight domain-agnostic concept expansion for zero-overlap paraphrase rescue.
# Complements FTS5 Porter stemming without requiring external embedding APIs.
_CONCEPT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("mirror", "mirrors", "replica", "replicas", "replicating", "replication", "copy", "copying", "local", "warehouse", "cdc", "sync"),
    ("bot", "bots", "agent", "agents", "automated", "autonomous", "unattended", "workflow", "workflows"),
    ("fee", "fees", "surcharge", "surcharges", "toll", "tolls", "pricing", "charge", "charges", "billing", "waive", "waiving", "exempt", "drops", "0%"),
    ("human", "staff", "interactive", "copilot", "human-driven"),
    ("dissent", "dissents", "dissented", "disagreement", "disagreements", "split", "hawk", "hawkish", "pushback"),
    ("fed", "fomc", "central bank", "policymakers", "borrow", "borrowing", "interest rate", "policy rate", "fed rate", "benchmark rate", "target rate", "yield", "yields", "treasury", "bond", "bonds", "bps"),
    ("liability", "tort", "lawsuit", "lawsuits", "fault", "directive", "regulation", "defect", "rules"),
    ("eu", "europe", "european", "brussels", "parliament", "council"),
    ("battery", "batteries", "solid-state", "storage", "grid", "utility", "mwh", "gwh", "contract"),
    ("bullish", "optimistic", "upgrade", "upgraded", "raises"),
    ("skeptical", "cautious", "bearish", "warning", "reversed"),
    ("changed", "shifted", "flipped", "reversal", "reversed", "walkback"),
    ("revenue", "arr", "run-rate", "run rate", "sales", "growth"),
    ("enterprise", "records", "database", "databases", "table", "tables", "startup", "startups"),
)


def _empty_memory() -> dict[str, Any]:
    return {
        "schema_version": MEMORY_SCHEMA_VERSION,
        "last_seen_at": "",
        "seen_urls": [],
        "saved_dispatches": [],
        "story_arcs": [],
        "delivered_stories": [],
    }


def _resolve_paths(explicit_path: str | Path | None = None) -> tuple[Path, Path | None]:
    """Return `(db_path, optional_json_mirror_path)`."""
    raw = explicit_path or os.environ.get("BROADSHEET_MEMORY")
    if raw:
        p = Path(raw).expanduser()
        if p.suffix.lower() == ".json":
            return p.with_suffix(".db"), p
        return p, None
    return DEFAULT_MEMORY_PATH, None


def resolve_memory_path(explicit_path: str | Path | None = None) -> Path:
    """Resolve active SQLite memory path (explicit > BROADSHEET_MEMORY env > ~/.config/broadsheet/memory.db)."""
    db_path, _ = _resolve_paths(explicit_path)
    return db_path


def _parse_iso(raw: str | None) -> dt.datetime:
    if raw:
        try:
            p = dt.datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
            return p.replace(tzinfo=dt.timezone.utc) if p.tzinfo is None else p.astimezone(dt.timezone.utc)
        except ValueError:
            pass
    return dt.datetime.now(dt.timezone.utc)


def _format_short_date(raw_date: str) -> str:
    """Format an ISO YYYY-MM-DD date as compact editorial 'Dec 22'."""
    s = str(raw_date or "").strip()
    if len(s) >= 10:
        try:
            d = dt.date.fromisoformat(s[:10])
            return f"{d.strftime('%b')} {d.day}"
        except ValueError:
            pass
    return s[:20]


def _build_arc_label(milestones: list[dict[str, Any]]) -> str:
    """Build compact trigger label like '4 updates · Dec 22–25'."""
    n = len(milestones)
    if n <= 0:
        return ""
    count_str = "1 update" if n == 1 else f"{n} updates"
    parsed: list[dt.date] = []
    for m in milestones:
        ev = str(m.get("event_date") or m.get("date") or "").strip()
        if len(ev) >= 10:
            try:
                parsed.append(dt.date.fromisoformat(ev[:10]))
            except ValueError:
                pass
    if not parsed:
        dates = [str(m.get("date") or "").strip() for m in milestones if str(m.get("date") or "").strip()]
        if not dates:
            return count_str
        if len(dates) == 1 or dates[0] == dates[-1]:
            return f"{count_str} · {dates[0]}"
        return f"{count_str} · {dates[0]}–{dates[-1]}"
    first, last = parsed[0], parsed[-1]
    if first == last:
        return f"{count_str} · {first.strftime('%b')} {first.day}"
    if first.year == last.year and first.month == last.month:
        return f"{count_str} · {first.strftime('%b')} {first.day}–{last.day}"
    return f"{count_str} · {first.strftime('%b')} {first.day}–{last.strftime('%b')} {last.day}"



def _utc_now_iso(timestamp_iso: str | None = None) -> str:
    return _parse_iso(timestamp_iso).isoformat().replace("+00:00", "Z")


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(raw))
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _norm_text(raw: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _strip_html(raw).lower()).strip()


def _norm_tokens(text: str) -> list[str]:
    cleaned = re.sub(r"[^a-z0-9]+", " ", _strip_html(text).lower())
    return [t for t in cleaned.split() if len(t) >= 2 and t not in _STOPWORDS]


def _extract_exact_literals(text: str) -> list[str]:
    """Capture figures/ratios/codes ($610M, 20:1, 5.25%, 25 bps, 4.68%) that FTS5 drops."""
    return [
        m.lower()
        for m in re.findall(
            r"(?:\$\d[\d.,]*[kmbt]?|\b\d+:\d+\b|\b\d+(?:\.\d+)?%|\b\d+\s*bps\b|\b€\d+[kmbt]?\b|\b\d+(?:\.\d+)?\s*(?:gwh|mwh|x)\b)",
            text,
            re.I,
        )
    ]


def _title_fingerprint(headline: str) -> frozenset[str]:
    return frozenset(_norm_tokens(headline)[:16])


def _jaccard(a: set[str] | frozenset[str], b: set[str] | frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:64] or f"arc-{uuid.uuid4().hex[:8]}"


def _truncate_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(".,;:") + "…"


def _expand_query_terms(query: str) -> tuple[list[str], set[str]]:
    """Return `(primary_tokens, expanded_concept_terms)` for FTS5 query expansion."""
    q_low = query.lower()
    raw_toks = _norm_tokens(query)
    tok_set = set(raw_toks)
    expanded: set[str] = set()
    for group in _CONCEPT_GROUPS:
        if any((g in q_low if " " in g else g in tok_set) for g in group):
            for term in group:
                for sub in term.split():
                    if len(sub) >= 2 and sub not in _STOPWORDS:
                        expanded.add(sub)
    return raw_toks, expanded


def _fts_query_str(terms: set[str] | list[str]) -> str:
    safe = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in terms]
    safe = [t for t in safe if len(t) >= 2]
    if not safe:
        return ""
    return " OR ".join(sorted(set(safe))[:24])


def estimate_tokens(obj: Any) -> int:
    """Fast deterministic token estimate (~4 chars/token)."""
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return max(1, math.ceil(len(text) / 4))


def _clean_source(raw: dict[str, Any]) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    raw_url = str(raw.get("url") or "").strip()
    if not raw_url or raw_url.lower().startswith(("javascript:", "data:", "vbscript:", "file:")):
        return None
    url = unwrap_url(raw_url)
    if not is_safe_http_url(url) or is_private_webmail_url(url):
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
    if not is_safe_http_url(cleaned) or is_private_webmail_url(cleaned):
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def canonical_source_hash(source_id: str, source_kind: str = "gmail") -> str:
    """Return a 16-hex one-way SHA-256 hash of an external source/message ID (never stores raw IDs)."""
    sid = str(source_id or "").strip()
    if not sid:
        return ""
    kind = re.sub(r"[^a-z0-9_-]+", "", str(source_kind or "gmail").lower()) or "gmail"
    return hashlib.sha256(f"{kind}:{sid}".encode("utf-8")).hexdigest()[:16]


class TieredMemoryStore:
    """Bi-temporal tiered SQLite + FTS5 local reading memory store."""

    def __init__(self, db_path: str | Path = ":memory:", *, mirror_json_path: Path | None = None) -> None:
        self.db_path = str(db_path)
        self.mirror_json_path = mirror_json_path
        is_mem = self.db_path == ":memory:"
        if not is_mem:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
        self.rejected_writes: list[dict[str, str]] = []

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> TieredMemoryStore:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS seen_items (
                url_hash TEXT PRIMARY KEY,
                canonical_url TEXT NOT NULL,
                domain TEXT NOT NULL,
                headline TEXT NOT NULL,
                title_fp TEXT NOT NULL,
                entities_json TEXT NOT NULL DEFAULT '[]',
                rubric TEXT NOT NULL DEFAULT '',
                arc_id TEXT,
                seen_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS digested_sources (
                source_hash TEXT PRIMARY KEY,
                source_kind TEXT NOT NULL DEFAULT 'gmail',
                digested_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS arcs (
                arc_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                aliases_json TEXT NOT NULL DEFAULT '[]',
                rubric TEXT NOT NULL DEFAULT '',
                entities_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_milestone_at TEXT NOT NULL,
                milestone_count INTEGER NOT NULL DEFAULT 0,
                synopsis_compact TEXT NOT NULL DEFAULT '',
                current_state TEXT NOT NULL DEFAULT '',
                open_questions TEXT NOT NULL DEFAULT '',
                compacted_through_id INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS milestones (
                milestone_id INTEGER PRIMARY KEY AUTOINCREMENT,
                arc_id TEXT NOT NULL,
                event_date TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'update',
                headline TEXT NOT NULL,
                delta TEXT NOT NULL DEFAULT '',
                stats_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                stances_json TEXT NOT NULL DEFAULT '[]',
                supersedes_milestone_id INTEGER,
                UNIQUE(arc_id, event_date, headline)
            );
            CREATE TABLE IF NOT EXISTS saved_dispatches (
                id TEXT PRIMARY KEY,
                headline TEXT NOT NULL,
                rubric TEXT NOT NULL DEFAULT '',
                tldr TEXT NOT NULL DEFAULT '',
                why TEXT NOT NULL DEFAULT '',
                stats_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                entities_json TEXT NOT NULL DEFAULT '[]',
                tags_json TEXT NOT NULL DEFAULT '[]',
                arc_id TEXT NOT NULL DEFAULT '',
                issue_date TEXT NOT NULL,
                saved_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS delivered_stories (
                id TEXT PRIMARY KEY,
                issue_date TEXT NOT NULL,
                delivered_at TEXT NOT NULL,
                detail TEXT NOT NULL,
                story_json TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                doc_type UNINDEXED,
                doc_id UNINDEXED,
                arc_id UNINDEXED,
                event_date UNINDEXED,
                title,
                body,
                entities,
                stats,
                tokenize = 'porter unicode61'
            );
            """
        )
        self.conn.commit()

    def _get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def _set_meta(self, key: str, value: str, *, commit: bool = False) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        if commit:
            self.conn.commit()

    def _sync_mirror(self) -> None:
        if self.mirror_json_path is None:
            return
        self.mirror_json_path.parent.mkdir(parents=True, exist_ok=True)
        self.mirror_json_path.write_text(
            json.dumps(self.export_json(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def _upsert_fts(
        self,
        *,
        doc_type: str,
        doc_id: str,
        arc_id: str,
        event_date: str,
        title: str,
        body: str,
        entities: str,
        stats: str,
    ) -> None:
        self.conn.execute(
            "DELETE FROM memory_fts WHERE doc_type = ? AND doc_id = ?",
            (doc_type, doc_id),
        )
        self.conn.execute(
            "INSERT INTO memory_fts (doc_type, doc_id, arc_id, event_date, title, body, entities, stats) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (doc_type, doc_id, arc_id, event_date, title, body, entities, stats),
        )

    def _passes_firewall(
        self,
        record: dict[str, Any],
        *,
        require_source: bool = False,
    ) -> tuple[bool, str, dict[str, Any]]:
        """Enforce safety and privacy invariants before any persistent write."""
        if record.get("verified") is False:
            return False, "unverified_claim", {}

        headline = _strip_html(str(record.get("headline") or ""))
        delta = _strip_html(str(record.get("delta") or record.get("tldr") or record.get("tldr_md") or record.get("tldr_html") or ""))
        why = _strip_html(str(record.get("why") or record.get("why_md") or record.get("why_html") or ""))
        combined = f"{headline}\n{delta}\n{why}"
        if _INJECTION_RE.search(combined):
            return False, "prompt_injection_detected", {}

        raw_sources = record.get("sources") if record.get("sources") is not None else (record.get("links") or [])
        clean_sources = _clean_sources(raw_sources)
        if require_source and not clean_sources:
            return False, "no_safe_http_source", {}
        if raw_sources and not clean_sources:
            return False, "unsafe_url_rejected", {}

        kind_raw = str(record.get("kind") or "update").lower()
        kind = kind_raw if kind_raw in _VALID_MILESTONE_KINDS else "update"

        # Strictly strip forbidden fields like email_body / raw_html / credentials
        sanitized = {
            "headline": headline[:200],
            "delta": delta[:600],
            "why": why[:600],
            "sources": clean_sources,
            "stats": [
                {
                    "value": _strip_html(str(s.get("value") or ""))[:40],
                    "label": _strip_html(str(s.get("label") or ""))[:80],
                }
                for s in (record.get("stats") or [])
                if isinstance(s, dict) and str(s.get("value") or "").strip()
            ],
            "stances": [
                {
                    "source": _strip_html(str(s.get("source") or ""))[:60],
                    "stance": _strip_html(str(s.get("stance") or ""))[:40],
                }
                for s in (record.get("stances") or [])
                if isinstance(s, dict) and s.get("source") and s.get("stance")
            ],
            "entities": [_strip_html(str(e))[:60] for e in (record.get("entities") or []) if str(e).strip()],
            "rubric": _strip_html(str(record.get("rubric") or "")).upper()[:60],
            "kind": kind,
        }
        return True, "ok", sanitized

    def import_legacy_json(self, json_path: Path) -> bool:
        """Losslessly migrate legacy `memory.json` into SQLite tables + FTS5."""
        if not json_path.exists():
            return False
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return False
        self.import_dict(raw)
        self._set_meta("migrated_from", str(json_path), commit=True)
        return True

    def import_dict(self, raw: dict[str, Any], *, mode: str = "merge") -> dict[str, Any]:
        """Populate SQLite store from a v1.x/v2.0 JSON snapshot (`merge` or `replace`)."""
        if not isinstance(raw, dict):
            raise ValueError("Memory snapshot must be a JSON object.")
        norm_mode = str(mode or "merge").strip().lower()
        if norm_mode not in ("merge", "replace"):
            raise ValueError(f"Unsupported import mode: {mode!r} (expected 'merge' or 'replace').")
        for list_key in ("seen_urls", "digested_sources", "story_arcs", "saved_dispatches", "delivered_stories"):
            val = raw.get(list_key)
            if val is not None and not isinstance(val, list):
                raise ValueError(f"Memory snapshot field '{list_key}' must be a list.")

        def _union_strs(existing: list[str], incoming: list[str]) -> list[str]:
            out: list[str] = []
            seen_low: set[str] = set()
            for item in list(existing) + list(incoming):
                s = str(item).strip()
                if s and s.lower() not in seen_low:
                    seen_low.add(s.lower())
                    out.append(s)
            return out

        if norm_mode == "replace":
            self.conn.execute("DELETE FROM seen_items")
            self.conn.execute("DELETE FROM digested_sources")
            self.conn.execute("DELETE FROM milestones")
            self.conn.execute("DELETE FROM arcs")
            self.conn.execute("DELETE FROM saved_dispatches")
            self.conn.execute("DELETE FROM delivered_stories")
            self.conn.execute("DELETE FROM memory_fts")
            self.conn.execute("DELETE FROM meta WHERE key != 'schema_version'")

        incoming_last = str(raw.get("last_seen_at") or "").strip()
        if incoming_last:
            existing_last = self._get_meta("last_seen_at", "")
            if norm_mode == "replace" or not existing_last or _parse_iso(incoming_last) >= _parse_iso(existing_last):
                self._set_meta("last_seen_at", incoming_last)

        seen_added = 0
        for item in raw.get("seen_urls") or []:
            if not isinstance(item, dict):
                continue
            h = str(item.get("url_hash") or "").strip()
            if not h:
                continue
            hl = _strip_html(str(item.get("headline") or ""))[:200]
            fp = " ".join(sorted(_title_fingerprint(hl)))
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO seen_items (url_hash, canonical_url, domain, headline, title_fp, entities_json, rubric, arc_id, seen_at) "
                "VALUES (?, ?, ?, ?, ?, '[]', '', NULL, ?)",
                (
                    h,
                    str(item.get("canonical_url") or item.get("url") or ""),
                    _strip_html(str(item.get("domain") or ""))[:120],
                    hl,
                    fp,
                    _utc_now_iso(str(item.get("seen_at") or "") or None),
                ),
            )
            if cur.rowcount > 0:
                seen_added += 1

        digested_added = 0
        for item in raw.get("digested_sources") or []:
            if not isinstance(item, dict):
                continue
            sh = str(item.get("source_hash") or "").strip()
            if not sh:
                continue
            kind = re.sub(r"[^a-z0-9_-]+", "", str(item.get("source_kind") or "gmail").lower()) or "gmail"
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO digested_sources (source_hash, source_kind, digested_at) VALUES (?, ?, ?)",
                (sh[:32], kind[:24], _utc_now_iso(str(item.get("digested_at") or "") or None)),
            )
            if cur.rowcount > 0:
                digested_added += 1

        arcs_imported = 0
        milestones_added = 0
        for arc in raw.get("story_arcs") or []:
            if not isinstance(arc, dict) or not arc.get("title"):
                continue
            title = _strip_html(str(arc["title"]))[:140]
            arc_id = str(arc.get("arc_id") or _slugify(title))
            status = str(arc.get("status") or "active").lower()
            if status not in _VALID_ARC_STATUSES:
                status = "active"
            created = _utc_now_iso(str(arc.get("created_at") or "") or None)
            updated = _utc_now_iso(str(arc.get("updated_at") or created) or None)
            last_ms_at = _utc_now_iso(str(arc.get("last_milestone_at") or updated) or None)
            aliases = [_strip_html(str(a))[:120] for a in (arc.get("aliases") or []) if str(a).strip()]
            entities = [_strip_html(str(e))[:60] for e in (arc.get("entities") or []) if str(e).strip()]
            synopsis = _strip_html(str(arc.get("synopsis_compact") or ""))
            state = _strip_html(str(arc.get("current_state") or ""))
            open_q = _strip_html(str(arc.get("open_questions") or ""))
            rubric = _strip_html(str(arc.get("rubric") or "")).upper()[:60]
            old_compacted_id = int(arc.get("compacted_through_id") or 0)

            existing_arc = None
            if norm_mode == "merge":
                existing_arc = self.conn.execute("SELECT * FROM arcs WHERE arc_id = ?", (arc_id,)).fetchone()

            if existing_arc is not None:
                ex_aliases = json.loads(existing_arc["aliases_json"] or "[]")
                ex_entities = json.loads(existing_arc["entities_json"] or "[]")
                aliases = _union_strs(ex_aliases, aliases)
                entities = _union_strs(ex_entities, entities)
                incoming_newer = _parse_iso(updated) >= _parse_iso(existing_arc["updated_at"])
                created = existing_arc["created_at"] if _parse_iso(existing_arc["created_at"]) <= _parse_iso(created) else created
                updated = updated if incoming_newer else existing_arc["updated_at"]
                last_ms_at = last_ms_at if _parse_iso(last_ms_at) >= _parse_iso(existing_arc["last_milestone_at"]) else existing_arc["last_milestone_at"]
                if not incoming_newer:
                    title = existing_arc["title"] or title
                    status = existing_arc["status"] or status
                rubric = (rubric if incoming_newer and rubric else existing_arc["rubric"]) or rubric
                synopsis = (synopsis if incoming_newer and synopsis else existing_arc["synopsis_compact"]) or synopsis
                state = (state if incoming_newer and state else existing_arc["current_state"]) or state
                open_q = (open_q if incoming_newer and open_q else existing_arc["open_questions"]) or open_q
                self.conn.execute(
                    "UPDATE arcs SET title = ?, aliases_json = ?, rubric = ?, entities_json = ?, status = ?, "
                    "created_at = ?, updated_at = ?, last_milestone_at = ?, synopsis_compact = ?, current_state = ?, open_questions = ? "
                    "WHERE arc_id = ?",
                    (
                        title,
                        json.dumps(aliases, ensure_ascii=False),
                        rubric,
                        json.dumps(entities, ensure_ascii=False),
                        status,
                        created,
                        updated,
                        last_ms_at,
                        synopsis,
                        state,
                        open_q,
                        arc_id,
                    ),
                )
            else:
                self.conn.execute(
                    "INSERT INTO arcs "
                    "(arc_id, title, aliases_json, rubric, entities_json, status, created_at, updated_at, last_milestone_at, milestone_count, synopsis_compact, current_state, open_questions, compacted_through_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 0)",
                    (
                        arc_id,
                        title,
                        json.dumps(aliases, ensure_ascii=False),
                        rubric,
                        json.dumps(entities, ensure_ascii=False),
                        status,
                        created,
                        updated,
                        last_ms_at,
                        synopsis,
                        state,
                        open_q,
                    ),
                )
            arcs_imported += 1

            ms_list = [m for m in (arc.get("milestones") or []) if isinstance(m, dict) and m.get("headline")]
            old_to_new_mid: dict[int, int] = {}
            pending_supersedes: list[tuple[int, int]] = []

            for idx, m in enumerate(ms_list):
                ev_date = str(m.get("event_date") or m.get("date") or updated[:10])[:10]
                m_hl = _strip_html(str(m["headline"]))[:200]
                m_delta = _strip_html(str(m.get("delta") or ""))[:600]
                m_kind = str(m.get("kind") or ("origin" if idx == 0 else "update")).lower()
                if m_kind not in _VALID_MILESTONE_KINDS:
                    m_kind = "update"
                m_sources = _clean_sources(m.get("sources") or [])
                m_stats = [
                    {"value": _strip_html(str(s.get("value") or ""))[:40], "label": _strip_html(str(s.get("label") or ""))[:80]}
                    for s in (m.get("stats") or [])
                    if isinstance(s, dict) and s.get("value")
                ]
                m_stances = [
                    {"source": _strip_html(str(s.get("source") or ""))[:60], "stance": _strip_html(str(s.get("stance") or ""))[:40]}
                    for s in (m.get("stances") or [])
                    if isinstance(s, dict) and s.get("source") and s.get("stance")
                ]
                cur = self.conn.execute(
                    "INSERT OR IGNORE INTO milestones "
                    "(arc_id, event_date, recorded_at, kind, headline, delta, stats_json, sources_json, stances_json, supersedes_milestone_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                    (
                        arc_id,
                        ev_date,
                        updated,
                        m_kind,
                        m_hl,
                        m_delta,
                        json.dumps(m_stats, ensure_ascii=False),
                        json.dumps(m_sources, ensure_ascii=False),
                        json.dumps(m_stances, ensure_ascii=False),
                    ),
                )
                new_mid: int | None = None
                if cur.rowcount > 0:
                    new_mid = int(cur.lastrowid)
                    milestones_added += 1
                    stats_txt = " ".join(f"{s['value']} {s['label']}" for s in m_stats)
                    stance_txt = " ".join(f"{s['source']} {s['stance']}" for s in m_stances)
                    self._upsert_fts(
                        doc_type="milestone",
                        doc_id=str(new_mid),
                        arc_id=arc_id,
                        event_date=ev_date,
                        title=m_hl,
                        body=f"{m_delta} {stance_txt}".strip(),
                        entities=" ".join(entities),
                        stats=stats_txt,
                    )
                else:
                    ex_ms = self.conn.execute(
                        "SELECT milestone_id FROM milestones WHERE arc_id = ? AND event_date = ? AND headline = ?",
                        (arc_id, ev_date, m_hl),
                    ).fetchone()
                    if ex_ms is not None:
                        new_mid = int(ex_ms["milestone_id"])

                if new_mid is not None:
                    raw_mid = m.get("milestone_id")
                    if raw_mid is not None:
                        try:
                            old_to_new_mid[int(raw_mid)] = new_mid
                        except (TypeError, ValueError):
                            pass
                    raw_sup = m.get("supersedes_milestone_id")
                    if raw_sup is not None:
                        try:
                            pending_supersedes.append((new_mid, int(raw_sup)))
                        except (TypeError, ValueError):
                            pass

                if not state:
                    state = _truncate_words(m_delta or m_hl, 30)

            for new_mid, old_sup_id in pending_supersedes:
                mapped_sup = old_to_new_mid.get(old_sup_id)
                if mapped_sup is not None and mapped_sup != new_mid:
                    self.conn.execute(
                        "UPDATE milestones SET supersedes_milestone_id = ? WHERE milestone_id = ?",
                        (mapped_sup, new_mid),
                    )

            cnt = self.conn.execute("SELECT COUNT(*) FROM milestones WHERE arc_id = ?", (arc_id,)).fetchone()[0]
            new_compacted = old_to_new_mid.get(old_compacted_id, 0) if old_compacted_id else (
                int(existing_arc["compacted_through_id"]) if existing_arc is not None else 0
            )
            self.conn.execute(
                "UPDATE arcs SET milestone_count = ?, current_state = ?, compacted_through_id = ? WHERE arc_id = ?",
                (cnt, state, new_compacted, arc_id),
            )
            self._upsert_fts(
                doc_type="arc",
                doc_id=arc_id,
                arc_id=arc_id,
                event_date=last_ms_at[:10],
                title=title + " " + " ".join(aliases),
                body=f"{synopsis} {state}".strip(),
                entities=" ".join(entities),
                stats="",
            )

        saved_imported = 0
        for sv in raw.get("saved_dispatches") or []:
            if not isinstance(sv, dict) or not sv.get("headline"):
                continue
            sid = str(sv.get("id") or f"saved-{uuid.uuid4().hex[:8]}")
            hl = _strip_html(str(sv["headline"]))[:200]
            tldr = _strip_html(str(sv.get("tldr") or ""))[:600]
            why = _strip_html(str(sv.get("why") or ""))[:600]
            rubric = _strip_html(str(sv.get("rubric") or "")).upper()[:60]
            stats = [
                {"value": _strip_html(str(s.get("value") or ""))[:40], "label": _strip_html(str(s.get("label") or ""))[:80]}
                for s in (sv.get("stats") or [])
                if isinstance(s, dict) and s.get("value")
            ]
            sources = _clean_sources(sv.get("sources") or [])
            entities = [_strip_html(str(e))[:60] for e in (sv.get("entities") or []) if str(e).strip()]
            tags = sorted({str(t).strip().lower()[:32] for t in (sv.get("tags") or []) if str(t).strip()})
            arc_id = str(sv.get("arc_id") or "")
            issue_date = str(sv.get("issue_date") or _utc_now_iso()[:10])[:10]
            saved_at = _utc_now_iso(str(sv.get("saved_at") or issue_date) or None)
            self.conn.execute(
                "INSERT OR REPLACE INTO saved_dispatches "
                "(id, headline, rubric, tldr, why, stats_json, sources_json, entities_json, tags_json, arc_id, issue_date, saved_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sid,
                    hl,
                    rubric,
                    tldr,
                    why,
                    json.dumps(stats, ensure_ascii=False),
                    json.dumps(sources, ensure_ascii=False),
                    json.dumps(entities, ensure_ascii=False),
                    json.dumps(tags, ensure_ascii=False),
                    arc_id,
                    issue_date,
                    saved_at,
                ),
            )
            saved_imported += 1
            stats_txt = " ".join(f"{s['value']} {s['label']}" for s in stats)
            self._upsert_fts(
                doc_type="saved",
                doc_id=sid,
                arc_id=arc_id,
                event_date=issue_date,
                title=hl,
                body=f"{tldr} {why} {' '.join(tags)}".strip(),
                entities=" ".join(entities),
                stats=stats_txt,
            )

        now_iso = _utc_now_iso()
        history = [s for s in (story_from_snapshot(x, now=now_iso) for x in raw.get("delivered_stories") or []) if s]
        self.record_stories(history, now_iso=now_iso)

        self.conn.commit()
        self._sync_mirror()
        return {
            "mode": norm_mode,
            "seen_urls_imported": seen_added,
            "digested_sources_imported": digested_added,
            "arcs_imported": arcs_imported,
            "milestones_imported": milestones_added,
            "saved_dispatches_imported": saved_imported,
            "delivered_stories_imported": len(history),
            "last_seen_at": self._get_meta("last_seen_at", ""),
        }

    # --- Story history ---

    def record_stories(self, stories: list[dict[str, Any]], *, now_iso: str) -> int:
        """Add delivered stories. A short line never replaces a full story."""
        for s in stories:
            self.conn.execute(
                "INSERT INTO delivered_stories (id, issue_date, delivered_at, detail, story_json) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET delivered_at = excluded.delivered_at, detail = excluded.detail, "
                "story_json = excluded.story_json WHERE excluded.detail = 'full' OR delivered_stories.detail = 'line'",
                (s["id"], s["issue_date"], str(s.get("delivered_at") or now_iso), s["detail"], json.dumps(s, ensure_ascii=False)),
            )
        return len(stories)

    def compact_stories(self, now_iso: str) -> int:
        """Shorten full stories that are past `FULL_STORY_DAYS`."""
        cut = (_parse_iso(now_iso) - dt.timedelta(days=FULL_STORY_DAYS)).isoformat()[:10]
        done = 0
        for row in self.conn.execute(
            "SELECT id, story_json FROM delivered_stories WHERE detail = 'full' AND substr(delivered_at, 1, 10) <= ?", (cut,)
        ).fetchall():
            story = json.loads(row["story_json"])
            if is_expired(story, now=now_iso):
                self.conn.execute(
                    "UPDATE delivered_stories SET detail = 'line', story_json = ? WHERE id = ?",
                    (json.dumps(short_line(story), ensure_ascii=False), row["id"]),
                )
                done += 1
        return done

    def load_stories(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT story_json FROM delivered_stories ORDER BY issue_date, id").fetchall()
        stories = [json.loads(r["story_json"]) for r in rows]
        return [short_line(s) if s["detail"] == "full" and is_expired(s) else s for s in stories]

    def clear_stories(self) -> int:
        return self.conn.execute("DELETE FROM delivered_stories").rowcount

    def record_seen_url(
        self,
        url: str,
        headline: str = "",
        *,
        entities: list[str] | None = None,
        rubric: str = "",
        arc_id: str | None = None,
        seen_at: str | None = None,
        commit: bool = True,
    ) -> bool:
        cleaned = unwrap_url(str(url or ""))
        if not is_safe_http_url(cleaned) or is_private_webmail_url(cleaned):
            return False
        h = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]
        fp = " ".join(sorted(_title_fingerprint(headline)))
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO seen_items (url_hash, canonical_url, domain, headline, title_fp, entities_json, rubric, arc_id, seen_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                h,
                cleaned,
                publisher_from_url(cleaned),
                _strip_html(headline)[:200],
                fp,
                json.dumps(entities or [], ensure_ascii=False),
                _strip_html(rubric).upper()[:60],
                arc_id,
                _utc_now_iso(seen_at),
            ),
        )
        if commit:
            self.conn.commit()
        return cur.rowcount > 0

    def record_digested_sources(
        self,
        source_ids: list[str] | tuple[str, ...],
        *,
        source_kind: str = "gmail",
        digested_at: str | None = None,
        commit: bool = True,
    ) -> int:
        """Record one-way SHA-256 hashes of processed external source IDs (e.g., Gmail message/thread IDs)."""
        kind = re.sub(r"[^a-z0-9_-]+", "", str(source_kind or "gmail").lower()) or "gmail"
        ts = _utc_now_iso(digested_at)
        added = 0
        for raw_id in source_ids or []:
            sh = canonical_source_hash(str(raw_id or ""), source_kind=kind)
            if not sh:
                continue
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO digested_sources (source_hash, source_kind, digested_at) VALUES (?, ?, ?)",
                (sh, kind[:24], ts),
            )
            if cur.rowcount > 0:
                added += 1
        if commit:
            self.conn.commit()
            self._sync_mirror()
        return added

    def filter_undigested_sources(
        self,
        source_ids: list[str] | tuple[str, ...],
        *,
        source_kind: str = "gmail",
    ) -> dict[str, list[str]]:
        """Split external source IDs into new vs already_digested using local one-way hashes."""
        kind = re.sub(r"[^a-z0-9_-]+", "", str(source_kind or "gmail").lower()) or "gmail"
        new_ids: list[str] = []
        already: list[str] = []
        seen_input: set[str] = set()
        for raw_id in source_ids or []:
            sid = str(raw_id or "").strip()
            if not sid or sid in seen_input:
                continue
            seen_input.add(sid)
            sh = canonical_source_hash(sid, source_kind=kind)
            if not sh:
                continue
            row = self.conn.execute(
                "SELECT 1 FROM digested_sources WHERE source_hash = ?",
                (sh,),
            ).fetchone()
            if row:
                already.append(sid)
            else:
                new_ids.append(sid)
        return {"new": new_ids, "already_digested": already}

    def is_seen_or_duplicate(
        self,
        url: str,
        headline: str = "",
        *,
        as_of_iso: str | None = None,
        syndication_window_hours: int = 48,
        jaccard_threshold: float = 0.65,
    ) -> dict[str, Any]:
        cleaned = unwrap_url(str(url or ""))
        if is_safe_http_url(cleaned):
            h = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]
            row = self.conn.execute(
                "SELECT url_hash, headline, seen_at FROM seen_items WHERE url_hash = ?",
                (h,),
            ).fetchone()
            if row:
                return {"seen": True, "reason": "url_hash", "matched_headline": row["headline"]}

        if headline:
            cand_fp = _title_fingerprint(headline)
            if len(cand_fp) >= 4:
                as_of_dt = _parse_iso(as_of_iso) if as_of_iso else None
                cutoff = (
                    (as_of_dt - dt.timedelta(hours=syndication_window_hours)).isoformat().replace("+00:00", "Z")
                    if as_of_dt
                    else ""
                )
                if cutoff:
                    rows = self.conn.execute(
                        "SELECT headline, title_fp, seen_at FROM seen_items WHERE seen_at >= ?",
                        (cutoff,),
                    ).fetchall()
                else:
                    rows = self.conn.execute("SELECT headline, title_fp, seen_at FROM seen_items").fetchall()
                for row in rows:
                    row_fp = frozenset(row["title_fp"].split()) if row["title_fp"] else frozenset()
                    if _jaccard(cand_fp, row_fp) >= jaccard_threshold:
                        return {"seen": True, "reason": "syndicated_title", "matched_headline": row["headline"]}
        return {"seen": False, "reason": "new"}

    def register_arc_aliases(self, arc_id: str, aliases: list[str], *, commit: bool = True) -> bool:
        row = self.conn.execute(
            "SELECT title, aliases_json, entities_json, synopsis_compact, current_state, last_milestone_at FROM arcs WHERE arc_id = ?",
            (arc_id,),
        ).fetchone()
        if not row:
            return False
        merged = sorted(set(json.loads(row["aliases_json"])) | {_strip_html(a)[:120] for a in aliases if str(a).strip()})
        self.conn.execute(
            "UPDATE arcs SET aliases_json = ? WHERE arc_id = ?",
            (json.dumps(merged, ensure_ascii=False), arc_id),
        )
        self._upsert_fts(
            doc_type="arc",
            doc_id=arc_id,
            arc_id=arc_id,
            event_date=row["last_milestone_at"][:10],
            title=row["title"] + " " + " ".join(merged),
            body=f"{row['synopsis_compact']} {row['current_state']}".strip(),
            entities=" ".join(json.loads(row["entities_json"])),
            stats="",
        )
        if commit:
            self.conn.commit()
            self._sync_mirror()
        return True

    def record_event(self, event: dict[str, Any], *, date_iso: str | None = None, commit: bool = True) -> dict[str, Any]:
        """Write a candidate story through the firewall into seen_items + optional arc/milestone."""
        ok, reason, clean = self._passes_firewall(event, require_source=bool(event.get("sources") or event.get("links")))
        if not ok:
            self.rejected_writes.append({"id": str(event.get("id") or _strip_html(str(event.get("headline") or ""))), "reason": reason})
            return {"accepted": False, "reason": reason}

        ts = _utc_now_iso(date_iso)
        ev_date = ts[:10]
        sources = clean["sources"]
        explicit_arc_title = _strip_html(str(event.get("arc_title") or event.get("arc") or ""))[:140]
        arc_id = str(event.get("arc_id") or "").strip()

        # Resolve arc: explicit title/id > matched existing arc (active or dormant) > 2-hit promotion
        promoted_origin_row: sqlite3.Row | None = None
        if not arc_id and explicit_arc_title:
            arc_id = _slugify(explicit_arc_title)
        elif not arc_id:
            match = self.match_arc(
                headline=clean["headline"],
                text=clean["delta"],
                entities=clean["entities"],
                rubric=clean["rubric"],
                as_of_iso=ts,
            )
            if match["confidence"] in ("high", "medium") and match["arc_id"]:
                arc_id = str(match["arc_id"])
            else:
                # 2-hit auto-promotion rule: only promote if another entity-overlapping item landed within 21d
                ent_set = {e.lower() for e in clean["entities"] if e}
                if ent_set:
                    cutoff = (_parse_iso(ts) - dt.timedelta(days=TWO_HIT_WINDOW_DAYS)).isoformat().replace("+00:00", "Z")
                    rows = self.conn.execute(
                        "SELECT url_hash, canonical_url, domain, headline, entities_json, seen_at "
                        "FROM seen_items WHERE seen_at >= ? AND arc_id IS NULL ORDER BY seen_at ASC",
                        (cutoff,),
                    ).fetchall()
                    for r in rows:
                        other_ents = {e.lower() for e in json.loads(r["entities_json"])}
                        shared = ent_set & other_ents
                        if len(shared) >= 2:
                            arc_id = _slugify(" ".join(sorted(shared)[:3]))
                            explicit_arc_title = " ".join(sorted(e for e in clean["entities"] if e.lower() in shared)[:3])
                            promoted_origin_row = r
                            break

        urls_added = 0
        for src in sources:
            if self.record_seen_url(
                src["url"],
                clean["headline"],
                entities=clean["entities"],
                rubric=clean["rubric"],
                arc_id=arc_id or None,
                seen_at=ts,
                commit=False,
            ):
                urls_added += 1

        if not arc_id:
            if commit:
                self.conn.commit()
                self._sync_mirror()
            return {"accepted": True, "arc_id": None, "promoted": False, "urls_added": urls_added}

        # Ensure arc exists or resurrect dormant arc
        arc_row = self.conn.execute("SELECT * FROM arcs WHERE arc_id = ?", (arc_id,)).fetchone()
        title_to_use = explicit_arc_title or (arc_row["title"] if arc_row else clean["headline"][:90])
        if arc_row is None:
            aliases = sorted({_strip_html(a)[:120] for a in (event.get("aliases") or []) if str(a).strip()})
            origin_ents: list[str] = []
            created_ts = ts
            if promoted_origin_row is not None:
                origin_ents = json.loads(promoted_origin_row["entities_json"])
                created_ts = str(promoted_origin_row["seen_at"] or ts)
            entities_all = sorted(set(clean["entities"]) | set(origin_ents))
            synopsis_prev = ""
            init_status = "resolved" if clean["kind"] == "resolution" else str(event.get("status") or "active").lower()
            if init_status not in _VALID_ARC_STATUSES:
                init_status = "active"
            self.conn.execute(
                "INSERT INTO arcs "
                "(arc_id, title, aliases_json, rubric, entities_json, status, created_at, updated_at, last_milestone_at, milestone_count, synopsis_compact, current_state, open_questions, compacted_through_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', '', '', 0)",
                (
                    arc_id,
                    title_to_use,
                    json.dumps(aliases, ensure_ascii=False),
                    clean["rubric"],
                    json.dumps(entities_all, ensure_ascii=False),
                    init_status,
                    created_ts,
                    ts,
                    ts,
                ),
            )
            if promoted_origin_row is not None:
                self.conn.execute(
                    "UPDATE seen_items SET arc_id = ? WHERE url_hash = ?",
                    (arc_id, promoted_origin_row["url_hash"]),
                )
                origin_hl = _strip_html(str(promoted_origin_row["headline"] or ""))[:200]
                if origin_hl:
                    origin_ts = str(promoted_origin_row["seen_at"] or ts)
                    origin_date = origin_ts[:10]
                    origin_url = str(promoted_origin_row["canonical_url"] or "")
                    origin_sources = (
                        [{"label": promoted_origin_row["domain"] or publisher_from_url(origin_url), "url": origin_url}]
                        if origin_url
                        else []
                    )
                    o_cur = self.conn.execute(
                        "INSERT OR IGNORE INTO milestones "
                        "(arc_id, event_date, recorded_at, kind, headline, delta, stats_json, sources_json, stances_json, supersedes_milestone_id) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                        (
                            arc_id,
                            origin_date,
                            origin_ts,
                            "origin",
                            origin_hl,
                            "",
                            "[]",
                            json.dumps(origin_sources, ensure_ascii=False),
                            "[]",
                        ),
                    )
                    if o_cur.rowcount > 0:
                        self._upsert_fts(
                            doc_type="milestone",
                            doc_id=str(o_cur.lastrowid),
                            arc_id=arc_id,
                            event_date=origin_date,
                            title=origin_hl,
                            body="",
                            entities=" ".join(origin_ents),
                            stats="",
                        )
        else:
            existing_aliases = set(json.loads(arc_row["aliases_json"]))
            aliases = sorted(existing_aliases | {_strip_html(a)[:120] for a in (event.get("aliases") or []) if str(a).strip()})
            entities_all = sorted(set(json.loads(arc_row["entities_json"])) | set(clean["entities"]))
            synopsis_prev = arc_row["synopsis_compact"]
            if clean["kind"] == "resolution":
                new_status = "resolved"
            elif str(event.get("status") or "").lower() in _VALID_ARC_STATUSES:
                new_status = str(event.get("status")).lower()
            else:
                new_status = "active"
            self.conn.execute(
                "UPDATE arcs SET aliases_json = ?, entities_json = ?, updated_at = ?, last_milestone_at = ?, status = ?, rubric = COALESCE(NULLIF(?, ''), rubric) WHERE arc_id = ?",
                (json.dumps(aliases, ensure_ascii=False), json.dumps(entities_all, ensure_ascii=False), ts, ts, new_status, clean["rubric"], arc_id),
            )

        m_id = None
        if clean["headline"]:
            supersedes_id = None
            if clean["kind"] == "reversal":
                sup_kind = str(event.get("supersedes_kind") or "origin")
                prev = self.conn.execute(
                    "SELECT milestone_id FROM milestones WHERE arc_id = ? AND kind = ? ORDER BY milestone_id DESC LIMIT 1",
                    (arc_id, sup_kind),
                ).fetchone()
                if prev:
                    supersedes_id = prev["milestone_id"]

            cur = self.conn.execute(
                "INSERT OR IGNORE INTO milestones "
                "(arc_id, event_date, recorded_at, kind, headline, delta, stats_json, sources_json, stances_json, supersedes_milestone_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    arc_id,
                    ev_date,
                    ts,
                    clean["kind"],
                    clean["headline"],
                    clean["delta"],
                    json.dumps(clean["stats"], ensure_ascii=False),
                    json.dumps(sources, ensure_ascii=False),
                    json.dumps(clean["stances"], ensure_ascii=False),
                    supersedes_id,
                ),
            )
            m_id = cur.lastrowid if cur.rowcount > 0 else None
            if cur.rowcount > 0:
                stats_txt = " ".join(f"{s['value']} {s['label']}" for s in clean["stats"])
                stance_txt = " ".join(f"{s['source']} {s['stance']}" for s in clean["stances"])
                self._upsert_fts(
                    doc_type="milestone",
                    doc_id=str(m_id),
                    arc_id=arc_id,
                    event_date=ev_date,
                    title=clean["headline"],
                    body=f"{clean['delta']} {stance_txt}".strip(),
                    entities=" ".join(clean["entities"]),
                    stats=stats_txt,
                )

        cnt = self.conn.execute("SELECT COUNT(*) FROM milestones WHERE arc_id = ?", (arc_id,)).fetchone()[0]
        short_state = _truncate_words(clean["delta"] or clean["headline"], 30) if clean["headline"] else (arc_row["current_state"] if arc_row else "")
        self.conn.execute(
            "UPDATE arcs SET milestone_count = ?, current_state = ? WHERE arc_id = ?",
            (cnt, short_state, arc_id),
        )
        self._upsert_fts(
            doc_type="arc",
            doc_id=arc_id,
            arc_id=arc_id,
            event_date=ev_date,
            title=title_to_use + " " + " ".join(aliases),
            body=f"{synopsis_prev} {short_state}".strip(),
            entities=" ".join(entities_all),
            stats="",
        )
        if commit:
            self.conn.commit()
            self._sync_mirror()
        return {"accepted": True, "arc_id": arc_id, "milestone_id": m_id, "promoted": True, "urls_added": urls_added}

    def save_dispatch(
        self,
        story: dict[str, Any],
        *,
        issue_date: str = "",
        tags: list[str] | None = None,
        arc_title: str = "",
        entities: list[str] | None = None,
        timestamp_iso: str | None = None,
        commit: bool = True,
    ) -> dict[str, Any]:
        """Save a dispatch's concise plain-text evidence, stats, and canonical links for later recall."""
        ok, reason, clean = self._passes_firewall(story, require_source=False)
        if not ok:
            self.rejected_writes.append({"id": str(story.get("id") or _strip_html(str(story.get("headline") or ""))), "reason": reason})
            raise ValueError(f"Dispatch rejected by memory firewall: {reason}")
        if not clean["headline"]:
            raise ValueError("Cannot save a dispatch without a headline.")

        now_iso = _utc_now_iso(timestamp_iso)
        clean_date = (issue_date or now_iso[:10])[:10]
        clean_tags = sorted({str(t).strip().lower()[:32] for t in (tags or []) if t and str(t).strip()})
        merged_entities = sorted(set(clean["entities"]) | {_strip_html(str(e))[:60] for e in (entities or []) if str(e).strip()})

        effective_arc_title = _strip_html(arc_title or str(story.get("arc") or ""))[:140]
        arc_id = str(story.get("arc_id") or "").strip()
        if effective_arc_title:
            arc_res = self.record_event(
                {
                    "arc_title": effective_arc_title,
                    "arc_id": arc_id,
                    "headline": clean["headline"],
                    "delta": _truncate_words(clean["delta"], 60),
                    "rubric": clean["rubric"],
                    "stats": clean["stats"],
                    "sources": clean["sources"],
                    "entities": merged_entities,
                    "kind": str(story.get("kind") or "update"),
                },
                date_iso=f"{clean_date}T08:00:00Z" if len(clean_date) == 10 else now_iso,
                commit=False,
            )
            if arc_res.get("accepted"):
                arc_id = str(arc_res.get("arc_id") or "")

        primary_hash = canonical_url_hash(clean["sources"][0]["url"]) if clean["sources"] else ""
        norm_hl = _norm_text(clean["headline"])

        existing = None
        for row in self.conn.execute("SELECT * FROM saved_dispatches").fetchall():
            row_sources = json.loads(row["sources_json"])
            row_hash = canonical_url_hash(row_sources[0]["url"]) if row_sources else ""
            if (primary_hash and row_hash == primary_hash) or _norm_text(row["headline"]) == norm_hl:
                existing = row
                break

        if existing is not None:
            sid = existing["id"]
            rubric = clean["rubric"] or existing["rubric"]
            tldr = clean["delta"] or existing["tldr"]
            why = clean["why"] or existing["why"]
            stats = clean["stats"] or json.loads(existing["stats_json"])
            sources = clean["sources"] or json.loads(existing["sources_json"])
            arc_id = arc_id or existing["arc_id"]
            merged_tags = sorted(set(json.loads(existing["tags_json"])) | set(clean_tags))
            merged_entities = sorted(set(json.loads(existing["entities_json"])) | set(merged_entities))
        else:
            sid = f"saved-{uuid.uuid4().hex[:8]}"
            rubric = clean["rubric"]
            tldr = clean["delta"]
            why = clean["why"]
            stats = clean["stats"]
            sources = clean["sources"]
            merged_tags = clean_tags

        self.conn.execute(
            "INSERT OR REPLACE INTO saved_dispatches "
            "(id, headline, rubric, tldr, why, stats_json, sources_json, entities_json, tags_json, arc_id, issue_date, saved_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                sid,
                clean["headline"],
                rubric,
                tldr,
                why,
                json.dumps(stats, ensure_ascii=False),
                json.dumps(sources, ensure_ascii=False),
                json.dumps(merged_entities, ensure_ascii=False),
                json.dumps(merged_tags, ensure_ascii=False),
                arc_id,
                clean_date,
                now_iso,
            ),
        )
        stats_txt = " ".join(f"{s['value']} {s['label']}" for s in stats)
        self._upsert_fts(
            doc_type="saved",
            doc_id=sid,
            arc_id=arc_id,
            event_date=clean_date,
            title=clean["headline"],
            body=f"{tldr} {why} {' '.join(merged_tags)}".strip(),
            entities=" ".join(merged_entities),
            stats=stats_txt,
        )
        if commit:
            self.conn.commit()
            self._sync_mirror()

        return {
            "id": sid,
            "headline": clean["headline"],
            "rubric": rubric,
            "tldr": tldr,
            "why": why,
            "stats": stats,
            "sources": sources,
            "entities": merged_entities,
            "arc_id": arc_id,
            "tags": merged_tags,
            "issue_date": clean_date,
            "saved_at": now_iso,
        }

    def run_lifecycle(self, as_of_iso: str, *, commit: bool = True) -> dict[str, int]:
        """Tier 1 deterministic lifecycle + Tier 2 lazy non-destructive rolling compaction."""
        now_dt = _parse_iso(as_of_iso)
        dormant_cut = (now_dt - dt.timedelta(days=DORMANT_IDLE_DAYS)).isoformat().replace("+00:00", "Z")
        archive_cut = (now_dt - dt.timedelta(days=ARCHIVE_IDLE_DAYS)).isoformat().replace("+00:00", "Z")
        seen_cut = (now_dt - dt.timedelta(days=SEEN_TTL_DAYS)).isoformat().replace("+00:00", "Z")

        cur_d = self.conn.execute(
            "UPDATE arcs SET status = 'dormant' WHERE status = 'active' AND last_milestone_at < ?",
            (dormant_cut,),
        )
        cur_a = self.conn.execute(
            "UPDATE arcs SET status = 'archived' WHERE status = 'dormant' AND last_milestone_at < ?",
            (archive_cut,),
        )
        cur_s = self.conn.execute("DELETE FROM seen_items WHERE seen_at < ?", (seen_cut,))
        cur_dig = self.conn.execute("DELETE FROM digested_sources WHERE digested_at < ?", (seen_cut,))
        stories_compacted = self.compact_stories(as_of_iso)

        compacted = 0
        for arc in self.conn.execute("SELECT * FROM arcs").fetchall():
            uncompacted = self.conn.execute(
                "SELECT * FROM milestones WHERE arc_id = ? AND milestone_id > ? ORDER BY event_date ASC, milestone_id ASC",
                (arc["arc_id"], arc["compacted_through_id"]),
            ).fetchall()
            if len(uncompacted) >= COMPACT_THRESHOLD:
                all_ms = self.conn.execute(
                    "SELECT * FROM milestones WHERE arc_id = ? ORDER BY event_date ASC, milestone_id ASC",
                    (arc["arc_id"],),
                ).fetchall()
                origin = next((m for m in all_ms if m["kind"] == "origin"), all_ms[0])
                revs = [m for m in all_ms if m["kind"] == "reversal"]
                latest = all_ms[-1]
                parts = [f"Started {origin['event_date']}: {_truncate_words(origin['headline'], 11)}"]
                if revs:
                    parts.append(f"Turn {revs[-1]['event_date']}: {_truncate_words(revs[-1]['headline'], 11)}")
                parts.append(f"{len(all_ms)} updates through {latest['event_date']}.")
                synopsis = _truncate_words(" ".join(parts), 45)
                current_state = _truncate_words(latest["delta"] or latest["headline"], 30)
                last_folded_id = uncompacted[-2]["milestone_id"]
                self.conn.execute(
                    "UPDATE arcs SET synopsis_compact = ?, current_state = ?, compacted_through_id = ? WHERE arc_id = ?",
                    (synopsis, current_state, last_folded_id, arc["arc_id"]),
                )
                aliases = json.loads(arc["aliases_json"])
                self._upsert_fts(
                    doc_type="arc",
                    doc_id=arc["arc_id"],
                    arc_id=arc["arc_id"],
                    event_date=latest["event_date"],
                    title=arc["title"] + " " + " ".join(aliases),
                    body=f"{synopsis} {current_state}".strip(),
                    entities=" ".join(json.loads(arc["entities_json"])),
                    stats="",
                )
                compacted += 1

        if commit:
            self.conn.commit()
            self._sync_mirror()
        return {
            "dormant_moved": cur_d.rowcount,
            "archived_moved": cur_a.rowcount,
            "seen_pruned": cur_s.rowcount,
            "digested_pruned": cur_dig.rowcount,
            "arcs_compacted": compacted,
            "stories_compacted": stories_compacted,
        }

    def match_arc(
        self,
        *,
        headline: str,
        text: str = "",
        entities: list[str] | None = None,
        rubric: str = "",
        as_of_iso: str | None = None,
    ) -> dict[str, Any]:
        """Match an incoming story against active & dormant arcs via aliases + entities + FTS5 + decay."""
        cand_ents = {e.strip().lower() for e in (entities or []) if e.strip()}
        cand_low = f"{headline} {text}".lower()
        cand_toks = set(_norm_tokens(f"{headline} {text}"))
        as_of_dt = _parse_iso(as_of_iso) if as_of_iso else dt.datetime.now(dt.timezone.utc)

        fts_arc_scores: dict[str, float] = {}
        fq = _fts_query_str(cand_toks)
        if fq:
            for r in self.conn.execute(
                "SELECT arc_id, bm25(memory_fts) AS rank FROM memory_fts WHERE memory_fts MATCH ? AND arc_id != '' LIMIT 30",
                (fq,),
            ).fetchall():
                bm = max(0.0, -float(r["rank"]))
                fts_arc_scores[r["arc_id"]] = max(fts_arc_scores.get(r["arc_id"], 0.0), bm)

        arcs = self.conn.execute("SELECT * FROM arcs WHERE status IN ('active', 'dormant')").fetchall()
        scored: list[tuple[float, str, str, dict[str, float]]] = []
        for arc in arcs:
            arc_id = arc["arc_id"]
            arc_title_low = arc["title"].lower()
            aliases = [a.lower() for a in json.loads(arc["aliases_json"])]
            arc_ents = {e.lower() for e in json.loads(arc["entities_json"])}

            alias_score = 0.0
            if arc_title_low and arc_title_low in cand_low:
                alias_score = 6.0
            elif any(al and al in cand_low for al in aliases):
                alias_score = 5.0
            else:
                for al in aliases:
                    al_toks = set(_norm_tokens(al))
                    if len(al_toks) >= 2 and len(al_toks & cand_toks) / len(al_toks) >= 0.65:
                        alias_score = max(alias_score, 4.0)

            ent_overlap = len(cand_ents & arc_ents)
            ent_jaccard = _jaccard(cand_ents, arc_ents)
            ent_score = (ent_overlap * 2.2) + (ent_jaccard * 3.0)
            fts_score = min(4.0, fts_arc_scores.get(arc_id, 0.0) * 0.45)

            # Require real entity or alias signal — prevent unrelated stories from merging on generic words
            if alias_score == 0.0 and ent_overlap == 0:
                continue

            age_days = max(0.0, (as_of_dt - _parse_iso(arc["last_milestone_at"])).total_seconds() / 86400.0)
            recency_mult = 0.80 + 0.25 * math.exp(-age_days / 45.0)
            rubric_bonus = 0.5 if (rubric and arc["rubric"] == rubric.upper()) else 0.0
            total = (alias_score + ent_score + fts_score + rubric_bonus) * recency_mult
            scored.append((total, arc_id, arc["status"], {"alias": alias_score, "ent": ent_score, "fts": fts_score}))

        scored.sort(key=lambda x: x[0], reverse=True)
        if not scored:
            return {"arc_id": None, "confidence": "new", "score": 0.0, "candidates": []}
        top_score, top_id, top_status, parts = scored[0]
        if top_score >= 4.2:
            conf = "high"
        elif top_score >= 2.6:
            conf = "medium"
        else:
            return {"arc_id": None, "confidence": "new", "score": round(top_score, 2), "candidates": []}
        return {
            "arc_id": top_id,
            "status": top_status,
            "confidence": conf,
            "score": round(top_score, 2),
            "parts": parts,
            "candidates": [{"arc_id": aid, "score": round(sc, 2), "status": st} for sc, aid, st, _ in scored[:3]],
        }

    def _arc_row_to_dict(self, arc: sqlite3.Row) -> dict[str, Any]:
        ms_rows = self.conn.execute(
            "SELECT * FROM milestones WHERE arc_id = ? ORDER BY event_date ASC, milestone_id ASC",
            (arc["arc_id"],),
        ).fetchall()
        milestones = [
            {
                "milestone_id": m["milestone_id"],
                "date": m["event_date"],
                "event_date": m["event_date"],
                "kind": m["kind"],
                "headline": m["headline"],
                "delta": m["delta"],
                "stats": json.loads(m["stats_json"]),
                "stances": json.loads(m["stances_json"]),
                "sources": json.loads(m["sources_json"]),
                "supersedes_milestone_id": m["supersedes_milestone_id"],
            }
            for m in ms_rows
        ]
        return {
            "arc_id": arc["arc_id"],
            "title": arc["title"],
            "rubric": arc["rubric"],
            "status": arc["status"],
            "aliases": json.loads(arc["aliases_json"]),
            "entities": json.loads(arc["entities_json"]),
            "synopsis_compact": arc["synopsis_compact"],
            "current_state": arc["current_state"],
            "open_questions": arc["open_questions"],
            "milestone_count": arc["milestone_count"],
            "compacted_through_id": arc["compacted_through_id"],
            "created_at": arc["created_at"],
            "updated_at": arc["updated_at"],
            "last_milestone_at": arc["last_milestone_at"],
            "milestones": milestones,
        }

    def _saved_row_to_dict(self, s: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": s["id"],
            "headline": s["headline"],
            "rubric": s["rubric"],
            "tldr": s["tldr"],
            "why": s["why"],
            "stats": json.loads(s["stats_json"]),
            "sources": json.loads(s["sources_json"]),
            "entities": json.loads(s["entities_json"]),
            "arc_id": s["arc_id"],
            "tags": json.loads(s["tags_json"]),
            "issue_date": s["issue_date"],
            "saved_at": s["saved_at"],
        }

    def list_arcs(self, *, status: str = "active") -> list[dict[str, Any]]:
        want = (status or "active").lower()
        if want == "all":
            rows = self.conn.execute("SELECT * FROM arcs ORDER BY updated_at DESC").fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM arcs WHERE LOWER(status) = ? ORDER BY updated_at DESC",
                (want,),
            ).fetchall()
        return [self._arc_row_to_dict(r) for r in rows]

    def get_arc_view(self, arc_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM arcs WHERE arc_id = ?", (arc_id,)).fetchone()
        return self._arc_row_to_dict(row) if row else None

    def recall(
        self,
        query: str = "",
        *,
        kind: str = "all",
        as_of_date: str | None = None,
        mode: str = "auto",
        limit: int = 10,
        date_from: str = "",
        date_to: str = "",
    ) -> dict[str, Any]:
        """Hybrid bi-temporal recall: FTS5 BM25 + concept expansion + exact literal boost."""
        want_kind = (kind or "all").lower()
        cap = max(1, min(50, int(limit or 10)))
        last_seen = self._get_meta("last_seen_at", "")
        if want_kind not in HISTORY_KINDS:
            raise ValueError(f"'kind' must be one of: {', '.join(HISTORY_KINDS)}.")
        day_from = parse_day(date_from, field="date_from")
        day_to = parse_day(date_to, field="date_to")
        cutoff = str(as_of_date or "")[:10]
        delivered = (
            search_stories(
                self.load_stories(),
                query,
                date_from=day_from,
                date_to=min(d for d in (day_to, cutoff) if d) if (day_to or cutoff) else "",
                limit=cap,
            )
            if want_kind in ("all", "delivered")
            else []
        )

        if not query.strip():
            saved_out = (
                [self._saved_row_to_dict(r) for r in self.conn.execute("SELECT * FROM saved_dispatches ORDER BY saved_at DESC LIMIT ?", (cap,)).fetchall()]
                if want_kind in ("all", "saved")
                else []
            )
            arc_out = self.list_arcs(status="all")[:cap] if want_kind in ("all", "arcs") else []
            return {
                "query": query,
                "as_of_date": as_of_date,
                "last_seen_at": last_seen,
                "saved_dispatches": saved_out,
                "story_arcs": arc_out,
                "delivered_stories": delivered,
                "hits": [],
            }

        raw_toks, expanded = _expand_query_terms(query)
        all_terms = set(raw_toks) | expanded
        exact_lits = _extract_exact_literals(query)
        fq = _fts_query_str(all_terms)
        is_reversal_q = mode == "reversal" or bool(re.search(r"\b(dissent|changed|mind|revers|shifted|flipped)\b", query.lower()))
        is_current_q = (mode == "current") and not as_of_date

        fts_scores: dict[tuple[str, str], float] = {}
        if fq:
            for r in self.conn.execute(
                "SELECT doc_type, doc_id, bm25(memory_fts) AS rank FROM memory_fts WHERE memory_fts MATCH ? LIMIT 80",
                (fq,),
            ).fetchall():
                fts_scores[(r["doc_type"], r["doc_id"])] = max(0.0, -float(r["rank"]))

        max_date_row = self.conn.execute("SELECT MAX(event_date) AS md FROM milestones").fetchone()
        ref_date = dt.date.fromisoformat(max_date_row["md"]) if (max_date_row and max_date_row["md"]) else dt.date.today()

        ranked_hits: list[tuple[float, dict[str, Any]]] = []
        arc_scores: dict[str, float] = {}
        saved_scores: list[tuple[float, dict[str, Any]]] = []

        # Score milestones
        ms_sql = "SELECT * FROM milestones"
        ms_params: list[Any] = []
        if as_of_date:
            ms_sql += " WHERE event_date <= ?"
            ms_params.append(as_of_date[:10])
        for m in self.conn.execute(ms_sql, ms_params).fetchall():
            mid = str(m["milestone_id"])
            arc = self.conn.execute("SELECT title, aliases_json, entities_json FROM arcs WHERE arc_id = ?", (m["arc_id"],)).fetchone()
            arc_entities = json.loads(arc["entities_json"]) if arc else []
            arc_meta = f"{arc['title']} {' '.join(json.loads(arc['aliases_json']))} {' '.join(arc_entities)}" if arc else ""
            hl_low = m["headline"].lower()
            own_blob = f"{m['headline']} {m['delta']} {m['stats_json']} {m['stances_json']}".lower()
            blob = f"{own_blob} {arc_meta}".lower()
            blob_toks = set(_norm_tokens(blob))
            hl_toks = set(_norm_tokens(hl_low))

            sc = fts_scores.get(("milestone", mid), 0.0) * 1.4
            for lit in exact_lits:
                if lit in own_blob:
                    sc += 8.0
                elif lit in blob:
                    sc += 4.0
            for tok in raw_toks:
                if tok in hl_toks or tok in hl_low:
                    sc += 3.5
                elif tok in own_blob:
                    sc += 2.2
                elif tok in blob_toks or tok in blob:
                    sc += 1.0
            for exp in expanded:
                if exp not in raw_toks and (exp in blob_toks or exp in blob):
                    sc += 0.9

            if sc <= 0:
                continue

            if is_reversal_q and (m["kind"] == "reversal" or (m["stances_json"] != "[]" and ("bullish" in blob or "dissent" in blob or "cautious" in blob))):
                sc += 3.0
            if is_current_q:
                try:
                    days_from_ref = max(0.0, (ref_date - dt.date.fromisoformat(m["event_date"])).days)
                except ValueError:
                    days_from_ref = 0.0
                sc += 2.5 * math.exp(-days_from_ref / 30.0)
                if m["kind"] == "origin":
                    cnt = self.conn.execute("SELECT COUNT(*) FROM milestones WHERE arc_id = ?", (m["arc_id"],)).fetchone()[0]
                    if cnt > 1:
                        sc *= 0.85
            elif as_of_date:
                try:
                    days_before = max(0.0, (dt.date.fromisoformat(as_of_date[:10]) - dt.date.fromisoformat(m["event_date"])).days)
                except ValueError:
                    days_before = 0.0
                sc += 1.2 * math.exp(-days_before / 30.0)

            arc_scores[m["arc_id"]] = max(arc_scores.get(m["arc_id"], 0.0), sc)
            if want_kind in ("all", "arcs"):
                ranked_hits.append((sc, {
                    "doc_type": "milestone",
                    "arc_id": m["arc_id"],
                    "event_date": m["event_date"],
                    "kind": m["kind"],
                    "headline": m["headline"],
                    "delta": m["delta"],
                    "entities": arc_entities,
                    "stats": json.loads(m["stats_json"]),
                    "stances": json.loads(m["stances_json"]),
                    "sources": json.loads(m["sources_json"]),
                }))

        # Score saved dispatches
        if want_kind in ("all", "saved"):
            sv_sql = "SELECT * FROM saved_dispatches"
            sv_params: list[Any] = []
            if as_of_date:
                sv_sql += " WHERE issue_date <= ?"
                sv_params.append(as_of_date[:10])
            for s in self.conn.execute(sv_sql, sv_params).fetchall():
                hl_low = s["headline"].lower()
                blob = f"{s['headline']} {s['tldr']} {s['why']} {s['stats_json']} {s['tags_json']} {s['entities_json']}".lower()
                sc = fts_scores.get(("saved", s["id"]), 0.0) * 1.2
                for lit in exact_lits:
                    if lit in blob:
                        sc += 7.5
                for tok in raw_toks:
                    if tok in hl_low:
                        sc += 3.0
                    elif tok in blob:
                        sc += 1.8
                for exp in expanded:
                    if exp not in raw_toks and exp in blob:
                        sc += 0.7
                if sc > 0:
                    sv_dict = self._saved_row_to_dict(s)
                    saved_scores.append((sc, sv_dict))
                    ranked_hits.append((sc, {
                        "doc_type": "saved",
                        "id": sv_dict["id"],
                        "arc_id": sv_dict["arc_id"],
                        "event_date": sv_dict["issue_date"],
                        "headline": sv_dict["headline"],
                        "delta": sv_dict["tldr"],
                        "entities": sv_dict["entities"],
                        "stats": sv_dict["stats"],
                        "sources": sv_dict["sources"],
                    }))

        # Include arc-level title/alias matches when want_kind in ("all", "arcs")
        if want_kind in ("all", "arcs"):
            for arc in self.conn.execute("SELECT * FROM arcs").fetchall():
                aid = arc["arc_id"]
                meta_blob = f"{arc['title']} {' '.join(json.loads(arc['aliases_json']))} {' '.join(json.loads(arc['entities_json']))}".lower()
                sc = fts_scores.get(("arc", aid), 0.0)
                for tok in raw_toks:
                    if tok in meta_blob:
                        sc += 2.0
                if sc > 0:
                    arc_scores[aid] = max(arc_scores.get(aid, 0.0), sc)

        ranked_hits.sort(key=lambda x: x[0], reverse=True)
        saved_scores.sort(key=lambda x: x[0], reverse=True)
        top_arcs = []
        if want_kind in ("all", "arcs"):
            for aid, _ in sorted(arc_scores.items(), key=lambda kv: kv[1], reverse=True)[:cap]:
                v = self.get_arc_view(aid)
                if v:
                    top_arcs.append(v)

        return {
            "query": query,
            "as_of_date": as_of_date,
            "last_seen_at": last_seen,
            "saved_dispatches": [item for _, item in saved_scores[:cap]],
            "story_arcs": top_arcs,
            "delivered_stories": delivered,
            "hits": [item for _, item in ranked_hits[:cap]],
        }

    # --- UX-Aligned Depth Context Packagers (Brief -> Editorial -> Go Deeper) ---

    def get_hot_roster(self, *, max_arcs: int = 15) -> list[dict[str, Any]]:
        """Stage 1 Hot Arc Roster — stably sorted by `(created_at, arc_id)` for prompt caching."""
        rows = self.conn.execute(
            "SELECT arc_id, title, entities_json, last_milestone_at, current_state FROM arcs "
            "WHERE status = 'active' ORDER BY created_at ASC, arc_id ASC LIMIT ?",
            (max_arcs,),
        ).fetchall()
        return [
            {
                "arc_id": r["arc_id"],
                "title": r["title"],
                "entities": json.loads(r["entities_json"])[:3],
                "last_date": r["last_milestone_at"][:10],
                "state": _truncate_words(r["current_state"], 12),
            }
            for r in rows
        ]

    def get_issue_context(self, *, depth: str, matched_arc_ids: list[str]) -> dict[str, Any]:
        """Whole-issue context slice sized to `brief` (state only), `editorial` (synopsis + last 2), or `in-depth`."""
        norm_depth = depth.lower().strip()
        items: list[dict[str, Any]] = []
        for aid in matched_arc_ids:
            arc = self.conn.execute("SELECT * FROM arcs WHERE arc_id = ?", (aid,)).fetchone()
            if not arc:
                continue
            if norm_depth == "brief":
                items.append({
                    "arc_id": aid,
                    "title": arc["title"],
                    "last_date": arc["last_milestone_at"][:10],
                    "current_state": _truncate_words(arc["current_state"], 22),
                })
            elif norm_depth == "editorial":
                last2 = self.conn.execute(
                    "SELECT event_date, kind, headline, delta FROM milestones WHERE arc_id = ? "
                    "ORDER BY event_date DESC, milestone_id DESC LIMIT 2",
                    (aid,),
                ).fetchall()
                items.append({
                    "arc_id": aid,
                    "title": arc["title"],
                    "last_date": arc["last_milestone_at"][:10],
                    "synopsis": arc["synopsis_compact"],
                    "current_state": arc["current_state"],
                    "recent_milestones": [
                        {"date": m["event_date"], "kind": m["kind"], "delta": _truncate_words(m["delta"], 20)}
                        for m in reversed(last2)
                    ],
                })
            else:
                items.append(self.get_story_go_deeper_context(arc_id=aid))
        return {"depth": norm_depth, "arcs": items}

    def get_story_go_deeper_context(
        self,
        *,
        arc_id: str | None = None,
        headline: str = "",
        entities: list[str] | None = None,
        query: str = "",
    ) -> dict[str, Any]:
        """Single-story zoom payload for the `Brief -> Editorial -> Go Deeper` UX."""
        if not arc_id:
            q = query or f"{headline} {' '.join(entities or [])}"
            hits = self.recall(q, limit=2)["hits"]
            saved = [h for h in hits if h["doc_type"] == "saved"][:2]
            if not saved:
                q_ents = {e.lower() for e in (entities or [])}
                for s in self.conn.execute("SELECT * FROM saved_dispatches ORDER BY saved_at DESC LIMIT 10").fetchall():
                    if q_ents & {e.lower() for e in json.loads(s["entities_json"])}:
                        saved.append({
                            "id": s["id"],
                            "headline": s["headline"],
                            "issue_date": s["issue_date"],
                            "stats": json.loads(s["stats_json"])[:2],
                            "sources": json.loads(s["sources_json"])[:1],
                        })
                        if len(saved) >= 2:
                            break
            return {
                "mode": "go_deeper_non_arc",
                "arc_id": None,
                "related_saved": saved,
                "related_entities": (entities or [])[:5],
            }

        arc = self.conn.execute("SELECT * FROM arcs WHERE arc_id = ?", (arc_id,)).fetchone()
        if not arc:
            return {"mode": "go_deeper_missing", "arc_id": arc_id, "related_saved": []}

        all_ms = self.conn.execute(
            "SELECT * FROM milestones WHERE arc_id = ? ORDER BY event_date ASC, milestone_id ASC",
            (arc_id,),
        ).fetchall()
        anchors = [m for m in all_ms if m["kind"] in ("origin", "reversal")]
        tail = all_ms[-5:]
        picked_map: dict[int, sqlite3.Row] = {}
        for m in anchors + tail:
            picked_map[m["milestone_id"]] = m
        picked = [picked_map[k] for k in sorted(picked_map)]

        stances: list[dict[str, str]] = []
        for m in all_ms:
            for st in json.loads(m["stances_json"]):
                stances.append({"date": m["event_date"], "source": st["source"], "stance": st["stance"]})

        saved_rows = self.conn.execute(
            "SELECT headline, issue_date, stats_json, sources_json FROM saved_dispatches WHERE arc_id = ? ORDER BY saved_at DESC LIMIT 2",
            (arc_id,),
        ).fetchall()
        return {
            "mode": "go_deeper_arc",
            "arc_id": arc_id,
            "title": arc["title"],
            "status": arc["status"],
            "synopsis": arc["synopsis_compact"],
            "current_state": arc["current_state"],
            "milestones": [
                {
                    "date": m["event_date"],
                    "kind": m["kind"],
                    "headline": m["headline"],
                    "delta": _truncate_words(m["delta"], 22),
                    "url": (json.loads(m["sources_json"])[:1] or [{}])[0].get("url", ""),
                }
                for m in picked
            ],
            "stances": stances,
            "saved_evidence": [
                {
                    "date": s["issue_date"],
                    "headline": s["headline"],
                    "stats": json.loads(s["stats_json"])[:2],
                    "url": (json.loads(s["sources_json"])[:1] or [{}])[0].get("url", ""),
                }
                for s in saved_rows
            ],
        }

    def _resolve_arc_row(self, ref: str) -> sqlite3.Row | None:
        raw = str(ref or "").strip()
        if not raw:
            return None
        row = self.conn.execute("SELECT * FROM arcs WHERE arc_id = ?", (raw,)).fetchone()
        if row is not None:
            return row
        slug = _slugify(raw)
        if slug and slug != raw:
            row = self.conn.execute("SELECT * FROM arcs WHERE arc_id = ?", (slug,)).fetchone()
            if row is not None:
                return row
        low = raw.lower()
        for cand in self.conn.execute("SELECT * FROM arcs").fetchall():
            if str(cand["title"] or "").strip().lower() == low:
                return cand
            aliases = json.loads(cand["aliases_json"] or "[]")
            if any(str(a).strip().lower() == low for a in aliases):
                return cand
        return None

    def project_arcs_for_render(self, arc_refs: list[str] | set[str]) -> dict[str, dict[str, Any]]:
        """Project referenced Story Arcs into compact v1.1 reader timeline dicts.

        Excludes superseded milestones and sorts remaining milestones forward-chronologically.
        Keys the returned map by the canonical `arc_id` as well as any resolved alias ref
        only via a separate mapping — here we return `{canonical_arc_id: projected_dict}` and
        each dict carries `arc_id`, `title`, `status`, `label`, `milestones`, and `question`.
        """
        projected: dict[str, dict[str, Any]] = {}
        seen_ids: set[str] = set()
        for ref in arc_refs or []:
            row = self._resolve_arc_row(str(ref))
            if row is None:
                continue
            aid = str(row["arc_id"])
            if aid in seen_ids:
                continue
            seen_ids.add(aid)
            ms_rows = self.conn.execute(
                "SELECT milestone_id, event_date, kind, headline, delta "
                "FROM milestones "
                "WHERE arc_id = ? "
                "  AND milestone_id NOT IN ("
                "    SELECT supersedes_milestone_id FROM milestones "
                "    WHERE arc_id = ? AND supersedes_milestone_id IS NOT NULL"
                "  ) "
                "ORDER BY event_date ASC, milestone_id ASC",
                (aid, aid),
            ).fetchall()
            if not ms_rows:
                continue
            milestones: list[dict[str, str]] = []
            for m in ms_rows:
                ev_date = str(m["event_date"] or "")[:10]
                text = str(m["delta"] or "").strip() or str(m["headline"] or "").strip()
                if not text:
                    continue
                milestones.append(
                    {
                        "date": _format_short_date(ev_date),
                        "event_date": ev_date,
                        "text": text,
                    }
                )
            if not milestones:
                continue
            raw_q = str(row["open_questions"] or "").strip()
            top_q = ""
            if raw_q:
                for line in raw_q.splitlines():
                    cleaned_q = line.strip().lstrip("-•* ").strip()
                    if cleaned_q:
                        top_q = cleaned_q
                        break
            projected[aid] = {
                "arc_id": aid,
                "title": str(row["title"] or aid),
                "status": str(row["status"] or "active"),
                "label": _build_arc_label(milestones),
                "milestones": milestones,
                "question": top_q,
            }
        return projected

    def export_json(self) -> dict[str, Any]:
        """Export full memory state in backwards-compatible JSON shape."""
        seen_rows = self.conn.execute(
            "SELECT url_hash, canonical_url, domain, headline, seen_at FROM seen_items ORDER BY seen_at ASC"
        ).fetchall()
        digested_rows = self.conn.execute(
            "SELECT source_hash, source_kind, digested_at FROM digested_sources ORDER BY digested_at ASC"
        ).fetchall()
        saved_rows = self.conn.execute(
            "SELECT * FROM saved_dispatches ORDER BY saved_at ASC"
        ).fetchall()
        arcs = self.list_arcs(status="all")
        return {
            "schema_version": MEMORY_SCHEMA_VERSION,
            "last_seen_at": self._get_meta("last_seen_at", ""),
            "seen_urls": [dict(r) for r in seen_rows],
            "digested_sources": [dict(r) for r in digested_rows],
            "saved_dispatches": [self._saved_row_to_dict(r) for r in saved_rows],
            "story_arcs": arcs,
            "delivered_stories": self.load_stories(),
        }


def _open_store(explicit_path: str | Path | None = None, *, create: bool = True) -> TieredMemoryStore | None:
    db_path, mirror_json = _resolve_paths(explicit_path)
    if not db_path.exists():
        if not create:
            if mirror_json and mirror_json.exists():
                store = TieredMemoryStore(db_path, mirror_json_path=mirror_json)
                store.import_legacy_json(mirror_json)
                return store
            if explicit_path is None and not os.environ.get("BROADSHEET_MEMORY") and LEGACY_MEMORY_JSON_PATH.exists():
                store = TieredMemoryStore(db_path)
                store.import_legacy_json(LEGACY_MEMORY_JSON_PATH)
                return store
            return None
        store = TieredMemoryStore(db_path, mirror_json_path=mirror_json)
        if mirror_json and mirror_json.exists():
            store.import_legacy_json(mirror_json)
        elif explicit_path is None and not os.environ.get("BROADSHEET_MEMORY") and LEGACY_MEMORY_JSON_PATH.exists():
            store.import_legacy_json(LEGACY_MEMORY_JSON_PATH)
        return store
    return TieredMemoryStore(db_path, mirror_json_path=mirror_json)


# ---------------------------------------------------------------------------
# Backwards-compatible module-level API (plus new v2.0 helpers)
# ---------------------------------------------------------------------------

def load_memory(path: str | Path | None = None) -> dict[str, Any]:
    """Load local reading memory as a v1/v2-compatible dict (auto-migrating legacy JSON)."""
    store = _open_store(path, create=False)
    if store is None:
        return _empty_memory()
    with store:
        return store.export_json()


def save_memory(data: dict[str, Any], path: str | Path | None = None) -> Path:
    """Replace local SQLite reading memory from a JSON dict (writes mirror if `.json` path)."""
    db_path, mirror_json = _resolve_paths(path)
    clear_memory(path)
    with TieredMemoryStore(db_path, mirror_json_path=mirror_json) as store:
        store.import_dict(data)
    return mirror_json or db_path


def clear_memory(path: str | Path | None = None) -> bool:
    """Delete local SQLite memory DB (`-wal`/`-shm` included) and any legacy/mirror JSON."""
    db_path, mirror_json = _resolve_paths(path)
    targets = [db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")]
    if mirror_json is not None:
        targets.append(mirror_json)
    elif path is None and not os.environ.get("BROADSHEET_MEMORY"):
        targets.append(LEGACY_MEMORY_JSON_PATH)
    removed = False
    for t in targets:
        if t.exists():
            t.unlink()
            removed = True
    return removed


def filter_unseen_urls(
    urls: list[str],
    *,
    memory_path: str | Path | None = None,
) -> dict[str, list[str]]:
    """Split input URLs into unseen vs already-seen based on canonical URL hashes."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return {"unseen": [u for u in urls if canonical_url_hash(u)], "seen": []}
    unseen: list[str] = []
    seen: list[str] = []
    with store:
        for raw_url in urls:
            h = canonical_url_hash(raw_url)
            if not h:
                continue
            r = store.is_seen_or_duplicate(raw_url)
            if r["seen"]:
                seen.append(raw_url)
            else:
                unseen.append(raw_url)
    return {"unseen": unseen, "seen": seen}


def drop_seen_stories(
    bundle: dict[str, Any],
    *,
    memory_path: str | Path | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Drop stories whose every article link was already read. Returns (bundle, dropped headlines).

    A story with any new link stays, because that link may be an update. Bare homepages don't
    count either way: a newsletter can cite the same homepage in every issue.
    """

    def _article_urls(item: dict[str, Any]) -> list[str]:
        cleaned = [unwrap_url(str(lk.get("url") or "")) for lk in item.get("links") or [] if isinstance(lk, dict)]
        return [u for u in cleaned if canonical_url_hash(u) and urlsplit(u).path.strip("/")]

    def _all_seen(item: dict[str, Any]) -> bool:
        urls = _article_urls(item)
        return bool(urls) and not filter_unseen_urls(urls, memory_path=memory_path)["unseen"]

    def _renumber(story: dict[str, Any], number: int) -> dict[str, Any]:
        # Citations in the story's HTML are keyed "issue:story:link", so they must move with it.
        out = {**story, "number": str(number)}
        for key, value in story.items():
            if key.endswith("_html") and isinstance(value, str):
                out[key] = re.sub(r'(data-cite-ref="[^":]*:)[^":]*(:)', rf"\g<1>{number}\g<2>", value)
        return out

    dropped: list[str] = []
    editions: list[dict[str, Any]] = []
    for ed in bundle.get("editions") or []:
        kept: list[dict[str, Any]] = []
        for st in ed.get("stories") or []:
            if _all_seen(st):
                dropped.append(_strip_html(str(st.get("headline") or "")))
                continue
            kept.append(_renumber(st, len(kept) + 1))
        # The source list credits each link to the first story that cites it, so rebuild it:
        # a dropped story may have held the credit for a link that a kept story also uses.
        story_numbers = {str(st.get("number")) for st in ed.get("stories") or []}
        by_url: dict[str, dict[str, Any]] = {}
        for st in kept:
            for lk in st.get("links") or []:
                by_url.setdefault(str(lk.get("url")), {**lk, "story_number": st["number"]})
        for src in ed.get("sources") or []:
            if str(src.get("story_number")) not in story_numbers:
                by_url.setdefault(str(src.get("url")), src)
        sources = list(by_url.values())
        editions.append(
            {
                **ed,
                "stories": kept,
                "story_count": len(kept),
                "sources": sources,
                "source_count": len(sources),
                "total_read_minutes": sum(int(st.get("read_minutes") or 1) for st in kept),
            }
        )
    return {**bundle, "editions": editions}, dropped


def is_seen_or_duplicate(
    url: str,
    headline: str = "",
    *,
    as_of_iso: str | None = None,
    memory_path: str | Path | None = None,
) -> dict[str, Any]:
    """Check both canonical URL hash and 48h syndicated headline similarity."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return {"seen": False, "reason": "new"}
    with store:
        return store.is_seen_or_duplicate(url, headline, as_of_iso=as_of_iso)


def upsert_story_arc(
    title: str,
    *,
    milestone_headline: str = "",
    delta: str = "",
    sources: list[dict[str, Any]] | None = None,
    rubric: str = "",
    date_iso: str = "",
    status: str = "active",
    kind: str = "update",
    entities: list[str] | None = None,
    aliases: list[str] | None = None,
    stances: list[dict[str, str]] | None = None,
    memory_path: str | Path | None = None,
    timestamp_iso: str | None = None,
) -> dict[str, Any]:
    """Create or update a living Story Arc and optionally append a bi-temporal milestone."""
    clean_title = _strip_html(title)[:140]
    if not clean_title:
        raise ValueError("Story Arc title must be non-empty.")
    ts = _utc_now_iso(f"{date_iso}T08:00:00Z" if date_iso and len(date_iso) == 10 else (date_iso or timestamp_iso))
    store = _open_store(memory_path, create=True)
    assert store is not None
    with store:
        res = store.record_event(
            {
                "arc_title": clean_title,
                "headline": milestone_headline,
                "delta": delta,
                "sources": sources or [],
                "rubric": rubric,
                "status": status,
                "kind": kind,
                "entities": entities or [],
                "aliases": aliases or [],
                "stances": stances or [],
            },
            date_iso=ts,
        )
        if not res.get("accepted"):
            raise ValueError(f"Story Arc write rejected by memory firewall: {res.get('reason')}")
        arc = store.get_arc_view(str(res["arc_id"]))
        assert arc is not None
        return arc


def list_story_arcs(
    *,
    status: str = "active",
    memory_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List local Story Arcs filtered by status (`active`, `dormant`, `resolved`, `archived`, or `all`)."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return []
    with store:
        return store.list_arcs(status=status)


def filter_undigested_sources(
    source_ids: list[str] | tuple[str, ...],
    *,
    source_kind: str = "gmail",
    memory_path: str | Path | None = None,
) -> dict[str, list[str]]:
    """Split external source IDs (e.g., Gmail message/thread IDs) into new vs already_digested."""
    store = _open_store(memory_path, create=False)
    if store is None:
        deduped: list[str] = []
        seen_in: set[str] = set()
        for raw_id in source_ids or []:
            sid = str(raw_id or "").strip()
            if sid and sid not in seen_in:
                seen_in.add(sid)
                deduped.append(sid)
        return {"new": deduped, "already_digested": []}
    with store:
        return store.filter_undigested_sources(source_ids, source_kind=source_kind)


def mark_sources_digested(
    source_ids: list[str] | tuple[str, ...],
    *,
    source_kind: str = "gmail",
    memory_path: str | Path | None = None,
    timestamp_iso: str | None = None,
    advance_last_seen: bool = False,
) -> dict[str, Any]:
    """Record one-way hashes of processed external source IDs locally (zero Gmail mutations)."""
    now_iso = _utc_now_iso(timestamp_iso)
    store = _open_store(memory_path, create=True)
    assert store is not None
    with store:
        added = store.record_digested_sources(
            source_ids,
            source_kind=source_kind,
            digested_at=now_iso,
            commit=False,
        )
        lifecycle = store.run_lifecycle(now_iso, commit=False)
        if advance_last_seen:
            store._set_meta("last_seen_at", now_iso, commit=False)
        store.conn.commit()
        store._sync_mirror()
        total_digested = store.conn.execute("SELECT COUNT(*) FROM digested_sources").fetchone()[0]
    db_path, _ = _resolve_paths(memory_path)
    return {
        "memory_path": str(db_path),
        "source_kind": source_kind,
        "digested_sources_added": added,
        "total_digested_sources": total_digested,
        "last_seen_at": now_iso if advance_last_seen else "",
        "lifecycle": lifecycle,
    }


def mark_edition_seen(
    bundle: dict[str, Any],
    *,
    memory_path: str | Path | None = None,
    timestamp_iso: str | None = None,
    source_ids: list[str] | tuple[str, ...] | None = None,
    source_kind: str = "gmail",
    keep_history: bool = True,
) -> dict[str, Any]:
    """Record URLs + headline fingerprints + digested source hashes, update `last_seen_at`, and sync Story Arcs."""
    now_iso = _utc_now_iso(timestamp_iso)
    store = _open_store(memory_path, create=True)
    assert store is not None
    urls_added = 0
    digested_added = 0
    arcs_updated: list[str] = []

    with store:
        for ed in bundle.get("editions") or []:
            if not isinstance(ed, dict):
                continue
            ed_date = str(ed.get("date_iso") or now_iso[:10])[:10]
            ev_ts = f"{ed_date}T08:00:00Z" if len(ed_date) == 10 else now_iso
            for st in ed.get("stories") or []:
                if not isinstance(st, dict):
                    continue
                headline = _strip_html(str(st.get("headline") or ""))[:200]
                clean_links = _clean_sources(st.get("links") or [])
                arc_title = _strip_html(str(st.get("arc") or ""))
                entities = [_strip_html(str(e))[:60] for e in (st.get("entities") or []) if str(e).strip()]
                rubric = str(st.get("rubric") or "")

                if arc_title:
                    res = store.record_event(
                        {
                            "arc_title": arc_title,
                            "headline": headline,
                            "delta": _strip_html(str(st.get("tldr_md") or st.get("tldr_html") or ""))[:360],
                            "rubric": rubric,
                            "stats": st.get("stats") or [],
                            "sources": clean_links,
                            "entities": entities,
                            "kind": str(st.get("kind") or "update"),
                            "stances": st.get("stances") or [],
                        },
                        date_iso=ev_ts,
                        commit=False,
                    )
                    if res.get("accepted"):
                        urls_added += int(res.get("urls_added") or 0)
                        aid = str(res.get("arc_id") or "")
                        if aid and aid not in arcs_updated:
                            arcs_updated.append(aid)
                else:
                    for lk in clean_links:
                        if store.record_seen_url(
                            lk["url"],
                            headline,
                            entities=entities,
                            rubric=rubric,
                            seen_at=now_iso,
                            commit=False,
                        ):
                            urls_added += 1

        if source_ids:
            digested_added = store.record_digested_sources(
                source_ids,
                source_kind=source_kind,
                digested_at=now_iso,
                commit=False,
            )

        stories_recorded = 0
        if keep_history:
            stories_recorded = store.record_stories(stories_from_bundle(bundle, delivered_at=now_iso), now_iso=now_iso)
        else:
            store.clear_stories()

        lifecycle = store.run_lifecycle(now_iso, commit=False)
        store._set_meta("last_seen_at", now_iso, commit=False)
        store.conn.commit()
        store._sync_mirror()
        total_seen = store.conn.execute("SELECT COUNT(*) FROM seen_items").fetchone()[0]
        total_digested = store.conn.execute("SELECT COUNT(*) FROM digested_sources").fetchone()[0]

    db_path, _ = _resolve_paths(memory_path)
    return {
        "memory_path": str(db_path),
        "last_seen_at": now_iso,
        "urls_added": urls_added,
        "total_seen_urls": total_seen,
        "digested_sources_added": digested_added,
        "total_digested_sources": total_digested,
        "arcs_updated": arcs_updated,
        "stories_recorded": stories_recorded,
        "lifecycle": lifecycle,
    }


def save_dispatch(
    story: dict[str, Any],
    *,
    issue_date: str = "",
    tags: list[str] | None = None,
    arc_title: str = "",
    entities: list[str] | None = None,
    memory_path: str | Path | None = None,
    timestamp_iso: str | None = None,
) -> dict[str, Any]:
    """Save a dispatch's concise plain-text evidence, stats, and canonical links for later recall."""
    store = _open_store(memory_path, create=True)
    assert store is not None
    with store:
        return store.save_dispatch(
            story,
            issue_date=issue_date,
            tags=tags,
            arc_title=arc_title,
            entities=entities,
            timestamp_iso=timestamp_iso,
        )


def recall_memory(
    query: str = "",
    *,
    kind: str = "all",
    as_of_date: str | None = None,
    mode: str = "auto",
    limit: int = 10,
    memory_path: str | Path | None = None,
    date_from: str = "",
    date_to: str = "",
) -> dict[str, Any]:
    """Search saved dispatches and bi-temporal Story Arcs using FTS5 BM25 + exact-literal boost."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return {"query": query, "as_of_date": as_of_date, "last_seen_at": "", "saved_dispatches": [], "story_arcs": [], "delivered_stories": [], "hits": []}
    with store:
        return store.recall(
            query, kind=kind, as_of_date=as_of_date, mode=mode, limit=limit, date_from=date_from, date_to=date_to
        )


def clear_story_history(memory_path: str | Path | None = None) -> int:
    """Delete the delivered stories and leave the rest of the reading memory."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return 0
    with store:
        cleared = store.clear_stories()
        store.conn.commit()
        store._sync_mirror()
        return cleared


def get_recent_headlines(memory_path: str | Path | None = None) -> list[dict[str, str]]:
    """Headlines from the week up to the last visit, so the next issue can build on them."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return []
    with store:
        last = store._get_meta("last_seen_at", "")
        if not last:
            return []
        first_day = (_parse_iso(last).date() - dt.timedelta(days=7)).isoformat()
        return recent_headlines([s for s in store.load_stories() if s["issue_date"] >= first_day and s["detail"] == "full"])


def match_story_arc(
    *,
    headline: str,
    text: str = "",
    entities: list[str] | None = None,
    rubric: str = "",
    as_of_iso: str | None = None,
    memory_path: str | Path | None = None,
) -> dict[str, Any]:
    """Match an incoming story against active & dormant Story Arcs."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return {"arc_id": None, "confidence": "new", "score": 0.0, "candidates": []}
    with store:
        return store.match_arc(headline=headline, text=text, entities=entities, rubric=rubric, as_of_iso=as_of_iso)


def register_arc_aliases(
    arc_id: str,
    aliases: list[str],
    *,
    memory_path: str | Path | None = None,
) -> bool:
    """Attach alternate titles/phrases to an existing Story Arc."""
    store = _open_store(memory_path, create=True)
    assert store is not None
    with store:
        return store.register_arc_aliases(arc_id, aliases)


def record_memory_event(
    event: dict[str, Any],
    *,
    date_iso: str | None = None,
    memory_path: str | Path | None = None,
) -> dict[str, Any]:
    """Record a single verified candidate event with 2-hit promotion and write firewall."""
    store = _open_store(memory_path, create=True)
    assert store is not None
    with store:
        return store.record_event(event, date_iso=date_iso)


def get_hot_arc_roster(
    *,
    max_arcs: int = 15,
    memory_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return stably ordered Stage 1 Hot Arc Roster (`active` arcs only, prompt-cacheable)."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return []
    with store:
        return store.get_hot_roster(max_arcs=max_arcs)


def get_issue_memory_context(
    *,
    depth: str = "editorial",
    matched_arc_ids: list[str] | None = None,
    memory_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return depth-adaptive memory slice for an issue (`brief`, `editorial`, or `in-depth`)."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return {"depth": depth, "arcs": []}
    with store:
        return store.get_issue_context(depth=depth, matched_arc_ids=matched_arc_ids or [])


def get_story_go_deeper_context(
    *,
    arc_id: str | None = None,
    headline: str = "",
    entities: list[str] | None = None,
    query: str = "",
    memory_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return single-story zoom payload for Layer 3 (`Go Deeper`)."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return {"mode": "go_deeper_non_arc", "arc_id": arc_id, "related_saved": [], "related_entities": (entities or [])[:5]}
    with store:
        return store.get_story_go_deeper_context(arc_id=arc_id, headline=headline, entities=entities, query=query)


def export_memory_json(memory_path: str | Path | None = None) -> dict[str, Any]:
    """Export current reading memory as a JSON-serializable dict."""
    return load_memory(memory_path)


def import_memory_json(
    data: dict[str, Any],
    *,
    mode: str = "merge",
    memory_path: str | Path | None = None,
) -> dict[str, Any]:
    """Import a JSON reading-memory snapshot into SQLite (`merge` or `replace`)."""
    store = _open_store(memory_path, create=True)
    assert store is not None
    with store:
        return store.import_dict(data, mode=mode)


def project_arcs_for_render(
    arc_refs: list[str] | set[str],
    *,
    memory_path: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Project referenced Story Arcs from SQLite for rendering (empty dict if DB absent)."""
    store = _open_store(memory_path, create=False)
    if store is None:
        return {}
    with store:
        return store.project_arcs_for_render(arc_refs)

