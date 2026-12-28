"""Tests for keeping the Managing Editor's work when one try or one story fails."""

from __future__ import annotations

import json
import sys
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "broadsheet" / "scripts"))

from core import editor  # noqa: E402
from core.editor import EditorHTTPError, ingest_stories, maybe_edit_bundle  # noqa: E402
from core.schema import validate_bundle  # noqa: E402


def _story(name: str, url: str = "", tldr: str = "") -> dict[str, Any]:
    return {
        "headline": f"{name} opens an office",
        "tldr": tldr or f"{name} opened an office in the city.",
        "why_it_matters": "Check the hiring page.",
        "sources": [{"label": name, "url": url or f"https://{name.lower()}.example/news"}],
    }


def _response(stories: list[dict[str, Any]], intro: str = "") -> dict[str, Any]:
    text = json.dumps({"stories": stories, "intro": intro})
    return {"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}


def _edit(raw: list[dict[str, Any]], edited: list[dict[str, Any]], intro: str = ""):
    bundle = ingest_stories(raw, timestamp_iso="2026-12-26")
    out, report = maybe_edit_bundle(bundle, mode="on", transport_fn=lambda *_a, **_k: _response(edited, intro))
    return out, report


def _headlines(bundle: dict[str, Any]) -> list[str]:
    return [st["headline"] for st in bundle["editions"][0]["stories"]]


class PartialEditTests(unittest.TestCase):
    def test_only_the_failed_story_goes_back_to_its_draft(self) -> None:
        raw = [_story("Alpha"), _story("Beta"), _story("Gamma")]
        good = [{**st, "headline": st["headline"].replace("opens an", "gets a new")} for st in raw]
        bad = {**good[1], "tldr": "Beta raised $45 billion."}
        out, report = _edit(raw, [good[0], bad, good[2]])
        self.assertEqual((report["status"], report["comparison"]["edits_kept"]), ("applied_partly", 2))
        self.assertEqual(_headlines(out), ["Alpha gets a new office", "Beta opens an office", "Gamma gets a new office"])
        self.assertNotIn("45 billion", json.dumps(out))
        self.assertEqual([str(st["number"]) for st in out["editions"][0]["stories"]], ["1", "2", "3"])
        validate_bundle(out)

    def test_an_invented_link_is_gone_from_the_source_list_too(self) -> None:
        raw = [_story("Alpha"), _story("Beta")]
        bad = {**raw[1], "sources": [*raw[1]["sources"], {"label": "X", "url": "https://invented.example/x"}]}
        out, report = _edit(raw, [raw[0], bad])
        self.assertEqual(report["status"], "applied_partly")
        self.assertNotIn("invented.example", json.dumps(out))
        self.assertEqual(out["editions"][0]["source_count"], 2)

    def test_a_failed_merge_brings_back_every_draft_once(self) -> None:
        raw = [_story("Alpha"), _story("Beta"), _story("Gamma")]
        merged = {**raw[0], "headline": "Two offices open", "tldr": "They cost $45 billion."}
        for sources in (raw[0]["sources"] + raw[1]["sources"], raw[0]["sources"]):
            out, _ = _edit(raw, [{**merged, "sources": sources}, raw[2]])
            self.assertCountEqual(_headlines(out), [f"{n} opens an office" for n in ("Alpha", "Beta", "Gamma")])

    def test_a_draft_that_comes_back_does_not_repeat_a_kept_story(self) -> None:
        shared = "https://report.example/offices"
        raw = [_story("Alpha", shared), _story("Beta")]
        split = [{**raw[0], "headline": "Alpha moves"}, {**raw[0], "headline": "Alpha grows", "tldr": "It cost $45 billion."}]
        out, report = _edit(raw, split)
        self.assertEqual(report["status"], "fallback_guardrail")
        self.assertEqual(_headlines(out), ["Alpha opens an office", "Beta opens an office"])

    def test_nothing_is_kept_when_every_story_fails(self) -> None:
        raw = [_story("Alpha"), _story("Beta")]
        out, report = _edit(raw, [{**st, "tldr": "It cost $45 billion."} for st in raw])
        self.assertEqual((report["status"], report["applied"]), ("fallback_guardrail", False))
        self.assertNotIn("45 billion", json.dumps(out))


class RetryTests(unittest.TestCase):
    def run_with(self, *outcomes: Any, seconds_each: float = 1.0):
        """Run one edit on a fake clock, where each try takes `seconds_each`."""
        clock, timeouts, queue = [100.0], [], list(outcomes)

        def transport(_payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            timeouts.append(timeout_s)
            clock[0] += seconds_each
            outcome = queue.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        def sleep(seconds: float) -> None:
            clock[0] += seconds

        fake = mock.Mock(monotonic=lambda: clock[0], sleep=sleep)
        with mock.patch.object(editor, "time", fake):
            _, report = maybe_edit_bundle(
                ingest_stories([_story("Alpha")], timestamp_iso="2026-12-26"), mode="on", timeout_s=10, transport_fn=transport
            )
        return report, timeouts, clock[0] - 100.0

    def test_a_quick_error_is_tried_once_more_in_the_same_time_limit(self) -> None:
        good = _response([_story("Alpha")])
        for error in (EditorHTTPError(503, ""), EditorHTTPError(429, ""), urllib.error.URLError("reset"), {"steps": []}):
            report, timeouts, _ = self.run_with(error, good)
            self.assertEqual((report["status"], report["comparison"]["attempts"]), ("applied", 2), error)
            self.assertEqual(timeouts, [10, 8.5])

    def test_no_second_try_when_it_would_not_help_or_would_be_slow(self) -> None:
        for error, seconds in (
            (EditorHTTPError(400, ""), 1.0),
            (TimeoutError(), 10.0),
            (urllib.error.URLError(TimeoutError()), 1.0),
            (EditorHTTPError(503, ""), 5.0),
        ):
            report, timeouts, _ = self.run_with(error, seconds_each=seconds)
            self.assertEqual(report["status"], "fallback_error")
            self.assertEqual(len(timeouts), 1, error)

    def test_two_errors_fall_back_to_the_draft(self) -> None:
        report, _, waited = self.run_with(EditorHTTPError(503, ""), EditorHTTPError(503, ""))
        self.assertEqual((report["status"], report["http_status"]), ("fallback_error", 503))
        self.assertLess(waited, 10)


if __name__ == "__main__":
    unittest.main()
