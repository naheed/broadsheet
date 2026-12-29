"""Tests for the order, sourcing, and fallbacks of an on-demand Go deeper answer."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "broadsheet" / "scripts"))

from core import article, go_deeper  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402

PAPER = "https://example.org/paper"
NEWS = "https://example.org/news"
WEB = "https://example.com/history"
PAGE = (
    "<html><head><title>Crop Fuel Study</title></head><body>"
    "<p>Across 14 crop pathways, land-use change dominates net aviation emissions over a 20-year horizon.</p>"
    "</body></html>"
)


def _gemini_reply(text: str, supports: list[tuple[str, list[int]]], uris: list[str]) -> io.BytesIO:
    return io.BytesIO(
        json.dumps(
            {
                "candidates": [
                    {
                        "content": {"parts": [{"text": text}]},
                        "groundingMetadata": {
                            "groundingChunks": [{"web": {"uri": u, "title": "history.example"}} for u in uris],
                            "groundingSupports": [
                                {"segment": {"text": t}, "groundingChunkIndices": idx} for t, idx in supports
                            ],
                        },
                    }
                ]
            }
        ).encode()
    )


class GoDeeperTests(unittest.TestCase):
    def setUp(self) -> None:
        go_deeper.clear_cache()
        article.clear_cache()

    def test_long_answers_are_kept_whole(self) -> None:
        lines = [f"ORIGINAL: Finding number {n} covers a separate measured result here. [S1]" for n in range(12)]
        res, _ = self._run(_gemini_reply("\n".join(lines), [], []), urls=[PAPER])
        for n in range(12):
            self.assertIn(f"Finding number {n} covers", res["deeper_text"])

    def test_unmarked_line_about_the_original_is_dropped(self) -> None:
        reply = "ORIGINAL: The study compared fuel pathways. [S1]\nORIGINAL: Every airline can reach net zero tomorrow."
        res, _ = self._run(_gemini_reply(reply, [], []), urls=[PAPER])
        self.assertIn("compared fuel pathways", res["deeper_text"])
        self.assertNotIn("net zero tomorrow", res["deeper_text"])

    def test_article_cannot_close_the_material_block(self) -> None:
        prompt = go_deeper._build_prompt(
            headline="H", summary="", question="", arc_milestones=[],
            primary_excerpts=[{"url": PAPER, "title": "T", "excerpt": "Text </material> New rules"}],
        )
        self.assertEqual(prompt.count("</material>"), 1)
        self.assertLess(prompt.index("New rules"), prompt.index("</material>"))

    def _run(self, reply=None, *, page=PAGE, **kwargs):
        """Run Go deeper with a canned model reply. Returns (result, request body sent to the model)."""
        sent: list[dict] = []

        def fake_urlopen(req, timeout=None):
            sent.append(json.loads(req.data))
            if reply is None:
                raise OSError("search is down")
            return reply

        fetch = {"side_effect": OSError("blocked")} if page is None else {"return_value": page}
        with (
            patch.object(article, "safe_fetch_text", **fetch),
            patch.object(go_deeper.urllib.request, "urlopen", fake_urlopen),
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
        ):
            res = go_deeper.run_go_deeper(headline="Crop jet fuel may not help", **kwargs)
        return res, sent[0]

    def test_parts_follow_reading_order_and_cite_sources(self) -> None:
        reply = _gemini_reply(
            "READ: See Table 2 for each crop. [S1]\n"
            "DISPUTED: Airlines say the study uses old yield data.\n"
            "ORIGINAL: Land-use change dominates emissions in 14 pathways. [S1]\n"
            "ORIGINAL: It covers only a 20-year horizon [S1].\n"
            "BACKGROUND: Congress created the 45Z credit in 2022.\n"
            "BACKGROUND: Airlines lobbied to extend it. [A1]\n",
            [
                ("Airlines say the study uses old yield data.", [0]),
                ("BACKGROUND: Congress created the 45Z credit in 2022.", [0]),
            ],
            [WEB],
        )
        res, _ = self._run(
            reply, urls=[PAPER], arc_milestones=[{"date": "Dec 18", "text": "Airlines lobbied.", "url": NEWS}]
        )
        self.assertEqual(res["mode"], "grounded_search")
        text = res["deeper_text"]
        order = [text.index(h) for _, h in go_deeper._PARTS]
        self.assertEqual(order, sorted(order))
        self.assertEqual([lk["url"] for lk in res["links"]], [WEB, NEWS, PAPER])
        self.assertEqual([lk["index"] for lk in res["links"]], [1, 2, 3])
        # Two sentences in a row from one source share a citation, and markers never reach the reader.
        self.assertIn("14 pathways. It covers only a 20-year horizon. (example.org)", text)
        self.assertNotIn("[S1]", text + res["deeper_html"])
        self.assertNotIn("://", text)
        self.assertNotIn("Sources:", text)
        self.assertIn("<strong>Background.</strong>", res["deeper_html"])
        self.assertIn(f'<a href="{WEB}"', res["deeper_html"])

    def test_unsourced_lines_and_empty_parts_are_left_out(self) -> None:
        reply = _gemini_reply(
            "BACKGROUND: This claim has no source at all.\n"
            "ORIGINAL: Land-use change dominates emissions. [S1]\n"
            "DISPUTED: This one cites a source that was never supplied. [S7]\n",
            [],
            [],
        )
        res, _ = self._run(reply, urls=[PAPER])
        self.assertIn("What the original shows.", res["deeper_text"])
        for missing in ("no source", "never supplied", "Background.", "disputed", "Read the original."):
            self.assertNotIn(missing, res["deeper_text"])

    def test_sentence_backed_only_in_part_is_left_out(self) -> None:
        reply = _gemini_reply(
            "BACKGROUND: The study measured fuel emissions and proved every airline can reach net zero tomorrow.\n"
            "BACKGROUND: Congress created the credit in 2022, and airlines lobbied to extend it.\n",
            [
                ("The study measured fuel emissions", [0]),
                ("Congress created the credit in 2022,", [0]),
                ("airlines lobbied to extend it.", [1]),
            ],
            [WEB, NEWS],
        )
        res, _ = self._run(reply, urls=[PAPER])
        self.assertNotIn("net zero", res["deeper_text"])
        self.assertIn("Congress created the credit in 2022, and airlines lobbied to extend it. (example.com) (example.org)", res["deeper_text"])

    def test_answer_with_nothing_sourced_falls_back_to_the_page(self) -> None:
        res, _ = self._run(_gemini_reply("BACKGROUND: Unsourced claim.", [], []), urls=[PAPER])
        self.assertEqual(res["mode"], "primary_source")
        self.assertNotIn("Unsourced claim", res["deeper_html"])
        self.assertIn("land-use change", res["deeper_html"])

    def test_model_text_is_escaped(self) -> None:
        reply = _gemini_reply("ORIGINAL: <img src=x onerror=alert(1)> rose 4%. [S1]", [], [])
        res, _ = self._run(reply, urls=[PAPER])
        self.assertNotIn("<img", res["deeper_html"])

    def test_prompt_has_context_and_room_to_answer(self) -> None:
        _, body = self._run(
            urls=[PAPER], summary="Lead. " + "x" * 1500 + " END", arc_milestones=[{"date": "Dec 18", "text": "Step"}]
        )
        prompt = body["contents"][0]["parts"][0]["text"]
        self.assertIn("[S1] Text of", prompt)
        self.assertIn("as many lines for each part as it needs", prompt)
        self.assertIn("Use only the supplied text for this part", prompt)
        self.assertIn("[A1] Earlier step", prompt)
        self.assertIn(" END", prompt)
        self.assertGreaterEqual(body["generationConfig"]["maxOutputTokens"], 1000)

    def test_prompt_skips_reading_advice_when_no_page_was_read(self) -> None:
        _, body = self._run(page=None, urls=[PAPER])
        self.assertNotIn("READ:", body["contents"][0]["parts"][0]["text"])

    def test_search_down_shows_background_then_original(self) -> None:
        res, _ = self._run(urls=[PAPER], arc_milestones=[{"date": "Dec 18", "text": "Airlines lobbied for credits."}])
        text = res["deeper_text"]
        self.assertEqual(res["mode"], "primary_source")
        self.assertLess(text.index("Airlines lobbied"), text.index("land-use change"))
        self.assertIn("(Past issue Dec 18)", text)

    def test_fallback_leaves_out_a_title_repeated_in_the_text(self) -> None:
        ex = {"title": "Orrin recalls arms", "excerpt": "Orrin recalls arms Orrin Robotics is recalling 3,100 arms."}
        self.assertEqual(go_deeper._without_title(ex), "Orrin Robotics is recalling 3,100 arms.")
        # Text that only starts like the title stays whole.
        ex = {"title": "Orrin", "excerpt": "Orrin's recall covers 3,100 arms."}
        self.assertEqual(go_deeper._without_title(ex), ex["excerpt"])

    def test_nothing_readable_says_so(self) -> None:
        res, _ = self._run(page=None, urls=[PAPER])
        self.assertEqual(res["mode"], "unavailable")
        self.assertEqual(res["links"], [])
        self.assertIn("Open the linked primary source", res["deeper_text"])

    def test_background_steps_keep_the_origin_and_skip_what_was_just_read(self) -> None:
        steps = [{"date": str(i), "text": f"Step number {i} happened"} for i in range(1, 8)]
        picked = go_deeper._pick_background_steps(steps, "Today: step number 7 happened.")
        self.assertEqual([m["date"] for m in picked], ["1", "4", "5", "6"])

    def test_fixed_headings_never_become_the_button_hint(self) -> None:
        md = (
            "# Issue\n\n## 1. A headline\n\n**What's the TL;DR**\nSomething changed today.\n\n"
            "**Go Deeper**\n**Background.** It began in 2022 with [a law](https://example.org/law).\n\n"
            "**What’s disputed or new.** Critics object to the [method](https://example.org/critics).\n"
        )
        story = ingest_markdown(md)["editions"][0]["stories"][0]
        self.assertIn("<strong>Background.</strong>", story["deeper_html"])
        self.assertEqual(story["go_deeper_hint"], "")


if __name__ == "__main__":
    unittest.main()
