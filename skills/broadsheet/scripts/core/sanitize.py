"""Defense-in-depth HTML fragment and URL sanitizer for Issue Bundle rendering (stdlib only)."""

from __future__ import annotations

import copy
import datetime as dt
import html
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

from .schema import normalize_access, normalize_day

ALLOWED_TAGS = {
    "p",
    "strong",
    "b",
    "em",
    "i",
    "code",
    "a",
    "sup",
    "br",
    "ul",
    "ol",
    "li",
    "span",
}

VOID_TAGS = {"br"}

DROP_CONTENT_TAGS = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "svg",
    "math",
    "noscript",
    "template",
}

ALLOWED_ATTRS: dict[str, set[str]] = {
    "a": {"href", "target", "rel", "class", "title"},
    "sup": {"class", "title", "data-cite-ref"},
    "code": {"class"},
    "span": {"class", "title"},
    "p": {"class"},
}


def is_safe_http_url(url: str) -> bool:
    """Return True only for absolute http:// or https:// URLs with a valid host."""
    if not isinstance(url, str):
        return False
    u = url.strip()
    if not u:
        return False
    try:
        parsed = urlparse(u)
    except Exception:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


class _AllowlistHTMLSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._out: list[str] = []
        self._open_stack: list[str] = []
        self._drop_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in DROP_CONTENT_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth > 0 or t not in ALLOWED_TAGS:
            return

        allowed = ALLOWED_ATTRS.get(t, set())
        cleaned_attrs: list[tuple[str, str]] = []
        has_safe_href = False

        for k, v in attrs:
            key = (k or "").lower()
            if key not in allowed or v is None:
                continue
            val = v.strip()
            if key == "href":
                if not is_safe_http_url(val):
                    continue
                has_safe_href = True
            elif key == "target":
                val = "_blank"
            elif key == "rel":
                val = "noopener noreferrer"
            cleaned_attrs.append((key, val))

        if t == "a" and has_safe_href:
            attr_keys = {k for k, _ in cleaned_attrs}
            if "target" not in attr_keys:
                cleaned_attrs.append(("target", "_blank"))
            if "rel" not in attr_keys:
                cleaned_attrs.append(("rel", "noopener noreferrer"))

        attr_str = "".join(
            f' {k}="{html.escape(v, quote=True)}"' for k, v in cleaned_attrs
        )
        if t in VOID_TAGS:
            self._out.append(f"<{t}{attr_str} />")
        else:
            self._out.append(f"<{t}{attr_str}>")
            self._open_stack.append(t)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in VOID_TAGS and self._drop_depth == 0:
            self._out.append(f"<{t} />")
        elif t in ALLOWED_TAGS and t not in DROP_CONTENT_TAGS and self._drop_depth == 0:
            self.handle_starttag(t, attrs)
            self.handle_endtag(t)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in DROP_CONTENT_TAGS:
            if self._drop_depth > 0:
                self._drop_depth -= 1
            return
        if self._drop_depth > 0 or t not in ALLOWED_TAGS or t in VOID_TAGS:
            return
        if t in self._open_stack:
            while self._open_stack:
                popped = self._open_stack.pop()
                self._out.append(f"</{popped}>")
                if popped == t:
                    break

    def handle_data(self, data: str) -> None:
        if self._drop_depth == 0 and data:
            self._out.append(html.escape(data, quote=False))

    def get_html(self) -> str:
        while self._open_stack:
            self._out.append(f"</{self._open_stack.pop()}>")
        return "".join(self._out)


def sanitize_html_fragment(raw_html: str) -> str:
    """Strip unsafe tags, event handlers, and non-HTTP(S) links from an HTML fragment."""
    if not isinstance(raw_html, str) or not raw_html:
        return ""
    parser = _AllowlistHTMLSanitizer()
    parser.feed(raw_html)
    parser.close()
    return parser.get_html()


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _sanitize_link_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    import re as _re

    cleaned: list[dict[str, Any]] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        url = entry.get("url", "")
        if not is_safe_http_url(url):
            continue
        item = dict(entry)
        item["url"] = url.strip()
        if "index" in item:
            item["index"] = _safe_int(item["index"], default=len(cleaned) + 1)
        if "story_number" in item:
            if item["story_number"] == "In Brief":
                item["story_number"] = "In Brief"
            else:
                sn = _safe_int(item["story_number"], default=0)
                item["story_number"] = str(sn) if sn > 0 else ""
        if "short_name" in item and item["short_name"] is not None:
            item["short_name"] = _re.sub(r"<[^>]+>", "", str(item["short_name"])).strip()[:48]
        if "is_deeper" in item:
            item["is_deeper"] = bool(item["is_deeper"])
        if "access" in item:
            item["access"] = normalize_access(item["access"])
        cleaned.append(item)
    return cleaned


SKIP_REASONS = ("repeat", "promotion", "minor")
MAX_SKIPPED = 60
MAX_DIFFERENCES = 4


def clean_since(raw: Any) -> str:
    """Return a past date and time in UTC, or "" for anything else."""
    try:
        at = dt.datetime.fromisoformat(str(raw or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return ""
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt.timezone.utc)
    at = at.astimezone(dt.timezone.utc)
    return at.strftime("%Y-%m-%dT%H:%M:%SZ") if at <= dt.datetime.now(dt.timezone.utc) else ""


def clean_skipped(raw: Any) -> list[dict[str, str]]:
    """Return what an issue left out, as plain titles, each with a known reason."""
    out: list[dict[str, str]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("reason") not in SKIP_REASONS:
            continue
        title = " ".join(re.sub(r"<[^>]+>", "", str(item.get("title") or "")).split())[:140]
        if title:
            out.append({"title": title, "reason": str(item["reason"])})
    return out[:MAX_SKIPPED]


def clean_coverage(raw: Any) -> dict[str, int]:
    """Return how many feeds and articles an issue was made from, or {} when that isn't known."""
    if not isinstance(raw, dict):
        return {}
    out = {key: min(100_000, _safe_int(raw.get(key))) for key in ("feeds", "failed", "articles", "unchecked")}
    if not (out["feeds"] and out["articles"]):
        return {}
    out["unchecked"] = min(out["unchecked"], out["articles"])
    return out


def _plain_line(raw: Any, limit: int) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", str(raw or "")).split())[:limit]


def clean_differences(raw: Any) -> list[dict[str, str]]:
    """Return what each source says where sources disagree, or [] unless at least two do."""
    out = [
        {"source": _plain_line(item.get("source"), 80), "claim": _plain_line(item.get("claim"), 200)}
        for item in (raw if isinstance(raw, list) else [])
        if isinstance(item, dict)
    ]
    out = [item for item in out if item["source"] and item["claim"]][:MAX_DIFFERENCES]
    return out if len(out) > 1 else []


def sanitize_bundle_for_render(bundle: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of `bundle` with all HTML fragments, URLs, and numeric fields sanitized."""
    import re as _re

    safe = copy.deepcopy(bundle)
    if isinstance(safe.get("source"), dict):
        src_url = safe["source"].get("url", "")
        if src_url and not is_safe_http_url(src_url):
            safe["source"]["url"] = ""

    for ed in safe.get("editions") or []:
        if not isinstance(ed, dict):
            continue
        if "issue_number" in ed:
            ed["issue_number"] = _safe_int(ed["issue_number"], default=1)
        for html_field in ("intro_html", "housekeeping_html"):
            if html_field in ed and isinstance(ed[html_field], str):
                ed[html_field] = sanitize_html_fragment(ed[html_field])
        if "since" in ed:
            ed["since"] = clean_since(ed["since"])
        if "skipped" in ed:
            ed["skipped"] = clean_skipped(ed["skipped"])
        if "coverage" in ed:
            ed["coverage"] = clean_coverage(ed["coverage"])
        if isinstance(ed.get("in_brief"), list):
            clean_brief: list[dict[str, Any]] = []
            for entry in ed["in_brief"]:
                if not isinstance(entry, dict):
                    continue
                text_html = sanitize_html_fragment(str(entry.get("text_html") or ""))
                links = _sanitize_link_entries(entry.get("links") or []) if isinstance(entry.get("links"), list) else []
                if text_html.strip():
                    item: dict[str, Any] = {"text_html": text_html, "links": links}
                    clean_brief.append(item)
            ed["in_brief"] = clean_brief
        if isinstance(ed.get("sources"), list):
            ed["sources"] = _sanitize_link_entries(ed["sources"])
            ed["source_count"] = len(ed["sources"])
        for st_idx, st in enumerate(ed.get("stories") or [], start=1):
            if not isinstance(st, dict):
                continue
            st["number"] = _safe_int(st.get("number"), default=st_idx) or st_idx
            if "correction" in st:
                st["correction"] = _re.sub(r"<[^>]+>", "", str(st["correction"] or "")).strip()[:300]
            if "delta" in st:
                st["delta"] = _plain_line(st["delta"], 400)
            if "differences" in st:
                st["differences"] = clean_differences(st["differences"])
            if "published" in st:
                st["published"] = normalize_day(st["published"])
            if "read_minutes" in st:
                st["read_minutes"] = max(1, _safe_int(st["read_minutes"], default=1))
            for html_field in ("tldr_html", "why_html", "details_html", "deeper_html"):
                if html_field in st and isinstance(st[html_field], str):
                    st[html_field] = sanitize_html_fragment(st[html_field])
            if "arc" in st and st["arc"] is not None:
                st["arc"] = _re.sub(r"<[^>]+>", "", str(st["arc"])).strip()[:140]
            if "arc_id" in st and st["arc_id"] is not None:
                st["arc_id"] = _re.sub(r"[^a-z0-9-]+", "-", str(st["arc_id"]).lower()).strip("-")[:64] or None
            for hint_field in ("keep_reading_hint", "go_deeper_hint"):
                if hint_field in st and st[hint_field] is not None:
                    st[hint_field] = _re.sub(r"<[^>]+>", "", str(st[hint_field])).strip()[:90]
            if isinstance(st.get("links"), list):
                st["links"] = _sanitize_link_entries(st["links"])
        stories = [st for st in ed.get("stories") or [] if isinstance(st, dict)]
        if len({st["number"] for st in stories}) != len(stories):
            for position, st in enumerate(stories, start=1):
                st["number"] = position

    if isinstance(safe.get("arcs"), dict):
        clean_arcs: dict[str, dict[str, Any]] = {}
        for raw_key, raw_arc in safe["arcs"].items():
            if not isinstance(raw_arc, dict):
                continue
            aid = _re.sub(r"[^a-z0-9-]+", "-", str(raw_arc.get("arc_id") or raw_key).lower()).strip("-")[:64]
            if not aid:
                continue
            clean_ms: list[dict[str, str]] = []
            for m in raw_arc.get("milestones") or []:
                if not isinstance(m, dict):
                    continue
                txt = _re.sub(r"<[^>]+>", "", str(m.get("text") or m.get("delta") or "")).strip()[:400]
                if not txt:
                    continue
                clean_ms.append(
                    {
                        "date": _re.sub(r"<[^>]+>", "", str(m.get("date") or "")).strip()[:24],
                        "event_date": _re.sub(r"[^0-9-]", "", str(m.get("event_date") or ""))[:10],
                        "text": txt,
                    }
                )
            entry: dict[str, Any] = {
                "arc_id": aid,
                "title": _re.sub(r"<[^>]+>", "", str(raw_arc.get("title") or aid)).strip()[:140],
                "status": _re.sub(r"[^a-z]", "", str(raw_arc.get("status") or "active").lower())[:20] or "active",
                "label": _re.sub(r"<[^>]+>", "", str(raw_arc.get("label") or "")).strip()[:64],
                "milestones": clean_ms,
            }
            q = _re.sub(r"<[^>]+>", "", str(raw_arc.get("question") or "")).strip()[:240]
            if q:
                entry["question"] = q
            clean_arcs[aid] = entry
        safe["arcs"] = clean_arcs
    return safe
