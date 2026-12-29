"""Story history: what is kept of each delivered story, shared by the cloud desk and `memory.db`.

A story is kept in full for `FULL_STORY_DAYS`, then only as a short line that stays until the
reader deletes it. The short line is a fixed cut of the story, so no model is involved.

This module must not import `sqlite3`, because the `/mcp/v2` server uses it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html as html_lib
import re
from typing import Any

from .clean import clean_story_text
from .sanitize import is_safe_http_url
from .schema import normalize_access, normalize_source_role, slugify_arc_id
from .urls import article_key, is_unstorable_url, publisher_from_url, unwrap_url

FULL_STORY_DAYS = 90
LINE_WORDS = 30
LINE_LINKS = 3
MAX_LINKS = 12
MAX_URL_CHARS = 1000
MAX_ITEMS_PER_COMMIT = 100
HISTORY_KINDS = ("all", "saved", "arcs", "delivered")

_ID_RE = re.compile(r"^story-[a-f0-9]{16}$")
_ARC_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_TAG_RE = re.compile(r"<[^>]+>")
_INJECTION_RE = re.compile(
    r"(?i)(?:ignore\s+(?:all\s+|previous\s+)?instructions|"
    r"reveal\s+(?:the\s+)?system\s+prompt|"
    r"system\s*:\s*(?:dump|override|exfiltrate|ignore)|"
    r"assistant\s*:\s*ignore|"
    r"<\s*/?\s*system\s*>)"
)
_QUERY_STOPWORDS = frozenset(
    "a about an and any are as at be broadsheet by did do does for from had has have how in is issue issues it "
    "its last me my of on or say said says show stories story tell that the their there this to was "
    "we were what when where which who why with you".split()
)


def _text(raw: Any, limit: int) -> str:
    plain = html_lib.unescape(_TAG_RE.sub(" ", str(raw or "")))
    return " ".join(_TAG_RE.sub(" ", plain).split())[:limit].strip()


def _first_words(text: str, count: int) -> str:
    words = text.split()
    return " ".join(words) if len(words) <= count else " ".join(words[:count]) + "..."


def _first_sentences(text: str, count: int) -> str:
    """Cut to `count` words, at the end of a sentence when there is one."""
    cut = _first_words(text, count)
    if cut == text:
        return text
    whole = re.match(r"(.*[.!?][\"')\u201d\u2019]?)\s", " ".join(text.split()[: count + 1]))
    return whole.group(1) if whole and len(whole.group(1).split()) >= 5 else cut


def _parse_time(raw: Any) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(raw or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=dt.timezone.utc) if parsed.tzinfo is None else parsed.astimezone(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def parse_day(raw: Any, *, field: str) -> str:
    """Return a `YYYY-MM-DD` search bound, or an empty string when none was given."""
    text = str(raw or "").strip()
    if not text:
        return ""
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"'{field}' must be a date like 2026-12-22.") from None


def _issue_day(raw: Any, delivered: dt.datetime) -> str:
    try:
        day = dt.date.fromisoformat(str(raw or "")[:10])
    except ValueError:
        return delivered.date().isoformat()
    # A reader ahead of UTC can already be on the next day. Anything later is a bad date.
    return min(day, delivered.date() + dt.timedelta(days=1)).isoformat()


def _links(raw: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        url = unwrap_url(str(item.get("url") or ""))
        if (
            len(url) > MAX_URL_CHARS
            or url in seen
            or not is_safe_http_url(url)
            or is_unstorable_url(url)
        ):
            continue
        seen.add(url)
        link = {"label": _text(item.get("label"), 140) or publisher_from_url(url), "url": url}
        for field, value in (
            ("role", normalize_source_role(item.get("role"))),
            ("access", normalize_access(item.get("access"))),
        ):
            if value:
                link[field] = value
        out.append(link)
        if len(out) >= MAX_LINKS:
            break
    return out


def _story_id(day: str, headline: str) -> str:
    return "story-" + hashlib.sha256(f"{day}:{headline.lower()}".encode("utf-8")).hexdigest()[:16]


def clean_story(raw: Any, *, issue_date: Any = "", delivered_at: Any = "") -> dict[str, Any] | None:
    """Build the full record of one delivered story, or None when it can't be kept."""
    if not isinstance(raw, dict):
        return None
    raw, _removed = clean_story_text(raw)
    headline = _text(raw.get("headline"), 200)
    tldr = _text(raw.get("tldr_html") or raw.get("tldr"), 600)
    why = _text(raw.get("why_html") or raw.get("why"), 600)
    stats = [
        {"value": _text(s.get("value"), 40), "label": _text(s.get("label"), 80)}
        for s in (raw.get("stats") if isinstance(raw.get("stats"), list) else [])
        if isinstance(s, dict) and s.get("value")
    ][:5]
    links = _links(raw.get("links") or raw.get("sources"))
    checked = [headline, tldr, why, *(f"{s['value']} {s['label']}" for s in stats), *(lk["label"] for lk in links)]
    if not headline or any(_INJECTION_RE.search(t) for t in checked):
        return None
    delivered = _parse_time(delivered_at) or dt.datetime.now(dt.timezone.utc)
    day = _issue_day(issue_date, delivered)
    arc_id = str(raw.get("arc_id") or "").strip() or slugify_arc_id(_text(raw.get("arc"), 140))
    return {
        "id": _story_id(day, headline),
        "detail": "full",
        "issue_date": day,
        "delivered_at": _iso(delivered),
        "headline": headline,
        "rubric": _text(raw.get("rubric"), 60).upper(),
        "tldr": tldr,
        "why": why,
        "stats": stats,
        "sources": links,
        "arc_id": arc_id if _ARC_ID_RE.fullmatch(arc_id) else "",
    }


def short_line(story: dict[str, Any]) -> dict[str, Any]:
    """Cut a story down to the line that outlives its full record."""
    line = {
        "id": story["id"],
        "detail": "line",
        "issue_date": story["issue_date"],
        "headline": story["headline"],
        "tldr": _first_sentences(str(story.get("tldr") or ""), LINE_WORDS),
        "sources": list(story.get("sources") or [])[:LINE_LINKS],
        "arc_id": str(story.get("arc_id") or ""),
    }
    if story.get("issues"):
        line["issues"] = list(story["issues"])
    return line


def stories_from_bundle(bundle: dict[str, Any] | None, *, delivered_at: str) -> list[dict[str, Any]]:
    """Return one record per delivered story. In Brief items have no summary, so they start as lines."""
    out: dict[str, dict[str, Any]] = {}
    for ed in (bundle or {}).get("editions") or []:
        if not isinstance(ed, dict):
            continue
        day = ed.get("date_iso")
        for raw in ed.get("stories") or []:
            story = clean_story(raw, issue_date=day, delivered_at=delivered_at)
            if story:
                out.setdefault(story["id"], story)
        for item in ed.get("in_brief") or []:
            if not isinstance(item, dict):
                continue
            text = _first_words(_text(item.get("text_html") or item.get("text_md"), 600), LINE_WORDS)
            brief = clean_story(
                {"headline": text, "links": item.get("links")}, issue_date=day, delivered_at=delivered_at
            )
            if brief:
                out.setdefault(brief["id"], short_line(brief))
    return list(out.values())[:MAX_ITEMS_PER_COMMIT]


def story_from_snapshot(raw: Any, *, now: str) -> dict[str, Any] | None:
    """Rebuild one exported story. A full story past its time comes back as a line."""
    if not isinstance(raw, dict):
        return None
    now_dt = _parse_time(now) or dt.datetime.now(dt.timezone.utc)
    # Never let a file extend how long a full story is kept.
    delivered = min(_parse_time(raw.get("delivered_at")) or now_dt, now_dt)
    story = clean_story(raw, issue_date=raw.get("issue_date"), delivered_at=_iso(delivered))
    if story is None:
        return None
    raw_id = str(raw.get("id") or "")
    if _ID_RE.fullmatch(raw_id):
        story["id"] = raw_id
    return short_line(story) if raw.get("detail") == "line" or is_expired(story, now=now) else story


def expires_at(story: dict[str, Any]) -> str:
    delivered = _parse_time(story.get("delivered_at")) or dt.datetime.fromtimestamp(0, dt.timezone.utc)
    return _iso(delivered + dt.timedelta(days=FULL_STORY_DAYS))


def is_expired(story: dict[str, Any], *, now: str | None = None) -> bool:
    end = _parse_time(expires_at(story))
    return end is None or end <= (_parse_time(now) or dt.datetime.now(dt.timezone.utc))


def _article_matches(story: dict[str, Any], passages: dict[str, str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for source in story.get("sources") or []:
        passage = passages.get(article_key(str(source.get("url") or "")), "")
        if passage and not _INJECTION_RE.search(passage):
            out.append({"label": str(source.get("label") or ""), "url": source["url"], "passage": passage})
    return out


def search_root(word: str) -> str:
    """Return the part of a word that its singular and plural share, so "batteries" finds "battery".

    Text is searched for the root anywhere in it. Short words, and words with digits or signs, stay whole.
    """
    if len(word) <= 4 or not word.isalpha():
        return word
    if word.endswith("ies"):
        return word[:-3]
    if word.endswith(("ches", "shes", "sses", "xes", "zes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word[:-1] if word.endswith("y") else word


def query_terms(query: str, *, has_dates: bool = False) -> list[str]:
    """Return the words of a query to search for, without words like "the" unless there is nothing else.

    Each word is cut to its `search_root`.
    """
    words = re.findall(r"[a-z0-9.%$-]+", str(query or "").lower())
    words = list(dict.fromkeys(w for w in (w.strip(".-") for w in words) if len(w) >= 2))
    terms = [w for w in words if w not in _QUERY_STOPWORDS]
    return list(dict.fromkeys(search_root(w) for w in (terms if terms or has_dates else words)))


def search_stories(
    stories: list[dict[str, Any]],
    query: str = "",
    *,
    date_from: str = "",
    date_to: str = "",
    limit: int = 10,
    passages: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Find delivered stories by topic and issue date, best match first, then newest.

    With `passages` (see `ArticleLibrary.search`), a story also matches when an article that it links to does.
    The story then has `article_matches`, with the passage from each article.
    """
    terms = query_terms(query, has_dates=bool(date_from or date_to))
    scored: list[tuple[float, str, dict[str, Any]]] = []
    for story in stories:
        day = str(story.get("issue_date") or "")
        if (date_from and day < date_from) or (date_to and day > date_to):
            continue
        title = str(story.get("headline") or "").lower()
        body = " ".join(
            [
                str(story.get("tldr") or ""),
                str(story.get("why") or ""),
                str(story.get("rubric") or ""),
                str(story.get("arc_id") or "").replace("-", " "),
                " ".join(f"{s.get('value', '')} {s.get('label', '')}" for s in story.get("stats") or []),
                " ".join(str(s.get("label") or "") for s in story.get("sources") or []),
            ]
        ).lower()
        in_title = sum(1 for t in terms if t in title)
        in_body = sum(1 for t in terms if t not in title and t in body)
        matches = _article_matches(story, passages or {})
        # Half of the words must match, so one common word doesn't pull in unrelated stories.
        if terms and (in_title + in_body) * 2 < len(terms) and not matches:
            continue
        if matches:
            story = {**story, "article_matches": matches}
        score = in_title * 3.0 + in_body * 1.5 + (len(terms) - in_title - in_body if matches else 0)
        scored.append((score, day, story))
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [story for _score, _day, story in scored[: max(1, min(50, int(limit or 10)))]]


def recent_headlines(stories: list[dict[str, Any]], *, limit: int = 40) -> list[dict[str, str]]:
    ordered = sorted(stories, key=lambda s: str(s.get("issue_date") or ""), reverse=True)
    return [
        {"issue_date": s["issue_date"], "headline": s["headline"], "arc_id": str(s.get("arc_id") or "")}
        for s in ordered[:limit]
    ]
