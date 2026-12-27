#!/usr/bin/env python3
"""Tests for starter topic packs under skills/broadsheet/assets/topic_packs/ (#32)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
PACKS_DIR = REPO_ROOT / "skills" / "broadsheet" / "assets" / "topic_packs"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

from core.sanitize import is_safe_http_url  # noqa: E402

EXPECTED_PACK_IDS = (
    "ai-frontier",
    "systems-engineering",
    "markets-macro",
    "founders",
    "biotech",
)
VALID_KINDS = {"primary", "reporting", "analysis"}


class TestStarterTopicPacks(unittest.TestCase):
    def test_index_and_five_packs_exist_and_are_valid(self) -> None:
        index_path = PACKS_DIR / "index.json"
        self.assertTrue(index_path.is_file(), f"Missing {index_path}")
        index_data = json.loads(index_path.read_text(encoding="utf-8"))

        packs = index_data.get("packs")
        self.assertIsInstance(packs, list)
        listed_ids = [p.get("id") for p in packs]
        self.assertEqual(tuple(listed_ids), EXPECTED_PACK_IDS)

        for entry in packs:
            pack_id = entry["id"]
            pack_file = PACKS_DIR / entry["file"]
            self.assertTrue(pack_file.is_file(), f"Missing pack file {pack_file}")
            pack_data = json.loads(pack_file.read_text(encoding="utf-8"))

            self.assertEqual(pack_data.get("id"), pack_id)
            self.assertEqual(pack_data.get("title"), entry["title"])
            self.assertTrue(str(pack_data.get("description") or "").strip())
            self.assertTrue(str(pack_data.get("default_reader_lens") or "").strip())

            feeds = pack_data.get("feeds")
            self.assertIsInstance(feeds, list)
            self.assertEqual(len(feeds), entry["feed_count"])
            self.assertGreaterEqual(len(feeds), 5, f"Pack {pack_id} should have at least 5 feeds")

            seen_urls: set[str] = set()
            primary_count = 0
            for feed in feeds:
                url = str(feed.get("url") or "").strip()
                name = str(feed.get("name") or "").strip()
                kind = str(feed.get("kind") or "").strip()
                self.assertTrue(name, f"Feed missing name in {pack_id}")
                self.assertIn(kind, VALID_KINDS, f"Invalid feed kind '{kind}' in {pack_id}")
                if kind == "primary":
                    primary_count += 1
                self.assertTrue(url.startswith("https://"), f"Feed must use HTTPS: {url}")
                self.assertTrue(is_safe_http_url(url), f"Unsafe feed URL: {url}")
                parsed = urlparse(url)
                self.assertTrue(parsed.netloc and "." in parsed.netloc)
                self.assertNotIn(url, seen_urls, f"Duplicate feed URL in {pack_id}: {url}")
                seen_urls.add(url)

            # Prefer original/primary sources over commentary (#32)
            self.assertGreaterEqual(
                primary_count,
                len(feeds) - 1,
                f"Pack {pack_id} should predominantly contain primary sources",
            )

    def test_each_pack_builds_five_plus_stories_via_ingest_rss(self) -> None:
        from unittest.mock import patch
        from ingest.rss_adapter import ingest_rss

        for pack_id in EXPECTED_PACK_IDS:
            pack_data = json.loads((PACKS_DIR / f"{pack_id}.json").read_text(encoding="utf-8"))
            urls = [f["url"] for f in pack_data["feeds"]]

            def fake_fetch(url: str, **_kwargs: object) -> str:
                import html

                idx = urls.index(url) + 1
                link = html.escape(f"https://example.org/{pack_id}/post-{idx}")
                return (
                    f'<?xml version="1.0" encoding="UTF-8"?>'
                    f'<rss version="2.0"><channel><title>{pack_id} Feed {idx}</title>'
                    f"<item><title>{pack_id} Primary Update {idx}</title>"
                    f"<link>{link}</link>"
                    f"<pubDate>Fri, 25 Dec 2026 12:00:00 GMT</pubDate>"
                    f"<description>Primary update {idx} from {pack_id} covering concrete findings.</description>"
                    f"</item></channel></rss>"
                )

            with patch("ingest.rss_adapter.safe_fetch_text", side_effect=fake_fetch):
                bundle = ingest_rss(
                    urls,
                    max_stories=8,
                    reader_lens=pack_data["default_reader_lens"],
                    allow_local_files=False,
                )
            ed = bundle["editions"][0]
            self.assertGreaterEqual(ed["story_count"], 5, f"{pack_id} built fewer than 5 stories")
            self.assertEqual(ed.get("feed_count"), len(urls))
            self.assertFalse(ed.get("failed_feeds"))

    def test_mcp_topic_pack_build_ingest_catchup_and_validation(self) -> None:
        import html
        import subprocess
        from unittest.mock import patch
        from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient
        from core.topic_packs import list_topic_packs, resolve_topic_pack_urls, topic_pack_ids
        from mcp_server import BroadsheetMCPServer

        self.assertEqual(tuple(topic_pack_ids()), EXPECTED_PACK_IDS)
        self.assertEqual(len(list_topic_packs()), 5)
        with self.assertRaises(ValueError):
            resolve_topic_pack_urls("nonexistent-pack")

        mem = FirestoreMemoryStore(InMemoryFirestoreClient())
        srv = BroadsheetMCPServer(remote_mode=True, stateless=True, cloud_memory=mem, editor_mode="off")
        scopes = frozenset({"broadsheet:read", "broadsheet:write"})

        # 1) broadsheet_catchup_state exposes starter_topic_packs
        st_resp, _ = srv.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "broadsheet_catchup_state", "arguments": {}}},
            auth_uid="uid_pack_1",
            auth_scopes=scopes,
        )
        st_sc = st_resp["result"]["structuredContent"]
        self.assertEqual([p["id"] for p in st_sc["starter_topic_packs"]], list(EXPECTED_PACK_IDS))

        # 2) broadsheet_build(topic_pack="ai-frontier") uses pack feeds + default_reader_lens
        ai_urls, ai_meta = resolve_topic_pack_urls("ai-frontier")

        def fake_fetch(url: str, **_kwargs: object) -> str:
            idx = ai_urls.index(url) + 1 if url in ai_urls else 1
            link = html.escape(f"https://example.org/pack/post-{idx}")
            return (
                '<?xml version="1.0" encoding="UTF-8"?>'
                f'<rss version="2.0"><channel><title>Feed {idx}</title>'
                f"<item><title>Primary Update {idx}</title>"
                f"<link>{link}</link>"
                "<pubDate>Fri, 25 Dec 2026 12:00:00 GMT</pubDate>"
                f"<description>Concrete primary update {idx}.</description>"
                "</item></channel></rss>"
            )

        with patch("ingest.rss_adapter.safe_fetch_text", side_effect=fake_fetch):
            build_resp, _ = srv.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "broadsheet_build",
                        "arguments": {"topic_pack": "ai-frontier", "include_html": False},
                    },
                },
                auth_uid="uid_pack_1",
                auth_scopes=scopes,
            )
            sc = build_resp["result"]["structuredContent"]
            self.assertEqual(sc["topic_pack"], "ai-frontier")
            self.assertEqual(sc["bundle"]["reader_lens"], ai_meta["default_reader_lens"])
            self.assertGreaterEqual(len(sc["bundle"]["editions"][0]["stories"]), 5)

            # 3) broadsheet_ingest_rss(topic_pack="biotech") works and sets topic_pack + feed_urls
            ing_resp, _ = srv.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "broadsheet_ingest_rss",
                        "arguments": {"topic_pack": "biotech"},
                    },
                },
                auth_uid="uid_pack_1",
                auth_scopes=scopes,
            )
            ing_sc = ing_resp["result"]["structuredContent"]
            self.assertEqual(ing_sc["topic_pack"], "biotech")
            self.assertEqual(len(ing_sc["feed_urls"]), 6)

        # 4) Mutual exclusivity validation
        err_resp, _ = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_build",
                    "arguments": {"topic_pack": "ai-frontier", "rss_urls": ["https://example.org/rss"]},
                },
            },
            auth_uid="uid_pack_1",
            auth_scopes=scopes,
        )
        self.assertTrue(err_resp["result"]["isError"])

        # 5) Zero sqlite3 imports invariant
        code = (
            "import sys; sys.modules['sqlite3'] = None; "
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "import core.topic_packs, mcp_server; print('OK')"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip(), "OK")


def run_live_pack_check() -> int:
    """Manually run live network verification: `python3 tests/test_topic_packs.py --live`."""
    from ingest.rss_adapter import ingest_rss

    for pack_id in EXPECTED_PACK_IDS:
        pack_data = json.loads((PACKS_DIR / f"{pack_id}.json").read_text(encoding="utf-8"))
        urls = [f["url"] for f in pack_data["feeds"]]
        bundle = ingest_rss(
            urls,
            max_stories=8,
            since_hours=24 * 30,
            reader_lens=pack_data["default_reader_lens"],
            allow_local_files=False,
        )
        ed = bundle["editions"][0]
        if ed["story_count"] < 5 or ed.get("failed_feeds"):
            print(f"FAIL {pack_id}: stories={ed['story_count']} failed={ed.get('failed_feeds')}")
            return 1
        print(f"OK {pack_id}: stories={ed['story_count']} feed_count={ed.get('feed_count')}")
    return 0


if __name__ == "__main__":
    if "--live" in sys.argv:
        raise SystemExit(run_live_pack_check())
    unittest.main()
