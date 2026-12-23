"""Comprehensive test suite for Broadsheet's OpenAI / MCP Apps widget (v2) and standalone offline exports.

Covers:
  1. Static checks: inline JS syntax (node --check), zero external CDN/font URLs in widget,
     and 100% self-contained zero-external-resource validation across ALL 5 themes in offline mode.
  2. RSS adapter contract: zero headline/TL;DR/body duplication, clean punctuation spacing,
     and configurable IANA publication timezone.
  3. Headless Chromium (Playwright) live DOM, interaction, 5-theme, responsive viewport
     (375px mobile, 700px ChatGPT split-pane, 1100px fullscreen), live theme-sync,
     hostile XSS/extreme input, AND network-blocked offline standalone rendering tests.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
WIDGET_HTML = REPO_ROOT / "skills" / "broadsheet" / "assets" / "mcp_app" / "magazine.html"
sys.path.insert(0, str(SCRIPTS_DIR))

from core.schema import validate_bundle  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import ingest_rss  # noqa: E402
from render.engine import list_themes, render_bundle, scan_external_resource_urls  # noqa: E402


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
        html_text = WIDGET_HTML.read_text(encoding="utf-8")
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertEqual(scan_external_resource_urls(html_text), [])
        self.assertNotIn("fonts.googleapis.com", html_text)
        self.assertNotIn("gstatic.com", html_text)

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

    def test_all_five_standalone_themes_offline_have_zero_external_resources(self) -> None:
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
    """Real Chromium DOM, geometry, interaction, 5-theme, offline-network-blocked, and XSS tests."""

    @classmethod
    def setUpClass(cls) -> None:
        from playwright.sync_api import sync_playwright

        cls._pw = sync_playwright().start()
        exe = _find_chromium_executable()
        launch_kwargs: dict[str, Any] = {"headless": True, "args": ["--no-sandbox"]}
        if exe:
            launch_kwargs["executable_path"] = exe
        cls._browser = cls._pw.chromium.launch(**launch_kwargs)
        cls._widget_uri = WIDGET_HTML.resolve().as_uri()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._browser.close()
        finally:
            cls._pw.stop()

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
        # Pass salmon-broadsheet directly in toolOutput to confirm immediate theme sync!
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "salmon-broadsheet", "bundle": self._thin_rss_bundle()}},
            width=700,
            bridge="openai",
        )
        try:
            self.assertEqual(errors, [])
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "salmon-broadsheet")
            self.assertEqual(page.locator("#themeSelect").input_value(), "salmon-broadsheet")

            # Single-column architecture: ZERO right-hand .bs-rail anywhere, slim 2-control header
            self.assertEqual(page.locator(".bs-rail").count(), 0)
            self.assertEqual(page.locator(".bs-tab").count(), 0)
            self.assertEqual(page.locator("#headerIssue").inner_text().strip(), "The Python Dispatch")

            # Story 1: single RSS source pill shows clean domain without repeating headline; no duplicate details
            s1 = page.locator("#story-1")
            self.assertEqual(s1.locator(".bs-details-toggle").count(), 0)
            self.assertEqual(s1.locator(".bs-source-pill").count(), 1)
            self.assertIn("blog.python.org", s1.locator(".bs-source-pill").inner_text())
            self.assertEqual(s1.inner_text().count("Python 3.16.0 alpha 3 is now available"), 1)

            # Story 2: feed-only stub shows explicit honest fallback and single compact domain pill
            s2 = page.locator("#story-2")
            self.assertIn("Feed-only entry", s2.locator(".bs-stub-note").inner_text())
            self.assertEqual(s2.inner_text().count("Stable ABI for Free-Threaded Builds"), 1)
            self.assertIn("blog.python.org", s2.locator(".bs-source-pill").inner_text())

            # Story 3: collapsed by default for fast in-chat scanning; tapping Go deeper expands & collapses cleanly
            s3 = page.locator("#story-3")
            toggle = s3.locator(".bs-details-toggle")
            self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
            self.assertEqual(s3.locator(".bs-details").count(), 0)
            toggle.click()
            self.assertEqual(s3.locator(".bs-details-toggle").get_attribute("aria-expanded"), "true")
            self.assertEqual(s3.locator(".bs-details").count(), 1)
            s3.locator(".bs-details-toggle").click()
            self.assertEqual(s3.locator(".bs-details").count(), 0)

            # Live theme sync via openai:set_globals updates theme immediately
            page.evaluate(
                """() => {
                    window.openai.toolOutput = { structuredContent: { theme: "dev-digest" } };
                    window.dispatchEvent(new Event("openai:set_globals"));
                }"""
            )
            page.wait_for_timeout(40)
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dev-digest")
        finally:
            page.close()

    def test_v2_rich_editorial_inline_stats_pills_citations_and_progressive_saved_filter(self) -> None:
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "editorial", "bundle": self._rich_bundle()}},
            width=700,
            bridge="mcp-jsonrpc",
        )
        try:
            self.assertEqual(errors, [])

            # Inline horizontal stats cards & bottom source pills (no right-hand rail!)
            s1 = page.locator("#story-1")
            self.assertEqual(s1.locator(".bs-stat-card").count(), 3)
            self.assertEqual(s1.locator(".bs-source-pill").count(), 2)
            self.assertEqual(page.locator(".bs-rail").count(), 0)

            # Progressive-disclosure Saved filter bar is hidden when 0 stories saved
            self.assertEqual(page.locator(".bs-filter-bar").count(), 0)
            s1.locator("[data-save]").click()
            self.assertEqual(page.locator(".bs-filter-bar").count(), 1)
            self.assertIn("Saved (1)", page.locator(".bs-filter-bar").inner_text())

            # Filter to Saved -> only Story 1 shown -> unsave -> filter bar cleanly disappears & shows all 3
            page.locator('[data-filter="saved"]').click()
            self.assertEqual(page.locator(".bs-story").count(), 1)
            page.locator("#story-1 [data-save]").click()
            self.assertEqual(page.locator(".bs-filter-bar").count(), 0)
            self.assertEqual(page.locator(".bs-story").count(), 3)

            # Expand Story 1 details and click inline citation superscript -> highlights source pill!
            s1.locator(".bs-details-toggle").click()
            self.assertGreater(s1.locator(".bs-cite").count(), 0)
            s1.locator(".bs-cite").first.click()
            self.assertGreaterEqual(s1.locator(".bs-source-pill.is-highlighted").count(), 1)
        finally:
            page.close()

    def test_v2_all_five_themes_across_mobile_split_and_fullscreen_viewports(self) -> None:
        bundle = self._rich_bundle()
        themes = ["editorial", "smart-brevity", "salmon-broadsheet", "minimal-brief", "dev-digest"]

        for width in (375, 700, 1100):
            page, errors = self._open_widget(
                {"structuredContent": {"theme": "editorial", "bundle": bundle}},
                width=width,
                height=850,
                bridge="openai",
            )
            try:
                for theme in themes:
                    page.select_option("#themeSelect", theme)
                    page.wait_for_timeout(35)
                    self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), theme)

                    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    self.assertLessEqual(overflow, 1, f"Horizontal overflow {overflow}px in theme={theme} width={width}")

                    if theme == "smart-brevity":
                        self.assertIn("The big picture:", page.locator("#story-1").inner_text())
                        self.assertIn("Why it matters:", page.locator("#story-1").inner_text())
                        self.assertEqual(page.locator(".bs-quote").count(), 0)
                    elif theme == "dev-digest":
                        self.assertEqual(page.locator(".bs-index").count(), 1)
                        self.assertEqual(page.locator(".bs-index-row").count(), 3)
                        first_role = page.locator("#story-1 .bs-role-tag").first.inner_text().strip().lower()
                        self.assertIn(first_role, ("primary", "paper"))
                    elif theme == "minimal-brief":
                        self.assertEqual(page.locator(".bs-quote").count(), 0)
                    elif theme == "salmon-broadsheet":
                        self.assertEqual(page.locator(".bs-ribbon").count(), 1)

                before_mode = page.evaluate("document.documentElement.getAttribute('data-mode')")
                page.locator("#modeBtn").click()
                self.assertNotEqual(before_mode, page.evaluate("document.documentElement.getAttribute('data-mode')"))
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
                self.assertEqual(page.locator(".bs-source-pill").count(), 1)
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
            self.assertIn("No dispatches in this edition", page.locator(".bs-empty").inner_text())
        finally:
            page.close()

    def test_all_five_standalone_themes_work_100_percent_offline_and_salmon_mobile_a11y(self) -> None:
        """Render ALL 5 standalone themes with offline=True and verify ZERO network requests in Chromium."""
        rich = self._rich_bundle()
        thin = self._thin_rss_bundle()

        with tempfile.TemporaryDirectory() as td:
            for theme in list_themes():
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
                    self.assertEqual(net_requests, [], f"Theme {tid} attempted network requests offline: {net_requests}")
                    self.assertEqual(errors, [], f"Theme {tid} had JS errors offline: {errors}")
                    # Verify Tailwind precompiled offline CSS actually applied (header is flex/sticky!)
                    hdr_pos = page.locator("header").first.evaluate("el => getComputedStyle(el).position")
                    self.assertEqual(hdr_pos, "sticky", f"Theme {tid} offline utility CSS did not apply to header")
                finally:
                    page.close()

            # Salmon-broadsheet mobile (390px) interaction, a11y, search, bookmark, and feed-only empty-tldr test!
            salmon_html = render_bundle(thin, theme_name="salmon-broadsheet", target="browser", offline=True)
            sp = Path(td) / "salmon_thin.html"
            sp.write_text(salmon_html, encoding="utf-8")
            page = self._browser.new_page(viewport={"width": 390, "height": 844})
            try:
                page.goto(sp.resolve().as_uri(), wait_until="load")
                page.wait_for_timeout(80)

                # View-mode controls MUST be visible & clickable at 390px mobile!
                self.assertTrue(page.locator('.mode-btn[data-mode="brief"]').is_visible())
                self.assertTrue(page.locator('.mode-btn[data-mode="saved"]').is_visible())
                # Search input has explicit accessible label
                self.assertTrue(bool(page.locator("#searchInput").get_attribute("aria-label")))
                # Feed-only story shows explicit fallback instead of empty <p>
                self.assertIn("Feed-only entry", page.locator("#ft-1-2").inner_text())

                # Test bookmark + Saved filter + live search announcement on mobile
                page.locator('#ft-1-1 [data-bookmark]').click()
                self.assertEqual(page.locator("#savedBadge").inner_text().strip(), "1")
                page.locator('.mode-btn[data-mode="saved"]').click()
                self.assertEqual(page.locator("#frontPageRoot article").count(), 1)
                page.locator('.mode-btn[data-mode="broadsheet"]').click()
                page.fill("#searchInput", "nonexistent-keyword-xyz")
                self.assertIn("No dispatches match", page.locator("#frontPageRoot").inner_text())
                self.assertIn("Showing 0 of 3", page.locator("#liveStatus").inner_text())
            finally:
                page.close()


if __name__ == "__main__":
    unittest.main()
