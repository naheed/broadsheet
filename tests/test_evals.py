"""Tests for Broadsheet's 100-point content quality eval & hill-climbing harness."""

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

FIXTURES = REPO_ROOT / "evals" / "fixtures"


class TestContentQualityEvals(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.golden_pack = load_source_pack(FIXTURES / "golden_pack.json")
        cls.bad_md = (FIXTURES / "bad_baseline.md").read_text(encoding="utf-8")
        cls.good_md = (FIXTURES / "good_candidate.md").read_text(encoding="utf-8")

    def test_bad_baseline_fails_gates_and_scores_low(self) -> None:
        rep = score_digest(self.bad_md, source_pack=self.golden_pack)
        self.assertEqual(rep["status"], "BLOCKED")
        self.assertIn("clean_urls", rep["failed_gates"])
        self.assertIn("verbatim_quotes", rep["failed_gates"])
        self.assertEqual(rep["dimensions"]["coherence_and_dedupe"]["score"], 0)
        self.assertLessEqual(rep["dimensions"]["sentence_rhythm"]["score"], 4)
        self.assertLessEqual(rep["dimensions"]["zero_overlap_and_anti_slop"]["score"], 2)
        self.assertGreaterEqual(len(rep["metrics"]["splices"]), 2)
        self.assertGreaterEqual(len(rep["metrics"]["cliches"]), 3)

    def test_good_candidate_passes_gates_and_beats_baseline(self) -> None:
        bad = score_digest(self.bad_md, source_pack=self.golden_pack)
        good = score_digest(self.good_md, source_pack=self.golden_pack)
        self.assertEqual(good["status"], "PASS", f"Unexpected failed gates: {good['failed_gates']}")
        self.assertEqual(good["failed_gates"], [])
        self.assertGreaterEqual(good["layer_a_score"], 36)
        self.assertGreaterEqual(good["layer_a_score"] - bad["layer_a_score"], 15)
        self.assertEqual(good["metrics"]["lead_story_recall"]["recall"], 1.0)

    def test_ungrounded_number_triggers_hard_gate(self) -> None:
        tampered = self.good_md.replace("~$500M", "$999B")
        rep = score_digest(tampered, source_pack=self.golden_pack)
        self.assertEqual(rep["status"], "BLOCKED")
        self.assertIn("grounded_numbers", rep["failed_gates"])
        ungrounded = [u["figure"] for u in rep["hard_gates"]["grounded_numbers"]["ungrounded"]]
        self.assertIn("$999B", ungrounded)

    def test_promo_leakage_triggers_hard_gate(self) -> None:
        promo_story = (
            "\n\n## 2. Sponsored: Register for CloudSummit 2027\n\n"
            "**Beat**: TECHNOLOGY & AI\n\n"
            "**What's the TL;DR**\n"
            "Save 40% with code EARLYBIRD before Friday.\n\n"
            "**Why It Matters**\n"
            "This promo should never appear in a real issue.\n\n"
            "**Sources**\n"
            "1. [CloudSummit](https://example.com/cloudsummit) — Primary\n"
        )
        rep = score_digest(self.good_md + promo_story, source_pack=self.golden_pack)
        self.assertEqual(rep["status"], "BLOCKED")
        self.assertIn("no_promo_leakage", rep["failed_gates"])

    def test_duplicate_story_detector(self) -> None:
        dup_story = (
            "\n\n## 2. Analytical Databases Gain as Salesforce Charges AI Tolls\n\n"
            "**Beat**: MARKETS & FINANCE\n\n"
            "**What's the TL;DR**\n"
            "ClickHouse is nearing $500M in yearly revenue at a $25B value while Databricks passed $8B "
            "and Snowflake grew 45% as teams copy data out of old SaaS apps.\n\n"
            "**Why It Matters**\n"
            "Copying data keeps agent query bills low.\n\n"
            "**Sources**\n"
            "1. [The Information](https://www.theinformation.com/newsletters/applied-ai/salesforce-ai-toll-gift-database-providers) — Reporting\n"
        )
        rep = score_digest(self.good_md + dup_story, source_pack=self.golden_pack)
        self.assertGreaterEqual(len(rep["metrics"]["duplicate_pairs"]), 1)
        self.assertLessEqual(rep["dimensions"]["coherence_and_dedupe"]["score"], 5)

    def test_merge_judge_result_bands_and_blocked_override(self) -> None:
        good = score_digest(self.good_md, source_pack=self.golden_pack)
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
        gold = merge_judge_result(good, all_fives)
        self.assertEqual(gold["layer_b_score"], 60)
        self.assertEqual(gold["total_score"], good["layer_a_score"] + 60)
        self.assertEqual(gold["band"], "Gold Example")

        # Exact band thresholds using synthetic Layer A
        def _band(layer_a_pts: int, grade: int, failed: list[str] | None = None) -> str:
            payload = {"scores": {k: grade for k in all_fives["scores"]}}
            res = merge_judge_result(
                {"layer_a_score": layer_a_pts, "failed_gates": failed or []}, payload
            )
            return res["band"]

        self.assertEqual(_band(30, 3), "Fail")  # 30 + 35 = 65
        self.assertEqual(_band(40, 3), "Acceptable")  # 40 + 35 = 75
        self.assertEqual(_band(25, 5), "Publishable Broadsheet Bar")  # 25 + 60 = 85
        self.assertEqual(_band(35, 5), "Gold Example")  # 35 + 60 = 95
        self.assertEqual(_band(35, 5, failed=["clean_urls"]), "BLOCKED")

    def test_pairwise_prompt_and_cli_benchmark(self) -> None:
        prompt, mapping = build_pairwise_judge_prompt(
            self.bad_md, self.good_md, source_pack=self.golden_pack, seed=42
        )
        self.assertIn("Candidate 1", prompt)
        self.assertIn("Candidate 2", prompt)
        self.assertEqual(set(mapping.keys()), {"candidate_1", "candidate_2"})
        self.assertEqual(set(mapping.values()), {"A", "B"})

        single = build_single_judge_prompt(self.good_md, source_pack=self.golden_pack)
        self.assertIn("aggregation_and_selection", single)

        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "evals" / "run_eval.py"), "benchmark"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("bad_baseline.md", proc.stdout)
        self.assertIn("good_candidate.md", proc.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "history.jsonl"
            log_proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "evals" / "run_eval.py"),
                    "log-run",
                    "--label",
                    "test-run",
                    "--model",
                    "unit-test",
                    "--digest",
                    str(FIXTURES / "good_candidate.md"),
                    "--sources",
                    str(FIXTURES / "golden_pack.json"),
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
            self.assertEqual(record["status"], "PASS")
            self.assertEqual(record["label"], "test-run")


if __name__ == "__main__":
    unittest.main()
