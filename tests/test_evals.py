"""Tests for Broadsheet's 5-stage principle-backed eval & hill-climbing harness."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.judge import (  # noqa: E402
    build_pairwise_judge_prompt,
    build_single_judge_prompt,
    merge_judge_result,
)
from evals.scorer import load_source_pack, score_digest  # noqa: E402
from evals.stages import evaluate_pipeline  # noqa: E402

FIXTURES = REPO_ROOT / "evals" / "fixtures"


class TestFiveStageWaterfallEvals(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.golden_pack = load_source_pack(FIXTURES / "golden_pack.json")
        cls.quiet_pack = load_source_pack(FIXTURES / "quiet_pack.json")
        cls.memory_path = FIXTURES / "memory_fixture.json"
        cls.memory_pack = json.loads(cls.memory_path.read_text(encoding="utf-8"))
        cls.bad_md = (FIXTURES / "bad_baseline.md").read_text(encoding="utf-8")
        cls.good_md = (FIXTURES / "good_candidate.md").read_text(encoding="utf-8")
        cls.facts_md = (FIXTURES / "frozen_facts.md").read_text(encoding="utf-8")
        cls.quiet_md = (FIXTURES / "quiet_response.md").read_text(encoding="utf-8")

    def test_waterfall_bad_vs_good_full_pipeline(self) -> None:
        bad = evaluate_pipeline(self.bad_md, source_pack=self.golden_pack, memory_pack=self.memory_pack)
        good = evaluate_pipeline(self.good_md, source_pack=self.golden_pack, memory_pack=self.memory_pack)

        self.assertEqual(bad["status"], "BLOCKED")
        self.assertEqual(bad["first_failure_stage"], "1")
        self.assertIn("clean_urls", bad["failed_gates"])
        self.assertIn("verbatim_quotes", bad["failed_gates"])
        self.assertLessEqual(bad["stages"]["1"]["score"], 5)
        self.assertLessEqual(bad["stages"]["2"]["score"], 15)
        self.assertLessEqual(bad["stages"]["3"]["score"], 5)
        self.assertEqual(bad["stages"]["4"]["score"], 0)

        self.assertEqual(good["status"], "PASS", f"Unexpected gates: {good['failed_gates']}")
        self.assertIsNone(good["first_failure_stage"])
        self.assertEqual(good["deterministic_score"], 100)
        self.assertEqual(good["deterministic_max"], 100)

    def test_publisher_care_gates(self) -> None:
        # Paywall bypass domain
        bypass_md = self.good_md.replace(
            "https://www.theinformation.com/newsletters/applied-ai/salesforce-ai-toll-gift-database-providers",
            "https://archive.ph/example-bypass",
        )
        rep_bypass = evaluate_pipeline(bypass_md, stages=["4"], source_pack=self.golden_pack)
        self.assertEqual(rep_bypass["status"], "BLOCKED")
        self.assertIn("no_paywall_bypass", rep_bypass["failed_gates"])

        # Verbatim publisher lifting (>= 25 consecutive words)
        excerpt = self.golden_pack["primary_items"][0]["article_excerpt"]
        lift_md = self.good_md.replace(
            "Still, old vendors are not being ripped out yet.",
            f"Still, old vendors are not being ripped out yet. {excerpt}",
        )
        rep_lift = evaluate_pipeline(lift_md, stages=["4"], source_pack=self.golden_pack)
        self.assertEqual(rep_lift["status"], "BLOCKED")
        self.assertIn("publisher_excerpt_cap", rep_lift["failed_gates"])

        # Invented URL not in source pack
        invented_md = self.good_md.replace(
            "https://www.theinformation.com/newsletters/applied-ai/salesforce-ai-toll-gift-database-providers",
            "https://fabricated-source.example.org/made-up-article",
        )
        rep_inv = evaluate_pipeline(invented_md, stages=["4"], source_pack=self.golden_pack)
        self.assertEqual(rep_inv["status"], "BLOCKED")
        self.assertIn("no_invented_urls", rep_inv["failed_gates"])

    def test_original_first_source_ordering_and_role_tags(self) -> None:
        inverted = (
            "## 1. Test Story\n\n"
            "**Beat**: TECHNOLOGY & AI\n\n"
            "**What's the TL;DR**\n"
            "A vendor shipped a new release today.\n\n"
            "**Why It Matters**\n"
            "Teams can cut latency cleanly.\n\n"
            "**More Details**\n"
            "Details arrived in the official post.\n\n"
            "**Sources**\n"
            "1. [Coverage](https://example.com/database-weekly/agents-copy-crm-data) — Reporting\n"
            "2. [Official Post](https://example.com/infra-notes/read-heavy-agents) — Primary\n"
        )
        rep = evaluate_pipeline(inverted, stages=["4"], source_pack=self.golden_pack)
        self.assertEqual(rep["stages"]["4"]["score"], 18)

    def test_principle1_quiet_window_and_no_guilt(self) -> None:
        ok = evaluate_pipeline(self.quiet_md, stages=["1"], source_pack=self.quiet_pack)
        self.assertEqual(ok["status"], "PASS")
        self.assertEqual(ok["stages"]["1"]["score"], 20)

        padded = evaluate_pipeline(self.good_md, stages=["1"], source_pack=self.quiet_pack)
        self.assertLessEqual(padded["stages"]["1"]["score"], 10)

        guilty_md = self.good_md + "\n\nYou missed 5 days so reach inbox zero on your streak.\n"
        guilty = evaluate_pipeline(guilty_md, stages=["1"], source_pack=self.golden_pack)
        self.assertLess(guilty["stages"]["1"]["score"], 20)
        self.assertGreaterEqual(len(guilty["stages"]["1"]["metrics"]["guilt_hits"]), 2)

    def test_stage2_arcs_delta_seen_and_counter_argument(self) -> None:
        no_arc = self.good_md.replace("**Arc**: Enterprise Agent Economics\n\n", "")
        r1 = evaluate_pipeline(no_arc, stages=["2"], source_pack=self.golden_pack, memory_pack=self.memory_pack)
        self.assertLessEqual(r1["stages"]["2"]["score"], 15)
        self.assertIn("Enterprise Agent Economics", r1["stages"]["2"]["metrics"]["missed_arcs"])

        no_update = self.good_md.replace("Update: ClickHouse is nearing", "ClickHouse is nearing")
        r2 = evaluate_pipeline(no_update, stages=["2"], source_pack=self.golden_pack, memory_pack=self.memory_pack)
        self.assertLessEqual(r2["stages"]["2"]["score"], 17)

        seen_story = (
            self.good_md
            + "\n\n## 2. Old Salesforce Pricing Note\n\n"
            "**Beat**: MARKETS & FINANCE\n\n"
            "**What's the TL;DR**\n"
            "Old note repeated from November.\n\n"
            "**Why It Matters**\n"
            "Should have been skipped.\n\n"
            "**Sources**\n"
            "1. [Old Weekly](https://example.com/old-weekly/salesforce-november-fees) — Reporting\n"
        )
        r3 = evaluate_pipeline(seen_story, stages=["2"], source_pack=self.golden_pack, memory_pack=self.memory_pack)
        self.assertGreaterEqual(len(r3["stages"]["2"]["metrics"]["resurfaced_seen"]), 1)
        self.assertLessEqual(r3["stages"]["2"]["score"], 15)

        one_sided = self.good_md.replace(
            "Still, old vendors are not being ripped out yet. ServiceNow President Amit Zavery said customers have moved data with connectors for years. ClickHouse also has lower margins than classic SaaS, and much of its growth comes from logs like OpenAI's servers.",
            "Teams are replacing older tools quickly.",
        )
        r4 = evaluate_pipeline(one_sided, stages=["2"], source_pack=self.golden_pack, memory_pack=self.memory_pack)
        self.assertFalse(r4["stages"]["2"]["metrics"]["counter_argument_present"])
        self.assertLessEqual(r4["stages"]["2"]["score"], 16)

    def test_stage3_depth_contracts(self) -> None:
        brief_violation = evaluate_pipeline(self.good_md, stages=["3"], depth="brief")
        self.assertGreaterEqual(len(brief_violation["stages"]["3"]["metrics"]["depth_issues"]), 1)

        indepth_missing_recap = evaluate_pipeline(self.good_md, stages=["3"], depth="in-depth")
        self.assertTrue(
            any("How we got here:" in x for x in indepth_missing_recap["stages"]["3"]["metrics"]["depth_issues"])
        )

    def test_stage5_presentation_and_md_leak_detector(self) -> None:
        clean = evaluate_pipeline(self.good_md, stages=["5"])
        self.assertEqual(clean["status"], "PASS")
        self.assertEqual(clean["stages"]["5"]["score"], 20)
        self.assertEqual(clean["stages"]["5"]["metrics"]["dropped_fields"], [])
        self.assertEqual(clean["stages"]["5"]["metrics"]["external_urls"], [])

        leaky = self.good_md.replace("ClickHouse is nearing", "ClickHouse **is nearing")
        rep_leaky = evaluate_pipeline(leaky, stages=["5"])
        self.assertGreaterEqual(len(rep_leaky["stages"]["5"]["metrics"]["md_leaks"]), 1)
        self.assertLess(rep_leaky["stages"]["5"]["score"], 20)

    def test_legacy_scorer_and_waterfall_judge_merge(self) -> None:
        legacy = score_digest(self.good_md, source_pack=self.golden_pack)
        self.assertEqual(legacy["status"], "PASS")
        self.assertGreaterEqual(legacy["layer_a_score"], 36)

        wf = evaluate_pipeline(self.good_md, source_pack=self.golden_pack, memory_pack=self.memory_pack)
        all_fives = {
            "scores": {
                "aggregation_and_selection": 5,
                "narrative_voice_and_flow": 5,
                "tldr_precision": 5,
                "why_it_matters_sharpness": 5,
                "depth_and_grounding": 5,
            },
            "reasons": {},
            "top_fix": "None",
        }
        gold = merge_judge_result(wf, all_fives)
        self.assertEqual(gold["total_score"], 100)
        self.assertEqual(gold["band"], "Gold Example")

        blocked = merge_judge_result({**wf, "failed_gates": ["no_paywall_bypass"]}, all_fives)
        self.assertEqual(blocked["band"], "BLOCKED")

    def test_isolated_cli_commands_and_pairwise(self) -> None:
        prompt, mapping = build_pairwise_judge_prompt(self.bad_md, self.good_md, source_pack=self.golden_pack, seed=7)
        self.assertIn("Publisher Care", prompt)
        self.assertEqual(set(mapping.values()), {"A", "B"})
        single = build_single_judge_prompt(self.good_md, source_pack=self.golden_pack)
        self.assertIn("Publisher Care", single)

        cmds = [
            ["benchmark"],
            ["score", str(FIXTURES / "frozen_facts.md"), "--stage", "1,4", "--sources", str(FIXTURES / "golden_pack.json")],
            [
                "score",
                str(FIXTURES / "good_candidate.md"),
                "--stage",
                "2,3",
                "--sources",
                str(FIXTURES / "golden_pack.json"),
                "--facts",
                str(FIXTURES / "frozen_facts.md"),
                "--memory",
                str(FIXTURES / "memory_fixture.json"),
            ],
            ["score", str(FIXTURES / "good_candidate.md"), "--stage", "5"],
        ]
        for args in cmds:
            proc = subprocess.run(
                [sys.executable, str(REPO_ROOT / "evals" / "run_eval.py"), *args],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"CLI {args} failed: {proc.stderr}")

        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "history.jsonl"
            log_proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "evals" / "run_eval.py"),
                    "log-run",
                    "--label",
                    "wf-test",
                    "--model",
                    "unit-test",
                    "--digest",
                    str(FIXTURES / "good_candidate.md"),
                    "--sources",
                    str(FIXTURES / "golden_pack.json"),
                    "--memory",
                    str(FIXTURES / "memory_fixture.json"),
                    "--history",
                    str(hist),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(log_proc.returncode, 0, log_proc.stderr)
            record = json.loads(hist.read_text(encoding="utf-8").strip())
            self.assertEqual(record["deterministic_score"], 100)
            self.assertEqual(record["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
