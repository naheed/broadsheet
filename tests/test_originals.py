"""What an assistant sent is kept unchanged beside what Broadsheet showed, for the reader's own account only."""

from __future__ import annotations

import copy
import datetime as dt
import io
import json
import os
import sys
import threading
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "skills" / "broadsheet" / "scripts"), str(ROOT / "tools")]
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

import core.originals as originals  # noqa: E402
import mcp_server  # noqa: E402
import show_original  # noqa: E402
from core.cloud_memory import FirestoreError, FirestoreMemoryStore, InMemoryFirestoreClient, RestFirestoreClient  # noqa: E402

UID = "reader_0001"
BOTH = frozenset({"broadsheet:read", "broadsheet:write"})
PASSAGE = "Batteries supplied 38 percent of evening demand, a zebra-striped record. Sent to me@example.com"
SENT = {
    "stories": [
        {
            "headline": "Batteries meet demand  ",
            "tldr": "Batteries met 38% of <b>evening</b> demand.",
            "why_it_matters": "Order early.",
            "evidence": [PASSAGE],
            "sources": [{"label": "Grid", "url": "https://mail.google.com/mail/u/0/#search/grid?utm_source=x"}],
            "made_up_field": {"kept": "too \u2713"},
        }
    ],
    "timezone": "America/Los_Angeles",
}


class OriginalsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = InMemoryFirestoreClient()
        self.store = FirestoreMemoryStore(self.db)
        self.server = mcp_server.BroadsheetMCPServer(remote_mode=True, cloud_memory=self.store, keep_originals=True)

    def call(self, name: str, args: dict, *, uid: str | None = UID, scopes: frozenset = BOTH) -> dict:
        return self.server.call_tool(name, args, auth_uid=uid, auth_scopes=scopes)

    def recall(self, uid: str = UID, **args: object) -> dict:
        return self.call("broadsheet_recall", args, uid=uid)["structuredContent"]

    def newest(self) -> dict:
        return self.recall(original_id=self.recall(kind="originals")["originals"][0]["id"])["original"]

    def kept(self) -> list[str]:
        return [k for k in self.db._docs if "/issue_originals/" in k and not k.endswith("/cleared")]

    def test_keeps_what_was_sent_unchanged_beside_what_was_shown(self) -> None:
        sent = copy.deepcopy(SENT)
        built = self.call("broadsheet_build", sent)["structuredContent"]
        got = self.newest()
        self.assertEqual(got["received"], SENT)
        self.assertEqual(got["presented"], json.loads(json.dumps(built["bundle"])))
        self.assertNotIn("zebra", json.dumps(got["presented"]))
        self.assertEqual((got["tool"], got["issue_id"]), ("broadsheet_build", built["issue_id"]))
        self.assertEqual(got["warnings"], built["editorial_quality"]["warnings"])

    def test_committed_issue_is_kept_with_its_saved_id(self) -> None:
        bundle = self.call("broadsheet_build", copy.deepcopy(SENT))["structuredContent"]["bundle"]
        saved = self.call("broadsheet_commit_issue", {"bundle": bundle, "source_ids": ["m1"]})["structuredContent"]
        got = self.newest()
        self.assertEqual(got["issue_id"], saved["saved_issue_id"])
        self.assertEqual(got["received"]["source_ids"], ["m1"])

    def test_feed_issue_keeps_what_the_server_fetched(self) -> None:
        feed = (ROOT / "examples" / "sample-feed.xml").read_text(encoding="utf-8")
        with mock.patch("ingest.rss_adapter.safe_fetch_text", return_value=feed):
            res = self.call("broadsheet_build", {"rss_urls": ["https://example.com/feed.xml"]})
        self.assertFalse(res["isError"], res)
        got = self.newest()
        self.assertTrue(originals.headlines_of(got["fetched"]))
        self.assertEqual(got["received"], {"rss_urls": ["https://example.com/feed.xml"]})

    def test_failed_calls_are_kept_with_the_error(self) -> None:
        self.assertTrue(self.call("broadsheet_build", {"stories": [{"tldr": "x"}], "markdown": "both"})["isError"])
        got = self.newest()
        self.assertIn("exactly one", got["error"])
        self.assertEqual(got["received"]["markdown"], "both")
        with mock.patch.object(self.server, "_dispatch_tool", side_effect=KeyError("private words")):
            with self.assertRaises(KeyError):
                self.call("broadsheet_build", {"markdown": "crash"})
        self.assertEqual(self.newest()["error"], "KeyError")

    def test_large_and_odd_text_survives(self) -> None:
        sent = {"markdown": "\u65e5\u672c\u8a9e\ud83d " * 100_000, "stories": [1]}
        self.call("broadsheet_build", sent)
        self.assertEqual(self.newest()["received"], sent)
        self.assertGreater(len(self.kept()), 1)
        for key in self.kept():
            self.assertLess(len(json.dumps(self.db._docs[key], ensure_ascii=False).encode("utf-8")), 1_000_000)
        self.assertEqual(len(self.recall(kind="originals")["originals"]), 1)

    def test_only_the_reader_can_open_an_original(self) -> None:
        self.call("broadsheet_build", copy.deepcopy(SENT))
        record_id = self.recall(kind="originals")["originals"][0]["id"]
        self.assertEqual(self.recall("reader_0002", kind="originals")["originals"], [])
        for bad in (record_id, f"../../{UID}/issue_originals/{record_id}"):
            self.assertTrue(self.call("broadsheet_recall", {"original_id": bad}, uid="reader_0002")["isError"])

    def test_list_has_details_but_no_content(self) -> None:
        self.call("broadsheet_build", copy.deepcopy(SENT))
        self.assertNotIn("zebra", json.dumps(self.recall(kind="originals")))
        today = dt.datetime.now(dt.timezone.utc).date()
        self.assertEqual(len(self.recall(kind="originals", date_from=today.isoformat())["originals"]), 1)
        before = (today - dt.timedelta(days=2)).isoformat()
        self.assertEqual(self.recall(kind="originals", date_to=before)["originals"], [])

    def test_nothing_is_kept_when_off_signed_out_or_without_write_access(self) -> None:
        self.call("broadsheet_build", copy.deepcopy(SENT), scopes=frozenset({"broadsheet:read"}))
        self.server.call_tool("broadsheet_build", copy.deepcopy(SENT))
        self.call("broadsheet_profile", {"action": "set", "updates": {"story_history": False}})
        self.call("broadsheet_build", copy.deepcopy(SENT))
        self.assertEqual(self.kept(), [])
        with mock.patch.dict(os.environ, {"BROADSHEET_KEEP_ORIGINALS": ""}):
            self.assertFalse(mcp_server.BroadsheetMCPServer(remote_mode=True).keep_originals)

    def test_off_switch_reset_and_delete_remove_originals(self) -> None:
        for name, args in (
            ("broadsheet_profile", {"action": "set", "updates": {"story_history": False}}),
            ("broadsheet_reset_history", {"confirm": True}),
            ("broadsheet_delete_my_data", {"confirm": True}),
        ):
            self.call("broadsheet_profile", {"action": "set", "updates": {"story_history": True}})
            self.call("broadsheet_build", copy.deepcopy(SENT))
            self.assertEqual(len(self.kept()), 1)
            self.assertFalse(self.call(name, args)["isError"])
            self.assertEqual(self.kept(), [], name)

    def test_expires_after_90_days(self) -> None:
        now = dt.datetime.now(dt.timezone.utc)
        self.store.originals.save(UID, {"received": "{}"}, {"tool": "t"}, now=now - dt.timedelta(days=91))
        doc = self.db._docs[self.kept()[0]]
        self.assertEqual(type(doc["ttl_at"]).__name__, "FirestoreTimestamp")
        self.assertEqual(self.recall(kind="originals")["originals"], [])
        self.assertTrue(self.call("broadsheet_recall", {"original_id": self.kept()[0].split("/")[-1]})["isError"])
        self.call("broadsheet_build", copy.deepcopy(SENT))
        self.assertEqual(len(self.kept()), 1)

    def test_oldest_are_removed_past_the_limit(self) -> None:
        with mock.patch.object(originals, "MAX_DOCS_PER_READER", 3):
            for number in range(5):
                self.call("broadsheet_build", {"markdown": f"# {number}"})
        kept = [self.recall(original_id=o["id"])["original"] for o in self.recall(kind="originals")["originals"]]
        self.assertEqual([o["received"]["markdown"] for o in kept], ["# 4", "# 3", "# 2"])

    def test_reader_is_told_once(self) -> None:
        texts = [
            [c["text"] for c in self.call("broadsheet_build", copy.deepcopy(SENT))["content"]] for _ in range(2)
        ]
        self.assertEqual([mcp_server.KEPT_NOTICE in t for t in texts], [True, False])

    def test_a_slow_save_cannot_bring_back_a_deleted_original(self) -> None:
        for name, args in (
            ("broadsheet_reset_history", {"confirm": True}),
            ("broadsheet_delete_my_data", {"confirm": True}),
            ("broadsheet_profile", {"action": "set", "updates": {"story_history": False}}),
        ):
            real, paused, resume = self.db.set_doc, threading.Event(), threading.Event()

            def slow(path: str, data: dict) -> None:
                if "content" in data:
                    paused.set()
                    resume.wait(5)
                real(path, data)

            with mock.patch.object(self.db, "set_doc", slow), mock.patch.object(mcp_server, "KEEP_ORIGINAL_SECONDS", 0.05):
                res = self.call("broadsheet_build", copy.deepcopy(SENT))
                self.assertIn(mcp_server.KEPT_NOTICE, [c["text"] for c in res["content"]])
                self.assertTrue(paused.wait(5))
                self.assertFalse(self.call(name, args)["isError"])
                resume.set()
                for thread in threading.enumerate():
                    if thread.name == "broadsheet-originals":
                        thread.join(5)
            self.assertEqual(self.kept(), [], name)

    def test_originals_are_kept_again_after_a_reset(self) -> None:
        self.call("broadsheet_reset_history", {"confirm": True})
        self.call("broadsheet_build", copy.deepcopy(SENT))
        self.assertEqual(len(self.recall(kind="originals")["originals"]), 1)

    def test_a_failed_save_never_breaks_the_issue_or_logs_content(self) -> None:
        log = io.StringIO()
        with mock.patch.object(self.db, "set_doc", side_effect=FirestoreError("zebra")), redirect_stderr(log):
            res = self.call("broadsheet_build", copy.deepcopy(SENT))
        self.assertFalse(res["isError"])
        self.assertEqual(len(res["content"]), 1)
        self.assertIn("not kept: FirestoreError", log.getvalue())
        self.assertNotIn("zebra", log.getvalue())

    def test_tool_descriptions_say_what_is_kept(self) -> None:
        def described(**who: object) -> str:
            return next(t for t in self.server.list_tools(**who) if t["name"] == "broadsheet_build")["description"]

        signed_in = described(auth_uid=UID, auth_scopes=BOTH)
        self.assertIn("90 days", signed_in)
        self.assertNotIn("zero server retention", signed_in)
        self.assertIn("zero server retention", described())

    def test_database_requests_leave_out_the_content(self) -> None:
        client = RestFirestoreClient("p")
        with mock.patch.object(client, "_request", return_value={}) as request:
            client.list_docs("users/a/issue_originals", fields=["expires_at", "tool"])
        self.assertIn("&mask.fieldPaths=expires_at&mask.fieldPaths=tool", request.call_args.args[1])

    def test_side_by_side_page_shows_both_and_runs_nothing_that_was_sent(self) -> None:
        sent = copy.deepcopy(SENT)
        sent["stories"][0]["evidence"].append("</pre><script>alert(1)</script>")
        self.call("broadsheet_build", sent)
        page = show_original.compare_page(self.newest())
        self.assertIn("zebra-striped", page)
        self.assertIn("Batteries meet demand", page)
        self.assertNotIn("<script>alert(1)", page)
        self.assertIn('sandbox="allow-scripts"', page)


if __name__ == "__main__":
    unittest.main()
