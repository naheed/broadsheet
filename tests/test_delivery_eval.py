"""Check how the delivery timing counts the stories a reader can see in a build call that is still being written."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.delivery_eval import stories_shown, format_report  # noqa: E402


class TestDeliveryEval(unittest.TestCase):
    def test_counts_only_stories_shown(self) -> None:
        story = {"headline": 'A "quoted" } brace', "stats": [{"value": "1", "label": "x"}], "sources": [{"url": "u"}]}
        text = json.dumps({"publication": "stories", "stories": [story, story], "other": [{"a": 1}]})
        second = text.index("{", text.index("}, {\"headline") + 1)
        self.assertEqual(stories_shown(text[:second]), 0)
        self.assertEqual(stories_shown(text[: second + 1]), 1)
        # The last story waits for the complete call, so the partial text never counts it.
        self.assertEqual(stories_shown(text), 1)

    def test_report_compares_waiting_with_showing_stories_as_written(self) -> None:
        run = {"wanted": 5, "stories": [11.0, 13.0, 15.0, 17.0, 19.0], "all_written": 19.0}
        short = {"wanted": 5, "stories": [1.0], "all_written": 1.0}
        report = format_report([run, short], server_seconds=16)
        self.assertIn("| 5 | 1 of 2 |", report)
        self.assertIn("| Waits for the result | 35 s | 35 s | n/a | 35 s |", report)
        self.assertIn("| Shows stories as written | 11 s | 19 s | n/a | 35 s |", report)


if __name__ == "__main__":
    unittest.main()
