"""Read the public article behind a link, so a story can be written from it and checked against it (stdlib only).

Every address is checked by `core.net`, on each redirect too. The reader follows the site's robots.txt,
and uses only the public description of a page that its publisher marks as paid.
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import time
import urllib.error
import urllib.parse
from html.parser import HTMLParser
from typing import Any

from .net import safe_fetch_text
from .sanitize import is_safe_http_url
from .urls import article_key, is_homepage_url, is_unstorable_url, unwrap_url

ROBOTS_AGENT = "broadsheet"
USER_AGENT = "Broadsheet/2.1 (+https://github.com/naheed/broadsheet)"

# Anyone can call the hosted server, so one call can't make it open any number of pages.
MAX_ARTICLES = 30
MAX_ARTICLES_PER_STORY = 3
# About 50,000 words. This keeps a page built to waste memory from filling the server.
MAX_ARTICLE_CHARS = 300_000
MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_ROBOTS_BYTES = 512 * 1024
DEFAULT_TOTAL_SECONDS = 6.0
# A page with less text than this is usually a teaser, a cookie notice, or an app that needs JavaScript.
MIN_ARTICLE_WORDS = 80

_ARTICLE_TTL_SECONDS = 15 * 60
_ROBOTS_TTL_SECONDS = 60 * 60
_MAX_CACHED = 256
_MAX_CACHED_CHARS = 20_000_000

_cache_lock = threading.Lock()
_articles: dict[str, tuple[float, dict[str, Any]]] = {}
_robots: dict[str, tuple[float, str | None]] = {}
_cleanup: threading.Timer | None = None


class NotAnArticle(Exception):
    """A link redirects to an email, a homepage, or an account page."""


class RobotsDisallowed(Exception):
    """The site's robots.txt asks Broadsheet not to open this address."""


def clear_cache() -> None:
    """Forget every article and robots.txt file (for tests)."""
    with _cache_lock:
        _articles.clear()
        _robots.clear()


def _drop_expired() -> None:
    """Delete expired entries, and come back while any are left, so unread text doesn't stay in memory."""
    global _cleanup
    with _cache_lock:
        now = time.monotonic()
        for cache in (_articles, _robots):
            for key in [k for k, (expires, _) in cache.items() if expires <= now]:
                del cache[key]
        _cleanup = None
        _schedule_cleanup()


def _schedule_cleanup() -> None:
    """Set one timer for the next entry to expire. The caller holds the lock."""
    global _cleanup
    expiries = [expires for cache in (_articles, _robots) for expires, _ in cache.values()]
    if _cleanup is not None or not expiries:
        return
    _cleanup = threading.Timer(max(0.01, min(min(expiries) - time.monotonic(), _ARTICLE_TTL_SECONDS)), _drop_expired)
    _cleanup.daemon = True
    _cleanup.start()


def _size(value: Any) -> int:
    return len(value["text"] if isinstance(value, dict) else value or "")


def _remember(cache: dict[str, tuple[float, Any]], key: str, value: Any, ttl: float) -> None:
    with _cache_lock:
        cache.pop(key, None)
        room = _MAX_CACHED_CHARS - _size(value)
        while cache and (len(cache) >= _MAX_CACHED or sum(_size(v) for _, v in cache.values()) > room):
            cache.pop(min(cache, key=lambda k: cache[k][0]))
        cache[key] = (time.monotonic() + ttl, value)
        _schedule_cleanup()


def _recall(cache: dict[str, tuple[float, Any]], key: str) -> tuple[bool, Any]:
    with _cache_lock:
        entry = cache.get(key)
        if entry is None:
            return False, None
        if entry[0] < time.monotonic():
            del cache[key]
            return False, None
        return True, entry[1]


# ---------------------------------------------------------------------------
# robots.txt (RFC 9309). urllib.robotparser is not used because it ignores * and $ in paths.
# ---------------------------------------------------------------------------


def _robots_rules(robots_txt: str) -> list[tuple[bool, str]]:
    """Return (allowed, path pattern) for the groups that name Broadsheet, or else for the `*` groups."""
    groups: dict[str, list[tuple[bool, str]]] = {}
    agents: set[str] = set()
    in_rules = False
    for raw_line in robots_txt.lstrip("\ufeff").splitlines():
        field, sep, value = raw_line.split("#", 1)[0].partition(":")
        if not sep:
            continue
        field, value = field.strip().lower(), value.strip()
        if field == "user-agent":
            if in_rules:
                agents, in_rules = set(), False
            agent = value.split("/", 1)[0].strip().lower()
            if agent in (ROBOTS_AGENT, "*"):
                agents.add(agent)
                groups.setdefault(agent, [])
        elif field in ("allow", "disallow"):
            in_rules = True
            if value:
                for agent in agents:
                    groups[agent].append((field == "allow", value))
    return groups[ROBOTS_AGENT] if ROBOTS_AGENT in groups else groups.get("*", [])


def _pattern_matches(pattern: str, path: str) -> bool:
    """Match a robots.txt path pattern in linear time, so a hostile file can't cause slow backtracking."""
    anchored = pattern.endswith("$")
    first, *rest = (pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(first):
        return False
    pos = len(first)
    if not rest:
        return not anchored or pos == len(path)
    last = rest.pop() if anchored else ""
    for piece in rest:
        found = path.find(piece, pos)
        if found < 0:
            return False
        pos = found + len(piece)
    return not anchored or (len(path) - len(last) >= pos and path.endswith(last))


def _same_escapes(path: str) -> str:
    return urllib.parse.quote(urllib.parse.unquote(path), safe="/*$?&=:@!'(),;+~-._%")


def robots_allows(robots_txt: str, url: str) -> bool:
    """Return whether robots.txt lets Broadsheet open `url`. The longest matching rule wins, and a tie allows."""
    parts = urllib.parse.urlsplit(url)
    path = _same_escapes((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
    best_length, allowed = -1, True
    for allow, pattern in _robots_rules(robots_txt):
        if len(pattern) < best_length or not _pattern_matches(_same_escapes(pattern), path):
            continue
        allowed = allow or (len(pattern) == best_length and allowed)
        best_length = len(pattern)
    return allowed


def _check_robots(url: str, deadline: float) -> None:
    parts = urllib.parse.urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}".lower()
    known, robots_txt = _recall(_robots, origin)
    if not known:
        try:
            robots_txt = safe_fetch_text(
                f"{origin}/robots.txt",
                timeout=max(0.2, min(3.0, deadline - time.monotonic())),
                max_bytes=MAX_ROBOTS_BYTES,
                headers={"User-Agent": USER_AGENT},
                deadline=deadline,
            )
        except urllib.error.HTTPError as exc:
            # A missing file allows everything. A server error means that we can't tell, so stay out.
            robots_txt = "" if 400 <= exc.code < 500 and exc.code != 429 else None
        # Other errors, such as a timeout, end this read. They aren't remembered, so the next one tries again.
        _remember(_robots, origin, robots_txt, _ROBOTS_TTL_SECONDS)
    if robots_txt is None:
        raise OSError("robots.txt had a server error")
    if not robots_allows(robots_txt, url):
        raise RobotsDisallowed(url)


# ---------------------------------------------------------------------------
# Article text
# ---------------------------------------------------------------------------

_VOID_TAGS = frozenset("area base br col embed hr img input link meta source track wbr".split())
_SKIPPED_TAGS = frozenset(
    "script style noscript template svg nav footer aside button select iframe figure dialog".split()
)
_BLOCK_TAGS = frozenset("p li h1 h2 h3 h4 h5 h6 blockquote pre td th dd dt".split())
_CONTAINER_TAGS = frozenset(("article", "main"))
# Real pages stay far below this. Closing a tag searches the open ones, so a limit keeps a hostile page fast.
_MAX_DEPTH = 400
_WS_RE = re.compile(r"\s+")


class _PageParser(HTMLParser):
    """Collect a page's text blocks, noting which are inside <article> or <main> and how much of each is links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self.canonical = ""
        self.unlisted = False
        self.json_ld: list[str] = []
        self.blocks: list[tuple[str, bool]] = []
        self._stack: list[str] = []
        self._skipped = 0
        self._containers = 0
        self._links = 0
        self._capture = ""
        self._buffer: list[str] = []
        self._text: list[str] = []
        self._link_chars = 0

    def _flush(self) -> None:
        text = _WS_RE.sub(" ", "".join(self._text)).strip()
        # A block that is mostly links is a menu or a list of related stories.
        if text and self._link_chars <= len(text) * 0.6:
            self.blocks.append((text, self._containers > 0))
        self._text, self._link_chars = [], 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k: v or "" for k, v in attrs}
        if tag == "meta":
            name = (attr.get("name") or attr.get("property") or "").lower()
            if name == "og:title" and attr.get("content"):
                self.title = attr["content"].strip()
            elif name in ("description", "og:description") and not self.description:
                self.description = _WS_RE.sub(" ", attr.get("content", "")).strip()
            elif name in ("robots", ROBOTS_AGENT):
                rules = set(re.findall(r"[a-z]+", attr.get("content", "").lower()))
                self.unlisted = self.unlisted or bool(rules & {"noindex", "noarchive", "none"})
            return
        if tag == "link" and "canonical" in attr.get("rel", "").lower().split() and not self.canonical:
            self.canonical = attr.get("href", "").strip()
        if tag == "title" and not self._capture and "svg" not in self._stack:
            self._capture, self._buffer = "title", []
        elif tag == "script" and attr.get("type", "").lower() == "application/ld+json":
            self._capture, self._buffer = "script", []
        if tag in _VOID_TAGS:
            if tag == "br" and not self._skipped:
                self._text.append(" ")
            return
        if len(self._stack) >= _MAX_DEPTH:
            raise ValueError("The page is nested too deeply.")
        self._stack.append(tag)
        if tag in _SKIPPED_TAGS:
            self._flush()
            self._skipped += 1
        elif tag in _BLOCK_TAGS or tag in ("div", "section"):
            self._flush()
        if tag in _CONTAINER_TAGS:
            self._flush()
            self._containers += 1
        if tag == "a":
            self._links += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == self._capture:
            text = "".join(self._buffer)
            if tag == "title":
                self.title = self.title or _WS_RE.sub(" ", text).strip()
            else:
                self.json_ld.append(text)
            self._capture = ""
        if tag not in self._stack:
            return
        # Closing a tag also closes whatever was left open inside it.
        while self._stack:
            open_tag = self._stack.pop()
            if open_tag in _SKIPPED_TAGS:
                self._skipped -= 1
                self._text, self._link_chars = [], 0
            elif open_tag in _BLOCK_TAGS or open_tag in ("div", "section"):
                self._flush()
            if open_tag in _CONTAINER_TAGS:
                self._flush()
                self._containers -= 1
            if open_tag == "a":
                self._links -= 1
            if open_tag == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._capture:
            self._buffer.append(data)
        elif not self._skipped:
            self._text.append(data)
            if self._links:
                self._link_chars += len(data.strip())

    def close(self) -> None:
        super().close()
        self._flush()


def _json_ld_nodes(raw_scripts: list[str]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for raw in raw_scripts:
        try:
            pending = [json.loads(raw)]
        except (ValueError, RecursionError):
            continue
        while pending and len(nodes) < 200:
            item = pending.pop()
            if isinstance(item, list):
                pending.extend(item)
            elif isinstance(item, dict):
                nodes.append(item)
                pending.extend(v for k, v in item.items() if k in ("@graph", "mainEntity", "mainEntityOfPage"))
    return nodes


def extract_article(page_html: str) -> dict[str, Any]:
    """Return the title, text, public description, and paid status of an HTML page."""
    parser = _PageParser()
    parser.feed(page_html)
    parser.close()
    nodes = _json_ld_nodes(parser.json_ld)
    paid = any(str(node.get("isAccessibleForFree", "")).strip().lower() == "false" for node in nodes)

    def usable(text: str) -> bool:
        return len(text) >= 40 or text.endswith((".", "?", "!", ":"))

    inside = "\n\n".join(text for text, in_container in parser.blocks if in_container and usable(text))
    everything = "\n\n".join(text for text, _ in parser.blocks if usable(text))
    # Some pages wrap each related-story card in <article>, so use it only when it holds a real share of the text.
    text = inside if len(inside) >= max(400, len(everything) * 0.4) else everything
    if not paid:
        bodies = [_WS_RE.sub(" ", node["articleBody"]) for node in nodes if isinstance(node.get("articleBody"), str)]
        structured = max(bodies, key=len, default="")
        if len(structured) > len(text) * 1.5:
            text = structured
    return {
        "title": parser.title[:300],
        "description": parser.description[:1000],
        "text": text,
        "paid": paid,
        "canonical": parser.canonical,
        "unlisted": parser.unlisted,
    }


def _is_public_copy(url: str, found: dict[str, Any]) -> bool:
    """Return whether a page is the same for everyone, so it can go in the shared library.

    An email's "View in browser" page can be made for one subscriber. Such a page is usually hidden from search
    engines, or has an ID in its address that its canonical address leaves out.
    """
    query = set(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, keep_blank_values=True))
    canonical = urllib.parse.urlsplit(urllib.parse.urljoin(url, found["canonical"])) if found["canonical"] else None
    listed = set(urllib.parse.parse_qsl(canonical.query, keep_blank_values=True)) if canonical else set()
    return not found["unlisted"] and query <= listed


# Opening one of these could act for the reader, or show a page that is only theirs.
_ACTION_LINK_RE = re.compile(
    r"unsubscribe|opt-?out|/(?:log-?in|sign-?in|sign-?up|confirm|verify|account|checkout)(?:[/?#]|$)", re.I
)


def limit_words(text: str, limit: int) -> str:
    end = 0
    for count, match in enumerate(re.finditer(r"\S+", text), start=1):
        if count > limit:
            return text[:end]
        end = match.end()
    return text


def _result(url: str, status: str, *, title: str = "", text: str = "", public: bool = False) -> dict[str, Any]:
    return {"url": url, "status": status, "title": title, "text": text, "words": len(text.split()), "public": public}


def can_read(url: str) -> bool:
    """Return whether `url` is a public article address, and not an email, a homepage, or an account link."""
    return (
        is_safe_http_url(url)
        and not is_unstorable_url(url)
        and not is_homepage_url(url)
        and not _ACTION_LINK_RE.search(url)
    )


def read_article(url: str, *, deadline: float | None = None) -> dict[str, Any]:
    """Read one public article. Never raises.

    `status` is `read`, `paid` (only the public description), `short` (not enough text to be the whole article),
    `disallowed` (by robots.txt), `no_text` (not a web page), `failed`, or `skipped` (see `can_read`).
    """
    clean = unwrap_url(str(url or "").strip())
    if not can_read(clean):
        return _result(clean, "skipped")
    key = article_key(clean)
    known, cached = _recall(_articles, key)
    if known:
        return {**cached, "url": clean}
    if deadline is None:
        deadline = time.monotonic() + DEFAULT_TOTAL_SECONDS

    def check_redirect(new_url: str) -> None:
        if not can_read(new_url):
            raise NotAnArticle(new_url)
        _check_robots(new_url, deadline)

    try:
        _check_robots(clean, deadline)
        page = safe_fetch_text(
            clean,
            timeout=max(0.2, deadline - time.monotonic()),
            max_bytes=MAX_PAGE_BYTES,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html, application/xhtml+xml",
                "Accept-Encoding": "gzip",
            },
            deadline=deadline,
            on_redirect=check_redirect,
        )
        if "<" not in page[:2000] or page.startswith("%PDF"):
            result = _result(clean, "no_text")
        else:
            found = extract_article(page)
            if found["paid"]:
                result = _result(clean, "paid", title=found["title"], text=found["description"])
            else:
                text = found["text"][:MAX_ARTICLE_CHARS]
                status = "read" if len(text.split()) >= MIN_ARTICLE_WORDS else "short"
                public = _is_public_copy(clean, found)
                result = _result(clean, status, title=found["title"], text=text or found["description"], public=public)
    except RobotsDisallowed:
        result = _result(clean, "disallowed")
    except Exception:
        # Network errors, blocked addresses, and broken pages all mean the same to a reader: use the link instead.
        return _result(clean, "failed")
    _remember(_articles, key, result, _ARTICLE_TTL_SECONDS)
    return dict(result)


def read_articles(urls: list[str], *, total_seconds: float = DEFAULT_TOTAL_SECONDS) -> dict[str, dict[str, Any]]:
    """Read up to MAX_ARTICLES links at once under one time limit, keyed by `article_key`."""
    wanted: dict[str, str] = {}
    for url in urls:
        clean = unwrap_url(str(url or "").strip())
        if can_read(clean):
            wanted.setdefault(article_key(clean), clean)
    wanted = dict(list(wanted.items())[:MAX_ARTICLES])
    if not wanted:
        return {}
    deadline = time.monotonic() + total_seconds
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(wanted)))
    try:
        futures = {key: executor.submit(read_article, url, deadline=deadline) for key, url in wanted.items()}
        concurrent.futures.wait(futures.values(), timeout=total_seconds)
        return {
            key: future.result() if future.done() else _result(wanted[key], "failed")
            for key, future in futures.items()
        }
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def story_links(story: dict[str, Any]) -> list[str]:
    """Return a story's readable public links, original sources first."""
    links = [lk for lk in story.get("links") or [] if isinstance(lk, dict)]
    links.sort(key=lambda lk: (bool(lk.get("is_deeper")), lk.get("role") not in ("Primary", "Paper")))
    urls = [unwrap_url(str(lk.get("url") or "")) for lk in links]
    return list(dict.fromkeys(url for url in urls if can_read(url)))


def read_story_sources(stories: list[dict[str, Any]], *, total_seconds: float = DEFAULT_TOTAL_SECONDS) -> dict[str, dict[str, Any]]:
    """Read the main links of each story. Every story gets one link before any story gets a second."""
    per_story = [story_links(story)[:MAX_ARTICLES_PER_STORY] for story in stories]
    ordered = [urls[i] for i in range(MAX_ARTICLES_PER_STORY) for urls in per_story if i < len(urls)]
    return read_articles(ordered, total_seconds=total_seconds)


def describe_reads(articles: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Return what happened to each link, without the article text."""
    return [{"url": a["url"], "status": a["status"], "words": a["words"]} for a in articles.values()]
