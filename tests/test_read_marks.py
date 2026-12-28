"""Stories are stored clean, and a story marked read in one app stays away in every app."""

from __future__ import annotations

import datetime as dt
import os
import json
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
from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient, canonical_source_hash  # noqa: E402
from core.history import short_line  # noqa: E402
from core.sanitize import sanitize_bundle_for_render  # noqa: E402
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

    def test_a_saved_story_can_be_removed(self) -> None:
        def saved() -> list[tuple[str, str]]:
            return sorted((s["headline"], s["issue_date"]) for s in self.store.export_snapshot(UID)["saved_dispatches"])

        for day in ("2026-12-20", "2026-12-21"):
            self.call("broadsheet_save_dispatch", {"story": story("Chips", CHIPS), "issue_date": day})
        self.call("broadsheet_save_dispatch", {"story": story("Grid", GRID), "issue_date": "2026-12-21"})
        self.store.save_dispatch("reader_0002", story("Chips", CHIPS), issue_date="2026-12-20")

        refused = self.call("broadsheet_remove_saved", {"headline": "Chips"}, scopes=frozenset({"broadsheet:read"}))
        self.assertTrue(refused.get("isError"), refused)
        one = self.call("broadsheet_remove_saved", {"headline": "Chips", "issue_date": "2026-12-20"})
        self.assertEqual(one, {"removed": 1})
        self.assertEqual(saved(), [("Chips", "2026-12-21"), ("Grid", "2026-12-21")])
        self.assertEqual(self.call("broadsheet_remove_saved", {"headline": "chips"}), {"removed": 1})
        self.assertEqual(self.call("broadsheet_remove_saved", {"headline": "Chips"}), {"removed": 0})
        self.assertEqual(saved(), [("Grid", "2026-12-21")])
        self.assertEqual(len(self.store.export_snapshot("reader_0002")["saved_dispatches"]), 1)


class TestResetHistory(ToolCase):
    def read_an_issue(self, uid: str = UID) -> None:
        chips = story("Chips", CHIPS, arc="Chip prices", delta="Prices fell.")
        self.store.update_profile(uid, {"publication": "My Desk", "add_rss_feeds": ["https://example.com/feed"]})
        self.store.commit_issue(uid, bundle(chips, story("Grid", GRID)), source_ids=["mail-1"], sources_checked=["gmail", "feeds"])
        self.store.mark_read(uid, [chips])
        self.store.save_dispatch(uid, story("Kept", "https://example.net/kept"))

    def test_reset_makes_everything_new_and_keeps_the_desk(self) -> None:
        self.read_an_issue()
        self.read_an_issue("reader_0002")
        others = self.store.export_snapshot("reader_0002")
        new_reader = self.store.get_catchup_state("reader_0003")
        self.assertEqual(self.headlines(story("Chips", CHIPS)), [])

        res = self.call("broadsheet_reset_history", {"confirm": True})
        self.assertTrue(res["reset"])
        self.assertEqual(self.headlines(story("Chips", CHIPS)), ["Chips"])
        self.assertEqual(self.store.filter_digested(UID, ["mail-1"])["new"], ["mail-1"])
        state = self.store.get_catchup_state(UID)
        for field in ("last_seen_at", "since_hours", "hot_roster", "recent_headlines"):
            self.assertEqual(state[field], new_reader[field], field)
        self.assertEqual(
            {k: v["last_checked_at"] for k, v in state["source_windows"].items()},
            {k: v["last_checked_at"] for k, v in new_reader["source_windows"].items()},
        )
        found = self.store.recall(UID)
        self.assertEqual((found["delivered_stories"], found["story_arcs"]), ([], []))

        self.assertEqual([s["headline"] for s in found["saved_dispatches"]], ["Kept"])
        self.assertEqual((state["publication"], state["rss_feeds"]), ("My Desk", ["https://example.com/feed"]))
        self.assertEqual(self.store.export_snapshot("reader_0002"), others)

    def test_reset_needs_a_yes_and_write_access(self) -> None:
        self.read_an_issue()
        before = self.store.export_snapshot(UID)
        for args in ({}, {"confirm": False}, {"confirm": "true"}):
            with self.subTest(args=args):
                self.assertTrue(self.call("broadsheet_reset_history", args).get("isError"))
        res = self.call("broadsheet_reset_history", {"confirm": True}, scopes=frozenset({"broadsheet:read"}))
        self.assertTrue(res.get("isError"))
        self.assertEqual(self.store.export_snapshot(UID), before)

    def test_reset_can_run_again_and_on_an_empty_desk(self) -> None:
        for _ in range(2):
            self.assertTrue(self.call("broadsheet_reset_history", {"confirm": True})["reset"])
        self.assertFalse(self.store.get_catchup_state(UID)["profile_configured"])


class TestWarnings(ToolCase):
    def test_thin_story_is_named_and_still_built(self) -> None:
        built = self.call(
            "broadsheet_build",
            {"stories": [story("Chips", CHIPS, more_details="Memory costs drove the change."), story("Grid", GRID)]},
        )
        warnings = [w for w in built["editorial_quality"]["warnings"] if "keep reading" in w]
        self.assertEqual(len(warnings), 1)
        self.assertIn("story 2.", warnings[0])

    def test_thin_story_is_named_when_an_app_only_commits(self) -> None:
        built = self.call(
            "broadsheet_build",
            {"stories": [story("Chips", CHIPS, more_details="Memory costs drove the change."), story("Grid", GRID)]},
        )
        res = self.call("broadsheet_commit_issue", {"bundle": built["bundle"], "sources_checked": ["feeds"]})
        self.assertEqual(res["stories_recorded"], 2)
        self.assertEqual(len(res["warnings"]), 1)
        self.assertIn("story 2.", res["warnings"][0])

    def commit(self, *stories: dict[str, Any], **extra: Any) -> dict[str, Any]:
        built = self.call("broadsheet_build", {"stories": list(stories)})
        return self.call("broadsheet_commit_issue", {"bundle": built["bundle"], "sources_checked": ["feeds"], **extra})

    def headlines(self) -> set[str]:
        return {s["headline"] for s in self.call("broadsheet_recall", {"kind": "delivered"})["delivered_stories"]}

    def test_a_corrected_issue_leaves_only_its_own_stories(self) -> None:
        arc = {"arc": "Grid buildout", "delta": "A deal was signed."}
        first = self.commit(story("Chips", CHIPS), story("Grid", GRID, **arc))
        place = self.call("broadsheet_catchup_state", {})["source_windows"]["feeds"]["last_checked_at"]
        fixed = self.commit(story("Chip prices", CHIPS), replaces=first["saved_issue_id"])

        self.assertEqual(self.headlines(), {"Chip prices"})
        self.assertEqual(fixed["stories_removed"], 2)
        self.assertEqual(self.db.list_docs(f"users/{UID}/story_arcs"), [])
        seen = {d["canonical_url"] for _, d in self.db.list_docs(f"users/{UID}/seen_urls")}
        self.assertEqual(seen, {CHIPS})
        after = self.call("broadsheet_catchup_state", {})
        self.assertEqual(after["source_windows"]["feeds"]["last_checked_at"], place)
        self.assertEqual([h["headline"] for h in after["recent_headlines"]], ["Chip prices"])

    def test_a_correction_keeps_what_another_issue_or_the_reader_holds(self) -> None:
        arc = {"arc": "Grid buildout", "delta": "A deal was signed."}
        muse = self.commit(story("Chips", CHIPS), story("Grid", GRID, **arc))
        self.commit(story("Chips", CHIPS), story("Rates", "https://example.net/rates"))
        self.call("broadsheet_save_dispatch", {"story": story("Grid", GRID, **arc)})
        self.commit(story("Water", "https://example.net/water"), replaces=muse["saved_issue_id"])

        self.assertEqual(self.headlines(), {"Chips", "Rates", "Water"})
        arcs = [d for _, d in self.db.list_docs(f"users/{UID}/story_arcs")]
        self.assertEqual([m["headline"] for a in arcs for m in a["milestones"]], ["Grid"])

    def test_a_correction_updates_a_story_arc_step(self) -> None:
        first = self.commit(story("Grid", GRID, arc="Grid buildout", delta="Wrong."))
        self.commit(story("Grid", GRID, arc="Grid buildout", delta="Right."), replaces=first["saved_issue_id"])
        arcs = [d for _, d in self.db.list_docs(f"users/{UID}/story_arcs")]
        self.assertEqual([m["delta"] for a in arcs for m in a["milestones"]], ["Right."])
        self.assertEqual(arcs[0]["current_state"], "Right.")

    def test_a_correction_drops_a_wrong_link(self) -> None:
        first = self.commit(story("Grid", "https://example.org/wrong"))
        self.commit(story("Grid", GRID), replaces=first["saved_issue_id"])
        seen = {d["canonical_url"] for _, d in self.db.list_docs(f"users/{UID}/seen_urls")}
        self.assertEqual(seen, {GRID})

    def test_a_correction_works_with_story_history_off(self) -> None:
        self.call("broadsheet_profile", {"action": "set", "updates": {"story_history": False}})
        arc = {"arc": "Grid buildout", "delta": "A deal was signed."}
        first = self.commit(story("Grid", GRID, **arc))
        self.commit(story("Grid deal", GRID, **arc), replaces=first["saved_issue_id"])
        seen = {d["canonical_url"] for _, d in self.db.list_docs(f"users/{UID}/seen_urls")}
        self.assertEqual(seen, {GRID})
        arcs = [d for _, d in self.db.list_docs(f"users/{UID}/story_arcs")]
        self.assertEqual([m["headline"] for a in arcs for m in a["milestones"]], ["Grid deal"])

    def test_a_delivered_article_can_come_back_until_it_is_marked_read(self) -> None:
        links = {"source_ids": [CHIPS, GRID], "source_kind": "url"}
        for source_kind in ("url", "rss"):
            res = self.commit(story("Chips", CHIPS), story("Grid", GRID), **{**links, "source_kind": source_kind})
            self.assertEqual(res["digested_sources_added"], 0)
        # Links that earlier versions recorded as covered don't count either.
        self.db.set_doc(f"users/{UID}/digested_sources/{canonical_source_hash(GRID, 'url')}", {"source_kind": "url"})
        self.assertEqual(self.call("broadsheet_filter_digested", links)["already_digested"], [])

        self.call("broadsheet_mark_read", {"stories": [story("Chips", CHIPS)], "read": True})
        res = self.call("broadsheet_filter_digested", links)
        self.assertEqual([res["new"], res["already_digested"]], [[GRID], [CHIPS]])

    def test_a_built_issue_has_no_search_redirect_link(self) -> None:
        dirty = {
            "headline": "Chips",
            "tldr": f"Prices rose [1]. {REDIRECT} Sources: [1] example.com",
            "why_it_matters": f"See [the report]({REDIRECT}) and [the data]({GRID}).",
            "sources": [{"label": "example.com", "url": REDIRECT}, {"label": "Data", "url": GRID}],
        }
        only_redirect = {"headline": "Water", "tldr": "Levels fell.", "sources": [{"label": "a", "url": REDIRECT}]}
        markdown = f"## 1. Chips\n**What's the TL;DR**\nPrices rose.\n**Sources**\n1. [a]({REDIRECT})\n"
        built = self.call("broadsheet_build", {"stories": [dirty, only_redirect]})
        self.assertNotIn("grounding-api-redirect", json.dumps(built))
        chips, water = built["bundle"]["editions"][0]["stories"]
        self.assertEqual(chips["tldr_html"], "Prices rose.")
        self.assertIn("See the report and <a href=", chips["why_html"])
        self.assertEqual([[lk["url"] for lk in st["links"]] for st in (chips, water)], [[GRID], []])
        warnings = built["editorial_quality"]["warnings"]
        self.assertTrue(any('"Water": removed a search redirect link' in w for w in warnings), warnings)

        for name, args in (
            ("broadsheet_build", {"markdown": markdown}),
            ("broadsheet_ingest_markdown", {"markdown": markdown}),
            ("broadsheet_render", {"bundle": self.with_redirect(built["bundle"])}),
        ):
            with self.subTest(tool=name, args=list(args)):
                self.assertNotIn("grounding-api-redirect", json.dumps(self.call(name, args)))

    @staticmethod
    def with_redirect(source: dict[str, Any]) -> dict[str, Any]:
        out = json.loads(json.dumps(source))
        out["editions"][0]["stories"][0]["links"].append({"index": 9, "label": "a", "url": REDIRECT})
        return out

    def test_a_go_deeper_link_from_google_search_is_kept(self) -> None:
        built = self.call("broadsheet_build", {"stories": [story("Chips", CHIPS)]})["bundle"]
        built["editions"][0]["stories"][0]["links"].append({"index": 9, "label": "a", "url": REDIRECT, "is_deeper": True})
        res = self.call("broadsheet_render", {"bundle": built, "include_html": False})
        self.assertIn(REDIRECT, [lk["url"] for lk in res["bundle"]["editions"][0]["stories"][0]["links"]])

    def test_an_unknown_issue_id_adds_the_issue_with_a_warning(self) -> None:
        self.commit(story("Chips", CHIPS))
        res = self.commit(story("Grid", GRID), replaces="issue-0000")
        self.assertEqual(self.headlines(), {"Chips", "Grid"})
        self.assertIn("No saved issue has the ID", res["warnings"][0])

    def test_old_and_incomplete_stories_are_named_but_saved(self) -> None:
        today = dt.datetime.now(dt.timezone.utc).date()
        self.commit(story("Rates", "https://example.net/rates"))
        stories = [
            story("Chips", CHIPS, more_details="Memory costs.", published=today.isoformat()),
            story("Grid", "https://example.org/", more_details="A vote.", published=(today - dt.timedelta(days=60)).isoformat()),
        ]
        built = self.call("broadsheet_build", {"stories": stories})
        res = self.call("broadsheet_commit_issue", {"bundle": built["bundle"], "sources_checked": ["feeds"]})
        self.assertEqual(res["stories_recorded"], 2)
        for warnings in (built["editorial_quality"]["warnings"], res["warnings"]):
            self.assertTrue(any("Story 2 was published before" in w for w in warnings), warnings)
            self.assertTrue(any("bare homepage is linked in story 2." in w for w in warnings), warnings)

    def test_source_labels_and_access_are_kept(self) -> None:
        sources = [
            {"label": "Post", "url": CHIPS, "role": "primary", "access": "paid"},
            {"label": "Talk", "url": GRID, "role": "Rumor", "access": "maybe"},
        ]
        self.commit({"headline": "Chips", "tldr": "Costs rose.", "sources": sources})
        expected = [
            {"label": "Post", "url": CHIPS, "role": "Primary", "access": "paid"},
            {"label": "Talk", "url": GRID},
        ]
        month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
        self.assertEqual(self.store.export_history_month(UID, month)["delivered_stories"][0]["sources"], expected)
        other = FirestoreMemoryStore(InMemoryFirestoreClient())
        other.import_snapshot(UID, {"schema_version": "2.0", **self.store.export_history_month(UID, month)})
        kept = other.recall(UID, "", kind="delivered")["delivered_stories"]
        self.assertEqual(kept[0]["sources"], expected)

    def test_story_numbers_are_unique_when_rendered(self) -> None:
        built = self.call("broadsheet_build", {"stories": [story("Chips", CHIPS), story("Grid", GRID)]})["bundle"]
        for st in built["editions"][0]["stories"]:
            st["number"] = 1
        safe = sanitize_bundle_for_render(built)
        self.assertEqual([st["number"] for st in safe["editions"][0]["stories"]], [1, 2])

    def test_short_line_ends_at_a_sentence(self) -> None:
        text = "The board approved the plan on Friday. " + "It then listed many more details about the plan " * 5
        line = short_line({"id": "x", "issue_date": "2026-12-26", "headline": "h", "tldr": text})
        self.assertEqual(line["tldr"], "The board approved the plan on Friday.")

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
