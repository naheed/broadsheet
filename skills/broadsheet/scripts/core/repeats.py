"""Drop stories a reader is done with, shared by the cloud desk and `memory.db`.

This module must not import `sqlite3`, because the `/mcp/v2` server uses it.
"""

from __future__ import annotations

import html as html_lib
import re
from typing import Any, Callable
from urllib.parse import urlsplit

from .sanitize import is_safe_http_url
from .urls import article_key, is_unstorable_url, unwrap_url


def article_urls(item: dict[str, Any]) -> list[str]:
    """Return a story's article links. A bare homepage doesn't count: every issue can cite the same one."""
    links = item.get("links") or item.get("sources") or []
    cleaned = [unwrap_url(str(lk.get("url") or "")) for lk in links if isinstance(lk, dict)]
    return [u for u in cleaned if is_safe_http_url(u) and not is_unstorable_url(u) and urlsplit(u).path.strip("/")]


def plain_headline(item: dict[str, Any]) -> str:
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", str(item.get("headline") or "")))
    return " ".join(text.split())


def story_read_keys(item: dict[str, Any]) -> list[str]:
    """Return the keys that identify a story once it is marked read: its articles, or its headline if it has none."""
    keys = [f"url:{article_key(u)}" for u in article_urls(item)]
    if not keys:
        title = re.sub(r"[^\w]+", " ", plain_headline(item).lower()).strip()
        keys = [f"title:{title}"] if title else []
    return list(dict.fromkeys(keys))


def drop_stories(
    bundle: dict[str, Any],
    should_drop: Callable[[dict[str, Any]], bool],
) -> tuple[dict[str, Any], list[str]]:
    """Return the issue without the stories that `should_drop` picks, and the dropped headlines."""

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
            if should_drop(st):
                dropped.append(plain_headline(st))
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
