"""Unit and MCP v2 integration tests for Broadsheet editorial linter, typed stories, and Gemini Managing Editor."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient  # noqa: E402
from core.editor import (  # noqa: E402
    build_editorial_contract,
    call_gemini_editor,
    ingest_stories,
    lint_bundle,
    maybe_edit_bundle,
    verify_editorial_preservation,
)
from core.schema import validate_bundle  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402


MESSY_RAW_STORIES: list[dict[str, Any]] = [
    {
        "headline": "Open-Weight Reasoning Model Delivers Game-Changing 40% Cost Drop",
        "rubric": "AI INFRASTRUCTURE",
        "tldr": (
            "In today's fast-paced landscape, a revolutionary open-weight reasoning model drops inference "
            "cost by 40% while offering a 128k context window and seamless self-hosting for enterprise teams."
        ),
        "why_it_matters": "Unlock the power of cutting-edge self-hosted inference.",
        "more_details": (
            "In today's fast-paced landscape, a revolutionary open-weight reasoning model drops inference "
            "cost by 40% while offering a 128k context window. Quantized FP8 checkpoints run on one 8-GPU node."
        ),
        "stats": [{"value": "40%", "label": "LOWER INFERENCE COST"}, {"value": "128k", "label": "CONTEXT WINDOW"}],
        "sources": [
            {"label": "Release Technical Report", "url": "https://example.org/open-weight-report?utm_source=nl", "role": "Primary"}
        ],
    },
    {
        "headline": "Second Newsletter Covers Open-Weight Reasoning Model 40% Cost Drop",
        "rubric": "AI INFRASTRUCTURE",
        "tldr": "A second briefing highlights the same open-weight reasoning model cutting inference costs by 40% with 128k context.",
        "why_it_matters": "Teams can evaluate self-hosted deployment options.",
        "more_details": "Benchmarks show sub-second time-to-first-token on standard enterprise clusters.",
        "sources": [
            {"label": "Release Technical Report", "url": "https://example.org/open-weight-report", "role": "Primary"},
            {"label": "Analyst Take", "url": "https://example.org/analyst-take", "role": "Analysis"},
        ],
    },
    {
        "headline": "Browser Engine Ships Incremental CSS Compiler",
        "rubric": "ENGINEERING",
        "tldr": "A major browser engine shipped an incremental stylesheet compiler that trims layout latency by 18ms.",
        "why_it_matters": "Web apps with large design systems paint noticeably faster on mobile.",
        "more_details": "The compiler caches selector invalidation subtrees across DOM mutations.",
        "sources": [{"label": "Release Notes", "url": "https://example.org/browser-css", "role": "Primary"}],
    },
]

HOT_ROSTER = [
    {
        "arc_id": "open-weight-inference-economics",
        "title": "Open-Weight Inference Economics",
        "aliases": ["open-weight reasoning", "self-hosted inference"],
        "entities": ["FP8", "inference"],
        "current_state": "Open-weight models closing enterprise pricing gap.",
    }
]


def _make_interaction_response(edited_obj: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "int_test_1",
        "status": "completed",
        "steps": [
            {
                "type": "model_output",
                "content": [{"type": "text", "text": json.dumps(edited_obj)}],
            }
        ],
        "usage": {"total_tokens": 512},
    }


CLEAN_EDITED_PAYLOAD: dict[str, Any] = {
    "intro": "Two key infrastructure updates today: open-weight inference pricing dropped again, and browser layout speed improved.",
    "stories": [
        {
            "headline": "Open-Weight Reasoning Model Cuts Inference Cost by 40%",
            "rubric": "AI INFRASTRUCTURE",
            "arc": "Open-Weight Inference Economics",
            "arc_id": "open-weight-inference-economics",
            "delta": "New open-weight release trims enterprise inference costs by 40% on a single 8-GPU node.",
            "tldr": "A new open-weight reasoning model cuts inference cost by 40% with a 128k context window.",
            "why_it_matters": "Enterprise teams can self-host high-throughput reasoning without vendor lock-in.",
            "more_details": "Quantized FP8 checkpoints run on one 8-GPU node with sub-second time-to-first-token across standard clusters.",
            "stats": [
                {"value": "40%", "label": "LOWER INFERENCE COST"},
                {"value": "128k", "label": "CONTEXT WINDOW"},
            ],
            "sources": [
                {"label": "Release Technical Report", "url": "https://example.org/open-weight-report", "role": "Primary"},
                {"label": "Analyst Take", "url": "https://example.org/analyst-take", "role": "Analysis"},
            ],
        },
        {
            "headline": "Browser Engine Trims Layout Latency by 18ms",
            "rubric": "ENGINEERING",
            "arc": "",
            "arc_id": "",
            "delta": "",
            "tldr": "A browser engine shipped an incremental stylesheet compiler that cuts layout latency by 18ms.",
            "why_it_matters": "Design-system-heavy web apps paint faster on mobile devices.",
            "more_details": "The compiler caches selector invalidation subtrees across DOM mutations.",
            "stats": [{"value": "18ms", "label": "LAYOUT LATENCY CUT"}],
            "sources": [{"label": "Release Notes", "url": "https://example.org/browser-css", "role": "Primary"}],
        },
    ],
}


class TestEditorialLinterAndGeminiEditor(unittest.TestCase):
    def test_ingest_stories_produces_valid_sanitized_bundle(self) -> None:
        bundle = ingest_stories(
            MESSY_RAW_STORIES,
            publication="TEST BRIEF",
            reader_lens="VP of Engineering Lens",
            timestamp_iso="2026-12-25",
        )
        self.assertEqual(validate_bundle(bundle), [])
        self.assertEqual(bundle["publication"], "TEST BRIEF")
        ed = bundle["editions"][0]
        self.assertEqual(len(ed["stories"]), 3)
        # UTM tracking stripped during ingest
        self.assertEqual(ed["stories"][0]["links"][0]["url"], "https://example.org/open-weight-report")

        with self.assertRaises(ValueError):
            ingest_stories([])

    def test_long_summaries_are_named(self) -> None:
        def warned(tldr_words: int, why_words: int) -> bool:
            story = {
                "headline": "Grid deal signed",
                "tldr": " ".join(f"fact{n}" for n in range(tldr_words)),
                "why_it_matters": " ".join(f"reason{n}" for n in range(why_words)),
                "sources": [{"url": "https://example.org/grid/deal"}],
            }
            return any("long summary" in w for w in lint_bundle(ingest_stories([story]))["warnings"])

        self.assertFalse(warned(25, 25))
        self.assertTrue(warned(45, 25))
        self.assertTrue(warned(25, 45))

    def test_lint_bundle_detects_hype_duplicates_echo_and_missed_arc(self) -> None:
        raw_bundle = ingest_stories(MESSY_RAW_STORIES, timestamp_iso="2026-12-25")
        raw_lint = lint_bundle(raw_bundle, hot_roster=HOT_ROSTER)

        self.assertGreaterEqual(raw_lint["hype_hit_count"], 4)
        self.assertEqual(raw_lint["duplicate_story_pairs"], [[1, 2]])
        self.assertGreaterEqual(raw_lint["unmatched_arc_opportunities"], 1)
        self.assertLess(raw_lint["quality_score"], 75)

        clean_bundle = ingest_stories(CLEAN_EDITED_PAYLOAD["stories"], timestamp_iso="2026-12-25")
        clean_lint = lint_bundle(clean_bundle, hot_roster=HOT_ROSTER)
        self.assertEqual(clean_lint["hype_hit_count"], 0)
        self.assertEqual(clean_lint["duplicate_story_pairs"], [])
        self.assertEqual(clean_lint["tagged_arc_count"], 1)
        self.assertEqual(clean_lint["quality_score"], 100)

    def test_lint_flags_what_makes_an_issue_heavy(self) -> None:
        letter = {"url": "https://news.example/p/monday"}
        gmail = {"url": "https://mail.google.com/mail/u/0/#search/Monday"}
        stories = [
            {"headline": "Chip insiders sell shares into a rally as credit risks grow and buyers wait", "arc": "Chips",
             "tldr": "Two executives sold stock.", "sources": [letter, {"url": "https://a.example/1"}, gmail]},
            {"headline": "Singapore charges a cloud firm", "arc": "Chips",
             "tldr": "Prosecutors filed a case.", "sources": [letter, {"url": "https://b.example/2"}]},
            {"headline": "A letter with no web post", "tldr": "It covers gardening.", "sources": [gmail]},
        ]
        lint = lint_bundle(ingest_stories(stories, housekeeping="Scanned 9 newsletters. Zero Gmail labels were modified."))
        self.assertEqual(lint["duplicate_story_pairs"], [])
        text = "\n".join(lint["warnings"])
        for part in ("Long headline in story 1.", "share a Story Arc", "public link in story 1.", "closing note"):
            self.assertIn(part, text)
        for st in stories:
            st.update(headline="One claim here", arc="", sources=[{"url": f"https://c.example/{st['tldr'][:3]}"}])
        text = "\n".join(lint_bundle(ingest_stories(stories, housekeeping="One feed failed."))["warnings"])
        for part in ("Long headline", "share a Story Arc", "Gmail link", "closing note"):
            self.assertNotIn(part, text)

    def test_editor_pass_keeps_dates_and_paid_labels(self) -> None:
        raw_stories = copy.deepcopy(MESSY_RAW_STORIES)
        for st, day in zip(raw_stories, ("2026-12-20", "2026-12-23", "2026-12-01")):
            st["published"] = day
            for src in st["sources"]:
                src["access"] = "paid"
        raw_bundle = ingest_stories(raw_stories, timestamp_iso="2026-12-25")
        text = json.dumps(CLEAN_EDITED_PAYLOAD)
        reply = {"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}
        edited, _meta = call_gemini_editor(raw_bundle, transport_fn=lambda *_a, **_k: reply)
        merged, single = edited["editions"][0]["stories"]
        self.assertEqual([merged["published"], single["published"]], ["2026-12-23", "2026-12-01"])
        self.assertEqual({lk["access"] for st in (merged, single) for lk in st["links"]}, {"paid"})

    def test_preservation_guardrail_catches_invented_urls_and_numbers(self) -> None:
        raw_bundle = ingest_stories(MESSY_RAW_STORIES, timestamp_iso="2026-12-25")
        clean_bundle = ingest_stories(CLEAN_EDITED_PAYLOAD["stories"], timestamp_iso="2026-12-25")
        ok_res = verify_editorial_preservation(raw_bundle, clean_bundle)
        self.assertTrue(ok_res["ok"], ok_res)

        # Hallucinated URL must fail guardrail
        bad_url_stories = json.loads(json.dumps(CLEAN_EDITED_PAYLOAD["stories"]))
        bad_url_stories[0]["sources"].append({"label": "Invented", "url": "https://hallucinated.example/fake", "role": "Primary"})
        bad_url_bundle = ingest_stories(bad_url_stories, timestamp_iso="2026-12-25")
        url_check = verify_editorial_preservation(raw_bundle, bad_url_bundle)
        self.assertFalse(url_check["ok"])
        self.assertIn("https://hallucinated.example/fake", url_check["invented_urls"])

        # Hallucinated significant number ($95M / 75%) must fail guardrail
        bad_num_stories = json.loads(json.dumps(CLEAN_EDITED_PAYLOAD["stories"]))
        bad_num_stories[0]["tldr"] = "A new open-weight model raised $95 million and cut costs by 75%."
        bad_num_bundle = ingest_stories(bad_num_stories, timestamp_iso="2026-12-25")
        num_check = verify_editorial_preservation(raw_bundle, bad_num_bundle)
        self.assertFalse(num_check["ok"])
        self.assertIn("95m", num_check["invented_numbers"])
        self.assertIn("75", num_check["invented_numbers"])

    def test_maybe_edit_bundle_off_shadow_on_and_fallback(self) -> None:
        raw_bundle = ingest_stories(MESSY_RAW_STORIES, timestamp_iso="2026-12-25")
        seen_requests: list[dict[str, Any]] = []
        logged_metrics: list[dict[str, Any]] = []

        def ok_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            seen_requests.append(payload)
            return _make_interaction_response(CLEAN_EDITED_PAYLOAD)

        # 1) off mode: zero LLM calls
        out_off, rep_off = maybe_edit_bundle(
            raw_bundle,
            hot_roster=HOT_ROSTER,
            mode="off",
            transport_fn=ok_transport,
            metrics_sink=logged_metrics.append,
        )
        self.assertEqual(len(seen_requests), 0)
        self.assertFalse(rep_off["applied"])
        self.assertEqual(len(out_off["editions"][0]["stories"]), 3)

        # 2) shadow mode: calls Gemini with store=False, logs anonymized delta, returns RAW bundle
        out_shadow, rep_shadow = maybe_edit_bundle(
            raw_bundle,
            hot_roster=HOT_ROSTER,
            mode="shadow",
            transport_fn=ok_transport,
            metrics_sink=logged_metrics.append,
        )
        self.assertEqual(len(seen_requests), 1)
        self.assertFalse(seen_requests[0]["store"])
        self.assertFalse(rep_shadow["applied"])
        self.assertEqual(rep_shadow["status"], "shadow_ok")
        self.assertEqual(len(out_shadow["editions"][0]["stories"]), 3)
        self.assertGreater(rep_shadow["comparison"]["score_delta"], 0)
        self.assertEqual(len(logged_metrics), 1)
        # Anonymized metrics must NOT contain raw story text or URLs
        self.assertNotIn("example.org", json.dumps(logged_metrics[0]))

        # 3) on mode: applies verified edited bundle (3 messy stories -> 2 clean merged stories + arc tagged)
        out_on, rep_on = maybe_edit_bundle(
            raw_bundle,
            hot_roster=HOT_ROSTER,
            mode="on",
            transport_fn=ok_transport,
            metrics_sink=logged_metrics.append,
        )
        self.assertTrue(rep_on["applied"])
        self.assertEqual(rep_on["status"], "applied")
        self.assertEqual(len(out_on["editions"][0]["stories"]), 2)
        self.assertEqual(out_on["editions"][0]["stories"][0]["arc_id"], "open-weight-inference-economics")

        # 4) on mode with hallucinated metric: rejects that story via guardrail and serves its drafts
        def hallucinating_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            bad = json.loads(json.dumps(CLEAN_EDITED_PAYLOAD))
            bad["stories"][0]["tldr"] = "Costs dropped 99% after a $450M round."
            return _make_interaction_response(bad)

        out_fb, rep_fb = maybe_edit_bundle(
            raw_bundle,
            hot_roster=HOT_ROSTER,
            mode="on",
            transport_fn=hallucinating_transport,
            metrics_sink=logged_metrics.append,
        )
        # Only the drafts behind the failed story come back. The other story keeps its edit.
        self.assertEqual(rep_fb["status"], "applied_partly")
        self.assertFalse(rep_fb["preservation"]["ok"])
        self.assertEqual(len(out_fb["editions"][0]["stories"]), 3)
        self.assertNotIn("99%", json.dumps(out_fb))
        self.assertNotIn("450M", json.dumps(out_fb))

        # 5) on mode with network timeout/error: graceful fallback to raw bundle
        def failing_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            raise TimeoutError("Simulated Gemini timeout")

        out_err, rep_err = maybe_edit_bundle(
            raw_bundle,
            hot_roster=HOT_ROSTER,
            mode="on",
            transport_fn=failing_transport,
            metrics_sink=logged_metrics.append,
        )
        self.assertFalse(rep_err["applied"])
        self.assertEqual(rep_err["status"], "fallback_error")
        self.assertEqual(len(out_err["editions"][0]["stories"]), 3)

    def test_mcp_v2_catchup_contract_typed_stories_and_editor_modes(self) -> None:
        db = InMemoryFirestoreClient()
        mem = FirestoreMemoryStore(db)
        mem.upsert_arc_milestone(
            "uid_editor_1",
            "Open-Weight Inference Economics",
            arc_id="open-weight-inference-economics",
            milestone_headline="Earlier FP8 benchmark",
            delta="Early FP8 run cut latency",
            date_iso="2026-12-20",
            timestamp_iso="2026-12-20T12:00:00Z",
        )
        metrics: list[dict[str, Any]] = []

        def ok_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            return _make_interaction_response(CLEAN_EDITED_PAYLOAD)

        srv = BroadsheetMCPServer(
            remote_mode=True,
            stateless=True,
            cloud_memory=mem,
            editor_mode="on",
            editor_transport_fn=ok_transport,
            editor_metrics_sink=metrics.append,
        )
        scopes = frozenset({"broadsheet:read", "broadsheet:write"})

        # 1) broadsheet_catchup_state includes just-in-time editorial_contract
        cs_resp, _ = srv.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "broadsheet_catchup_state", "arguments": {}}},
            auth_uid="uid_editor_1",
            auth_scopes=scopes,
        )
        cs = cs_resp["result"]["structuredContent"]
        self.assertIn("editorial_contract", cs)
        self.assertEqual(cs["editorial_contract"]["story_count_range"], [1, 30])
        self.assertTrue(any(a["arc_id"] == "open-weight-inference-economics" for a in cs["editorial_contract"]["active_arcs"]))

        # 2) broadsheet_build accepts typed `stories`, applies Gemini Managing Editor, and projects Story Arcs!
        build_resp, _ = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_build",
                    "arguments": {"stories": MESSY_RAW_STORIES, "date": "2026-12-25"},
                },
            },
            auth_uid="uid_editor_1",
            auth_scopes=scopes,
        )
        sc = build_resp["result"]["structuredContent"]
        self.assertEqual(len(sc["bundle"]["editions"][0]["stories"]), 2)
        self.assertTrue(sc["editorial_quality"]["editor_applied"])
        self.assertEqual(sc["editorial_quality"]["quality_score"], 100)
        self.assertIn("open-weight-inference-economics", sc["bundle"].get("arcs", {}))
        self.assertEqual(len(metrics), 1)
        self.assertGreater(metrics[0]["score_delta"], 0)

        # 2b) broadsheet_ingest_markdown also routes through Gemini Managing Editor when mode='on'
        from core.editor import _stories_to_markdown

        sample_md_input = _stories_to_markdown(MESSY_RAW_STORIES)
        ing_resp, _ = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_ingest_markdown",
                    "arguments": {"markdown": sample_md_input, "date": "2026-12-25"},
                },
            },
            auth_uid="uid_editor_1",
            auth_scopes=scopes,
        )
        ing_sc = ing_resp["result"]["structuredContent"]
        self.assertTrue(ing_sc["editorial_quality"]["editor_applied"])
        self.assertEqual(ing_sc["editorial_quality"]["editor_status"], "applied")

        # 3) shadow mode via MCP returns raw 3 stories IMMEDIATELY without waiting on slow Gemini call
        import threading

        metrics.clear()
        release_shadow = threading.Event()
        shadow_started = threading.Event()

        def slow_shadow_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            shadow_started.set()
            release_shadow.wait(timeout=3.0)
            return _make_interaction_response(CLEAN_EDITED_PAYLOAD)

        srv_shadow = BroadsheetMCPServer(
            remote_mode=True,
            stateless=True,
            cloud_memory=mem,
            editor_mode="shadow",
            editor_transport_fn=slow_shadow_transport,
            editor_metrics_sink=metrics.append,
        )
        sh_resp, _ = srv_shadow.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "broadsheet_build",
                    "arguments": {"stories": MESSY_RAW_STORIES, "date": "2026-12-25"},
                },
            },
            auth_uid="uid_editor_1",
            auth_scopes=scopes,
        )
        # Response arrived BEFORE slow_shadow_transport was released (proves out-of-band non-blocking)
        self.assertEqual(len(metrics), 0)
        sh_sc = sh_resp["result"]["structuredContent"]
        self.assertEqual(len(sh_sc["bundle"]["editions"][0]["stories"]), 3)
        self.assertFalse(sh_sc["editorial_quality"]["editor_applied"])
        self.assertEqual(sh_sc["editorial_quality"]["editor_status"], "shadow_queued")

        self.assertTrue(shadow_started.wait(timeout=2.0))
        release_shadow.set()
        srv_shadow.wait_for_shadow_tasks(timeout=3.0)
        self.assertEqual(len(metrics), 1)
        self.assertEqual(metrics[0]["mode"], "shadow")
        self.assertEqual(metrics[0]["status"], "shadow_ok")

    def test_editor_module_imports_without_sqlite3(self) -> None:
        code = (
            "import sys; sys.modules['sqlite3'] = None; "
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "import core.editor, mcp_server; "
            "print('OK')"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip(), "OK")

    def test_numeric_and_text_preservation_edge_cases(self) -> None:
        from core.editor import _extract_numeric_roots, _plain_text, call_gemini_editor
        from ingest.markdown_adapter import ingest_markdown

        # Comma-grouped numbers starting with 1 digit (e.g. 4,200) must not split into "200"
        self.assertEqual(_extract_numeric_roots("Degradation under 3% across 4,200 cycles.", significant_only=True), {"3", "4200"})
        # Intra-word underscores (e.g. x86_64) must be preserved while boundary italics are stripped
        self.assertEqual(_plain_text("Linux x86_64 _italic_ **bold**"), "Linux x86_64 italic bold")

        # Parenthesized source URLs survive structured stories round-trip intact
        paren_url = "https://en.wikipedia.org/wiki/Python_(programming_language)"
        paren_bundle = ingest_stories(
            [
                {
                    "headline": "Python Packaging Standard Reaches Consensus",
                    "rubric": "ENGINEERING",
                    "tldr": "Maintainers approved a single lockfile format after 18 months of review.",
                    "why_it_matters": "Simplifies reproducible CI builds.",
                    "sources": [{"label": "Python Docs", "url": paren_url, "role": "Primary"}],
                }
            ],
            timestamp_iso="2026-12-25",
        )
        self.assertEqual(paren_bundle["editions"][0]["stories"][0]["links"][0]["url"], paren_url)

        # Hallucinated numbers or URLs inside generated intro MUST fail verify_editorial_preservation
        raw_bundle = ingest_stories(MESSY_RAW_STORIES, timestamp_iso="2026-12-25")

        def bad_intro_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            bad = json.loads(json.dumps(CLEAN_EDITED_PAYLOAD))
            bad["intro"] = "Today's issue covers $999 million deals from https://invented.example/news."
            return _make_interaction_response(bad)

        out_intro_fb, rep_intro_fb = maybe_edit_bundle(
            raw_bundle,
            hot_roster=HOT_ROSTER,
            mode="on",
            transport_fn=bad_intro_transport,
        )
        self.assertEqual(rep_intro_fb["status"], "applied_partly")
        self.assertNotIn("999", out_intro_fb["editions"][0]["intro_html"])
        self.assertNotIn("invented.example", json.dumps(out_intro_fb))
        self.assertIn("999m", rep_intro_fb["preservation"]["invented_numbers"])
        self.assertIn("https://invented.example/news", rep_intro_fb["preservation"]["invented_urls"])
        self.assertEqual(len(out_intro_fb["editions"][0]["stories"]), 2)

        # Magnitude changes ($5 million -> $5 billion) MUST fail guardrail, while $5 million -> $5M passes
        mag_raw = ingest_stories(
            [
                {
                    "headline": "Startup Closes Seed Round",
                    "rubric": "MARKETS",
                    "tldr": "Company raised $5 million to build inference tooling.",
                    "why_it_matters": "Adds another vendor to the serving stack.",
                    "sources": [{"label": "Filing", "url": "https://example.org/seed-5m", "role": "Primary"}],
                }
            ],
            housekeeping="Read the [schedule](https://example.org/schedule).",
            timestamp_iso="2026-12-25",
        )
        mag_ok = ingest_stories(
            [
                {
                    "headline": "Startup Closes Seed Round",
                    "rubric": "MARKETS",
                    "tldr": "Company raised $5M to build inference tooling.",
                    "why_it_matters": "Adds another vendor to the serving stack.",
                    "sources": [{"label": "Filing", "url": "https://example.org/seed-5m", "role": "Primary"}],
                }
            ],
            timestamp_iso="2026-12-25",
        )
        mag_bad = ingest_stories(
            [
                {
                    "headline": "Startup Closes Seed Round",
                    "rubric": "MARKETS",
                    "tldr": "Company raised $5 billion to build inference tooling.",
                    "why_it_matters": "Adds another vendor to the serving stack.",
                    "sources": [{"label": "Filing", "url": "https://example.org/seed-5m", "role": "Primary"}],
                }
            ],
            timestamp_iso="2026-12-25",
        )
        self.assertTrue(verify_editorial_preservation(mag_raw, mag_ok)["ok"])
        mag_bad_check = verify_editorial_preservation(mag_raw, mag_bad)
        self.assertFalse(mag_bad_check["ok"])
        self.assertIn("5b", mag_bad_check["invented_numbers"])

        # Housekeeping anchor links survive Gemini editing intact
        def mag_echo_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            inp = json.loads(payload["input"])
            return _make_interaction_response({"stories": inp["draft_stories"]})

        mag_edited, _ = call_gemini_editor(mag_raw, transport_fn=mag_echo_transport)
        self.assertIn('href="https://example.org/schedule"', mag_edited["editions"][0]["housekeeping_html"])

        # RSS edition metadata (feed_count, failed_feeds, timezone, timestamp with offset, source_title) survives editing
        rss_raw = json.loads(json.dumps(mag_raw))
        rss_raw["source_kind"] = "rss"
        rss_raw["source_title"] = "https://feed1.example/rss, https://feed2.example/rss"
        rss_raw["editions"][0]["feed_count"] = 2
        rss_raw["editions"][0]["failed_feeds"] = ["https://broken.example/rss"]
        rss_raw["editions"][0]["timezone"] = "America/Los_Angeles"
        rss_raw["editions"][0]["timestamp"] = "2026-12-25T14:35:00-08:00"
        rss_edited, _ = call_gemini_editor(rss_raw, transport_fn=mag_echo_transport)
        rss_ed0 = rss_edited["editions"][0]
        self.assertEqual(rss_ed0.get("feed_count"), 2)
        self.assertEqual(rss_ed0.get("failed_feeds"), ["https://broken.example/rss"])
        self.assertEqual(rss_ed0.get("timezone"), "America/Los_Angeles")
        self.assertEqual(rss_ed0.get("timestamp"), "2026-12-25T14:35:00-08:00")
        self.assertEqual(rss_edited.get("source_title"), rss_raw["source_title"])

        # Layered v2.0 fields (pull_quote, go_deeper, in_brief) survive Gemini editing
        sample_md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        sample_bundle = ingest_markdown(sample_md, timestamp_iso="2026-12-25")
        self.assertTrue(sample_bundle["editions"][0].get("in_brief"))

        def echo_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            inp = json.loads(payload["input"])
            return _make_interaction_response({"stories": inp["draft_stories"]})

        edited, _meta = call_gemini_editor(sample_bundle, transport_fn=echo_transport)
        check = verify_editorial_preservation(sample_bundle, edited)
        self.assertTrue(check["ok"], check["reasons"])
        self.assertEqual(len(edited["editions"][0].get("in_brief") or []), len(sample_bundle["editions"][0]["in_brief"]))
        self.assertTrue(edited["editions"][0]["stories"][0].get("pull_quote"))
        self.assertTrue(edited["editions"][0]["stories"][0].get("deeper_html"))

    def test_editor_preserves_is_deeper_hints_paragraphs_and_rejects_regression(self) -> None:
        from core.editor import _prose_for_editor, call_gemini_editor
        from ingest.markdown_adapter import ingest_markdown

        md = """
> **Editor's Note:** Verified test issue.

## 1. Frontier Lab Updates Pricing

**Beat**: TECHNOLOGY & AI

**What's the TL;DR**
Pricing held steady at $4 per million input tokens while context expanded to 1M tokens.

**Why It Matters**
Default production workloads to the smaller tier and promote only verified hard tasks.

**Keep Reading Hint**: Effort tradeoffs & cache pricing

**More Details**
**Cache reads dropped sharply.** [Official Blog](https://example.org/posts/pricing-2026) confirms cache reads sit at $0.20 per million tokens.

**Rivals split on thinking budgets.** Analysts warn always-on reasoning increases total billable output tokens.

**Go Deeper Hint**: Enterprise SLAs & third-party benchmarks

**Go Deeper**
**Independent tests verified throughput.** Latency stayed flat across long prompts.

**Sources**
1. [Official Blog](https://example.org/posts/pricing-2026) — Primary
2. [Benchmark Appendix](https://example.org/reports/benchmarks-2026) — Paper (Go Deeper)
"""
        raw_bundle = ingest_markdown(md, timestamp_iso="2026-12-26")
        raw_st = raw_bundle["editions"][0]["stories"][0]
        raw_st["correction"] = "The price is $4, not $5."
        self.assertEqual(raw_st["keep_reading_hint"], "Effort tradeoffs & cache pricing")
        self.assertEqual(raw_st["go_deeper_hint"], "Enterprise SLAs & third-party benchmarks")
        self.assertTrue(any(lk["url"].endswith("/benchmarks-2026") and lk["is_deeper"] for lk in raw_st["links"]))

        # _prose_for_editor preserves paragraphs and bold lead-ins while stripping inline URLs
        prose = _prose_for_editor(raw_st["details_html"])
        self.assertIn("**Cache reads dropped sharply.**", prose)
        self.assertIn("\n\n**Rivals split on thinking budgets.**", prose)
        self.assertNotIn("https://example.org/posts/pricing-2026", prose)

        # Even if Gemini omits is_deeper and hints on return, call_gemini_editor restores them deterministically
        def stripping_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            inp = json.loads(payload["input"])
            st = json.loads(json.dumps(inp["draft_stories"][0]))
            self.assertEqual(st["keep_reading_hint"], "Effort tradeoffs & cache pricing")
            self.assertEqual(st["go_deeper_hint"], "Enterprise SLAs & third-party benchmarks")
            self.assertTrue(any(s["is_deeper"] for s in st["sources"]))
            self.assertNotIn("correction", st)
            st["keep_reading_hint"] = ""
            st["go_deeper_hint"] = ""
            for s in st["sources"]:
                s.pop("is_deeper", None)
            return _make_interaction_response({"intro": "Tightened intro.", "stories": [st]})

        edited, _ = call_gemini_editor(raw_bundle, transport_fn=stripping_transport)
        ed_st = edited["editions"][0]["stories"][0]
        self.assertEqual(ed_st["keep_reading_hint"], "Effort tradeoffs & cache pricing")
        self.assertEqual(ed_st["go_deeper_hint"], "Enterprise SLAs & third-party benchmarks")
        self.assertEqual(ed_st["correction"], "The price is $4, not $5.")
        self.assertIn("<strong>Cache reads dropped sharply.</strong>", ed_st["details_html"])
        self.assertIn("</p>\n<p>", ed_st["details_html"])
        links_by_url = {lk["url"]: lk for lk in ed_st["links"]}
        self.assertFalse(links_by_url["https://example.org/posts/pricing-2026"]["is_deeper"])
        self.assertTrue(links_by_url["https://example.org/reports/benchmarks-2026"]["is_deeper"])

        # Quality regression in edited output must fall back to raw_bundle
        def regressing_transport(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            inp = json.loads(payload["input"])
            st = json.loads(json.dumps(inp["draft_stories"][0]))
            st["why_it_matters"] = "This game-changing seamless update will revolutionize the landscape."
            return _make_interaction_response({"stories": [st]})

        out_reg, rep_reg = maybe_edit_bundle(raw_bundle, mode="on", transport_fn=regressing_transport)
        self.assertFalse(rep_reg["applied"])
        self.assertEqual(rep_reg["status"], "fallback_quality_regression")
        self.assertEqual(out_reg["editions"][0]["stories"][0]["headline"], raw_st["headline"])

    def test_deep_source_lint_tracker_stripping_and_ephemeral_webmail_privacy(self) -> None:
        from core.cloud_memory import (
            FirestoreMemoryStore,
            InMemoryFirestoreClient,
            canonical_url_hash as cloud_url_hash,
        )
        from core.memory import TieredMemoryStore, canonical_url_hash as local_url_hash, mark_edition_seen
        from core.urls import is_homepage_url, is_private_webmail_url, unwrap_url
        import tempfile

        # Newsletter tracker params stripped cleanly
        tracked = "https://www.theinformation.com/articles/ai-signals?cio_link_id=abc123&hashed_user=deadbeef&utm_source=nl"
        self.assertEqual(unwrap_url(tracked), "https://www.theinformation.com/articles/ai-signals")

        # Homepage-only source links are flagged by lint_bundle
        self.assertTrue(is_homepage_url("https://www.theinformation.com"))
        self.assertTrue(is_homepage_url("https://www.theinformation.com/"))
        self.assertFalse(is_homepage_url("https://blog.example.com/p/what-survived-2026"))
        self.assertFalse(is_homepage_url("https://mail.google.com/mail/u/0/#search/Springer+Nature"))

        homepage_bundle = ingest_stories(
            [
                {
                    "headline": "Newsletter Summarizes Enterprise AI Shift",
                    "rubric": "MARKETS",
                    "tldr": "ClickHouse neared $500M ARR as companies queried CRM tables from databases.",
                    "why_it_matters": "Compare usage-priced lakehouse queries against per-seat SaaS agent fees.",
                    "sources": [{"label": "The Information", "url": "https://www.theinformation.com", "role": "Reporting"}],
                }
            ],
            timestamp_iso="2026-12-26",
        )
        lint = lint_bundle(homepage_bundle)
        self.assertEqual(lint["homepage_only_source_count"], 1)
        self.assertLess(lint["quality_score"], 100)
        self.assertTrue(any("bare homepage" in w for w in lint["warnings"]))

        # Ephemeral webmail search links stay clickable in rendered bundles, NEVER persisted in memory.db or Firestore
        gmail_link = "https://mail.google.com/mail/u/0/#search/Springer+Nature+Cybersecurity"
        self.assertTrue(is_private_webmail_url(gmail_link))
        self.assertEqual(local_url_hash(gmail_link), "")
        self.assertEqual(cloud_url_hash(gmail_link), "")

        email_bundle = ingest_stories(
            [
                {
                    "headline": "Publisher Takes Sites Offline After Incident",
                    "rubric": "SECURITY & TRUST",
                    "tldr": "Publisher suspended journal portals after a December 24 security incident.",
                    "why_it_matters": "Mirror key PDFs locally rather than relying only on publisher DOIs.",
                    "sources": [
                        {"label": "Open in Gmail", "url": gmail_link, "role": "Primary"},
                        {"label": "The Next Web", "url": "https://thenextweb.com/news/springer-nature-offline", "role": "Reporting"},
                    ],
                }
            ],
            timestamp_iso="2026-12-26",
        )
        # Clickable in rendered bundle
        rendered_urls = [lk["url"] for lk in email_bundle["editions"][0]["stories"][0]["links"]]
        self.assertIn(gmail_link, rendered_urls)
        # Never persisted in local SQLite memory.db
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "memory.db"
            res = mark_edition_seen(email_bundle, memory_path=db_path)
            self.assertEqual(res["urls_added"], 1)
            with TieredMemoryStore(db_path) as mem:
                rows = mem.conn.execute("SELECT canonical_url FROM seen_items").fetchall()
                self.assertEqual([r[0] for r in rows], ["https://thenextweb.com/news/springer-nature-offline"])
        # Never persisted in Firestore cloud memory
        db = InMemoryFirestoreClient()
        cmem = FirestoreMemoryStore(db)
        cmem.commit_issue("uid_webmail_test", bundle=email_bundle)
        saved_seen = db.list_docs("users/uid_webmail_test/seen_urls")
        self.assertEqual(len(saved_seen), 1)
        self.assertEqual(saved_seen[0][1]["canonical_url"], "https://thenextweb.com/news/springer-nature-offline")

    def test_webmail_links_never_reach_gemini_or_go_deeper(self) -> None:
        from unittest import mock

        from core import go_deeper

        gmail_link = "https://mail.google.com/mail/u/0/#search/Secret+Offer"
        story = {
            "headline": "Publisher Takes Sites Offline",
            "tldr": "The publisher suspended its journal portals.",
            "why_it_matters": "Save the papers you need.",
            "more_details": f"The notice went out by email. See {gmail_link} for the text.",
            "sources": [{"label": "Open in Gmail", "url": gmail_link, "role": "Primary"}],
        }
        bundle = ingest_stories([story], timestamp_iso="2026-12-26")
        sent: list[str] = []

        def echo(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            sent.append(json.dumps(payload))
            return _make_interaction_response({"stories": json.loads(payload["input"])["draft_stories"]})

        out, report = maybe_edit_bundle(bundle, mode="on", transport_fn=echo)
        self.assertEqual(report["status"], "applied")
        self.assertNotIn("mail.google.com", sent[0])
        self.assertNotIn("Secret", sent[0])
        self.assertEqual([lk["url"] for lk in out["editions"][0]["stories"][0]["links"]], [gmail_link])
        self.assertNotIn("original-email.invalid", json.dumps(out))

        # No part of the link leaks when it holds unusual characters, or has no scheme in the text.
        for tail in ("O'Reilly+Secret", "O`Reilly+Secret", "a]Secret", "(Secret)+Secret", "%22Secret%22", '"Secret+Offer"'):
            url = f"https://mail.google.com/mail/u/0/#search/{tail}"
            odd = {**story, "more_details": f"Read {url} or {url[8:]} today.", "sources": [{"label": "Gmail", "url": url}]}
            odd_bundle = ingest_stories([odd], timestamp_iso="2026-12-26")
            sent.clear()
            out, report = maybe_edit_bundle(odd_bundle, mode="on", transport_fn=echo)
            self.assertNotIn("Secret", sent[0], tail)
            self.assertEqual(report["status"], "applied", tail)
            self.assertNotIn("original-email.invalid", json.dumps(out), tail)
            self.assertEqual(
                [lk["url"] for lk in out["editions"][0]["stories"][0]["links"]],
                [lk["url"] for lk in odd_bundle["editions"][0]["stories"][0]["links"]],
                tail,
            )

        def invent(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            st = json.loads(payload["input"])["draft_stories"][0]
            st["sources"][0]["url"] = "https://original-email.invalid/9"
            return _make_interaction_response({"stories": [st]})

        _, report = maybe_edit_bundle(bundle, mode="on", transport_fn=invent)
        self.assertEqual(report["status"], "fallback_guardrail")

        with mock.patch("core.article.safe_fetch_text") as fetch, mock.patch.dict(
            "os.environ", {"GEMINI_API_KEY": ""}
        ):
            res = go_deeper.run_go_deeper(headline="Webmail only story", urls=[gmail_link])
        fetch.assert_not_called()
        self.assertEqual(res["links"], [])

    def test_editor_hints_are_number_checked_and_follow_their_story(self) -> None:
        from core.editor import call_gemini_editor

        def story(name: str) -> dict[str, Any]:
            return {
                "headline": f"{name} opens a new office",
                "tldr": f"{name} opened an office in the city.",
                "why_it_matters": "Check the hiring page.",
                "more_details": "The team will move in the spring.",
                "keep_reading_hint": f"{name} hint",
            }

        bundle = ingest_stories([story("Alpha"), story("Beta")], timestamp_iso="2026-12-26")

        def reorder(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            stories = json.loads(payload["input"])["draft_stories"][::-1]
            for st in stories:
                st["keep_reading_hint"] = ""
            return _make_interaction_response({"stories": stories})

        edited, _ = call_gemini_editor(bundle, transport_fn=reorder)
        for st in edited["editions"][0]["stories"]:
            self.assertEqual(st["keep_reading_hint"], f"{st['headline'].split()[0]} hint")

        # Stories that share a source still get their own hints, or none if the headline changed too.
        shared = [{"label": "Report", "url": "https://example.org/report"}]
        shared_bundle = ingest_stories(
            [{**story("Alpha"), "sources": shared}, {**story("Beta"), "sources": shared}], timestamp_iso="2026-12-26"
        )
        edited, _ = call_gemini_editor(shared_bundle, transport_fn=reorder)
        for st in edited["editions"][0]["stories"]:
            self.assertEqual(st["keep_reading_hint"], f"{st['headline'].split()[0]} hint")

        # So does a correction, and a merged story keeps the corrections of both.
        for st in shared_bundle["editions"][0]["stories"]:
            st["correction"] = f"{st['headline'].split()[0]} was wrong."
        edited, _ = call_gemini_editor(shared_bundle, transport_fn=reorder)
        self.assertEqual(
            [st["correction"] for st in edited["editions"][0]["stories"]], ["Beta was wrong.", "Alpha was wrong."]
        )

        def merge(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            st = json.loads(payload["input"])["draft_stories"][0]
            return _make_interaction_response({"stories": [{**st, "headline": "Two offices open"}]})

        edited, _ = call_gemini_editor(shared_bundle, transport_fn=merge)
        self.assertEqual(edited["editions"][0]["stories"][0]["correction"], "Alpha was wrong. Beta was wrong.")

        def reword(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
            st = json.loads(payload["input"])["draft_stories"][1]
            st.update(headline="Beta expands", keep_reading_hint="")
            return _make_interaction_response({"stories": [st]})

        edited, _ = call_gemini_editor(shared_bundle, transport_fn=reword)
        self.assertNotEqual(edited["editions"][0]["stories"][0]["keep_reading_hint"], "Alpha hint")

        for field in ("keep_reading_hint", "go_deeper_hint"):

            def invent(payload: dict[str, Any], *, api_key: str, timeout_s: float) -> dict[str, Any]:
                stories = json.loads(payload["input"])["draft_stories"]
                stories[0][field] = "Revenue reached $45 billion"
                return _make_interaction_response({"stories": stories})

            out, report = maybe_edit_bundle(bundle, mode="on", transport_fn=invent)
            self.assertEqual(report["status"], "applied_partly", field)
            self.assertNotIn("45 billion", json.dumps(out), field)

    def test_view_in_browser_links_drop_subscriber_tokens(self) -> None:
        from core.urls import unwrap_url

        self.assertEqual(
            unwrap_url("https://news.example.com/p/post?token=eyJhbGciOi.abc.def&page=2"),
            "https://news.example.com/p/post?page=2",
        )
        self.assertEqual(unwrap_url("https://mailchi.mp/abc/issue?e=9f8e7d"), "https://mailchi.mp/abc/issue")
        self.assertEqual(
            unwrap_url("https://us1.campaign-archive.com/?u=abc&id=def&e=9f8e7d"),
            "https://us1.campaign-archive.com/?u=abc&id=def",
        )
        for kept in ("https://example.com/a?token=btc", "https://example.com/a?e=5"):
            self.assertEqual(unwrap_url(kept), kept)


if __name__ == "__main__":
    unittest.main()
