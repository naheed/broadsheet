"""Tests for checking email and paid stories against the exact quotes that the assistant sends."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "broadsheet" / "scripts"))
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

from core import article  # noqa: E402
from core.editor import collect_quotes, ingest_stories, quote_warnings  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402

EMAIL = "https://mail.google.com/mail/u/0/#search/grid+batteries"
PUBLIC = "https://news.example.com/grid"
QUOTE = "Batteries supplied 38 percent of evening demand, a zebra-striped record"


def _story(evidence=None, *, url: str = EMAIL, tldr: str = "Batteries met 38% of evening demand.", **source):
    story = {"headline": "Batteries meet demand", "tldr": tldr, "sources": [{"label": "Grid", "url": url, **source}]}
    return story if evidence is None else {**story, "evidence": evidence}


def _warnings(story, articles=None) -> list[str]:
    bundle = ingest_stories([story], timestamp_iso="2026-12-26")
    return quote_warnings(collect_quotes([story], bundle), bundle, bundle, articles or {})


class QuoteWarningTests(unittest.TestCase):
    def test_figure_in_a_quote_passes_and_another_figure_does_not(self) -> None:
        self.assertEqual(_warnings(_story([QUOTE])), [])
        got = _warnings(_story([QUOTE], tldr="Batteries met 61% of evening demand."))
        self.assertEqual(len(got), 1)
        self.assertIn("61", got[0])

    def test_asks_for_quotes_from_email_and_paid_posts_only(self) -> None:
        self.assertIn("evidence", _warnings(_story())[0])
        self.assertIn("evidence", _warnings(_story(url=PUBLIC, access="paid"))[0])
        self.assertEqual(_warnings(_story(url=PUBLIC)), [])

    def test_public_article_that_was_read_needs_no_quotes(self) -> None:
        read = {article.article_key(PUBLIC): {"url": PUBLIC, "status": "read", "title": "", "text": "38 percent", "words": 2}}
        self.assertEqual(_warnings(_story(url=PUBLIC), read), [])

    def test_addresses_are_removed_and_the_passage_kept(self) -> None:
        story = _story(["Sent to reader@example.com: revenue rose 38 percent, see https://example.com/u/991"])
        bundle = ingest_stories([story], timestamp_iso="2026-12-26")
        (quotes,) = collect_quotes([story], bundle).values()
        self.assertIn("revenue rose 38 percent", quotes[0])
        self.assertNotIn("example.com", quotes[0])
        self.assertNotIn("991", quotes[0])

    def test_a_long_passage_is_used(self) -> None:
        self.assertEqual(_warnings(_story(["word " * 200 + "38 percent"])), [])

    def test_malformed_evidence_does_not_break_the_check(self) -> None:
        for bad in ("text", {"a": 1}, [None, 3, ""]):
            self.assertIn("evidence", _warnings(_story(bad))[0])


    def test_stories_with_the_same_headline_keep_their_own_quotes(self) -> None:
        stories = [
            _story([QUOTE], tldr="Batteries met 61% of evening demand."),
            _story(["Batteries met 61 percent"], tldr="Another region reached 61%.", url=EMAIL + "+west"),
        ]
        bundle = ingest_stories(stories, timestamp_iso="2026-12-26")
        got = quote_warnings(collect_quotes(stories, bundle), bundle, bundle, {})
        self.assertEqual(len(got), 1)

    def test_a_figure_that_the_editor_removed_is_not_reported(self) -> None:
        story = _story([QUOTE], tldr="Batteries met 61% of evening demand.")
        draft = ingest_stories([story], timestamp_iso="2026-12-26")
        edited = ingest_stories([_story(tldr="Batteries met more demand.")], timestamp_iso="2026-12-26")
        self.assertEqual(quote_warnings(collect_quotes([story], draft), draft, edited, {}), [])


class BuildTests(unittest.TestCase):
    def test_quotes_reach_neither_the_result_nor_the_editor(self) -> None:
        sent: list[str] = []

        def transport(payload, *, api_key, timeout_s):
            sent.append(json.dumps(payload))
            text = json.dumps({"stories": json.loads(payload["input"])["draft_stories"]})
            return {"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}

        with mock.patch("sys.stderr") as log, mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            server = BroadsheetMCPServer(remote_mode=True, editor_mode="on", editor_transport_fn=transport)
            res = server.call_tool("broadsheet_build", {"stories": [_story([QUOTE], tldr="Batteries met 61% of demand.")]})
        self.assertEqual(len(sent), 1)
        for place in (json.dumps(res), sent[0], str(log.mock_calls)):
            self.assertNotIn("zebra", place)
        self.assertTrue(any("61" in w for w in res["structuredContent"]["editorial_quality"]["warnings"]))

    def test_quotes_still_count_when_a_redirect_link_is_removed(self) -> None:
        story = _story([QUOTE])
        story["sources"].append({"label": "Search", "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/a"})
        res = BroadsheetMCPServer(remote_mode=True).call_tool("broadsheet_build", {"stories": [story]})
        warnings = res["structuredContent"]["editorial_quality"]["warnings"]
        self.assertTrue(any("redirect" in w for w in warnings))
        self.assertFalse(any("evidence" in w or "quote" in w for w in warnings), warnings)


if __name__ == "__main__":
    unittest.main()
