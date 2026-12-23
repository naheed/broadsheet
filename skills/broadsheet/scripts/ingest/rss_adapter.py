"""Fetch and parse RSS 2.0 / Atom XML feeds into Issue Bundle JSON (stdlib only)."""

from __future__ import annotations

import datetime as dt
import email.utils
import html
import http.client
import re
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

from core.metrics import chunk_paragraphs, estimate_read_minutes
from core.net import DEFAULT_MAX_BYTES, DEFAULT_MAX_REDIRECTS, URLSecurityError, safe_fetch_text
from core.rubrics import classify_rubric
from core.schema import (
    DEFAULT_PUBLICATION,
    DEFAULT_READER_LENS,
    DEFAULT_SUBTITLE,
    build_bundle,
)
from core.urls import publisher_from_url, unwrap_url

DEFAULT_UA = "BroadsheetReader/1.6 (+https://github.com/naheed/broadsheet)"
MAX_FEED_BYTES = DEFAULT_MAX_BYTES  # 5 MiB
MAX_FEED_ITEMS = 200
_UNSAFE_XML_DECL_RE = re.compile(r"(?i)<!\s*(DOCTYPE|ENTITY)\b")


class NothingNewError(RuntimeError):
    """Every feed was read, but none has a story to show. The message is written for the reader."""


class FeedError(ValueError):
    """A feed could not be fetched or parsed."""


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"[ \t]+([,.;:])(?=\s|$)", r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_date(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    s = raw.strip()
    try:
        parsed = email.utils.parsedate_to_datetime(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except Exception:
        pass
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except Exception:
        return None


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _child_text(elem: ET.Element, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for ch in elem:
        if _local_tag(ch.tag) in wanted and ch.text:
            return ch.text.strip()
    return ""


def parse_feed_xml(xml_text: str, source_hint: str = "") -> list[dict[str, Any]]:
    """Parse an RSS 2.0 or Atom XML string into normalized feed item dicts."""
    if not xml_text or not xml_text.strip():
        raise ValueError("Feed XML is empty.")
    if len(xml_text.encode("utf-8", errors="ignore")) > MAX_FEED_BYTES:
        raise ValueError(f"Feed XML exceeds maximum size ({MAX_FEED_BYTES} bytes).")
    if _UNSAFE_XML_DECL_RE.search(xml_text):
        raise ValueError("Unsafe XML declaration (DOCTYPE/ENTITY) rejected for security.")

    root = ET.fromstring(xml_text)
    root_name = _local_tag(root.tag)
    items: list[dict[str, Any]] = []

    if root_name == "feed":
        # Atom
        feed_title = _child_text(root, "title") or source_hint or "Atom Feed"
        for entry in root:
            if len(items) >= MAX_FEED_ITEMS:
                break
            if _local_tag(entry.tag) != "entry":
                continue
            title = _strip_html(_child_text(entry, "title"))
            link = ""
            for ch in entry:
                if _local_tag(ch.tag) == "link":
                    href = ch.attrib.get("href", "")
                    rel = ch.attrib.get("rel", "alternate")
                    if href and (rel == "alternate" or not link):
                        link = href
            summary = _strip_html(_child_text(entry, "summary"))
            content = _strip_html(_child_text(entry, "content"))
            published = _parse_date(_child_text(entry, "published", "updated"))
            if title:
                items.append(
                    {
                        "title": title,
                        "url": unwrap_url(link) if link else "",
                        "feed": feed_title,
                        "summary": summary or (content[:420] if content else ""),
                        "body": content or summary,
                        "published": published,
                    }
                )
    elif root_name not in ("rss", "rdf", "channel"):
        raise ValueError(f"Not an RSS or Atom feed (the document is <{root_name}>).")
    else:
        # RSS 2.0 / RDF
        channel = next((ch for ch in root if _local_tag(ch.tag) == "channel"), root)
        feed_title = _child_text(channel, "title") or source_hint or "RSS Feed"
        # RSS 1.0 (RDF) puts its items beside <channel>, not inside it
        for item in [*channel, *root] if root_name == "rdf" else channel:
            if len(items) >= MAX_FEED_ITEMS:
                break
            if _local_tag(item.tag) != "item":
                continue
            title = _strip_html(_child_text(item, "title"))
            link = _child_text(item, "link")
            desc = _strip_html(_child_text(item, "description"))
            encoded = _strip_html(_child_text(item, "encoded", "content"))
            published = _parse_date(_child_text(item, "pubdate", "date", "updated"))
            if title:
                items.append(
                    {
                        "title": title,
                        "url": unwrap_url(link) if link else "",
                        "feed": feed_title,
                        "summary": desc[:420] if desc else (encoded[:420] if encoded else ""),
                        "body": encoded or desc,
                        "published": published,
                    }
                )

    return items


def _fetch_xml(source: str, timeout: int = 20, *, allow_local_files: bool = True) -> str:
    if source.startswith(("http://", "https://")) or "://" in source:
        return safe_fetch_text(
            source,
            timeout=timeout,
            max_bytes=MAX_FEED_BYTES,
            max_redirects=DEFAULT_MAX_REDIRECTS,
            headers={"User-Agent": DEFAULT_UA},
        )
    if not allow_local_files:
        raise ValueError("Only public http:// and https:// feed URLs are allowed in this mode.")
    return Path(source).read_text(encoding="utf-8", errors="replace")


def _resolve_timezone(tz_name: str | None) -> tuple[dt.tzinfo, str]:
    if not tz_name or not str(tz_name).strip():
        return dt.timezone.utc, "UTC"
    cleaned = str(tz_name).strip()
    if cleaned.upper() in ("UTC", "Z", "GMT"):
        return dt.timezone.utc, "UTC"
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(cleaned), cleaned
    except Exception as exc:
        raise ValueError(
            f"Unknown IANA timezone '{cleaned}'. Example valid values: 'America/Los_Angeles', 'America/New_York', 'Europe/London', 'UTC'."
        ) from exc


def ingest_rss(
    sources: list[str],
    *,
    max_stories: int = 8,
    since_hours: int | None = None,
    issue_number: int = 1,
    publication: str = DEFAULT_PUBLICATION,
    subtitle: str = DEFAULT_SUBTITLE,
    reader_lens: str = DEFAULT_READER_LENS,
    allow_local_files: bool = True,
    timezone: str | None = None,
) -> dict[str, Any]:
    """Ingest one or more RSS/Atom feed URLs or local XML files into an Issue Bundle.

    Raises NothingNewError when every feed was read but none has a story to show, and
    FeedError when a feed cannot be fetched or parsed. URLSecurityError, TimeoutError and
    ConnectionError pass through unchanged because the MCP server reports them by type.
    """
    if max_stories < 1:
        raise ValueError("max_stories must be at least 1.")
    tzinfo, tz_label = _resolve_timezone(timezone)
    per_feed_buckets: list[list[dict[str, Any]]] = []
    seen_urls: set[str] = set()
    found_items = False
    now_utc = dt.datetime.now(dt.timezone.utc)
    now = now_utc.astimezone(tzinfo)
    cutoff = now_utc - dt.timedelta(hours=since_hours) if since_hours else None
    epoch = dt.datetime.min.replace(tzinfo=dt.timezone.utc)

    for src in sources:
        try:
            xml_text = _fetch_xml(src, allow_local_files=allow_local_files)
            items = parse_feed_xml(xml_text, source_hint=src)
        except (URLSecurityError, TimeoutError, ConnectionError):
            raise
        except (OSError, ValueError, ET.ParseError, http.client.HTTPException, zlib.error) as exc:
            raise FeedError(f"Could not read the feed '{src}': {exc}") from exc
        found_items = found_items or bool(items)
        bucket: list[dict[str, Any]] = []
        for it in items:
            key = it["url"] or it["title"].lower()
            if key in seen_urls:
                continue
            if cutoff and it["published"] and it["published"] < cutoff:
                continue
            seen_urls.add(key)
            bucket.append(it)
        bucket.sort(key=lambda x: x["published"] or epoch, reverse=True)
        if bucket:
            per_feed_buckets.append(bucket)

    # Round-robin interleave across feeds so high-frequency micro-blogs never crowd out deeper blogs
    selected: list[dict[str, Any]] = []
    round_idx = 0
    while len(selected) < max_stories:
        added_this_round = False
        for bucket in per_feed_buckets:
            if round_idx < len(bucket):
                selected.append(bucket[round_idx])
                added_this_round = True
                if len(selected) >= max_stories:
                    break
        if not added_this_round:
            break
        round_idx += 1

    if not selected:
        if found_items:
            window = "hour" if since_hours == 1 else f"{since_hours} hours"
            raise NothingNewError(
                f"Little has changed: your feeds have no new stories from the last {window}, "
                "so there is no new issue to read."
            )
        raise NothingNewError(
            "Little has changed: your feeds list no stories right now, so there is no new issue to read."
        )

    stories: list[dict[str, Any]] = []
    issue_sources: list[dict[str, str]] = []

    def _norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

    for idx, it in enumerate(selected, start=1):
        title = it["title"]
        raw_summary = (it["summary"] or "").strip()
        raw_body = (it["body"] or "").strip()
        url = it["url"]
        domain = publisher_from_url(url) if url else it["feed"]
        rubric, motif = classify_rubric(title, f"{raw_summary} {raw_body}")

        norm_title = _norm(title)
        norm_summary = _norm(raw_summary)
        norm_body = _norm(raw_body)

        # Avoid echoing the headline verbatim into TL;DR when the feed provides no blurb
        if not norm_summary or norm_summary == norm_title:
            if norm_body and norm_body != norm_title:
                summary = raw_body[:420].rsplit(" ", 1)[0] if len(raw_body) > 420 else raw_body
            else:
                summary = ""
        else:
            summary = raw_summary

        norm_summary = _norm(summary)

        # Only populate details_html when body adds genuinely new content beyond summary/title
        extra_body = ""
        if raw_body and norm_body not in ("", norm_title, norm_summary):
            if norm_summary and norm_body.startswith(norm_summary):
                # Strip duplicated leading summary paragraph/excerpt from full body
                remainder = raw_body[len(summary) :].lstrip(" \t\r\n—-–:.")
                if len(_norm(remainder)) >= 24:
                    extra_body = remainder
            elif not (norm_summary and norm_body in norm_summary):
                extra_body = raw_body

        if extra_body:
            paras = chunk_paragraphs(extra_body, max_words=75)
            details_html = "\n".join(f"<p>{html.escape(p)}</p>" for p in paras[:6])
        else:
            details_html = ""

        links = [{"index": 1, "label": title, "url": url, "domain": domain}] if url else []
        if url:
            issue_sources.append(
                {"index": 1, "label": title, "url": url, "domain": domain, "story_number": str(idx)}
            )

        stories.append(
            {
                "number": idx,
                "headline": title,
                "rubric": rubric,
                "motif": motif,
                "tldr_html": html.escape(summary) if summary else "",
                "why_html": "",
                "details_html": details_html,
                "links": links,
                # Omit regex-guessed stats/pull quotes on raw uncurated RSS blurbs to avoid garbled captions
                "key_figures": [],
                "stats": [],
                "pull_quote": "",
                "read_minutes": estimate_read_minutes(f"{title} {summary} {extra_body}"),
            }
        )

    day = now.day
    edition = {
        "issue_number": issue_number,
        "date_iso": now.strftime("%Y-%m-%d"),
        "date_display": f"{now.strftime('%A, %B')} {day}, {now.year}".upper(),
        "date_short": f"{now.strftime('%b')} {day}, {now.year}",
        "timestamp": now.isoformat(),
        "timezone": tz_label,
        "intro_html": "",
        "feed_count": len(sources),
        "stories": stories,
        "story_count": len(stories),
        "total_read_minutes": max(1, sum(s["read_minutes"] for s in stories)),
        "sources": issue_sources,
        "source_count": len(issue_sources),
        "housekeeping_html": "",
    }

    return build_bundle(
        [edition],
        publication=publication,
        subtitle=subtitle,
        reader_lens=reader_lens,
        source_kind="rss",
        source_title=", ".join(sources[:3]),
    )
