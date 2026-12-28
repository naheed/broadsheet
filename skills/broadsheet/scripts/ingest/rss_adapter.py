"""Fetch and parse RSS 2.0 / Atom XML feeds into Issue Bundle JSON (stdlib only)."""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import email.utils
import html
import http.client
import re
import time
import xml.etree.ElementTree as ET
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.events import group_events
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
MAX_FEEDS = 100
# Titles of articles that didn't fit, for the assistant to choose from.
MAX_WAITING = 300
# A long list of feeds gets more time, and covers the last week unless the caller sets a period.
LONG_LIST_FEEDS = 20
LONG_LIST_HOURS = 168
LONG_LIST_TIMEOUT = 20.0
# Only the start of an article is used, so 100 feeds don't hold whole posts in memory.
MAX_ITEM_CHARS = 3000
MAX_RSS_EXCERPT_WORDS = 100
MAX_RSS_SUMMARY_WORDS = 45
DEFAULT_TOTAL_RSS_TIMEOUT = 10.0
_UNSAFE_XML_DECL_RE = re.compile(r"(?i)<!\s*(DOCTYPE|ENTITY)\b")


class NothingNewError(RuntimeError):
    """Every feed was read, but none has a story to show. The message is written for the reader."""


class FeedError(ValueError):
    """A feed could not be fetched or parsed. `failed` lists the feeds, when they are known."""

    def __init__(self, message: str, failed: list[str] | None = None) -> None:
        super().__init__(message)
        self.failed = failed or []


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


def _fetch_xml(source: str, timeout: float = 10.0, *, allow_local_files: bool = True) -> str:
    if source.startswith(("http://", "https://")) or "://" in source:
        return safe_fetch_text(
            source,
            timeout=max(0.2, float(timeout)),
            max_bytes=MAX_FEED_BYTES,
            max_redirects=DEFAULT_MAX_REDIRECTS,
            headers={"User-Agent": DEFAULT_UA},
        )
    if not allow_local_files:
        raise ValueError("Only public http:// and https:// feed URLs are allowed in this mode.")
    return Path(source).read_text(encoding="utf-8", errors="replace")


def _trim_words(text: str, max_words: int) -> tuple[str, int]:
    """Trim plain text to at most max_words words (and a defensive char cap for unbroken tokens)."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned or max_words <= 0:
        return "", 0
    max_chars = max(24, max_words * 14)
    words = cleaned.split(" ")
    if len(words) <= max_words:
        if len(cleaned) > max_chars:
            return cleaned[:max_chars].rstrip(" ,;:-–—") + "…", len(words)
        return cleaned, len(words)
    trimmed = " ".join(words[:max_words]).rstrip(" ,;:-–—")
    if len(trimmed) > max_chars:
        trimmed = trimmed[:max_chars].rstrip(" ,;:-–—")
    return trimmed + "…", max_words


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


def issue_timestamp(date: str | None, timezone: str | None) -> str | None:
    """Return the issue's time in the reader's timezone, or `date` unchanged when no timezone is given."""
    if not str(timezone or "").strip():
        return date
    tz, _ = _resolve_timezone(timezone)
    raw = str(date or "").strip()
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return dt.datetime.now(tz).isoformat()
    return parsed.astimezone(tz).isoformat() if parsed.tzinfo else raw


def ingest_rss(
    sources: list[str],
    *,
    max_stories: int = 8,
    offset: int = 0,
    since_hours: int | None = None,
    issue_number: int = 1,
    publication: str = DEFAULT_PUBLICATION,
    subtitle: str = DEFAULT_SUBTITLE,
    reader_lens: str = DEFAULT_READER_LENS,
    allow_local_files: bool = True,
    timezone: str | None = None,
    total_timeout: float | None = None,
    seen_url_filter: Callable[[list[str]], set[str]] | None = None,
    list_waiting: bool = False,
    since_by_feed: dict[str, dt.datetime] | None = None,
) -> dict[str, Any]:
    """Ingest one or more RSS/Atom feed URLs or local XML files into an Issue Bundle.

    Fetches feeds concurrently under a single total_timeout budget. When some feeds
    fail but at least one working feed produces stories, returns those stories and
    records the failed feeds in edition['failed_feeds'] and edition['housekeeping_html'].
    Raises URLSecurityError immediately for blocked URLs, FeedError when no stories
    can be shown and at least one feed failed, and NothingNewError when every feed was
    read cleanly but none has a new story to show.

    edition['coverage'] counts the feeds that opened and failed, the new articles, and the ones that
    didn't fit (`unchecked`). `offset` skips that many articles, so a second call can return more.
    With `list_waiting`, edition['waiting'] has the titles and links of up to MAX_WAITING that didn't fit.
    Articles from several feeds about one event come first and together. In `waiting`, `reports` counts those feeds.
    `since_by_feed` gives a feed an earlier start than `since_hours`, for one that failed last time.
    """
    if max_stories < 1:
        raise ValueError("max_stories must be at least 1.")
    if offset < 0:
        raise ValueError("offset can't be negative.")
    if len(sources) > MAX_FEEDS:
        raise ValueError(f"Send at most {MAX_FEEDS} feeds at a time.")
    long_list = len(sources) > LONG_LIST_FEEDS
    if since_hours is None and long_list:
        since_hours = LONG_LIST_HOURS
    if total_timeout is None:
        total_timeout = LONG_LIST_TIMEOUT if long_list else DEFAULT_TOTAL_RSS_TIMEOUT
    tzinfo, tz_label = _resolve_timezone(timezone)
    per_feed_items: list[tuple[str, list[dict[str, Any]]]] = []
    failed_feeds: list[tuple[str, str]] = []
    first_net_error: TimeoutError | ConnectionError | None = None
    found_items = False
    now_utc = dt.datetime.now(dt.timezone.utc)
    now = now_utc.astimezone(tzinfo)
    cutoff = now_utc - dt.timedelta(hours=since_hours) if since_hours else None
    epoch = dt.datetime.min.replace(tzinfo=dt.timezone.utc)

    budget = max(0.2, float(total_timeout))
    deadline = time.monotonic() + budget

    def _fetch_one(src: str) -> list[dict[str, Any]]:
        remaining = max(0.2, deadline - time.monotonic())
        xml_text = _fetch_xml(src, timeout=remaining, allow_local_files=allow_local_files)
        items = parse_feed_xml(xml_text, source_hint=src)
        start = min(cutoff, (since_by_feed or {}).get(src) or cutoff) if cutoff else None
        for it in items:
            it["old"] = bool(start and it["published"] and it["published"] < start)
            # An article from before the period is never shown, so only its title is kept.
            keep = 0 if it["old"] else MAX_ITEM_CHARS
            for field in ("summary", "body"):
                it[field] = (it.get(field) or "")[:keep]
        return items

    if sources:
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=min(16 if long_list else 8, max(1, len(sources))))
        try:
            future_by_src: list[tuple[str, concurrent.futures.Future[list[dict[str, Any]]]]] = [
                (src, executor.submit(_fetch_one, src)) for src in sources
            ]
            remaining_wait = max(0.05, deadline - time.monotonic())
            concurrent.futures.wait(
                [fut for _, fut in future_by_src],
                timeout=remaining_wait,
            )
            for src, fut in future_by_src:
                if not fut.done():
                    failed_feeds.append((src, "timed out"))
                    fut.cancel()
                    continue
                try:
                    items = fut.result()
                except URLSecurityError:
                    raise
                except (TimeoutError, ConnectionError) as exc:
                    if first_net_error is None:
                        first_net_error = exc
                    failed_feeds.append((src, str(exc)))
                    continue
                except (OSError, ValueError, ET.ParseError, http.client.HTTPException, zlib.error) as exc:
                    failed_feeds.append((src, str(exc)))
                    continue
                found_items = found_items or bool(items)
                per_feed_items.append((src, items))
        finally:
            # Never block returning past total_timeout on a slow or hung socket thread.
            executor.shutdown(wait=False, cancel_futures=True)

    # Filter out already-seen URLs before round-robin selection and max_stories truncation.
    unseen_urls: set[str] | None = None
    if seen_url_filter is not None:
        candidate_urls = list(
            dict.fromkeys(
                it["url"]
                for _, items in per_feed_items
                for it in items
                if it.get("url") and not it["old"]
            )
        )
        unseen_urls = set(seen_url_filter(candidate_urls)) if candidate_urls else set()

    per_feed_buckets: list[list[dict[str, Any]]] = []
    seen_urls: set[str] = set()
    skipped_seen_count = 0
    for _, items in per_feed_items:
        bucket: list[dict[str, Any]] = []
        for it in items:
            key = it["url"] or it["title"].lower()
            if key in seen_urls:
                continue
            if it["old"]:
                continue
            if unseen_urls is not None and it.get("url") and it["url"] not in unseen_urls:
                skipped_seen_count += 1
                continue
            seen_urls.add(key)
            bucket.append(it)
        bucket.sort(key=lambda x: x["published"] or epoch, reverse=True)
        if bucket:
            per_feed_buckets.append(bucket)

    # Round-robin interleave across feeds so high-frequency micro-blogs never crowd out deeper blogs
    ranked = [
        bucket[round_idx]
        for round_idx in range(max(map(len, per_feed_buckets), default=0))
        for bucket in per_feed_buckets
        if round_idx < len(bucket)
    ]
    # Reports of one event from several feeds come first and stay together, the widest coverage first.
    groups = group_events(ranked)
    grouped = {i for g in groups for i in g}
    for number, g in enumerate(groups):
        for i in g:
            ranked[i].update(event=number, reports=len({ranked[j]["feed"] for j in g}))
    ranked = [ranked[i] for g in groups for i in g] + [it for i, it in enumerate(ranked) if i not in grouped]
    end = offset + max_stories
    # Don't split an event between the previews and the titles.
    while 0 < end < len(ranked) and end - offset < max_stories + 3 and ranked[end - 1].get("event", -1) == ranked[end].get("event", -2):
        end += 1
    selected = ranked[offset:end]
    waiting = ranked[end:]
    if ranked and not selected:
        raise NothingNewError(f"There are only {len(ranked)} articles, so there is nothing more to show.")

    if not selected:
        if failed_feeds:
            if len(failed_feeds) == 1:
                bad_src, bad_err = failed_feeds[0]
                if first_net_error is not None and len(sources) == 1:
                    raise first_net_error
                raise FeedError(f"Could not read the feed '{bad_src}': {bad_err}", [bad_src])
            failed_list = ", ".join(src for src, _ in failed_feeds[:5])
            extra = f" and {len(failed_feeds) - 5} more" if len(failed_feeds) > 5 else ""
            raise FeedError(f"Could not read feeds: {failed_list}{extra}.", [src for src, _ in failed_feeds])
        if skipped_seen_count > 0:
            raise NothingNewError(
                "Little has changed: you have already seen every recent story in your feeds, "
                "so there is no new issue to read."
            )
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
        norm_raw_summary = _norm(raw_summary)
        norm_body = _norm(raw_body)

        # Avoid echoing the headline verbatim into TL;DR when the feed provides no blurb
        used_body_for_summary = False
        if not norm_raw_summary or norm_raw_summary == norm_title:
            if norm_body and norm_body != norm_title:
                summary_src = raw_body
                used_body_for_summary = True
            else:
                summary_src = ""
        else:
            summary_src = raw_summary

        summary, summary_words = _trim_words(summary_src, MAX_RSS_SUMMARY_WORDS)
        norm_summary = _norm(summary)
        remaining_words = max(0, MAX_RSS_EXCERPT_WORDS - summary_words)

        # Only populate details_html when body adds genuinely new content within the 100-word total cap
        extra_body = ""
        if remaining_words > 0 and raw_body and norm_body not in ("", norm_title, norm_summary):
            if used_body_for_summary:
                body_words = re.sub(r"\s+", " ", raw_body).strip().split(" ")
                if len(body_words) > summary_words:
                    extra_body = " ".join(body_words[summary_words:])
            elif norm_summary and norm_body.startswith(norm_summary):
                # Strip duplicated leading summary paragraph/excerpt from full body
                summary_plain = summary.rstrip("…")
                remainder = raw_body[len(summary_plain) :].lstrip(" \t\r\n—-–:.")
                if len(_norm(remainder)) >= 24:
                    extra_body = remainder
            elif not (norm_summary and norm_body in norm_summary):
                extra_body = raw_body

        extra_body, _ = _trim_words(extra_body, remaining_words)
        if extra_body:
            paras = chunk_paragraphs(extra_body, max_words=max(1, remaining_words))
            details_html = "\n".join(f"<p>{html.escape(p)}</p>" for p in paras[:3])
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
                "published": it["published"].date().isoformat() if it["published"] else "",
            }
        )

    housekeeping_html = ""
    if failed_feeds:
        shown = [html.escape(src) for src, _ in failed_feeds[:5]]
        extra_note = f" and {len(failed_feeds) - 5} more" if len(failed_feeds) > 5 else ""
        label = "feed" if len(failed_feeds) == 1 else "feeds"
        housekeeping_html = (
            f"Could not read {len(failed_feeds)} {label} (skipped): {', '.join(shown)}{extra_note}."
        )

    day = now.day
    edition: dict[str, Any] = {
        "issue_number": issue_number,
        "date_iso": now.strftime("%Y-%m-%d"),
        "date_display": f"{now.strftime('%A, %B')} {day}, {now.year}".upper(),
        "date_short": f"{now.strftime('%b')} {day}, {now.year}",
        "timestamp": now.isoformat(),
        "timezone": tz_label,
        "intro_html": "",
        "feed_count": max(0, len(sources) - len(failed_feeds)),
        "stories": stories,
        "story_count": len(stories),
        "total_read_minutes": max(1, sum(s["read_minutes"] for s in stories)),
        "sources": issue_sources,
        "source_count": len(issue_sources),
        "housekeeping_html": housekeeping_html,
        "coverage": {
            "feeds": len(sources) - len(failed_feeds),
            "failed": len(failed_feeds),
            "articles": len(ranked),
            "unchecked": len(waiting),
        },
    }
    if waiting and list_waiting:
        edition["waiting"] = [
            {"title": it["title"][:140], "url": it["url"], "feed": str(it["feed"])[:60]}
            | ({"reports": it["reports"]} if it.get("reports") else {})
            for it in waiting[:MAX_WAITING]
        ]
    if failed_feeds:
        edition["failed_feeds"] = [src for src, _ in failed_feeds]

    return build_bundle(
        [edition],
        publication=publication,
        subtitle=subtitle,
        reader_lens=reader_lens,
        source_kind="rss",
        source_title=", ".join(sources[:3]),
    )
