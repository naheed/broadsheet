"""Security, DNS-rebinding, sanitization, session isolation, MCP Apps UI, HTTP transport, and OpenAI packaging tests."""

from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient  # noqa: E402
from core.net import (  # noqa: E402
    URLSecurityError,
    _SafeRedirectHandler,
    resolve_and_validate_public_url,
    safe_fetch_bytes,
    validate_public_url,
)
from core.originals import KEPT_TOOLS  # noqa: E402
from core.sanitize import sanitize_bundle_for_render, sanitize_html_fragment  # noqa: E402
from core.urls import unwrap_url  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import ingest_rss, parse_feed_xml  # noqa: E402
from mcp_server import (  # noqa: E402
    MCP_APP_MIME,
    MCP_APP_URI,
    BroadsheetMCPServer,
    SlidingWindowRateLimiter,
    TrustedProviderRanges,
    build_http_server,
    extract_client_ip,
    parse_trusted_cidr,
)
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

    def test_dns_rebinding_pins_validated_ip_without_second_lookup(self) -> None:
        # Simulate DNS returning a public IP on first lookup, and 127.0.0.1 if ever queried again!
        calls = {"count": 0}

        def _rebind_getaddrinfo(host, port, *args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                return [(2, 1, 6, "", ("93.184.216.34", port or 80))]
            return [(2, 1, 6, "", ("127.0.0.1", port or 80))]

        connected_targets: list[tuple[str, int]] = []

        class _FakeSock:
            def close(self):
                pass

        def _fake_create_connection(addr, timeout=None, source_address=None):
            connected_targets.append(addr)
            raise OSError("sentinel-stop-after-pin-check")

        with mock.patch("core.net.socket.getaddrinfo", side_effect=_rebind_getaddrinfo):
            with mock.patch("core.net.socket.create_connection", side_effect=_fake_create_connection):
                with self.assertRaises(Exception):
                    safe_fetch_bytes("http://rebind-test.example.com/feed.xml", timeout=5)

        self.assertEqual(calls["count"], 1, "DNS must be resolved exactly once")
        self.assertEqual(connected_targets, [("93.184.216.34", 80)])

    def test_streaming_byte_cap_aborts_oversized_chunked_payload(self) -> None:
        class _FakeResp:
            headers: dict[str, str] = {}

            def __init__(self) -> None:
                self._reads = 0

            def read(self, n: int) -> bytes:
                self._reads += 1
                return b"A" * 4096 if self._reads <= 5 else b""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class _FakeOpener:
            def open(self, req, timeout=None):
                return _FakeResp()

        with mock.patch(
            "core.net.resolve_and_validate_public_url",
            return_value=("https://example.com/big", "example.com", "93.184.216.34"),
        ):
            with mock.patch("core.net.urllib.request.build_opener", return_value=_FakeOpener()):
                with self.assertRaises(URLSecurityError):
                    safe_fetch_bytes("https://example.com/big", max_bytes=8192)

    def test_ssrf_allows_public_ip_and_blocks_redirect_to_localhost(self) -> None:
        fake_public = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with mock.patch("core.net.socket.getaddrinfo", return_value=fake_public):
            clean, host, ip = resolve_and_validate_public_url("https://example.com/feed.xml")
            self.assertEqual(clean, "https://example.com/feed.xml")
            self.assertEqual(host, "example.com")
            self.assertEqual(ip, "93.184.216.34")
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

    def test_build_keeps_a_correction_as_plain_text(self) -> None:
        story = {
            "headline": "Grid deal signed",
            "tldr": "A deal.",
            "correction": "The deal is worth <b>$4 billion</b>, not $40 billion.",
            "sources": [{"url": "https://example.org/a"}],
        }
        out = BroadsheetMCPServer(remote_mode=True)._dispatch_tool("broadsheet_build", {"stories": [story]})
        built = out["bundle"]["editions"][0]["stories"][0]
        self.assertEqual(built["correction"], "The deal is worth $4 billion, not $40 billion.")

    def test_build_keeps_the_period_and_what_was_skipped(self) -> None:
        story = {"headline": "Grid deal signed", "tldr": "A deal.", "sources": [{"url": "https://example.org/a"}]}

        def edition(**extra: object) -> dict:
            out = BroadsheetMCPServer(remote_mode=True)._dispatch_tool("broadsheet_build", {"stories": [story], **extra})
            return out["bundle"]["editions"][0]

        built = edition(
            since="2026-12-20T10:00:00-08:00",
            skipped=[
                {"title": "Half-price <b>plan</b>", "reason": "promotion"},
                {"title": "Unknown reason", "reason": "other"},
                "not an item",
            ],
        )
        self.assertEqual(built["since"], "2026-12-20T18:00:00Z")
        self.assertEqual(built["skipped"], [{"title": "Half-price plan", "reason": "promotion"}])
        for bad in ("last week", "2999-01-01T00:00:00Z", 5):
            self.assertEqual(edition(since=bad)["since"], "")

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
        bundle["editions"][0]["sources"].append(
            {
                "index": "1<img src=x onerror=alert(4)>",
                "story_number": "1<svg onload=alert(5)>",
                "label": "Crafted Source",
                "url": "https://example.org/crafted",
                "domain": "example.org",
            }
        )

        html_online = render_bundle(bundle, theme_name="editorial", target="browser", offline=False)
        self.assertIn("fonts.googleapis.com", html_online)
        self.assertNotIn("<script>alert(9)</script>", html_online)
        self.assertNotIn("onerror=alert(1)", html_online)
        self.assertNotIn("javascript:alert", html_online)

        html_mb = render_bundle(bundle, theme_name="brief", target="browser", offline=True)
        self.assertNotIn("<svg onload=alert(5)>", html_mb)
        self.assertNotIn("onerror=alert(4)", html_mb)

        html_offline = render_bundle(bundle, theme_name="editorial", target="browser", offline=True)
        self.assertNotIn("fonts.googleapis.com", html_offline)
        self.assertNotIn("fonts.gstatic.com", html_offline)
        self.assertNotIn("tailwindcss.min.js", html_offline)
        self.assertIn('data-broadsheet-offline-css="true"', html_offline)
        self.assertIn('data-broadsheet-target="browser"', html_offline)

        sanitized = sanitize_bundle_for_render(bundle)
        self.assertTrue(
            all(lk["url"].startswith(("http://", "https://")) for lk in sanitized["editions"][0]["stories"][0]["links"])
        )
        self.assertTrue(
            all(
                (src.get("story_number") == "" or str(src.get("story_number")).isdigit())
                for src in sanitized["editions"][0]["sources"]
            )
        )


class TestMCPServerAndAppsUI(unittest.TestCase):
    def test_mcp_tool_annotations_and_ui_bindings(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=False)
        tools_resp, _ = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = {t["name"]: t for t in tools_resp["result"]["tools"]}

        # Verify exact readOnlyHint & destructiveHint accuracy
        self.assertTrue(tools["broadsheet_list_themes"]["annotations"]["readOnlyHint"])
        self.assertTrue(tools["broadsheet_get_issue"]["annotations"]["readOnlyHint"])
        for mutating in (
            "broadsheet_ingest_markdown",
            "broadsheet_ingest_rss",
            "broadsheet_render",
            "broadsheet_build",
            "broadsheet_delete_issue",
            "broadsheet_profile",
            "broadsheet_memory",
        ):
            self.assertFalse(tools[mutating]["annotations"]["readOnlyHint"], f"{mutating} must have readOnlyHint=False")
        self.assertTrue(tools["broadsheet_delete_issue"]["annotations"]["destructiveHint"])
        self.assertFalse(tools["broadsheet_build"]["annotations"]["destructiveHint"])

        # Verify profile schema includes priority_sources, gemini_share_url, and last_seen_at
        prof_props = tools["broadsheet_profile"]["inputSchema"]["properties"]["updates"]["properties"]
        self.assertIn("priority_sources", prof_props)
        self.assertIn("gemini_share_url", prof_props)
        self.assertIn("last_seen_at", prof_props)

        # Verify local-only broadsheet_memory roundtrip using temporary file
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"BROADSHEET_MEMORY": str(Path(td) / "mem.json")}):
                cw = srv.call_tool("broadsheet_memory", {"action": "catchup_window"})
                self.assertFalse(cw["isError"])
                self.assertTrue(cw["structuredContent"]["is_first_run"])
                upd = srv.call_tool(
                    "broadsheet_memory",
                    {
                        "action": "update_arc",
                        "title": "Test Arc",
                        "milestone_headline": "Initial shift",
                        "sources": [{"url": "https://example.org/a", "label": "A"}],
                    },
                )
                self.assertFalse(upd["isError"])
                rec = srv.call_tool("broadsheet_memory", {"action": "recall", "query": "Test Arc"})
                self.assertEqual(len(rec["structuredContent"]["story_arcs"]), 1)
                clr = srv.call_tool("broadsheet_memory", {"action": "clear"})
                self.assertTrue(clr["structuredContent"]["cleared"])

        # Verify MCP Apps UI resource binding on magazine tools
        for ui_tool in ("broadsheet_build", "broadsheet_render", "broadsheet_get_issue"):
            meta = tools[ui_tool]["_meta"]
            self.assertEqual(meta["ui"]["resourceUri"], MCP_APP_URI)
            self.assertEqual(meta["openai/outputTemplate"], MCP_APP_URI)

        # Verify MCP Apps UI resource is self-contained (zero external URLs) and valid JS
        ui_res_resp, _ = srv.handle_message(
            {"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": MCP_APP_URI}}
        )
        ui_item = ui_res_resp["result"]["contents"][0]
        self.assertEqual(ui_item["mimeType"], MCP_APP_MIME)
        ui_html = ui_item["text"]
        self.assertNotIn("fonts.googleapis.com", ui_html)
        self.assertNotIn("tailwindcss.min.js", ui_html)
        self.assertIn("ui/notifications/tool-result", ui_html)
        self.assertIn("openai:set_globals", ui_html)

        # Syntax check inline JS with Node
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", ui_html, re.S)
        self.assertTrue(scripts)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
            tf.write(scripts[0])
            js_path = tf.name
        try:
            subprocess.run(["node", "--check", js_path], check=True, capture_output=True)
        finally:
            Path(js_path).unlink(missing_ok=True)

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
        self.assertEqual(len(lines[1]["result"]["structuredContent"]["themes"]), 3)
        self.assertEqual(
            {t["id"] for t in lines[1]["result"]["structuredContent"]["themes"]},
            {"brief", "editorial", "in-depth"},
        )


class TestMCPSessionIsolationAndHTTP(unittest.TestCase):
    def _post_mcp(
        self,
        url: str,
        payload: dict | bytes,
        *,
        session_id: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict, dict]:
        headers = {"Content-Type": "application/json"}
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        if extra_headers:
            headers.update(extra_headers)
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, dict(resp.headers.items()), json.loads(raw) if raw else {}
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8")
            return err.code, dict(err.headers.items()), json.loads(body) if body else {}

    def test_http_stateless_multi_instance_workflow(self) -> None:
        """Default HTTP mode is 100% stateless: works seamlessly across multiple Cloud Run instances."""
        srv1 = BroadsheetMCPServer(remote_mode=True)
        srv2 = BroadsheetMCPServer(remote_mode=True)
        self.assertTrue(srv1.stateless)
        self.assertTrue(srv2.stateless)

        httpd1 = build_http_server(srv1, "127.0.0.1", 0, rate_limit_rpm=200)
        httpd2 = build_http_server(srv2, "127.0.0.1", 0, rate_limit_rpm=200)
        t1 = threading.Thread(target=httpd1.serve_forever, daemon=True)
        t2 = threading.Thread(target=httpd2.serve_forever, daemon=True)
        t1.start()
        t2.start()
        base1 = f"http://127.0.0.1:{httpd1.server_address[1]}"
        base2 = f"http://127.0.0.1:{httpd2.server_address[1]}"

        try:
            # 1) /health advertises stateless mode
            with urllib.request.urlopen(f"{base1}/health", timeout=5) as hr:
                health = json.loads(hr.read().decode("utf-8"))
                self.assertEqual(health["status"], "ok")
                self.assertTrue(health["stateless"])

            # 2) initialize omits Mcp-Session-Id in stateless mode
            st_init, hdr_init, _ = self._post_mcp(
                f"{base1}/mcp",
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            )
            self.assertEqual(st_init, 200)
            self.assertIsNone(hdr_init.get("Mcp-Session-Id"))

            # 3) tools/list exposes exactly the 5 stateless tools, all readOnlyHint=True
            _, _, tools_resp = self._post_mcp(
                f"{base1}/mcp",
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            )
            tools = {t["name"]: t for t in tools_resp["result"]["tools"]}
            self.assertEqual(
                set(tools.keys()),
                {
                    "broadsheet_list_themes",
                    "broadsheet_ingest_markdown",
                    "broadsheet_ingest_rss",
                    "broadsheet_render",
                    "broadsheet_build",
                },
            )
            for name, tool in tools.items():
                self.assertTrue(tool["annotations"]["readOnlyHint"], f"{name} must be readOnlyHint=True in stateless mode")
                self.assertNotIn("session cache", tool["description"].lower())
                self.assertNotIn("cache it", tool["description"].lower())
            self.assertNotIn("output_path", tools["broadsheet_render"]["inputSchema"]["properties"])
            self.assertNotIn("issue_id", tools["broadsheet_render"]["inputSchema"]["properties"])

            # 4) Build on Instance 1 -> returns bundle + MCP Apps UI metadata, zero caching, compact text by default
            md = "# Stateless Pulse\n\n## 1. Multi-Instance Safe\n\n**What's the TL;DR**\nWorks across replicas.\n"
            _, _, build_resp = self._post_mcp(
                f"{base1}/mcp",
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "broadsheet_build", "arguments": {"markdown": md, "theme": "editorial"}},
                },
            )
            self.assertFalse(build_resp["result"]["isError"])
            self.assertFalse(build_resp["result"]["structuredContent"]["cached"])
            self.assertEqual(build_resp["result"]["_meta"]["ui"]["resourceUri"], MCP_APP_URI)
            default_text_obj = json.loads(build_resp["result"]["content"][0]["text"])
            self.assertNotIn("html", default_text_obj)
            self.assertTrue(default_text_obj["external_font_urls"])
            bundle = build_resp["result"]["structuredContent"]["bundle"]

            # 5) Re-render the returned bundle on Instance 2 with offline=True & explicit include_html=True
            _, _, render_resp = self._post_mcp(
                f"{base2}/mcp",
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "broadsheet_render",
                        "arguments": {
                            "bundle": bundle,
                            "theme": "in-depth",
                            "target": "browser",
                            "offline": True,
                            "include_html": True,
                        },
                    },
                },
            )
            self.assertFalse(render_resp["result"]["isError"])
            self.assertEqual(render_resp["result"]["structuredContent"]["theme"], "in-depth")
            self.assertEqual(render_resp["result"]["structuredContent"]["external_font_urls"], [])
            self.assertEqual(render_resp["result"]["structuredContent"]["external_resource_urls"], [])
            explicit_text_obj = json.loads(render_resp["result"]["content"][0]["text"])
            self.assertEqual(explicit_text_obj["external_font_urls"], [])
            self.assertEqual(explicit_text_obj["external_resource_urls"], [])
            self.assertIn("Multi-Instance Safe", explicit_text_obj["html"])
            self.assertNotIn("fonts.googleapis.com", explicit_text_obj["html"])
            self.assertNotIn("fonts.gstatic.com", explicit_text_obj["html"])
            self.assertNotIn("tailwindcss.min.js", explicit_text_obj["html"])

            # 6) GET /mcp returns 405 Method Not Allowed with Allow: POST, DELETE per MCP Streamable HTTP spec
            try:
                urllib.request.urlopen(f"{base1}/mcp", timeout=5)
                self.fail("Expected HTTP 405 on GET /mcp")
            except urllib.error.HTTPError as err:
                self.assertEqual(err.code, 405)
                self.assertEqual(err.headers.get("Allow"), "POST, DELETE")

            # 7) DELETE /mcp is a harmless 204 no-op in stateless mode
            del_req = urllib.request.Request(f"{base1}/mcp", method="DELETE")
            with urllib.request.urlopen(del_req, timeout=5) as dr:
                self.assertEqual(dr.status, 204)
        finally:
            httpd1.shutdown()
            httpd1.server_close()
            httpd2.shutdown()
            httpd2.server_close()

    def test_http_cross_user_session_isolation_delete_and_stateless_fallback(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=True, stateless=False, session_ttl_seconds=60)
        httpd = build_http_server(srv, "127.0.0.1", 0, rate_limit_rpm=200)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        mcp_url = f"{base}/mcp"

        try:
            # User A initializes session A and builds a private issue
            st_a, hdr_a, _ = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            )
            self.assertEqual(st_a, 200)
            sid_a = hdr_a.get("Mcp-Session-Id")
            self.assertTrue(sid_a)

            md_a = "# Private A\n\n## 1. User A Secret Strategy\n\n**What's the TL;DR**\nOnly User A may see this.\n"
            st_b1, _, res_a = self._post_mcp(
                mcp_url,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "broadsheet_build", "arguments": {"markdown": md_a, "theme": "editorial"}},
                },
                session_id=sid_a,
            )
            self.assertEqual(st_b1, 200)
            self.assertFalse(res_a["result"]["isError"])
            issue_a_id = res_a["result"]["structuredContent"]["issue_id"]
            self.assertTrue(res_a["result"]["structuredContent"]["cached"])

            # User B initializes a separate session B
            _, hdr_b, _ = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            )
            sid_b = hdr_b.get("Mcp-Session-Id")
            self.assertTrue(sid_b)
            self.assertNotEqual(sid_a, sid_b)

            # User B MUST NOT see User A's issue via latest, explicit issue_id, resources/list, or resources/read
            _, _, b_latest = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "broadsheet_get_issue", "arguments": {"issue_id": "latest"}}},
                session_id=sid_b,
            )
            self.assertTrue(b_latest["result"]["isError"])

            _, _, b_direct = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "broadsheet_get_issue", "arguments": {"issue_id": issue_a_id}}},
                session_id=sid_b,
            )
            self.assertTrue(b_direct["result"]["isError"])

            _, _, b_res_list = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 4, "method": "resources/list"},
                session_id=sid_b,
            )
            b_uris = [r["uri"] for r in b_res_list["result"]["resources"]]
            self.assertNotIn(f"broadsheet://issues/{issue_a_id}", b_uris)
            self.assertIn(MCP_APP_URI, b_uris)

            _, _, b_res_read = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": f"broadsheet://issues/{issue_a_id}"}},
                session_id=sid_b,
            )
            self.assertIn("error", b_res_read)

            # Stateless request without Mcp-Session-Id builds cleanly without caching or leaking User A
            _, _, stateless = self._post_mcp(
                mcp_url,
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "broadsheet_build", "arguments": {"markdown": md_a, "theme": "brief"}},
                },
            )
            self.assertFalse(stateless["result"]["isError"])
            self.assertFalse(stateless["result"]["structuredContent"]["cached"])

            # DELETE /mcp terminates User A's session completely
            del_req = urllib.request.Request(mcp_url, headers={"Mcp-Session-Id": sid_a}, method="DELETE")
            with urllib.request.urlopen(del_req, timeout=5) as del_resp:
                self.assertEqual(del_resp.status, 204)

            st_after, _, _ = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 7, "method": "tools/list"},
                session_id=sid_a,
            )
            self.assertEqual(st_after, 404)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_http_stateful_session_ttl_expiry(self) -> None:
        """Expired sessions cannot access previously cached issues."""
        import time as _time

        srv = BroadsheetMCPServer(remote_mode=True, stateless=False, session_ttl_seconds=1)
        httpd = build_http_server(srv, "127.0.0.1", 0, rate_limit_rpm=200)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        mcp_url = f"http://127.0.0.1:{httpd.server_address[1]}/mcp"
        try:
            st, hdr, _ = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            )
            self.assertEqual(st, 200)
            sid = hdr["Mcp-Session-Id"]

            md = "# Ephemeral\n\n## 1. Expires Soon\n\n**What's the TL;DR**\nShort TTL.\n"
            st_b, _, res_b = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "broadsheet_build", "arguments": {"markdown": md}}},
                session_id=sid,
            )
            self.assertEqual(st_b, 200)
            self.assertTrue(res_b["result"]["structuredContent"]["cached"])

            # Advance clock past TTL
            future_time = _time.monotonic() + 10.0
            with mock.patch("mcp_server.time.monotonic", return_value=future_time):
                st_exp, _, exp_body = self._post_mcp(
                    mcp_url,
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "broadsheet_get_issue", "arguments": {"issue_id": "latest"}},
                    },
                    session_id=sid,
                )
            self.assertEqual(st_exp, 404)
            self.assertEqual(exp_body["error"]["code"], -32001)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_http_trusted_proxy_spoofed_xff_cannot_evade_rate_limit(self) -> None:
        """Spoofing leftmost X-Forwarded-For values must NOT bypass per-IP rate limits."""
        # Direct unit checks for extract_client_ip
        self.assertEqual(
            extract_client_ip("10.0.0.5", "1.1.1.1, 203.0.113.9", trust_proxy=False),
            "10.0.0.5",
        )
        self.assertEqual(
            extract_client_ip("10.0.0.5", "1.1.1.1, 203.0.113.9", trust_proxy=True, trusted_proxy_hops=1),
            "203.0.113.9",
        )
        self.assertEqual(
            extract_client_ip("10.0.0.5", "9.9.9.9, 198.51.100.7, 10.0.0.1", trust_proxy=True, trusted_proxy_hops=2),
            "198.51.100.7",
        )

        # Live HTTP server behind 1 trusted reverse proxy (Cloud Run / GFE)
        srv = BroadsheetMCPServer(remote_mode=True)
        httpd = build_http_server(
            srv,
            "127.0.0.1",
            0,
            rate_limit_rpm=2,
            trust_proxy=True,
            trusted_proxy_hops=1,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        mcp_url = f"http://127.0.0.1:{httpd.server_address[1]}/mcp"
        try:
            # Same real caller 203.0.113.9 rotates spoofed leftmost XFF IPs -> still hits 429 on 3rd request!
            spoofed_headers = [
                {"X-Forwarded-For": "1.1.1.1, 203.0.113.9"},
                {"X-Forwarded-For": "2.2.2.2, 203.0.113.9"},
                {"X-Forwarded-For": "3.3.3.3, 4.4.4.4, 203.0.113.9"},
            ]
            st1, _, _ = self._post_mcp(mcp_url, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, extra_headers=spoofed_headers[0])
            st2, _, _ = self._post_mcp(mcp_url, {"jsonrpc": "2.0", "id": 2, "method": "ping"}, extra_headers=spoofed_headers[1])
            st3, hdr3, _ = self._post_mcp(mcp_url, {"jsonrpc": "2.0", "id": 3, "method": "ping"}, extra_headers=spoofed_headers[2])
            self.assertEqual(st1, 200)
            self.assertEqual(st2, 200)
            self.assertEqual(st3, 429)
            self.assertIn("Retry-After", hdr3)

            # Independent real client 198.51.100.42 is unaffected
            st_other, _, _ = self._post_mcp(
                mcp_url,
                {"jsonrpc": "2.0", "id": 4, "method": "ping"},
                extra_headers={"X-Forwarded-For": "3.3.3.3, 198.51.100.42"},
            )
            self.assertEqual(st_other, 200)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_http_concurrency_overload_and_malformed_requests(self) -> None:
        """Exceeding concurrent request cap returns 503 + Retry-After; bad JSON & empty bodies fail cleanly."""
        srv = BroadsheetMCPServer(remote_mode=True)
        httpd = build_http_server(srv, "127.0.0.1", 0, rate_limit_rpm=200, max_concurrent=1)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        mcp_url = f"{base}/mcp"
        try:
            # 1) Concurrency overload -> 503 Service Unavailable + Retry-After
            entered = threading.Event()
            release = threading.Event()
            orig_handle = srv.handle_message

            def slow_handle(payload, *, session_id=None):
                entered.set()
                release.wait(timeout=5)
                return orig_handle(payload, session_id=session_id)

            results: dict[str, tuple[int, dict, dict]] = {}
            with mock.patch.object(srv, "handle_message", side_effect=slow_handle):
                t_first = threading.Thread(
                    target=lambda: results.__setitem__(
                        "first", self._post_mcp(mcp_url, {"jsonrpc": "2.0", "id": 1, "method": "ping"})
                    ),
                    daemon=True,
                )
                t_first.start()
                self.assertTrue(entered.wait(timeout=3), "First request did not enter handler")

                st_over, hdr_over, body_over = self._post_mcp(
                    mcp_url, {"jsonrpc": "2.0", "id": 2, "method": "ping"}
                )
                release.set()
                t_first.join(timeout=3)

            self.assertEqual(st_over, 503)
            self.assertEqual(hdr_over.get("Retry-After"), "2")
            self.assertIn("overloaded", body_over["error"].lower())
            self.assertEqual(results["first"][0], 200)

            # The server sends a reply just before it frees that request's slot, so with one slot the next
            # request can still be refused for a moment.
            def post_when_free(url, body):
                deadline = time.monotonic() + 3
                while True:
                    reply = self._post_mcp(url, body)
                    if reply[0] != 503 or time.monotonic() > deadline:
                        return reply
                    time.sleep(0.01)

            # 2) Malformed JSON -> 400 + JSON-RPC -32700
            st_bad, _, bad_body = post_when_free(mcp_url, b"{not valid json")
            self.assertEqual(st_bad, 400)
            self.assertEqual(bad_body["error"]["code"], -32700)

            # 3) Empty body -> 413
            st_empty, _, _ = post_when_free(mcp_url, b"")
            self.assertEqual(st_empty, 413)

            # 4) Wrong route -> 404
            st_404, _, _ = post_when_free(f"{base}/wrong", {"jsonrpc": "2.0", "id": 3, "method": "ping"})
            self.assertEqual(st_404, 404)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_http_trusted_provider_ip_gets_higher_limit_and_unknown_ip_stays_limited(self) -> None:
        """Readers sharing one assistant IP are not throttled at the unknown-caller limit."""
        srv = BroadsheetMCPServer(remote_mode=True)
        with mock.patch.dict(os.environ, {"BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS": "198.51.100.0/24"}):
            httpd = build_http_server(
                srv, "127.0.0.1", 0, rate_limit_rpm=30, trusted_rate_limit_rpm=120, trust_proxy=True
            )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        mcp_url = f"http://127.0.0.1:{httpd.server_address[1]}/mcp"

        def statuses(xff: str, count: int) -> list[int]:
            ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
            return [self._post_mcp(mcp_url, ping, extra_headers={"X-Forwarded-For": xff})[0] for _ in range(count)]

        try:
            # Built-in Anthropic and Google ranges, plus one the operator added
            for provider_ip in ("160.79.104.10", "142.250.88.10", "198.51.100.10"):
                self.assertEqual(statuses(provider_ip, 100), [200] * 100, provider_ip)
            # The higher limit is still a limit
            self.assertEqual(statuses("160.79.104.10", 21), [200] * 20 + [429])
            # Unknown caller: still 30 a minute
            self.assertEqual(statuses("203.0.113.9", 31), [200] * 30 + [429])
            # Claiming a provider IP on the left of the header does not help
            self.assertEqual(statuses("160.79.104.10, 203.0.113.9", 1), [429])
            # Nor does sending it as a separate header line before the proxy's own
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=5)
            body = b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}'
            conn.putrequest("POST", "/mcp")
            conn.putheader("Content-Length", str(len(body)))
            conn.putheader("X-Forwarded-For", "160.79.104.11")
            conn.putheader("X-Forwarded-For", "203.0.113.9")
            conn.endheaders(body)
            self.assertEqual(conn.getresponse().status, 429)
            conn.close()
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_trusted_provider_ranges_refresh_and_reject_bad_lists(self) -> None:
        url = "https://openai.com/chatgpt-connectors.json"
        good = json.dumps(
            {
                "creationTime": "2026-12-01T00:00:00.000000",
                "prefixes": [{"ipv4Prefix": "198.51.100.0/28"}, {"ipv6Prefix": "2001:db8:1::/64"}],
            }
        )
        ranges = TrustedProviderRanges(urls=[url])
        self.assertFalse(ranges.contains("198.51.100.5"))
        with mock.patch("mcp_server.safe_fetch_text", return_value=good):
            ranges.refresh()
        for ip in ("198.51.100.5", "2001:db8:1::5", "::ffff:198.51.100.5", "160.79.104.1"):
            self.assertTrue(ranges.contains(ip), ip)
        for ip in ("198.51.100.16", "203.0.113.9", "unknown", ""):
            self.assertFalse(ranges.contains(ip), ip)

        # A failed, empty, malformed or trust-everyone list keeps the last good copy
        too_broad = json.dumps({"prefixes": [{"ipv4Prefix": "0.0.0.0/0"}]})
        for bad in (URLSecurityError("offline"), ['{"prefixes": []}'], ["<html>"], [too_broad]):
            with mock.patch("mcp_server.safe_fetch_text", side_effect=bad), mock.patch("sys.stderr"):
                ranges.refresh()
            self.assertTrue(ranges.contains("198.51.100.5"))
            self.assertFalse(ranges.contains("203.0.113.9"))

        # An operator typo stops the server at startup
        for bad_cidr in ("0.0.0.0/0", "::/0", "not-an-ip", "198.51.100.5/24"):
            with self.assertRaises(ValueError):
                parse_trusted_cidr(bad_cidr)

    def test_provider_range_refresh_runs_once_when_due(self) -> None:
        release = threading.Event()
        fetched = threading.Event()

        def slow_fetch(*_args, **_kwargs) -> str:
            fetched.set()
            release.wait(5)
            return '{"prefixes": [{"ipv4Prefix": "198.51.100.0/28"}]}'

        ranges = TrustedProviderRanges(urls=["https://openai.com/chatgpt-connectors.json"])
        with mock.patch("mcp_server.safe_fetch_text", side_effect=slow_fetch) as fetch:
            ranges.refresh_if_due()
            self.assertTrue(fetched.wait(5))
            ranges.refresh_if_due()  # already running
            release.set()
            deadline = time.monotonic() + 5
            while not ranges.contains("198.51.100.5") and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(ranges.contains("198.51.100.5"))
            ranges.refresh_if_due()  # not due for another day
            self.assertEqual(fetch.call_count, 1)

    def test_http_rate_limiter_and_domain_verification_token(self) -> None:
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
        self.assertTrue(limiter.allow("1.2.3.4", now=100.0)[0])
        self.assertTrue(limiter.allow("1.2.3.4", now=101.0)[0])
        ok, retry = limiter.allow("1.2.3.4", now=102.0)
        self.assertFalse(ok)
        self.assertGreaterEqual(retry, 1)

        with mock.patch.dict(
            os.environ,
            {
                "BROADSHEET_VERIFY_PATH": "/.well-known/openai-apps-challenge",
                "BROADSHEET_VERIFY_TOKEN": "tok_verify_12345",
            },
        ):
            srv = BroadsheetMCPServer(remote_mode=True)
            httpd = build_http_server(srv, "127.0.0.1", 0, rate_limit_rpm=2)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/.well-known/openai-apps-challenge", timeout=5
                ) as r:
                    self.assertEqual(r.status, 200)
                    self.assertEqual(r.read().decode("utf-8"), "tok_verify_12345")

                # Trigger 429 on 3rd POST
                for i in range(2):
                    st, _, _ = self._post_mcp(
                        f"http://127.0.0.1:{port}/mcp", {"jsonrpc": "2.0", "id": i + 1, "method": "ping"}
                    )
                    self.assertEqual(st, 200)
                st3, hdr3, _ = self._post_mcp(
                    f"http://127.0.0.1:{port}/mcp", {"jsonrpc": "2.0", "id": 3, "method": "ping"}
                )
                self.assertEqual(st3, 429)
                self.assertIn("Retry-After", hdr3)
            finally:
                httpd.shutdown()
                httpd.server_close()


class TestHostedToolContract(unittest.TestCase):
    UID = "reader_0001"
    SCOPES = frozenset({"broadsheet:read", "broadsheet:write"})

    def _server(self) -> BroadsheetMCPServer:
        return BroadsheetMCPServer(
            remote_mode=True,
            cloud_memory=FirestoreMemoryStore(InMemoryFirestoreClient()),
            editor_mode="off",
            read_articles=False,
            keep_originals=True,
        )

    def test_every_tool_refuses_a_field_it_does_not_have(self) -> None:
        srv = self._server()
        for tool in srv.list_tools(auth_uid=self.UID, auth_scopes=self.SCOPES):
            res = srv.call_tool(tool["name"], {"made_up": 1}, auth_uid=self.UID, auth_scopes=self.SCOPES)
            self.assertTrue(res["isError"], tool["name"])
            self.assertIn("doesn't take: made_up", res["content"][0]["text"])

    def test_fields_left_out_of_hosted_schemas_still_work(self) -> None:
        args = {"markdown": "## 1. A headline\n**What's the TL;DR**\nIt happened.", "source_kind": "gmail", "target": "browser"}
        res = self._server().call_tool("broadsheet_build", args, auth_uid=self.UID, auth_scopes=self.SCOPES)
        self.assertFalse(res["isError"], res["content"][0]["text"])

    def test_descriptions_name_the_inputs_and_what_is_saved(self) -> None:
        srv = self._server()
        srv.read_articles = True
        tools = {t["name"]: t for t in srv.list_tools(auth_uid=self.UID, auth_scopes=self.SCOPES)}
        build = tools["broadsheet_build"]
        for source in ("stories", "markdown", "rss_urls", "topic_pack"):
            self.assertIn(f"`{source}`", build["description"])
            self.assertIn(source, build["inputSchema"]["properties"])
        for name in ("broadsheet_build", "broadsheet_ingest_markdown", "broadsheet_ingest_rss"):
            self.assertIn("library that all readers share", tools[name]["description"])
            self.assertIn("kept in the reader's account for 90 days", tools[name]["description"])
            self.assertTrue(tools[name]["annotations"]["openWorldHint"])

    def test_gmail_question_says_passages_are_kept_only_when_they_are(self) -> None:
        srv = self._server()
        for keep in (False, True):
            srv.keep_originals = keep
            guide = srv.call_tool("broadsheet_catchup_state", {}, auth_uid=self.UID, auth_scopes=self.SCOPES)["structuredContent"]["gmail_choice"]
            self.assertEqual("Broadsheet keeps the passages it uses for 90 days." in guide, keep)
            self.assertIn("updates={'use_gmail': true or false}", guide)


class TestOpenAIAndClaudePackaging(unittest.TestCase):
    def test_sample_feeds_have_a_page_for_every_story(self) -> None:
        samples = REPO_ROOT / "docs" / "try" / "samples"
        for url in build_openai_zip.SAMPLE_FEEDS:
            items = parse_feed_xml((samples / url.rsplit("/", 1)[1]).read_text(encoding="utf-8"))
            self.assertEqual(len(items), 2)
            for item in items:
                self.assertTrue((samples / item["url"].rsplit("/", 1)[1]).is_file(), item["url"])

    def test_codex_manifest_and_both_zip_modes(self) -> None:
        manifest = build_openai_zip.validate_codex_package(REPO_ROOT)
        self.assertTrue(manifest["author"]["name"].strip())
        self.assertLessEqual(len(manifest["interface"]["shortDescription"]), 30)
        self.assertTrue((REPO_ROOT / manifest["interface"]["composerIcon"]).exists())
        self.assertTrue((REPO_ROOT / "PRIVACY.md").exists())
        self.assertTrue((REPO_ROOT / "TERMS.md").exists())
        self.assertTrue((REPO_ROOT / "docs" / "SECURITY.md").exists())
        for field, size in (("logo", 1024), ("composerIcon", 512)):
            header = (REPO_ROOT / manifest["interface"][field]).read_bytes()[:24]
            self.assertTrue(header.startswith(b"\x89PNG"), field)
            self.assertEqual((int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")), (size, size))

        with tempfile.TemporaryDirectory() as tmp:
            # 1) Local ZIP
            local_zip = build_openai_zip.build_zip(Path(tmp) / "local.zip", repo_root=REPO_ROOT)
            with zipfile.ZipFile(local_zip, "r") as zf:
                names = set(zf.namelist())
                self.assertIn(".codex-plugin/plugin.json", names)
                self.assertIn("assets/icon-512.png", names)
                self.assertIn("PRIVACY.md", names)
                self.assertIn("TERMS.md", names)
                self.assertIn("docs/SECURITY.md", names)
                self.assertIn("skills/broadsheet/assets/mcp_app/magazine.html", names)
                self.assertNotIn(".mcp.json", names)
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") for n in names))

            # 2) Remote MCP ZIP MUST reject missing --demo-url by default
            with self.assertRaises(RuntimeError):
                build_openai_zip.build_zip(
                    Path(tmp) / "missing_demo.zip",
                    repo_root=REPO_ROOT,
                    mcp_url="https://mcp.broadsheet.example/mcp/v2",
                )

            # Dry-run escape hatch still works when explicitly opted in
            dry_zip = build_openai_zip.build_zip(
                Path(tmp) / "dry.zip",
                repo_root=REPO_ROOT,
                mcp_url="https://mcp.broadsheet.example/mcp/v2",
                allow_missing_demo=True,
            )
            self.assertTrue(dry_zip.exists())

            # An address without sign-in lacks the tools that the test cases use
            with self.assertRaises(RuntimeError):
                build_openai_zip.build_zip(
                    Path(tmp) / "no_sign_in.zip",
                    repo_root=REPO_ROOT,
                    mcp_url="https://mcp.broadsheet.example/mcp",
                    demo_url="https://example.com/demo.mp4",
                )

            # 3) Complete Remote MCP OpenAI Directory ZIP
            remote_zip = build_openai_zip.build_zip(
                Path(tmp) / "remote.zip",
                repo_root=REPO_ROOT,
                mcp_url="https://mcp.broadsheet.example/mcp/v2",
                demo_url="https://example.com/demo.mp4",
            )
            with zipfile.ZipFile(remote_zip, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("mcp.json", names)
                mcp_cfg = json.loads(zf.read("mcp.json").decode("utf-8"))
                self.assertEqual(mcp_cfg["mcpServers"]["broadsheet"]["url"], "https://mcp.broadsheet.example/mcp/v2")
                self.assertEqual(
                    mcp_cfg["mcpServers"]["broadsheet"]["extensions"]["com.openai"]["auth"]["type"],
                    "oauth",
                )
                pkg_manifest = json.loads(zf.read("plugin.json").decode("utf-8"))
                # The Agent Plugins layout finds skills and servers by itself, and holds the listing under OpenAI's settings.
                self.assertEqual(
                    [pkg_manifest["$schema"], mcp_cfg["$schema"]],
                    [f"https://agent-plugins.org/schemas/1.0.0/{kind}.schema.json" for kind in ("plugin", "mcp")],
                )
                self.assertEqual(mcp_cfg["mcpServers"]["broadsheet"]["type"], "streamable-http")
                self.assertFalse({"interface", "skills", "mcpServers"} & set(pkg_manifest))
                self.assertEqual(pkg_manifest["extensions"]["com.openai"]["interface"], manifest["interface"])
                for icon in ("logo", "composerIcon"):
                    self.assertIn(manifest["interface"][icon].removeprefix("./"), names)
                review = pkg_manifest["extensions"]["com.openai"]["review"]
                self.assertNotIn("annotation_justifications", review)
                self.assertEqual(review["demo_recording_url"], "https://example.com/demo.mp4")
                self.assertEqual(review["commerce"], False)
                self.assertNotIn("free", review["commerce_description"].lower())

            # 4) Primary Hosted MCP v2 ZIP (/mcp/v2 -> auth.type=oauth + OAuth v2 release notes)
            remote_v2_zip = build_openai_zip.build_zip(
                Path(tmp) / "remote_v2.zip",
                repo_root=REPO_ROOT,
                mcp_url="https://broadsheet-mcp.cloud.run/mcp/v2",
                demo_url="https://example.com/demo-v2.mp4",
            )
            with zipfile.ZipFile(remote_v2_zip, "r") as zf:
                mcp_v2_cfg = json.loads(zf.read("mcp.json").decode("utf-8"))
                self.assertEqual(
                    mcp_v2_cfg["mcpServers"]["broadsheet"]["url"],
                    "https://broadsheet-mcp.cloud.run/mcp/v2",
                )
                self.assertEqual(
                    mcp_v2_cfg["mcpServers"]["broadsheet"]["extensions"]["com.openai"]["auth"]["type"],
                    "oauth",
                )
                pkg_v2_manifest = json.loads(zf.read("plugin.json").decode("utf-8"))
                notes = pkg_v2_manifest["extensions"]["com.openai"]["publication"]["release_notes"]
                self.assertIn("Sign in with Google", notes)
                auth = mcp_v2_cfg["mcpServers"]["broadsheet"]["extensions"]["com.openai"]["auth"]
                self.assertEqual(auth["authorizationUrl"], "https://broadsheet-mcp.cloud.run/oauth/authorize")
                self.assertEqual(auth["tokenUrl"], "https://broadsheet-mcp.cloud.run/oauth/token")
                self.assertEqual(auth["registrationUrl"], "https://broadsheet-mcp.cloud.run/oauth/register")
                self.assertEqual(auth["client"], {"mode": "dcr"})
                # The hosted submission carries its own skill, and none of the local scripts.
                self.assertEqual(
                    set(zf.namelist()),
                    {
                        "plugin.json",
                        "mcp.json",
                        "skills/broadsheet/SKILL.md",
                        "assets/logo.png",
                        "assets/icon-512.png",
                        "LICENSE",
                    },
                )
                skill = zf.read("skills/broadsheet/SKILL.md").decode("utf-8")
                self.assertIn("If Gmail isn't connected, continue without it", skill)

            with zipfile.ZipFile(remote_zip, "r") as zf:
                pkg_manifest = json.loads(zf.read("plugin.json").decode("utf-8"))
                review = pkg_manifest["extensions"]["com.openai"]["review"]

                # Exact OpenAI review.test_cases schema checks
                remote_srv = BroadsheetMCPServer(
                    remote_mode=True,
                    cloud_memory=FirestoreMemoryStore(InMemoryFirestoreClient()),
                    keep_originals=True,
                )
                remote_tools = remote_srv.list_tools(
                    auth_uid="reviewer_0001", auth_scopes=frozenset({"broadsheet:read", "broadsheet:write"})
                )
                exposed_tool_names = {t["name"] for t in remote_tools}
                self.assertEqual(len(exposed_tool_names), 17)
                self.assertTrue(set(re.findall(r"broadsheet_[a-z_]+", skill)) <= exposed_tool_names)
                hints = {t["name"]: t["annotations"] for t in remote_tools}
                for name in KEPT_TOOLS:
                    self.assertFalse(hints[name]["readOnlyHint"], f"{name} keeps a copy, so it isn't read-only")
                for name in ("broadsheet_commit_issue", "broadsheet_profile"):
                    self.assertTrue(hints[name]["destructiveHint"], f"{name} can delete stories")
                for tool in remote_tools:
                    ann = tool["annotations"]
                    for hint in ("readOnlyHint", "destructiveHint", "openWorldHint"):
                        self.assertIsInstance(ann.get(hint), bool, f"{tool['name']} missing boolean {hint}")
                    self.assertIn("outputSchema", tool, f"{tool['name']} missing outputSchema")

                positives = review["test_cases"]["positive"]
                negatives = review["test_cases"]["negative"]
                self.assertEqual(len(positives), 5)
                self.assertEqual(len(negatives), 3)
                for case in positives:
                    self.assertEqual(
                        set(case.keys()),
                        {"description", "prompt", "tools_triggered", "expected_behavior"},
                    )
                    self.assertIsInstance(case["tools_triggered"], str)
                    for tool_name in case["tools_triggered"].split(", "):
                        self.assertIn(tool_name, exposed_tool_names)
                    self.assertTrue(case["expected_behavior"].strip())
                for case in negatives:
                    self.assertEqual(
                        set(case.keys()),
                        {"description", "prompt"},
                    )
                    self.assertTrue(case["description"].strip())

                # Codex listing interface must not name rival assistants
                iface_blob = json.dumps(pkg_manifest["extensions"]["com.openai"]["interface"])
                for forbidden in ("Gemini", "Claude", "Antigravity", "Perplexity"):
                    self.assertNotIn(forbidden, iface_blob)

    def test_anthropic_directory_subfolder_lint_compliance(self) -> None:
        """Verify claude-directory-plugin/ meets Anthropic's strict community directory rules."""
        plugin_dir = REPO_ROOT / "claude-directory-plugin"
        self.assertTrue(plugin_dir.is_dir())
        self.assertFalse((plugin_dir / ".mcp.json").exists(), ".mcp.json triggers Anthropic settings-file lint")

        manifest = json.loads((plugin_dir / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "broadsheet")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertNotIn("mcpServers", manifest)
        self.assertNotIn("userConfig", manifest)
        self.assertEqual(manifest["icon"], "./.claude-plugin/icon.png")
        # The same addresses as the approved 1.7.6. Adding one can get a new version refused.
        repo_url = "https://github.com/naheed/broadsheet"
        self.assertEqual(
            set(re.findall(r"https?://[^\"\s]+", json.dumps(manifest))),
            {
                "https://github.com/naheed",
                repo_url,
                f"{repo_url}/issues",
                f"{repo_url}/tree/main/claude-directory-plugin",
                f"{repo_url}/blob/main/claude-directory-plugin/README.md",
                f"{repo_url}/blob/main/PRIVACY.md",
                f"{repo_url}/blob/main/TERMS.md",
            },
        )
        self.assertTrue((plugin_dir / ".claude-plugin" / "icon.png").is_file())

        allowed_suffixes = {".md", ".json", ".png"}
        non_image_bytes = 0
        for p in sorted(plugin_dir.rglob("*")):
            if not p.is_file():
                continue
            if p.name != "LICENSE":
                self.assertIn(p.suffix.lower(), allowed_suffixes, f"Disallowed file type in Anthropic bundle: {p}")
            raw = p.read_bytes()
            if p.suffix.lower() == ".png":
                self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertNotIn(b"PK\x03\x04", raw)
                continue
            non_image_bytes += len(raw)
            self.assertNotIn(b"\x00", raw, f"NUL byte found in {p}")
            text = raw.decode("utf-8")
            self.assertFalse(text.startswith("#!"), f"Shebang found in {p}")
            self.assertNotIn("${", text, f"Template variable found in {p}")
            self.assertNotIn("&#", text, f"HTML character entity found in {p}")
            lower = text.lower()
            for banned in (
                ".mcp.json",
                "claude.md",
                "broadsheet-mcp.cloud.run",
                "/mcp",
                "curl ",
                "wget ",
                "python3 ",
                "npx ",
                "npm ",
                "| sh",
                "| bash",
                "pass --",
                "token",
                "secret",
                "bearer",
                "credential",
                "password",
                "sessionstart",
                "--allowedtools",
            ):
                self.assertNotIn(banned, lower, f"Risky directory lint pattern {banned!r} found in {p}")
            if p.suffix.lower() == ".md":
                self.assertNotIn("```", text, f"Fenced code block found in {p}")
                self.assertNotIn("~~~", text, f"Fenced code block found in {p}")
                self.assertIsNone(re.search(r"(?m)^    \S", text), f"Indented code block found in {p}")
                self.assertNotIn("http://", lower, f"URL scheme in markdown file {p}")
                self.assertNotIn("https://", lower, f"URL scheme in markdown file {p}")
                self.assertIsNone(
                    re.search(r"(?i)\b(window|document|location)\.", text),
                    f"Property-like dotted word found in {p}",
                )
                # The directory scan can read a dotted name, such as a .md file name, as a new web address.
                self.assertEqual(
                    re.findall(r"[\w-]+\.[A-Za-z][\w-]*", text), [], f"Address-like dotted name found in {p}"
                )
            if "skills" in p.relative_to(plugin_dir).parts:
                self.assertNotIn("http://", lower, f"URL scheme in skill file {p}")
                self.assertNotIn("https://", lower, f"URL scheme in skill file {p}")

        self.assertLess(non_image_bytes, 500 * 1024, "Non-image files must stay under 500 KiB total")

        # Validate SKILL.md frontmatter limits and README word count
        skill_text = (plugin_dir / "skills" / "broadsheet" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: broadsheet", skill_text)
        readme_text = (plugin_dir / "README.md").read_text(encoding="utf-8")
        prose = re.sub(r"```.*?```", "", readme_text, flags=re.S)
        self.assertGreaterEqual(len(prose.split()), 40)

    def test_google_connected_apps_compliance(self) -> None:
        """Verify Google Connected Apps Platform (Gemini & Search) Phase 1 requirements."""
        # 1) initialize returns concise, policy-safe server instructions
        srv = BroadsheetMCPServer(remote_mode=True)
        init_resp, _ = srv.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}
        )
        instructions = init_resp["result"].get("instructions", "")
        self.assertTrue(instructions.strip(), "initialize response must include server instructions")
        self.assertEqual(init_resp["result"]["protocolVersion"], "2025-11-25")
        for forbidden in ("gmail", "claude", "chatgpt", "VERY IMPORTANT", "CRITICAL"):
            self.assertNotIn(forbidden.lower(), instructions.lower())

        # 2) /mcp/v1 path versioning + /.well-known/google-connected-apps coexisting with OpenAI verification
        with mock.patch.dict(
            os.environ,
            {
                "BROADSHEET_VERIFY_PATH": "/.well-known/openai-apps-challenge",
                "BROADSHEET_VERIFY_TOKEN": "openai_tok_abc",
                "BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS": "google_tok_1, google_tok_2",
            },
        ):
            httpd = build_http_server(srv, "127.0.0.1", 0, rate_limit_rpm=50)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{port}"
            try:
                with urllib.request.urlopen(f"{base}/.well-known/google-connected-apps", timeout=5) as gr:
                    self.assertEqual(gr.status, 200)
                    self.assertIn("application/json", gr.headers.get("Content-Type", ""))
                    self.assertEqual(
                        json.loads(gr.read().decode("utf-8")),
                        {"verification_tokens": ["google_tok_1", "google_tok_2"]},
                    )
                with urllib.request.urlopen(f"{base}/.well-known/openai-apps-challenge", timeout=5) as orsp:
                    self.assertEqual(orsp.status, 200)
                    self.assertEqual(orsp.read().decode("utf-8"), "openai_tok_abc")

                # POST /mcp/v1 initialize works identically to /mcp
                req = urllib.request.Request(
                    f"{base}/mcp/v1",
                    data=json.dumps({"jsonrpc": "2.0", "id": 9, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as vr:
                    self.assertEqual(vr.status, 200)
                    v_body = json.loads(vr.read().decode("utf-8"))
                    self.assertEqual(v_body["result"]["instructions"], instructions)

                # GET /mcp/v1 returns 405 with Allow: POST, DELETE
                try:
                    urllib.request.urlopen(f"{base}/mcp/v1", timeout=5)
                    self.fail("Expected 405 on GET /mcp/v1")
                except urllib.error.HTTPError as err:
                    self.assertEqual(err.code, 405)
                    self.assertEqual(err.headers.get("Allow"), "POST, DELETE")

                # /health advertises both /mcp and /mcp/v1
                with urllib.request.urlopen(f"{base}/health", timeout=5) as hr:
                    h_body = json.loads(hr.read().decode("utf-8"))
                    self.assertIn("/mcp/v1", h_body["mcp_endpoints"])
            finally:
                httpd.shutdown()
                httpd.server_close()

        # 3) magazine.html honors Connected Apps UI rules (no <select>, no 100vh, TextContent fallback, size-changed, external arrow)
        ui_html = (REPO_ROOT / "skills" / "broadsheet" / "assets" / "mcp_app" / "magazine.html").read_text(encoding="utf-8")
        self.assertNotIn("<select", ui_html)
        self.assertNotIn("min-height: 100vh", ui_html)
        self.assertIn("extractToolObject", ui_html)
        self.assertIn("ui/notifications/size-changed", ui_html)
        self.assertTrue("&#8599;" in ui_html or "&nearr;" in ui_html)

        # Verify TextContent-only payload parsing in Node (simulating Connected Apps without structuredContent)
        script = re.findall(r"<script[^>]*>(.*?)</script>", ui_html, re.S)[0]
        m = re.search(r"function extractToolObject\(payload\)\s*\{.*?\n      \}", script, re.S)
        self.assertIsNotNone(m)
        node_check = (
            m.group(0)
            + "\nconst res = extractToolObject({content: [{type: 'text', text: JSON.stringify({theme: 'in-depth', bundle: {editions: [{}]}})}]});\n"
            + "if (!res || res.theme !== 'in-depth' || !res.bundle) process.exit(1);\n"
        )
        subprocess.run(["node", "-e", node_check], check=True, capture_output=True)

        # 4) 512x512 PNG icon exists and is < 1 MB
        icon_512 = REPO_ROOT / "assets" / "icon-512.png"
        self.assertTrue(icon_512.is_file())
        raw = icon_512.read_bytes()
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertLess(len(raw), 1024 * 1024)
        # Parse PNG IHDR width/height bytes (16..24) without external deps
        w = int.from_bytes(raw[16:20], "big")
        h = int.from_bytes(raw[20:24], "big")
        self.assertEqual((w, h), (512, 512))

    def test_hosted_policy_wording_and_legacy_arg_compat(self) -> None:
        from mcp_server import SERVER_INSTRUCTIONS

        server = BroadsheetMCPServer(stateless=True, remote_mode=True)
        tools = server.list_tools()
        all_names = {t["name"] for t in tools}

        # SERVER_INSTRUCTIONS stays strictly factual
        low_instr = SERVER_INSTRUCTIONS.lower()
        for banned in ("pass-through", "raw feed", "checked key numbers", "no duplicate stories"):
            self.assertNotIn(banned, low_instr)

        # Tool & parameter descriptions do not reference other tools or banned phrasing
        for t in tools:
            texts = [t.get("description", "")]
            props = t["inputSchema"]["properties"]
            for p_meta in props.values():
                if isinstance(p_meta, dict) and isinstance(p_meta.get("description"), str):
                    texts.append(p_meta["description"])
            combined = "\n".join(texts)
            for other in all_names:
                if other != t["name"]:
                    self.assertNotIn(other, combined, f"{t['name']} references other tool {other}")
            low = combined.lower()
            for banned in ("pass-through", "raw feed", "aggregator"):
                self.assertNotIn(banned, low, f"{t['name']} contains banned phrase '{banned}'")

        # Hosted schemas omit local-only/legacy fields
        by_name = {t["name"]: t for t in tools}
        for name in ("broadsheet_build", "broadsheet_render"):
            self.assertNotIn("target", by_name[name]["inputSchema"]["properties"])
            self.assertNotIn("output_path", by_name[name]["inputSchema"]["properties"])
        for name in ("broadsheet_build", "broadsheet_ingest_markdown"):
            self.assertNotIn("source_kind", by_name[name]["inputSchema"]["properties"])

        # morning-briefing prompt sets no rules for Gmail and does not name broadsheet_build
        prompt_text = server.get_prompt("morning-briefing", {})["messages"][0]["content"]["text"]
        self.assertNotIn("Gmail", prompt_text)
        self.assertNotIn("broadsheet_build", prompt_text)

        # Backward compatibility: live Claude Directory plugin passes source_kind='gmail' and target='browser'
        res = server.call_tool(
            "broadsheet_build",
            {
                "markdown": "## 1. Example Story\n\n**What's the TL;DR**: A concise factual summary.\n",
                "source_kind": "gmail",
                "target": "browser",
            },
        )
        self.assertFalse(res["isError"], res)

    def test_http_remote_mode_imports_and_runs_without_sqlite3(self) -> None:
        """Cloud Run python313 slim runtime lacks libsqlite3.so.0; hosted MCP must not import sqlite3."""
        probe = (
            "import json, sys; "
            "sys.modules['sqlite3'] = None; "
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "import mcp_server; "
            "srv = mcp_server.BroadsheetMCPServer(remote_mode=True, stateless=True); "
            "tools = [t['name'] for t in srv.list_tools()]; "
            "res = srv.read_resource(mcp_server.MCP_APP_URI); "
            "html = res[0]['text']; "
            "assert len(tools) == 5, tools; "
            "assert 'data-deeper-toggle' in html and 'in-brief-list' in html; "
            "assert '2.1.0' in html; "
            "print(json.dumps({'ok': True, 'version': mcp_server.SERVER_VERSION, 'tools': tools}))"
        )
        proc = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
        out = json.loads(proc.stdout.strip())
        self.assertTrue(out["ok"])
        self.assertEqual(out["version"], "2.1.0")
        self.assertEqual(len(out["tools"]), 5)

    def test_local_mcp_readonly_gmail_profile_and_digested_tracking(self) -> None:
        """Local stdio MCP supports merge-safe profile onboarding and hashed Gmail digested tracking."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            mem_db = fake_home / ".config" / "broadsheet" / "memory.db"
            prof_file = fake_home / ".config" / "broadsheet" / "profile.json"
            with mock.patch.dict(
                os.environ,
                {"BROADSHEET_PROFILE": str(prof_file), "BROADSHEET_MEMORY": str(mem_db)},
                clear=False,
            ), mock.patch.object(Path, "home", return_value=fake_home):
                srv = BroadsheetMCPServer(remote_mode=False)

                # Before setup: profile_configured is False
                g0 = srv.call_tool("broadsheet_profile", {"action": "get"})
                self.assertFalse(g0["isError"], g0)
                self.assertFalse(g0["structuredContent"]["profile_configured"])

                # Reject email address in priority_sources
                bad = srv.call_tool(
                    "broadsheet_profile",
                    {"action": "set", "updates": {"priority_sources": ["writer@example.com"]}},
                )
                self.assertTrue(bad["isError"])

                # Set initial onboarding fields, then merge lens update without clobbering
                s1 = srv.call_tool(
                    "broadsheet_profile",
                    {
                        "action": "set",
                        "updates": {
                            "gmail_query": "label:Newsletters -category:promotions",
                            "priority_sources": ["Stratechery", "Interconnects"],
                        },
                    },
                )
                self.assertFalse(s1["isError"], s1)
                s2 = srv.call_tool(
                    "broadsheet_profile",
                    {"action": "set", "updates": {"reader_lens": "Product Leader Lens"}},
                )
                self.assertFalse(s2["isError"], s2)
                prof = s2["structuredContent"]["profile"]
                self.assertEqual(prof["reader_lens"], "Product Leader Lens")
                self.assertEqual(prof["gmail_query"], "label:Newsletters -category:promotions")
                self.assertEqual(prof["priority_sources"], ["Stratechery", "Interconnects"])

                cw = srv.call_tool("broadsheet_memory", {"action": "catchup_window"})
                self.assertFalse(cw["isError"], cw)
                self.assertTrue(cw["structuredContent"]["profile_configured"])
                self.assertEqual(cw["structuredContent"]["priority_sources"], ["Stratechery", "Interconnects"])

                # Filter -> mark_seen with source_ids -> filter again
                f1 = srv.call_tool(
                    "broadsheet_memory",
                    {"action": "filter_digested", "source_ids": ["gmail_id_1", "gmail_id_2"]},
                )
                self.assertFalse(f1["isError"], f1)
                self.assertEqual(f1["structuredContent"]["new"], ["gmail_id_1", "gmail_id_2"])

                built = srv.call_tool(
                    "broadsheet_build",
                    {
                        "markdown": (
                            "## 1. Test Story\n\n"
                            "**What's the TL;DR**: Something concrete changed today.\n\n"
                            "**Sources**\n1. [Official Post](https://example.com/post) — Primary\n"
                        )
                    },
                )
                self.assertFalse(built["isError"], built)
                bundle = built["structuredContent"]["bundle"]

                ms = srv.call_tool(
                    "broadsheet_memory",
                    {"action": "mark_seen", "bundle": bundle, "source_ids": ["gmail_id_1"]},
                )
                self.assertFalse(ms["isError"], ms)
                self.assertEqual(ms["structuredContent"]["digested_sources_added"], 1)

                f2 = srv.call_tool(
                    "broadsheet_memory",
                    {"action": "filter_digested", "source_ids": ["gmail_id_1", "gmail_id_2"]},
                )
                self.assertFalse(f2["isError"], f2)
                self.assertEqual(f2["structuredContent"]["new"], ["gmail_id_2"])
                self.assertEqual(f2["structuredContent"]["already_digested"], ["gmail_id_1"])

                # Quiet-window mark_digested + privacy check (no raw Gmail IDs in DB)
                md = srv.call_tool(
                    "broadsheet_memory",
                    {"action": "mark_digested", "source_ids": ["gmail_id_2"], "advance_window": True},
                )
                self.assertFalse(md["isError"], md)
                self.assertEqual(md["structuredContent"]["digested_sources_added"], 1)
                db_raw = mem_db.read_bytes()
                self.assertNotIn(b"gmail_id_1", db_raw)
                self.assertNotIn(b"gmail_id_2", db_raw)

    def test_assistants_are_told_not_to_repeat_the_page_in_chat(self) -> None:
        from mcp_server import SERVER_INSTRUCTIONS

        rule = "Add only what it can't show."
        # Some apps keep only the first 512 characters of the instructions.
        self.assertIn(rule, SERVER_INSTRUCTIONS[:512])

        for stateless in (True, False):  # the stateless server has its own tool descriptions
            tools = {t["name"]: t for t in BroadsheetMCPServer(stateless=stateless, remote_mode=True).list_tools()}
            build = tools["broadsheet_build"]["description"]
            self.assertIn("don't repeat or summarize its stories in chat", build)
            self.assertIn("If this app can't show the page, give the issue as text", build)

        skill = (REPO_ROOT / "skills" / "broadsheet" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("don't repeat or summarize its stories in chat", skill)
        self.assertNotIn("summarize the top headlines", skill)
        muse = (REPO_ROOT / "skills" / "broadsheet" / "references" / "muse.md").read_text(encoding="utf-8")
        self.assertIn("Don't repeat or summarize the stories in chat", muse)

    def test_demo_preset_ingest_and_self_sufficient_v2_prompts(self) -> None:
        from unittest.mock import patch
        import mcp_server
        from mcp_server import DEMO_FEED_PRESETS, SERVER_V2_INSTRUCTIONS

        self.assertIn("ai-tech", DEMO_FEED_PRESETS)
        expected_urls = DEMO_FEED_PRESETS["ai-tech"]["urls"]
        self.assertEqual(len(expected_urls), 4)

        # SERVER_V2_INSTRUCTIONS covers 1-line demo, guided read-only Gmail setup, and overlap synthesis
        for token in ("broadsheet_ingest_rss(demo=True)", "strictly read-only", "`coverage`", "`differences`"):
            self.assertIn(token, SERVER_V2_INSTRUCTIONS)

        srv = BroadsheetMCPServer(stateless=True, remote_mode=True)
        captured: dict = {}

        def _fake_ingest_rss(urls, **kwargs):
            captured["urls"] = list(urls)
            captured["kwargs"] = dict(kwargs)
            return {
                "schema_version": "1.0",
                "issue_number": 1,
                "date": "2026-12-25",
                "publication": "BROADSHEET",
                "subtitle": "AI & Tech Demo",
                "reader_lens": "Product Manager",
                "source_kind": "rss",
                "stories": [
                    {
                        "id": "s1",
                        "number": 1,
                        "headline": "Sample Article 1",
                        "tldr": "First sample preview.",
                        "sources": [{"label": "TechCrunch", "url": "https://techcrunch.com/1", "kind": "Reporting"}],
                    },
                    {
                        "id": "s2",
                        "number": 2,
                        "headline": "Sample Article 2",
                        "tldr": "Second sample preview.",
                        "sources": [{"label": "The Verge", "url": "https://theverge.com/2", "kind": "Reporting"}],
                    },
                ],
            }

        with patch.object(mcp_server, "ingest_rss", side_effect=_fake_ingest_rss):
            res = srv.call_tool("broadsheet_ingest_rss", {"demo": True, "reader_lens": "Product Manager"})
        self.assertFalse(res["isError"], res)
        sc = res["structuredContent"]
        self.assertEqual(sc["demo_preset"], "ai-tech")
        self.assertEqual(sc["feed_urls"], expected_urls)
        self.assertEqual(captured["urls"], expected_urls)
        self.assertEqual(captured["kwargs"]["max_stories"], 20)
        self.assertEqual(captured["kwargs"]["since_hours"], 168)
        self.assertIn("synthesis_guidance", sc)
        self.assertIn("2 articles across 4 overlapping feeds", sc["synthesis_guidance"])

        # Unknown preset returns a clean tool error
        bad = srv.call_tool("broadsheet_ingest_rss", {"preset": "nonexistent-pack"})
        self.assertTrue(bad["isError"])

        # Missing both urls and demo returns a clean tool error
        empty = srv.call_tool("broadsheet_ingest_rss", {})
        self.assertTrue(empty["isError"])

        # Remote v1 (unauthenticated): setup-gmail is omitted and rejected
        prompt_names_v1 = [p["name"] for p in srv.list_prompts()]
        self.assertEqual(prompt_names_v1, ["morning-briefing", "demo-issue"])
        with self.assertRaises(ValueError):
            srv.get_prompt("setup-gmail", {})

        demo_prompt = srv.get_prompt("demo-issue", {"reader_lens": "Staff Engineer"})["messages"][0]["content"]["text"]
        self.assertIn("demo=true", demo_prompt)
        self.assertIn("Staff Engineer", demo_prompt)
        self.assertIn("`coverage`", demo_prompt)

        # Local stdio: setup-gmail is advertised and uses broadsheet_memory(action='mark_seen')
        local_srv = BroadsheetMCPServer(stateless=False, remote_mode=False)
        self.assertEqual([p["name"] for p in local_srv.list_prompts()], ["morning-briefing", "demo-issue", "setup-gmail"])
        local_gmail = local_srv.get_prompt("setup-gmail", {})["messages"][0]["content"]["text"]
        self.assertIn("strictly read-only", local_gmail)
        self.assertIn("broadsheet_profile", local_gmail)
        self.assertIn("broadsheet_memory(action='mark_seen')", local_gmail)
        self.assertNotIn("broadsheet_commit_issue", local_gmail)

        # Authenticated /mcp/v2: setup-gmail is advertised and uses broadsheet_commit_issue
        v2_srv = BroadsheetMCPServer(stateless=True, remote_mode=True)
        v2_srv.cloud_memory = object()
        self.assertEqual(
            [p["name"] for p in v2_srv.list_prompts(auth_uid="user-1")],
            ["morning-briefing", "demo-issue", "setup-gmail"],
        )
        v2_gmail = v2_srv.get_prompt("setup-gmail", {}, auth_uid="user-1")["messages"][0]["content"]["text"]
        self.assertIn("strictly read-only", v2_gmail)
        self.assertIn("broadsheet_profile", v2_gmail)
        self.assertIn("broadsheet_commit_issue", v2_gmail)


if __name__ == "__main__":
    unittest.main()

