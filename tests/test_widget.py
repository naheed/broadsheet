"""Comprehensive test suite for Broadsheet's OpenAI / MCP Apps widget (magazine.html).

Covers:
  1. Static checks: inline JS syntax (node --check), zero external CDN/font URLs.
  2. RSS adapter zero-duplication contract (headline-only stubs, duplicate summary/body, prefix trim).
  3. Headless Chromium (Playwright) live DOM, layout-geometry, interaction, 5-theme,
     responsive viewport (920px desktop & 390px narrow iframe), and adversarial XSS tests.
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


class TestWidgetStaticAndRSSContract(unittest.TestCase):
    def test_widget_js_syntax_and_zero_external_network_urls(self) -> None:
        html_text = WIDGET_HTML.read_text(encoding="utf-8")
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertNotIn("fonts.googleapis.com", html_text)
        self.assertNotIn("fonts.gstatic.com", html_text)
        self.assertNotIn("gstatic.com", html_text)
        self.assertNotIn("cdn.tailwindcss.com", html_text)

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

    def test_rss_adapter_eliminates_headline_and_body_duplication(self) -> None:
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
            bundle = ingest_rss([str(fp)], max_stories=5)

        self.assertEqual(validate_bundle(bundle), [])
        ed = bundle["editions"][0]
        self.assertEqual(ed["intro_html"], "")
        self.assertEqual(ed["feed_count"], 1)

        s1, s2, s3 = ed["stories"]
        # Story 1: short description with no distinct body -> no duplicate details_html
        self.assertIn("new ?? operator", s1["tldr_html"])
        self.assertEqual(s1["details_html"], "")
        # Story 2: description echoes headline -> tldr_html and details_html both empty
        self.assertEqual(s2["tldr_html"], "")
        self.assertEqual(s2["details_html"], "")
        # Story 3: content:encoded starts with description -> leading duplicate stripped cleanly & no stray space before comma
        self.assertIn("copy-and-patch JIT", s3["tldr_html"])
        self.assertIn("micro-op, tier-2,", s3["details_html"])
        self.assertNotIn("copy-and-patch JIT", s3["details_html"])


@unittest.skipUnless(_has_playwright(), "Playwright not installed; skipping headless browser widget tests")
class TestWidgetHeadlessBrowser(unittest.TestCase):
    """Real Chromium DOM, geometry, interaction, theme, and XSS tests against magazine.html."""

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
        width: int = 920,
        height: int = 900,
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
        # Intentionally tests BOTH clean RSS output AND legacy/duplicate payloads sent directly
        return {
            "schema_version": "1.0",
            "publication": "The Python Dispatch",
            "subtitle": "Three stories from the Python community",
            "reader_lens": "Staff Engineer Lens",
            "source_kind": "rss",
            "editions": [
                {
                    "issue_number": 1,
                    "date_iso": "2026-12-23",
                    "date_display": "WEDNESDAY, DECEMBER 23, 2026",
                    "date_short": "Dec 23, 2026",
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
                            # Deliberately send identical details_html to verify client-side dedupe too!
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
                            # Deliberately echo headline in both tldr_html and details_html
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

    def test_thin_rss_stubs_no_dropcap_collision_no_duplication_no_double_rule(self) -> None:
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "editorial", "bundle": self._thin_rss_bundle()}},
            bridge="openai",
        )
        try:
            self.assertEqual(errors, [])

            # Sticky header shows publication title (not duplicated issue date)
            self.assertEqual(page.locator("#headerIssue").inner_text().strip(), "The Python Dispatch")
            # Masthead meta shows feed count subtly instead of system-log intro paragraph
            self.assertIn("1 FEED", page.locator(".bs-masthead-meta").inner_text())
            self.assertEqual(page.locator(".bs-intro").count(), 0)

            # Story 1: short 1-line blurb -> NO dropcap, NO duplicate details, NO Hide details button
            s1 = page.locator("#story-1")
            self.assertEqual(s1.locator(".bs-has-dropcap").count(), 0)
            self.assertEqual(s1.locator(".bs-details-toggle").count(), 0)
            self.assertEqual(s1.locator(".bs-details").count(), 0)
            # Single top rule on rail; .bs-sources has 0px border-top & 0px margin-top when no stats precede it
            src_style = s1.locator(".bs-sources").evaluate(
                "el => { const cs = getComputedStyle(el); return { bt: cs.borderTopWidth, mt: cs.marginTop, pt: cs.paddingTop }; }"
            )
            self.assertEqual(src_style, {"bt": "0px", "mt": "0px", "pt": "0px"})

            # Story 2: headline-only stub -> compact card, zero duplicate TL;DR/details, clean Read CTA
            s2 = page.locator("#story-2")
            self.assertTrue(s2.evaluate("el => el.classList.contains('bs-story-compact')"))
            self.assertEqual(s2.locator(".bs-tldr").count(), 0)
            self.assertEqual(s2.locator(".bs-details-toggle").count(), 0)
            self.assertIn("Read on blog.python.org", s2.locator(".bs-stub-cta").inner_text())
            self.assertEqual(s2.inner_text().count("Stable ABI for Free-Threaded Builds"), 1)

            # Story 3: genuinely distinct details -> Hide details toggle WORKS in Editorial Full view!
            s3 = page.locator("#story-3")
            self.assertEqual(s3.locator(".bs-details").count(), 1)
            toggle = s3.locator(".bs-details-toggle")
            self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
            toggle.click()
            self.assertEqual(s3.locator(".bs-details").count(), 0)
            self.assertEqual(s3.locator(".bs-details-toggle").get_attribute("aria-expanded"), "false")
            s3.locator(".bs-details-toggle").click()
            self.assertEqual(s3.locator(".bs-details").count(), 1)
        finally:
            page.close()

    def test_rich_editorial_interactions_geometry_citations_and_focus_mode(self) -> None:
        page, errors = self._open_widget(
            {"structuredContent": {"theme": "editorial", "bundle": self._rich_bundle()}},
            bridge="mcp-jsonrpc",
        )
        try:
            self.assertEqual(errors, [])

            # Story 1 has a long TL;DR (>= 140 chars) -> drop cap IS applied & does NOT collide with Why It Matters
            s1 = page.locator("#story-1")
            self.assertEqual(s1.locator(".bs-has-dropcap").count(), 1)
            tldr_box = s1.locator(".bs-tldr").bounding_box()
            why_box = s1.locator(".bs-why").bounding_box()
            self.assertIsNotNone(tldr_box)
            self.assertIsNotNone(why_box)
            self.assertGreaterEqual(why_box["y"], tldr_box["y"] + tldr_box["height"] - 1)

            # When stats precede sources, .bs-sources DOES render a crisp 1px separator
            src_style = s1.locator(".bs-sources").evaluate(
                "el => ({ bt: getComputedStyle(el).borderTopWidth, mt: getComputedStyle(el).marginTop })"
            )
            self.assertEqual(src_style["bt"], "1px")

            # Hide details collapses cleanly in default Editorial Full mode
            self.assertEqual(s1.locator(".bs-details").count(), 1)
            s1.locator(".bs-details-toggle").click()
            self.assertEqual(s1.locator(".bs-details").count(), 0)
            s1.locator(".bs-details-toggle").click()
            self.assertEqual(s1.locator(".bs-details").count(), 1)

            # Clicking inline citation superscript highlights matching source in rail
            cite = s1.locator(".bs-cite").first
            self.assertGreater(s1.locator(".bs-cite").count(), 0)
            cite.click()
            self.assertGreaterEqual(s1.locator(".bs-source-item.is-highlighted").count(), 1)

            # Save workflow: badge hidden at 0 -> visible with "1" -> Saved tab filters -> Unsave shows empty
            self.assertTrue(page.locator("#savedCount").is_hidden())
            s1.locator("[data-save]").click()
            self.assertFalse(page.locator("#savedCount").is_hidden())
            self.assertEqual(page.locator("#savedCount").inner_text().strip(), "1")
            page.locator('.bs-tab[data-view="saved"]').click()
            self.assertEqual(page.locator(".bs-story").count(), 1)
            page.locator("#story-1 [data-save]").click()
            self.assertEqual(page.locator(".bs-story").count(), 0)
            self.assertIn("No saved dispatches yet", page.locator(".bs-empty").inner_text())

            # Focus mode + Brief mode keyboard shortcuts
            page.locator('.bs-tab[data-view="full"]').click()
            self.assertEqual(page.locator(".bs-story").count(), 3)
            page.keyboard.press("f")
            self.assertEqual(page.locator(".bs-story").count(), 1)
            self.assertIn("STORY 1 OF 3", page.locator(".bs-focus-nav").inner_text())
            page.locator("#focusNext").click()
            self.assertIn("STORY 2 OF 3", page.locator(".bs-focus-nav").inner_text())
            page.keyboard.press("b")
            self.assertEqual(page.locator(".bs-story").count(), 3)
            self.assertEqual(page.locator(".bs-details").count(), 0)
            self.assertEqual(page.locator(".bs-quote").count(), 0)
        finally:
            page.close()

    def test_all_five_themes_layout_signatures_and_responsive_viewports(self) -> None:
        bundle = self._rich_bundle()
        themes = ["editorial", "smart-brevity", "salmon-broadsheet", "minimal-brief", "dev-digest"]

        for width in (920, 390):
            page, errors = self._open_widget(
                {"structuredContent": {"theme": "editorial", "bundle": bundle}},
                width=width,
                height=850,
                bridge="openai",
            )
            try:
                for theme in themes:
                    page.locator(f'[data-theme-pick="{theme}"]').click()
                    page.wait_for_timeout(40)
                    self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), theme)

                    # Zero horizontal overflow on both desktop (920px) and mobile iframe (390px)
                    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    self.assertLessEqual(overflow, 1, f"Horizontal overflow {overflow}px in theme={theme} width={width}")

                    # Theme-specific layout signatures
                    if theme == "smart-brevity":
                        self.assertIn("The big picture:", page.locator("#story-1").inner_text())
                        self.assertIn("Why it matters:", page.locator("#story-1").inner_text())
                        self.assertEqual(page.locator(".bs-quote").count(), 0)
                    elif theme == "dev-digest":
                        self.assertEqual(page.locator(".bs-index").count(), 1)
                        self.assertEqual(page.locator(".bs-index-row").count(), 3)
                        # Primary/Paper artifacts sorted first in Dev Digest
                        first_role = page.locator("#story-1 .bs-role-tag").first.inner_text().strip().lower()
                        self.assertIn(first_role, ("primary", "paper"))
                    elif theme == "minimal-brief":
                        self.assertEqual(page.locator(".bs-has-dropcap").count(), 0)
                        self.assertEqual(page.locator(".bs-quote").count(), 0)
                    elif theme == "salmon-broadsheet":
                        self.assertEqual(page.locator(".bs-ribbon").count(), 1)

                # Light/Dark icon toggle flips data-mode cleanly
                before_mode = page.evaluate("document.documentElement.getAttribute('data-mode')")
                page.locator("#modeBtn").click()
                after_mode = page.evaluate("document.documentElement.getAttribute('data-mode')")
                self.assertNotEqual(before_mode, after_mode)
                self.assertEqual(errors, [])
            finally:
                page.close()

    def test_hostile_xss_unbroken_urls_unicode_and_empty_inputs(self) -> None:
        long_token = "https://very-long-sub.example.org/" + ("segment/" * 18) + "a" * 60
        hostile_bundle = {
            "schema_version": "1.0",
            "publication": 'Evil <script>window.__xss="pub"</script> Digest 📰',
            "subtitle": '<img src=x onerror="window.__xss=1">日本語 & العربية',
            "reader_lens": "Security <svg onload='window.__xss=2'>",
            "editions": [
                {
                    "issue_number": 99,
                    "date_iso": "2026-12-23",
                    "date_display": "WEDNESDAY, DECEMBER 23, 2026",
                    "date_short": "Dec 23, 2026",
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

        for width in (920, 390):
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
                # Only the valid https link survived in Sources
                self.assertEqual(page.locator(".bs-source-item").count(), 1)
                # Zero horizontal overflow despite 150+ char unbroken tokens
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                self.assertLessEqual(overflow, 1, f"Overflow {overflow}px on hostile unbroken token at width={width}")
            finally:
                page.close()

        # Empty stories array renders calm empty state without crashing
        empty_bundle = {
            "schema_version": "1.0",
            "publication": "Empty Dispatch",
            "subtitle": "",
            "editions": [{"issue_number": 1, "date_iso": "2026-12-23", "date_display": "TODAY", "date_short": "Today", "stories": []}],
        }
        page, errors = self._open_widget({"structuredContent": {"bundle": empty_bundle}}, bridge="openai")
        try:
            self.assertEqual(errors, [])
            self.assertIn("No dispatches in this edition", page.locator(".bs-empty").inner_text())
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
