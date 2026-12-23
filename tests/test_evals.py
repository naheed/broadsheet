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

        paren = (
            "## 1. Parenthesized Role Tags\n\n"
            "**Beat**: TECHNOLOGY & AI\n\n"
            "**What's the TL;DR**\n"
            "A vendor shipped a new release today.\n\n"
            "**Why It Matters**\n"
            "Teams can cut latency cleanly.\n\n"
            "**More Details**\n"
            "Details arrived in the official post.\n\n"
            "**Sources**\n"
            "- [Official Post](https://example.com/infra-notes/read-heavy-agents) (Primary)\n"
            "- [Coverage](https://example.com/database-weekly/agents-copy-crm-data) (Reporting)\n"
        )
        rep_p = evaluate_pipeline(paren, stages=["4", "5"], source_pack=self.golden_pack)
        self.assertEqual(rep_p["stages"]["4"]["score"], 20)
        self.assertEqual(rep_p["stages"]["5"]["score"], 20)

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

    def test_stage3_depth_restraint_and_indepth_evidence(self) -> None:
        contract_pack = {
            "primary_items": [
                {
                    "source": "Consortium",
                    "url": "https://example.org/consortium/signing",
                    "facts": ["Consortium dropped mandatory runtime signing."],
                }
            ],
            "depth_contract": {
                "max_story_words": 60,
                "forbid_web_markers": ["500,000", "19 tok/s"],
                "forbid_stats_story_keywords": ["consortium", "signing"],
            },
        }
        # Brief cramming + web leak + forced stats on qualitative story
        bloated_brief = (
            "## 1. Consortium Drops Mandatory Signing\n\n"
            "**Beat**: Tech Policy\n\n"
            "**By the Numbers**\n"
            "- `3` — cloud providers\n\n"
            "**What's the TL;DR**\n"
            "The consortium dropped mandatory signing rules after maintainers pushed back. "
            "Internal records also noted 500,000 rows capped under nightly export limits.\n\n"
            "**Why It Matters**\n"
            "Teams can keep shipping self-hosted tools today. Security buyers still need optional checks across their contracts and procurement rules while vendors build plugins.\n\n"
            "**Sources**\n"
            "1. [Consortium](https://example.org/consortium/signing) — Primary\n"
        )
        rep_b = evaluate_pipeline(bloated_brief, stages=["3"], depth="brief", source_pack=contract_pack)
        issues_b = " | ".join(rep_b["stages"]["3"]["metrics"]["depth_issues"])
        self.assertIn("500,000", issues_b)
        self.assertIn("forced By the Numbers", issues_b)
        self.assertLess(rep_b["stages"]["3"]["score"], 20)

        # In-Depth missing web-enrichment evidence and too thin
        indepth_pack = {
            **contract_pack,
            "depth_contract": {
                "min_story_words": 200,
                "expected_indepth_markers": ["500,000", "150,000", "5-table", "19 tok/s"],
                "forbid_stats_story_keywords": ["consortium", "signing"],
            },
        }
        thin_indepth = (
            "## 1. Consortium Drops Mandatory Signing\n\n"
            "**Beat**: Tech Policy\n\n"
            "**What's the TL;DR**\n"
            "The consortium dropped mandatory signing.\n\n"
            "**Why It Matters**\n"
            "Open tools stay open.\n\n"
            "**More Details**\n"
            "Maintainers pushed back cleanly.\n\n"
            "Security teams still want optional signing plugins.\n\n"
            "**Sources**\n"
            "1. [Consortium](https://example.org/consortium/signing) — Primary\n"
        )
        rep_i = evaluate_pipeline(thin_indepth, stages=["3"], depth="in-depth", source_pack=indepth_pack)
        issues_i = " | ".join(rep_i["stages"]["3"]["metrics"]["depth_issues"])
        self.assertIn("missing expected In-Depth evidence", issues_i)
        self.assertIn("under minimum", issues_i)
        self.assertLessEqual(rep_i["stages"]["3"]["score"], 15)

    def test_readability_and_recall_analyzer(self) -> None:
        from evals.readability_recall import analyze_readability_and_recall

        scannable = (
            "## 1. Meridian Shifts $1.1B to Factories\n\n"
            "**Beat**: Equities\n\n"
            "**What's the TL;DR**\n"
            "Meridian beat Q3 sales at $3.4B, yet shares fell 9% after it moved $1.1B from buybacks into new factories.\n\n"
            "**Why It Matters**\n"
            "Investors must weigh slower cash returns today against higher output in 2028.\n\n"
            "**More Details**\n"
            "- **The risk:** Analyst David Osei warns ROIC could drop from 19% to 14% if buildouts slip.\n"
            "- **The demand signal:** Order intake rose 22%, so management sees real warehouse demand.\n"
        )
        dense = (
            "## 1. Capital Allocation Reorientation\n\n"
            "**Beat**: Equities\n\n"
            "**What's the TL;DR**\n"
            "The industrial automation corporation announced an extensive strategic reallocation of corporate capital expenditures toward manufacturing expansion initiatives during the latest quarterly earnings release period.\n\n"
            "**Why It Matters**\n"
            "Shareholders are being encouraged to evaluate long-term operational trajectories carefully in light of evolving macroeconomic manufacturing dynamics and potential return adjustments.\n\n"
            "**More Details**\n"
            "Corporate leadership indicated that the facility investments were contemplated over an extended evaluation period and are expected to be implemented gradually as permitting approvals are finalized and contractor schedules are established across regional jurisdictions where industrial workforce availability has been previously assessed by external consultants.\n"
        )
        m_scan = analyze_readability_and_recall(scannable)
        m_dense = analyze_readability_and_recall(dense)
        self.assertGreater(m_scan["ease_score"], m_dense["ease_score"])
        self.assertGreater(m_scan["recall_structure_score"], m_dense["recall_structure_score"])
        self.assertEqual(m_scan["labeled_signposts"], 2)
        self.assertEqual(m_dense["labeled_signposts"], 0)

    def test_additive_three_layer_non_overlap_and_vault_separation(self) -> None:
        layered_pack = {
            "primary_items": [],
            "depth_contract": {
                "forbid_web_markers": ["42%", "1.2x"],
                "expected_indepth_markers": ["42%", "1.2x"],
            },
        }
        clean_md = (
            "## 1. Meridian Trades Buybacks for Factories\n\n"
            "**Beat**: Equities\n\n"
            "**Arc**: Industrial Capex vs. Buybacks\n\n"
            "**What's the TL;DR**\n"
            "Update: Meridian Robotics shifted $1.1B from planned buybacks into two new U.S. factories. Shares fell 9% even after revenue beat estimates.\n\n"
            "**Why It Matters**\n"
            "Boards must weigh near-term shareholder payouts against capacity five years out. Investors now wait 18 months for payback.\n\n"
            "**More Details**\n"
            "Revenue rose 14% to $3.4B, and North American warehouse orders climbed 22%. Analyst David Osei warns factory projects seldom stay on budget and could trim returns from 19% to 14%.\n\n"
            "**Go Deeper**\n"
            "What the deeper check adds: Auto-tier delivery terms put part of the new backlog on a slower clock.\n\n"
            "Transcript disclosures reveal 42% of the new plant backlog comes from two customers allowed to defer shipments. Credit analysts note net debt stays modest at 1.2x EBITDA, cushioning any temporary lull.\n\n"
            "How we got here: On December 8, suppliers signaled rising U.S. factory spend across the industry.\n\n"
            "**Sources**\n"
            "1. [Meridian Release](https://example.org/meridian/release) — Primary\n"
        )
        ok = evaluate_pipeline(clean_md, stages=["3"], depth="in-depth", source_pack=layered_pack)
        self.assertEqual(ok["stages"]["3"]["score"], 20, ok["stages"]["3"]["metrics"]["depth_issues"])
        self.assertIsNotNone(ok["stages"]["3"]["metrics"]["additive_layers"])

        echo_md = clean_md.replace(
            "Transcript disclosures reveal 42% of the new plant backlog comes from two customers allowed to defer shipments. Credit analysts note net debt stays modest at 1.2x EBITDA, cushioning any temporary lull.",
            "Meridian Robotics shifted $1.1B from planned buybacks into two new U.S. factories. Shares fell 9% even after revenue beat estimates.",
        )
        bad = evaluate_pipeline(echo_md, stages=["3"], depth="in-depth", source_pack=layered_pack)
        issues = " | ".join(bad["stages"]["3"]["metrics"]["depth_issues"])
        self.assertIn("echoes Layer 1", issues)
        self.assertIn("missing expected evidence", issues)
        self.assertLess(bad["stages"]["3"]["score"], 16)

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


class TestGoldenCorpusReplayAndPrivacy(unittest.TestCase):
    def test_all_27_public_scenarios_pass_and_catch_bad_outputs(self) -> None:
        from evals.hill_climb import load_corpus_scenarios, run_suite

        scenarios = load_corpus_scenarios("all")
        self.assertEqual(len(scenarios), 27)
        res = run_suite(suite="all", browser=False)
        self.assertTrue(res["all_passed"], f"Suite failures: {[r for r in res['results'] if not r['passed']]}")
        self.assertEqual(res["passed"], 27)

    def test_multi_week_story_arc_replay_and_recall(self) -> None:
        from evals.replay import run_multi_session_replay

        res = run_multi_session_replay()
        self.assertTrue(res["passed"], f"Replay errors: {res['errors']}")
        self.assertEqual(res["milestone_count"], 4)
        self.assertTrue(res["dedupe_ok"])
        self.assertTrue(all(r["passed"] for r in res["recall_checks"]))

    def test_playwright_ux_verifier_on_j8(self) -> None:
        from evals.hill_climb import load_corpus_scenarios
        from evals.ux_verifier import verify_html_ux

        j8 = next(s for s in load_corpus_scenarios("journey") if s["id"] == "J8_target_and_offline_render")
        ux = verify_html_ux(j8["gold_md"], depth=j8["depth"], target="browser", offline=True)
        if not ux.get("skipped"):
            self.assertTrue(ux["passed"], f"UX check failed: {ux}")
            self.assertEqual(ux["external_requests"], [])
            self.assertEqual(ux["console_errors"], [])
            self.assertEqual(len(ux["viewports"]), 3)
            self.assertTrue(all(not v["overflow"] for v in ux["viewports"]))

    def test_hill_climb_export_and_leaderboard(self) -> None:
        from evals.hill_climb import load_leaderboard, run_hill_climb

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "exports"
            hist = Path(tmp) / "history.jsonl"
            res = run_hill_climb(label="exp-v1", mode="export", suite="journey", limit=2, out_dir=out_dir, history_path=hist)
            self.assertEqual(len(res["records"]), 2)
            self.assertTrue(all(Path(r["prompt_file"]).exists() for r in res["records"]))
            hist.write_text(
                json.dumps({"label": "a", "model": "m1", "status": "PASS", "normalized_score": 80, "latency_sec": 3.0, "est_cost_usd": 0.02}) + "\n"
                + json.dumps({"label": "b", "model": "m2", "status": "PASS", "normalized_score": 95, "latency_sec": 4.0, "est_cost_usd": 0.05}) + "\n",
                encoding="utf-8",
            )
            board = load_leaderboard(hist)
            self.assertEqual(board[0]["label"], "b")

    def test_tracked_evals_contain_zero_personal_pii(self) -> None:
        import re

        email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
        generic_patterns = (
            ("numbered_gmail_label", re.compile(r"label:\d+-[a-z]", re.I)),
            ("private_gemini_share", re.compile(r"share\.gemini\.google/[A-Za-z0-9_-]{8,}", re.I)),
            ("duck_alias", re.compile(r"@duck\.com", re.I)),
            ("gmail_address", re.compile(r"@gmail\.com", re.I)),
        )
        evals_root = REPO_ROOT / "evals"
        offenders: list[str] = []

        for path in evals_root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(evals_root)
            if rel.parts[0] in ("private_corpus", "results", "__pycache__"):
                continue
            if path.suffix in (".pyc", ".pyo"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for label, pat in generic_patterns:
                if pat.search(text):
                    offenders.append(f"{rel}: matched {label}")
            for em in email_re.findall(text):
                if not em.lower().endswith(("@example.com", "@example.org", "@example.net")):
                    offenders.append(f"{rel}: non-example email '{em}'")

        self.assertEqual(offenders, [], "PII audit failed:\n" + "\n".join(offenders))


class TestMemoryEvalsBakeoff(unittest.TestCase):
    def test_memory_eval_bakeoff_proves_v2_over_v1(self) -> None:
        from evals.memory_eval import run_memory_eval

        res = run_memory_eval()
        base = res["baseline"]
        cand = res["candidate"]

        # Baseline reproduces real production v1.9 gaps
        self.assertLess(base["categories"]["dedupe"]["accuracy"], 0.60)
        self.assertLess(base["overall_score"], 65.0)

        # Prototype beats baseline decisively and meets all UX/safety/compaction targets
        self.assertGreaterEqual(cand["overall_score"], 95.0, f"Candidate below 95: {cand['categories']}")
        self.assertGreaterEqual(res["delta"], 35.0)
        self.assertEqual(cand["categories"]["safety"]["accuracy"], 1.0)
        self.assertEqual(cand["categories"]["compaction"]["accuracy"], 1.0)
        self.assertEqual(cand["categories"]["depth_budget"]["accuracy"], 1.0)

        # Verify UX-aligned token ceilings (Brief -> Editorial -> Go Deeper)
        tm = cand["token_metrics"]
        self.assertLessEqual(tm["roster_tokens"], 650)
        self.assertGreaterEqual(tm["roster_prefix_stability"], 0.90)
        self.assertLessEqual(tm["brief_tokens"], 300)
        self.assertLessEqual(tm["editorial_tokens"], 950)
        self.assertLessEqual(tm["go_deeper_tokens"], 1200)


if __name__ == "__main__":
    unittest.main()
