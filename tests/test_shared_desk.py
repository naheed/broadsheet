"""One reader, several apps: each source keeps its place, and simultaneous saves all count."""

from __future__ import annotations

import datetime as dt
import os
import sys
import threading
import unittest
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "broadsheet" / "scripts"
sys.path.insert(0, str(SCRIPTS))
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient, tracked_sources  # noqa: E402
from mcp_server import SERVER_V2_INSTRUCTIONS, BroadsheetMCPServer  # noqa: E402

UID = "reader_0001"
SCOPES = frozenset({"broadsheet:read", "broadsheet:write"})


def at(day: int, hour: int = 8) -> str:
    return f"2026-12-{day:02}T{hour:02}:00:00Z"


def when(day: int, hour: int = 8) -> dt.datetime:
    return dt.datetime(2026, 12, day, hour, tzinfo=dt.timezone.utc)


def issue(day: int, headline: str, *, source_kind: str = "markdown", arc: str = "") -> dict[str, Any]:
    story = {"headline": headline, "tldr_html": "Summary.", "links": [{"label": "A", "url": f"https://example.com/{day}"}]}
    if arc:
        story["arc"] = arc
    return {"source_kind": source_kind, "editions": [{"date_iso": f"2026-12-{day:02}", "stories": [story]}]}


class DeskTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db = InMemoryFirestoreClient()
        self.store = FirestoreMemoryStore(self.db)

    def windows(self, day: int, hour: int = 8) -> dict[str, Any]:
        return self.store.get_catchup_state(UID, now=when(day, hour))["source_windows"]

    def feed_list(self) -> list[str]:
        return self.store.get_profile(UID)[0]["rss_feeds"]


class TestSourcePlaces(DeskTestCase):
    def test_app_without_gmail_never_moves_the_gmail_place(self) -> None:
        self.store.commit_issue(UID, issue(14, "Mail"), source_ids=["g1"], sources_checked=["gmail"], timestamp_iso=at(14))
        for day in range(15, 19):
            self.store.commit_issue(UID, issue(day, f"Feed {day}"), sources_checked=["feeds"], timestamp_iso=at(day))
        state = self.store.get_catchup_state(UID, now=when(18, 12))
        self.assertEqual(state["last_seen_at"], at(18))
        self.assertEqual(state["days"], 1)
        self.assertTrue(state["gmail_query"].startswith("newer_than:5d "), state["gmail_query"])
        self.assertEqual(state["source_windows"]["gmail"]["last_checked_at"], at(14))
        self.assertEqual(state["source_windows"]["gmail"]["gmail_query"], state["gmail_query"])
        self.assertEqual(state["source_windows"]["feeds"]["days"], 1)

    def test_app_without_feeds_never_moves_the_feeds_place(self) -> None:
        self.store.commit_issue(UID, sources_checked=["feeds"], timestamp_iso=at(10))
        self.store.commit_issue(UID, source_ids=["g1"], timestamp_iso=at(14))
        self.assertEqual(self.windows(14)["feeds"]["days"], 4)

    def test_gmail_is_not_assumed_when_the_app_does_not_say(self) -> None:
        self.store.commit_issue(UID, sources_checked=["gmail"], timestamp_iso=at(10))
        for kwargs in (
            {"bundle": issue(12, "Pasted")},
            {"bundle": issue(12, "Feeds", source_kind="rss")},
            {"source_ids": ["https://example.com/post"]},
            {"source_ids": ["g9"], "sources_checked": ["feeds"]},
            {"source_ids": ["g9"], "sources_checked": []},
            {},
        ):
            with self.subTest(kwargs=kwargs):
                self.store.commit_issue(UID, timestamp_iso=at(12), **kwargs)
                self.assertEqual(self.windows(12)["gmail"]["last_checked_at"], at(10))

    def test_sources_are_worked_out_for_apps_that_do_not_send_them(self) -> None:
        cases = (
            ({"source_ids": ["18f0a1"]}, ["gmail"]),
            ({"source_ids": ["AAMk1"], "source_kind": "outlook"}, ["outlook"]),
            ({"bundle": issue(12, "Feeds", source_kind="rss")}, ["feeds"]),
            ({"bundle": issue(12, "Both", source_kind="rss"), "source_ids": ["18f0a1"]}, ["feeds", "gmail"]),
        )
        for kwargs, expected in cases:
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.store.commit_issue(UID, timestamp_iso=at(12), **kwargs)["sources_checked"], expected)

    def test_commit_that_does_not_advance_moves_nothing(self) -> None:
        self.store.commit_issue(UID, sources_checked=["gmail"], timestamp_iso=at(10))
        res = self.store.commit_issue(
            UID, issue(12, "Extra"), source_ids=["g2"], sources_checked=["gmail"], advance_window=False, timestamp_iso=at(12)
        )
        self.assertEqual(res["sources_checked"], [])
        self.assertEqual(self.windows(12)["gmail"]["last_checked_at"], at(10))

    def test_existing_account_keeps_its_place(self) -> None:
        self.store.update_profile(UID, {"publication": "Mine"})
        doc = self.db.get_doc(f"users/{UID}")
        del doc["source_checks"]
        doc["last_seen_at"] = at(10)
        self.db.set_doc(f"users/{UID}", doc)
        self.assertEqual(self.windows(14)["gmail"]["days"], 4)
        # A settings change or a feeds check must not lose the Gmail place either.
        self.store.update_profile(UID, {"reader_lens": "Investor Lens"})
        self.store.commit_issue(UID, sources_checked=["feeds"], timestamp_iso=at(13))
        self.assertEqual(self.windows(14)["gmail"]["last_checked_at"], at(10))
        self.assertEqual(self.windows(14)["feeds"]["last_checked_at"], at(13))

    def test_source_never_checked_starts_with_the_first_window(self) -> None:
        self.store.commit_issue(UID, sources_checked=["feeds"], timestamp_iso=at(14))
        gmail = self.windows(14, 9)["gmail"]
        self.assertEqual((gmail["last_checked_at"], gmail["since_hours"], gmail["issue_style"]), ("", 48, "first-issue"))
        self.assertNotIn("outlook", self.windows(14, 9))

    def test_late_save_does_not_move_a_place_back(self) -> None:
        self.store.commit_issue(UID, sources_checked=["gmail"], timestamp_iso=at(14))
        self.store.commit_issue(UID, sources_checked=["gmail"], timestamp_iso=at(12))
        self.assertEqual(self.windows(14)["gmail"]["last_checked_at"], at(14))
        self.assertEqual(self.store.get_profile(UID)[0]["last_seen_at"], at(14))

    def test_reset_starts_every_source_over(self) -> None:
        self.store.commit_issue(UID, sources_checked=["gmail", "feeds"], timestamp_iso=at(14))
        self.store.update_profile(UID, {}, reset=True)
        self.assertEqual({w["last_checked_at"] for w in self.windows(14).values()}, {""})

    def test_snapshot_round_trip_keeps_each_place(self) -> None:
        self.store.commit_issue(UID, sources_checked=["gmail"], timestamp_iso=at(10))
        self.store.commit_issue(UID, sources_checked=["feeds"], timestamp_iso=at(13))
        self.store.import_snapshot("reader_0002", self.store.export_snapshot(UID))
        windows = self.store.get_catchup_state("reader_0002", now=when(14))["source_windows"]
        self.assertEqual((windows["gmail"]["last_checked_at"], windows["feeds"]["last_checked_at"]), (at(10), at(13)))

    def test_local_snapshot_does_not_claim_gmail_was_checked(self) -> None:
        self.store.commit_issue(UID, sources_checked=["gmail"], timestamp_iso=at(10))
        self.store.import_snapshot(UID, {"last_seen_at": at(13)})
        self.assertEqual(self.windows(14)["gmail"]["last_checked_at"], at(10))
        digested = [{"source_hash": "a" * 16, "source_kind": "gmail", "digested_at": at(12)}]
        self.store.import_snapshot(UID, {"last_seen_at": at(13), "digested_sources": digested})
        self.assertEqual(self.windows(14)["gmail"]["last_checked_at"], at(12))

    def test_source_names(self) -> None:
        self.assertEqual(tracked_sources(["RSS", " gmail ", "x", None, ""]), {"feeds", "gmail"})


class TestListChanges(DeskTestCase):
    A, B, C = "https://a.example/feed", "https://b.example/feed", "https://c.example/feed"

    def test_add_and_remove_single_entries(self) -> None:
        self.store.update_profile(UID, {"rss_feeds": [self.A], "priority_sources": ["Stratechery"]})
        self.store.update_profile(
            UID, {"add_rss_feeds": [self.B, self.A + "/"], "add_priority_sources": ["stratechery", "Interconnects"]}
        )
        self.assertEqual(self.feed_list(), [self.A, self.B])
        self.assertEqual(self.store.get_profile(UID)[0]["priority_sources"], ["Stratechery", "Interconnects"])
        self.store.update_profile(
            UID,
            {
                "add_rss_feeds": [self.C],
                "remove_rss_feeds": ["https://A.example/feed/"],
                "remove_priority_sources": ["STRATECHERY"],
            },
        )
        self.assertEqual(self.feed_list(), [self.B, self.C])
        self.assertEqual(self.store.get_profile(UID)[0]["priority_sources"], ["Interconnects"])

    def test_feeds_that_differ_only_in_path_case_are_both_kept(self) -> None:
        self.store.update_profile(UID, {"add_rss_feeds": ["https://a.example/Feed", self.A]})
        self.assertEqual(len(self.feed_list()), 2)

    def test_bad_changes_are_refused_and_nothing_is_saved(self) -> None:
        full = [f"https://a.example/{i}" for i in range(100)]
        self.store.update_profile(UID, {"rss_feeds": full})
        for updates in (
            {"add_rss_feeds": [self.B]},
            {"add_rss_feeds": ["file:///etc/passwd"]},
            {"add_rss_feeds": self.B},
            {"rss_feeds": [self.A], "add_rss_feeds": [self.B]},
            {"add_priority_sources": ["someone@example.com"]},
        ):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.store.update_profile(UID, updates)
        self.assertEqual(self.feed_list(), full)
        # Swapping one entry still works on a full list.
        self.store.update_profile(UID, {"add_rss_feeds": [self.B], "remove_rss_feeds": [full[0]]})
        self.assertEqual(len(self.feed_list()), 100)


class TestSimultaneousSaves(DeskTestCase):
    def run_together(self, jobs: list[Any]) -> None:
        barrier, errors = threading.Barrier(len(jobs)), []

        def run(job: Any) -> None:
            barrier.wait()
            try:
                job()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

    def interleave(self, path: str, other: Any) -> None:
        """Let another app save right before the next conditional write to `path`."""
        for name in ("update_doc_if_unmodified", "create_doc"):
            original = getattr(self.db, name)

            def hook(p: str, *args: Any, _original: Any = original, **kwargs: Any) -> None:
                if p == path and not fired:
                    fired.append(p)
                    other()
                _original(p, *args, **kwargs)

            fired: list[str] = []
            setattr(self.db, name, hook)

    def test_arc_update_from_another_app_survives(self) -> None:
        for existing in (False, True):
            with self.subTest(existing=existing):
                self.setUp()
                if existing:
                    self.store.upsert_arc_milestone(UID, "Acme", milestone_headline="First", date_iso="2026-12-10")
                self.interleave(
                    f"users/{UID}/story_arcs/acme",
                    lambda: self.store.upsert_arc_milestone(UID, "Acme", milestone_headline="From Muse", date_iso="2026-12-14"),
                )
                self.store.upsert_arc_milestone(UID, "Acme", milestone_headline="From Claude", date_iso="2026-12-14")
                milestones = self.db.get_doc(f"users/{UID}/story_arcs/acme")["milestones"]
                self.assertLessEqual({"From Muse", "From Claude"}, {m["headline"] for m in milestones})
                self.assertEqual(len({m["milestone_id"] for m in milestones}), len(milestones))

    def test_setting_changed_during_a_commit_survives(self) -> None:
        self.store.commit_issue(UID, sources_checked=["gmail"], timestamp_iso=at(10))
        self.interleave(f"users/{UID}", lambda: self.store.update_profile(UID, {"reader_lens": "Investor Lens"}))
        self.store.commit_issue(UID, sources_checked=["feeds"], timestamp_iso=at(12))
        self.assertEqual(self.store.get_profile(UID)[0]["reader_lens"], "Investor Lens")
        self.assertEqual(self.windows(12)["feeds"]["last_checked_at"], at(12))

    def test_four_apps_saving_at_once_lose_nothing(self) -> None:
        jobs: list[Any] = []
        for i, source in enumerate(("gmail", "feeds", "outlook", "gmail")):
            jobs.append(
                lambda i=i, source=source: self.store.commit_issue(
                    UID, issue(14, f"Story {i}", arc="Acme"), sources_checked=[source], timestamp_iso=at(14, 8 + i)
                )
            )
            jobs.append(lambda i=i: self.store.update_profile(UID, {"add_rss_feeds": [f"https://a.example/{i}"]}))
        self.run_together(jobs)
        self.assertEqual(len(self.db.get_doc(f"users/{UID}/story_arcs/acme")["milestones"]), 4)
        self.assertEqual(sorted(self.feed_list()), [f"https://a.example/{i}" for i in range(4)])
        places = {k: v["last_checked_at"] for k, v in self.windows(15).items()}
        self.assertEqual(places, {"gmail": at(14, 11), "feeds": at(14, 9), "outlook": at(14, 10)})
        self.assertEqual(len(self.store.recall(UID, kind="delivered")["delivered_stories"]), 4)


class TestTools(DeskTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.server = BroadsheetMCPServer(remote_mode=True, stateless=True, cloud_memory=self.store)

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        res, _ = self.server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
            auth_uid=UID,
            auth_scopes=SCOPES,
        )
        return res["result"]

    def test_feed_only_app_then_gmail_app(self) -> None:
        self.call("broadsheet_profile", {"action": "set", "updates": {"add_rss_feeds": ["https://a.example/feed"]}})
        done = self.call("broadsheet_commit_issue", {"sources_checked": ["feeds"]})["structuredContent"]
        self.assertEqual(done["sources_checked"], ["feeds"])
        state = self.call("broadsheet_catchup_state", {})["structuredContent"]
        self.assertEqual(state["rss_feeds"], ["https://a.example/feed"])
        self.assertEqual(state["source_windows"]["gmail"]["last_checked_at"], "")
        self.assertTrue(state["source_windows"]["feeds"]["last_checked_at"])
        self.assertTrue(self.call("broadsheet_commit_issue", {"sources_checked": "feeds"})["isError"])

    def test_instructions_cover_apps_without_gmail(self) -> None:
        self.assertIn("sources_checked", SERVER_V2_INSTRUCTIONS)
        self.assertIn("Don't ask them to connect Gmail", SERVER_V2_INSTRUCTIONS)


if __name__ == "__main__":
    unittest.main()
