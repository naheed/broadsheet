#!/usr/bin/env python3
"""CLI entrypoint for Broadsheet's 100-point content quality eval & hill-climbing harness.

Examples:
  python3 evals/run_eval.py benchmark
  python3 evals/run_eval.py score evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json
  python3 evals/run_eval.py compare evals/fixtures/bad_baseline.md evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json
  python3 evals/run_eval.py judge-prompt evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json
  python3 evals/run_eval.py judge-pairwise evals/fixtures/bad_baseline.md evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json
  python3 evals/run_eval.py log-run --label v1 --model gemini-4-neon --digest draft.md --sources evals/fixtures/golden_pack.json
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
from evals.scorer import load_source_pack, score_digest  # noqa: E402

DEFAULT_HISTORY = REPO_ROOT / "evals" / "results" / "history.jsonl"


def _read_input(path_str: str) -> tuple[str, str]:
    p = Path(path_str)
    text = p.read_text(encoding="utf-8")
    fmt = "json" if p.suffix.lower() == ".json" else "markdown"
    return text, fmt


def _print_score_report(report: dict[str, Any], label: str) -> None:
    if "total_score" in report:
        print(f"=== {label} ===")
        print(f"Total: {report['total_score']}/100  |  Band: {report['band']}")
        print(f"Layer A: {report['layer_a_score']}/40  |  Layer B: {report['layer_b_score']}/60")
        layer_a = report["layer_a"]
    else:
        layer_a = report
        print(f"=== {label} ===")
        print(f"Layer A: {layer_a['layer_a_score']}/40  |  Status: {layer_a['status']}")

    gates = layer_a["failed_gates"]
    print(f"Hard-Fail Gates: {'PASS' if not gates else 'BLOCKED (' + ', '.join(gates) + ')'}")
    print("Dimensions (Layer A):")
    for name, info in layer_a["dimensions"].items():
        print(f"  - {name:<30} {info['score']:>2}/{info['max']}")
    r = layer_a["metrics"]["readability"]
    print(
        f"Readability: {r['sentence_count']} sents, mean {r['mean_sentence_length']} words, "
        f"{len(r['long_sentences'])} >32w, FK Grade {r['fk_grade']}"
    )
    recall = layer_a["metrics"].get("lead_story_recall")
    if recall is not None:
        print(f"Lead Story Recall: {recall['recall']:.0%} (matched: {', '.join(recall['matched']) or 'none'})")

    if "layer_b_dimensions" in report:
        print("Dimensions (Layer B):")
        for name, info in report["layer_b_dimensions"].items():
            print(f"  - {name:<30} {info['points']:>2}/{info['max']} (grade {info['grade']})")
        if report.get("top_fix"):
            print(f"Top fix: {report['top_fix']}")

    if layer_a["findings"]:
        print(f"Findings ({len(layer_a['findings'])}):")
        for f in layer_a["findings"][:12]:
            prefix = f"Story #{f['story']}" if f["story"] else "Edition"
            print(f"  [{prefix}] {f['message']}")
        if len(layer_a["findings"]) > 12:
            print(f"  ... and {len(layer_a['findings']) - 12} more")


def cmd_score(args: argparse.Namespace) -> int:
    text, fmt = _read_input(args.digest)
    pack = load_source_pack(args.sources)
    layer_a = score_digest(text, source_pack=pack, input_format=fmt)

    result: dict[str, Any] = layer_a
    if args.judge_json:
        judge_text = Path(args.judge_json).read_text(encoding="utf-8")
        result = merge_judge_result(layer_a, judge_text)
    elif args.run_judge:
        prompt = build_single_judge_prompt(text, source_pack=pack, reader_lens=args.lens)
        judge_data = call_judge_api(prompt, provider=args.provider, model=args.judge_model)
        result = merge_judge_result(layer_a, judge_data)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        _print_score_report(result, args.digest)

    if args.min_score is not None:
        actual = result.get("total_score", result.get("layer_a_score", 0))
        if result.get("failed_gates") or actual < args.min_score:
            return 1
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    pack = load_source_pack(args.sources)
    text_a, fmt_a = _read_input(args.baseline)
    text_b, fmt_b = _read_input(args.candidate)
    rep_a = score_digest(text_a, source_pack=pack, input_format=fmt_a)
    rep_b = score_digest(text_b, source_pack=pack, input_format=fmt_b)
    delta = rep_b["layer_a_score"] - rep_a["layer_a_score"]

    if args.json:
        print(json.dumps({"baseline": rep_a, "candidate": rep_b, "delta": delta}, indent=2))
        return 0

    print(f"{'Metric':<32} {'Baseline':>10} {'Candidate':>10} {'Delta':>8}")
    print("-" * 64)
    for name in rep_a["dimensions"]:
        sa = rep_a["dimensions"][name]["score"]
        sb = rep_b["dimensions"][name]["score"]
        print(f"{name:<32} {sa:>7}/10 {sb:>7}/10 {sb - sa:>+8}")
    print("-" * 64)
    print(f"{'Layer A Total':<32} {rep_a['layer_a_score']:>7}/40 {rep_b['layer_a_score']:>7}/40 {delta:>+8}")
    print(
        f"{'Hard-Fail Gates':<32} {rep_a['status']:>10} {rep_b['status']:>10}"
    )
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
    fixtures_dir = REPO_ROOT / "evals" / "fixtures"
    golden_pack = load_source_pack(fixtures_dir / "golden_pack.json")
    rows = [
        ("bad_baseline.md", fixtures_dir / "bad_baseline.md", golden_pack),
        ("good_candidate.md", fixtures_dir / "good_candidate.md", golden_pack),
        ("sample-digest.md", REPO_ROOT / "examples" / "sample-digest.md", None),
    ]

    print(f"{'Fixture':<22} {'Status':<9} {'Layer A':>8} {'Coher':>6} {'Rhythm':>7} {'NoSlop':>7} {'Source':>7} {'MeanW':>6} {'FK':>5}")
    print("-" * 86)
    for label, path, pack in rows:
        text, fmt = _read_input(str(path))
        rep = score_digest(text, source_pack=pack, input_format=fmt)
        d = rep["dimensions"]
        r = rep["metrics"]["readability"]
        print(
            f"{label:<22} {rep['status']:<9} {rep['layer_a_score']:>5}/40 "
            f"{d['coherence_and_dedupe']['score']:>6} {d['sentence_rhythm']['score']:>7} "
            f"{d['zero_overlap_and_anti_slop']['score']:>7} {d['source_hygiene_and_grounding']['score']:>7} "
            f"{r['mean_sentence_length']:>6.1f} {r['fk_grade']:>5.1f}"
        )
        if rep["failed_gates"]:
            print(f"  -> blocked by: {', '.join(rep['failed_gates'])}")
    return 0


def cmd_log_run(args: argparse.Namespace) -> int:
    text, fmt = _read_input(args.digest)
    pack = load_source_pack(args.sources)
    layer_a = score_digest(text, source_pack=pack, input_format=fmt)
    record: dict[str, Any] = {
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "label": args.label,
        "model": args.model,
        "digest": args.digest,
        "sources": args.sources or "",
        "status": layer_a["status"],
        "layer_a_score": layer_a["layer_a_score"],
        "failed_gates": layer_a["failed_gates"],
        "dimensions": {k: v["score"] for k, v in layer_a["dimensions"].items()},
    }
    if args.judge_json:
        merged = merge_judge_result(layer_a, Path(args.judge_json).read_text(encoding="utf-8"))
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
    parser = argparse.ArgumentParser(description="Broadsheet 100-point content quality eval harness.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_score = sub.add_parser("score", help="Score a single digest (.md or .json).")
    p_score.add_argument("digest", help="Path to Markdown digest or Issue Bundle JSON.")
    p_score.add_argument("--sources", help="Optional path to source pack (.json or .md facts sheet).")
    p_score.add_argument("--judge-json", help="Optional path to saved Layer B judge JSON.")
    p_score.add_argument("--run-judge", action="store_true", help="Call Layer B judge API if key is set.")
    p_score.add_argument("--provider", default="auto", choices=["auto", "gemini", "anthropic", "openai"])
    p_score.add_argument("--judge-model", help="Optional override model name for judge API.")
    p_score.add_argument("--lens", default="Product Leader Lens", help="Reader lens for judge rubric.")
    p_score.add_argument("--json", action="store_true", help="Emit full JSON report.")
    p_score.add_argument("--min-score", type=int, help="Exit 1 if score is below threshold or any gate fails.")
    p_score.set_defaults(func=cmd_score)

    p_cmp = sub.add_parser("compare", help="Compare Layer A scores between baseline and candidate digests.")
    p_cmp.add_argument("baseline", help="Baseline digest path.")
    p_cmp.add_argument("candidate", help="Candidate digest path.")
    p_cmp.add_argument("--sources", help="Optional path to source pack.")
    p_cmp.add_argument("--json", action="store_true", help="Emit JSON output.")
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

    p_bench = sub.add_parser("benchmark", help="Run built-in fixture comparison table.")
    p_bench.set_defaults(func=cmd_benchmark)

    p_log = sub.add_parser("log-run", help="Append an experiment run to evals/results/history.jsonl.")
    p_log.add_argument("--label", required=True, help="Experiment label (e.g., prompt-v2).")
    p_log.add_argument("--model", required=True, help="Model used to generate the digest.")
    p_log.add_argument("--digest", required=True, help="Digest path.")
    p_log.add_argument("--sources", help="Optional path to source pack.")
    p_log.add_argument("--judge-json", help="Optional Layer B judge JSON path.")
    p_log.add_argument("--history", help="Override history JSONL path.")
    p_log.set_defaults(func=cmd_log_run)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
