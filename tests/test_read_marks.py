"""Stories are stored clean, and a story marked read in one app stays away in every app."""

from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "broadsheet" / "scripts"
sys.path.insert(0, str(SCRIPTS))
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

from core import memory  # noqa: E402
from core.clean import clean_prose  # noqa: E402
from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient  # noqa: E402
from core.urls import article_hash, article_hashes, article_key  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402

UID = "reader_0001"
READ_WRITE = frozenset({"broadsheet:read", "broadsheet:write"})
REDIRECT = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AbC123"
CHIPS = "https://example.com/chips"
GRID = "https://example.org/grid"


def story(headline: str, *urls: str, **extra: Any) -> dict[str, Any]:
    return {
        "headline": headline,
        "tldr": f"{headline} in short.",
        "why_it_matters": "It changes the budget.",
        "links": [{"label": "Source", "url": u} for u in urls],
        **extra,
    }


def bundle(*stories: dict[str, Any]) -> dict[str, Any]:
    return {"source_kind": "rss", "editions": [{"date_iso": "2026-12-26", "stories": list(stories)}]}


class TestCleanText(unittest.TestCase):
    def test_clutter_is_removed_and_prose_is_kept(self) -> None:
        cases = {
            f"It shipped [1]. Sources: [1] example.com {REDIRECT}": "It shipped.",
            "Read https://www.example.com/a?b=1, then decide [1, 2].": "Read example.com, then decide.",
            "It fell 4% (https://example.com/a).": "It fell 4% (example.com).",
            f"It fell 4% ({REDIRECT}).": "It fell 4%.",
            "Sources: people close to the deal.": "Sources: people close to the deal.",
            "The array [2024] stays.": "The array [2024] stays.",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(clean_prose(raw)[0], expected)

    def test_prose_after_a_source_list_is_kept(self) -> None:
        tail = "The company then said that " + "it would keep the price where it is " * 6
        cleaned, _ = clean_prose(f"It shipped. Sources: [1] {tail}")
        self.assertIn("keep the price", cleaned)

    def test_one_article_has_one_address(self) -> None:
        for url in (
            "https://www.example.com/chips",
            "http://example.com/chips/",
            "https://Example.com/chips#part-2",
            "https://example.com/chips?utm_source=x",
        ):
            with self.subTest(url=url):
                self.assertEqual(article_key(url), CHIPS)
                self.assertIn(article_hash(url), article_hashes(CHIPS))
        self.assertNotEqual(article_key("https://example.com/#/a"), article_key("https://example.com/#/b"))
        self.assertNotEqual(article_key("https://example.com/?p=1"), article_key("https://example.com/?p=2"))


class TestLocalStore(unittest.TestCase):
    def test_links_recorded_before_this_change_still_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "memory.db"
            memory.mark_edition_seen(bundle(story("Chips", CHIPS)), memory_path=path)
            old = "https://www.example.com/old/"
            with memory._open_store(path, create=True) as store:
                store.conn.execute(
                    "INSERT INTO seen_items (url_hash, canonical_url, domain, headline, title_fp, entities_json, rubric, seen_at) "
                    "VALUES (?, ?, 'example.com', 'Old', '', '[]', '', '2026-12-20T00:00:00Z')",
                    (memory.hashlib.sha256(old.encode()).hexdigest()[:16], old),
                )
                store.conn.commit()
            got = memory.filter_unseen_urls(
                ["https://example.com/old", "https://www.example.com/chips/", GRID], memory_path=path
            )
            self.assertEqual(got["unseen"], [GRID])


class ToolCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db = InMemoryFirestoreClient()
        self.store = FirestoreMemoryStore(self.db)
        self.server = BroadsheetMCPServer(remote_mode=True, stateless=True, cloud_memory=self.store)

    def call(self, name: str, args: dict[str, Any], *, scopes: frozenset[str] = READ_WRITE, uid: str = UID) -> dict[str, Any]:
        res, _ = self.server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
            auth_uid=uid,
            auth_scopes=scopes,
        )
        self.assertIn("result", res, res)
        return res["result"].get("structuredContent") or res["result"]

    def headlines(self, *stories: dict[str, Any]) -> list[str]:
        built = self.call("broadsheet_build", {"stories": list(stories)})
        return [st["headline"] for ed in (built.get("bundle") or {}).get("editions", []) for st in ed["stories"]]


class TestStoredClean(ToolCase):
    def test_commit_and_save_store_clean_text_and_say_what_was_removed(self) -> None:
        dirty = {
            "headline": "Lab ships model",
            "tldr_html": f"It shipped [1]. Sources: [1] {REDIRECT}",
            "links": [{"label": "example.com", "url": REDIRECT}, {"label": "A", "url": CHIPS}],
        }
        full = {**bundle(dirty), "schema_version": "1.0", "publication": "BROADSHEET"}
        for res in (
            self.store.commit_issue(UID, full, sources_checked=["feeds"]),
            self.call("broadsheet_save_dispatch", {"story": dirty}),
        ):
            self.assertEqual(len(res["warnings"]), 1, res)
            self.assertIn("a search redirect link", res["warnings"][0])
        self.assertNotIn("vertexaisearch", str(self.db._docs))
        self.assertNotIn("[1]", str(self.db._docs))
        self.assertIn(CHIPS, str(self.db._docs))

    def test_story_left_without_a_link_is_named(self) -> None:
        res = self.store.commit_issue(UID, bundle(story("Lab ships model", REDIRECT)))
        self.assertIn("no source link", res["warnings"][0])
        self.assertEqual(res["stories_recorded"], 1)

    def test_clean_issue_has_no_warnings(self) -> None:
        self.assertEqual(self.store.commit_issue(UID, bundle(story("Chips", CHIPS)))["warnings"], [])


class TestReadMarks(ToolCase):
    def mark(self, *stories: dict[str, Any], **extra: Any) -> dict[str, Any]:
        return self.call("broadsheet_mark_read", {"stories": list(stories), **extra})

    def test_marked_story_stays_away_until_undone(self) -> None:
        chips, grid = story("Chips", CHIPS), story("Grid", GRID)
        self.assertEqual(self.headlines(chips, grid), ["Chips", "Grid"])
        self.mark(chips)
        again = story("Chips, retold", "https://www.example.com/chips/#top")
        built = self.call("broadsheet_build", {"stories": [again, grid]})
        self.assertEqual(built["skipped_read"], ["Chips, retold"])
        self.assertEqual(self.headlines(again, grid), ["Grid"])
        self.mark(chips, read=False)
        self.assertEqual(self.headlines(again, grid), ["Chips, retold", "Grid"])

    def test_delivered_story_that_is_not_marked_can_come_back(self) -> None:
        chips = story("Chips", CHIPS)
        self.store.commit_issue(UID, bundle(chips), sources_checked=["feeds"])
        self.assertEqual(self.headlines(chips), ["Chips"])

    def test_update_comes_back_only_when_it_says_what_changed(self) -> None:
        self.mark(story("Chips", CHIPS))
        self.assertEqual(self.headlines(story("Chips", CHIPS, arc="Chip prices")), [])
        self.assertEqual(self.headlines(story("Chips", CHIPS, arc="Chip prices", delta="Prices fell 10%.")), ["Chips"])
        self.assertEqual(self.headlines(story("Chips", CHIPS, "https://example.com/new")), ["Chips"])

    def test_issue_with_only_read_stories_is_quiet(self) -> None:
        self.mark(story("Chips", CHIPS))
        built = self.call("broadsheet_build", {"stories": [story("Chips", CHIPS)]})
        self.assertEqual(built["summary"]["story_count"], 0)
        self.assertEqual(built["skipped_read"], ["Chips"])
        self.assertNotIn("bundle", built)

    def test_story_without_an_article_link_is_matched_by_headline(self) -> None:
        self.mark(story("Chips: prices fall"))
        self.assertEqual(self.headlines(story("Chips — prices fall"), story("Grid")), ["Grid"])
        # A shared homepage must not hide a different story.
        self.mark(story("Letter one", "https://example.net/"))
        self.assertEqual(self.headlines(story("Letter two", "https://example.net/")), ["Letter two"])

    def test_feeds_and_filter_leave_out_read_articles(self) -> None:
        now = dt.datetime.now(dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        items = "".join(
            f"<item><title>{t}</title><link>{u}</link><pubDate>{now}</pubDate><description>About {t}.</description></item>"
            for t, u in (("Chips", CHIPS), ("Grid", GRID))
        )
        feed = f'<rss version="2.0"><channel><title>F</title>{items}</channel></rss>'
        self.mark(story("Chips", CHIPS))
        got = self.call("broadsheet_filter_digested", {"source_ids": [CHIPS, GRID], "source_kind": "url"})
        self.assertEqual((got["new"], got["already_digested"]), ([GRID], [CHIPS]))
        with patch("ingest.rss_adapter._fetch_xml", return_value=feed):
            for tool, key in (("broadsheet_build", "rss_urls"), ("broadsheet_ingest_rss", "urls")):
                with self.subTest(tool=tool):
                    res = self.call(tool, {key: ["https://example.com/feed"]})
                    self.assertEqual([h["headline"] for h in res["summary"]["headlines"]], ["Grid"])
            self.mark(story("Grid", GRID))
            quiet = self.call("broadsheet_build", {"rss_urls": ["https://example.com/feed"]})
        self.assertEqual(quiet["summary"]["story_count"], 0)

    def test_catch_up_says_which_headlines_were_read(self) -> None:
        self.store.commit_issue(UID, bundle(story("Chips", CHIPS), story("Grid", GRID)), sources_checked=["feeds"])
        self.mark(story("Chips", CHIPS))
        lines = self.call("broadsheet_catchup_state", {})["recent_headlines"]
        self.assertEqual({x["headline"]: x["read"] for x in lines}, {"Chips": True, "Grid": False})

    def test_marks_are_private_hashes_that_expire_move_and_delete(self) -> None:
        self.mark(story("Chips", CHIPS))
        docs = str(self.db.list_docs(f"users/{UID}/digested_sources"))
        self.assertNotIn("example.com", docs)
        self.assertNotIn("Chips", docs)
        self.assertEqual(self.store.read_flags("reader_0002", [story("Chips", CHIPS)]), [False])

        self.store.import_snapshot("reader_0002", self.store.export_snapshot(UID))
        self.assertEqual(self.store.read_flags("reader_0002", [story("Chips", CHIPS)]), [True])
        self.assertNotIn("read", self.store.get_catchup_state(UID)["source_windows"])

        self.store.delete_all_user_data(UID)
        self.assertEqual(self.store.read_flags(UID, [story("Chips", CHIPS)]), [False])
        self.store.mark_read(UID, [story("Chips", CHIPS)], timestamp_iso="2026-01-01T00:00:00Z")
        self.assertEqual(self.store.read_flags(UID, [story("Chips", CHIPS)]), [False])

    def test_marking_needs_write_access_and_a_story(self) -> None:
        args = {"stories": [story("Chips", CHIPS)]}
        res = self.call("broadsheet_mark_read", args, scopes=frozenset({"broadsheet:read"}))
        self.assertTrue(res.get("isError"), res)
        self.assertEqual(self.store.read_flags(UID, args["stories"]), [False])
        for bad in ([], [{"headline": ""}], ["Chips"]):
            with self.subTest(bad=bad):
                self.assertTrue(self.call("broadsheet_mark_read", {"stories": bad}).get("isError"))


class TestWarnings(ToolCase):
    def test_thin_story_is_named_and_still_built(self) -> None:
        built = self.call(
            "broadsheet_build",
            {"stories": [story("Chips", CHIPS, more_details="Memory costs drove the change."), story("Grid", GRID)]},
        )
        warnings = [w for w in built["editorial_quality"]["warnings"] if "keep reading" in w]
        self.assertEqual(len(warnings), 1)
        self.assertIn("story 2,", warnings[0])

    def test_thin_story_is_named_when_an_app_only_commits(self) -> None:
        built = self.call(
            "broadsheet_build",
            {"stories": [story("Chips", CHIPS, more_details="Memory costs drove the change."), story("Grid", GRID)]},
        )
        res = self.call("broadsheet_commit_issue", {"bundle": built["bundle"], "sources_checked": ["feeds"]})
        self.assertEqual(res["stories_recorded"], 2)
        self.assertEqual(len(res["warnings"]), 1)
        self.assertIn("story 2,", res["warnings"][0])

    def test_feed_fields_say_which_substack_address_to_use(self) -> None:
        res, _ = self.server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, auth_uid=UID, auth_scopes=READ_WRITE
        )
        fields = {t["name"]: t["inputSchema"]["properties"] for t in res["result"]["tools"]}
        updates = fields["broadsheet_profile"]["updates"]["properties"]
        for field in (
            updates["rss_feeds"],
            updates["add_rss_feeds"],
            fields["broadsheet_build"]["rss_urls"],
            fields["broadsheet_ingest_rss"]["urls"],
        ):
            self.assertIn("https://name.substack.com/feed", field["description"])

    def test_profile_page_is_not_saved_as_a_feed(self) -> None:
        good = "https://name.substack.com/feed"
        res = self.call(
            "broadsheet_profile",
            {"action": "set", "updates": {"add_rss_feeds": ["https://substack.com/@name", good]}},
        )
        self.assertEqual(res["profile"]["rss_feeds"], [good])
        self.assertIn("no feed", res["warnings"][0])


if __name__ == "__main__":
    unittest.main()
