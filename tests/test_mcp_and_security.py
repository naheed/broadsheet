"""Security, sanitization, offline rendering, MCP server (stdio + HTTP), and marketplace packaging tests."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from core.net import URLSecurityError, _SafeRedirectHandler, validate_public_url  # noqa: E402
from core.sanitize import sanitize_bundle_for_render, sanitize_html_fragment  # noqa: E402
from core.urls import unwrap_url  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import ingest_rss, parse_feed_xml  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402
from render.engine import render_bundle  # noqa: E402
import build_openai_zip  # noqa: E402


class TestSecurityAndSanitization(unittest.TestCase):
    def test_ssrf_blocks_localhost_private_metadata_and_bad_schemes(self) -> None:
        blocked_urls = [
            "http://127.0.0.1/feed.xml",
            "http://127.0.0.1:8080/admin",
            "http://localhost/feed.xml",
            "http://sub.localhost/feed.xml",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://10.0.0.1/internal.xml",
            "http://172.16.5.4/internal.xml",
            "http://192.168.1.1/router.xml",
            "http://[::1]/feed.xml",
            "http://[::ffff:127.0.0.1]/feed.xml",
            "file:///etc/passwd",
            "ftp://example.com/feed.xml",
            "javascript:alert(1)",
            "https://user:pass@example.com/feed.xml",
        ]
        for bad in blocked_urls:
            with self.subTest(url=bad):
                with self.assertRaises(URLSecurityError):
                    validate_public_url(bad)

    def test_ssrf_blocks_dns_resolving_to_private_ip(self) -> None:
        fake_addr = [(2, 1, 6, "", ("10.20.30.40", 80))]
        with mock.patch("core.net.socket.getaddrinfo", return_value=fake_addr):
            with self.assertRaises(URLSecurityError):
                validate_public_url("https://evil-rebind.example.com/rss")

    def test_ssrf_allows_public_ip_and_blocks_redirect_to_localhost(self) -> None:
        fake_public = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with mock.patch("core.net.socket.getaddrinfo", return_value=fake_public):
            self.assertEqual(
                validate_public_url("https://example.com/feed.xml"),
                "https://example.com/feed.xml",
            )
            handler = _SafeRedirectHandler(max_redirects=2)
            req = urllib.request.Request("https://example.com/feed.xml")
            with self.assertRaises(URLSecurityError):
                handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1/secret")

    def test_xxe_and_doctype_rejected_in_rss(self) -> None:
        xxe = (
            '<?xml version="1.0"?>'
            '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            "<rss><channel><item><title>&xxe;</title></item></channel></rss>"
        )
        with self.assertRaises(ValueError):
            parse_feed_xml(xxe)

    def test_rss_allow_local_files_false_blocks_filesystem_paths(self) -> None:
        with self.assertRaises(ValueError):
            ingest_rss([str(REPO_ROOT / "examples" / "sample-feed.xml")], allow_local_files=False)

    def test_html_sanitizer_strips_xss_and_unsafe_urls(self) -> None:
        dirty = (
            '<p>Safe <strong>bold</strong> '
            '<a href="https://example.com/ok" onclick="evil()">good link</a> '
            '<a href="javascript:alert(1)">bad link</a> '
            '<script>alert("xss")</script>'
            '<img src="x" onerror="alert(2)" />'
            '<iframe src="https://evil.test"></iframe></p>'
        )
        clean = sanitize_html_fragment(dirty)
        self.assertIn("<strong>bold</strong>", clean)
        self.assertIn('href="https://example.com/ok"', clean)
        self.assertNotIn("onclick", clean)
        self.assertNotIn("javascript:", clean)
        self.assertNotIn("<script", clean)
        self.assertNotIn("alert(", clean)
        self.assertNotIn("<img", clean)
        self.assertNotIn("onerror", clean)
        self.assertNotIn("<iframe", clean)

    def test_unwrap_url_rejects_unsafe_schemes_offline(self) -> None:
        self.assertEqual(unwrap_url("javascript:alert(1)"), "")
        self.assertEqual(unwrap_url("data:text/html,<script>x</script>"), "")
        self.assertEqual(unwrap_url("file:///etc/passwd"), "")
        self.assertEqual(
            unwrap_url("https://www.google.com/url?q=https%3A%2F%2Fexample.org%2Fpost%3Futm_source%3Dx%26id%3D7"),
            "https://example.org/post?id=7",
        )

    def test_render_bundle_sanitizes_untrusted_json_and_supports_offline_mode(self) -> None:
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        bundle = ingest_markdown(md)
        bundle["editions"][0]["stories"][0]["tldr_html"] = (
            'Hello <script>alert(9)</script><img src=x onerror=alert(1)>'
            '<a href="javascript:alert(2)">click</a>'
        )
        bundle["editions"][0]["stories"][0]["links"].append(
            {"index": 99, "label": "Evil", "url": "javascript:alert(3)", "domain": "evil"}
        )

        # Default browser target includes Google Fonts, sanitized HTML
        html_online = render_bundle(bundle, theme_name="new-yorker", target="browser", offline=False)
        self.assertIn("fonts.googleapis.com", html_online)
        self.assertNotIn("<script>alert(9)</script>", html_online)
        self.assertNotIn("onerror=alert(1)", html_online)
        self.assertNotIn("javascript:alert", html_online)

        # Offline browser target omits external Google Fonts completely
        html_offline = render_bundle(bundle, theme_name="new-yorker", target="browser", offline=True)
        self.assertNotIn("fonts.googleapis.com", html_offline)
        self.assertNotIn("fonts.gstatic.com", html_offline)
        self.assertIn('data-broadsheet-target="browser"', html_offline)

        # Sanitizer helper also drops bad link entries
        sanitized = sanitize_bundle_for_render(bundle)
        self.assertTrue(all(lk["url"].startswith(("http://", "https://")) for lk in sanitized["editions"][0]["stories"][0]["links"]))


class TestMCPServer(unittest.TestCase):
    def test_mcp_inprocess_full_workflow_and_security(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=False)

        init_resp = srv.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        )
        self.assertEqual(init_resp["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "broadsheet")

        # Notifications produce None
        self.assertIsNone(srv.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}))

        # Tools list includes schemas and safety annotations
        tools_resp = srv.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = {t["name"]: t for t in tools_resp["result"]["tools"]}
        for expected in (
            "broadsheet_list_themes",
            "broadsheet_ingest_markdown",
            "broadsheet_ingest_rss",
            "broadsheet_render",
            "broadsheet_build",
            "broadsheet_get_issue",
            "broadsheet_profile",
        ):
            self.assertIn(expected, tools)
            self.assertIn("inputSchema", tools[expected])
            self.assertIn("outputSchema", tools[expected])
            self.assertIn("annotations", tools[expected])

        # Build from sample markdown
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        build_resp = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_build",
                    "arguments": {"markdown": md, "theme": "new-yorker", "target": "browser", "offline": True},
                },
            }
        )
        self.assertFalse(build_resp["result"]["isError"])
        sc = build_resp["result"]["structuredContent"]
        issue_id = sc["issue_id"]
        self.assertTrue(issue_id.startswith("issue-"))
        self.assertNotIn("fonts.googleapis.com", sc["html"])
        self.assertGreaterEqual(sc["summary"]["story_count"], 3)

        # Re-render cached issue in dev-digest without re-ingesting
        get_resp = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_get_issue",
                    "arguments": {"issue_id": issue_id, "format": "html", "theme": "dev-digest"},
                },
            }
        )
        self.assertFalse(get_resp["result"]["isError"])
        self.assertIn("Release Index", get_resp["result"]["structuredContent"]["html"])

        # SSRF negative test via MCP tool
        ssrf_resp = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_ingest_rss",
                    "arguments": {"urls": ["http://169.254.169.254/latest/meta-data/"]},
                },
            }
        )
        self.assertTrue(ssrf_resp["result"]["isError"])
        self.assertIn("URLSecurityError", ssrf_resp["result"]["content"][0]["text"])

        # Resources & Prompts
        res_read = srv.handle_message(
            {"jsonrpc": "2.0", "id": 6, "method": "resources/read", "params": {"uri": f"broadsheet://issues/{issue_id}"}}
        )
        self.assertIn("editions", json.loads(res_read["result"]["contents"][0]["text"]))

        prompt_resp = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "prompts/get",
                "params": {"name": "morning-briefing", "arguments": {"theme": "smart-brevity"}},
            }
        )
        self.assertIn("confirmation", prompt_resp["result"]["messages"][0]["content"]["text"].lower())

    def test_mcp_stdio_subprocess_roundtrip(self) -> None:
        requests = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "broadsheet_list_themes", "arguments": {}}}),
            ]
        ) + "\n"
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "mcp_server.py")],
            input=requests,
            text=True,
            capture_output=True,
            timeout=10,
            check=True,
        )
        lines = [json.loads(ln) for ln in proc.stdout.strip().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(lines[1]["id"], 2)
        themes = lines[1]["result"]["structuredContent"]["themes"]
        self.assertEqual(len(themes), 5)

    def test_mcp_remote_mode_blocks_local_writes_and_profile(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=True)
        tools = {t["name"] for t in srv.list_tools()}
        self.assertNotIn("broadsheet_profile", tools)
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        resp = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_build",
                    "arguments": {"markdown": md, "output_path": "/tmp/should_not_write.html"},
                },
            }
        )
        self.assertTrue(resp["result"]["isError"])


class TestOpenAIAndClaudePackaging(unittest.TestCase):
    def test_codex_manifest_strict_limits_and_zip_builder(self) -> None:
        manifest = build_openai_zip.validate_codex_package(REPO_ROOT)
        self.assertLessEqual(len(manifest["interface"]["shortDescription"]), 30)
        self.assertTrue((REPO_ROOT / manifest["interface"]["composerIcon"]).exists())
        self.assertTrue((REPO_ROOT / "PRIVACY.md").exists())
        logo_svg = (REPO_ROOT / manifest["interface"]["logo"]).read_text(encoding="utf-8")
        self.assertIn('width="256"', logo_svg)
        self.assertIn('height="256"', logo_svg)

        with tempfile.TemporaryDirectory() as tmp:
            zip_path = build_openai_zip.build_zip(Path(tmp) / "broadsheet.zip", repo_root=REPO_ROOT)
            self.assertTrue(zip_path.exists())
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertIn(".codex-plugin/plugin.json", names)
                self.assertIn("assets/composer-icon.svg", names)
                self.assertIn("PRIVACY.md", names)
                self.assertIn("skills/broadsheet/scripts/mcp_server.py", names)
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") for n in names))


if __name__ == "__main__":
    unittest.main()
