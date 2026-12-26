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

    @unittest.skipUnless(
        os.environ.get("BROADSHEET_LIVE_PACK_TESTS") == "1",
        "Set BROADSHEET_LIVE_PACK_TESTS=1 to run live network RSS verification.",
    )
    def test_live_packs_parse_and_build_five_plus_stories(self) -> None:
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
            self.assertGreaterEqual(ed["story_count"], 5, f"{pack_id} built fewer than 5 stories")
            self.assertFalse(ed.get("failed_feeds"), f"{pack_id} had failed feeds: {ed.get('failed_feeds')}")


if __name__ == "__main__":
    unittest.main()
