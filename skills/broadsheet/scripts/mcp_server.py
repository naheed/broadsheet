#!/usr/bin/env python3
"""Broadsheet MCP Server — zero-dependency Model Context Protocol server (stdio + Streamable HTTP).

Exposes Broadsheet's decoupled editorial ingestion, 3-mode magazine renderer, and
MCP Apps interactive magazine UI (ui://broadsheet/magazine) to Claude Desktop,
Claude Code, OpenAI Codex, ChatGPT, OpenAI Agents SDK, and Cursor using Python 3.10+
standard library only.

Security properties:
  - Per-session isolated issue caches keyed by cryptographically random `Mcp-Session-Id`
    with idle TTL expiration and explicit `DELETE /mcp` teardown (zero cross-user leakage).
  - Stateless fallback in HTTP mode when no session ID is present (never touches shared state).
  - Sliding-window per-IP rate limiting in HTTP mode (`BROADSHEET_RATE_LIMIT_RPM`), with a higher
    limit for published assistant IP ranges (`BROADSHEET_TRUSTED_RATE_LIMIT_RPM`).
  - DNS-pinned SSRF protection, XXE rejection, and HTML/URL allowlist sanitization.

Usage:
  # Local stdio transport (default — Claude Desktop, Claude Code, Codex, Agents SDK, Cursor)
  python3 skills/broadsheet/scripts/mcp_server.py

  # Optional Streamable HTTP transport (for Cloud Run / ChatGPT Web MCP deployments)
  python3 skills/broadsheet/scripts/mcp_server.py --transport http --host 0.0.0.0 --port 8080
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import datetime as dt
import ipaddress
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse
import uuid
from collections import OrderedDict, deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterable

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.clean import clean_story_text, drop_redirect_links, removal_warning  # noqa: E402
from core.cloud_memory import (  # noqa: E402
    MAX_READ_MARKS_PER_CALL,
    MAX_RSS_FEEDS,
    TRACKED_SOURCES,
    FirestoreError,
    FirestoreMemoryStore,
    RestFirestoreClient,
)
from core.editor import (  # noqa: E402
    MAX_STORIES,
    build_editorial_contract,
    ingest_stories,
    lint_bundle,
    maybe_edit_bundle,
    resolve_editor_mode,
    resolve_editor_model,
    resolve_editor_timeout,
    collect_quotes,
    quote_warnings,
    source_warnings,
)
from core.article import describe_reads, read_story_sources  # noqa: E402
from core.go_deeper import run_go_deeper  # noqa: E402
from core.net import URLSecurityError, safe_fetch_text, validate_public_url  # noqa: E402
from core.oauth import BroadsheetOAuthServer, OAuthError  # noqa: E402
from core.originals import KEEP_DAYS as ORIGINAL_DAYS  # noqa: E402
from core.originals import KEPT_TOOLS, headlines_of  # noqa: E402
from core.originals import to_json as originals_json  # noqa: E402
from core.profile import (  # noqa: E402
    compute_catchup_window,
    drop_profile_page_feeds,
    load_profile,
    profile_exists,
    update_last_seen,
    write_profile_template,
)
from core.repeats import drop_stories  # noqa: E402
from core.sanitize import MAX_DIFFERENCES, MAX_SKIPPED, SKIP_REASONS, sanitize_bundle_for_render  # noqa: E402
from core.schema import (  # noqa: E402
    DEFAULT_READER_LENS,
    SOURCE_ACCESS,
    SOURCE_ROLES,
    compact_bundle_for_render,
    validate_bundle,
)
from core.topic_packs import list_topic_packs, resolve_topic_pack_urls, topic_pack_ids  # noqa: E402
from core.metrics import scan_seconds  # noqa: E402
from ingest.gemini_share_adapter import ALLOWED_SHARE_HOSTS  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import LONG_LIST_FEEDS, LONG_LIST_HOURS, MAX_FEEDS, FeedError, NothingNewError, ingest_rss, issue_timestamp  # noqa: E402
from render.engine import (  # noqa: E402
    _project_bundle_arcs,
    list_themes,
    render_bundle,
    scan_external_resource_urls,
)

SERVER_NAME = "broadsheet"
SERVER_VERSION = "2.2.0"
SUPPORTED_PROTOCOL_VERSIONS = {
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
}
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
DEMO_FEED_PRESETS: dict[str, dict[str, Any]] = {
    "ai-tech": {
        "label": "AI & Tech",
        "description": (
            "Four high-cadence AI and technology news feeds with frequent multi-outlet "
            "story overlap so Broadsheet can merge duplicates and highlight where writers differ."
        ),
        "urls": [
            "https://techcrunch.com/category/artificial-intelligence/feed/",
            "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
            "https://arstechnica.com/ai/feed/",
            "https://www.technologyreview.com/topic/artificial-intelligence/feed",
        ],
        "default_since_hours": 168,
        "default_max_stories": 20,
    },
}

SERVER_INSTRUCTIONS = (
    "Broadsheet turns structured stories, Markdown digests, and public RSS or Atom feeds "
    "you choose into a single calm reading issue with clean links to original "
    "sources. Use it when the reader wants to format notes or digests into an "
    "issue, or combine public feeds they choose. "
    "Once the reader can see the page, don't summarize it in chat. Add only what it can't show."
)
NO_RECAP_GUIDE = (
    "Once the reader can see the page, don't repeat or summarize its stories in chat. Add only what it can't show, "
    "such as a source you couldn't check. If this app can't show the page, give the issue as text."
)
KEPT_PASSAGES_NOTE = f" Broadsheet keeps the passages it uses for {ORIGINAL_DAYS} days."
GMAIL_CHOICE_GUIDE = (
    "The reader hasn't said whether Broadsheet may use their Gmail. If Gmail isn't connected in this app, or they named "
    "other sources, don't ask, and don't search it. If they asked for their email, that is a yes. Otherwise, before you "
    "search Gmail or build the issue, ask only this and wait: 'Should I include newsletters from your Gmail? I'll only "
    "read them.{kept}' Save the answer with broadsheet_profile(action='set', updates={{'use_gmail': true or false}}), so that no "
    "app asks again. In a scheduled run, where nobody can answer, leave Gmail out."
)
FIRST_ISSUE_GUIDE = (
    "This reader is new. Unless they asked for guided setup, deliver an issue before you ask any setup question. The Gmail question in `gmail_choice` comes first. "
    "Use the first source you have, and try the next one if it has nothing usable: "
    "(1) text, links, or feeds that the reader gave; (2) their Gmail, read-only, for the last 48 hours, but only if "
    "it is already connected in this app and they agreed; "
    "(3) the starter topic pack closest to what they told you, or 'ai-frontier' if you can't tell, with "
    "broadsheet_build(topic_pack=...). Tell the reader which source you used. Commit the issue, then ask only "
    "this: 'Which newsletters or blogs should your next issue cover?' Save what they name with "
    "broadsheet_profile(action='set'). Don't ask about their role or a schedule unless they bring it up."
)
SERVER_V2_INSTRUCTIONS = (
    SERVER_INSTRUCTIONS
    + " When connected via /mcp/v2 with a signed-in Broadsheet account, you have everything needed to run "
    "Broadsheet from short natural prompts (no separate plugin or long prompt required): "
    "[DEMO FLOW] If the reader asks for a demo or sample issue (e.g. 'Give me a Broadsheet demo' or "
    "'Try Broadsheet'), call broadsheet_ingest_rss(demo=True) to fetch the built-in overlapping AI & Tech "
    "feeds, merge colliding coverage across outlets into distinct stories (highlighting where sources "
    "differ, in `differences`), and display the "
    "synthesized issue with broadsheet_build, passing on the `coverage` you got. Do not commit demo runs to the reader's personal history unless asked. "
    f"[FIRST ISSUE] If broadsheet_catchup_state returns profile_configured=false: {FIRST_ISSUE_GUIDE} "
    "[GUIDED SETUP] Only if the reader asks to set up Broadsheet with Gmail, keep Gmail strictly read-only "
    "(never modify labels, archive, or mark read), "
    "inspect their labels and the last 7 days of newsletters/updates, suggest which labels or publications to "
    "watch, confirm their role for 'Why It Matters', save via broadsheet_profile(action='set'), build their "
    "first issue, and commit it with broadsheet_commit_issue. "
    "[CATCH-UP LOOP] (1) Call broadsheet_catchup_state first to get the reader's profile, priority sources, "
    "catch-up window (issue_style, days, gmail_query), source_windows, rss_feeds, active Story Arc hot_roster, recent_headlines (what the last "
    "issues covered, so say what changed instead of repeating it), and editorial_contract. "
    "A headline with read=true was marked read in some app: bring it back only as a Story Arc update whose `delta` says "
    "what changed. A story that isn't marked read can come back. Never show a count of unread stories. "
    "The reader may use Broadsheet from several apps with different sources, so source_windows gives each source "
    "its own window since any app last checked it. If one is much longer than the others, follow its issue_style "
    "for that source. "
    "(2) If the reader names the sources to use, such as 'from my saved feeds', use only those. Otherwise, gather RSS feeds and matching emails (strictly read-only — never modify Gmail labels or read status), "
    "each for its own window. Search Gmail only when use_gmail is true. If it is null, follow `gmail_choice` first. If it is false, "
    "leave Gmail out unless the reader asks for it. If Gmail isn't connected in this app, use the reader's feeds, links, or a starter "
    "topic pack. Don't ask them to connect Gmail, and don't call the missing inbox a quiet period. "
    "Then pass candidate message IDs to broadsheet_filter_digested so already-covered emails are skipped, and article "
    "links with source_kind='url' so articles marked read are skipped. "
    "For feeds, send all of `rss_feeds` to broadsheet_ingest_rss in one call, with the feeds of priority_sources first, "
    "since_hours for their window, and max_stories=25. The first articles come with a preview, and `waiting` lists the "
    "rest by title. Articles from several feeds about one event come first and together, and `reports` on a waiting title counts those feeds. Merge them into one story, and treat wide coverage as a sign that a story matters, not as proof. Read every title, and choose by what matters to the reader, not by position. Do this however little time the reader has: their time limits what you write, never what you check. To get previews of "
    "more, call again with `offset`. Pass the `coverage` you got to broadsheet_build unchanged. If its `unchecked` is above 0, call again with `offset` set to the number of previews and titles you have seen, until it is 0, and pass on the last `coverage`. "
    "(3) Write a merged, fluff-free story for everything in the window that matters to the reader, following editorial_contract. "
    "An issue has no target length: don't pad a quiet day, don't cut a busy one, and write fewer stories only "
    "when the reader is short on time (putting what each source says in `differences` where they disagree, and tagging continuing stories with matching `arc` / `arc_id` from hot_roster) and display the "
    "issue with broadsheet_build (preferring typed `stories` JSON or `markdown`). "
    "Put the story that matters most to the reader first, because some apps show each story as soon as you write it. The result's `scan_seconds` is the time to read the issue without opening a story. When the reader said how long they have, tell them it in one line. "
    "Give each story the exact links to its public articles. The server opens them itself, so you don't need to copy their text. "
    "`articles_read` says what it could open. For an email, a paid post, or a link whose status isn't `read`, the server can't "
    "add the substance, so put the evidence, figures, and limits that you can see in `more_details`. "
    "For an email or a paid post, also send `evidence`: the exact passage behind each figure and main claim. "
    "When you write a story's Go Deeper yourself, give context before the original, in this order: background, "
    "what the original shows, what's disputed or new, then what to read in it. Leave out any part you can't source. "
    "(4) Immediately after delivery (or after a quiet window with 0 new items), call broadsheet_commit_issue "
    "(passing the bundle that broadsheet_build returned, and the IDs of any emails you used as source_ids) to advance last_seen_at, hash digested IDs, and update Story Arcs. "
    "To correct an issue you already saved, set `correction` on each story you changed, build it, and commit it again "
    "with `replaces` set to its saved_issue_id. "
    "Set sources_checked to the sources you searched for their whole window. Leave out any source that "
    "isn't connected or whose search failed, so that another app can still catch up on it. If only some feeds failed, "
    "name them in `housekeeping` and still include feeds. "
    "(5) When the reader says 'save that', call broadsheet_save_dispatch. For 'remove that from my saved stories', call broadsheet_remove_saved. For 'go deeper on story 2', call "
    "broadsheet_go_deeper with that story. For 'I've read that' or 'don't show me this again', call "
    "broadsheet_mark_read. For 'reset my reading history' or 'start over', say what broadsheet_reset_history clears, "
    "and call it once the reader agrees. "
    "(6) Use broadsheet_recall, broadsheet_import_snapshot, and broadsheet_delete_my_data "
    "to search past issues and saved stories, migrate local memory.db snapshots, or clear all cloud data. "
    "(7) If the reader wants the issue on a page that stays, such as a Muse space, show the html from "
    "broadsheet_render(offline=true) unchanged. Schedule issues only when they ask, and send at most one short message for each."
)

HOW_TO_SAVE = (
    "The page in `html` has no Save button. When the reader asks to save a story, such as 'save the second story', "
    "call broadsheet_save_dispatch with that story from `bundle` and its issue date. Say it's saved only after the call succeeds."
)

FEED_ADDRESS_HINT = (
    "For a Substack writer, use the publication's own address with /feed at the end, such as "
    "https://name.substack.com/feed. A profile link (substack.com/@name) has no feed."
)

THEME_DESCRIPTION = (
    "How the page opens. 'in-depth' starts with every story open. 'editorial' and 'brief' start with them closed."
)

READER_TIMEZONE_HINT = (
    "The reader's IANA timezone, such as 'America/Los_Angeles'. Send it with every issue. "
    "Without it, the issue is dated in UTC, which can be a day ahead of or behind the reader."
)

LOCAL_STDIO_SESSION_ID = "local-stdio"
DEFAULT_SESSION_TTL_SECONDS = 1800  # 30 minutes
MAX_ISSUES_PER_SESSION = 8
MAX_ACTIVE_SESSIONS = 256
MAX_HTTP_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB
# Counting is optional, so it can use only a little of the time that a build waits for its articles to be saved.
LIBRARY_COUNT_SECONDS = 1.0
# How long a response can wait for the original to be saved.
KEEP_ORIGINAL_SECONDS = 3.0
KEPT_DESCRIPTION = f" What you send is kept in the reader's account for {ORIGINAL_DAYS} days."
ARTICLES_KEPT_DESCRIPTION = (
    " It opens the public articles that the stories link to, and saves them in a library that all readers share, "
    "with no record of who read them."
)
# Accepted from older apps and local use, but left out of the hosted schemas.
UNLISTED_FIELDS = frozenset({"issue_id", "output_path", "target", "source_kind"})
KEPT_NOTICE = (
    "Tell the reader once, in one sentence: Broadsheet now keeps what you send it for each issue, including passages "
    f"from their emails, for {ORIGINAL_DAYS} days, and turning story history off stops this and deletes it."
)
DEFAULT_RATE_LIMIT_RPM = 30
# One catch-up makes about 5-8 POSTs, so 600 leaves room for roughly 75 readers a minute per shared IP.
DEFAULT_TRUSTED_RATE_LIMIT_RPM = 600
# Fixed ranges the providers document. Lists that change are fetched from PROVIDER_RANGE_URLS.
BUILTIN_PROVIDER_CIDRS = (
    # Anthropic outbound: https://platform.claude.com/docs/en/api/ip-addresses
    "160.79.104.0/21",
    "153.61.208.0/20",
    # Google Connected Apps: https://developers.google.com/connected-apps/gpc/prerequisites
    "108.177.64.0/20",
    "142.250.88.0/22",
    "172.217.80.0/20",
    "192.178.20.0/22",
    "192.179.0.0/20",
    "74.125.232.0/24",
    "136.121.40.0/21",
)
PROVIDER_RANGE_URLS = (
    "https://openai.com/chatgpt-connectors.json",
    "https://developers.google.com/static/crawling/ipranges/user-triggered-fetchers-google.json",
    "https://developers.google.com/static/crawling/ipranges/user-triggered-agents.json",
)
PROVIDER_RANGE_REFRESH_SECONDS = 24 * 60 * 60
PROVIDER_RANGE_RETRY_SECONDS = 5 * 60
PROVIDER_RANGE_MAX_BYTES = 1024 * 1024
# Refuse anything broader, so a typo or a bad list (such as 0.0.0.0/0) cannot trust everyone.
MIN_TRUSTED_PREFIX_LENGTH = {4: 12, 6: 32}
MAX_RATE_LIMIT_IPS = 4096
DEFAULT_MAX_CONCURRENT_REQUESTS = 20
DEFAULT_REQUEST_TIMEOUT_SECONDS = 15.0

MCP_APP_URI = "ui://broadsheet/magazine-v2"
LEGACY_MCP_APP_URI = "ui://broadsheet/magazine"
MCP_APP_MIME = "text/html;profile=mcp-app"
INCLUDE_HTML_HINT = "Also return the whole page as HTML. The chat reader doesn't need it."
MCP_APP_HTML_PATH = SKILL_ROOT / "assets" / "mcp_app" / "magazine.html"
READER_STYLES_PATH = SKILL_ROOT / "assets" / "themes" / "editorial" / "styles.css"
ISSUE_END_JS_PATH = SKILL_ROOT / "assets" / "themes" / "editorial" / "issue_end.js"

ALLOWED_PROFILE_KEYS = {
    "publication",
    "subtitle",
    "reader_lens",
    "theme",
    "rss_feeds",
    "priority_sources",
    "gmail_query",
    "digested_label",
    "gemini_share_url",
    "issue_count",
    "story_history",
    "last_seen_at",
}


class SlidingWindowRateLimiter:
    """Zero-dependency thread-safe per-IP sliding-window rate limiter."""

    def __init__(self, max_requests: int = DEFAULT_RATE_LIMIT_RPM, window_seconds: int = 60) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self._lock = threading.Lock()
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def allow(self, key: str, now: float | None = None, *, max_requests: int | None = None) -> tuple[bool, int]:
        """Record one request for `key`. `max_requests` overrides the default limit for this call."""
        limit = self.max_requests if max_requests is None else max(1, max_requests)
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            dq = self._hits.get(key)
            if dq is None:
                if len(self._hits) >= MAX_RATE_LIMIT_IPS:
                    self._hits.popitem(last=False)
                dq = deque()
                self._hits[key] = dq
            else:
                self._hits.move_to_end(key)

            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= limit:
                retry_after = max(1, int(self.window_seconds - (ts - dq[0])) + 1)
                return False, retry_after

            dq.append(ts)
            return True, 0


IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def parse_trusted_cidr(value: str) -> IPNetwork:
    """Parse one CIDR, raising ValueError if it is malformed or too broad to trust."""
    network = ipaddress.ip_network(value.strip())
    if network.prefixlen < MIN_TRUSTED_PREFIX_LENGTH[network.version]:
        raise ValueError(f"Trusted IP range '{network}' is too broad.")
    return network


def parse_provider_range_json(text: str) -> list[IPNetwork]:
    """Parse the `{"prefixes": [{"ipv4Prefix": ...}, {"ipv6Prefix": ...}]}` format OpenAI and Google publish."""
    networks = [
        parse_trusted_cidr(entry[key])
        for entry in json.loads(text)["prefixes"]
        for key in ("ipv4Prefix", "ipv6Prefix")
        if key in entry
    ]
    if not networks:
        raise ValueError("Published IP range list is empty.")
    return networks


def _collapse_networks(networks: Iterable[IPNetwork]) -> list[IPNetwork]:
    """Merge adjacent and duplicate ranges (IPv4 and IPv6 must be collapsed separately)."""
    items = list(networks)
    return [
        merged
        for version in (4, 6)
        for merged in ipaddress.collapse_addresses(n for n in items if n.version == version)
    ]


class TrustedProviderRanges:
    """IP ranges that assistants call from, where many readers share one address.

    A match only raises the caller's rate limit. It is not authentication.
    """

    def __init__(self, cidrs: Iterable[str] = (), *, urls: Iterable[str] = ()) -> None:
        self._fixed = [parse_trusted_cidr(c) for c in (*BUILTIN_PROVIDER_CIDRS, *cidrs)]
        self._urls = tuple(urls)
        self._fetched: dict[str, list[IPNetwork]] = {}
        self._networks = _collapse_networks(self._fixed)
        self._lock = threading.Lock()
        self._refreshing = False
        self._next_refresh = 0.0

    def contains(self, ip: str) -> bool:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        return any(addr in network for network in self._networks)

    def refresh(self) -> None:
        """Fetch every published list. A list that fails keeps its last good copy."""
        failed = False
        for url in self._urls:
            try:
                text = safe_fetch_text(url, timeout=10, max_bytes=PROVIDER_RANGE_MAX_BYTES, require_https=True)
                self._fetched[url] = parse_provider_range_json(text)
            except Exception as exc:  # noqa: BLE001 - a bad list must never stop the server
                failed = True
                sys.stderr.write(f"[broadsheet-mcp-http] Could not refresh IP ranges from {url}: {exc}\n")
        self._networks = _collapse_networks([*self._fixed, *(n for nets in self._fetched.values() for n in nets)])
        with self._lock:
            delay = PROVIDER_RANGE_RETRY_SECONDS if failed else PROVIDER_RANGE_REFRESH_SECONDS
            self._next_refresh = time.monotonic() + delay
            self._refreshing = False

    def refresh_if_due(self) -> None:
        """Start a background refresh when one is due.

        Requests call this, because Cloud Run may pause timers and threads between requests.
        """
        if not self._urls:
            return
        with self._lock:
            if self._refreshing or time.monotonic() < self._next_refresh:
                return
            self._refreshing = True
        threading.Thread(target=self.refresh, name="provider-ranges", daemon=True).start()


def extract_client_ip(
    remote_addr: str,
    xff_header: str | None,
    *,
    trust_proxy: bool = False,
    trusted_proxy_hops: int = 1,
) -> str:
    """Safely extract client IP from proxy chain without trusting client-spoofed leftmost entries.

    When behind a reverse proxy (e.g., Google Cloud Run / GFE), the proxy appends the true
    peer IP to the RIGHT side of X-Forwarded-For. Reading `parts[-trusted_proxy_hops]` prevents
    callers from spoofing arbitrary leftmost X-Forwarded-For entries to evade rate limits.
    """
    if not trust_proxy or not xff_header:
        return remote_addr or "unknown"
    parts = [p.strip() for p in xff_header.split(",") if p.strip()]
    if not parts:
        return remote_addr or "unknown"
    hops = max(1, trusted_proxy_hops)
    idx = len(parts) - hops
    if idx < 0:
        return parts[0]
    return parts[idx]


class BroadsheetMCPServer:
    """Zero-dependency MCP JSON-RPC 2.0 dispatcher.

    - In local stdio mode (`remote_mode=False`), maintains a single local session cache.
    - In remote HTTP mode (`remote_mode=True`), runs **100% statelessly by default**
      (`stateless=True`) for horizontal Cloud Run scaling with zero cross-user risk and zero
      post-request retention. Pass `stateless=False` only for single-instance stateful sessions
      keyed by cryptographically random `Mcp-Session-Id`.
    """

    def __init__(
        self,
        *,
        remote_mode: bool = False,
        stateless: bool | None = None,
        session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
        cloud_memory: FirestoreMemoryStore | None = None,
        oauth_server: BroadsheetOAuthServer | None = None,
        editor_mode: str | None = None,
        editor_model: str | None = None,
        editor_timeout_s: float | None = None,
        editor_transport_fn: Any = None,
        editor_metrics_sink: Any = None,
        read_articles: bool | None = None,
        keep_originals: bool | None = None,
    ) -> None:
        self.remote_mode = remote_mode
        self.stateless = remote_mode if stateless is None else bool(stateless)
        self.session_ttl_seconds = max(1, session_ttl_seconds)
        self.cloud_memory = cloud_memory
        self.oauth_server = oauth_server
        self.editor_mode = resolve_editor_mode(editor_mode)
        self.editor_model = resolve_editor_model(editor_model)
        self.editor_timeout_s = resolve_editor_timeout(editor_timeout_s)
        self._editor_transport_fn = editor_transport_fn
        self._editor_metrics_sink = editor_metrics_sink or self._default_editor_metrics_sink
        # On a reader's own computer their assistant can open links itself, so only the hosted server reads by default.
        setting = os.environ.get("BROADSHEET_READ_ARTICLES", "").strip().lower()
        default = setting in ("1", "true", "on") if setting else remote_mode
        self.read_articles = default if read_articles is None else read_articles
        # Off until the operator has turned on expiry for the records, which the privacy policy promises.
        keep = os.environ.get("BROADSHEET_KEEP_ORIGINALS", "").strip().lower() in ("1", "true", "on")
        self.keep_originals = keep if keep_originals is None else keep_originals
        self._shadow_sem = threading.BoundedSemaphore(4)
        self._shadow_threads_lock = threading.Lock()
        self._shadow_threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        # session_id -> {"last_access": float, "issues": OrderedDict[issue_id, dict]}
        self._sessions: OrderedDict[str, dict[str, Any]] = OrderedDict()
        if not remote_mode and not self.stateless:
            self._sessions[LOCAL_STDIO_SESSION_ID] = {
                "last_access": time.monotonic(),
                "issues": OrderedDict(),
            }

    @staticmethod
    def _default_editor_metrics_sink(record: dict[str, Any]) -> None:
        # Log ONLY anonymized numeric scorecards (zero user text, URLs, or personal data)
        sys.stderr.write(f"[broadsheet-editor-eval] {json.dumps(record, ensure_ascii=False)}\n")
        sys.stderr.flush()

    def _dispatch_shadow_editor(
        self,
        bundle: dict[str, Any],
        *,
        reader_lens: str,
        hot_roster: list[dict[str, Any]] | None,
        articles: dict[str, dict[str, Any]] | None = None,
    ) -> str:
        """Run shadow Gemini Managing Editor out-of-band on an immutable snapshot without blocking build."""
        if not self._shadow_sem.acquire(blocking=False):
            return "shadow_skipped_busy"
        shadow_bundle = copy.deepcopy(bundle)
        shadow_roster = copy.deepcopy(hot_roster) if hot_roster else None

        def _worker() -> None:
            try:
                maybe_edit_bundle(
                    shadow_bundle,
                    reader_lens=reader_lens,
                    hot_roster=shadow_roster,
                    mode="shadow",
                    model=self.editor_model,
                    timeout_s=self.editor_timeout_s,
                    transport_fn=self._editor_transport_fn,
                    metrics_sink=self._editor_metrics_sink,
                    articles=articles,
                )
            finally:
                self._shadow_sem.release()

        t = threading.Thread(target=_worker, name="broadsheet-editor-shadow", daemon=True)
        with self._shadow_threads_lock:
            self._shadow_threads = [th for th in self._shadow_threads if th.is_alive()]
            self._shadow_threads.append(t)
        t.start()
        return "shadow_queued"

    def wait_for_shadow_tasks(self, timeout: float = 5.0) -> None:
        """Join any in-flight background shadow evaluation threads (useful for tests/shutdown)."""
        with self._shadow_threads_lock:
            threads = list(self._shadow_threads)
        deadline = time.monotonic() + max(0.0, timeout)
        for th in threads:
            remaining = max(0.0, deadline - time.monotonic())
            th.join(timeout=remaining)

    def _apply_editorial_pass(
        self,
        bundle: dict[str, Any],
        *,
        reader_lens: str,
        auth_uid: str | None = None,
        auth_scopes: frozenset[str] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]] | None, bool, str, dict[str, dict[str, Any]]]:
        """Read the public articles behind the stories, then run the optional Managing Editor (`off` | `shadow` | `on`)."""
        granted_scopes = auth_scopes or frozenset()
        can_read_cloud = bool(auth_uid and self.cloud_memory is not None and "broadsheet:read" in granted_scopes)
        hot_roster: list[dict[str, Any]] | None = None
        if can_read_cloud and self.cloud_memory is not None and auth_uid:
            try:
                hot_roster = self.cloud_memory.get_hot_roster(auth_uid)
            except Exception:
                hot_roster = None

        articles: dict[str, dict[str, Any]] = {}
        read_started = time.monotonic()
        if self.read_articles:
            articles = read_story_sources(((bundle.get("editions") or [{}])[0]).get("stories") or [])
        read_ms = int((time.monotonic() - read_started) * 1000)
        saving: threading.Thread | None = None
        if articles and self.cloud_memory is not None:
            # Articles are public, so keep them for every issue. Save while the editor works, so nobody waits for it.
            saving = threading.Thread(
                target=self._save_articles,
                args=(list(articles.values()),),
                kwargs={"uid": auth_uid if can_read_cloud and auth_uid else "", "read_ms": read_ms},
                daemon=True,
            )
            saving.start()

        editor_applied = False
        editor_status = "disabled"
        if self.editor_mode == "on":
            bundle, ed_report = maybe_edit_bundle(
                bundle,
                reader_lens=reader_lens,
                hot_roster=hot_roster,
                mode="on",
                model=self.editor_model,
                timeout_s=self.editor_timeout_s,
                transport_fn=self._editor_transport_fn,
                metrics_sink=self._editor_metrics_sink,
                articles=articles,
            )
            editor_applied = bool(ed_report.get("applied"))
            editor_status = str(ed_report.get("status") or "disabled")
        elif self.editor_mode == "shadow":
            editor_status = self._dispatch_shadow_editor(
                bundle,
                reader_lens=reader_lens,
                hot_roster=hot_roster,
                articles=articles,
            )
        if saving is not None:
            # Cloud Run can pause the server after a response, so finish first.
            saving.join(timeout=5.0)
        return bundle, hot_roster, editor_applied, editor_status, articles

    def _save_articles(self, articles: list[dict[str, Any]], *, uid: str, read_ms: int) -> None:
        """Save the articles, and count how many were saved already. Logs the kind of error only, never a link or a reader."""
        counts: dict[str, int] | None = None
        # The count has to come first, so it gets a short time limit. A slow count is skipped, and never stops a save.
        counter = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            use = counter.submit(self.cloud_memory.library_use, articles, uid=uid, read_ms=read_ms)
            counts = use.result(timeout=LIBRARY_COUNT_SECONDS)
        except Exception as exc:
            print(f"[broadsheet-library] use not counted: {type(exc).__name__}", file=sys.stderr)
        finally:
            counter.shutdown(wait=False)
        try:
            self.cloud_memory.library.save(articles)
        except Exception as exc:
            # The issue is fine without the saved copy.
            print(f"[broadsheet-library] articles not saved: {type(exc).__name__}", file=sys.stderr)
        if counts:
            try:
                self.cloud_memory.add_library_totals(counts)
            except Exception as exc:
                print(f"[broadsheet-library] use not counted: {type(exc).__name__}", file=sys.stderr)

    # ------------------------------------------------------------------
    # Isolated per-session cache lifecycle
    # ------------------------------------------------------------------
    def _prune_expired_sessions_locked(self, now: float) -> None:
        if not self.remote_mode:
            return
        expired = [
            sid
            for sid, sess in self._sessions.items()
            if (now - sess["last_access"]) > self.session_ttl_seconds
        ]
        for sid in expired:
            self._sessions.pop(sid, None)

    def create_session(self) -> str:
        """Mint a new isolated session ID for stateful Streamable HTTP clients."""
        if self.stateless:
            return ""
        if not self.remote_mode:
            return LOCAL_STDIO_SESSION_ID
        now = time.monotonic()
        sid = secrets.token_urlsafe(32)
        with self._lock:
            self._prune_expired_sessions_locked(now)
            while len(self._sessions) >= MAX_ACTIVE_SESSIONS:
                self._sessions.popitem(last=False)
            self._sessions[sid] = {"last_access": now, "issues": OrderedDict()}
        return sid

    def has_session(self, session_id: str | None) -> bool:
        if self.stateless or not session_id:
            return False
        now = time.monotonic()
        with self._lock:
            self._prune_expired_sessions_locked(now)
            return session_id in self._sessions

    def delete_session(self, session_id: str | None) -> bool:
        """Immediately purge an isolated session and all of its cached issues."""
        if self.stateless or not session_id:
            return False
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def _effective_session_id(self, session_id: str | None) -> str | None:
        if self.stateless:
            return None
        if not self.remote_mode:
            return session_id or LOCAL_STDIO_SESSION_ID
        return session_id if (session_id and self.has_session(session_id)) else None

    def _store_issue(
        self,
        bundle: dict[str, Any],
        *,
        session_id: str | None,
        theme: str = "editorial",
        html_text: str | None = None,
    ) -> tuple[str, bool]:
        """Store issue ONLY in the caller's isolated session. Never falls back to shared storage."""
        issue_id = f"issue-{uuid.uuid4().hex[:8]}"
        eff_sid = self._effective_session_id(session_id)
        if eff_sid is None:
            # Stateless remote call: return ephemeral ID without retaining anything in memory
            return issue_id, False

        now = time.monotonic()
        with self._lock:
            self._prune_expired_sessions_locked(now)
            sess = self._sessions.get(eff_sid)
            if sess is None:
                return issue_id, False
            sess["last_access"] = now
            self._sessions.move_to_end(eff_sid)
            issues: OrderedDict[str, dict[str, Any]] = sess["issues"]
            issues[issue_id] = {
                "issue_id": issue_id,
                "bundle": bundle,
                "theme": theme,
                "html": html_text,
            }
            while len(issues) > MAX_ISSUES_PER_SESSION:
                issues.popitem(last=False)
        return issue_id, True

    def _get_cached_issue(self, issue_id: str, *, session_id: str | None) -> dict[str, Any]:
        eff_sid = self._effective_session_id(session_id)
        if eff_sid is None:
            raise ValueError(
                "No active MCP session. Initialize a session with 'Mcp-Session-Id' or pass 'bundle' directly."
            )
        now = time.monotonic()
        with self._lock:
            self._prune_expired_sessions_locked(now)
            sess = self._sessions.get(eff_sid)
            if sess is None:
                raise ValueError("MCP session expired or not found. Please initialize a new session.")
            sess["last_access"] = now
            self._sessions.move_to_end(eff_sid)
            issues: OrderedDict[str, dict[str, Any]] = sess["issues"]
            if not issues:
                raise ValueError("No issues have been built in this session yet.")
            if issue_id in ("latest", ""):
                return next(reversed(issues.values()))
            if issue_id not in issues:
                raise ValueError(f"Issue '{issue_id}' not found in your current session.")
            return issues[issue_id]

    def _delete_cached_issue(self, issue_id: str, *, session_id: str | None) -> list[str]:
        eff_sid = self._effective_session_id(session_id)
        if eff_sid is None:
            raise ValueError("No active MCP session to delete issues from.")
        now = time.monotonic()
        with self._lock:
            self._prune_expired_sessions_locked(now)
            sess = self._sessions.get(eff_sid)
            if sess is None:
                return []
            sess["last_access"] = now
            issues: OrderedDict[str, dict[str, Any]] = sess["issues"]
            if issue_id == "all":
                removed = list(issues.keys())
                issues.clear()
                return removed
            if issue_id in ("latest", "") and issues:
                last_key, _ = issues.popitem(last=True)
                return [last_key]
            if issue_id in issues:
                issues.pop(issue_id, None)
                return [issue_id]
            return []

    @staticmethod
    def _summarize_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
        editions = bundle.get("editions") or []
        latest = editions[0] if editions else {}
        stories = latest.get("stories") or []
        summary: dict[str, Any] = {
            "publication": bundle.get("publication", "BROADSHEET"),
            "edition_count": len(editions),
            "date": latest.get("date_iso", ""),
            "story_count": len(stories),
            "total_read_minutes": latest.get("total_read_minutes", 0),
            "scan_seconds": scan_seconds(stories),
            "headlines": [
                {
                    "number": s.get("number"),
                    "rubric": s.get("rubric", ""),
                    "headline": s.get("headline", ""),
                    "read_minutes": s.get("read_minutes", 1),
                    "source_count": len(s.get("links") or []),
                }
                for s in stories
            ],
        }
        failed_feeds = latest.get("failed_feeds")
        if failed_feeds:
            summary["failed_feeds"] = list(failed_feeds)
        return summary

    def _sends_page(self, args: dict[str, Any]) -> bool:
        """The chat reader draws the issue from its data, so the hosted server adds the whole page only when it's wanted."""
        default = not self.remote_mode or bool(args.get("offline"))
        return bool(args.get("include_html", default))

    def _reader_resource_meta(self) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "ui": {
                "csp": {"connectDomains": [], "resourceDomains": []},
                "prefersBorder": True,
            },
            "openai/ui": {
                "availableDisplayModes": ["inline", "fullscreen"],
                "preferredDisplayMode": "fullscreen",
            },
            "openai/widgetDescription": (
                "Shows every story in the issue, with summaries and source links. Don't repeat or summarize them in chat."
            ),
        }
        if self.oauth_server is not None:
            # OpenAI requires the app's domain. It isn't in `ui.domain`, because Claude refuses a page with this value there.
            meta["openai/widgetDomain"] = self.oauth_server.issuer_url
        return meta

    @staticmethod
    def _ui_meta() -> dict[str, Any]:
        return {
            "ui": {
                "resourceUri": MCP_APP_URI,
                "visibility": ["model", "app"],
            },
            "openai/outputTemplate": MCP_APP_URI,
        }

    # ------------------------------------------------------------------
    # Tool definitions (accurate annotations, schemas & MCP Apps UI meta)
    # ------------------------------------------------------------------
    def list_tools(
        self,
        *,
        auth_uid: str | None = None,
        auth_scopes: frozenset[str] | None = None,
    ) -> list[dict[str, Any]]:
        theme_ids = [t["id"] for t in list_themes()] or [
            "brief",
            "editorial",
            "in-depth",
        ]
        ui_meta = self._ui_meta()

        tools: list[dict[str, Any]] = [
            {
                "name": "broadsheet_list_themes",
                "description": (
                    "List the ways an issue can open. Every issue uses the same page: 'editorial' and 'brief' start "
                    "with the stories closed, and 'in-depth' starts with them open."
                ),
                "annotations": {
                    "title": "List Broadsheet Themes",
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": False,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "themes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "displayName": {"type": "string"},
                                    "description": {"type": "string"},
                                    "version": {"type": "string"},
                                },
                                "required": ["id", "displayName", "description"],
                            },
                        }
                    },
                    "required": ["themes"],
                },
            },
            {
                "name": "broadsheet_ingest_markdown",
                "description": (
                    "Parse structured Broadsheet Markdown into a validated, sanitized "
                    "Issue Bundle JSON v1.0 and store it in the caller's isolated session."
                ),
                "annotations": {
                    "title": "Ingest Markdown Digest",
                    "readOnlyHint": False,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    # The hosted server opens the public articles that the digest links to.
                    "openWorldHint": self.read_articles,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "markdown": {
                            "type": "string",
                            "description": (
                                "Structured Markdown digest formatted with numbered story headings "
                                "('## 1. Headline') and optional labeled sections: '**Beat**: <label>', "
                                "'**By the Numbers**' (bulleted '- value — label' metrics), "
                                "'**What's the TL;DR**' (concise facts), '**Why It Matters**' "
                                "(role-specific takeaway), '**Pull Quote**', '**More Details**' "
                                "(new details without repeating TL;DR), and '**Sources**' "
                                "(numbered Markdown links with optional '— Primary|Paper|Reporting|Analysis' tags)."
                            ),
                        },
                        "publication": {"type": "string", "description": "Optional masthead title override."},
                        "subtitle": {"type": "string", "description": "Optional masthead subtitle override."},
                        "reader_lens": {"type": "string", "description": "Optional Why It Matters lens label."},
                        "issue_number": {"type": "integer", "minimum": 1, "default": 1},
                        "date": {"type": "string", "description": "Optional ISO date/timestamp (e.g. 2026-12-22)."},
                        "timezone": {"type": "string", "description": READER_TIMEZONE_HINT},
                        "source_kind": {"type": "string", "default": "markdown"},
                        "include_bundle": {"type": "boolean", "default": True},
                    },
                    "required": ["markdown"],
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "cached": {"type": "boolean"},
                        "resource_uri": {"type": "string"},
                        "summary": {"type": "object"},
                        "bundle": {"type": "object"},
                    },
                    "required": ["issue_id", "cached", "summary"],
                },
            },
            {
                "name": "broadsheet_ingest_rss",
                "description": (
                    "Combines the public RSS 2.0 or Atom feeds you choose (or a built-in curated demo preset) "
                    "into one Issue Bundle JSON v1.0 in the caller's isolated session, with repeated links "
                    "dropped, short previews (up to 100 words), and links to the original sources. Fetches "
                    "feeds in parallel under a single time limit and skips feeds that fail when others succeed. "
                    f"Takes up to {MAX_FEEDS} feeds. `coverage` counts the feeds that opened and failed and the new articles, and "
                    "`waiting` lists the articles that didn't fit, by title. Articles from several feeds about one event come first, and `reports` counts those feeds. A feed that failed is read from where it stopped when it opens again. "
                    "Enforces DNS-pinned SSRF protection, redirect caps, byte caps, and XXE filtering."
                ),
                "annotations": {
                    "title": "Ingest Public RSS/Atom Feeds",
                    "readOnlyHint": False,
                    "destructiveHint": False,
                    "idempotentHint": False,
                    "openWorldHint": True,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "urls": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "maxItems": MAX_FEEDS,
                            "description": (
                                "Public http:// or https:// RSS/Atom feed URLs chosen by the reader. Optional when demo=true or "
                                f"preset is set. {FEED_ADDRESS_HINT}"
                            ),
                        },
                        "demo": {
                            "type": "boolean",
                            "default": False,
                            "description": "When true, fetches the curated AI & Tech overlapping sample feeds (last 7 days, up to 20 articles) for a quick first-run demo.",
                        },
                        "preset": {
                            "type": "string",
                            "enum": sorted(DEMO_FEED_PRESETS.keys()),
                            "description": "Optional curated public feed preset name (e.g. 'ai-tech') used when urls is omitted.",
                        },
                        "topic_pack": {
                            "type": "string",
                            "enum": topic_pack_ids(),
                            "description": "Optional curated primary-source starter topic pack ('ai-frontier', 'systems-engineering', 'markets-macro', 'founders', 'biotech') used when urls/demo/preset are omitted.",
                        },
                        "max_stories": {"type": "integer", "minimum": 1, "maximum": 25, "default": 8},
                        "offset": {
                            "type": "integer",
                            "minimum": 0,
                            "default": 0,
                            "description": "Articles to skip, to get the ones that didn't fit in an earlier call with the same feeds and since_hours.",
                        },
                        "since_hours": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 720,
                            "description": f"How far back to look. With more than {LONG_LIST_FEEDS} feeds, the default is a week.",
                        },
                        "timezone": {
                            "type": "string",
                            "description": READER_TIMEZONE_HINT,
                        },
                        "publication": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "reader_lens": {"type": "string"},
                        "issue_number": {"type": "integer", "minimum": 1, "default": 1},
                        "include_bundle": {"type": "boolean", "default": True},
                    },
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "cached": {"type": "boolean"},
                        "resource_uri": {"type": "string"},
                        "summary": {"type": "object"},
                        "bundle": {"type": "object"},
                        "demo_preset": {"type": "string"},
                        "topic_pack": {"type": "string"},
                        "feed_urls": {"type": "array", "items": {"type": "string"}},
                        "synthesis_guidance": {"type": "string"},
                        "coverage": {"type": "object"},
                        "waiting": {"type": "array", "items": {"type": "object"}},
                    },
                    "required": ["issue_id", "cached", "summary"],
                },
            },
            {
                "name": "broadsheet_render",
                "description": (
                    "Render an Issue Bundle JSON (supplied directly or referenced by session issue_id) "
                    "into a sanitized interactive magazine and display it in the MCP Apps viewer."
                ),
                "annotations": {
                    "title": "Render Issue to Interactive Magazine",
                    "readOnlyHint": False,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": False,
                },
                "_meta": ui_meta,
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string", "description": "Session issue_id (or 'latest')."},
                        "bundle": {"type": "object", "description": "Direct Issue Bundle JSON v1.0 object."},
                        "theme": {"type": "string", "enum": theme_ids, "default": "editorial", "description": THEME_DESCRIPTION},
                        "target": {"type": "string", "enum": ["browser", "antigravity"], "default": "browser"},
                        "offline": {
                            "type": "boolean",
                            "default": False,
                            "description": "Produce self-contained HTML with no external scripts, fonts, stylesheets, or browser storage, ready to embed in a chat app. The page has no Save button.",
                        },
                        "publication": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "reader_lens": {"type": "string"},
                        "output_path": {
                            "type": "string",
                            "description": "Optional local file path to write HTML (local stdio mode only).",
                        },
                        "include_html": {
                            "type": "boolean",
                            "default": not self.remote_mode,
                            "description": INCLUDE_HTML_HINT,
                        },
                    },
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "theme": {"type": "string"},
                        "target": {"type": "string"},
                        "offline": {"type": "boolean"},
                        "html_bytes": {"type": "integer"},
                        "external_font_urls": {"type": "array", "items": {"type": "string"}},
                        "external_resource_urls": {"type": "array", "items": {"type": "string"}},
                        "output_path": {"type": "string"},
                        "summary": {"type": "object"},
                        "bundle": {"type": "object"},
                        "html": {"type": "string"},
                        "how_to_save": {"type": "string"},
                    },
                    "required": ["issue_id", "theme", "target", "offline", "html_bytes", "external_font_urls", "external_resource_urls", "summary"],
                },
            },
            {
                "name": "broadsheet_build",
                "description": (
                    "Build and display a Broadsheet issue in the MCP Apps viewer. Pass exactly ONE of: "
                    "(1) structured `stories` array (preferred — merged, fluff-free stories tailored to the reader's lens, "
                    "with one-sentence `tldr` (<=25 words), non-repeating `more_details`, matching `arc_id` from hot_roster, and verified original `sources` URLs), "
                    "(2) structured `markdown` digest, "
                    "(3) public `rss_urls` to combine feeds with repeated links dropped and links to originals, OR "
                    "(4) a curated starter `topic_pack` ('ai-frontier', 'systems-engineering', 'markets-macro', 'founders', or 'biotech'). "
                    "The hosted server opens each story's main public links to add substance and check figures. "
                    "`articles_read` lists what it opened. It follows robots.txt and doesn't open email links or read past paywalls. "
                    + NO_RECAP_GUIDE
                ),
                "annotations": {
                    "title": "Build Broadsheet Magazine Issue",
                    "readOnlyHint": False,
                    "destructiveHint": False,
                    "idempotentHint": False,
                    "openWorldHint": True,
                },
                "_meta": ui_meta,
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "stories": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": MAX_STORIES,
                            "description": (
                                "Preferred structured input: a merged, distinct story for everything that matters to the reader, most important first, with zero hype filler, "
                                "one-sentence `tldr` (<=25 words), concrete role-specific `why_it_matters`, non-repeating `more_details`, "
                                "optional `arc`/`arc_id` matching `hot_roster`, and verified original HTTP(S) `sources`."
                            ),
                            "items": {
                                "type": "object",
                                "properties": {
                                    "headline": {"type": "string"},
                                    "rubric": {"type": "string", "description": "The story's own subject in one to three words (e.g. 'ENERGY', 'ROBOTICS', 'TRADE POLICY')."},
                                    "arc": {"type": "string", "description": "Optional matching Story Arc title from hot_roster."},
                                    "arc_id": {"type": "string", "description": "Optional matching Story Arc slug ID from hot_roster."},
                                    "delta": {"type": "string", "description": "What changed in this Story Arc since the last issue, in one sentence. The page shows it above the summary, so don't repeat `tldr`."},
                                    "published": {"type": "string", "description": "Date the original was published, as YYYY-MM-DD. The page shows it on older stories."},
                                    "correction": {
                                        "type": "string",
                                        "description": "Only when you correct a story in an issue you already delivered: one sentence on what was wrong and what is right. The page shows it on the story.",
                                    },
                                    "differences": {
                                        "type": "array",
                                        "minItems": 2,
                                        "maxItems": MAX_DIFFERENCES,
                                        "description": (
                                            "Only when sources disagree and it changes the story: what each one says. "
                                            "The page shows them as \"Where sources differ\"."
                                        ),
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "source": {"type": "string", "description": "Who says it, such as a publication."},
                                                "claim": {"type": "string", "description": "What it says in one short sentence. For a figure, say what it counts."},
                                            },
                                            "required": ["source", "claim"],
                                        },
                                    },
                                    "tldr": {"type": "string", "description": "One factual sentence (<=25 words), zero hype. Put other facts in `more_details`."},
                                    "why_it_matters": {"type": "string", "description": "One or two short sentences (<=25 words) on what this changes for the reader."},
                                    "more_details": {"type": "string", "description": "The substance behind the summary, as long as the story needs, in short paragraphs. Never repeat `tldr`."},
                                    "pull_quote": {"type": "string"},
                                    "evidence": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                        "description": (
                                            "For a story from an email or a paid post, which the server can't open: the exact passage "
                                            "behind each figure and main claim, not the whole email. Never shown in the "
                                            "issue. Never include the reader's name, email address, or personal links."
                                        ),
                                    },
                                    "stats": {
                                        "type": "array",
                                        "maxItems": 4,
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "value": {"type": "string"},
                                                "label": {"type": "string"},
                                            },
                                            "required": ["value", "label"],
                                        },
                                    },
                                    "sources": {
                                        "type": "array",
                                        "maxItems": 10,
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "label": {"type": "string"},
                                                "url": {"type": "string"},
                                                "role": {
                                                    "type": "string",
                                                    "enum": list(SOURCE_ROLES),
                                                    "description": "What the source is. Primary means the original document, post, or data.",
                                                },
                                                "access": {
                                                    "type": "string",
                                                    "enum": list(SOURCE_ACCESS),
                                                    "description": "Whether the reader can open it: free, paid, or preview (only part is public).",
                                                },
                                            },
                                            "required": ["label", "url"],
                                        },
                                    },
                                },
                                "required": ["headline", "tldr", "sources"],
                            },
                        },
                        "intro": {"type": "string", "description": "Optional opening note of 1–2 sentences. The page shows it only when `since` is over 14 days ago."},
                        "housekeeping": {"type": "string", "description": "Optional short note for the end of the issue, only for what the reader needs to know, such as a source that failed."},
                        "since": {
                            "type": "string",
                            "description": (
                                "The start of the period you checked, in UTC: the last_seen_at from broadsheet_catchup_state, or for "
                                "a first issue the time you searched from. The page shows the period and ends with \"That's everything "
                                "since Tuesday\". For feeds, also send `coverage`, and the page leaves that line out when something is missing. "
                                "For email, leave `since` out if the search failed or you didn't check everything since then."
                            ),
                        },
                        "coverage": {
                            "type": "object",
                            "description": (
                                "Only for feeds: the `coverage` object from the result that listed their articles, unchanged. If you "
                                "asked for more with `offset`, send the last one. The page ends with how many articles the issue was "
                                "made from, and says \"That's everything\" only when no feed failed and no article went unchecked."
                            ),
                            "properties": {
                                "feeds": {"type": "integer", "minimum": 0, "description": "Feeds that opened."},
                                "failed": {"type": "integer", "minimum": 0, "description": "Feeds that didn't open."},
                                "articles": {"type": "integer", "minimum": 0, "description": "New articles in those feeds."},
                                "unchecked": {"type": "integer", "minimum": 0, "description": "Articles that weren't listed for you, even by title."},
                            },
                            "additionalProperties": False,
                        },
                        "skipped": {
                            "type": "array",
                            "maxItems": MAX_SKIPPED,
                            "description": "What you read and left out. Readers can open this list at the end of the issue. Write it after the stories.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "reason": {
                                        "type": "string",
                                        "enum": list(SKIP_REASONS),
                                        "description": "repeat: already covered. promotion: an ad or sales email. minor: less important.",
                                    },
                                },
                                "required": ["title", "reason"],
                            },
                        },
                        "markdown": {
                            "type": "string",
                            "description": (
                                "Structured Markdown digest formatted with numbered story headings "
                                "('## 1. Headline') and optional labeled sections: '**Beat**: <label>', "
                                "'**By the Numbers**' (bulleted '- value — label' metrics), "
                                "'**What's the TL;DR**' (concise facts), '**Why It Matters**' "
                                "(role-specific takeaway), '**Pull Quote**', '**More Details**' "
                                "(new details without repeating TL;DR), and '**Sources**' "
                                "(numbered Markdown links with optional '— Primary|Paper|Reporting|Analysis' tags)."
                            ),
                        },
                        "rss_urls": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "maxItems": MAX_FEEDS,
                            "description": (
                                f"Public RSS/Atom feed URLs you choose. {FEED_ADDRESS_HINT} Combines them into one issue "
                                "with short previews, repeated links dropped, and links to the original "
                                "sources (used if stories, markdown, and topic_pack are omitted)."
                            ),
                        },
                        "topic_pack": {
                            "type": "string",
                            "enum": topic_pack_ids(),
                            "description": (
                                "Curated primary-source starter topic pack ('ai-frontier', 'systems-engineering', "
                                "'markets-macro', 'founders', or 'biotech') for an instant first issue without "
                                "connecting email or pasting feed URLs."
                            ),
                        },
                        "theme": {"type": "string", "enum": theme_ids, "default": "editorial", "description": THEME_DESCRIPTION},
                        "target": {"type": "string", "enum": ["browser", "antigravity"], "default": "browser"},
                        "offline": {
                            "type": "boolean",
                            "default": False,
                            "description": "Produce self-contained HTML with no external scripts, fonts, stylesheets, or browser storage, ready to embed in a chat app. The page has no Save button.",
                        },
                        "max_stories": {"type": "integer", "minimum": 1, "maximum": 25, "default": 8},
                        "since_hours": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 720,
                            "description": f"How far back to look. With more than {LONG_LIST_FEEDS} feeds, the default is a week.",
                        },
                        "timezone": {
                            "type": "string",
                            "description": READER_TIMEZONE_HINT,
                        },
                        "publication": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "reader_lens": {"type": "string"},
                        "issue_number": {"type": "integer", "minimum": 1, "default": 1},
                        "date": {"type": "string"},
                        "source_kind": {"type": "string"},
                        "output_path": {
                            "type": "string",
                            "description": "Optional local file path to write HTML (local stdio mode only).",
                        },
                        "include_html": {
                            "type": "boolean",
                            "default": not self.remote_mode,
                            "description": INCLUDE_HTML_HINT,
                        },
                    },
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "cached": {"type": "boolean"},
                        "resource_uri": {"type": "string"},
                        "theme": {"type": "string"},
                        "target": {"type": "string"},
                        "offline": {"type": "boolean"},
                        "html_bytes": {"type": "integer"},
                        "external_font_urls": {"type": "array", "items": {"type": "string"}},
                        "external_resource_urls": {"type": "array", "items": {"type": "string"}},
                        "output_path": {"type": "string"},
                        "topic_pack": {"type": "string"},
                        "summary": {"type": "object"},
                        "bundle": {"type": "object"},
                        "html": {"type": "string"},
                        "how_to_save": {"type": "string"},
                    },
                    "required": ["issue_id", "cached", "theme", "target", "offline", "html_bytes", "external_font_urls", "external_resource_urls", "summary"],
                },
            },
        ]

        if self.stateless:
            # Stateless remote mode mutates zero server or disk state -> truly read-only
            stateless_descriptions = {
                "broadsheet_ingest_markdown": (
                    "Parse a structured Broadsheet Markdown digest into a validated Issue Bundle "
                    "JSON v1.0 with zero server retention."
                ),
                "broadsheet_ingest_rss": (
                    "Combines the public http(s) RSS 2.0 or Atom feeds you choose into one Issue "
                    "Bundle JSON v1.0 with zero server retention. Drops repeated links, caps "
                    "previews at 100 words, includes links to the original sources, fetches feeds "
                    "in parallel under a single time limit, and skips feeds that fail when others "
                    "succeed. Enforces DNS-pinned SSRF protection."
                ),
                "broadsheet_render": (
                    "Render a supplied Issue Bundle JSON into a sanitized interactive magazine "
                    "and display it in the MCP Apps "
                    "viewer with zero server retention. Pass include_html=true to also inspect HTML."
                ),
                "broadsheet_build": (
                    "Build and display a Broadsheet issue in the MCP Apps viewer with zero server retention: "
                    "pass structured markdown for a full issue with your own summaries "
                    "and notes, or pass public rss_urls to combine the public feeds you choose into "
                    "one issue, with short previews, repeated links dropped, and links to the "
                    "original sources. Pass include_html=true to also inspect HTML. "
                    + NO_RECAP_GUIDE
                ),
            }
            for t in tools:
                full_description = t["description"]
                if t["name"] in stateless_descriptions:
                    t["description"] = stateless_descriptions[t["name"]]
                    t["annotations"]["readOnlyHint"] = True
                if t["name"] in KEPT_TOOLS and self._keeps_originals(auth_uid, auth_scopes):
                    # App directories count a kept copy as a write, so these tools aren't read-only here.
                    t["annotations"]["readOnlyHint"] = False
                    t["description"] = t["description"].replace(" with zero server retention", "")
                    if t["name"] == "broadsheet_build":
                        t["description"] = full_description
                    if t["name"] != "broadsheet_render" and self.read_articles:
                        t["description"] += ARTICLES_KEPT_DESCRIPTION
                    t["description"] += KEPT_DESCRIPTION
                if t["name"] == "broadsheet_render":
                    t["inputSchema"]["required"] = ["bundle"]
                    t["inputSchema"]["properties"].pop("issue_id", None)

        if self.remote_mode:
            # Hide local-only/legacy fields from hosted schemas while still accepting them at runtime
            for t in tools:
                props = t["inputSchema"]["properties"]
                if t["name"] in ("broadsheet_render", "broadsheet_build"):
                    props.pop("output_path", None)
                    props.pop("target", None)
                if t["name"] in ("broadsheet_ingest_markdown", "broadsheet_build"):
                    props.pop("source_kind", None)

        if not self.stateless:
            tools.extend(
                [
                    {
                        "name": "broadsheet_get_issue",
                        "description": (
                            "Read a previously built issue from the caller's own isolated session by `issue_id` "
                            "(or 'latest') as a summary, Issue Bundle JSON, or HTML in any theme."
                        ),
                        "annotations": {
                            "title": "Get Session Broadsheet Issue",
                            "readOnlyHint": True,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "_meta": ui_meta,
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "issue_id": {"type": "string", "default": "latest"},
                                "format": {"type": "string", "enum": ["summary", "json", "html"], "default": "summary"},
                                "theme": {"type": "string", "enum": theme_ids, "description": THEME_DESCRIPTION},
                                "target": {"type": "string", "enum": ["browser", "antigravity"], "default": "browser"},
                                "offline": {"type": "boolean", "default": False},
                            },
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "issue_id": {"type": "string"},
                                "theme": {"type": "string"},
                                "summary": {"type": "object"},
                                "bundle": {"type": "object"},
                                "html": {"type": "string"},
                            },
                            "required": ["issue_id", "theme", "summary"],
                        },
                    },
                    {
                        "name": "broadsheet_delete_issue",
                        "description": (
                            "Immediately delete a cached issue (or 'all' issues) from the caller's own "
                            "isolated session memory."
                        ),
                        "annotations": {
                            "title": "Delete Session Issue",
                            "readOnlyHint": False,
                            "destructiveHint": True,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "issue_id": {
                                    "type": "string",
                                    "default": "latest",
                                    "description": "Specific session issue_id, 'latest', or 'all'.",
                                }
                            },
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "deleted_ids": {"type": "array", "items": {"type": "string"}},
                                "deleted_count": {"type": "integer"},
                            },
                            "required": ["deleted_ids", "deleted_count"],
                        },
                    },
                ]
            )

        if not self.remote_mode:
            tools.append(
                {
                    "name": "broadsheet_profile",
                    "description": (
                        "Read or update local Broadsheet display and feed preferences in "
                        "~/.config/broadsheet/profile.json."
                    ),
                    "annotations": {
                        "title": "Manage Local Broadsheet Profile",
                        "readOnlyHint": False,
                        "destructiveHint": False,
                        "idempotentHint": True,
                        "openWorldHint": False,
                    },
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["get", "set"], "default": "get"},
                            "updates": {
                                "type": "object",
                                "description": (
                                    "Allowed keys for action='set': publication, subtitle, reader_lens, "
                                    "theme, rss_feeds, priority_sources, gmail_query, digested_label, "
                                    "gemini_share_url, issue_count, last_seen_at, story_history (false stops keeping "
                                    "past stories and deletes the ones kept)."
                                ),
                                "additionalProperties": False,
                                "properties": {
                                    "publication": {"type": "string"},
                                    "subtitle": {"type": "string"},
                                    "reader_lens": {"type": "string"},
                                    "theme": {"type": "string", "enum": theme_ids, "description": THEME_DESCRIPTION},
                                    "rss_feeds": {"type": "array", "items": {"type": "string"}},
                                    "priority_sources": {"type": "array", "items": {"type": "string"}},
                                    "gmail_query": {"type": "string"},
                                    "digested_label": {"type": "string"},
                                    "gemini_share_url": {"type": "string"},
                                    "issue_count": {"type": "integer", "minimum": 1, "maximum": 30},
                                    "last_seen_at": {"type": "string"},
                                    "story_history": {"type": "boolean"},
                                },
                            },
                        },
                        "additionalProperties": False,
                    },
                    "outputSchema": {
                        "type": "object",
                        "properties": {
                            "profile": {"type": "object"},
                            "saved_path": {"type": "string"},
                        },
                        "required": ["profile"],
                    },
                }
            )
            tools.append(
                {
                    "name": "broadsheet_memory",
                    "description": (
                        "Manage local-only tiered SQLite FTS5 reading memory, catch-up window since your last check-in, "
                        "bi-temporal Story Arcs, saved stories, and depth-adaptive Go Deeper slices in "
                        "~/.config/broadsheet/memory.db (auto-migrates legacy memory.json; "
                        "local stdio mode only)."
                    ),
                    "annotations": {
                        "title": "Manage Local Broadsheet Memory",
                        "readOnlyHint": False,
                        "destructiveHint": False,
                        "idempotentHint": False,
                        "openWorldHint": False,
                    },
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "enum": [
                                    "catchup_window",
                                    "filter_digested",
                                    "mark_digested",
                                    "mark_seen",
                                    "save_dispatch",
                                    "recall",
                                    "list_arcs",
                                    "update_arc",
                                    "match_arc",
                                    "issue_context",
                                    "go_deeper_context",
                                    "export",
                                    "clear",
                                ],
                            },
                            "bundle": {"type": "object", "description": "Issue Bundle JSON for mark_seen."},
                            "source_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "External source/message/thread IDs to filter or hash locally (never stored raw).",
                            },
                            "source_kind": {
                                "type": "string",
                                "default": "gmail",
                                "description": "Namespace for source_ids (default: gmail).",
                            },
                            "advance_window": {
                                "type": "boolean",
                                "default": False,
                                "description": "For mark_digested, also advance last_seen_at after a quiet window.",
                            },
                            "story": {"type": "object", "description": "Story object for save_dispatch."},
                            "issue_date": {"type": "string"},
                            "tags": {"type": "array", "items": {"type": "string"}},
                            "arc_title": {"type": "string"},
                            "arc_id": {"type": "string"},
                            "arc_ids": {"type": "array", "items": {"type": "string"}},
                            "query": {"type": "string"},
                            "headline": {"type": "string"},
                            "text": {"type": "string"},
                            "entities": {"type": "array", "items": {"type": "string"}},
                            "aliases": {"type": "array", "items": {"type": "string"}},
                            "depth": {"type": "string", "enum": ["brief", "editorial", "go-deeper", "in-depth"]},
                            "as_of_date": {"type": "string"},
                            "mode": {"type": "string", "enum": ["auto", "current", "as_of", "reversal"], "default": "auto"},
                            "kind": {"type": "string", "enum": ["all", "saved", "arcs", "delivered"], "default": "all"},
                            "date_from": {"type": "string", "description": "Earliest issue date, YYYY-MM-DD."},
                            "date_to": {"type": "string", "description": "Latest issue date, YYYY-MM-DD."},
                            "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                            "status": {"type": "string", "enum": ["active", "dormant", "resolved", "archived", "all"], "default": "active"},
                            "title": {"type": "string"},
                            "milestone_headline": {"type": "string"},
                            "delta": {"type": "string"},
                            "sources": {"type": "array", "items": {"type": "object"}},
                            "rubric": {"type": "string"},
                            "date_iso": {"type": "string"},
                        },
                        "required": ["action"],
                        "additionalProperties": False,
                    },
                    "outputSchema": {"type": "object"},
                }
            )

        if auth_uid and self.cloud_memory is not None:
            for t in tools:
                if t["name"] in ("broadsheet_render", "broadsheet_build"):
                    t["outputSchema"]["properties"]["account_linked"] = {"type": "boolean"}
            tools.extend(
                [
                    {
                        "name": "broadsheet_catchup_state",
                        "description": (
                            "Read the signed-in reader's catch-up window since last visit (48h on first run), a window for "
                            "each source since any app last checked it (source_windows), "
                            "reading profile defaults, whether a catch-up may use Gmail (use_gmail), priority sources, active Story Arc hot roster, and recent_headlines from "
                            "the last issues. For a new reader, also returns "
                            "`first_issue`: how to deliver their first issue before any setup questions."
                        ),
                        "annotations": {
                            "title": "Get Catch-Up State",
                            "readOnlyHint": True,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {},
                            "additionalProperties": False,
                        },
                        "outputSchema": {"type": "object"},
                    },
                    {
                        "name": "broadsheet_filter_digested",
                        "description": (
                            "Filter external source/message IDs (e.g. Gmail message IDs) or article links against the reader's "
                            "already-digested one-way SHA-256 hashes without modifying Gmail. An article link counts as already "
                            "digested only when the reader marked it read. Returns only new IDs."
                        ),
                        "annotations": {
                            "title": "Filter Already-Digested Sources",
                            "readOnlyHint": True,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "source_ids": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": 200,
                                    "description": "Candidate external message/source IDs to check (hashed via SHA-256, never stored raw).",
                                },
                                "source_kind": {
                                    "type": "string",
                                    "default": "gmail",
                                    "description": "Namespace for source_ids (default: gmail).",
                                },
                            },
                            "required": ["source_ids"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "source_kind": {"type": "string"},
                                "total": {"type": "integer"},
                                "new": {"type": "array", "items": {"type": "string"}},
                                "already_digested": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["source_kind", "total", "new", "already_digested"],
                        },
                    },
                    {
                        "name": "broadsheet_commit_issue",
                        "description": (
                            "Call this right after you deliver an issue, without being asked, unless it's a demo. "
                            "Commit a delivered Broadsheet issue (or a quiet check-in window with 0 new items) "
                            "to the signed-in reader's account: advances last_seen_at, records canonical public "
                            "URL hashes, hashes digested source IDs, appends Story Arc milestones, and adds the stories to the "
                            "reader's story history. With `replaces`, it corrects a saved issue, and removes the stories you left out."
                        ),
                        "annotations": {
                            "title": "Commit Delivered Issue or Quiet Window",
                            "readOnlyHint": False,
                            # With `replaces`, it deletes the issue that it corrects.
                            "destructiveHint": True,
                            "idempotentHint": False,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "bundle": {
                                    "type": "object",
                                    "description": "Validated Issue Bundle JSON v1.0/v1.1 delivered to the reader (omit for a quiet-window check-in).",
                                },
                                "source_ids": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": 200,
                                    "description": "Optional message IDs covered by this check-in (stored only as SHA-256 hashes). Leave out article links.",
                                },
                                "source_kind": {
                                    "type": "string",
                                    "default": "gmail",
                                },
                                "advance_window": {
                                    "type": "boolean",
                                    "default": True,
                                    "description": "Advance last_seen_at to now (default: true).",
                                },
                                "sources_checked": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": list(TRACKED_SOURCES)},
                                    "description": (
                                        "Sources you searched for their whole window, even if nothing was new. "
                                        "'feeds' means the reader's saved feeds. Leave out a source that isn't connected in "
                                        "this app or whose search failed. Pass [] if you only used links or pasted text."
                                    ),
                                },
                                "replaces": {
                                    "type": "string",
                                    "description": (
                                        "To correct an issue you already saved, its saved_issue_id. The stories you left out are "
                                        "removed from history. Leave this empty for a new issue, even on the same day."
                                    ),
                                },
                            },
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "last_seen_at": {"type": "string"},
                                "sources_checked": {"type": "array", "items": {"type": "string"}},
                                "urls_recorded": {"type": "integer"},
                                "digested_sources_added": {"type": "integer"},
                                "arcs_updated": {"type": "array", "items": {"type": "string"}},
                                "stories_recorded": {"type": "integer"},
                                "saved_issue_id": {"type": "string"},
                                "stories_removed": {"type": "integer"},
                                "warnings": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["last_seen_at", "urls_recorded", "digested_sources_added", "arcs_updated"],
                        },
                    },
                    {
                        "name": "broadsheet_save_dispatch",
                        "description": (
                            "Save a story to the signed-in reader's account (with optional tags "
                            "and Story Arc linkage) so it can be recalled later. Use it when the reader asks to save a "
                            "story, such as 'save that' or 'save the second story'. Pass the story as it is in the issue."
                        ),
                        "annotations": {
                            "title": "Save Story",
                            "readOnlyHint": False,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "_meta": {
                            "ui": {
                                "visibility": ["model", "app"],
                            }
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "story": {
                                    "type": "object",
                                    "description": "Story object (headline, rubric, tldr/tldr_html, why/why_html, stats, links/sources, arc).",
                                },
                                "issue_date": {"type": "string"},
                                "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 12},
                                "arc_title": {"type": "string"},
                            },
                            "required": ["story"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "saved": {"type": "object"},
                                "warnings": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["saved"],
                        },
                    },
                    {
                        "name": "broadsheet_remove_saved",
                        "description": (
                            "Remove a story from the signed-in reader's saved stories, when they ask to. The story stays in "
                            "its issue."
                        ),
                        "annotations": {
                            "title": "Remove Saved Story",
                            "readOnlyHint": False,
                            "destructiveHint": True,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "_meta": {
                            "ui": {
                                "visibility": ["model", "app"],
                            }
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "headline": {"type": "string", "description": "The saved story's headline."},
                                "issue_date": {
                                    "type": "string",
                                    "description": "The saved story's issue_date. Leave it out to remove every saved story with this headline.",
                                },
                            },
                            "required": ["headline"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {"removed": {"type": "integer"}},
                            "required": ["removed"],
                        },
                    },
                    {
                        "name": "broadsheet_mark_read",
                        "description": (
                            "Mark stories read when the reader says they have read one or don't want it again. No app "
                            "shows them again unless there is an update. Set read=false to undo."
                        ),
                        "annotations": {
                            "title": "Mark Stories Read",
                            "readOnlyHint": False,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "_meta": {
                            "ui": {
                                "visibility": ["model", "app"],
                            }
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "stories": {
                                    "type": "array",
                                    "minItems": 1,
                                    "maxItems": MAX_READ_MARKS_PER_CALL,
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "headline": {"type": "string"},
                                            "links": {
                                                "type": "array",
                                                "items": {"type": "object"},
                                                "description": "The story's links, each with a url.",
                                            },
                                        },
                                        "required": ["headline"],
                                    },
                                },
                                "read": {"type": "boolean", "default": True},
                            },
                            "required": ["stories"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "read": {"type": "boolean"},
                                "stories": {"type": "integer"},
                            },
                            "required": ["read", "stories"],
                        },
                    },
                    {
                        "name": "broadsheet_go_deeper",
                        "description": (
                            "Only for a story in a Broadsheet issue or in the reader's saved stories. Don't use it to "
                            "answer other questions or search the web. "
                            "Give the reader the context they need before they open a story's original article: "
                            "background, what the original shows, what's disputed or new, and what to read in it. "
                            "Uses the source URLs, past Story Arc steps, and (when configured) grounded web search. "
                            "Parts with nothing sourced are left out. `deeper_text` is the same answer as plain text."
                        ),
                        "annotations": {
                            "title": "Go Deeper on Story",
                            "readOnlyHint": True,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": True,
                        },
                        "_meta": {
                            "ui": {
                                "visibility": ["model", "app"],
                            }
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "headline": {
                                    "type": "string",
                                    "description": "Story headline to research.",
                                },
                                "urls": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": 5,
                                    "description": "Primary or cited source URLs from the story.",
                                },
                                "summary": {
                                    "type": "string",
                                    "description": "Everything the reader has already seen on this story, including Keep reading (to avoid repeating it).",
                                },
                                "question": {
                                    "type": "string",
                                    "description": "Optional specific question or angle to check.",
                                },
                                "arc_title": {"type": "string"},
                                "arc_id": {"type": "string"},
                            },
                            "required": ["headline"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "deeper_html": {"type": "string"},
                                "deeper_text": {"type": "string"},
                                "links": {"type": "array", "items": {"type": "object"}},
                                "cached": {"type": "boolean"},
                                "mode": {"type": "string"},
                            },
                            "required": ["deeper_html", "links", "cached", "mode"],
                        },
                    },
                    {
                        "name": "broadsheet_recall",
                        "description": (
                            "Search the signed-in reader's past issues (delivered_stories, by topic and date_from/date_to) "
                            "and the public articles behind them (each match has its passage and link in article_matches; when searched_all_articles is false, "
                            "narrow the dates to reach older ones), "
                            "saved stories, and Story Arcs. To compare what an assistant sent with what the reader saw, "
                            "list kind='originals' and open one with original_id. Or export a portable "
                            "v2.0 JSON snapshot compatible with local `cli.py memory-import`."
                        ),
                        "annotations": {
                            "title": "Recall Past Stories & Arcs",
                            "readOnlyHint": True,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string", "default": ""},
                                "kind": {"type": "string", "enum": ["all", "saved", "arcs", "delivered", "originals"], "default": "all"},
                                "date_from": {"type": "string", "description": "Earliest issue date, YYYY-MM-DD."},
                                "date_to": {"type": "string", "description": "Latest issue date, YYYY-MM-DD."},
                                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                                "export_snapshot": {
                                    "type": "boolean",
                                    "default": False,
                                    "description": (
                                        "When true, returns a portable v2.0 snapshot of the reader's account. Story history "
                                        "comes separately: call again with each month in history_months."
                                    ),
                                },
                                "original_id": {
                                    "type": "string",
                                    "description": (
                                        "Returns one original in full: `received` is what the assistant sent, and "
                                        "`presented` is the issue that Broadsheet showed. Get IDs with kind='originals'."
                                    ),
                                },
                                "history_month": {
                                    "type": "string",
                                    "description": "With export_snapshot=true, returns that month (YYYY-MM) of story history.",
                                },
                            },
                            "additionalProperties": False,
                        },
                        "outputSchema": {"type": "object"},
                    },
                    {
                        "name": "broadsheet_import_snapshot",
                        "description": (
                            "Import a portable v2.0 JSON snapshot (e.g. from local `cli.py memory-export`) "
                            "into the signed-in reader's account, merging digested hashes, seen URLs, "
                            "Story Arcs (preserving supersession links and newer arc state), saved stories, and story history. "
                            "Accepts at most 200 items per section (and 100 milestones per arc) per call; "
                            "split larger exports into sequential batches."
                        ),
                        "annotations": {
                            "title": "Import Portable Memory Snapshot",
                            "readOnlyHint": False,
                            "destructiveHint": False,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "snapshot": {
                                    "type": "object",
                                    "description": "Portable Broadsheet v2.0 memory JSON object.",
                                }
                            },
                            "required": ["snapshot"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "imported": {"type": "boolean"},
                                "digested_sources_imported": {"type": "integer"},
                                "seen_urls_imported": {"type": "integer"},
                                "story_arcs_imported": {"type": "integer"},
                                "saved_dispatches_imported": {"type": "integer"},
                                "delivered_stories_imported": {"type": "integer"},
                                "last_seen_at": {"type": "string"},
                            },
                            "required": ["imported"],
                        },
                    },
                    {
                        "name": "broadsheet_profile",
                        "description": (
                            "Read or update the signed-in reader's Broadsheet preferences (publication title, "
                            "reader lens, whether stories start open, Gmail query string, whether a catch-up may use Gmail, priority sources, RSS feeds). "
                            "To add or drop some feeds or priority sources, use the add_ and remove_ fields. "
                            "Setting story_history to false permanently deletes the reader's past stories."
                        ),
                        "annotations": {
                            "title": "Manage Broadsheet Preferences",
                            "readOnlyHint": False,
                            # Turning story_history off deletes past stories, and a list replaces the saved one.
                            "destructiveHint": True,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "action": {"type": "string", "enum": ["get", "set"], "default": "get"},
                                "reset": {"type": "boolean", "default": False},
                                "updates": {
                                    "type": "object",
                                    "additionalProperties": False,
                                    "properties": {
                                        "publication": {"type": "string"},
                                        "subtitle": {"type": "string"},
                                        "reader_lens": {"type": "string"},
                                        "theme": {"type": "string", "enum": theme_ids, "description": THEME_DESCRIPTION},
                                        "rss_feeds": {
                                            "type": "array",
                                            "items": {"type": "string"},
                                            "description": f"Replaces the whole list, including feeds saved from other apps. {FEED_ADDRESS_HINT}",
                                        },
                                        "add_rss_feeds": {
                                            "type": "array",
                                            "items": {"type": "string"},
                                            "description": (
                                                f"Feeds to add, up to {MAX_RSS_FEEDS} in all. When the reader pastes a feed list (OPML) or "
                                                f"several links, send every feed address in one call. {FEED_ADDRESS_HINT}"
                                            ),
                                        },
                                        "remove_rss_feeds": {"type": "array", "items": {"type": "string"}},
                                        "priority_sources": {
                                            "type": "array",
                                            "items": {"type": "string"},
                                            "description": "Replaces the whole list, including sources saved from other apps.",
                                        },
                                        "add_priority_sources": {"type": "array", "items": {"type": "string"}},
                                        "remove_priority_sources": {"type": "array", "items": {"type": "string"}},
                                        "gmail_query": {"type": "string"},
                                        "use_gmail": {
                                            "type": "boolean",
                                            "description": "Whether a catch-up may search the reader's connected Gmail. Set it only from their own answer.",
                                        },
                                        "gemini_share_url": {"type": "string"},
                                        "issue_count": {"type": "integer", "minimum": 1, "maximum": 20},
                                        "story_history": {
                                            "type": "boolean",
                                            "description": "Keep past stories for search. False stops this and deletes the ones kept.",
                                        },
                                    },
                                },
                            },
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "profile": {"type": "object"},
                                "profile_configured": {"type": "boolean"},
                                "warnings": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["profile"],
                        },
                    },
                    {
                        "name": "broadsheet_reset_history",
                        "description": (
                            "Clear what the signed-in reader has read, in every app: read marks, covered emails, past stories, "
                            "Story Arcs, and when each source was last checked. Preferences, feeds, and saved stories stay. "
                            "This can't be undone, so ask the reader first. Afterwards, treat every story as new, "
                            "including the ones from earlier in this chat."
                        ),
                        "annotations": {
                            "title": "Reset Reading History",
                            "readOnlyHint": False,
                            "destructiveHint": True,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "confirm": {
                                    "type": "boolean",
                                    "description": "True only after the reader has agreed to clear their reading history.",
                                }
                            },
                            "required": ["confirm"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "reset": {"type": "boolean"},
                                "counts": {"type": "object"},
                            },
                            "required": ["reset", "counts"],
                        },
                    },
                    {
                        "name": "broadsheet_delete_my_data",
                        "description": (
                            "Permanently delete all Broadsheet cloud data belonging to the signed-in reader "
                            "(profile, digested hashes, seen URLs, Story Arcs, saved stories, story history, and Google sign-in link; never their Google account) "
                            "and revoke all OAuth tokens."
                        ),
                        "annotations": {
                            "title": "Delete All My Broadsheet Data",
                            "readOnlyHint": False,
                            "destructiveHint": True,
                            "idempotentHint": True,
                            "openWorldHint": False,
                        },
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "confirm": {
                                    "type": "boolean",
                                    "description": "Must be true to confirm permanent deletion of all cloud data and token revocation.",
                                }
                            },
                            "required": ["confirm"],
                            "additionalProperties": False,
                        },
                        "outputSchema": {
                            "type": "object",
                            "properties": {
                                "deleted": {"type": "boolean"},
                                "counts": {"type": "object"},
                                "tokens_revoked": {"type": "integer"},
                                "sign_in_deleted": {"type": "boolean"},
                                "message": {"type": "string"},
                            },
                            "required": ["deleted", "counts", "tokens_revoked", "sign_in_deleted"],
                        },
                    },
                ]
            )
            if auth_scopes is not None:
                read_only_tools = {
                    "broadsheet_catchup_state",
                    "broadsheet_filter_digested",
                    "broadsheet_go_deeper",
                    "broadsheet_recall",
                }
                write_only_tools = {
                    "broadsheet_mark_read",
                    "broadsheet_remove_saved",
                    "broadsheet_commit_issue",
                    "broadsheet_save_dispatch",
                    "broadsheet_import_snapshot",
                    "broadsheet_reset_history",
                    "broadsheet_delete_my_data",
                }
                can_read = "broadsheet:read" in auth_scopes
                can_write = "broadsheet:write" in auth_scopes
                tools = [
                    t
                    for t in tools
                    if not (
                        (t["name"] in read_only_tools and not can_read)
                        or (t["name"] in write_only_tools and not can_write)
                        or (t["name"] == "broadsheet_profile" and not (can_read or can_write))
                    )
                ]
        return tools

    # ------------------------------------------------------------------
    # Tool execution
    # ------------------------------------------------------------------
    @staticmethod
    def _require_scope(auth_scopes: frozenset[str] | None, required: str, tool_name: str) -> None:
        granted = auth_scopes if auth_scopes is not None else frozenset()
        if required not in granted:
            raise PermissionError(f"Tool '{tool_name}' requires OAuth scope '{required}'.")

    def _unread_filter(
        self, auth_uid: str | None, auth_scopes: frozenset[str] | None
    ) -> Callable[[list[str]], set[str]] | None:
        """Return the check that keeps articles the reader marked read out of a feed issue."""
        store = self.cloud_memory
        if not auth_uid or store is None or "broadsheet:read" not in (auth_scopes or frozenset()):
            return None
        return lambda urls: store.unread_urls(auth_uid, urls)

    def _feed_tracker(self, auth_uid: str | None, auth_scopes: frozenset[str] | None) -> Any:
        """Return the reader's store when their failed feeds can be remembered, or None."""
        ok = auth_uid and self.cloud_memory is not None and "broadsheet:write" in (auth_scopes or frozenset())
        return self.cloud_memory if ok else None

    @staticmethod
    def _note_feeds(
        tracker: Any, auth_uid: str | None, urls: list[str], failed: list[str], since_hours: int | None, asked_at: dt.datetime
    ) -> None:
        """Remember which feeds failed and which opened. A failure here never stops an issue."""
        if tracker is None or not since_hours:
            return
        try:
            tracker.record_feed_results(
                auth_uid,
                failed=failed,
                opened=[u for u in urls if u not in failed],
                since=asked_at - dt.timedelta(hours=since_hours),
            )
        except FirestoreError:
            pass

    @staticmethod
    def _feeds_behind(tracker: Any, auth_uid: str | None, since_hours: int | None) -> dict[str, dt.datetime] | None:
        if tracker is None or not since_hours:
            return None
        try:
            return tracker.feeds_behind(auth_uid)
        except FirestoreError:
            return None

    def _drop_read_stories(self, bundle: dict[str, Any], auth_uid: str) -> tuple[dict[str, Any], list[str]]:
        """Leave out stories the reader marked read, unless a Story Arc update says what changed."""
        stories = [st for ed in bundle.get("editions") or [] for st in ed.get("stories") or []]
        flags = self.cloud_memory.read_flags(auth_uid, stories)
        done = {
            id(st)
            for st, is_read in zip(stories, flags)
            if is_read and not (str(st.get("delta") or "").strip() and (st.get("arc") or st.get("arc_id")))
        }
        return drop_stories(bundle, lambda st: id(st) in done) if done else (bundle, [])

    def _load_defaults(
        self,
        *,
        auth_uid: str | None = None,
        auth_scopes: frozenset[str] | None = None,
    ) -> dict[str, Any]:
        if auth_uid and self.cloud_memory is not None and "broadsheet:read" in (auth_scopes or frozenset()):
            profile, _ = self.cloud_memory.get_profile(auth_uid)
            return profile
        if self.remote_mode:
            return {
                "publication": "BROADSHEET",
                "subtitle": "A Curated Daily Chronicle",
                "reader_lens": "Strategic Lens",
                "theme": "editorial",
            }
        return load_profile()

    def _maybe_write_output(self, output_path: str | None, html_text: str) -> str | None:
        if not output_path:
            return None
        if self.remote_mode:
            raise ValueError("Writing to local output_path is disabled in remote HTTP mode.")
        target = Path(output_path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_text, encoding="utf-8")
        return str(target)

    @staticmethod
    def _extract_external_font_urls(html_text: str) -> list[str]:
        import re as _re

        return sorted(set(_re.findall(r"https?://fonts\.(?:googleapis|gstatic)\.com[^\"'\s<>)]*", html_text)))

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None,
        *,
        session_id: str | None = None,
        auth_uid: str | None = None,
        auth_scopes: frozenset[str] | None = None,
        auth_client: str = "",
    ) -> dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}
        if not (name in KEPT_TOOLS and self._keeps_originals(auth_uid, auth_scopes)):
            return self._run_tool(name, args, session_id=session_id, auth_uid=auth_uid, auth_scopes=auth_scopes)
        # Copied first, because building an issue can change what was passed in.
        received = originals_json(args)
        stages: dict[str, Any] = {}
        try:
            result = self._run_tool(
                name, args, session_id=session_id, auth_uid=auth_uid, auth_scopes=auth_scopes, stages=stages
            )
        except Exception as exc:
            self._keep_original(name, received, stages, {}, uid=auth_uid, client=auth_client, error=type(exc).__name__)
            raise
        structured = result.get("structuredContent") or {}
        error = result["content"][0]["text"][:2000] if result["isError"] else ""
        if self._keep_original(name, received, stages, structured, uid=auth_uid, client=auth_client, error=error):
            result["content"].append({"type": "text", "text": KEPT_NOTICE})
        return result

    def _keeps_originals(self, auth_uid: str | None, auth_scopes: frozenset[str] | None) -> bool:
        return bool(
            self.keep_originals
            and auth_uid
            and self.cloud_memory is not None
            and "broadsheet:write" in (auth_scopes or frozenset())
        )

    def _keep_original(
        self,
        name: str,
        received: str,
        stages: dict[str, Any],
        structured: dict[str, Any],
        *,
        uid: str,
        client: str,
        error: str,
    ) -> bool:
        """Keep one call beside its result, and return True for the reader's first. Never breaks an issue."""
        first: list[bool] = []

        def _save() -> None:
            try:
                presented = stages.get("presented")
                quality = structured.get("editorial_quality") or {}
                content = {"received": received, "fetched": stages.get("fetched") or ""}
                content["presented"] = originals_json(presented) if presented else ""
                details = {
                    "tool": name,
                    "app": self.oauth_server.client_name(client) if self.oauth_server and client else "",
                    "server_version": SERVER_VERSION,
                    "issue_id": str(structured.get("saved_issue_id") or structured.get("issue_id") or ""),
                    "headlines": headlines_of(presented),
                    "editor_status": str(quality.get("editor_status") or ""),
                    "warnings": [str(w)[:500] for w in quality.get("warnings") or structured.get("warnings") or []][:50],
                    "error": error,
                }
                first.append(self.cloud_memory.keep_original(uid, content, details))
            except Exception as exc:
                # Only the kind of error, because the content is private.
                print(f"[broadsheet-originals] not kept: {type(exc).__name__}", file=sys.stderr)

        saving = threading.Thread(target=_save, name="broadsheet-originals", daemon=True)
        saving.start()
        # Cloud Run can pause the server after a response, so give the save a moment to finish.
        saving.join(timeout=KEEP_ORIGINAL_SECONDS)
        # A save that is still running may be the first, and a later call couldn't tell, so say it now.
        return first == [True] or saving.is_alive()

    def _run_tool(
        self,
        name: str,
        args: dict[str, Any],
        *,
        session_id: str | None = None,
        auth_uid: str | None = None,
        auth_scopes: frozenset[str] | None = None,
        stages: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            structured = self._dispatch_tool(
                name,
                args,
                session_id=session_id,
                auth_uid=auth_uid,
                auth_scopes=auth_scopes,
                stages=stages,
            )
            # Keep text payload concise by default in remote mode, but honor explicit include_html=True
            explicit_html = args.get("include_html") is True
            text_obj = {k: v for k, v in structured.items() if k != "html"}
            if "html" in structured and (not self.remote_mode or explicit_html):
                text_obj["html"] = structured["html"]
            result: dict[str, Any] = {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(text_obj, ensure_ascii=False),
                    }
                ],
                "structuredContent": structured,
                "isError": False,
            }
            if name in ("broadsheet_build", "broadsheet_render", "broadsheet_get_issue"):
                result["_meta"] = self._ui_meta()
            return result
        except PermissionError as exc:
            err_payload = {"error": str(exc), "error_type": "insufficient_scope"}
            return {
                "content": [{"type": "text", "text": json.dumps(err_payload, ensure_ascii=False)}],
                "isError": True,
            }
        except (ValueError, FileNotFoundError, RuntimeError, URLSecurityError) as exc:
            err_payload = {"error": str(exc), "error_type": type(exc).__name__}
            return {
                "content": [{"type": "text", "text": json.dumps(err_payload, ensure_ascii=False)}],
                "isError": True,
            }

    def _reject_unknown_fields(
        self, name: str, args: dict[str, Any], *, auth_uid: str | None, auth_scopes: frozenset[str] | None
    ) -> None:
        """Refuse a field the tool doesn't have, so that a misspelled one isn't ignored without a word."""
        if not args:
            return
        tool = next((t for t in self.list_tools(auth_uid=auth_uid, auth_scopes=auth_scopes) if t["name"] == name), None)
        if tool is None:
            return
        fields = set(tool["inputSchema"].get("properties") or {})
        unknown = sorted(str(key)[:40] for key in set(args) - fields - UNLISTED_FIELDS)
        if unknown:
            allowed = ", ".join(sorted(fields)) or "none"
            raise ValueError(f"{name} doesn't take: {', '.join(unknown[:5])}. Its fields are: {allowed}.")

    def _dispatch_tool(
        self,
        name: str,
        args: dict[str, Any],
        *,
        session_id: str | None = None,
        auth_uid: str | None = None,
        auth_scopes: frozenset[str] | None = None,
        stages: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._reject_unknown_fields(name, args, auth_uid=auth_uid, auth_scopes=auth_scopes)
        # What the issue looked like along the way, for the original that is kept beside it.
        stages = {} if stages is None else stages
        updates = args.get("updates")
        turns_off = name == "broadsheet_profile" and isinstance(updates, dict) and updates.get("story_history") is False
        if turns_off or name in ("broadsheet_reset_history", "broadsheet_delete_my_data"):
            if self._keeps_originals(auth_uid, auth_scopes):
                self.cloud_memory.stop_pending_originals(auth_uid)
        defaults = self._load_defaults(auth_uid=auth_uid, auth_scopes=auth_scopes)

        if name == "broadsheet_list_themes":
            themes = [
                {
                    "id": t["id"],
                    "displayName": t.get("displayName", t["id"]),
                    "description": t.get("description", ""),
                    "version": t.get("version", SERVER_VERSION),
                }
                for t in list_themes()
            ]
            return {"themes": themes}

        if name == "broadsheet_ingest_markdown":
            md = args.get("markdown")
            if not isinstance(md, str) or not md.strip():
                raise ValueError("'markdown' must be a non-empty string.")
            eff_lens = args.get("reader_lens") or defaults["reader_lens"]
            bundle = ingest_markdown(
                md,
                issue_number=int(args.get("issue_number") or 1),
                timestamp_iso=issue_timestamp(args.get("date"), args.get("timezone")),
                publication=args.get("publication") or defaults["publication"],
                subtitle=args.get("subtitle") or defaults["subtitle"],
                reader_lens=eff_lens,
                source_kind=args.get("source_kind") or "markdown",
            )
            bundle, redirect_warnings = drop_redirect_links(bundle)
            bundle, hot_roster, editor_applied, editor_status, articles = self._apply_editorial_pass(
                bundle,
                reader_lens=eff_lens,
                auth_uid=auth_uid,
                auth_scopes=auth_scopes,
            )
            bundle = sanitize_bundle_for_render(bundle)
            stages["presented"] = bundle
            issue_id, cached = self._store_issue(bundle, session_id=session_id)
            lint_res = lint_bundle(bundle, hot_roster=hot_roster)
            out: dict[str, Any] = {
                "issue_id": issue_id,
                "cached": cached,
                "summary": self._summarize_bundle(bundle),
                "editorial_quality": {
                    "quality_score": lint_res["quality_score"],
                    "warnings": redirect_warnings + lint_res["warnings"] + source_warnings(bundle, articles),
                    "editor_applied": editor_applied,
                    "editor_status": editor_status,
                },
            }
            if articles:
                out["articles_read"] = describe_reads(articles)
            if cached:
                out["resource_uri"] = f"broadsheet://issues/{issue_id}"
            if args.get("include_bundle", True):
                out["bundle"] = bundle
            return out

        if name == "broadsheet_ingest_rss":
            urls = args.get("urls")
            demo_flag = bool(args.get("demo"))
            preset_name = args.get("preset")
            topic_pack_arg = args.get("topic_pack")
            preset_key: str | None = None
            preset_meta: dict[str, Any] | None = None
            topic_pack_id: str | None = None
            topic_pack_meta: dict[str, Any] | None = None

            if topic_pack_arg is not None and str(topic_pack_arg).strip():
                if urls or demo_flag or preset_name is not None:
                    raise ValueError("Provide 'topic_pack' without 'urls', 'demo', or 'preset'.")
                urls, topic_pack_meta = resolve_topic_pack_urls(str(topic_pack_arg))
                topic_pack_id = str(topic_pack_meta["id"])
            elif demo_flag or preset_name is not None:
                preset_key = str(preset_name or "ai-tech").strip().lower()
                if preset_key not in DEMO_FEED_PRESETS:
                    supported = ", ".join(sorted(DEMO_FEED_PRESETS.keys()))
                    raise ValueError(f"Unknown demo preset '{preset_key}'. Supported presets: {supported}.")
                preset_meta = DEMO_FEED_PRESETS[preset_key]
                if not urls:
                    urls = list(preset_meta["urls"])
            if not isinstance(urls, list) or not urls or not all(isinstance(u, str) for u in urls):
                raise ValueError(
                    "'urls' must be a non-empty list of public http(s) feed URLs (or set topic_pack / demo=true / preset='ai-tech')."
                )
            eff_lens = args.get("reader_lens") or defaults["reader_lens"]
            if topic_pack_meta and not args.get("reader_lens") and eff_lens == DEFAULT_READER_LENS:
                eff_lens = str(topic_pack_meta.get("default_reader_lens") or eff_lens)
            default_max = preset_meta["default_max_stories"] if preset_meta else 8
            default_since = preset_meta["default_since_hours"] if preset_meta else None
            max_stories = int(args.get("max_stories") or default_max)
            since_hours = (
                int(args["since_hours"])
                if args.get("since_hours") is not None
                else default_since
            )
            if since_hours is None and len(urls) > LONG_LIST_FEEDS:
                since_hours = LONG_LIST_HOURS
            # A feed that failed last time is read from where it stopped. Samples and starter packs aren't tracked.
            tracker = None if preset_key or topic_pack_id else self._feed_tracker(auth_uid, auth_scopes)
            asked_at = dt.datetime.now(dt.timezone.utc)
            try:
                bundle = ingest_rss(
                    urls,
                    max_stories=max_stories,
                    since_hours=since_hours,
                    since_by_feed=self._feeds_behind(tracker, auth_uid, since_hours),
                    offset=int(args.get("offset") or 0),
                    issue_number=int(args.get("issue_number") or 1),
                    publication=args.get("publication") or defaults["publication"],
                    subtitle=args.get("subtitle") or defaults["subtitle"],
                    reader_lens=eff_lens,
                    allow_local_files=False,
                    timezone=args.get("timezone"),
                    seen_url_filter=None if preset_key else self._unread_filter(auth_uid, auth_scopes),
                    list_waiting=True,
                )
            except NothingNewError as quiet:
                self._note_feeds(tracker, auth_uid, urls, [], since_hours, asked_at)
                return {
                    "issue_id": "",
                    "cached": False,
                    "message": str(quiet),
                    "summary": {"story_count": 0, "headlines": []},
                }
            except (FeedError, TimeoutError, ConnectionError) as exc:
                failed = getattr(exc, "failed", None) or (urls if len(urls) == 1 else [])
                if failed:
                    self._note_feeds(tracker, auth_uid, urls, failed, since_hours, asked_at)
                raise
            # The assistant gets these titles, so they count as checked.
            fetched = (bundle.get("editions") or [{}])[0]
            self._note_feeds(tracker, auth_uid, urls, fetched.get("failed_feeds") or [], since_hours, asked_at)
            waiting = fetched.pop("waiting", [])
            if waiting:
                fetched["coverage"]["unchecked"] -= len(waiting)
            stages["fetched"] = originals_json(bundle)
            bundle, hot_roster, editor_applied, editor_status, articles = self._apply_editorial_pass(
                bundle,
                reader_lens=eff_lens,
                auth_uid=auth_uid,
                auth_scopes=auth_scopes,
            )
            bundle = sanitize_bundle_for_render(bundle)
            stages["presented"] = bundle
            issue_id, cached = self._store_issue(bundle, session_id=session_id)
            lint_res = lint_bundle(bundle, hot_roster=hot_roster)
            out: dict[str, Any] = {
                "issue_id": issue_id,
                "cached": cached,
                "summary": self._summarize_bundle(bundle),
                "editorial_quality": {
                    "quality_score": lint_res["quality_score"],
                    "warnings": lint_res["warnings"] + source_warnings(bundle, articles),
                    "editor_applied": editor_applied,
                    "editor_status": editor_status,
                },
            }
            if waiting:
                out["waiting"] = waiting
            if fetched.get("coverage"):
                out["coverage"] = fetched["coverage"]
            if topic_pack_id:
                out["topic_pack"] = topic_pack_id
                out["feed_urls"] = list(urls)
            if preset_key and preset_meta:
                scanned = (fetched.get("coverage") or {}).get("articles") or sum(
                    len(ed.get("stories") or []) for ed in bundle.get("editions") or [bundle]
                )
                out["demo_preset"] = preset_key
                out["feed_urls"] = list(urls)
                out["synthesis_guidance"] = (
                    f"Demo preset '{preset_meta['label']}' scanned {scanned} articles across {len(urls)} overlapping feeds. "
                    "Synthesize these into distinct Broadsheet stories: merge articles covering the same event or theme "
                    "across outlets, put what each source says in `differences` where they disagree, write a one-sentence factual TL;DR, a role-specific "
                    "Why It Matters, and non-repeating More Details with clean original links. Pass "
                    "`coverage` from this result to broadsheet_build, so the page says what went in, then display "
                    "the finished issue in Broadsheet. Do not commit this demo run to the reader's personal history unless asked."
                )
            if articles:
                out["articles_read"] = describe_reads(articles)
            if cached:
                out["resource_uri"] = f"broadsheet://issues/{issue_id}"
            if args.get("include_bundle", True):
                out["bundle"] = bundle
            return out

        if name == "broadsheet_render":
            bundle = args.get("bundle")
            issue_id = args.get("issue_id")
            if bundle is None:
                cached_item = self._get_cached_issue(issue_id or "latest", session_id=session_id)
                bundle = cached_item["bundle"]
                issue_id = cached_item["issue_id"]
                is_cached = True
            else:
                if not isinstance(bundle, dict):
                    raise ValueError("'bundle' must be a valid Issue Bundle JSON object.")
                errors = validate_bundle(bundle)
                if errors:
                    raise ValueError("Invalid Issue Bundle JSON: " + "; ".join(errors))
                bundle, _ = drop_redirect_links(sanitize_bundle_for_render(bundle))
                issue_id, is_cached = self._store_issue(bundle, session_id=session_id)

            theme = args.get("theme") or defaults.get("theme") or "editorial"
            target = args.get("target") or "browser"
            offline = bool(args.get("offline", False))
            granted_scopes = auth_scopes or frozenset()
            can_read_cloud = bool(auth_uid and self.cloud_memory is not None and "broadsheet:read" in granted_scopes)
            can_write_cloud = bool(auth_uid and self.cloud_memory is not None and "broadsheet:write" in granted_scopes)
            cloud_render_store = self.cloud_memory.as_render_store(auth_uid) if can_read_cloud else None
            use_local_memory = (not self.remote_mode) and (cloud_render_store is None)
            html_out = render_bundle(
                bundle,
                theme_name=theme,
                target=target,
                offline=offline,
                publication_override=args.get("publication"),
                subtitle_override=args.get("subtitle"),
                lens_override=args.get("reader_lens"),
                memory_store=cloud_render_store,
                auto_memory=use_local_memory,
            )
            if is_cached:
                eff_sid = self._effective_session_id(session_id)
                if eff_sid is not None:
                    with self._lock:
                        sess = self._sessions.get(eff_sid)
                        if sess and issue_id in sess["issues"]:
                            sess["issues"][issue_id]["theme"] = theme
                            sess["issues"][issue_id]["html"] = html_out

            written_path = self._maybe_write_output(args.get("output_path"), html_out)
            compact_ui_bundle = sanitize_bundle_for_render(
                _project_bundle_arcs(
                    compact_bundle_for_render(bundle),
                    memory_store=cloud_render_store,
                    auto_memory=use_local_memory,
                )
            )
            if args.get("publication"):
                compact_ui_bundle["publication"] = args["publication"]
            if args.get("subtitle"):
                compact_ui_bundle["subtitle"] = args["subtitle"]
            if args.get("reader_lens"):
                compact_ui_bundle["reader_lens"] = args["reader_lens"]
            stages["presented"] = compact_ui_bundle

            res: dict[str, Any] = {
                "issue_id": issue_id,
                "theme": theme,
                "target": target,
                "offline": offline,
                "html_bytes": len(html_out.encode("utf-8")),
                "external_font_urls": self._extract_external_font_urls(html_out),
                "external_resource_urls": scan_external_resource_urls(html_out),
                "summary": self._summarize_bundle(compact_ui_bundle),
                "bundle": compact_ui_bundle,
            }
            if can_write_cloud:
                res["account_linked"] = True
            if written_path:
                res["output_path"] = written_path
            if self._sends_page(args):
                res["html"] = html_out
                if can_write_cloud and offline and not written_path:
                    res["how_to_save"] = HOW_TO_SAVE
            return res

        if name == "broadsheet_build":
            stories_arg = args.get("stories")
            md = args.get("markdown")
            rss_urls = args.get("rss_urls")
            topic_pack_arg = args.get("topic_pack")
            provided_inputs = sum(1 for x in (stories_arg, md, rss_urls, topic_pack_arg) if x)
            if provided_inputs != 1:
                raise ValueError("Provide exactly one of 'stories', 'markdown', 'rss_urls', or 'topic_pack'.")

            eff_lens = args.get("reader_lens") or defaults["reader_lens"]
            resolved_pack_id: str | None = None

            def _quiet_result(message: str) -> dict[str, Any]:
                quiet_res: dict[str, Any] = {
                    "issue_id": "",
                    "cached": False,
                    "message": message,
                    "theme": args.get("theme") or defaults.get("theme") or "editorial",
                    "target": args.get("target") or "browser",
                    "offline": bool(args.get("offline", False)),
                    "html_bytes": 0,
                    "external_font_urls": [],
                    "external_resource_urls": [],
                    "summary": {"story_count": 0, "headlines": []},
                }
                if resolved_pack_id:
                    quiet_res["topic_pack"] = resolved_pack_id
                if auth_uid and self.cloud_memory is not None and "broadsheet:write" in (auth_scopes or frozenset()):
                    quiet_res["account_linked"] = True
                return quiet_res

            quotes: dict[str, list[str]] = {}
            if stories_arg:
                bundle = ingest_stories(
                    stories_arg,
                    issue_number=int(args.get("issue_number") or 1),
                    timestamp_iso=issue_timestamp(args.get("date"), args.get("timezone")),
                    publication=args.get("publication") or defaults["publication"],
                    subtitle=args.get("subtitle") or defaults["subtitle"],
                    reader_lens=eff_lens,
                    intro=str(args.get("intro") or ""),
                    housekeeping=str(args.get("housekeeping") or ""),
                    source_kind=args.get("source_kind") or "structured",
                )
            elif md:
                bundle = ingest_markdown(
                    md,
                    issue_number=int(args.get("issue_number") or 1),
                    timestamp_iso=issue_timestamp(args.get("date"), args.get("timezone")),
                    publication=args.get("publication") or defaults["publication"],
                    subtitle=args.get("subtitle") or defaults["subtitle"],
                    reader_lens=eff_lens,
                    source_kind=args.get("source_kind") or "markdown",
                )
            else:
                if topic_pack_arg:
                    feed_urls, pack_meta = resolve_topic_pack_urls(str(topic_pack_arg))
                    resolved_pack_id = str(pack_meta["id"])
                    if not args.get("reader_lens") and eff_lens == DEFAULT_READER_LENS:
                        eff_lens = str(pack_meta.get("default_reader_lens") or eff_lens)
                else:
                    if not isinstance(rss_urls, list) or not all(isinstance(u, str) for u in rss_urls):
                        raise ValueError("'rss_urls' must be a list of public http(s) URLs.")
                    feed_urls = rss_urls
                tracker = None if topic_pack_arg else self._feed_tracker(auth_uid, auth_scopes)
                asked_at = dt.datetime.now(dt.timezone.utc)
                since_hours = int(args["since_hours"]) if args.get("since_hours") is not None else None
                if since_hours is None and len(feed_urls) > LONG_LIST_FEEDS:
                    since_hours = LONG_LIST_HOURS
                try:
                    bundle = ingest_rss(
                        feed_urls,
                        max_stories=int(args.get("max_stories") or 8),
                        since_hours=since_hours,
                        since_by_feed=self._feeds_behind(tracker, auth_uid, since_hours),
                        issue_number=int(args.get("issue_number") or 1),
                        publication=args.get("publication") or defaults["publication"],
                        subtitle=args.get("subtitle") or defaults["subtitle"],
                        reader_lens=eff_lens,
                        allow_local_files=False,
                        timezone=args.get("timezone"),
                        seen_url_filter=self._unread_filter(auth_uid, auth_scopes),
                    )
                except NothingNewError as quiet:
                    self._note_feeds(tracker, auth_uid, feed_urls, [], since_hours, asked_at)
                    return _quiet_result(str(quiet))
                except (FeedError, TimeoutError, ConnectionError) as exc:
                    failed = getattr(exc, "failed", None) or (feed_urls if len(feed_urls) == 1 else [])
                    if failed:
                        self._note_feeds(tracker, auth_uid, feed_urls, failed, since_hours, asked_at)
                    raise
                self._note_feeds(
                    tracker, auth_uid, feed_urls, bundle["editions"][0].get("failed_feeds") or [], since_hours, asked_at
                )
                stages["fetched"] = originals_json(bundle)

            bundle, redirect_warnings = drop_redirect_links(bundle)
            if stories_arg:
                # After the links are cleaned, because the quotes are matched to a story by its text and links.
                quotes = collect_quotes(stories_arg, bundle)
            granted_scopes = auth_scopes or frozenset()
            can_read_cloud = bool(auth_uid and self.cloud_memory is not None and "broadsheet:read" in granted_scopes)
            can_write_cloud = bool(auth_uid and self.cloud_memory is not None and "broadsheet:write" in granted_scopes)
            cloud_render_store = self.cloud_memory.as_render_store(auth_uid) if can_read_cloud else None
            use_local_memory = (not self.remote_mode) and (cloud_render_store is None)

            skipped_read: list[str] = []
            if can_read_cloud:
                bundle, skipped_read = self._drop_read_stories(bundle, auth_uid)
                if skipped_read and not any(ed.get("stories") for ed in bundle["editions"]):
                    return {
                        **_quiet_result("The reader has marked every story in this issue read, so there is no new issue."),
                        "skipped_read": skipped_read,
                    }

            draft = bundle
            bundle, hot_roster, editor_applied, editor_status, articles = self._apply_editorial_pass(
                bundle,
                reader_lens=eff_lens,
                auth_uid=auth_uid,
                auth_scopes=auth_scopes,
            )

            # Added after the editor's pass, because titles of skipped emails are private and never leave this server.
            if bundle.get("editions"):
                edition = bundle["editions"][0]
                edition.update(since=args.get("since"), skipped=args.get("skipped"))
                # When the server read the feeds, its own counts win.
                edition["coverage"] = edition.get("coverage") or args.get("coverage")
            safe_bundle = sanitize_bundle_for_render(
                _project_bundle_arcs(
                    compact_bundle_for_render(bundle),
                    memory_store=cloud_render_store,
                    auto_memory=use_local_memory,
                )
            )
            stages["presented"] = safe_bundle
            theme = args.get("theme") or defaults.get("theme") or "editorial"
            target = args.get("target") or "browser"
            offline = bool(args.get("offline", False))
            html_out = render_bundle(
                safe_bundle,
                theme_name=theme,
                target=target,
                offline=offline,
                auto_memory=False,
            )
            issue_id, cached = self._store_issue(
                safe_bundle, session_id=session_id, theme=theme, html_text=html_out
            )
            written_path = self._maybe_write_output(args.get("output_path"), html_out)

            lint_res = lint_bundle(
                safe_bundle,
                hot_roster=hot_roster,
                window_days=self.cloud_memory.window_days(auth_uid) if can_read_cloud else 0,
            )
            res = {
                "issue_id": issue_id,
                "cached": cached,
                "theme": theme,
                "target": target,
                "offline": offline,
                "html_bytes": len(html_out.encode("utf-8")),
                "external_font_urls": self._extract_external_font_urls(html_out),
                "external_resource_urls": scan_external_resource_urls(html_out),
                "summary": self._summarize_bundle(safe_bundle),
                "bundle": safe_bundle,
                "editorial_quality": {
                    "quality_score": lint_res["quality_score"],
                    "warnings": redirect_warnings
                    + lint_res["warnings"]
                    + source_warnings(bundle, articles)
                    + (quote_warnings(quotes, draft, bundle, articles) if quotes else []),
                    "editor_applied": editor_applied,
                    "editor_status": editor_status,
                },
            }
            if articles:
                res["articles_read"] = describe_reads(articles)
            if skipped_read:
                res["skipped_read"] = skipped_read
            if resolved_pack_id:
                res["topic_pack"] = resolved_pack_id
            if can_write_cloud:
                res["account_linked"] = True
            if cached:
                res["resource_uri"] = f"broadsheet://issues/{issue_id}"
            if written_path:
                res["output_path"] = written_path
            if self._sends_page(args):
                res["html"] = html_out
                if can_write_cloud and offline and not written_path:
                    res["how_to_save"] = HOW_TO_SAVE
            return res

        if name == "broadsheet_get_issue":
            cached_item = self._get_cached_issue(str(args.get("issue_id") or "latest"), session_id=session_id)
            fmt = args.get("format") or "summary"
            theme = args.get("theme") or cached_item["theme"] or "editorial"
            out = {
                "issue_id": cached_item["issue_id"],
                "theme": theme,
                "summary": self._summarize_bundle(cached_item["bundle"]),
                "bundle": cached_item["bundle"],
            }
            if fmt == "html":
                target = args.get("target") or "browser"
                offline = bool(args.get("offline", False))
                out["html"] = render_bundle(
                    cached_item["bundle"],
                    theme_name=theme,
                    target=target,
                    offline=offline,
                )
            return out

        if name == "broadsheet_delete_issue":
            deleted = self._delete_cached_issue(str(args.get("issue_id") or "latest"), session_id=session_id)
            return {"deleted_ids": deleted, "deleted_count": len(deleted)}

        if name == "broadsheet_profile":
            if auth_uid and self.cloud_memory is not None:
                action = args.get("action") or "get"
                if action == "get":
                    self._require_scope(auth_scopes, "broadsheet:read", name)
                    prof, configured = self.cloud_memory.get_profile(auth_uid)
                    return {"profile": prof, "profile_configured": configured}
                if action == "set":
                    self._require_scope(auth_scopes, "broadsheet:write", name)
                    updates = args.get("updates")
                    reset = bool(args.get("reset", False))
                    if updates is None:
                        updates = {}
                    if not isinstance(updates, dict) or (not updates and not reset):
                        raise ValueError("'updates' must be a non-empty object when action='set' (or pass reset=true).")
                    share_url = updates.get("gemini_share_url")
                    if isinstance(share_url, str) and share_url.strip():
                        validate_public_url(share_url, allow_hosts=ALLOWED_SHARE_HOSTS, require_https=True)
                    updates, warnings = drop_profile_page_feeds(updates)
                    updated = self.cloud_memory.update_profile(auth_uid, updates, reset=reset)
                    return {"profile": updated, "profile_configured": True, "warnings": warnings}
                raise ValueError(f"Unsupported profile action '{action}'.")
            if self.remote_mode:
                raise ValueError("Local profile management is disabled in remote HTTP mode.")
            action = args.get("action") or "get"
            if action == "get":
                return {"profile": load_profile(), "profile_configured": profile_exists()}
            if action == "set":
                updates = args.get("updates")
                if not isinstance(updates, dict) or not updates:
                    raise ValueError("'updates' must be a non-empty object when action='set'.")
                unknown = set(updates.keys()) - ALLOWED_PROFILE_KEYS
                if unknown:
                    raise ValueError(f"Unsupported profile key(s): {', '.join(sorted(unknown))}")
                share_url = updates.get("gemini_share_url")
                if isinstance(share_url, str) and share_url.strip():
                    validate_public_url(share_url, allow_hosts=ALLOWED_SHARE_HOSTS, require_https=True)
                target_path = Path.home() / ".config" / "broadsheet" / "profile.json"
                if "story_history" in updates and not isinstance(updates["story_history"], bool):
                    raise ValueError("'story_history' must be true or false.")
                saved = write_profile_template(target_path, overrides=updates, merge=True)
                if updates.get("story_history") is False:
                    from core.memory import clear_story_history

                    clear_story_history()
                return {"profile": load_profile(str(saved)), "saved_path": str(saved)}
            raise ValueError(f"Unsupported profile action '{action}'.")

        if name == "broadsheet_memory":
            if self.remote_mode:
                raise ValueError("Local reading memory is disabled in remote HTTP mode.")
            import core.memory as mem_mod

            action = str(args.get("action") or "")
            if action == "catchup_window":
                profile = load_profile()
                mem = mem_mod.load_memory()
                window = compute_catchup_window(profile, memory_last_seen=mem.get("last_seen_at", ""))
                hot_roster = mem_mod.get_hot_arc_roster()
                active_arcs = [a["title"] for a in hot_roster]
                return {
                    **window,
                    "profile_configured": profile_exists(),
                    "priority_sources": list(profile.get("priority_sources") or []),
                    "active_arcs": active_arcs,
                    "hot_roster": hot_roster,
                    "recent_headlines": mem_mod.get_recent_headlines(),
                }
            if action == "filter_digested":
                raw_ids = args.get("source_ids")
                source_ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) else []
                source_kind = str(args.get("source_kind") or "gmail")
                res = mem_mod.filter_undigested_sources(source_ids, source_kind=source_kind)
                return {
                    "source_kind": source_kind,
                    "total": len(res["new"]) + len(res["already_digested"]),
                    **res,
                }
            if action == "mark_digested":
                raw_ids = args.get("source_ids")
                source_ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) else []
                source_kind = str(args.get("source_kind") or "gmail")
                advance = bool(args.get("advance_window", False))
                res = mem_mod.mark_sources_digested(
                    source_ids,
                    source_kind=source_kind,
                    advance_last_seen=advance,
                )
                if advance and res.get("last_seen_at"):
                    updated_prof, _ = update_last_seen(timestamp_iso=res["last_seen_at"])
                    if updated_prof is not None:
                        res["profile_updated"] = str(updated_prof)
                return res
            if action == "mark_seen":
                bundle = args.get("bundle")
                if not isinstance(bundle, dict):
                    raise ValueError("'bundle' must be a valid Issue Bundle JSON object.")
                errors = validate_bundle(bundle)
                if errors:
                    raise ValueError("Invalid Issue Bundle JSON: " + "; ".join(errors))
                raw_ids = args.get("source_ids")
                source_ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) else None
                source_kind = str(args.get("source_kind") or "gmail")
                res = mem_mod.mark_edition_seen(
                    bundle,
                    source_ids=source_ids,
                    source_kind=source_kind,
                    keep_history=load_profile().get("story_history") is not False,
                )
                updated_prof, _ = update_last_seen(timestamp_iso=res["last_seen_at"])
                if updated_prof is not None:
                    res["profile_updated"] = str(updated_prof)
                return res
            if action == "save_dispatch":
                story = args.get("story")
                if not isinstance(story, dict):
                    raise ValueError("'story' must be a story object.")
                tags = args.get("tags") if isinstance(args.get("tags"), list) else None
                entities = args.get("entities") if isinstance(args.get("entities"), list) else None
                record = mem_mod.save_dispatch(
                    story,
                    issue_date=str(args.get("issue_date") or ""),
                    tags=tags,
                    arc_title=str(args.get("arc_title") or ""),
                    entities=entities,
                )
                return {"saved": record}
            if action == "recall":
                return mem_mod.recall_memory(
                    str(args.get("query") or ""),
                    kind=str(args.get("kind") or "all"),
                    as_of_date=str(args.get("as_of_date") or "") or None,
                    mode=str(args.get("mode") or "auto"),
                    limit=int(args.get("limit") or 10),
                    date_from=str(args.get("date_from") or ""),
                    date_to=str(args.get("date_to") or ""),
                )
            if action == "list_arcs":
                return {"story_arcs": mem_mod.list_story_arcs(status=str(args.get("status") or "active"))}
            if action == "update_arc":
                title = str(args.get("title") or "").strip()
                if not title:
                    raise ValueError("'title' is required for action='update_arc'.")
                sources = args.get("sources") if isinstance(args.get("sources"), list) else None
                entities = args.get("entities") if isinstance(args.get("entities"), list) else None
                aliases = args.get("aliases") if isinstance(args.get("aliases"), list) else None
                arc = mem_mod.upsert_story_arc(
                    title,
                    milestone_headline=str(args.get("milestone_headline") or ""),
                    delta=str(args.get("delta") or ""),
                    sources=sources,
                    rubric=str(args.get("rubric") or ""),
                    date_iso=str(args.get("date_iso") or ""),
                    status=str(args.get("status") or "active"),
                    entities=entities,
                    aliases=aliases,
                )
                return {"story_arc": arc}
            if action == "match_arc":
                hl = str(args.get("headline") or "").strip()
                if not hl:
                    raise ValueError("'headline' is required for action='match_arc'.")
                entities = args.get("entities") if isinstance(args.get("entities"), list) else None
                return mem_mod.match_story_arc(
                    headline=hl,
                    text=str(args.get("text") or ""),
                    entities=entities,
                    rubric=str(args.get("rubric") or ""),
                    as_of_iso=str(args.get("date_iso") or "") or None,
                )
            if action == "issue_context":
                arc_ids = args.get("arc_ids") if isinstance(args.get("arc_ids"), list) else []
                return mem_mod.get_issue_memory_context(
                    depth=str(args.get("depth") or "editorial"),
                    matched_arc_ids=[str(x) for x in arc_ids if x],
                )
            if action == "go_deeper_context":
                entities = args.get("entities") if isinstance(args.get("entities"), list) else None
                return mem_mod.get_story_go_deeper_context(
                    arc_id=str(args.get("arc_id") or "") or None,
                    headline=str(args.get("headline") or ""),
                    entities=entities,
                    query=str(args.get("query") or ""),
                )
            if action == "export":
                return mem_mod.export_memory_json()
            if action == "clear":
                return {"cleared": mem_mod.clear_memory()}
            raise ValueError(f"Unsupported memory action '{action}'.")

        if name in (
            "broadsheet_mark_read",
            "broadsheet_remove_saved",
            "broadsheet_catchup_state",
            "broadsheet_filter_digested",
            "broadsheet_commit_issue",
            "broadsheet_save_dispatch",
            "broadsheet_go_deeper",
            "broadsheet_recall",
            "broadsheet_import_snapshot",
            "broadsheet_reset_history",
            "broadsheet_delete_my_data",
        ):
            if not (auth_uid and self.cloud_memory is not None):
                raise ValueError(f"Tool '{name}' requires an authenticated /mcp/v2 connection.")

            if name == "broadsheet_catchup_state":
                self._require_scope(auth_scopes, "broadsheet:read", name)
                state = self.cloud_memory.get_catchup_state(auth_uid)
                state["editorial_contract"] = build_editorial_contract(
                    reader_lens=str(state.get("reader_lens") or ""),
                    hot_roster=state.get("hot_roster") if isinstance(state.get("hot_roster"), list) else None,
                    issue_style=str(state.get("issue_style") or "catch-up"),
                )
                state["starter_topic_packs"] = list_topic_packs()
                if state["use_gmail"] is None:
                    state["gmail_choice"] = GMAIL_CHOICE_GUIDE.format(kept=KEPT_PASSAGES_NOTE if self.keep_originals else "")
                if not state.get("profile_configured"):
                    state["first_issue"] = FIRST_ISSUE_GUIDE
                return state

            if name == "broadsheet_filter_digested":
                self._require_scope(auth_scopes, "broadsheet:read", name)
                raw_ids = args.get("source_ids")
                if not isinstance(raw_ids, list):
                    raise ValueError("'source_ids' must be a list of strings.")
                if len(raw_ids) > 200:
                    raise ValueError("'source_ids' may contain at most 200 entries per call.")
                source_ids = [str(x) for x in raw_ids]
                source_kind = str(args.get("source_kind") or "gmail")
                return self.cloud_memory.filter_digested(auth_uid, source_ids, source_kind=source_kind)

            if name == "broadsheet_commit_issue":
                self._require_scope(auth_scopes, "broadsheet:write", name)
                bundle = args.get("bundle")
                clean_bundle: dict[str, Any] | None = None
                if bundle is not None:
                    if not isinstance(bundle, dict):
                        raise ValueError("'bundle' must be a valid Issue Bundle JSON object.")
                    errors = validate_bundle(bundle)
                    if errors:
                        raise ValueError("Invalid Issue Bundle JSON: " + "; ".join(errors))
                    clean_bundle = sanitize_bundle_for_render(bundle)
                    stages["presented"] = clean_bundle
                raw_ids = args.get("source_ids")
                if raw_ids is not None:
                    if not isinstance(raw_ids, list) or len(raw_ids) > 200:
                        raise ValueError("'source_ids' must be a list of at most 200 strings.")
                    source_ids: list[str] | None = [str(x) for x in raw_ids]
                else:
                    source_ids = None
                advance_window = bool(args.get("advance_window", True))
                if clean_bundle is None and not source_ids and not advance_window:
                    raise ValueError("Provide 'bundle', 'source_ids', or advance_window=true.")
                source_kind = str(args.get("source_kind") or "gmail")
                sources_checked = args.get("sources_checked")
                if sources_checked is not None and not isinstance(sources_checked, list):
                    raise ValueError("'sources_checked' must be a list of source names.")
                replaces = str(args.get("replaces") or "").strip()
                # Read the window before saving moves it. A correction comes after that, so it has no window.
                window_days = (
                    self.cloud_memory.window_days(auth_uid, sources_checked) if clean_bundle and not replaces else 0
                )
                committed = self.cloud_memory.commit_issue(
                    auth_uid,
                    clean_bundle,
                    source_ids=source_ids,
                    source_kind=source_kind,
                    advance_window=advance_window,
                    sources_checked=sources_checked,
                    replaces=replaces,
                )
                # An app that shows its own page may never call broadsheet_build, which also gives these warnings.
                if clean_bundle:
                    lint_res = lint_bundle(clean_bundle, window_days=window_days)
                    committed["warnings"] = [*committed["warnings"], *lint_res["completeness_warnings"]]
                return committed

            if name == "broadsheet_save_dispatch":
                self._require_scope(auth_scopes, "broadsheet:write", name)
                story = args.get("story")
                if not isinstance(story, dict):
                    raise ValueError("'story' must be a story object.")
                story, removed = clean_story_text(story)
                raw_tags = args.get("tags")
                tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else None
                record = self.cloud_memory.save_dispatch(
                    auth_uid,
                    story,
                    issue_date=str(args.get("issue_date") or ""),
                    tags=tags,
                    arc_title=str(args.get("arc_title") or ""),
                )
                warnings = [removal_warning(story, removed)] if removed else []
                return {"saved": record, "warnings": warnings}

            if name == "broadsheet_remove_saved":
                self._require_scope(auth_scopes, "broadsheet:write", name)
                removed_count = self.cloud_memory.remove_saved(
                    auth_uid, str(args.get("headline") or ""), issue_date=str(args.get("issue_date") or "")
                )
                return {"removed": removed_count}

            if name == "broadsheet_mark_read":
                self._require_scope(auth_scopes, "broadsheet:write", name)
                marked = args.get("stories")
                if not isinstance(marked, list) or not all(isinstance(s, dict) for s in marked):
                    raise ValueError("'stories' must be a list of story objects.")
                return self.cloud_memory.mark_read(auth_uid, marked, read=args.get("read") is not False)

            if name == "broadsheet_go_deeper":
                self._require_scope(auth_scopes, "broadsheet:read", name)
                headline = str(args.get("headline") or "").strip()
                if not headline:
                    raise ValueError("'headline' must be a non-empty string.")
                raw_urls = args.get("urls")
                urls = [str(u) for u in raw_urls] if isinstance(raw_urls, list) else []
                arc_title = str(args.get("arc_title") or "").strip()
                arc_id = str(args.get("arc_id") or "").strip()
                arc_milestones: list[dict[str, Any]] = []
                if arc_title or arc_id:
                    try:
                        recalled = self.cloud_memory.recall(
                            auth_uid,
                            query=arc_title or arc_id,
                            kind="arcs",
                            limit=5,
                        )
                        arc_candidates = recalled.get("story_arcs") or recalled.get("arcs") or []
                        for arc_item in arc_candidates:
                            if not isinstance(arc_item, dict):
                                continue
                            if arc_item.get("superseded_by"):
                                continue
                            if (
                                (arc_id and str(arc_item.get("arc_id") or "") == arc_id)
                                or (
                                    arc_title
                                    and str(arc_item.get("title") or "").strip().lower()
                                    == arc_title.lower()
                                )
                            ):
                                raw_ms = arc_item.get("milestones")
                                if isinstance(raw_ms, list):
                                    superseded = {
                                        m.get("supersedes_milestone_id") for m in raw_ms if isinstance(m, dict)
                                    } - {None}
                                    for m in raw_ms:
                                        if not isinstance(m, dict) or m.get("milestone_id") in superseded:
                                            continue
                                        m_text = str(
                                            m.get("text") or m.get("delta") or m.get("headline") or ""
                                        ).strip()
                                        if not m_text:
                                            continue
                                        m_date = str(
                                            m.get("date") or m.get("event_date") or m.get("issue_date") or ""
                                        ).strip()
                                        m_url = next(
                                            (
                                                str(src["url"])
                                                for src in (m.get("sources") or [])
                                                if isinstance(src, dict) and src.get("url")
                                            ),
                                            "",
                                        )
                                        arc_milestones.append({"date": m_date, "text": m_text, "url": m_url})
                                break
                    except Exception:
                        arc_milestones = []
                return run_go_deeper(
                    headline=headline,
                    urls=urls,
                    summary=str(args.get("summary") or ""),
                    question=str(args.get("question") or ""),
                    arc_title=arc_title,
                    arc_milestones=arc_milestones,
                )

            if name == "broadsheet_recall":
                self._require_scope(auth_scopes, "broadsheet:read", name)
                if args.get("export_snapshot") is True and args.get("history_month"):
                    return self.cloud_memory.export_history_month(auth_uid, str(args["history_month"]))
                if args.get("export_snapshot") is True:
                    return self.cloud_memory.export_snapshot(auth_uid)
                if args.get("original_id"):
                    return {"original": self.cloud_memory.get_original(auth_uid, str(args["original_id"]))}
                if args.get("kind") == "originals":
                    return {
                        "originals": self.cloud_memory.list_originals(
                            auth_uid,
                            limit=int(args.get("limit") or 10),
                            date_from=str(args.get("date_from") or ""),
                            date_to=str(args.get("date_to") or ""),
                        )
                    }
                return self.cloud_memory.search(
                    auth_uid,
                    query=str(args.get("query") or ""),
                    kind=str(args.get("kind") or "all"),
                    limit=int(args.get("limit") or 10),
                    date_from=str(args.get("date_from") or ""),
                    date_to=str(args.get("date_to") or ""),
                )

            if name == "broadsheet_import_snapshot":
                self._require_scope(auth_scopes, "broadsheet:write", name)
                snap = args.get("snapshot")
                if not isinstance(snap, dict):
                    raise ValueError("'snapshot' must be a portable Broadsheet v2.0 JSON object.")
                return self.cloud_memory.import_snapshot(auth_uid, snap)

            if name == "broadsheet_reset_history":
                self._require_scope(auth_scopes, "broadsheet:write", name)
                if args.get("confirm") is not True:
                    raise ValueError("Ask the reader first, then pass confirm=true to clear their reading history.")
                return self.cloud_memory.reset_reading_history(auth_uid)

            if name == "broadsheet_delete_my_data":
                self._require_scope(auth_scopes, "broadsheet:write", name)
                if args.get("confirm") is not True:
                    raise ValueError(
                        "Pass confirm=true to permanently delete all your Broadsheet cloud data and revoke tokens."
                    )
                deleted = self.cloud_memory.delete_all_user_data(auth_uid)
                revoked = self.oauth_server.revoke_all_user_tokens(auth_uid) if self.oauth_server else 0
                account_deleted = self.oauth_server.delete_sign_in_account(auth_uid) if self.oauth_server else False
                result = {**deleted, "tokens_revoked": revoked, "sign_in_deleted": account_deleted}
                if not account_deleted:
                    result["message"] = (
                        "The reader's Broadsheet data is deleted, but their Google sign-in is still linked: Broadsheet "
                        "still has their name and email address. Tell them that their Google account isn't affected, and to "
                        "ask us to unlink it at the contact address in the privacy policy: "
                        "https://github.com/naheed/broadsheet/blob/main/PRIVACY.md#contact"
                    )
                return result

        raise ValueError(f"Unknown tool '{name}'.")

    # ------------------------------------------------------------------
    # Resources & Prompts (strictly session-scoped + MCP Apps ui://)
    # ------------------------------------------------------------------
    def _load_mcp_app_html(self) -> str:
        if MCP_APP_HTML_PATH.exists():
            # The chat reader and the offline reader share one stylesheet.
            page = MCP_APP_HTML_PATH.read_text(encoding="utf-8")
            page = page.replace("{{READER_STYLES}}", READER_STYLES_PATH.read_text(encoding="utf-8"))
            return page.replace("{{ISSUE_END_JS}}", ISSUE_END_JS_PATH.read_text(encoding="utf-8"))
        raise FileNotFoundError(f"MCP Apps UI template missing: {MCP_APP_HTML_PATH}")

    def list_resources(self, *, session_id: str | None = None) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = [
            {
                "uri": MCP_APP_URI,
                "name": "Broadsheet Interactive Magazine Viewer",
                "description": (
                    "Shows a Broadsheet issue as a single column. Each story opens from its summary to "
                    "the full reporting, then to background from the original sources."
                ),
                "mimeType": MCP_APP_MIME,
                "_meta": self._reader_resource_meta(),
            },
            {
                "uri": "broadsheet://themes",
                "name": "How a Broadsheet Issue Opens",
                "description": "The ways an issue can open: with the stories closed or open.",
                "mimeType": "application/json",
            },
            {
                "uri": "broadsheet://schema/v1",
                "name": "Issue Bundle JSON v1.0 Schema Reference",
                "description": "Documentation for Broadsheet's decoupled content-to-theme JSON contract.",
                "mimeType": "text/markdown",
            },
        ]
        eff_sid = self._effective_session_id(session_id)
        if eff_sid is not None:
            now = time.monotonic()
            with self._lock:
                self._prune_expired_sessions_locked(now)
                sess = self._sessions.get(eff_sid)
                if sess is not None:
                    for issue_id, item in sess["issues"].items():
                        pub = item["bundle"].get("publication", "BROADSHEET")
                        resources.append(
                            {
                                "uri": f"broadsheet://issues/{issue_id}",
                                "name": f"{pub} ({issue_id} JSON)",
                                "description": "Validated Issue Bundle JSON v1.0 for this session issue.",
                                "mimeType": "application/json",
                            }
                        )
                        resources.append(
                            {
                                "uri": f"broadsheet://issues/{issue_id}/html",
                                "name": f"{pub} ({issue_id} HTML)",
                                "description": f"Rendered magazine HTML ({item['theme']} mode).",
                                "mimeType": "text/html",
                            }
                        )
        return resources

    def read_resource(self, uri: str, *, session_id: str | None = None) -> list[dict[str, Any]]:
        if uri in (MCP_APP_URI, LEGACY_MCP_APP_URI):
            return [
                {
                    "uri": uri,
                    "mimeType": MCP_APP_MIME,
                    "text": self._load_mcp_app_html(),
                    "_meta": self._reader_resource_meta(),
                }
            ]
        if uri == "broadsheet://themes":
            return [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(self._dispatch_tool("broadsheet_list_themes", {}, session_id=session_id), indent=2),
                }
            ]
        if uri == "broadsheet://schema/v1":
            schema_doc = SKILL_ROOT / "references" / "schema.md"
            text = schema_doc.read_text(encoding="utf-8") if schema_doc.exists() else "# Issue Bundle JSON v1.0"
            return [{"uri": uri, "mimeType": "text/markdown", "text": text}]
        if uri.startswith("broadsheet://issues/"):
            rest = uri[len("broadsheet://issues/") :]
            if rest.endswith("/html"):
                issue_id = rest[: -len("/html")]
                cached = self._get_cached_issue(issue_id, session_id=session_id)
                html_text = cached.get("html") or render_bundle(
                    cached["bundle"], theme_name=cached.get("theme") or "editorial", target="browser"
                )
                return [{"uri": uri, "mimeType": "text/html", "text": html_text}]
            cached = self._get_cached_issue(rest, session_id=session_id)
            return [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(cached["bundle"], indent=2, ensure_ascii=False),
                }
            ]
        raise ValueError(f"Unknown resource URI '{uri}'.")

    def list_prompts(self, *, auth_uid: str | None = None) -> list[dict[str, Any]]:
        prompts: list[dict[str, Any]] = [
            {
                "name": "morning-briefing",
                "description": (
                    "Formatting guide for turning reading notes or public feeds into a "
                    "calm Broadsheet issue."
                ),
                "arguments": [
                    {
                        "name": "theme",
                        "description": THEME_DESCRIPTION,
                        "required": False,
                    },
                    {
                        "name": "reader_lens",
                        "description": "Role perspective for Why It Matters (e.g., Product Leader Lens, Staff Engineer Lens).",
                        "required": False,
                    },
                ],
            },
            {
                "name": "demo-issue",
                "description": (
                    "Build a zero-setup demo Broadsheet issue from four overlapping AI & Tech feeds "
                    "showing merged stories, where sources differ, and how many articles went in."
                ),
                "arguments": [
                    {
                        "name": "reader_lens",
                        "description": "Role perspective for Why It Matters (e.g., Product Manager, Staff Engineer).",
                        "required": False,
                    },
                    {
                        "name": "preset",
                        "description": "Curated demo feed preset (default: ai-tech).",
                        "required": False,
                    },
                ],
            },
        ]
        if (auth_uid and self.cloud_memory is not None) or not self.remote_mode:
            prompts.append(
                {
                    "name": "setup-gmail",
                    "description": (
                        "Guided read-only Gmail onboarding: inspect labels and recent newsletters without "
                        "modifying Gmail, save the reader's profile, and build their first issue."
                    ),
                    "arguments": [
                        {
                            "name": "reader_lens",
                            "description": "Optional role perspective for Why It Matters.",
                            "required": False,
                        },
                    ],
                }
            )
        return prompts

    def get_prompt(
        self,
        name: str,
        arguments: dict[str, Any] | None,
        *,
        auth_uid: str | None = None,
    ) -> dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}
        if name == "demo-issue":
            lens = args.get("reader_lens") or "Product Manager"
            preset = str(args.get("preset") or "ai-tech").strip().lower()
            if preset not in DEMO_FEED_PRESETS:
                supported = ", ".join(sorted(DEMO_FEED_PRESETS.keys()))
                raise ValueError(f"Unknown demo preset '{preset}'. Supported presets: {supported}.")
            instructions = (
                f"Build a Broadsheet demo issue for a '{lens}' reader using the '{preset}' overlapping feed preset.\n\n"
                "Steps:\n"
                f"1. Call broadsheet_ingest_rss with demo=true and preset='{preset}' to pull recent articles across "
                "four overlapping AI & Tech feeds.\n"
                "2. Merge colliding stories across outlets into distinct stories, with what each source says in `differences` "
                "where they disagree.\n"
                "3. For each story write a plain headline, a one-sentence factual 'What's the TL;DR', a role-specific "
                f"'Why It Matters' for a {lens}, unique numbers in 'By the Numbers', non-repeating 'More Details', "
                "and clean links to the original articles.\n"
                "4. Pass the `coverage` from step 1 to broadsheet_build, so the page says what went in, "
                "then render the finished issue in Broadsheet. Do not commit this demo run to personal history."
            )
            return {
                "description": "Broadsheet zero-setup overlapping demo issue guide",
                "messages": [{"role": "user", "content": {"type": "text", "text": instructions}}],
            }
        if name == "setup-gmail":
            is_v2 = bool(auth_uid and self.cloud_memory is not None)
            if not is_v2 and self.remote_mode:
                raise ValueError(
                    "The 'setup-gmail' prompt requires an authenticated /mcp/v2 session or local stdio server."
                )
            lens = args.get("reader_lens") or ""
            lens_hint = f" The reader's role is '{lens}'." if lens else " Ask the reader their role for 'Why It Matters'."
            if is_v2:
                commit_step = (
                    "4. Save the confirmed preferences via broadsheet_profile(action='set'), build the reader's first "
                    "Broadsheet issue, and commit it with broadsheet_commit_issue so future check-ins skip repeats and "
                    "track ongoing Story Arcs."
                )
            else:
                commit_step = (
                    "4. Save the confirmed preferences via broadsheet_profile(action='set'), build the reader's first "
                    "Broadsheet issue, and record it locally with broadsheet_memory(action='mark_seen') so future "
                    "check-ins skip repeats and track ongoing Story Arcs."
                )
            instructions = (
                "Run Broadsheet's guided read-only Gmail setup.\n\n"
                "Rules:\n"
                "1. Keep Gmail strictly read-only — never modify labels, archive, or mark anything as read.\n"
                "2. Inspect the reader's Gmail labels and the last 7 days of newsletters or updates.\n"
                "3. Suggest which labels or publications to prioritize and which noise/promos to skip."
                f"{lens_hint}\n"
                f"{commit_step}"
            )
            return {
                "description": "Broadsheet guided read-only Gmail onboarding",
                "messages": [{"role": "user", "content": {"type": "text", "text": instructions}}],
            }
        if name != "morning-briefing":
            raise ValueError(f"Unknown prompt '{name}'.")
        theme = args.get("theme") or "editorial"
        lens = args.get("reader_lens") or "Strategic Lens"
        if auth_uid and self.cloud_memory is not None:
            instructions = (
                f"Run today's Broadsheet catch-up using theme '{theme}' and the '{lens}' perspective.\n\n"
                "Continuity workflow (/mcp/v2):\n"
                "1. Call broadsheet_catchup_state to fetch the reader's profile, catch-up window, gmail_query, "
                "source_windows, priority sources, and active Story Arc hot_roster. If it returns `first_issue`, follow "
                "that guidance.\n"
                "2. Gather matching newsletters from Gmail (strictly read-only — never alter labels or read status) "
                "or the reader's public RSS feeds, each for its own window in source_windows. If Gmail isn't connected in "
                "this app, use the feeds and don't ask for Gmail. Call broadsheet_filter_digested with candidate message IDs.\n"
                "3. Write a distinct story for everything that matters to the reader, most important first, with plain headlines, "
                "merging overlapping coverage and noting where writers differ. Tag continuing stories with matching '**Arc**: <Title>' from hot_roster. Do not repeat "
                "points across TL;DR, Why It Matters, By the Numbers, and More Details. Attach clean original source URLs "
                "tagged Primary, Paper, Reporting, or Analysis.\n"
                "4. Render the issue with broadsheet_build (or broadsheet_render) in the MCP Apps viewer.\n"
                "5. Immediately call broadsheet_commit_issue with the delivered bundle and digested source_ids "
                "(or source_ids + advance_window=true on a quiet window) so tomorrow's issue picks up cleanly. Set "
                "sources_checked to the sources you searched, and leave out any that isn't connected or that failed."
            )
        else:
            instructions = (
                f"Format today's Broadsheet morning briefing using theme '{theme}' and the '{lens}' perspective.\n\n"
                "Writing rules:\n"
                "1. Group related coverage into distinct stories with plain headlines, most important first.\n"
                "2. Do not repeat points across sections: What's the TL;DR states facts; Why It Matters states role-specific impact; "
                "By the Numbers lists unique numbers from the sources; More Details adds new details without recapping TL;DR.\n"
                "3. Attach clean original source URLs tagged as Primary, Paper, Reporting, or Analysis.\n"
                "4. Format the digest as structured Markdown so it can be rendered as an interactive Broadsheet issue."
            )
        return {
            "description": "Broadsheet morning briefing formatting guide",
            "messages": [{"role": "user", "content": {"type": "text", "text": instructions}}],
        }

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 request handler
    # ------------------------------------------------------------------
    def handle_message(
        self,
        msg: Any,
        *,
        session_id: str | None = None,
        auth_uid: str | None = None,
        auth_scopes: frozenset[str] | None = None,
        auth_client: str = "",
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Handle one JSON-RPC message. Returns `(response_dict_or_None, newly_created_session_id_or_None)`."""
        if not isinstance(msg, dict):
            return (
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid Request"},
                },
                None,
            )

        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        # JSON-RPC notifications have no 'id' -> no response emitted
        if req_id is None:
            return None, None

        if not isinstance(method, str):
            return (
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32600, "message": "Missing method name"},
                },
                None,
            )

        new_session_id: str | None = None
        try:
            if method == "initialize":
                client_ver = params.get("protocolVersion")
                negotiated = (
                    client_ver if client_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
                )
                if self.remote_mode and not self.stateless:
                    new_session_id = self.create_session() or None
                result: Any = {
                    "protocolVersion": negotiated,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                        "prompts": {"listChanged": False},
                        "extensions": {
                            "io.modelcontextprotocol/ui": {
                                "mimeTypes": [MCP_APP_MIME],
                            }
                        },
                    },
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                    "instructions": SERVER_V2_INSTRUCTIONS if (auth_uid and self.cloud_memory is not None) else SERVER_INSTRUCTIONS,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.list_tools(auth_uid=auth_uid, auth_scopes=auth_scopes)}
            elif method == "tools/call":
                tool_name = params.get("name")
                if not isinstance(tool_name, str):
                    raise KeyError("Missing required 'name' parameter for tools/call.")
                result = self.call_tool(
                    tool_name,
                    params.get("arguments"),
                    session_id=session_id,
                    auth_uid=auth_uid,
                    auth_scopes=auth_scopes,
                    auth_client=auth_client,
                )
            elif method == "resources/list":
                result = {"resources": self.list_resources(session_id=session_id)}
            elif method == "resources/read":
                uri = params.get("uri")
                if not isinstance(uri, str):
                    raise KeyError("Missing required 'uri' parameter for resources/read.")
                result = {"contents": self.read_resource(uri, session_id=session_id)}
            elif method == "prompts/list":
                result = {"prompts": self.list_prompts(auth_uid=auth_uid)}
            elif method == "prompts/get":
                pname = params.get("name")
                if not isinstance(pname, str):
                    raise KeyError("Missing required 'name' parameter for prompts/get.")
                result = self.get_prompt(pname, params.get("arguments"), auth_uid=auth_uid)
            else:
                return (
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"},
                    },
                    None,
                )
            return {"jsonrpc": "2.0", "id": req_id, "result": result}, new_session_id
        except KeyError as exc:
            return (
                {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}},
                None,
            )
        except ValueError as exc:
            return (
                {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}},
                None,
            )
        except TimeoutError as exc:
            return (
                {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32500, "message": f"Deadline exceeded: {exc}"}},
                None,
            )
        except ConnectionError as exc:
            return (
                {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32502, "message": f"Service unavailable: {exc}"}},
                None,
            )
        except Exception as exc:
            return (
                {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": f"Internal error: {exc}"}},
                None,
            )


def serve_stdio(server: BroadsheetMCPServer) -> int:
    """Run line-delimited JSON-RPC 2.0 MCP loop over stdin/stdout."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        response, _ = server.handle_message(payload, session_id=LOCAL_STDIO_SESSION_ID)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def build_cloud_v2_from_env() -> tuple[FirestoreMemoryStore | None, BroadsheetOAuthServer | None]:
    """Construct Firestore cloud memory and OAuth 2.1 server from env vars when configured."""
    project = os.environ.get("BROADSHEET_FIRESTORE_PROJECT", "").strip()
    csrf_secret = os.environ.get("BROADSHEET_OAUTH_CSRF_SECRET", "").strip()
    if not project or not csrf_secret:
        return None, None
    db_id = os.environ.get("BROADSHEET_FIRESTORE_DB", "broadsheet-db").strip() or "broadsheet-db"
    issuer = os.environ.get("BROADSHEET_OAUTH_ISSUER", "https://broadsheet-mcp.cloud.run").strip().rstrip("/")
    fb_api_key = os.environ.get("BROADSHEET_FIREBASE_API_KEY", "").strip()
    fb_auth_domain = os.environ.get("BROADSHEET_FIREBASE_AUTH_DOMAIN", f"{project}.firebaseapp.com").strip()
    db = RestFirestoreClient(project, db_id)
    cloud_mem = FirestoreMemoryStore(db)
    oauth_srv = BroadsheetOAuthServer(
        db,
        issuer_url=issuer,
        csrf_secret=csrf_secret,
        firebase_api_key=fb_api_key,
        firebase_auth_domain=fb_auth_domain,
        firebase_project_id=project,
    )
    return cloud_mem, oauth_srv


def build_http_server(
    server: BroadsheetMCPServer,
    host: str,
    port: int,
    *,
    rate_limit_rpm: int | None = None,
    max_concurrent: int | None = None,
    request_timeout: float | None = None,
    trust_proxy: bool | None = None,
    trusted_proxy_hops: int | None = None,
    trusted_rate_limit_rpm: int | None = None,
    fetch_provider_ranges: bool = False,
    cloud_memory: FirestoreMemoryStore | None = None,
    oauth_server: BroadsheetOAuthServer | None = None,
) -> ThreadingHTTPServer:
    """Create a hardened Streamable HTTP ThreadingHTTPServer (for serving & testing).

    `fetch_provider_ranges` keeps the assistants' published IP lists up to date. It only applies
    behind a trusted proxy, because a local server never sees assistant addresses.
    """
    if cloud_memory is not None:
        server.cloud_memory = cloud_memory
    if oauth_server is not None:
        server.oauth_server = oauth_server
    if server.remote_mode and server.cloud_memory is None and server.oauth_server is None:
        env_mem, env_oauth = build_cloud_v2_from_env()
        if env_mem is not None and env_oauth is not None:
            server.cloud_memory = env_mem
            server.oauth_server = env_oauth

    rpm = rate_limit_rpm if rate_limit_rpm is not None else int(
        os.environ.get("BROADSHEET_RATE_LIMIT_RPM", str(DEFAULT_RATE_LIMIT_RPM))
    )
    trusted_rpm = trusted_rate_limit_rpm if trusted_rate_limit_rpm is not None else int(
        os.environ.get("BROADSHEET_TRUSTED_RATE_LIMIT_RPM", str(DEFAULT_TRUSTED_RATE_LIMIT_RPM))
    )
    # A trusted address never gets less than an unknown one.
    trusted_rpm = max(rpm, trusted_rpm)
    concurrency_limit = max(
        1,
        max_concurrent
        if max_concurrent is not None
        else int(os.environ.get("BROADSHEET_MAX_CONCURRENT_REQUESTS", str(DEFAULT_MAX_CONCURRENT_REQUESTS))),
    )
    sock_timeout = float(
        request_timeout
        if request_timeout is not None
        else os.environ.get("BROADSHEET_REQUEST_TIMEOUT", str(DEFAULT_REQUEST_TIMEOUT_SECONDS))
    )
    limiter = SlidingWindowRateLimiter(max_requests=rpm, window_seconds=60)
    concurrency_sem = threading.BoundedSemaphore(concurrency_limit)
    use_proxy = (
        trust_proxy
        if trust_proxy is not None
        else os.environ.get("BROADSHEET_TRUST_PROXY", "").lower() in ("1", "true", "yes")
    )
    proxy_hops = max(
        1,
        trusted_proxy_hops
        if trusted_proxy_hops is not None
        else int(os.environ.get("BROADSHEET_TRUSTED_PROXY_HOPS", "1")),
    )
    provider_ranges = TrustedProviderRanges(
        [c for c in os.environ.get("BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS", "").split(",") if c.strip()],
        urls=PROVIDER_RANGE_URLS if fetch_provider_ranges and use_proxy else (),
    )
    provider_ranges.refresh_if_due()
    verify_path = os.environ.get("BROADSHEET_VERIFY_PATH", "").strip()
    verify_token = os.environ.get("BROADSHEET_VERIFY_TOKEN", "")
    google_verify_tokens = [
        tok.strip()
        for tok in os.environ.get("BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS", "").split(",")
        if tok.strip()
    ]
    mcp_paths = {"/mcp", "/mcp/v1"}
    v2_enabled = bool(server.cloud_memory is not None and server.oauth_server is not None)
    oauth_cors_headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Expose-Headers": "WWW-Authenticate",
    }
    max_oauth_body_bytes = 64 * 1024

    class _MCPHTTPHandler(BaseHTTPRequestHandler):
        def setup(self) -> None:
            super().setup()
            self.request.settimeout(sock_timeout)

        def log_message(self, fmt: str, *args: Any) -> None:
            # Operational metadata only — never logs user payloads or headers
            sys.stderr.write(f"[broadsheet-mcp-http] {fmt % args}\n")

        def _client_ip(self) -> str:
            remote = self.client_address[0] if self.client_address else "unknown"
            return extract_client_ip(
                remote,
                # Join repeated headers so a caller's own first header cannot hide the proxy's entry.
                ", ".join(self.headers.get_all("X-Forwarded-For") or []),
                trust_proxy=use_proxy,
                trusted_proxy_hops=proxy_hops,
            )

        def _check_rate_limit(self) -> bool:
            provider_ranges.refresh_if_due()
            client_ip = self._client_ip()
            limit = trusted_rpm if provider_ranges.contains(client_ip) else rpm
            allowed, retry_after = limiter.allow(client_ip, max_requests=limit)
            if not allowed:
                body = json.dumps({"error": "Rate limit exceeded. Please retry shortly."}).encode("utf-8")
                self.send_response(HTTPStatus.TOO_MANY_REQUESTS)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Retry-After", str(retry_after))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return False
            return True

        def _send_json(self, status: int, obj: Any, extra_headers: dict[str, str] | None = None) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, html_text: str, extra_headers: dict[str, str] | None = None) -> None:
            body = html_text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _read_body(self, max_bytes: int) -> bytes | None:
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header."})
                return None
            if length <= 0 or length > max_bytes:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": f"Body length must be between 1 and {max_bytes} bytes."},
                )
                return None
            try:
                return self.rfile.read(length)
            except TimeoutError:
                self._send_json(HTTPStatus.REQUEST_TIMEOUT, {"error": "Request body read timed out."})
                return None

        def _parse_oauth_params(self, raw: bytes) -> dict[str, str]:
            ctype = (self.headers.get("Content-Type") or "").lower()
            text = raw.decode("utf-8", errors="replace").strip()
            if "application/json" in ctype or text.startswith("{"):
                data = json.loads(text)
                if not isinstance(data, dict):
                    raise OAuthError("invalid_request", "Expected JSON object.")
                return {str(k): "" if v is None else str(v) for k, v in data.items()}
            parsed = urllib.parse.parse_qs(text, keep_blank_values=True)
            return {k: (vals[0] if vals else "") for k, vals in parsed.items()}

        def _send_v2_unauthorized(self, *, had_auth_header: bool) -> None:
            assert server.oauth_server is not None
            www_auth = (
                server.oauth_server.www_authenticate_header(
                    error="invalid_token",
                    description="Access token is invalid or expired.",
                )
                if had_auth_header
                else server.oauth_server.www_authenticate_header()
            )
            hdrs = {**oauth_cors_headers, "WWW-Authenticate": www_auth}
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "unauthorized", "error_description": "Valid Bearer access token required."},
                extra_headers=hdrs,
            )

        def do_OPTIONS(self) -> None:  # noqa: N802
            req_path = self.path.split("?", 1)[0].rstrip("/")
            if v2_enabled and (
                req_path.startswith("/.well-known/oauth-")
                or req_path.startswith("/oauth/")
                or req_path == "/mcp/v2"
            ):
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
                self.send_header(
                    "Access-Control-Allow-Headers",
                    "Authorization, Content-Type, Mcp-Session-Id, MCP-Protocol-Version",
                )
                self.send_header("Access-Control-Expose-Headers", "WWW-Authenticate, Mcp-Session-Id")
                self.send_header("Access-Control-Max-Age", "600")
                self.end_headers()
                return
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            parsed_url = urllib.parse.urlsplit(self.path)
            req_path = parsed_url.path
            norm_path = req_path.rstrip("/")
            if google_verify_tokens and req_path == "/.well-known/google-connected-apps":
                self._send_json(HTTPStatus.OK, {"verification_tokens": google_verify_tokens})
                return
            if verify_path and verify_token and req_path == verify_path:
                body = verify_token.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if v2_enabled and server.oauth_server is not None:
                if norm_path in (
                    "/.well-known/oauth-protected-resource",
                    "/.well-known/oauth-protected-resource/mcp/v2",
                ):
                    self._send_json(
                        HTTPStatus.OK,
                        server.oauth_server.protected_resource_metadata(),
                        extra_headers=oauth_cors_headers,
                    )
                    return
                if norm_path in (
                    "/.well-known/oauth-authorization-server",
                    "/.well-known/oauth-authorization-server/mcp/v2",
                ):
                    self._send_json(
                        HTTPStatus.OK,
                        server.oauth_server.authorization_server_metadata(),
                        extra_headers=oauth_cors_headers,
                    )
                    return
                if norm_path == "/oauth/authorize":
                    if not self._check_rate_limit():
                        return
                    q_multi = urllib.parse.parse_qs(parsed_url.query, keep_blank_values=True)
                    q_flat = {k: (v[0] if v else "") for k, v in q_multi.items()}
                    try:
                        html_page, _tx = server.oauth_server.build_authorize_page(
                            q_flat, keep_originals=server.keep_originals
                        )
                    except OAuthError as exc:
                        self._send_json(exc.status, exc.to_dict())
                        return
                    except FirestoreError:
                        self._send_json(
                            HTTPStatus.SERVICE_UNAVAILABLE,
                            {"error": "temporarily_unavailable", "error_description": "Storage temporarily unavailable."},
                        )
                        return
                    self._send_html(
                        HTTPStatus.OK,
                        html_page,
                        extra_headers={"Cross-Origin-Opener-Policy": "same-origin-allow-popups"},
                    )
                    return
                if norm_path == "/mcp/v2":
                    auth_hdr = self.headers.get("Authorization")
                    try:
                        tok_info = server.oauth_server.verify_bearer_token(auth_hdr)
                    except FirestoreError:
                        self._send_json(
                            HTTPStatus.SERVICE_UNAVAILABLE,
                            {"error": "temporarily_unavailable", "error_description": "Storage temporarily unavailable."},
                        )
                        return
                    if tok_info is None:
                        self._send_v2_unauthorized(had_auth_header=bool(auth_hdr))
                        return
                    self._send_json(
                        HTTPStatus.METHOD_NOT_ALLOWED,
                        {"error": "Method not allowed. POST JSON-RPC 2.0 requests to /mcp/v2."},
                        extra_headers={"Allow": "POST, DELETE, OPTIONS"},
                    )
                    return
            if norm_path in ("", "/health", "/healthz"):
                endpoints = ["/mcp", "/mcp/v1", "/mcp/v2"] if v2_enabled else ["/mcp", "/mcp/v1"]
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "server": SERVER_NAME,
                        "version": SERVER_VERSION,
                        "transport": "streamable-http",
                        "stateless": server.stateless,
                        "session_isolation": True,
                        "v2_enabled": v2_enabled,
                        "keep_originals": server.keep_originals,
                        "editor_mode": server.editor_mode,
                        "editor_model": server.editor_model,
                        "mcp_endpoint": "/mcp",
                        "mcp_endpoints": endpoints,
                    },
                )
                return
            if norm_path in mcp_paths:
                self._send_json(
                    HTTPStatus.METHOD_NOT_ALLOWED,
                    {"error": "Method not allowed. POST JSON-RPC 2.0 requests to /mcp or /mcp/v1."},
                    extra_headers={"Allow": "POST, DELETE"},
                )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found. POST JSON-RPC 2.0 to /mcp or /mcp/v1."})

        def do_DELETE(self) -> None:  # noqa: N802
            norm_path = self.path.split("?", 1)[0].rstrip("/")
            if norm_path == "/mcp/v2" and v2_enabled and server.oauth_server is not None:
                auth_hdr = self.headers.get("Authorization")
                try:
                    tok_info = server.oauth_server.verify_bearer_token(auth_hdr)
                except FirestoreError:
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"error": "temporarily_unavailable", "error_description": "Storage temporarily unavailable."},
                    )
                    return
                if tok_info is None:
                    self._send_v2_unauthorized(had_auth_header=bool(auth_hdr))
                    return
            elif norm_path not in mcp_paths:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "DELETE /mcp or /mcp/v1 to terminate a session."})
                return
            if server.stateless:
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            sid = (self.headers.get("Mcp-Session-Id") or "").strip()
            if not sid:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing Mcp-Session-Id header."})
                return
            server.delete_session(sid)
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def do_POST(self) -> None:  # noqa: N802
            norm_path = self.path.split("?", 1)[0].rstrip("/")
            is_oauth_post = v2_enabled and norm_path in (
                "/oauth/register",
                "/oauth/authorize/confirm",
                "/oauth/token",
                "/oauth/revoke",
            )
            is_v2_mcp = v2_enabled and norm_path == "/mcp/v2"
            if not is_oauth_post and not is_v2_mcp and norm_path not in mcp_paths:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "POST JSON-RPC 2.0 requests to /mcp or /mcp/v1."})
                return
            if not concurrency_sem.acquire(blocking=False):
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {"error": "Server is temporarily overloaded. Please retry shortly."},
                    extra_headers={"Retry-After": "2"},
                )
                return
            try:
                if not self._check_rate_limit():
                    return

                if is_oauth_post:
                    assert server.oauth_server is not None
                    raw = self._read_body(max_oauth_body_bytes)
                    if raw is None:
                        return
                    try:
                        if norm_path == "/oauth/register":
                            data = json.loads(raw.decode("utf-8"))
                            res = server.oauth_server.register_client(data)
                            self._send_json(HTTPStatus.CREATED, res, extra_headers=oauth_cors_headers)
                            return
                        if norm_path == "/oauth/authorize/confirm":
                            data = json.loads(raw.decode("utf-8"))
                            res = server.oauth_server.confirm_authorization(data)
                            self._send_json(HTTPStatus.OK, res)
                            return
                        if norm_path == "/oauth/token":
                            params = self._parse_oauth_params(raw)
                            res = server.oauth_server.exchange_token(params)
                            self._send_json(HTTPStatus.OK, res, extra_headers=oauth_cors_headers)
                            return
                        if norm_path == "/oauth/revoke":
                            params = self._parse_oauth_params(raw)
                            res = server.oauth_server.revoke_token(params)
                            self._send_json(HTTPStatus.OK, res, extra_headers=oauth_cors_headers)
                            return
                    except json.JSONDecodeError as exc:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "invalid_request", "error_description": f"Invalid JSON: {exc}"},
                            extra_headers=oauth_cors_headers,
                        )
                        return
                    except OAuthError as exc:
                        if exc.refused_host:
                            self.log_message("[broadsheet-oauth] refused redirect host: %s", exc.refused_host)
                        self._send_json(exc.status, exc.to_dict(), extra_headers=oauth_cors_headers)
                        return
                    except FirestoreError:
                        self._send_json(
                            HTTPStatus.SERVICE_UNAVAILABLE,
                            {"error": "temporarily_unavailable", "error_description": "Storage temporarily unavailable."},
                            extra_headers=oauth_cors_headers,
                        )
                        return

                auth_uid: str | None = None
                auth_scopes: frozenset[str] | None = None
                auth_client = ""
                if is_v2_mcp:
                    assert server.oauth_server is not None
                    auth_hdr = self.headers.get("Authorization")
                    try:
                        tok_info = server.oauth_server.verify_bearer_token(auth_hdr)
                    except FirestoreError:
                        self._send_json(
                            HTTPStatus.SERVICE_UNAVAILABLE,
                            {"error": "temporarily_unavailable", "error_description": "Storage temporarily unavailable."},
                        )
                        return
                    if tok_info is None:
                        self._send_v2_unauthorized(had_auth_header=bool(auth_hdr))
                        return
                    auth_uid = tok_info["uid"]
                    auth_client = tok_info["client_id"]
                    auth_scopes = frozenset(s for s in str(tok_info.get("scope") or "").split() if s)

                raw = self._read_body(MAX_HTTP_BODY_BYTES)
                if raw is None:
                    return
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                    )
                    return

                incoming_sid = None if server.stateless else ((self.headers.get("Mcp-Session-Id") or "").strip() or None)
                if incoming_sid and not server.has_session(incoming_sid):
                    is_init = isinstance(payload, dict) and payload.get("method") == "initialize"
                    if not is_init:
                        self._send_json(
                            HTTPStatus.NOT_FOUND,
                            {
                                "jsonrpc": "2.0",
                                "id": payload.get("id") if isinstance(payload, dict) else None,
                                "error": {
                                    "code": -32001,
                                    "message": "Session expired or unknown. Send initialize to start a new session.",
                                },
                            },
                        )
                        return

                if isinstance(payload, list):
                    responses = []
                    new_sid: str | None = None
                    for item in payload:
                        if auth_uid is not None:
                            r, created = server.handle_message(
                                item,
                                session_id=incoming_sid,
                                auth_uid=auth_uid,
                                auth_scopes=auth_scopes,
                                auth_client=auth_client,
                            )
                        else:
                            r, created = server.handle_message(item, session_id=incoming_sid)
                        if created:
                            new_sid = created
                            incoming_sid = created
                        if r is not None:
                            responses.append(r)
                    headers = {"Mcp-Session-Id": new_sid} if new_sid else None
                    if not responses:
                        self.send_response(HTTPStatus.ACCEPTED)
                        for k, v in (headers or {}).items():
                            self.send_header(k, v)
                        self.end_headers()
                        return
                    self._send_json(HTTPStatus.OK, responses, extra_headers=headers)
                    return

                if auth_uid is not None:
                    resp, created_sid = server.handle_message(
                        payload,
                        session_id=incoming_sid,
                        auth_uid=auth_uid,
                        auth_scopes=auth_scopes,
                        auth_client=auth_client,
                    )
                else:
                    resp, created_sid = server.handle_message(payload, session_id=incoming_sid)
                headers = {"Mcp-Session-Id": created_sid} if created_sid else None
                if resp is None:
                    self.send_response(HTTPStatus.ACCEPTED)
                    for k, v in (headers or {}).items():
                        self.send_header(k, v)
                    self.end_headers()
                    return
                self._send_json(HTTPStatus.OK, resp, extra_headers=headers)
            finally:
                concurrency_sem.release()

    return ThreadingHTTPServer((host, port), _MCPHTTPHandler)


def serve_http(server: BroadsheetMCPServer, host: str, port: int) -> int:
    """Run optional MCP Streamable HTTP transport (POST/DELETE /mcp + GET /health + optional /mcp/v2)."""
    httpd = build_http_server(server, host, port, fetch_provider_ranges=True)
    mode_lbl = "stateless" if server.stateless else "stateful-sessions"
    v2_lbl = " + /mcp/v2 OAuth" if (server.cloud_memory and server.oauth_server) else ""
    sys.stderr.write(
        f"Broadsheet MCP Streamable HTTP server ({mode_lbl}{v2_lbl}) listening on http://{host}:{port}/mcp\n"
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="broadsheet-mcp",
        description="Broadsheet zero-dependency Model Context Protocol server (stdio or Streamable HTTP).",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="MCP transport mode: 'stdio' (default for local clients) or 'http' (Streamable HTTP, stateless by default).",
    )
    parser.add_argument(
        "--stateful-sessions",
        action="store_true",
        help="Enable per-session Mcp-Session-Id in-memory caching for single-instance HTTP deployments.",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("HOST", "127.0.0.1"),
        help="Bind host for --transport http (default: 127.0.0.1 or $HOST).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8787")),
        help="Bind port for --transport http (default: 8787 or $PORT).",
    )
    args = parser.parse_args(argv)

    is_http = args.transport == "http"
    server = BroadsheetMCPServer(
        remote_mode=is_http,
        stateless=(is_http and not args.stateful_sessions),
    )
    if is_http:
        return serve_http(server, args.host, args.port)
    return serve_stdio(server)


if __name__ == "__main__":
    raise SystemExit(main())
