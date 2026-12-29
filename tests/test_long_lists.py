"""Version 2.1: long feed lists, what an issue was made from, what changed, where sources differ, empty searches."""

from __future__ import annotations

import datetime as dt
import json
import sys
import unittest
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "broadsheet" / "scripts"))

import ingest.rss_adapter as rss  # noqa: E402
from core.cloud_memory import MAX_RSS_FEEDS, FirestoreMemoryStore, InMemoryFirestoreClient  # noqa: E402
from core.editor import (  # noqa: E402
    MAX_STORIES,
    build_editorial_contract,
    call_gemini_editor,
    ingest_stories,
    unsupported_numbers,
)
from core.sanitize import clean_coverage, clean_differences, sanitize_bundle_for_render  # noqa: E402
from core.urls import article_key  # noqa: E402
from ingest.rss_adapter import MAX_FEEDS, NothingNewError, ingest_rss  # noqa: E402
import mcp_server  # noqa: E402
from mcp_server import SERVER_V2_INSTRUCTIONS, BroadsheetMCPServer  # noqa: E402
from render.engine import render_bundle  # noqa: E402

UID = "reader_0001"
NOW = dt.datetime.now(dt.timezone.utc)
SCOPES = frozenset({"broadsheet:read", "broadsheet:write"})


def feed_urls(count: int) -> list[str]:
    return [f"https://feed{n}.example.com/rss" for n in range(count)]


def fake_feeds(*, per_feed: int = 3, failing: tuple[int, ...] = ()) -> Any:
    """Stand in for the network: every feed has `per_feed` articles from the last few hours."""

    def fetch(src: str, timeout: float = 0, allow_local_files: bool = False) -> str:
        n = int(src.split("feed")[1].split(".")[0])
        if n in failing:
            raise ConnectionError("down")
        items = "".join(
            f"<item><title>Feed {n} article {i}</title><link>https://feed{n}.example.com/{i}</link>"
            f"<description>{'Words ' * 2000}</description>"
            f"<pubDate>{format_datetime(NOW - dt.timedelta(hours=i + 1))}</pubDate></item>"
            for i in range(per_feed)
        )
        return f'<rss version="2.0"><channel><title>Feed {n}</title>{items}</channel></rss>'

    return mock.patch.object(rss, "_fetch_xml", fetch)


class LongFeedListTests(unittest.TestCase):
    def test_a_hundred_feeds_report_every_article_and_the_feed_that_failed(self) -> None:
        with fake_feeds(failing=(3,)):
            bundle = ingest_rss(feed_urls(100), max_stories=25, since_hours=72, list_waiting=True)
        edition = bundle["editions"][0]
        self.assertEqual(len(edition["stories"]), 25)
        self.assertEqual(edition["coverage"], {"feeds": 99, "failed": 1, "articles": 297, "unchecked": 272})
        self.assertEqual(len(edition["waiting"]), 272)
        self.assertEqual(
            edition["waiting"][0], {"title": "Feed 26 article 0", "url": "https://feed26.example.com/0", "feed": "Feed 26"}
        )
        self.assertEqual(edition["failed_feeds"], ["https://feed3.example.com/rss"])
        # A build that nobody chooses from doesn't carry the titles.
        with fake_feeds():
            self.assertNotIn("waiting", ingest_rss(feed_urls(30), max_stories=8)["editions"][0])

    def test_offset_returns_the_articles_that_did_not_fit(self) -> None:
        with fake_feeds():
            first = ingest_rss(feed_urls(10), max_stories=25, since_hours=72, list_waiting=True)["editions"][0]
            second = ingest_rss(feed_urls(10), max_stories=25, offset=25, since_hours=72, list_waiting=True)["editions"][0]
            headlines = [st["headline"] for ed in (first, second) for st in ed["stories"]]
            self.assertEqual(len(set(headlines)), 30)
            self.assertEqual([st["headline"] for st in second["stories"]], [w["title"] for w in first["waiting"]])
            self.assertEqual(second["coverage"], {"feeds": 10, "failed": 0, "articles": 30, "unchecked": 0})
            with self.assertRaisesRegex(NothingNewError, "only 30 articles"):
                ingest_rss(feed_urls(10), max_stories=25, offset=30, since_hours=72)
            with self.assertRaisesRegex(ValueError, "offset"):
                ingest_rss(feed_urls(10), offset=-1)

    def test_a_long_list_has_a_limit_a_default_period_and_more_time(self) -> None:
        with self.assertRaisesRegex(ValueError, f"at most {MAX_FEEDS}"):
            ingest_rss(feed_urls(MAX_FEEDS + 1))
        seen: dict[str, float] = {}

        def fetch(src: str, timeout: float = 0, allow_local_files: bool = False) -> str:
            seen[src] = timeout
            old = format_datetime(NOW - dt.timedelta(days=9))
            new = format_datetime(NOW - dt.timedelta(days=2))
            return (
                '<rss version="2.0"><channel><title>F</title>'
                f"<item><title>Old {src}</title><link>{src}/old</link><pubDate>{old}</pubDate></item>"
                f"<item><title>New {src}</title><link>{src}/new</link><pubDate>{new}</pubDate></item>"
                "</channel></rss>"
            )

        with mock.patch.object(rss, "_fetch_xml", fetch):
            long_list = ingest_rss(feed_urls(21), max_stories=25)["editions"][0]
            self.assertEqual(long_list["coverage"]["articles"], 21)
            self.assertTrue(all(st["headline"].startswith("New") for st in long_list["stories"]))
            self.assertGreater(max(seen.values()), 10)
            seen.clear()
            # A short list keeps every article and the shorter wait.
            self.assertEqual(ingest_rss(feed_urls(2), max_stories=25)["editions"][0]["coverage"]["articles"], 4)
            self.assertLessEqual(max(seen.values()), 10)

    def test_only_the_start_of_an_article_is_kept(self) -> None:
        parsed: list[dict[str, Any]] = []
        real = rss.parse_feed_xml

        def parse(xml_text: str, source_hint: str = "") -> list[dict[str, Any]]:
            parsed.extend(real(xml_text, source_hint=source_hint))
            return parsed

        with fake_feeds(per_feed=2), mock.patch.object(rss, "parse_feed_xml", parse):
            ingest_rss(feed_urls(1), max_stories=5, since_hours=72)
        self.assertEqual({len(it["body"]) for it in parsed}, {rss.MAX_ITEM_CHARS})

    def test_the_server_lists_what_did_not_fit_and_counts_it_as_checked(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=True)
        with fake_feeds(failing=(3,)):
            out = srv._dispatch_tool("broadsheet_ingest_rss", {"urls": feed_urls(100), "max_stories": 25, "since_hours": 72})
        self.assertEqual(out["coverage"], {"feeds": 99, "failed": 1, "articles": 297, "unchecked": 0})
        self.assertEqual(len(out["waiting"]), 272)
        self.assertNotIn("waiting", out["bundle"]["editions"][0])
        # Past 325 articles, the rest are counted as unchecked.
        with fake_feeds(per_feed=4):
            out = srv._dispatch_tool("broadsheet_ingest_rss", {"urls": feed_urls(100), "max_stories": 25, "since_hours": 72})
        self.assertEqual(out["coverage"]["unchecked"], 400 - 25 - rss.MAX_WAITING)
        self.assertEqual(len(out["waiting"]), rss.MAX_WAITING)

    def test_the_sample_says_how_many_articles_it_read(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=True)
        sample = {"ai-tech": {**mcp_server.DEMO_FEED_PRESETS["ai-tech"], "urls": feed_urls(4)}}
        with fake_feeds(), mock.patch.dict(mcp_server.DEMO_FEED_PRESETS, sample):
            out = srv._dispatch_tool("broadsheet_ingest_rss", {"demo": True})
        self.assertIn("scanned 12 articles across 4 overlapping feeds", out["synthesis_guidance"])

    def test_a_feed_build_counts_its_own_articles(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=True)
        with fake_feeds():
            out = srv._dispatch_tool(
                "broadsheet_build",
                {"rss_urls": feed_urls(30), "include_html": True, "coverage": {"feeds": 1, "failed": 0, "articles": 1, "unchecked": 0}},
            )
        edition = out["bundle"]["editions"][0]
        self.assertEqual(edition["coverage"], {"feeds": 30, "failed": 0, "articles": 90, "unchecked": 82})
        self.assertIn("Made from 8 of 90 articles in 30 feeds. Ask in chat for the rest.", out["html"])

    def test_tools_accept_a_hundred_feeds(self) -> None:
        tools = {t["name"]: t for t in BroadsheetMCPServer(remote_mode=True).list_tools()}
        self.assertEqual(tools["broadsheet_ingest_rss"]["inputSchema"]["properties"]["urls"]["maxItems"], 100)
        self.assertEqual(tools["broadsheet_build"]["inputSchema"]["properties"]["rss_urls"]["maxItems"], 100)
        self.assertEqual(tools["broadsheet_build"]["inputSchema"]["properties"]["stories"]["maxItems"], MAX_STORIES)

    def test_a_reader_can_save_a_hundred_feeds(self) -> None:
        store = FirestoreMemoryStore(InMemoryFirestoreClient())
        self.assertEqual(MAX_RSS_FEEDS, 100)
        store.update_profile(UID, {"add_rss_feeds": feed_urls(100)})
        self.assertEqual(len(store.get_catchup_state(UID)["rss_feeds"]), 100)
        for updates in ({"add_rss_feeds": ["https://one.example.com/more"]}, {"rss_feeds": feed_urls(101)}):
            with self.subTest(updates=list(updates)), self.assertRaises(ValueError):
                store.update_profile(UID, updates)
        self.assertEqual(len(store.get_catchup_state(UID)["rss_feeds"]), 100)


def story(headline: str = "Orrin recalls its warehouse arms", **extra: Any) -> dict[str, Any]:
    return {
        "headline": headline,
        "tldr": "Orrin is recalling warehouse arms after a gripper fault.",
        "why_it_matters": "Check your own units.",
        "sources": [{"label": "Orrin", "url": f"https://example.org/{headline.lower().replace(' ', '-')}"}],
        **extra,
    }


DIFFERENCES = [
    {"source": "Orrin", "claim": "3,100 arms, counting every unit <b>shipped</b>."},
    {"source": "Dock Notes", "claim": "2,900 arms, counting only units in use."},
]


class WhatAnIssueShowsTests(unittest.TestCase):
    def build(self, **args: Any) -> dict[str, Any]:
        return BroadsheetMCPServer(remote_mode=True)._dispatch_tool("broadsheet_build", args)

    def test_build_keeps_differences_and_what_changed_as_plain_text(self) -> None:
        out = self.build(
            include_html=True,
            stories=[
                story(arc="Orrin recall", arc_id="orrin-recall", delta="Repairs now happen <i>on site</i>.", differences=DIFFERENCES),
                story("Second story", differences=[{"source": "Only one", "claim": "A claim."}]),
            ]
        )
        first, second = out["bundle"]["editions"][0]["stories"]
        self.assertEqual(
            first["differences"],
            [
                {"source": "Orrin", "claim": "3,100 arms, counting every unit shipped."},
                {"source": "Dock Notes", "claim": "2,900 arms, counting only units in use."},
            ],
        )
        self.assertEqual(first["delta"], "Repairs now happen on site.")
        # One side isn't a disagreement.
        self.assertNotIn("differences", second)
        self.assertIn("Where sources differ", out["html"])

    def test_differences_are_cleaned(self) -> None:
        many = [{"source": f"S{i}", "claim": "x" * 500} for i in range(9)]
        cleaned = clean_differences(many)
        self.assertEqual(len(cleaned), 4)
        self.assertEqual(len(cleaned[0]["claim"]), 200)
        for bad in (None, "text", [{"source": "A"}], [{"source": "A", "claim": "one"}, {"claim": "no source"}]):
            self.assertEqual(clean_differences(bad), [])

    def test_a_figure_in_a_difference_is_checked_against_the_articles(self) -> None:
        bundle = ingest_stories([story(differences=DIFFERENCES)])
        url = bundle["editions"][0]["stories"][0]["links"][0]["url"]
        text = "Orrin is recalling 3,100 warehouse arms after a gripper fault. " * 20
        articles = {article_key(url): {"url": url, "title": "Recall", "status": "read", "words": 200, "text": text}}
        flagged = unsupported_numbers(bundle, articles)
        self.assertEqual(flagged, {1: ["2900"]})

    def test_the_editor_never_sees_differences_and_a_merged_story_keeps_both(self) -> None:
        raw = ingest_stories(
            [
                story("Alpha recall widens", differences=DIFFERENCES),
                story("Beta recall widens", differences=[{"source": "C", "claim": "One."}, {"source": "D", "claim": "Two."}]),
            ]
        )

        def response(stories: list[dict[str, Any]]) -> dict[str, Any]:
            text = json.dumps({"intro": "", "stories": stories})
            return {"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}

        def keep(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            drafts = json.loads(payload["input"])["draft_stories"]
            self.assertTrue(all("differences" not in st for st in drafts))
            return response(drafts)

        def merge(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            first, second = json.loads(payload["input"])["draft_stories"]
            first["sources"] += second["sources"]
            return response([first])

        kept, _ = call_gemini_editor(raw, api_key="k", transport_fn=keep)
        self.assertEqual([len(st["differences"]) for st in kept["editions"][0]["stories"]], [2, 2])
        merged, _ = call_gemini_editor(raw, api_key="k", transport_fn=merge)
        self.assertEqual(
            [d["source"] for d in merged["editions"][0]["stories"][0]["differences"]], ["Orrin", "Dock Notes", "C", "D"]
        )

    def test_build_takes_the_assistants_counts_and_cleans_them(self) -> None:
        def coverage(raw: Any) -> Any:
            return self.build(stories=[story()], coverage=raw)["bundle"]["editions"][0]["coverage"]

        self.assertEqual(
            coverage({"feeds": 99, "failed": 1, "articles": 297, "unchecked": 0}),
            {"feeds": 99, "failed": 1, "articles": 297, "unchecked": 0},
        )
        self.assertEqual(coverage({"feeds": 2, "articles": 5, "unchecked": 50})["unchecked"], 5)
        for bad in ({}, {"feeds": 0, "articles": 9}, {"feeds": "many", "articles": -3}):
            self.assertEqual(coverage(bad), {})
        self.assertEqual(clean_coverage("12 articles"), {})

    def test_the_page_without_scripts_shows_what_is_new_and_what_it_was_made_from(self) -> None:
        bundle = ingest_stories(
            [
                story(arc="Orrin recall", arc_id="orrin-recall", delta="Repairs now happen on site.", differences=DIFFERENCES),
                story("Second story", arc="Other", arc_id="other", delta="Second story."),
            ],
            timestamp_iso="2026-12-22",
        )
        past = {"date": "Dec 18", "event_date": "2026-12-18", "text": "Orrin found the fault."}
        bundle["arcs"] = {
            "orrin-recall": {"arc_id": "orrin-recall", "title": "Orrin recall", "milestones": [past]},
            "other": {"arc_id": "other", "title": "Other", "milestones": [past]},
        }
        bundle["editions"][0]["coverage"] = {"feeds": 99, "failed": 1, "articles": 297, "unchecked": 0}
        page = render_bundle(sanitize_bundle_for_render(bundle), offline=True, auto_memory=False)
        self.assertIn('<p class="whats-new"><strong>New since Dec 18:</strong> Repairs now happen on site.</p>', page)
        # A line that only repeats the headline is left out.
        self.assertNotIn("</strong> Second story.</p>", page)
        self.assertIn("<li><strong>Dock Notes:</strong> 2,900 arms, counting only units in use.</li>", page)
        self.assertIn("<p>Made from 297 articles in 99 feeds. 1 feed didn\u2019t open.</p>", page)

    def test_instructions_drop_the_story_limit_and_cover_short_visits(self) -> None:
        rules = " ".join(build_editorial_contract()["rules"])
        tools = json.dumps(BroadsheetMCPServer(remote_mode=True).list_tools())
        for text in (rules, SERVER_V2_INSTRUCTIONS, tools):
            self.assertNotIn("up to 6", text)
            self.assertNotIn("up to 5", text)
        self.assertIn("An issue has no target length", rules)
        self.assertIn("An issue has no target length", SERVER_V2_INSTRUCTIONS)
        self.assertIn("If the reader says how long they have", rules)
        self.assertIn("`differences`", rules)
        self.assertIn("Read every title", SERVER_V2_INSTRUCTIONS)


class EmptySearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = FirestoreMemoryStore(InMemoryFirestoreClient())

    def commit(self, headline: str) -> None:
        issue = {"editions": [{"date_iso": NOW.date().isoformat(), "stories": [
            {"headline": headline, "tldr_html": "Summary.", "links": [{"label": "Wire", "url": "https://example.com/a"}]}
        ]}]}
        self.store.commit_issue(UID, issue)

    def test_an_empty_account_says_so(self) -> None:
        found = self.store.search(UID, "AI", kind="saved")
        self.assertEqual((found["saved_dispatches"], found["delivered_stories"]), ([], []))
        self.assertIn("no saved stories or past issues yet", found["message"])

    def test_an_empty_account_answers_every_kind_of_search(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=True, cloud_memory=self.store)
        for kind in ("all", "saved", "arcs", "delivered"):
            for query in (None, "", " ", "x", "zeppelin"):
                with self.subTest(kind=kind, query=query):
                    args = {"kind": kind} | ({} if query is None else {"query": query})
                    out = srv._dispatch_tool("broadsheet_recall", args, auth_uid=UID, auth_scopes=SCOPES)
                    self.assertIn("no saved stories or past issues yet", out["message"])
                    self.assertEqual((out["saved_dispatches"], out["story_arcs"], out["delivered_stories"]), ([], [], []))
                    self.assertIs(out["searched_all_articles"], True)

    def test_a_list_of_saved_stories_with_none_saved_offers_past_issues(self) -> None:
        self.commit("Chip exports face new limits")
        for query in ("", "x"):
            found = self.store.search(UID, query, kind="saved")
            self.assertIn("no saved stories yet", found["message"])
            self.assertEqual(len(found["delivered_stories"]), 1)
        self.assertIn("no Story Arcs yet", self.store.search(UID, kind="arcs")["message"])
        # With dates, an empty list doesn't mean that nothing was ever saved.
        dated = self.store.search(UID, kind="saved", date_from=NOW.date().isoformat())
        self.assertIn("No saved story matches", dated["message"])
        # Removing the last saved story leaves the same answer.
        self.store.save_dispatch(UID, {"headline": "Port tests a battery truck", "tldr": "Eighteen trucks.", "links": []})
        self.assertNotIn("message", self.store.search(UID, kind="saved"))
        self.assertEqual(self.store.remove_saved(UID, "Port tests a battery truck"), 1)
        self.assertIn("no saved stories yet", self.store.search(UID, kind="saved")["message"])

    def test_no_saved_match_offers_matching_past_stories(self) -> None:
        self.commit("Chip exports face new limits")
        found = self.store.search(UID, "chip exports", kind="saved")
        self.assertEqual(found["saved_dispatches"], [])
        self.assertEqual([st["headline"] for st in found["delivered_stories"]], ["Chip exports face new limits"])
        self.assertIn("No saved story matches", found["message"])

    def test_nothing_matching_anywhere_says_so(self) -> None:
        self.commit("Chip exports face new limits")
        for kind in ("all", "saved", "delivered"):
            with self.subTest(kind=kind):
                found = self.store.search(UID, "zeppelin", kind=kind)
                self.assertEqual(found["delivered_stories"], [])
                self.assertIn("Nothing in the reader's saved stories or past issues matches", found["message"])

    def test_an_incomplete_article_search_is_not_called_a_miss(self) -> None:
        self.commit("Chip exports face new limits")
        real = self.store.recall
        partial = lambda *a, **k: {**real(*a, **k), "searched_all_articles": False}  # noqa: E731
        with mock.patch.object(self.store, "recall", side_effect=partial):
            found = self.store.search(UID, "zeppelin")
        self.assertIn("Older articles weren't searched", found["message"])
        self.assertNotIn("Older articles", self.store.search(UID, "zeppelin")["message"])

    def test_the_editor_is_not_told_to_stop_at_six(self) -> None:
        import core.editor as editor

        self.assertNotIn("6 at most", editor._EDITOR_SYSTEM_INSTRUCTION)
        self.assertIn("Keep every distinct input story", editor._EDITOR_SYSTEM_INSTRUCTION)

    def test_singular_and_plural_find_the_same_stories(self) -> None:
        from core.history import search_root

        roots = {w: search_root(w) for w in "battery batteries recall recalls policy policies boxes box chips chip".split()}
        self.assertEqual(roots["battery"], roots["batteries"])
        self.assertEqual(roots["policy"], roots["policies"])
        self.assertEqual((roots["recalls"], roots["boxes"], roots["chips"]), ("recall", "box", "chip"))
        self.assertEqual([search_root(w) for w in ("ai", "news", "analysis", "3,100", "$14")], ["ai", "news", "analysis", "3,100", "$14"])
        self.commit("Tallis Energy will build a 400 MWh battery site in Ohio")
        self.store.save_dispatch(UID, {"headline": "Port tests a battery truck", "tldr": "Eighteen trucks.", "links": []})
        for word in ("battery", "batteries"):
            for kind, field in (("saved", "saved_dispatches"), ("delivered", "delivered_stories")):
                with self.subTest(word=word, kind=kind):
                    self.assertEqual(len(self.store.search(UID, word, kind=kind)[field]), 1)

    def test_a_match_has_no_message(self) -> None:
        self.commit("Chip exports face new limits")
        self.assertNotIn("message", self.store.search(UID, "chip exports"))
        self.assertNotIn("message", self.store.search(UID))

    def test_the_tool_passes_the_message_on(self) -> None:
        srv = BroadsheetMCPServer(remote_mode=True, cloud_memory=self.store)
        out = srv._dispatch_tool("broadsheet_recall", {"query": "AI", "kind": "saved"}, auth_uid=UID, auth_scopes=SCOPES)
        self.assertIn("no saved stories or past issues yet", out["message"])


if __name__ == "__main__":
    unittest.main()


class FailedFeedTests(unittest.TestCase):
    """A feed that fails keeps its place, so its articles come back when it opens again."""

    def setUp(self) -> None:
        self.store = FirestoreMemoryStore(InMemoryFirestoreClient())
        self.srv = BroadsheetMCPServer(remote_mode=True, stateless=True, cloud_memory=self.store)

    def ingest(self, hours: int, *, failing: tuple[int, ...] = (), tool: str = "broadsheet_ingest_rss") -> dict[str, Any]:
        key = "urls" if tool == "broadsheet_ingest_rss" else "rss_urls"
        with fake_feeds(failing=failing):
            return self.srv._dispatch_tool(
                tool, {key: feed_urls(10), "max_stories": 25, "since_hours": hours}, auth_uid=UID, auth_scopes=SCOPES
            )

    def commit(self) -> None:
        self.store.commit_issue(UID, None, sources_checked=["feeds"])

    def feeds_in(self, out: dict[str, Any]) -> set[str]:
        return {st["links"][0]["url"].split("/")[2] for st in out["bundle"]["editions"][0]["stories"]}

    def test_articles_from_a_feed_that_failed_come_back_after_a_commit(self) -> None:
        first = self.ingest(72, failing=(1, 2))
        self.assertEqual(first["coverage"]["failed"], 2)
        self.commit()
        # The next catch-up looks back one hour. Only the two feeds that failed go back further.
        second = self.ingest(1)
        self.assertEqual(self.feeds_in(second), {"feed1.example.com", "feed2.example.com"})
        self.assertEqual(second["coverage"]["articles"], 6)
        # Until that issue is saved, they stay owed.
        self.assertEqual(self.ingest(1)["coverage"]["articles"], 6)
        self.commit()
        self.assertEqual(self.ingest(1)["summary"]["story_count"], 0)

    def test_a_feed_that_fails_twice_keeps_its_first_place(self) -> None:
        self.ingest(72, failing=(1,))
        self.commit()
        with self.assertRaises(rss.FeedError):
            self.ingest(1, failing=(1,))
        self.commit()
        self.assertEqual(self.feeds_in(self.ingest(1)), {"feed1.example.com"})

    def test_an_abandoned_request_does_not_settle_a_feed(self) -> None:
        self.ingest(72, failing=(1,))
        self.commit()
        self.assertEqual(self.feeds_in(self.ingest(1)), {"feed1.example.com"})
        # That issue is never saved. The reader then gets an issue from another feed.
        with fake_feeds():
            self.srv._dispatch_tool(
                "broadsheet_ingest_rss", {"urls": feed_urls(1), "since_hours": 72}, auth_uid=UID, auth_scopes=SCOPES
            )
        self.commit()
        self.assertEqual(self.feeds_in(self.ingest(1)), {"feed1.example.com"})
        # A feed that opened long before the save isn't settled either.
        later = (NOW + dt.timedelta(hours=9)).isoformat()
        self.store.commit_issue(UID, None, sources_checked=["feeds"], timestamp_iso=later)
        self.assertIn("https://feed1.example.com/rss", self.store.feeds_behind(UID))

    def test_a_long_list_without_a_period_is_tracked(self) -> None:
        with fake_feeds(failing=(1,)):
            self.srv._dispatch_tool(
                "broadsheet_ingest_rss", {"urls": feed_urls(21), "max_stories": 25}, auth_uid=UID, auth_scopes=SCOPES
            )
        self.assertEqual(list(self.store.feeds_behind(UID)), ["https://feed1.example.com/rss"])

    def test_a_feed_build_keeps_the_place_too(self) -> None:
        self.ingest(72, failing=(1,), tool="broadsheet_build")
        self.commit()
        self.assertEqual(self.feeds_in(self.ingest(1, tool="broadsheet_build")), {"feed1.example.com"})

    def test_a_reset_forgets_the_feeds_that_failed(self) -> None:
        self.ingest(72, failing=(1,))
        self.store.reset_reading_history(UID)
        self.assertEqual(self.store.feeds_behind(UID), {})

    def test_a_signed_out_reader_and_a_sample_are_not_tracked(self) -> None:
        with fake_feeds(failing=(1,)):
            self.srv._dispatch_tool("broadsheet_ingest_rss", {"urls": feed_urls(10), "since_hours": 72})
        self.assertEqual(self.store.feeds_behind(UID), {})


class SameEventTests(unittest.TestCase):
    """Reports of one event from several feeds are found among every article, and kept together."""

    FEEDS = {
        "https://wire.example.com/rss": [
            ("Regional grid operator shortens its connection queue", "The wait fell from 41 months to 26."),
            ("Port of Calder tests electric yard trucks", "The Port of Calder will run 18 trucks through the winter."),
        ],
        "https://harbor.example.com/rss": [
            ("City council approves a new bridge toll", "Drivers will pay two dollars from March."),
            (
                "Orrin Robotics recalls 3,100 warehouse arms over a brake fault",
                "Orrin Robotics is recalling 3,100 warehouse arms after a brake failed in cold storage.",
            ),
        ],
        "https://chain.example.com/rss": [
            ("A museum reopens after two years", "The new wing holds 400 works."),
            (
                "The recall everyone in logistics is reading about",
                "Orrin Robotics is recalling 3,100 warehouse arms. Analysts at Fennick put the cost at $14 million.",
            ),
        ],
    }

    def ingest(self, max_stories: int) -> dict[str, Any]:
        def fetch(src: str, timeout: float = 0, allow_local_files: bool = False) -> str:
            items = "".join(
                f"<item><title>{title}</title><link>{src[:-3]}{i}</link><description>{text}</description>"
                f"<pubDate>{format_datetime(NOW - dt.timedelta(hours=i + 1))}</pubDate></item>"
                for i, (title, text) in enumerate(self.FEEDS[src])
            )
            return f'<rss version="2.0"><channel><title>{src[8:-16]}</title>{items}</channel></rss>'

        with mock.patch.object(rss, "_fetch_xml", fetch):
            return ingest_rss(list(self.FEEDS), max_stories=max_stories, since_hours=72, list_waiting=True)["editions"][0]

    def test_both_reports_come_first_even_when_one_article_was_asked_for(self) -> None:
        edition = self.ingest(1)
        self.assertEqual(
            [st["headline"] for st in edition["stories"]],
            ["Orrin Robotics recalls 3,100 warehouse arms over a brake fault", "The recall everyone in logistics is reading about"],
        )
        self.assertEqual(edition["coverage"], {"feeds": 3, "failed": 0, "articles": 6, "unchecked": 4})
        self.assertNotIn("reports", edition["waiting"][0])

    def test_a_waiting_title_says_how_many_feeds_report_it(self) -> None:
        with mock.patch.object(rss, "group_events", lambda items: [[0, 1], [2, 3]]):
            edition = self.ingest(1)
        self.assertEqual(len(edition["stories"]), 2)
        self.assertEqual([w.get("reports") for w in edition["waiting"]], [2, 2, None, None])

    def test_unrelated_articles_are_not_grouped(self) -> None:
        from core.events import group_events

        items = [
            {"feed": "A", "title": "OpenAI proposes speed limits for AI research", "summary": "OpenAI published a proposal."},
            {"feed": "B", "title": "OpenAI resumes testing a model that wrote poetry", "summary": "OpenAI said tests resumed."},
            {"feed": "C", "title": "Weekly links 12", "summary": ""},
            {"feed": "D", "title": "Weekly links 13", "summary": ""},
        ]
        self.assertEqual(group_events(items), [])

    def test_headlines_alone_can_show_one_event(self) -> None:
        from core.events import group_events

        titles = [
            ("Verge", "Trump refuses to sign tougher AI export control bill — but will let it become law"),
            ("TC", "Trump warns Republicans that chip export bill would make attack on Taiwan ‘inevitable’"),
            ("Ars", "Chip crunch expected to worsen in 2027 as Trump warns of “large-scale trade war”"),
            ("Ars", "2026 was the year that AI changed security forever"),
            ("TC", "2026 was the year AI pace-quitting became a thing"),
            ("TC", "AI agents are asking questions about their consciousness"),
            ("Verge", "Anthropic’s AI models could get better at evading oversight, safety researchers warn"),
            ("TC", "Inside Anthropic, AI agents run the show and humans try to catch up"),
        ]
        items = [{"feed": feed, "title": title, "summary": ""} for feed, title in titles]
        self.assertEqual(group_events(items), [[0, 1, 2]])
        short = ["IBM and AMD announce joint venture with Nvidia", "Nvidia teams up with IBM and AMD on new company"]
        self.assertEqual(group_events([{"feed": str(n), "title": t, "summary": ""} for n, t in enumerate(short)]), [[0, 1]])


class ScanTimeTests(unittest.TestCase):
    def test_the_summary_times_what_shows_before_a_story_is_opened(self) -> None:
        from core.metrics import scan_seconds

        story = {"headline": "word " * 12, "tldr_html": "<p>" + "word " * 25 + "</p>", "why_html": "word " * 25, "more_details": "word " * 900}
        self.assertEqual(scan_seconds([story]), 20)
        self.assertEqual(scan_seconds([story] * 9), 160)
        self.assertEqual(scan_seconds([]), 0)

    def test_a_build_returns_it(self) -> None:
        out = BroadsheetMCPServer(remote_mode=True)._dispatch_tool(
            "broadsheet_build",
            {"stories": [{"headline": "A port tests electric trucks", "tldr": "Eighteen trucks run all winter.",
                          "why_it_matters": "Results decide whether 140 diesel trucks are replaced.",
                          "sources": [{"label": "Harbor Post", "url": "https://harborpost.example/calder-trucks"}]}]},
        )
        self.assertEqual(out["summary"]["scan_seconds"], 5)
