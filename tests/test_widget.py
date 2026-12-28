"""Comprehensive test suite for Broadsheet's OpenAI / MCP Apps widget (v2) and standalone offline exports.

Covers:
  1. Static checks: inline JS syntax (node --check), zero external CDN/font URLs in widget,
     and 100% self-contained zero-external-resource validation across ALL 3 modes in offline mode.
  2. RSS adapter contract: zero headline/TL;DR/body duplication, clean punctuation spacing,
     and configurable IANA publication timezone.
  3. Headless Chromium (Playwright) live DOM, interaction, 3-mode, responsive viewport
     (375px mobile, 700px ChatGPT split-pane, 1100px fullscreen), live theme-sync,
     hostile XSS/extreme input, AND network-blocked offline standalone rendering tests.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from core.cloud_memory import InMemoryFirestoreClient  # noqa: E402
from core.editor import ingest_stories  # noqa: E402
from core.oauth import BroadsheetOAuthServer, compute_pkce_s256  # noqa: E402
from core.schema import validate_bundle  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import ingest_rss  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402
from render.engine import list_themes, render_bundle, scan_external_resource_urls  # noqa: E402


def _widget_html() -> str:
    """The page as the server sends it, with the shared stylesheet filled in."""
    return BroadsheetMCPServer(remote_mode=True, stateless=True)._load_mcp_app_html()


def _find_chromium_executable() -> str | None:
    for candidate in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _has_playwright() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


class TestWidgetStaticOfflineAndRSSContract(unittest.TestCase):
    def test_widget_js_syntax_and_zero_external_network_urls(self) -> None:
        html_text = _widget_html()
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertEqual(scan_external_resource_urls(html_text), [])
        self.assertNotIn("fonts.googleapis.com", html_text)
        self.assertNotIn("gstatic.com", html_text)
        self.assertNotIn("<select", html_text)

        scripts = re.findall(r"<script>\s*(.*?)\s*</script>", html_text, re.S)
        self.assertEqual(len(scripts), 1)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tmp:
            tmp.write(scripts[0])
            tmp_path = tmp.name
        try:
            res = subprocess.run(["node", "--check", tmp_path], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Widget JS syntax error: {res.stderr}")
        finally:
            os.unlink(tmp_path)

    def test_chat_reader_and_offline_reader_share_one_design(self) -> None:
        styles = (REPO_ROOT / "skills/broadsheet/assets/themes/editorial/styles.css").read_text(encoding="utf-8")
        page = _widget_html()
        self.assertIn(styles, page)
        self.assertNotIn("{{", page)

    def test_embedded_page_has_no_browser_storage_or_url_state(self) -> None:
        """Some chat apps refuse a page that mentions browser storage at all, so no build of the page has it."""
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        bundle = ingest_markdown(md, issue_number=7, timestamp_iso="2026-12-22")
        pages = [render_bundle(bundle, target="browser", offline=True) for _ in range(2)]
        plugin_page = render_bundle(bundle, target="antigravity")
        self.assertEqual(pages[0], pages[1])
        self.assertLess(len(pages[0].encode("utf-8")), 150_000)
        self.assertRegex(pages[0], r'<meta name="generator" content="Broadsheet [\d.]+" />')
        for text in (pages[0], plugin_page, _widget_html()):
            for banned in ("localStorage", "sessionStorage", "history.", "window.open(", "navigator.clipboard", "location."):
                self.assertNotIn(banned, text)

    def test_mcp_build_returns_an_embeddable_page_when_offline(self) -> None:
        from mcp_server import BroadsheetMCPServer

        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        out = BroadsheetMCPServer(remote_mode=True)._dispatch_tool(
            "broadsheet_build", {"markdown": md, "offline": True, "include_html": True}
        )
        self.assertNotIn("localStorage", out["html"])

    def test_hosted_result_leaves_out_the_page_unless_it_is_wanted(self) -> None:
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        hosted = BroadsheetMCPServer(remote_mode=True, stateless=True)
        for args, sent in (({}, False), ({"include_html": True}, True), ({"offline": True}, True), ({"offline": True, "include_html": False}, False)):
            with self.subTest(args=args):
                built = hosted.call_tool("broadsheet_build", {"markdown": md, **args})["structuredContent"]
                shown = hosted.call_tool("broadsheet_render", {"bundle": built["bundle"], **args})["structuredContent"]
                self.assertEqual(("html" in built, "html" in shown), (sent, sent))
        self.assertIn("html", BroadsheetMCPServer().call_tool("broadsheet_build", {"markdown": md})["structuredContent"])

    def test_reader_page_declares_what_chatgpt_requires(self) -> None:
        server = BroadsheetMCPServer(remote_mode=True, stateless=True)
        server.oauth_server = SimpleNamespace(issuer_url="https://broadsheet.example")
        listed = next(r for r in server.list_resources() if r["uri"].startswith("ui://"))
        meta = server.read_resource(listed["uri"])[0]["_meta"]
        self.assertEqual(listed["_meta"], meta)
        self.assertEqual(meta["openai/widgetDomain"], "https://broadsheet.example")
        # Claude checks `ui.domain` against its own format, and shows an error instead of the page.
        self.assertNotIn("domain", meta["ui"])
        self.assertEqual(meta["openai/ui"]["preferredDisplayMode"], "fullscreen")

    def test_issue_is_dated_in_the_readers_timezone(self) -> None:
        from ingest.rss_adapter import issue_timestamp
        from mcp_server import BroadsheetMCPServer

        la = "America/Los_Angeles"
        self.assertEqual(issue_timestamp("2026-12-28T01:50:00Z", la)[:10], "2026-12-27")
        self.assertEqual(issue_timestamp("2026-12-28", la), "2026-12-28")
        self.assertEqual(issue_timestamp("2026-12-28T01:50:00Z", None), "2026-12-28T01:50:00Z")
        with self.assertRaisesRegex(ValueError, "Unknown IANA timezone"):
            issue_timestamp(None, "Nowhere/Here")

        server = BroadsheetMCPServer(remote_mode=True)
        story = {"headline": "Grid deal signed", "tldr": "A deal.", "sources": [{"url": "https://example.org/a"}]}

        def built_date(tool: str, args: dict[str, Any], tz: str) -> str:
            out = server._dispatch_tool(tool, {**args, "timezone": tz, "date": "2026-12-28T01:50:00Z"})
            return out["bundle"]["editions"][0]["date_iso"]

        for tool, args in (
            ("broadsheet_build", {"stories": [story]}),
            ("broadsheet_build", {"markdown": "## 1. Grid deal signed\n\nA deal."}),
            ("broadsheet_ingest_markdown", {"markdown": "## 1. Grid deal signed\n\nA deal."}),
        ):
            with self.subTest(tool=tool, given=list(args)):
                self.assertEqual(built_date(tool, args, la), "2026-12-27")
                self.assertEqual(built_date(tool, args, "UTC"), "2026-12-28")

    def test_all_three_standalone_modes_offline_have_zero_external_resources(self) -> None:
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        bundle = ingest_markdown(md, issue_number=7, timestamp_iso="2026-12-22")
        for theme in list_themes():
            tid = theme["id"]
            html_offline = render_bundle(bundle, theme_name=tid, target="browser", offline=True)
            self.assertEqual(
                scan_external_resource_urls(html_offline),
                [],
                f"Theme {tid} leaked external resource URLs in offline mode",
            )
            self.assertNotIn("tailwindcss.min.js", html_offline)
            self.assertNotIn("fonts.googleapis.com", html_offline)
            self.assertIn('data-broadsheet-offline-css="true"', html_offline)

    def test_rss_adapter_deduplication_punctuation_and_timezone(self) -> None:
        xml_feed = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
          <title>Python Insider</title>
          <item>
            <title>Python 3.16.0 alpha 3 is now available</title>
            <link>https://blog.python.org/2026/12/python-316-alpha3.html</link>
            <pubDate>Tue, 22 Dec 2026 12:00:00 GMT</pubDate>
            <description>Try Python 3.16.0 alpha 3, featuring the new ?? operator for supplying a fallback when a value is None.</description>
          </item>
          <item>
            <title>Stable ABI for Free-Threaded Builds</title>
            <link>https://blog.python.org/2026/12/stable-abi.html</link>
            <pubDate>Tue, 22 Dec 2026 11:00:00 GMT</pubDate>
            <description>Stable ABI for Free-Threaded Builds</description>
          </item>
          <item>
            <title>JIT Compiler Deep Dive</title>
            <link>https://blog.python.org/2026/12/jit-deep-dive.html</link>
            <pubDate>Tue, 22 Dec 2026 10:00:00 GMT</pubDate>
            <description>The copy-and-patch JIT now ships enabled by default on Linux x86_64 builds.</description>
            <content:encoded><![CDATA[The copy-and-patch JIT now ships enabled by default on Linux x86_64 builds. Additional <code>micro-op</code>, <code>tier-2</code>, and specialization passes eliminate boxing overhead across tight numeric loops while reducing interpreter dispatch stalls.]]></content:encoded>
          </item>
        </channel></rss>
        """
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "python.xml"
            fp.write_text(xml_feed, encoding="utf-8")
            bundle = ingest_rss([str(fp)], max_stories=5, timezone="America/Los_Angeles")
            with self.assertRaises(ValueError):
                ingest_rss([str(fp)], max_stories=5, timezone="Mars/Olympus_Mons")

        self.assertEqual(validate_bundle(bundle), [])
        ed = bundle["editions"][0]
        self.assertEqual(ed["intro_html"], "")
        self.assertEqual(ed["feed_count"], 1)
        self.assertEqual(ed["timezone"], "America/Los_Angeles")
        self.assertRegex(ed["timestamp"], r"-0[78]:00$")

        s1, s2, s3 = ed["stories"]
        self.assertIn("new ?? operator", s1["tldr_html"])
        self.assertEqual(s1["details_html"], "")
        self.assertEqual(s2["tldr_html"], "")
        self.assertEqual(s2["details_html"], "")
        self.assertIn("copy-and-patch JIT", s3["tldr_html"])
        self.assertIn("micro-op, tier-2,", s3["details_html"])
        self.assertNotIn("copy-and-patch JIT", s3["details_html"])


@unittest.skipUnless(_has_playwright(), "Playwright not installed; skipping headless browser widget tests")
class TestWidgetAndOfflineStandaloneHeadlessBrowser(unittest.TestCase):
    """Real Chromium DOM, geometry, interaction, 3-mode, offline-network-blocked, and XSS tests."""

    @classmethod
    def setUpClass(cls) -> None:
        from playwright.sync_api import sync_playwright

        cls._pw = sync_playwright().start()
        exe = _find_chromium_executable()
        launch_kwargs: dict[str, Any] = {"headless": True, "args": ["--no-sandbox"]}
        if exe:
            launch_kwargs["executable_path"] = exe
        cls._browser = cls._pw.chromium.launch(**launch_kwargs)
        cls._tmp = tempfile.TemporaryDirectory()
        widget = Path(cls._tmp.name) / "magazine.html"
        widget.write_text(_widget_html(), encoding="utf-8")
        cls._widget_uri = widget.as_uri()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._browser.close()
        finally:
            cls._pw.stop()
            cls._tmp.cleanup()

    def _open_widget(
        self,
        payload: dict[str, Any],
        *,
        width: int = 700,
        height: int = 860,
        bridge: str = "openai",
    ):
        page = self._browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

        if bridge == "openai":
            page.add_init_script(f"window.openai = {{ toolOutput: {json.dumps(payload)}, theme: 'light' }};")
            page.goto(self._widget_uri, wait_until="load")
        elif bridge == "mcp-jsonrpc":
            page.goto(self._widget_uri, wait_until="load")
            page.evaluate(
                """(p) => {
                    window.postMessage({
                        jsonrpc: "2.0",
                        method: "ui/notifications/tool-result",
                        params: p
                    }, "*");
                }""",
                payload,
            )
        else:
            page.goto(self._widget_uri, wait_until="load")
            page.evaluate("(p) => window.postMessage({ type: 'broadsheet:preview', payload: p }, '*')", payload)

        page.wait_for_timeout(80)
        return page, errors

    def _set_mode(self, page, theme_id: str) -> None:
        """Switch the reading mode the way ChatGPT does after the reader asks for another one."""
        page.evaluate(
            """(theme) => {
                window.openai.toolOutput = { structuredContent: { theme } };
                window.dispatchEvent(new Event("openai:set_globals"));
            }""",
            theme_id,
        )
        page.wait_for_timeout(35)

    def _rich_bundle(self) -> dict[str, Any]:
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        return ingest_markdown(md, issue_number=7, timestamp_iso="2026-12-22")

    def _thin_rss_bundle(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "publication": "The Python Dispatch",
            "subtitle": "Three stories from the Python community",
            "reader_lens": "Staff Engineer Lens",
            "source_kind": "rss",
            "editions": [
                {
                    "issue_number": 1,
                    "date_iso": "2026-12-22",
                    "date_display": "TUESDAY, DECEMBER 22, 2026",
                    "date_short": "Dec 22, 2026",
                    "intro_html": "",
                    "feed_count": 1,
                    "story_count": 3,
                    "total_read_minutes": 3,
                    "stories": [
                        {
                            "number": 1,
                            "headline": "Python 3.16.0 alpha 3 is now available",
                            "rubric": "TECHNOLOGY & AI",
                            "motif": "orbit",
                            "tldr_html": "Try Python 3.16.0 alpha 3, featuring the new ?? operator for supplying a fallback when a value is None.",
                            "why_html": "",
                            "details_html": "<p>Try Python 3.16.0 alpha 3, featuring the new ?? operator for supplying a fallback when a value is None.</p>",
                            "stats": [],
                            "key_figures": [],
                            "pull_quote": "",
                            "read_minutes": 1,
                            "links": [
                                {
                                    "index": 1,
                                    "label": "Python 3.16.0 alpha 3 is now available",
                                    "url": "https://blog.python.org/2026/12/alpha3.html",
                                    "domain": "blog.python.org",
                                }
                            ],
                        },
                        {
                            "number": 2,
                            "headline": "Stable ABI for Free-Threaded Builds",
                            "rubric": "THE DISPATCH",
                            "motif": "compass",
                            "tldr_html": "Stable ABI for Free-Threaded Builds",
                            "why_html": "",
                            "details_html": "<p>Stable ABI for Free-Threaded Builds</p>",
                            "stats": [],
                            "key_figures": [],
                            "pull_quote": "",
                            "read_minutes": 1,
                            "links": [
                                {
                                    "index": 1,
                                    "label": "Stable ABI for Free-Threaded Builds",
                                    "url": "https://blog.python.org/2026/12/stable-abi.html",
                                    "domain": "blog.python.org",
                                }
                            ],
                        },
                        {
                            "number": 3,
                            "headline": "Copy-and-Patch JIT Specialization Deep Dive",
                            "rubric": "ENGINEERING & CRAFT",
                            "motif": "lattice",
                            "tldr_html": "The copy-and-patch JIT ships enabled by default on Linux x86_64 builds.",
                            "why_html": "",
                            "details_html": "<p>Micro-op specialization eliminates boxing overhead across hot numeric loops.</p>",
                            "stats": [],
                            "key_figures": [],
                            "pull_quote": "",
                            "read_minutes": 2,
                            "links": [
                                {
                                    "index": 1,
                                    "label": "Copy-and-Patch JIT Specialization Deep Dive",
                                    "url": "https://blog.python.org/2026/12/jit.html",
                                    "domain": "blog.python.org",
                                }
                            ],
                        },
                    ],
                }
            ],
        }

    def test_v2_single_column_thin_rss_no_right_rail_and_theme_sync(self) -> None:
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "brief", "bundle": self._thin_rss_bundle()}},
            width=700,
            bridge="openai",
        )
        try:
            self.assertEqual(errors, [])
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "brief")
            self.assertEqual(page.locator("h1").inner_text().strip().upper(), "THE PYTHON DISPATCH")

            # Story 1: single RSS source pill shows clean domain without repeating headline; no duplicate details
            s1 = page.locator("#story-1")
            self.assertEqual(s1.locator("[data-toggle]").count(), 0)
            self.assertEqual(s1.locator(".source-line a").count(), 1)
            self.assertIn("blog.python.org", s1.locator(".source-line a").inner_text())
            self.assertEqual(s1.inner_text().count("Python 3.16.0 alpha 3 is now available"), 1)

            # Story 2: feed-only stub shows explicit honest fallback and single compact domain pill
            s2 = page.locator("#story-2")
            self.assertIn("only the headline", s2.locator(".lead").inner_text())
            self.assertEqual(s2.inner_text().count("Stable ABI for Free-Threaded Builds"), 1)
            self.assertIn("blog.python.org", s2.locator(".source-line a").inner_text())

            # Story 3: collapsed by default for fast in-chat scanning; tapping Go deeper expands & collapses cleanly
            s3 = page.locator("#story-3")
            toggle = s3.locator("[data-toggle]")
            self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
            self.assertEqual(s3.locator(".unpacked").count(), 0)
            toggle.click()
            self.assertEqual(s3.locator("[data-toggle]").get_attribute("aria-expanded"), "true")
            self.assertEqual(s3.locator(".unpacked").count(), 1)
            s3.locator("[data-toggle]").click()
            self.assertEqual(s3.locator(".unpacked").count(), 0)

            # Live mode sync via openai:set_globals updates mode immediately
            page.evaluate(
                """() => {
                    window.openai.toolOutput = { structuredContent: { theme: "in-depth" } };
                    window.dispatchEvent(new Event("openai:set_globals"));
                }"""
            )
            page.wait_for_timeout(40)
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "in-depth")
        finally:
            page.close()

    def test_v2_rich_editorial_inline_stats_pills_citations_and_no_ephemeral_save(self) -> None:
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "editorial", "bundle": self._rich_bundle()}},
            width=700,
            bridge="mcp-jsonrpc",
        )
        try:
            self.assertEqual(errors, [])

            s1 = page.locator("#story-1")
            # Numbers and the quote wait for Keep reading
            self.assertEqual(s1.locator(".num-item, .pullquote").count(), 0)
            self.assertEqual(s1.locator(".source-line a").count(), 2)

            # Hosted v1 viewer omits non-persistent Save and Saved filter controls (#46)
            self.assertEqual(page.locator("[data-save]").count(), 0)
            self.assertEqual(page.locator(".save-btn").count(), 0)

            # Expand Story 1 details and click inline citation superscript -> highlights source pill
            s1.locator("[data-toggle]").click()
            self.assertEqual(s1.locator(".num-item").count(), 3)
            self.assertEqual(s1.locator(".pullquote").count(), 1)
            self.assertGreater(s1.locator(".bs-cite").count(), 0)
            s1.locator(".bs-cite").first.click()
            self.assertGreaterEqual(s1.locator(".source-line a.is-highlighted").count(), 1)
        finally:
            page.close()

    def test_v2_account_linked_persistent_save_button_calls_host_tool(self) -> None:
        page, errors = self._open_widget(
            {
                "structuredContent": {
                    "theme": "editorial",
                    "account_linked": True,
                    "bundle": self._rich_bundle(),
                }
            },
            width=700,
            bridge="openai",
        )
        try:
            self.assertEqual(errors, [])
            s1 = page.locator("#story-1")
            save_btn = s1.locator(".save-btn")
            self.assertEqual(save_btn.count(), 1)
            self.assertEqual(save_btn.get_attribute("aria-pressed"), "false")

            page.evaluate(
                """() => {
                    window.__savedCalls = [];
                    window.openai = window.openai || {};
                    window.openai.callTool = (name, args) => {
                        window.__savedCalls.push({ name, args });
                        return Promise.resolve({ ok: true });
                    };
                }"""
            )
            save_btn.click()
            page.wait_for_function("() => window.__savedCalls && window.__savedCalls.length === 1")
            calls = page.evaluate("() => window.__savedCalls")
            self.assertEqual(calls[0]["name"], "broadsheet_save_dispatch")
            self.assertTrue(bool(calls[0]["args"]["story"]["headline"]))
            self.assertEqual(s1.locator(".save-btn").get_attribute("aria-pressed"), "true")
            self.assertIn("SAVED", s1.locator(".save-btn").inner_text().upper())

            # Pressing it again removes the story from the account.
            s1.locator(".save-btn").click()
            page.wait_for_function("() => window.__savedCalls.length === 2")
            removal = page.evaluate("() => window.__savedCalls[1]")
            self.assertEqual(removal["name"], "broadsheet_remove_saved")
            self.assertEqual(
                removal["args"], {"headline": calls[0]["args"]["story"]["headline"], "issue_date": "2026-12-22"}
            )
            self.assertEqual(s1.locator(".save-btn").get_attribute("aria-pressed"), "false")

            # A refused save must not look like it worked.
            page.evaluate("() => { window.openai.callTool = () => Promise.resolve({ isError: true }); }")
            s2 = page.locator("#story-2")
            s2.locator(".save-btn").click()
            s2.locator(".status-note").wait_for()
            self.assertEqual(s2.locator(".save-btn").get_attribute("aria-pressed"), "false")
        finally:
            page.close()

    def _notify(self, page, method: str, params: dict[str, Any]) -> None:
        page.evaluate(
            "([method, params]) => window.postMessage({ jsonrpc: '2.0', method, params }, '*')",
            [f"ui/notifications/{method}", params],
        )
        page.wait_for_timeout(40)

    def _draft_stories(self) -> list[dict[str, Any]]:
        return [
            {
                "headline": f"Draft headline {n}",
                "tldr": f"Summary {n} with **bold** and <img src=x onerror=alert(1)>.",
                "why_it_matters": f"Reason {n}.",
                "more_details": f"Extra reporting {n}.",
                "evidence": [f"PRIVATE QUOTE {n}"],
                "sources": [{"label": f"Source {n}", "url": f"https://example.com/story-{n}?utm_source=mail"}],
            }
            for n in (1, 2, 3)
        ]

    def test_stories_show_while_the_issue_is_still_being_written(self) -> None:
        page, errors = self._open_widget({}, bridge="mcp-jsonrpc")
        try:
            drafts = self._draft_stories()
            # The last story may be cut off, so it waits until the next one starts.
            self._notify(page, "tool-input-partial", {"arguments": {"stories": [{"headline": "Draft head"}]}})
            self.assertEqual(page.locator("article.story").count(), 0)
            self._notify(page, "tool-input-partial", {"arguments": {"stories": [drafts[0], {"headline": "Dra"}]}})
            self.assertEqual(page.locator("article.story").count(), 1)
            self.assertIn("Writing more stories", page.locator("#draftStatus").inner_text())
            self.assertEqual(page.locator("#story-1 strong").inner_text(), "bold")
            self.assertEqual(page.locator("#appRoot img").count(), 0)

            page.locator("#story-1 [data-toggle]").click()
            self._notify(page, "tool-input-partial", {"arguments": {"stories": [*drafts[:2], {"headline": "Dra"}]}})
            self.assertEqual(page.locator("article.story").count(), 2)
            self.assertIn("Extra reporting 1", page.locator("#story-1").inner_text())
            self._notify(page, "tool-input", {"arguments": {"stories": drafts}})
            self.assertEqual(page.locator("article.story").count(), 3)
            self.assertIn("Finishing your issue", page.locator("#draftStatus").inner_text())
            self.assertEqual(page.locator("[data-save], [data-read], [data-deeper-fetch]").count(), 0)
            self.assertNotIn("PRIVATE QUOTE", page.content())

            # The checked issue moves the opened story to second place. It stays open there.
            final = ingest_stories([
                {"headline": "Checked B", "tldr": "B.", "more_details": "Final reporting B.",
                 "sources": [{"label": "B", "url": "https://example.com/story-2"}]},
                {"headline": "Checked A", "tldr": "A.", "more_details": "Final reporting A.",
                 "sources": [{"label": "A", "url": "https://example.com/story-1"}]},
            ])
            self._notify(page, "tool-result", {"structuredContent": {"account_linked": True, "bundle": final}})
            self.assertEqual(page.locator("#draftStatus").count(), 0)
            self.assertIn("Final reporting A", page.locator("#story-2").inner_text())
            self.assertNotIn("Final reporting B", page.locator("#story-1").inner_text())
            self.assertEqual(page.locator("[data-save]").count(), 2)

            # Late input must not replace the checked issue.
            self._notify(page, "tool-input", {"arguments": {"stories": drafts}})
            self.assertEqual(page.locator("article.story").count(), 2)
            self.assertEqual(errors, [])
        finally:
            page.close()

    def test_an_unfinished_issue_never_leaves_a_loading_message(self) -> None:
        drafts = {"arguments": {"stories": self._draft_stories()}}
        error = {"isError": True, "content": [{"type": "text", "text": "{}"}]}
        quiet = {"structuredContent": {"issue_id": "", "theme": "editorial", "message": "Little has changed."}}
        cases = [
            ("tool-result", error, "wasn't finished"),
            ("tool-cancelled", {"reason": "user"}, "wasn't finished"),
            ("tool-result", quiet, "Little has changed."),
        ]
        for method, params, expected in cases:
            for drafted in (True, False):
                with self.subTest(method=method, expected=expected, drafted=drafted):
                    page, errors = self._open_widget({}, bridge="mcp-jsonrpc")
                    try:
                        if drafted:
                            self._notify(page, "tool-input", drafts)
                        self._notify(page, method, params)
                        text = page.locator("#appRoot").inner_text()
                        self.assertIn(expected, text)
                        self.assertNotIn("Finishing", text)
                        self.assertNotIn("Preparing", text)
                        self.assertEqual(errors, [])
                    finally:
                        page.close()

    def test_chatgpt_tool_input_shows_the_draft_before_the_result(self) -> None:
        page = self._browser.new_page()
        try:
            page.add_init_script(f"window.openai = {{ toolInput: {json.dumps({'stories': self._draft_stories()})} }};")
            page.goto(self._widget_uri, wait_until="load")
            self.assertEqual(page.locator("article.story").count(), 3)
            page.evaluate(
                """(out) => { window.openai.toolOutput = out; window.dispatchEvent(new Event("openai:set_globals")); }""",
                {"theme": "editorial", "bundle": self._rich_bundle()},
            )
            self.assertEqual(page.locator("#draftStatus").count(), 0)
            self.assertNotIn("Draft headline", page.locator("#appRoot").inner_text())
        finally:
            page.close()

    def test_chatgpt_updates_keep_what_the_reader_opened(self) -> None:
        payload = {"theme": "editorial", "account_linked": True, "bundle": self._rich_bundle()}
        page, errors = self._open_widget(payload)
        try:
            page.evaluate("window.openai.callTool = async () => ({ isError: false })")
            page.locator("#story-1 [data-toggle]").click()
            page.locator("#story-1 [data-save]").click()
            page.wait_for_function("document.querySelector('#story-1 [data-save]').textContent === 'Saved'")
            # ChatGPT sends the same result again when the size changes, and also through the MCP Apps bridge.
            page.evaluate(
                """(p) => {
                    window.openai.toolOutput = JSON.parse(JSON.stringify(p));
                    window.dispatchEvent(new Event("openai:set_globals"));
                    window.postMessage({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params: { structuredContent: p } }, "*");
                }""",
                payload,
            )
            page.wait_for_timeout(80)
            self.assertEqual(page.locator("#story-1 .unpacked").count(), 1)
            self.assertEqual(page.locator("#story-1 [data-save]").inner_text(), "Saved")
            self.assertEqual(errors, [])
        finally:
            page.close()

    def test_chatgpt_theme_applies_before_any_update(self) -> None:
        page = self._browser.new_page(color_scheme="light")
        try:
            page.add_init_script("window.openai = { theme: 'dark' };")
            page.goto(self._widget_uri, wait_until="load")
            self.assertEqual(page.evaluate("document.body.dataset.theme"), "dark")
        finally:
            page.close()

    def test_chatgpt_opens_sources_and_other_apps_follow_the_link(self) -> None:
        payload = {"structuredContent": {"bundle": self._rich_bundle()}}
        for bridge in ("openai", "preview"):
            with self.subTest(bridge=bridge):
                page, _ = self._open_widget(payload, bridge=bridge)
                try:
                    out = page.evaluate(
                        """() => {
                            const opened = [];
                            if (window.openai) window.openai.openExternal = link => opened.push(link);
                            const link = document.querySelector(".source-line a");
                            const event = new MouseEvent("click", { bubbles: true, cancelable: true });
                            window.addEventListener("click", e => { event.wasPrevented = e.defaultPrevented; e.preventDefault(); });
                            link.dispatchEvent(event);
                            return { opened, prevented: event.wasPrevented, href: link.href };
                        }"""
                    )
                finally:
                    page.close()
                expected = [{"href": out["href"], "redirectUrl": False}] if bridge == "openai" else []
                self.assertEqual(out["opened"], expected)
                self.assertEqual(out["prevented"], bridge == "openai")

    def test_full_screen_chat_box_does_not_cover_the_end_of_the_issue(self) -> None:
        page, _ = self._open_widget({"structuredContent": {"bundle": self._rich_bundle()}}, bridge="mcp-jsonrpc")
        try:
            send = """(params) => window.postMessage({ jsonrpc: "2.0", method: "ui/notifications/host-context-changed", params }, "*")"""
            gap = """() => {
                const page = document.querySelector(".reading-column").getBoundingClientRect();
                return Math.round(page.bottom - document.querySelector(".issue-end").getBoundingClientRect().bottom);
            }"""
            self.assertEqual(page.evaluate(gap), 32)
            page.evaluate(send, {"openai/occludingRects": [{"x": 120, "y": 760, "width": 460, "height": 80}]})
            page.wait_for_timeout(40)
            self.assertEqual(page.evaluate(gap), 132)
            page.evaluate(send, {"openai/occludingRects": []})
            page.wait_for_timeout(40)
            self.assertEqual(page.evaluate(gap), 32)
        finally:
            page.close()

    def test_chatgpt_failed_build_ends_the_draft(self) -> None:
        text = json.dumps({"error": "Bad input", "error_type": "ValueError"})
        for output in ({"isError": True, "content": [{"type": "text", "text": text}]}, json.loads(text)):
            with self.subTest(output=output):
                page = self._browser.new_page()
                try:
                    page.add_init_script(f"window.openai = {{ toolInput: {json.dumps({'stories': self._draft_stories()})} }};")
                    page.goto(self._widget_uri, wait_until="load")
                    self.assertIn("Finishing", page.locator("#draftStatus").inner_text())
                    page.evaluate(
                        '(out) => { window.openai.toolOutput = out; window.dispatchEvent(new Event("openai:set_globals")); }',
                        output,
                    )
                    self.assertIn("wasn't finished", page.locator("#draftStatus").inner_text())
                    self.assertEqual(page.locator("article.story").count(), 3)
                finally:
                    page.close()

    def test_v2_mark_read_collapses_the_story_and_can_be_undone(self) -> None:
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "editorial", "account_linked": True, "bundle": self._rich_bundle()}},
            width=375,
            bridge="openai",
        )
        try:
            page.evaluate(
                """() => {
                    window.__calls = [];
                    window.openai.callTool = (name, args) => {
                        window.__calls.push({ name, args });
                        return window.__fail ? Promise.reject(new Error("down")) : Promise.resolve({});
                    };
                }"""
            )
            s1 = page.locator("#story-1")
            s1.locator("[data-read]").click()
            self.assertIn("Marked read", s1.inner_text())
            self.assertEqual(s1.locator(".source-line a").count(), 0)
            s1.locator("[data-read]").click()
            self.assertGreater(s1.locator(".source-line a").count(), 0)
            calls = page.evaluate("() => window.__calls")
            self.assertEqual([c["name"] for c in calls], ["broadsheet_mark_read"] * 2)
            self.assertEqual([c["args"]["read"] for c in calls], [True, False])
            self.assertTrue(calls[0]["args"]["stories"][0]["links"][0]["url"].startswith("https://"))

            # A failed save must not look like it worked.
            page.evaluate("() => { window.__fail = true; }")
            s1.locator("[data-read]").click()
            page.wait_for_selector("#story-1 .status-note")
            self.assertNotIn("Marked read", s1.inner_text())
            self.assertEqual(errors, [])
        finally:
            page.close()

    def test_issue_ends_with_the_period_and_what_was_skipped(self) -> None:
        def widget(since: str) -> tuple[str, str, int]:
            bundle = self._rich_bundle()
            bundle["editions"][0].update(
                since=since,
                intro_html="Welcome back.",
                skipped=[
                    {"title": "Grid deal <again>", "reason": "repeat"},
                    {"title": "Grid deal, third time", "reason": "repeat"},
                    {"title": "Half-price annual plan", "reason": "promotion"},
                ],
            )
            page, errors = self._open_widget({"structuredContent": {"theme": "editorial", "bundle": bundle}}, width=375)
            try:
                end = page.locator(".issue-end")
                if since:
                    self.assertIn("Skipped 2 repeats and 1 promotion.", end.inner_text())
                    self.assertNotIn("Half-price", end.inner_text())
                    end.locator("[data-skipped-toggle]").click()
                    self.assertIn("Grid deal <again>", page.locator(".issue-end").inner_text())
                # Nothing to mark without an account.
                self.assertEqual(page.locator("[data-read-all]").count(), 0)
                self.assertEqual(errors, [])
                return (
                    page.locator("#pubDateline").inner_text(),
                    page.locator(".issue-end h2").inner_text(),
                    page.get_by_text("Welcome back.").count(),
                )
            finally:
                page.close()

        bundle = self._rich_bundle()
        bundle["editions"][0]["stories"][0]["correction"] = "It is <4 billion."
        page, errors = self._open_widget({"structuredContent": {"theme": "editorial", "bundle": bundle}}, width=375)
        try:
            self.assertEqual(page.locator(".correction").all_inner_texts(), ["Corrected: It is <4 billion."])
            self.assertEqual(errors, [])
        finally:
            page.close()

        # The sample issue is dated Tuesday, December 22.
        self.assertEqual(
            widget("2026-12-18T18:00:00Z"),
            ("Since Friday, Dec 18", "That\u2019s everything since Friday.", 0),
        )
        self.assertEqual(
            widget("2026-12-01T18:00:00Z"),
            ("Since Dec 1, 2026", "That\u2019s everything since Dec 1.", 1),
        )
        dateline, heading, intro = widget("")
        self.assertIn("22", dateline)
        self.assertEqual((heading, intro), ("That\u2019s the end of this issue.", 0))

    def test_mark_all_read_marks_every_story_and_can_be_undone(self) -> None:
        bundle = self._rich_bundle()
        first = bundle["editions"][0]["stories"][0]
        bundle["editions"][0]["stories"] = [
            {**first, "number": n, "headline": f"Story {n}", "links": [{"label": "A", "url": f"https://example.org/{n}"}]}
            for n in range(1, 46)
        ]
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "editorial", "account_linked": True, "bundle": bundle}}, width=375
        )
        try:
            page.evaluate(
                """() => {
                    window.__calls = [];
                    window.openai.callTool = (name, args) => {
                        window.__calls.push(args);
                        return window.__fail ? Promise.reject(new Error("down")) : Promise.resolve({});
                    };
                }"""
            )
            page.locator("#story-1 [data-read]").click()
            page.get_by_role("button", name="Mark all read").click()
            self.assertIn("All stories are marked read.", page.locator(".issue-end").inner_text())
            sizes = page.evaluate("() => window.__calls.map(c => [c.stories.length, c.read])")
            self.assertEqual(sizes, [[1, True], [40, True], [4, True]])

            # Undo keeps the story that was marked on its own.
            page.get_by_role("button", name="Undo", exact=True).last.click()
            self.assertIn("Marked read", page.locator("#story-1").inner_text())
            self.assertNotIn("Marked read", page.locator("#story-2").inner_text())

            page.evaluate("() => { window.__fail = true; }")
            page.get_by_role("button", name="Mark all read").click()
            page.wait_for_selector(".issue-end .status-note")
            self.assertEqual(page.get_by_role("button", name="Mark all read").count(), 1)

            # A failed undo can be tried again.
            page.evaluate("() => { window.__fail = false; }")
            page.get_by_role("button", name="Mark all read").click()
            page.evaluate("() => { window.__fail = true; }")
            page.locator(".issue-end [data-read-all]").click()
            page.wait_for_selector(".issue-end .status-note")
            self.assertIn("All stories are marked read.", page.locator(".issue-end").inner_text())
            page.evaluate("() => { window.__fail = false; }")
            page.locator(".issue-end [data-read-all]").click()
            self.assertNotIn("Marked read", page.locator("#story-2").inner_text())

            # One story left still counts as marking all.
            for n in range(2, 45):
                page.locator(f"#story-{n} [data-read]").click()
            page.get_by_role("button", name="Mark all read").click()
            page.locator(".issue-end [data-read-all]").click()
            self.assertIn("Marked read", page.locator("#story-44").inner_text())
            self.assertNotIn("Marked read", page.locator("#story-45").inner_text())
            self.assertEqual(errors, [])
        finally:
            page.close()

    def test_v2_all_three_modes_across_mobile_split_and_fullscreen_viewports(self) -> None:
        bundle = self._rich_bundle()
        modes = ["brief", "editorial", "in-depth"]

        for width in (320, 375, 700, 1100):
            page, errors = self._open_widget(
                {"structuredContent": {"theme": "editorial", "account_linked": True, "bundle": bundle}},
                width=width,
                height=850,
                bridge="openai",
            )
            try:
                for mode in modes:
                    self._set_mode(page, mode)
                    self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), mode)
                    # Every mode has the same layout. In-Depth starts with the stories open.
                    opened = page.locator("article.story > .unpacked").count()
                    self.assertEqual(opened, 3 if mode == "in-depth" else 0, mode)
                    self.assertIn("Why it matters:", page.locator("#story-1").inner_text())
                    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    self.assertLessEqual(overflow, 1, f"Horizontal overflow {overflow}px in mode={mode} width={width}")

                # Light and dark follow the app. The reader picks only the text size.
                shown = "document.body.getAttribute('data-theme')"
                host = """(theme) => { window.openai.theme = theme; window.dispatchEvent(new Event("openai:set_globals")); }"""
                for theme in ("dark", "light"):
                    page.evaluate(host, theme)
                    self.assertEqual(page.evaluate(shown), theme)
                page.locator("#aaToggleBtn").click()
                page.locator('[data-size-pick="lg"]').click()
                self.assertEqual(page.evaluate("document.body.dataset.size"), "lg")
                page.keyboard.press("Escape")
                self.assertFalse(page.locator("#aaPopover").is_visible())
                self.assertEqual(errors, [])
            finally:
                page.close()

    def test_chat_reader_keyboard_focus_follows_the_opened_story(self) -> None:
        page, errors = self._open_widget({"structuredContent": {"bundle": self._rich_bundle()}})
        try:
            focused = "document.activeElement.closest('article.story')?.id + ':' + document.activeElement.className"
            page.locator("#story-2 [data-toggle]").focus()
            page.keyboard.press("Enter")
            self.assertEqual(page.evaluate(focused), "story-2:unpacked")
            page.locator("#story-2 [data-toggle]").focus()
            page.keyboard.press("Enter")
            self.assertEqual(page.evaluate(focused), "story-2:unpack-btn")
            self.assertEqual(errors, [])
        finally:
            page.close()

    def test_v2_hostile_xss_unbroken_urls_unicode_and_empty_inputs(self) -> None:
        long_token = "https://very-long-sub.example.org/" + ("segment/" * 18) + "a" * 60
        hostile_bundle = {
            "schema_version": "1.0",
            "publication": 'Evil <script>window.__xss="pub"</script> Digest 📰',
            "subtitle": '<img src=x onerror="window.__xss=1">日本語 & العربية',
            "reader_lens": "Security <svg onload='window.__xss=2'>",
            "editions": [
                {
                    "issue_number": 99,
                    "date_iso": "2026-12-22",
                    "date_display": "TUESDAY, DECEMBER 22, 2026",
                    "date_short": "Dec 22, 2026",
                    "intro_html": '<p>Intro <script>window.__xss="intro"</script><a href="javascript:alert(1)">bad</a></p>',
                    "housekeeping_html": '<iframe src="https://evil.example"></iframe>Safe note.',
                    "total_read_minutes": 4,
                    "stories": [
                        {
                            "number": 1,
                            "headline": f"Unbroken_{'X' * 90} <script>window.__xss=3</script>",
                            "rubric": "SECURITY & TRUST",
                            "motif": "shield",
                            "tldr_html": '<p>Safe summary with <img src=x onerror="window.__xss=4"><a href="javascript:alert(1)">bad-link</a> and <a href="https://example.org/ok">good-link</a>.</p>',
                            "why_html": '<p onclick="window.__xss=5">Inspect untrusted HTML strictly.</p>',
                            "details_html": f'<p>Long URL stress test: <a href="{long_token}">{long_token}</a></p><style>body{{display:none}}</style>',
                            "stats": [{"value": "0", "label": "XSS EXECUTIONS ALLOWED"}],
                            "pull_quote": "Never trust HTML from feeds.",
                            "read_minutes": 2,
                            "links": [
                                {"index": 1, "label": "Blocked JS link", "url": "javascript:alert(1)", "domain": "evil.test"},
                                {"index": 2, "label": long_token, "url": long_token, "domain": "a" * 70 + ".example.org"},
                            ],
                        }
                    ],
                }
            ],
        }

        for width in (375, 700):
            page, errors = self._open_widget(
                {"structuredContent": {"theme": "editorial", "bundle": hostile_bundle}},
                width=width,
                height=800,
                bridge="openai",
            )
            try:
                self.assertEqual(errors, [])
                self.assertIsNone(page.evaluate("window.__xss ?? null"))
                self.assertEqual(page.locator("#appRoot script, #appRoot iframe, #appRoot img, #appRoot style").count(), 0)
                self.assertEqual(page.locator('#appRoot a[href^="javascript:"]').count(), 0)
                self.assertEqual(page.locator(".source-line a").count(), 1)
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                self.assertLessEqual(overflow, 1, f"Overflow {overflow}px on hostile input at width={width}")
            finally:
                page.close()

        empty_bundle = {
            "schema_version": "1.0",
            "publication": "Empty Dispatch",
            "subtitle": "",
            "editions": [{"issue_number": 1, "date_iso": "2026-12-22", "date_display": "TODAY", "date_short": "Today", "stories": []}],
        }
        page, errors = self._open_widget({"structuredContent": {"bundle": empty_bundle}}, bridge="openai")
        try:
            self.assertEqual(errors, [])
            self.assertIn("No stories in this issue", page.locator(".empty-state").inner_text())
        finally:
            page.close()

    def test_all_three_standalone_modes_work_100_percent_offline(self) -> None:
        """Render ALL 3 standalone modes with offline=True and verify ZERO network requests in Chromium."""
        rich = self._rich_bundle()
        themes = list_themes()
        self.assertEqual({t["id"] for t in themes}, {"brief", "editorial", "in-depth"})

        with tempfile.TemporaryDirectory() as td:
            for theme in themes:
                tid = theme["id"]
                html_out = render_bundle(rich, theme_name=tid, target="browser", offline=True)
                p = Path(td) / f"{tid}.html"
                p.write_text(html_out, encoding="utf-8")

                page = self._browser.new_page(viewport={"width": 390, "height": 844})
                net_requests: list[str] = []
                errors: list[str] = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)

                def _block_http(route):
                    if route.request.url.startswith(("http://", "https://")):
                        net_requests.append(route.request.url)
                        route.abort()
                    else:
                        route.continue_()

                page.route("**/*", _block_http)
                try:
                    page.goto(p.resolve().as_uri(), wait_until="load")
                    page.wait_for_timeout(80)
                    self.assertEqual(net_requests, [], f"Mode {tid} attempted network requests offline: {net_requests}")
                    self.assertEqual(errors, [], f"Mode {tid} had JS errors offline: {errors}")
                    self.assertEqual(page.evaluate("getComputedStyle(document.body).margin"), "0px")
                    self.assertEqual(page.locator("main").evaluate("el => getComputedStyle(el).maxWidth"), "680px")
                finally:
                    page.close()

    def _followed_story_bundle(self, coverage: dict[str, int] | None) -> dict[str, Any]:
        """A story with an earlier update, one whose update only repeats it, and one with neither."""
        from core.sanitize import sanitize_bundle_for_render
        from core.schema import compact_bundle_for_render

        def story(headline: str, **extra: Any) -> dict[str, Any]:
            link = f"https://example.org/{headline.lower().replace(' ', '-')}"
            return {"headline": headline, "tldr": f"{headline} today.", "sources": [{"label": "Wire", "url": link}], **extra}

        bundle = ingest_stories(
            [
                story(
                    "Orrin widens its arm recall",
                    arc="Orrin recall",
                    arc_id="orrin-recall",
                    delta="Repairs now take <4 hours.",
                    differences=[
                        {"source": "Orrin", "claim": "3,100 arms, counting every unit shipped."},
                        {"source": "Dock Notes", "claim": "2,900 arms, counting only units in use for <1 year."},
                    ],
                ),
                story("Halden opens its model", arc="Halden", arc_id="halden", delta="Halden opens its model."),
                story("Port fees rise", delta="Fees rise four percent in March."),
            ],
            timestamp_iso="2026-12-22",
        )
        past = [{"date": "Dec 18", "event_date": "2026-12-18", "text": "Orrin recalled the arms."}]
        bundle["arcs"] = {
            arc_id: {"arc_id": arc_id, "title": arc_id, "milestones": past} for arc_id in ("orrin-recall", "halden")
        }
        bundle["editions"][0].update(since="2026-12-18T18:00:00Z", coverage=coverage)
        return sanitize_bundle_for_render(compact_bundle_for_render(bundle))

    def test_a_story_shows_what_is_new_and_where_sources_differ(self) -> None:
        for width in (375, 1100):
            for name, page in self._both_readers(self._followed_story_bundle(None), width):
                with self.subTest(reader=name, width=width):
                    # Only a story with an earlier update says what's new, and never by repeating itself.
                    self.assertEqual(page.locator(".whats-new").all_inner_texts(), ["New since Dec 18: Repairs now take <4 hours."])
                    first = page.locator("article.story").first
                    self.assertLess(
                        first.locator(".whats-new").bounding_box()["y"], first.locator(".lead").bounding_box()["y"]
                    )
                    self.assertEqual(
                        page.locator(".differences li").all_inner_texts(),
                        ["Orrin: 3,100 arms, counting every unit shipped.", "Dock Notes: 2,900 arms, counting only units in use for <1 year."],
                    )
                    self.assertEqual(page.locator(".differences").count(), 1)
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)

    def test_the_end_says_what_the_issue_was_made_from(self) -> None:
        cases = (
            (
                {"feeds": 99, "failed": 0, "articles": 297, "unchecked": 0},
                "That\u2019s everything since Friday.",
                "Made from 297 articles in 99 feeds.",
            ),
            (
                {"feeds": 99, "failed": 1, "articles": 400, "unchecked": 75},
                "That\u2019s the end of this issue.",
                "Made from 325 of 400 articles in 99 feeds. Ask in chat for the rest. 1 feed didn\u2019t open.",
            ),
            # As many articles as stories is nothing to report.
            ({"feeds": 2, "failed": 0, "articles": 3, "unchecked": 0}, "That\u2019s everything since Friday.", ""),
            (None, "That\u2019s everything since Friday.", ""),
        )
        for coverage, heading, line in cases:
            for name, page in self._both_readers(self._followed_story_bundle(coverage), 375):
                with self.subTest(reader=name, coverage=coverage):
                    self.assertEqual(page.locator(".issue-end h2").inner_text(), heading)
                    self.assertEqual(page.locator(".issue-end p").all_inner_texts(), [line] if line else [])

    def _both_readers(self, bundle: dict[str, Any], width: int):
        """Yield the chat reader and the offline reader showing `bundle`, and fail on any page error."""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "issue.html"
            path.write_text(render_bundle(bundle, target="browser", offline=True, auto_memory=False), encoding="utf-8")
            offline = self._browser.new_page(viewport={"width": width, "height": 800})
            offline_errors: list[str] = []
            offline.on("pageerror", lambda err: offline_errors.append(str(err)))
            offline.goto(path.resolve().as_uri(), wait_until="load")
            chat, chat_errors = self._open_widget({"structuredContent": {"bundle": bundle}}, width=width)
            try:
                yield "offline", offline
                yield "chat", chat
                self.assertEqual(offline_errors + chat_errors, [])
            finally:
                offline.close()
                chat.close()

    def test_top_of_the_page_shows_the_title_and_date_once(self) -> None:
        bundle = dict(self._rich_bundle(), reader_lens="Product Leader Lens")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "issue.html"
            path.write_text(render_bundle(bundle, target="browser", offline=True), encoding="utf-8")
            offline = self._browser.new_page(viewport={"width": 375, "height": 800})
            offline.goto(path.resolve().as_uri(), wait_until="load")
            chat, errors = self._open_widget({"structuredContent": {"bundle": bundle}}, width=375)
            try:
                for page in (offline, chat):
                    top = page.locator("#masthead").inner_text()
                    self.assertEqual(len(re.findall(r"\b\d{4}\b", top)), 1, top)
                    self.assertEqual(page.locator("h1").count(), 1)
                    self.assertNotIn("Product Leader", page.locator("body").inner_text())
                    # The text size is the only control above the stories.
                    self.assertEqual(page.locator("#masthead button:visible").all_inner_texts(), ["Aa"])
                    # Each story's next step has no preview text beside it.
                    self.assertEqual(page.locator("article.story .unpack-btn").first.inner_text(), "Keep reading")
                self.assertEqual(errors, [])
            finally:
                offline.close()
                chat.close()

    def test_try_onboarding_page_all_agents_steps_copy_and_mobile(self) -> None:
        """Verify docs/try/index.html works across all 7 agents, 4 steps, 3 ways, hash routes, and 375px mobile."""
        try_html = REPO_ROOT / "docs" / "try" / "index.html"
        self.assertTrue(try_html.is_file(), "docs/try/index.html must exist")
        url = try_html.resolve().as_uri()
        apps = ("claude", "chatgpt", "gemini", "muse", "antigravity", "claude-code", "codex")
        chat_apps = {"claude", "chatgpt", "gemini", "muse"}
        steps = ("setup", "first", "yours", "tell")
        ways = ("gmail", "links", "paste")

        for label, vp in (("desktop", {"width": 1280, "height": 900}), ("mobile375", {"width": 375, "height": 812})):
            page = self._browser.new_page(viewport=vp)
            errors: list[str] = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            try:
                page.goto(url, wait_until="domcontentloaded")
                self.assertTrue(page.locator("#guide").is_hidden(), f"{label}: guide should start hidden")
                self.assertFalse(
                    page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
                    f"{label}: horizontal overflow on initial view",
                )

                for app in apps:
                    page.locator(f"#pick-{app}").click()
                    self.assertTrue(page.locator("#guide").is_visible(), f"{label}/{app}")
                    is_chat = app in chat_apps
                    for step in steps:
                        page.locator(f"#step-{step}").click()
                        for s in steps:
                            self.assertEqual(
                                page.locator(f'[data-step="{s}"]').is_visible(),
                                s == step,
                                f"{label}/{app}/{step}: step {s} visibility mismatch",
                            )
                        self.assertFalse(
                            page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
                            f"{label}/{app}/{step}: horizontal overflow",
                        )
                        if is_chat and step == "setup":
                            address = page.locator("#muse-add" if app == "muse" else "#addr").inner_text()
                            self.assertIn(
                                "https://broadsheet-mcp.cloud.run/mcp/v2",
                                address.split(),
                                f"{label}/{app}/setup: must advertise /mcp/v2",
                            )
                        for btn in page.locator("[data-copy]:visible").all():
                            tid = btn.get_attribute("data-copy")
                            self.assertTrue(tid)
                            self.assertTrue(
                                page.locator(f"#{tid}").inner_text().strip(),
                                f"{label}/{app}/{step}: empty copy target #{tid}",
                            )
                        if step == "yours":
                            app_ways = ways
                            if app == "muse":
                                app_ways = ("links", "paste")
                                self.assertFalse(page.locator("#way-gmail").is_visible())
                                self.assertTrue(page.locator('[data-from="links"]').is_visible())
                                self.assertNotIn("Gmail", page.locator('[data-step="yours"]').inner_text())
                            for way in app_ways:
                                page.locator(f"#way-{way}").click()
                                for w in ways:
                                    self.assertEqual(
                                        page.locator(f'[data-from="{w}"]').is_visible(),
                                        w == way,
                                        f"{label}/{app}/yours/{way}: from={w} visibility mismatch",
                                    )
                                if way == "gmail":
                                    self.assertEqual(page.locator("#onboard-local").is_visible(), not is_chat)
                                    self.assertEqual(page.locator("#onboard-chat").is_visible(), is_chat)
                                    if app == "antigravity":
                                        self.assertTrue(page.locator("#auto-ag").is_visible())
                                    elif app == "claude-code":
                                        self.assertTrue(page.locator("#auto-cc").is_visible())
                                    elif app == "codex":
                                        self.assertTrue(page.locator("#auto-cx").is_visible())
                                self.assertFalse(
                                    page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
                                    f"{label}/{app}/yours/{way}: horizontal overflow",
                                )
                            if app != "muse":
                                page.locator("#way-gmail").click()

                for hash_frag, exp_app, exp_step in (
                    ("#antigravity-yours", "antigravity", "yours"),
                    ("#gemini", "gemini", "setup"),
                    ("#claude-code-first", "claude-code", "first"),
                    ("#codex-tell", "codex", "tell"),
                ):
                    page.goto(url + hash_frag, wait_until="domcontentloaded")
                    self.assertEqual(page.locator(f"#pick-{exp_app}").get_attribute("aria-pressed"), "true")
                    self.assertTrue(page.locator(f'[data-step="{exp_step}"]').is_visible())
                    self.assertLessEqual(
                        page.locator("#guide .main:visible").count(),
                        1,
                        f"{label}/{hash_frag}: at most one filled primary button per guide view",
                    )
                    self.assertNotIn("·", page.locator("#stepMeta").inner_text(), f"{label}: no middot in stepMeta")

                # URL-synced source-way state (?way=links#claude-yours)
                page.goto(url + "?way=links#claude-yours", wait_until="domcontentloaded")
                self.assertEqual(page.locator("#way-links").get_attribute("aria-pressed"), "true")
                self.assertTrue(page.locator('[data-from="links"]').is_visible())

                # Accessible tooltip opens on focus/hover without overflow and dismisses on Escape
                self.assertNotIn("·", page.locator("header .eyebrow").inner_text())
                tip_btn = page.locator(".tip-btn").first
                tip_btn.focus()
                self.assertTrue(page.locator("#tip-cost").is_visible(), f"{label}: tooltip should open on focus")
                self.assertFalse(
                    page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
                    f"{label}: horizontal overflow when tooltip is open",
                )
                page.keyboard.press("Escape")
                self.assertFalse(page.locator("#tip-cost").is_visible(), f"{label}: Escape should dismiss focused tooltip")

                tip_btn.hover()
                self.assertTrue(page.locator("#tip-cost").is_visible(), f"{label}: tooltip should open on hover")
                page.keyboard.press("Escape")
                self.assertFalse(
                    page.locator("#tip-cost").is_visible(),
                    f"{label}: Escape should dismiss hovered tooltip without moving pointer",
                )

                self.assertEqual(errors, [], f"{label}: JS page errors: {errors}")
            finally:
                page.close()

    def test_embedded_page_works_in_a_locked_down_frame(self) -> None:
        """Every control works in a sandboxed frame with storage blocked, on small screens, in light and dark."""
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        bundle = ingest_markdown(md, issue_number=7, timestamp_iso="2026-12-22")
        first = bundle["editions"][0]["stories"][0]
        first["details_html"] = (first.get("details_html") or "") + "<p>" + "unbroken" * 14 + "</p>"
        html_out = render_bundle(bundle, target="browser", offline=True)
        host = (
            '<meta name="viewport" content="width=device-width"><style>body{margin:0}'
            "iframe{border:0;width:100%;height:800px;display:block}</style>"
            f'<iframe sandbox="allow-scripts allow-popups" srcdoc="{html.escape(html_out)}"></iframe>'
        )
        # Chrome crashes when a blank page holds the sandboxed frame, so the host page is a file.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        host_path = Path(tmp.name) / "host.html"
        host_path.write_text("<!DOCTYPE html>" + host, encoding="utf-8")
        overflow = "() => document.documentElement.scrollWidth - innerWidth"
        for width in (320, 360):
            backgrounds = set()
            for scheme in ("light", "dark"):
                with self.subTest(width=width, scheme=scheme):
                    ctx = self._browser.new_context(
                        viewport={"width": width, "height": 800}, has_touch=True, is_mobile=True, color_scheme=scheme
                    )
                    try:
                        page = ctx.new_page()
                        errors: list[str] = []
                        page.on("pageerror", lambda err: errors.append(str(err)))
                        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                        page.goto(host_path.resolve().as_uri(), wait_until="load")
                        frame = page.frame_locator("iframe")
                        frame.locator("article.story").first.wait_for()
                        inner = page.frames[1]
                        self.assertTrue(inner.evaluate("() => { try { localStorage; return false; } catch { return true; } }"))
                        backgrounds.add(inner.evaluate("() => getComputedStyle(document.body).backgroundColor"))
                        self.assertEqual(frame.locator("h1").count(), 1)

                        frame.locator("[data-depth='1']").first.click()
                        self.assertGreater(frame.locator(".unpacked").count(), 0)
                        frame.locator("#aaToggleBtn").click()
                        self.assertLessEqual(inner.evaluate(overflow), 0)
                        small = inner.evaluate(
                            """() => [...document.querySelectorAll('button, input, .source-line a')]
                                .map(e => [e.className || e.textContent, e.getBoundingClientRect()])
                                .filter(([, r]) => r.width && (r.width < 44 || r.height < 44))
                                .map(([n, r]) => `${n} ${r.width}x${r.height}`)"""
                        )
                        self.assertEqual(small, [])

                        frame.locator("[data-size-pick=lg]").click()
                        self.assertEqual(frame.locator("body").get_attribute("data-size"), "lg")
                        self.assertNotIn("Save", frame.locator("button").all_inner_texts())
                        self.assertLessEqual(inner.evaluate(overflow), 0)
                        self.assertEqual(errors, [])
                    finally:
                        ctx.close()
            self.assertEqual(len(backgrounds), 2)

    def test_page_shows_the_whole_issue_without_javascript(self) -> None:
        story = {"headline": "One & only", "tldr": "**Update:** First.", "arc": "Case", "why_it_matters": "Second.",
                 "more_details": "Third {{READER_JS}}.", "go_deeper": "Fourth.", "sources": [{"url": "https://example.org/a"}]}
        bundle = ingest_stories([story], timestamp_iso="2026-12-28", housekeeping="One feed failed.")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "static.html"
            for target in ("antigravity", "browser"):
                path.write_text(render_bundle(bundle, target=target, offline=True), encoding="utf-8")
                for js in (False, True):
                    with self.subTest(target=target, js=js):
                        page = self._browser.new_page(java_script_enabled=js)
                        try:
                            page.goto(path.resolve().as_uri(), wait_until="load")
                            text = page.locator("main").inner_text()
                            self.assertEqual(page.locator("article.story").count(), 1)
                            self.assertEqual(page.locator("#aaToggleBtn").is_visible(), js)
                            self.assertIn("One feed failed.", text)
                            self.assertNotIn("Update:", text)
                            self.assertEqual(page.locator(".lead strong").count(), 0)
                            self.assertEqual(page.locator(".issue-notes strong").count(), 0)
                            if not js:
                                for part in ("One & only", "First.", "Second.", "Third {{READER_JS}}.", "Fourth.", "Dec 28, 2026"):
                                    self.assertIn(part, text)
                                self.assertEqual(page.locator("a[href='https://example.org/a']").count(), 1)
                        finally:
                            page.close()

    def test_offline_page_changes_the_text_size_and_has_no_save(self) -> None:
        """A page outside a chat app can't reach the reader's account, so it never offers Save."""
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "issue.html"
            path.write_text(render_bundle(ingest_markdown(md, issue_number=7), target="browser", offline=True), encoding="utf-8")
            page = self._browser.new_page()
            try:
                page.goto(path.resolve().as_uri(), wait_until="load")
                self.assertNotIn("Save", page.locator("button").all_inner_texts())
                page.locator("#aaToggleBtn").click()
                page.locator("[data-size-pick=lg]").click()
                self.assertEqual(page.locator("body").get_attribute("data-size"), "lg")
            finally:
                page.close()

    def test_offline_page_dates_older_stories_by_their_original(self) -> None:
        """A single issue shows a story's date only when the original is older than the issue."""
        stories = [
            {"headline": "Old post", "tldr": "A.", "published": "2026-12-14", "sources": [{"url": "https://example.org/a"}]},
            {"headline": "New post", "tldr": "B.", "published": "2026-12-27", "sources": [{"url": "https://example.org/b"}]},
            {"headline": "No date", "tldr": "C.", "sources": [{"url": "https://example.org/c"}]},
            {"headline": "Last year", "tldr": "D.", "published": "2025-03-02", "sources": [{"url": "https://example.org/d"}]},
        ]
        bundle = ingest_stories(stories, timestamp_iso="2026-12-28")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "dates.html"
            path.write_text(render_bundle(bundle, target="browser", offline=True), encoding="utf-8")
            page = self._browser.new_page()
            try:
                page.goto(path.resolve().as_uri(), wait_until="load")
                dates = page.evaluate(
                    "() => [...document.querySelectorAll('article.story')]"
                    ".map(a => (a.querySelector('.kicker-date') || {}).textContent || '')"
                )
            finally:
                page.close()
        self.assertEqual(dates, ["Dec 14", "", "", "Mar 2, 2025"])

    def test_v21_minimalist_level0_left_rail_arc_timeline_and_multiday_rollup(self) -> None:
        """Verify v2.1 UX contract in Chromium: Level-0 minimalism, one action row, inline timeline, multi-day rollup, and sandboxed localStorage."""
        multi_bundle = {
            "schema_version": "1.1",
            "publication": "BROADSHEET",
            "reader_lens": "Strategic Lens",
            "arcs": {
                "agent-containment": {
                    "arc_id": "agent-containment",
                    "title": "Agent Containment",
                    "status": "active",
                    "label": "3 updates · Dec 22–25",
                    "milestones": [
                        {"date": "Dec 22", "event_date": "2026-12-22", "text": "Cloud hosts drafted default read-only filesystem limits."},
                        {"date": "Dec 24", "event_date": "2026-12-24", "text": "Update: Three enterprise banks piloted strict container isolation."},
                        {"date": "Dec 25", "event_date": "2026-12-25", "text": "General availability rolled out with zero latency regression."},
                    ],
                    "question": "Will developer laptops adopt the same default containment policy?",
                }
            },
            "editions": [
                {
                    "issue_number": 3,
                    "date_iso": "2026-12-25",
                    "date_display": "FRIDAY, DECEMBER 25, 2026",
                    "date_short": "Dec 25, 2026",
                    "intro_html": "<p>Containment policy moved from draft to default-on this week.</p>",
                    "stories": [
                        {
                            "number": 1,
                            "headline": "Default Agent Containment Ships Across Cloud Regions",
                            "rubric": "RISK · SECURITY & TRUST",
                            "motif": "shield",
                            "arc": "Agent Containment",
                            "arc_id": "agent-containment",
                            "tldr_html": "Providers enabled read-only sandboxes by default for hosted agents.",
                            "why_html": "Audit existing tool permissions before automatic enforcement begins.",
                            "keep_reading_hint": "Latency benchmarks & opt-out rules",
                            "details_html": "<p>Benchmarks measured under 4ms cold-start overhead on Linux hosts.</p>",
                            "links": [
                                {"index": 1, "label": "Security Release", "short_name": "Microsoft Security", "url": "https://example.org/sec", "domain": "example.org", "role": "Primary"},
                                {"index": 2, "label": "Industry Coverage", "short_name": "The Information", "url": "https://example.org/info", "domain": "example.org", "role": "Reporting"},
                            ],
                        },
                        {
                            "number": 2,
                            "headline": "Compiler 4.0 Cuts Cold Build Times by 18%",
                            "rubric": "SHIP · ENGINEERING & CRAFT",
                            "motif": "lattice",
                            "tldr_html": "Parallel incremental linking shipped in the 4.0 release.",
                            "why_html": "Upgrade CI runners to reclaim build queue headroom.",
                            "keep_reading_hint": "Linker flags & memory profile",
                            "details_html": "<p>Peak memory fell 12% across monorepo test suites.</p>",
                            "links": [
                                {"index": 1, "label": "Release Notes", "short_name": "LLVM Blog", "url": "https://example.org/llvm", "domain": "example.org", "role": "Primary"},
                            ],
                        },
                    ],
                },
                {
                    "issue_number": 1,
                    "date_iso": "2026-12-22",
                    "date_display": "TUESDAY, DECEMBER 22, 2026",
                    "date_short": "Dec 22, 2026",
                    "stories": [
                        {
                            "number": 1,
                            "headline": "Earlier Day-1 Agent Containment Draft",
                            "rubric": "WATCH · SECURITY & TRUST",
                            "motif": "shield",
                            "arc": "Agent Containment",
                            "arc_id": "agent-containment",
                            "tldr_html": "Older dispatch that must roll up into Dec 25 without duplicating.",
                            "links": [
                                {"index": 1, "label": "Draft", "short_name": "OpenAI", "url": "https://example.org/d1", "domain": "example.org", "role": "Primary"},
                            ],
                        }
                    ],
                },
            ],
        }

        html_out = render_bundle(multi_bundle, theme_name="editorial", target="browser", offline=True)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "weekly.html"
            p.write_text(html_out, encoding="utf-8")

            for label, vp in (("desktop", {"width": 1100, "height": 900}), ("mobile375", {"width": 375, "height": 844})):
                page = self._browser.new_page(viewport=vp)
                errors: list[str] = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                # Simulate sandboxed iframe where localStorage throws SecurityError
                page.add_init_script(
                    """() => {
                        Object.defineProperty(window, 'localStorage', {
                            get() { throw new DOMException('Blocked by sandbox', 'SecurityError'); }
                        });
                    }"""
                )
                try:
                    page.goto(p.resolve().as_uri(), wait_until="load")
                    page.wait_for_timeout(80)
                    self.assertEqual(errors, [], f"{label}: JS errors under sandboxed localStorage: {errors}")

                    self.assertEqual(page.locator("#pubDateline").inner_text(), "Dec 22–25, 2026")

                    # Automatic arc rollup: 2 unique cards (older Dec 22 duplicate collapsed)
                    self.assertEqual(page.locator("article.story").count(), 2)
                    self.assertNotIn("Earlier Day-1 Agent Containment Draft", page.locator("#storiesHost").inner_text())

                    # Two-section hierarchy: Developing this week -> Also this week
                    rules = [el.inner_text().strip().upper() for el in page.locator(".section-rule").all()]
                    self.assertEqual(rules, ["DEVELOPING THIS WEEK", "ALSO THIS WEEK"])

                    # Headline scale hierarchy: Developing headline > Also headline
                    dev_size = float(page.locator("article.story.is-developing h2.headline").evaluate("el => parseFloat(getComputedStyle(el).fontSize)"))
                    also_size = float(page.locator("article.story.is-also h2.headline").evaluate("el => parseFloat(getComputedStyle(el).fontSize)"))
                    self.assertGreater(dev_size, also_size)

                    # Minimalist Level-0 contract: zero RISK/WATCH/SHIP, zero Ongoing ·, zero Sources:, zero Editor's note label
                    body_text = page.locator("main.reading-column").inner_text()
                    for banned in ("RISK", "WATCH", "SHIP", "Ongoing", "Sources:", "Editor's note", "Editor’s note"):
                        self.assertNotIn(banned, body_text, f"{label}: banned Level-0 label '{banned}' found")

                    # Keep reading is the row's only action here. The Story Arc opens from under the headline.
                    dev = page.locator("article.story.is-developing")
                    self.assertEqual(dev.locator(".action-rail button").all_inner_texts(), ["Keep reading"])
                    arc_btn = dev.locator("[data-arc-toggle]")
                    self.assertEqual(arc_btn.inner_text(), "The story so far")
                    self.assertLess(arc_btn.bounding_box()["y"], dev.locator(".lead").bounding_box()["y"])

                    # Unfold inline .arc-panel timeline
                    arc_btn.click()
                    page.wait_for_timeout(40)
                    panel = page.locator("article.story.is-developing .arc-panel")
                    self.assertEqual(panel.count(), 1)
                    rows = panel.locator(".timeline-row")
                    self.assertEqual(rows.count(), 2)
                    row_dates = [r.locator(".tl-date").inner_text().strip() for r in rows.all()]
                    self.assertEqual(row_dates, ["Dec 22", "Dec 24"])
                    panel_text = panel.inner_text()
                    for bad_tag in ("Origin", "Update", "Latest"):
                        self.assertNotIn(bad_tag, panel_text)
                    self.assertIn("default containment policy", panel.locator(".arc-question").inner_text())

                    self.assertEqual(arc_btn.inner_text(), "Hide the story so far")
                    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    self.assertLessEqual(overflow, 1, f"{label}: horizontal overflow {overflow}px")

                finally:
                    page.close()

        # Also verify MCP App widget multi-day rollup + inline arc panel unfold
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "editorial", "bundle": multi_bundle}},
            width=700,
            bridge="mcp-jsonrpc",
        )
        try:
            self.assertEqual(errors, [])
            self.assertEqual(page.locator("article.story").count(), 2)
            self.assertEqual(
                [el.inner_text().strip().upper() for el in page.locator(".section-rule").all()],
                ["DEVELOPING THIS WEEK", "ALSO THIS WEEK"],
            )
            page.locator("[data-arc-toggle]").first.click()
            self.assertEqual(page.locator(".arc-panel .timeline-row").count(), 2)
        finally:
            page.close()

    def test_ui_simplicity_contract_across_widget_editorial_and_try(self) -> None:
        """Verify ui-simplicity invariants: no middots, no zero-padded numbers, no left accent borders, Show more caps, and URL-synced filters."""
        bundle = self._rich_bundle()
        # Add 7 in_brief items to exercise Show more cap (cap=5)
        bundle["editions"][0]["in_brief"] = [
            {"text_html": f"Brief item {i} with <a href='https://example.org/{i}'>link</a>."}
            for i in range(1, 8)
        ]

        # 1) MCP App widget
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "in-depth", "bundle": bundle}},
            width=700,
            bridge="openai",
        )
        try:
            self.assertEqual(errors, [])
            self.assertNotIn("·", page.locator(".dateline").inner_text())
            self.assertNotIn("·", page.locator("#story-1 .kicker-line").inner_text())
            self.assertEqual(
                page.locator("#story-1 .takeaway").evaluate("el => getComputedStyle(el).borderLeftWidth"),
                "0px",
            )
            self.assertEqual(page.locator(".in-brief-list li").count(), 5)
            page.locator("[data-show-more-brief]").click()
            self.assertEqual(page.locator(".in-brief-list li").count(), 7)
        finally:
            page.close()

        # 2) Standalone editorial reader (Show more cap, no middots, no left border)
        html_out = render_bundle(bundle, theme_name="editorial", target="browser", offline=True)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "simplicity.html"
            p.write_text(html_out, encoding="utf-8")
            page = self._browser.new_page(viewport={"width": 900, "height": 850})
            try:
                page.goto(p.resolve().as_uri(), wait_until="load")
                page.wait_for_timeout(60)
                self.assertNotIn("·", page.locator("#pubDateline").inner_text())
                self.assertNotIn("·", page.locator("article.story .kicker-line").first.inner_text())
                self.assertNotIn("·", page.locator("article.story .source-line").first.inner_text())
                self.assertEqual(page.locator(".in-brief-list li").count(), 5)
                page.locator("#showMoreBriefBtn").click()
                self.assertEqual(page.locator(".in-brief-list li").count(), 7)
            finally:
                page.close()

        # 3) Try Broadsheet page (flat hero, no middots, single filled primary button in guide, URL-synced way)
        try_url = (REPO_ROOT / "docs" / "try" / "index.html").resolve().as_uri()
        page = self._browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            page.goto(try_url, wait_until="domcontentloaded")
            self.assertNotIn("·", page.locator(".eyebrow").inner_text())
            page.locator("#pick-claude").click()
            self.assertNotIn("·", page.locator("#stepMeta").inner_text())
            # Only one visible filled primary button (.main) inside #guide
            self.assertEqual(page.locator("#guide .main:visible").count(), 1)
            page.locator("#step-yours").click()
            page.locator("#way-links").click()
            self.assertIn("way=links", page.url)
        finally:
            page.close()

    def test_v2_account_linked_inline_go_deeper_calls_host_tool_and_renders_inline(self) -> None:
        """Verify 1-click inline Go deeper calls broadsheet_go_deeper and renders result inline (zero copy-paste)."""
        from unittest.mock import patch
        from core.go_deeper import clear_cache, run_go_deeper

        clear_cache()
        fake_html = (
            "<html><head><title>EPA Aviation Study</title></head><body>"
            "<p>Lifecycle analysis across 14 crop pathways shows land-use change dominates net aviation emissions over a 20-year horizon.</p>"
            "</body></html>"
        )
        with patch("core.article.safe_fetch_text", return_value=fake_html), patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            r1 = run_go_deeper(
                headline="Jet fuel made from crops may not help the climate",
                urls=["https://example.org/epa-study", "javascript:alert(1)"],
                arc_title="Sustainable Aviation Fuel",
                arc_milestones=[{"date": "Dec 18", "text": "Airlines lobbied for 45Z tax-credit extensions."}],
            )
            self.assertFalse(r1["cached"])
            self.assertEqual(r1["mode"], "primary_source")
            self.assertIn("land-use change", r1["deeper_html"])
            self.assertIn("45Z tax-credit", r1["deeper_html"])
            self.assertEqual(len(r1["links"]), 1)
            self.assertEqual(r1["links"][0]["url"], "https://example.org/epa-study")

            # Second identical call hits TTL cache immediately
            r2 = run_go_deeper(
                headline="Jet fuel made from crops may not help the climate",
                urls=["https://example.org/epa-study"],
                arc_title="Sustainable Aviation Fuel",
                arc_milestones=[{"date": "Dec 18", "text": "Airlines lobbied for 45Z tax-credit extensions."}],
            )
            self.assertTrue(r2["cached"])

        # Playwright end-to-end test in magazine.html with account_linked=True
        live_bundle = self._rich_bundle()
        live_bundle["editions"][0]["stories"][0]["deeper_html"] = ""
        page, errors = self._open_widget(
            {
                "structuredContent": {
                    "theme": "editorial",
                    "account_linked": True,
                    "bundle": live_bundle,
                }
            },
            width=700,
            bridge="openai",
        )
        try:
            self.assertEqual(errors, [])
            s1 = page.locator("#story-1")
            s1.locator("[data-toggle]").click()
            deeper_btn = s1.locator("[data-deeper-fetch]")
            self.assertEqual(deeper_btn.count(), 1)
            self.assertEqual(page.locator("textarea.prompt-box").count(), 0)

            page.evaluate(
                """() => {
                    window.__deeperCalls = [];
                    window.openai = window.openai || {};
                    window.openai.callTool = (name, args) => {
                        window.__deeperCalls.push({ name, args });
                        return Promise.resolve({
                            structuredContent: {
                                deeper_html: "<p>Primary benchmark confirms 3.2x throughput gain on H200 clusters.</p>",
                                links: [
                                    { index: 1, label: "Benchmark Paper", url: "https://example.org/bench", domain: "example.org", role: "Primary", is_deeper: true }
                                ],
                                cached: false,
                                mode: "grounded_search"
                            }
                        });
                    };
                }"""
            )
            deeper_btn.click()
            page.wait_for_function("() => window.__deeperCalls && window.__deeperCalls.length === 1")
            calls = page.evaluate("() => window.__deeperCalls")
            self.assertEqual(calls[0]["name"], "broadsheet_go_deeper")
            self.assertTrue(bool(calls[0]["args"]["headline"]))
            # The server is told what Keep reading already showed, so it doesn't repeat it.
            details = s1.locator(".unpacked .prose p").first.inner_text()
            self.assertIn(details[:40], calls[0]["args"]["summary"])
            self.assertIn("3.2x throughput gain", s1.locator(".unpacked .unpacked").inner_text())
            self.assertIn("Benchmark Paper", s1.locator(".unpacked .unpacked").inner_text())
        finally:
            page.close()

    def test_sign_in_page_is_readable_in_light_and_dark_mode(self) -> None:
        oauth = BroadsheetOAuthServer(
            InMemoryFirestoreClient(),
            issuer_url="https://broadsheet-test.cloud.run",
            csrf_secret="test-csrf-secret-value-at-least-32-chars",
        )
        redirect_uri = "https://claude.ai/api/mcp/auth_callback"
        client = oauth.register_client({"client_name": "Claude", "redirect_uris": [redirect_uri]})
        html_text, _tx = oauth.build_authorize_page(
            {
                "response_type": "code",
                "client_id": client["client_id"],
                "redirect_uri": redirect_uri,
                "code_challenge": compute_pkce_s256("v" * 64),
                "code_challenge_method": "S256",
            }
        )
        for scheme, card in (("light", "rgb(255, 255, 255)"), ("dark", "rgb(24, 26, 30)")):
            page = self._browser.new_page(viewport={"width": 700, "height": 700}, color_scheme=scheme)
            try:
                page.route("**/*", lambda route: route.abort())  # Never load the Firebase scripts
                page.set_content(html_text)
                # With no Firebase settings, the page shows its error message, so that is checked too.
                page.locator("#errBox").wait_for(state="visible")
                self.assertEqual(page.locator(".card").evaluate("el => getComputedStyle(el).backgroundColor"), card)
                ratios = page.evaluate(
                    """() => {
                        const rgb = c => c.match(/[\\d.]+/g).map(Number);
                        const lum = c => rgb(c).slice(0, 3).map(v => v / 255)
                            .map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
                            .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
                        const backdrop = el => {
                            const bg = getComputedStyle(el).backgroundColor;
                            return rgb(bg)[3] === 0 ? backdrop(el.parentElement) : bg;
                        };
                        return ["h1", ".sub", ".list li", ".btn", ".err"].map(sel => {
                            const el = document.querySelector(sel);
                            const [a, b] = [lum(getComputedStyle(el).color), lum(backdrop(el))];
                            return [sel, (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)];
                        });
                    }"""
                )
                for selector, ratio in ratios:
                    self.assertGreaterEqual(ratio, 4.5, f"{selector} is hard to read in {scheme} mode")
            finally:
                page.close()


if __name__ == "__main__":
    unittest.main()
