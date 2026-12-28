"""Clean a story before it is stored: no raw web addresses, citation markers, or inline source lists.

Assistants sometimes paste search output into a story. The story is always kept. What was removed
is reported, so the assistant can fix the original.
"""

from __future__ import annotations

import html as html_lib
import re
from typing import Any

from .urls import is_search_redirect_url, publisher_from_url

_TAG_RE = re.compile(r"<[^>]+>")
_URL_RE = re.compile(r"https?://[^\s<>\"'\]`]+", re.IGNORECASE)
_MARKER_RE = re.compile(r"\s*\[\d{1,2}(?:\s*,\s*\d{1,2})*\]")
_SOURCE_LIST_RE = re.compile(r"(?:^|\s)\**(?:sources|references|citations)\**:\**\s*(?=\[\d{1,2}\]|https?://)", re.IGNORECASE)
_LINK_HTML_RE = re.compile(
    r"<a\b[^>]*?\bhref=\"([^\"]*)\"[^>]*>(.*?)</a>(?:<sup\b[^>]*data-cite-ref[^>]*>.*?</sup>)?", re.IGNORECASE | re.DOTALL
)
_MAX_SOURCE_NAME_CHARS = 160

_HTML_FIELDS = ("tldr_html", "why_html", "text_html")
_TEXT_FIELDS = ("headline", "tldr", "tldr_md", "why", "why_md", "delta", "text_md")

RAW_ADDRESS = "a raw web address"
SOURCE_LIST = "an inline source list"
REDIRECT_LINK = "a search redirect link"


def _drop_source_list(text: str) -> tuple[str, bool]:
    """Remove a closing "Sources: [1] ... [2] ..." list, unless prose follows it."""
    match = None
    for match in _SOURCE_LIST_RE.finditer(text):
        pass
    if match is None:
        return text, False
    entries = re.split(r"\[\d{1,2}\]|https?://\S+", text[match.end():])
    if any(len(entry.strip()) > _MAX_SOURCE_NAME_CHARS for entry in entries):
        return text, False
    return text[: match.start()].rstrip(), True


def clean_prose(text: str) -> tuple[str, set[str]]:
    """Return plain text without web addresses or citation clutter, and what was removed."""
    raw = str(text or "")
    if "[" not in raw and "://" not in raw:
        return raw, set()
    found: set[str] = set()
    out, had_list = _drop_source_list(raw)
    if had_list:
        found.add(SOURCE_LIST)

    def _name_site(match: re.Match[str]) -> str:
        found.add(RAW_ADDRESS)
        address = match.group(0).rstrip(".,;:!?)")
        site = "" if is_search_redirect_url(address) else publisher_from_url(address)
        return site + match.group(0)[len(address):]

    out = _URL_RE.sub(_name_site, out)
    out = _MARKER_RE.sub("", out)
    if out == raw:
        return raw, found
    out = re.sub(r"\(\s*\)", "", out)
    out = re.sub(r"\s+([.,;:!?)])", r"\1", out)
    return re.sub(r"[ \t]{2,}", " ", out).strip(), found


def clean_story_text(story: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return a copy of `story` that is safe to store, and what was removed from it."""
    out = dict(story)
    found: set[str] = set()
    for field in (*_TEXT_FIELDS, *_HTML_FIELDS):
        value = out.get(field)
        if not isinstance(value, str) or not value:
            continue
        is_html = field in _HTML_FIELDS
        plain = html_lib.unescape(_TAG_RE.sub(" ", value)) if is_html else value
        cleaned, removed = clean_prose(plain)
        if cleaned != plain:
            out[field] = html_lib.escape(cleaned) if is_html else cleaned
            found |= removed
    for field in ("links", "sources"):
        entries = out.get(field)
        if not isinstance(entries, list):
            continue
        kept = [e for e in entries if not (isinstance(e, dict) and is_search_redirect_url(str(e.get("url") or "")))]
        if len(kept) != len(entries):
            out[field] = kept
            found.add(REDIRECT_LINK)
    return out, sorted(found)


def removal_warning(story: dict[str, Any], removed: list[str]) -> str:
    """Tell the assistant what was removed from one stored story, and how to avoid it."""
    name = " ".join(_TAG_RE.sub(" ", str(story.get("headline") or "A story")).split())[:120]
    note = f"\"{name}\": removed {', '.join(removed)}. Put each source in `links`, with the publisher's own address."
    if REDIRECT_LINK in removed and not (story.get("links") or story.get("sources")):
        note += " This story now has no source link."
    return note


def clean_bundle_text(bundle: dict[str, Any] | None) -> tuple[dict[str, Any] | None, list[str]]:
    """Clean every story and In Brief item in an issue before it is stored."""
    if not isinstance(bundle, dict):
        return bundle, []
    warnings: list[str] = []

    def _clean(entries: Any) -> Any:
        if not isinstance(entries, list):
            return entries
        out: list[Any] = []
        for entry in entries:
            if isinstance(entry, dict):
                entry, removed = clean_story_text(entry)
                if removed:
                    title = entry.get("headline") or entry.get("text_md") or entry.get("text_html")
                    warnings.append(removal_warning({**entry, "headline": title}, removed))
            out.append(entry)
        return out

    editions = [
        {**ed, **{key: _clean(ed[key]) for key in ("stories", "in_brief") if key in ed}} if isinstance(ed, dict) else ed
        for ed in bundle.get("editions") or []
    ]
    return {**bundle, "editions": editions}, warnings


def _drop_redirects(entry: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Take search redirect links out of one story, and clean its short text when it has no links or citations."""
    out = dict(entry)
    found: set[str] = set()
    for field in (*_TEXT_FIELDS, *_HTML_FIELDS, "details_html"):
        value = out.get(field)
        if not isinstance(value, str) or not value:
            continue
        kept = _LINK_HTML_RE.sub(lambda m: m[2] if is_search_redirect_url(html_lib.unescape(m[1])) else m[0], value)
        if kept != value:
            found.add(REDIRECT_LINK)
        if field in _HTML_FIELDS and "<" not in kept:
            plain = html_lib.unescape(kept)
            cleaned, removed = clean_prose(plain)
            if cleaned != plain:
                kept = html_lib.escape(cleaned)
                found |= removed
        out[field] = kept
    links = out.get("links")
    if isinstance(links, list):
        out["links"] = [lk for lk in links if not _is_redirect_source(lk)]
        if len(out["links"]) != len(links):
            found.add(REDIRECT_LINK)
    return out, sorted(found)


def _is_redirect_source(link: Any) -> bool:
    # Go deeper gets its links from Google Search, which gives no other address.
    return isinstance(link, dict) and not link.get("is_deeper") and is_search_redirect_url(str(link.get("url") or ""))


def drop_redirect_links(bundle: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Take search redirect links out of an issue before the reader sees it. Go deeper's own links stay."""
    warnings: list[str] = []
    editions: list[Any] = []
    for edition in bundle.get("editions") or []:
        edition = dict(edition)
        for key in ("stories", "in_brief"):
            entries: list[Any] = []
            for entry in edition.get(key) or []:
                if isinstance(entry, dict):
                    entry, removed = _drop_redirects(entry)
                    if removed:
                        title = entry.get("headline") or entry.get("text_md") or entry.get("text_html")
                        warnings.append(removal_warning({**entry, "headline": title}, removed))
                entries.append(entry)
            if key in edition:
                edition[key] = entries
        if isinstance(edition.get("sources"), list):
            edition["sources"] = [lk for lk in edition["sources"] if not _is_redirect_source(lk)]
        editions.append(edition)
    return {**bundle, "editions": editions}, warnings
