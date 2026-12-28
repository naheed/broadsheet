#!/usr/bin/env python3
"""CLI entrypoint for Broadsheet's 5-stage principle-backed eval & hill-climbing harness.

Examples:
  python3 evals/run_eval.py benchmark
  python3 evals/run_eval.py score evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json --memory evals/fixtures/memory_fixture.json
  python3 evals/run_eval.py score evals/fixtures/frozen_facts.md --stage 1,4 --sources evals/fixtures/golden_pack.json
  python3 evals/run_eval.py compare evals/fixtures/bad_baseline.md evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json --memory evals/fixtures/memory_fixture.json
  python3 evals/run_eval.py judge-prompt evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json
  python3 evals/run_eval.py judge-pairwise evals/fixtures/bad_baseline.md evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json
  python3 evals/run_eval.py log-run --label v2 --model gemini-4-neon --digest draft.md --sources evals/fixtures/golden_pack.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.judge import (  # noqa: E402
    build_pairwise_judge_prompt,
    build_single_judge_prompt,
    call_judge_api,
    merge_judge_result,
)
from evals.scorer import load_source_pack  # noqa: E402
from evals.stages import evaluate_pipeline  # noqa: E402

DEFAULT_HISTORY = REPO_ROOT / "evals" / "results" / "history.jsonl"


def _parse_stages(raw: str) -> list[str]:
    if not raw or raw.strip().lower() == "all":
        return ["1", "2", "3", "4", "5"]
    return [s.strip() for s in raw.split(",") if s.strip() in ("1", "2", "3", "4", "5")]


def _read_input(path_str: str) -> tuple[str, str]:
    p = Path(path_str)
    text = p.read_text(encoding="utf-8")
    fmt = "json" if p.suffix.lower() == ".json" else "markdown"
    return text, fmt


def _read_optional_text(path_str: str | None) -> str | None:
    if not path_str:
        return None
    return Path(path_str).read_text(encoding="utf-8")


def _stage_summary_note(s_num: str, rep: dict[str, Any]) -> str:
    m = rep.get("metrics") or {}
    if m.get("skipped_for_quiet_window"):
        return "quiet window"
    if s_num == "1":
        if m.get("quiet_window"):
            return f"quiet ok={m.get('has_quiet_notice')}, padded={m.get('padded_stories')}"
        recall = m.get("lead_story_recall")
        r_txt = f"lead {recall['recall']:.0%}" if recall else f"{m.get('story_count', 0)} stories"
        return f"{r_txt}, {len(m.get('splices') or [])} splices, {len(m.get('promo_leaks') or [])} promos"
    if s_num == "2":
        return (
            f"arcs {len(m.get('matched_arcs') or [])} hit/{len(m.get('missed_arcs') or [])} miss, "
            f"{len(m.get('delta_violations') or [])} delta, {len(m.get('resurfaced_seen') or [])} seen"
        )
    if s_num == "3":
        r = m.get("readability") or {}
        return (
            f"mean {r.get('mean_sentence_length', 0):.1f}w, {len(r.get('long_sentences') or [])} >32w, "
            f"FK {r.get('fk_grade', 0):.1f}, {len(m.get('cliches') or [])} clichés"
        )
    if s_num == "4":
        return (
            f"{len(m.get('dirty_urls') or [])} dirty, {len(m.get('paywall_bypass') or [])} bypass, "
            f"{len(m.get('invented_urls') or [])} invented, {len(m.get('ungrounded_numbers') or [])} ungrounded"
        )
    if s_num == "5":
        return (
            f"{len(m.get('dropped_fields') or [])} dropped, {len(m.get('md_leaks') or [])} MD leaks, "
            f"{len(m.get('external_urls') or [])} ext"
        )
    return ""


def _print_waterfall(report: dict[str, Any], label: str) -> None:
    if "total_score" in report:
        print(f"=== {label} ===")
        print(f"Composite: {report['total_score']}/100  |  Band: {report['band']}")
        print(f"Layer A (Stages): {report['layer_a_score']}/40  |  Layer B (Judge): {report['layer_b_score']}/60")
        wf = report["layer_a"]
    else:
        wf = report
        print(f"=== {label} (depth: {wf['depth']}, stages: {','.join(wf['stages_run'])}) ===")

    print("-" * 92)
    for s_num in wf["stages_run"]:
        srep = wf["stages"][s_num]
        note = _stage_summary_note(s_num, srep)
        print(f"{srep['label']:<34} {srep['status']:<8} {srep['score']:>2}/{srep['max']}  ({note})")
    print("-" * 92)

    first_fail = wf.get("first_failure_stage")
    if first_fail:
        print(f"FIRST FAILURE STAGE: {wf['stages'][first_fail]['label']}")
    gates = wf.get("failed_gates_detail") or []
    if gates:
        gate_txt = ", ".join(f"S{g['stage']}:{g['gate']}" for g in gates)
        print(f"HARD-FAIL GATES: BLOCKED ({gate_txt})")
    else:
        print("HARD-FAIL GATES: PASS")
    print(f"DETERMINISTIC TOTAL: {wf['deterministic_score']}/{wf['deterministic_max']} ({wf['status']})")

    if "layer_b_dimensions" in report:
        print("Layer B Judge:")
        for name, info in report["layer_b_dimensions"].items():
            print(f"  - [{info['stage']:<11}] {name:<28} {info['points']:>2}/{info['max']} (grade {info['grade']})")
        if report.get("top_fix"):
            print(f"Top fix: {report['top_fix']}")

    all_findings = []
    for s_num in wf["stages_run"]:
        for f in wf["stages"][s_num]["findings"]:
            all_findings.append((s_num, f))
    if all_findings:
        print(f"Findings ({len(all_findings)}):")
        for s_num, f in all_findings[:12]:
            st = f"Story #{f['story']}" if f.get("story") else "Edition"
            print(f"  [S{s_num} · {st}] {f['message']}")
        if len(all_findings) > 12:
            print(f"  ... and {len(all_findings) - 12} more")


def cmd_score(args: argparse.Namespace) -> int:
    text, fmt = _read_input(args.digest)
    pack = load_source_pack(args.sources)
    facts_text = _read_optional_text(args.facts)
    mem_path = Path(args.memory) if args.memory else None
    stages = _parse_stages(args.stage)

    wf = evaluate_pipeline(
        text,
        stages=stages,
        depth=args.depth,
        source_pack=pack,
        facts_text=facts_text,
        memory_pack=mem_path,
        input_format=fmt,
    )

    result: dict[str, Any] = wf
    if args.judge_json:
        judge_text = Path(args.judge_json).read_text(encoding="utf-8")
        result = merge_judge_result(wf, judge_text)
    elif args.run_judge:
        prompt = build_single_judge_prompt(text, source_pack=pack or facts_text, reader_lens=args.lens)
        judge_data = call_judge_api(prompt, provider=args.provider, model=args.judge_model)
        result = merge_judge_result(wf, judge_data)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        _print_waterfall(result, args.digest)

    if args.min_score is not None:
        actual = result.get("total_score", result.get("deterministic_score", 0))
        if result.get("failed_gates") or actual < args.min_score:
            return 1
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    pack = load_source_pack(args.sources)
    facts_text = _read_optional_text(args.facts)
    mem_path = Path(args.memory) if args.memory else None
    stages = _parse_stages(args.stage)

    text_a, fmt_a = _read_input(args.baseline)
    text_b, fmt_b = _read_input(args.candidate)
    rep_a = evaluate_pipeline(text_a, stages=stages, depth=args.depth, source_pack=pack, facts_text=facts_text, memory_pack=mem_path, input_format=fmt_a)
    rep_b = evaluate_pipeline(text_b, stages=stages, depth=args.depth, source_pack=pack, facts_text=facts_text, memory_pack=mem_path, input_format=fmt_b)
    delta = rep_b["deterministic_score"] - rep_a["deterministic_score"]

    if args.json:
        print(json.dumps({"baseline": rep_a, "candidate": rep_b, "delta": delta}, indent=2))
        return 0

    print(f"{'Stage':<34} {'Baseline':>10} {'Candidate':>10} {'Delta':>8}")
    print("-" * 66)
    for s_num in stages:
        sa = rep_a["stages"][s_num]["score"]
        sb = rep_b["stages"][s_num]["score"]
        lbl = rep_a["stages"][s_num]["label"]
        print(f"{lbl:<34} {sa:>7}/20 {sb:>7}/20 {sb - sa:>+8}")
    print("-" * 66)
    print(f"{'Total':<34} {rep_a['deterministic_score']:>6}/{rep_a['deterministic_max']:<3} {rep_b['deterministic_score']:>6}/{rep_b['deterministic_max']:<3} {delta:>+8}")
    print(f"{'Hard-Fail Gates':<34} {rep_a['status']:>10} {rep_b['status']:>10}")
    if rep_a["failed_gates"]:
        print(f"Baseline blocked by: {', '.join(rep_a['failed_gates'])}")
    if rep_b["failed_gates"]:
        print(f"Candidate blocked by: {', '.join(rep_b['failed_gates'])}")
    return 0


def cmd_judge_prompt(args: argparse.Namespace) -> int:
    text, _ = _read_input(args.digest)
    pack = load_source_pack(args.sources)
    prompt = build_single_judge_prompt(text, source_pack=pack, reader_lens=args.lens)
    if args.out:
        Path(args.out).write_text(prompt, encoding="utf-8")
        print(f"Wrote Layer B judge prompt -> {args.out}")
    else:
        print(prompt)
    return 0


def cmd_judge_pairwise(args: argparse.Namespace) -> int:
    text_a, _ = _read_input(args.digest_a)
    text_b, _ = _read_input(args.digest_b)
    pack = load_source_pack(args.sources)
    prompt, mapping = build_pairwise_judge_prompt(
        text_a, text_b, source_pack=pack, reader_lens=args.lens, seed=args.seed
    )
    if args.out:
        Path(args.out).write_text(prompt, encoding="utf-8")
        key_path = Path(str(args.out) + ".key.json")
        key_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
        print(f"Wrote blind pairwise prompt -> {args.out} (key: {key_path})")
    else:
        print(prompt)
        print(f"\n# Blind mapping key (keep hidden from judge): {json.dumps(mapping)}", file=sys.stderr)
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    fx = REPO_ROOT / "evals" / "fixtures"
    golden = load_source_pack(fx / "golden_pack.json")
    quiet = load_source_pack(fx / "quiet_pack.json")
    mem = fx / "memory_fixture.json"

    scenarios = [
        ("bad_baseline.md", fx / "bad_baseline.md", ["1", "2", "3", "4", "5"], golden, mem),
        ("good_candidate.md", fx / "good_candidate.md", ["1", "2", "3", "4", "5"], golden, mem),
        ("frozen_facts.md (S1+4)", fx / "frozen_facts.md", ["1", "4"], golden, None),
        ("quiet_response.md (S1)", fx / "quiet_response.md", ["1"], quiet, mem),
        ("sample-digest.md", REPO_ROOT / "examples" / "sample-digest.md", ["1", "3", "4", "5"], None, None),
    ]

    print(f"{'Scenario':<24} {'Status':<8} {'Score':>8} {'S1':>4} {'S2':>4} {'S3':>4} {'S4':>4} {'S5':>4}  {'First Fail'}")
    print("-" * 88)
    for label, path, stages, pack, memory_path in scenarios:
        text, fmt = _read_input(str(path))
        wf = evaluate_pipeline(text, stages=stages, source_pack=pack, memory_pack=memory_path, input_format=fmt)
        cols = [str(wf["stages"][s]["score"]) if s in wf["stages"] else "-" for s in ("1", "2", "3", "4", "5")]
        first = f"S{wf['first_failure_stage']}" if wf["first_failure_stage"] else "-"
        print(
            f"{label:<24} {wf['status']:<8} {wf['deterministic_score']:>3}/{wf['deterministic_max']:<4} "
            f"{cols[0]:>4} {cols[1]:>4} {cols[2]:>4} {cols[3]:>4} {cols[4]:>4}  {first}"
        )
        if wf["failed_gates"]:
            print(f"  -> blocked by: {', '.join(wf['failed_gates'])}")
    return 0


def cmd_log_run(args: argparse.Namespace) -> int:
    text, fmt = _read_input(args.digest)
    pack = load_source_pack(args.sources)
    facts_text = _read_optional_text(args.facts)
    mem_path = Path(args.memory) if args.memory else None
    stages = _parse_stages(args.stage)
    wf = evaluate_pipeline(
        text,
        stages=stages,
        depth=args.depth,
        source_pack=pack,
        facts_text=facts_text,
        memory_pack=mem_path,
        input_format=fmt,
    )
    record: dict[str, Any] = {
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "label": args.label,
        "model": args.model,
        "digest": args.digest,
        "depth": args.depth,
        "stages_run": stages,
        "status": wf["status"],
        "deterministic_score": wf["deterministic_score"],
        "deterministic_max": wf["deterministic_max"],
        "first_failure_stage": wf["first_failure_stage"],
        "failed_gates": wf["failed_gates"],
        "stages": {s: wf["stages"][s]["score"] for s in stages},
    }
    if args.judge_json:
        merged = merge_judge_result(wf, Path(args.judge_json).read_text(encoding="utf-8"))
        record["layer_b_score"] = merged["layer_b_score"]
        record["total_score"] = merged["total_score"]
        record["band"] = merged["band"]

    history_path = Path(args.history) if args.history else DEFAULT_HISTORY
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Logged run '{args.label}' ({args.model}) -> {history_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Broadsheet 5-stage principle-backed eval harness.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_score = sub.add_parser("score", help="Score a digest or Stage 1 facts sheet across selected stages.")
    p_score.add_argument("digest", help="Path to Markdown digest, facts.md, or Issue Bundle JSON.")
    p_score.add_argument("--stage", default="all", help="Stages to run: 'all' or comma list e.g. '1,4' or '2,3'.")
    p_score.add_argument("--depth", default="editorial", choices=["brief", "editorial", "in-depth"])
    p_score.add_argument("--sources", help="Optional path to source pack (.json or .md).")
    p_score.add_argument("--facts", help="Optional frozen Stage 1 facts.md for isolated Stage 2–4 checks.")
    p_score.add_argument("--memory", help="Optional memory_fixture.json with active Story Arcs & seen URLs.")
    p_score.add_argument("--judge-json", help="Optional path to saved Layer B judge JSON.")
    p_score.add_argument("--run-judge", action="store_true", help="Call Layer B judge API if key is set.")
    p_score.add_argument("--provider", default="auto", choices=["auto", "gemini", "anthropic", "openai"])
    p_score.add_argument("--judge-model", help="Optional override model name for judge API.")
    p_score.add_argument("--lens", default="Product Leader Lens", help="Reader lens for judge rubric.")
    p_score.add_argument("--json", action="store_true", help="Emit full JSON report.")
    p_score.add_argument("--min-score", type=int, help="Exit 1 if score is below threshold or any gate fails.")
    p_score.set_defaults(func=cmd_score)

    p_cmp = sub.add_parser("compare", help="Compare baseline vs candidate stage by stage.")
    p_cmp.add_argument("baseline", help="Baseline digest path.")
    p_cmp.add_argument("candidate", help="Candidate digest path.")
    p_cmp.add_argument("--stage", default="all")
    p_cmp.add_argument("--depth", default="editorial", choices=["brief", "editorial", "in-depth"])
    p_cmp.add_argument("--sources", help="Optional path to source pack.")
    p_cmp.add_argument("--facts", help="Optional frozen facts.md.")
    p_cmp.add_argument("--memory", help="Optional memory_fixture.json.")
    p_cmp.add_argument("--json", action="store_true")
    p_cmp.set_defaults(func=cmd_compare)

    p_jp = sub.add_parser("judge-prompt", help="Export Layer B single-digest judge prompt.")
    p_jp.add_argument("digest", help="Digest path.")
    p_jp.add_argument("--sources", help="Optional path to source pack.")
    p_jp.add_argument("--lens", default="Product Leader Lens")
    p_jp.add_argument("--out", help="Write prompt to file instead of stdout.")
    p_jp.set_defaults(func=cmd_judge_prompt)

    p_pw = sub.add_parser("judge-pairwise", help="Export blind randomized A/B pairwise judge prompt.")
    p_pw.add_argument("digest_a", help="Digest A path.")
    p_pw.add_argument("digest_b", help="Digest B path.")
    p_pw.add_argument("--sources", help="Optional path to source pack.")
    p_pw.add_argument("--lens", default="Product Leader Lens")
    p_pw.add_argument("--seed", type=int, help="Optional RNG seed for reproducible ordering.")
    p_pw.add_argument("--out", help="Write prompt to file (and .key.json mapping).")
    p_pw.set_defaults(func=cmd_judge_pairwise)

    p_bench = sub.add_parser("benchmark", help="Run built-in 5-stage fixture waterfall table.")
    p_bench.set_defaults(func=cmd_benchmark)

    p_log = sub.add_parser("log-run", help="Append an experiment run to evals/results/history.jsonl.")
    p_log.add_argument("--label", required=True, help="Experiment label (e.g., prompt-v2).")
    p_log.add_argument("--model", required=True, help="Model used to generate the digest.")
    p_log.add_argument("--digest", required=True, help="Digest path.")
    p_log.add_argument("--stage", default="all")
    p_log.add_argument("--depth", default="editorial", choices=["brief", "editorial", "in-depth"])
    p_log.add_argument("--sources", help="Optional path to source pack.")
    p_log.add_argument("--facts", help="Optional frozen facts.md.")
    p_log.add_argument("--memory", help="Optional memory_fixture.json.")
    p_log.add_argument("--judge-json", help="Optional Layer B judge JSON path.")
    p_log.add_argument("--history", help="Override history JSONL path.")
    p_log.set_defaults(func=cmd_log_run)

    # suite
    def _cmd_suite(a: argparse.Namespace) -> int:
        from evals.hill_climb import run_suite

        res = run_suite(suite=a.suite, browser=a.browser)
        if a.json:
            print(json.dumps(res, indent=2))
            return 0 if res["all_passed"] else 1
        print(f"{'Scenario':<32} {'Suite':<12} {'Pass':<6} {'Gold':>8} {'BadCaught':>10}")
        print("-" * 74)
        for r in res["results"]:
            ok = "PASS" if r["passed"] else "FAIL"
            bc = "yes" if r["bad_caught"] else "NO"
            print(f"{r['id']:<32} {r['suite']:<12} {ok:<6} {r['gold_score']:>7}% {bc:>10}")
            for err in r["errors"]:
                print(f"  -> {err}")
        print("-" * 74)
        print(f"TOTAL: {res['passed']}/{res['total']} passed (suite={res['suite']}, browser={a.browser})")
        return 0 if res["all_passed"] else 1

    p_suite = sub.add_parser("suite", help="Run the public 27-scenario golden corpus.")
    p_suite.add_argument("--suite", default="all", choices=["all", "journey", "query", "edge", "adversarial"])
    p_suite.add_argument("--browser", action="store_true", help="Run Playwright Chromium UX checks.")
    p_suite.add_argument("--json", action="store_true")
    p_suite.set_defaults(func=_cmd_suite)

    # replay
    def _cmd_replay(a: argparse.Namespace) -> int:
        from evals.replay import DEFAULT_REPLAY_SPEC, run_multi_session_replay

        spec = a.spec or str(DEFAULT_REPLAY_SPEC)
        res = run_multi_session_replay(spec)
        if a.json:
            print(json.dumps(res, indent=2))
            return 0 if res["passed"] else 1
        print(f"Replay: {res['replay_id']}  |  Passed: {res['passed']}")
        print(f"Arc '{res['arc_title']}': {res['milestone_count']} milestones  |  URL dedupe OK: {res['dedupe_ok']}")
        for cp in res["checkpoints"]:
            print(f"  [{cp['id']}] {cp['status']} {cp['score']}/100  (+{cp['urls_added']} URLs, arcs={cp['arcs_updated']})")
        for rc in res["recall_checks"]:
            print(f"  [Recall: {rc['query']}] {'PASS' if rc['passed'] else 'FAIL'} ({rc['saved_hits']} saved, {rc['arc_hits']} arcs)")
        for err in res["errors"]:
            print(f"  ERROR: {err}")
        return 0 if res["passed"] else 1

    p_rep = sub.add_parser("replay", help="Run multi-week Story Arc & Save/Recall replay.")
    p_rep.add_argument("--spec", help="Optional replay spec JSON path.")
    p_rep.add_argument("--json", action="store_true")
    p_rep.set_defaults(func=_cmd_replay)

    # ux-check
    def _cmd_ux(a: argparse.Namespace) -> int:
        from evals.ux_verifier import verify_html_ux

        text, _ = _read_input(a.digest)
        res = verify_html_ux(text, depth=a.depth, target=a.target, offline=True)
        print(json.dumps(res, indent=2))
        return 0 if res.get("passed") else 1

    p_ux = sub.add_parser("ux-check", help="Run Playwright Chromium UX checks on a digest.")
    p_ux.add_argument("digest", help="Markdown digest path.")
    p_ux.add_argument("--depth", default="editorial", choices=["brief", "editorial", "in-depth"])
    p_ux.add_argument("--target", default="browser", choices=["browser", "antigravity"])
    p_ux.set_defaults(func=_cmd_ux)

    # hill-climb
    def _cmd_hc(a: argparse.Namespace) -> int:
        from evals.hill_climb import run_hill_climb

        scenario_ids = [s.strip() for s in a.scenarios.split(",") if s.strip()] if a.scenarios else None
        res = run_hill_climb(
            label=a.label,
            mode=a.mode,
            provider=a.provider,
            model=a.model,
            suite=a.suite,
            limit=a.limit,
            scenario_ids=scenario_ids,
            prompt_version=a.prompt_version,
            with_judge=a.with_judge,
            out_dir=a.out,
            history_path=a.history or DEFAULT_HISTORY,
        )
        print(json.dumps(res, indent=2))
        return 0

    p_hc = sub.add_parser("hill-climb", help="Run hybrid export or API model hill-climbing.")
    p_hc.add_argument("--label", required=True)
    p_hc.add_argument("--mode", default="export", choices=["export", "api"])
    p_hc.add_argument("--provider", default="gemini", choices=["gemini", "anthropic", "openai"])
    p_hc.add_argument("--model", default="gemini-helium")
    p_hc.add_argument("--suite", default="journey", choices=["all", "journey", "query", "edge", "adversarial"])
    p_hc.add_argument("--limit", type=int, default=3)
    p_hc.add_argument("--scenarios", help="Comma-separated scenario IDs (overrides --suite and --limit).")
    p_hc.add_argument("--prompt-version", default="v2", choices=["v2", "v3"])
    p_hc.add_argument("--with-judge", action="store_true", help="Run cross-family Layer B judge after generation.")
    p_hc.add_argument("--out", help="Output folder for prompts/drafts.")
    p_hc.add_argument("--history", help="Override history JSONL path.")
    p_hc.set_defaults(func=_cmd_hc)

    # instructions
    def _cmd_instructions(a: argparse.Namespace) -> int:
        from evals.instruction_eval import format_report, model_named, run_instruction_eval

        results = run_instruction_eval(
            model_named(a.model),
            scenarios=a.scenarios.split(",") if a.scenarios else None,
            variants=a.variants.split(",") if a.variants else None,
            runs=a.runs,
        )
        print(format_report(results))
        if a.out:
            out = Path(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        return 1 if any(r["error"] for r in results) else 0

    p_ins = sub.add_parser("instructions", help="Check whether a model follows the hosted server's instructions.")
    p_ins.add_argument("--model", default="claude-opus-5-6", help="Claude or OpenAI model ID.")
    p_ins.add_argument("--scenarios", help="Comma-separated: first_issue, separate_sources, mark_read, clean_links.")
    p_ins.add_argument("--variants", help="Comma-separated: full, short, none.")
    p_ins.add_argument("--runs", type=int, default=5, help="Runs of each scenario with each variant.")
    p_ins.add_argument("--out", help="Optional JSON path for every reply and tool call.")
    p_ins.set_defaults(func=_cmd_instructions)

    # leaderboard
    def _cmd_lb(a: argparse.Namespace) -> int:
        from evals.hill_climb import load_leaderboard

        board = load_leaderboard(a.history or DEFAULT_HISTORY)
        if not board:
            print("No hill-climb runs logged yet.")
            return 0
        print(f"{'Label':<22} {'Model':<20} {'Runs':>4} {'Avg':>6} {'Pass%':>7} {'Sec':>6} {'USD':>8}  {'Stages / Top Gate'}")
        print("-" * 108)
        for r in board:
            sec = f"{r['avg_latency_sec']:.1f}" if r["avg_latency_sec"] is not None else "-"
            usd = f"${r['total_cost_usd']:.4f}" if r["total_cost_usd"] is not None else "-"
            st = r.get("stage_summary") or "-"
            fg = f" [gate: {r['top_failed_gate']}]" if r.get("top_failed_gate") else ""
            print(f"{r['label']:<22} {r['model']:<20} {r['runs']:>4} {r['avg_score']:>6.1f} {r['pass_rate']:>6.1f}% {sec:>6} {usd:>8}  {st}{fg}")
        return 0

    p_lb = sub.add_parser("leaderboard", help="Show ranked Quality->Speed->Cost hill-climb leaderboard.")
    p_lb.add_argument("--history", help="Override history JSONL path.")
    p_lb.set_defaults(func=_cmd_lb)

    # memory-eval
    def _cmd_memory_eval(a: argparse.Namespace) -> int:
        from evals.memory_eval import format_markdown_report, run_memory_eval

        res = run_memory_eval()
        report_md = format_markdown_report(res)
        if a.report:
            rp = Path(a.report)
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(report_md, encoding="utf-8")
        if a.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(report_md)
        return 0 if res["candidate"]["overall_score"] >= 90.0 else 1

    p_me = sub.add_parser("memory-eval", help="Run 60-day head-to-head memory benchmark (v1.9 JSON vs v2.0 SQLite FTS5).")
    p_me.add_argument("--json", action="store_true", help="Emit full JSON report.")
    p_me.add_argument("--report", help="Optional path to write Markdown comparison report.")
    p_me.set_defaults(func=_cmd_memory_eval)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
