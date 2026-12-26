#!/usr/bin/env python3
"""Side-by-side A/B evaluation harness: Raw Host Agent Draft vs. Broadsheet Gemini Managing Editor.

Uses Python standard library only + `$GEMINI_API_KEY` (via Gemini Interactions v1 with `store=False`).

Usage:
  # Run built-in messy host-agent fixtures (simulating typical ChatGPT/Gemini raw outputs):
  python3 tools/eval_editor.py

  # Run on any local Markdown digest file:
  python3 tools/eval_editor.py --input examples/sample-digest.md --lens "VP of Engineering Lens"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.editor import (  # noqa: E402
    DEFAULT_EDITOR_MODEL,
    _plain_text,
    ingest_stories,
    maybe_edit_bundle,
)
from ingest.markdown_adapter import ingest_markdown  # noqa: E402


BUILTIN_CASES: list[dict[str, Any]] = [
    {
        "name": "Messy Multi-Newsletter Overlap + AI Hype + Missed Story Arc",
        "reader_lens": "VP of Engineering Lens",
        "hot_roster": [
            {
                "arc_id": "open-weight-inference-economics",
                "title": "Open-Weight Inference Economics",
                "aliases": ["open-weight reasoning", "self-hosted inference", "serverless token pricing"],
                "entities": ["FP8", "inference", "H100"],
                "current_state": "Open-weight reasoning checkpoints narrowing frontier gap on enterprise clusters.",
            },
            {
                "arc_id": "agent-sandbox-containment",
                "title": "Agent Sandbox Containment",
                "aliases": ["agent sandboxing", "read-only container isolation"],
                "entities": ["sandbox", "isolation", "containment"],
                "current_state": "Cloud vendors drafting default filesystem isolation policies for hosted agents.",
            },
        ],
        "stories": [
            {
                "headline": "Game-Changing Open-Weight Model Revolutionizes Enterprise Inference Costs by 40%",
                "rubric": "AI INFRASTRUCTURE",
                "tldr": (
                    "In today's fast-paced AI landscape, a groundbreaking new open-weight reasoning model "
                    "seamlessly reduces enterprise serving costs by 40% while unlocking a 128k context window "
                    "for teams looking to supercharge their workflows."
                ),
                "why_it_matters": "This transformative shift empowers engineering leaders to leverage cutting-edge models.",
                "more_details": (
                    "In today's fast-paced AI landscape, a groundbreaking new open-weight reasoning model "
                    "seamlessly reduces enterprise serving costs by 40% while unlocking a 128k context window. "
                    "Quantized FP8 weights run on a single 8-GPU node with 420ms median time-to-first-token, "
                    "though long-context accuracy drops 6% above 96k tokens."
                ),
                "stats": [
                    {"value": "40%", "label": "LOWER COST PER MILLION TOKENS"},
                    {"value": "128k", "label": "CONTEXT WINDOW"},
                ],
                "sources": [
                    {"label": "Open-Weight Release Report", "url": "https://example.org/open-weight-report?utm_source=substack", "role": "Primary"}
                ],
            },
            {
                "headline": "Newsletter #2: Open-Weight Reasoning Release Sparks 35% Serverless Price War",
                "rubric": "AI INFRASTRUCTURE",
                "tldr": (
                    "Another newsletter delves into the exact same open-weight reasoning model drop (40% cheaper) "
                    "and notes that three cloud API providers already cut serverless reasoning prices by 35% within 72 hours."
                ),
                "why_it_matters": "API spend budgets should be re-negotiated before annual renewals.",
                "more_details": "Two providers kept enterprise rate limits unchanged during the price cut; one added a 24-hour prompt cache discount.",
                "sources": [
                    {"label": "Open-Weight Release Report", "url": "https://example.org/open-weight-report", "role": "Primary"},
                    {"label": "Cloud Pricing Tracker", "url": "https://example.org/cloud-pricing-cut", "role": "Reporting"},
                ],
            },
            {
                "headline": "Cloud Hosts Roll Out Default Read-Only Sandboxes for Autonomous Coding Agents",
                "rubric": "SECURITY",
                "tldr": (
                    "Major cloud providers turned on default read-only root filesystems and outbound allowlists "
                    "for hosted agent containers, measuring under 4ms cold-start overhead."
                ),
                "why_it_matters": "Security teams can adopt hosted agents with tighter blast-radius bounds.",
                "more_details": "Three large banks piloted the isolation profile for 30 days with zero build pipeline regressions.",
                "stats": [{"value": "4ms", "label": "COLD-START OVERHEAD"}],
                "sources": [
                    {"label": "Cloud Security Advisory", "url": "https://example.org/agent-sandbox-ga", "role": "Primary"},
                    {"label": "Enterprise Pilot Report", "url": "https://example.org/bank-sandbox-pilot", "role": "Reporting"},
                ],
            },
            {
                "headline": "Rust 1.92 Cuts Incremental Workspace Link Times by 22%",
                "rubric": "ENGINEERING",
                "tldr": (
                    "Rust 1.92 enabled parallel linker partitioning by default on Linux x86_64, cutting incremental "
                    "workspace link times by 22% and peak linker RAM by 14%."
                ),
                "why_it_matters": "Teams with large Rust monorepos get faster local edit-compile-test loops without hardware upgrades.",
                "more_details": "macOS support remains behind an opt-in nightly flag until DWARF symbol merging stabilizes.",
                "stats": [{"value": "22%", "label": "FASTER INCREMENTAL LINKS"}],
                "sources": [
                    {"label": "Rust 1.92 Release Notes", "url": "https://example.org/rust-192", "role": "Primary"}
                ],
            },
        ],
    },
    {
        "name": "Bloated Verbose Host Dump (Long TL;DRs + Missing Why It Matters + Paraphrased Echo)",
        "reader_lens": "Product Leader Lens",
        "hot_roster": [],
        "stories": [
            {
                "headline": "Stripe Launches Programmable Stablecoin Treasury Accounts in 42 Countries",
                "rubric": "FINTECH",
                "tldr": (
                    "In a truly transformative move for global commerce, Stripe announced that businesses in 42 countries "
                    "can now hold, convert, and settle balances directly in USDC and EURC inside standard merchant accounts "
                    "with a 0.25% conversion fee, eliminating traditional 3-day correspondent bank wires and unlocking "
                    "seamless cross-border liquidity for software platforms operating across emerging markets."
                ),
                "why_it_matters": "",
                "more_details": (
                    "Stripe announced that businesses in 42 countries can now hold and settle balances in USDC and EURC "
                    "inside standard merchant accounts with a 0.25% conversion fee, replacing 3-day correspondent wires. "
                    "Treasury balances earn no yield directly, and automated sweeps to local fiat remain limited to USD, EUR, and GBP at launch."
                ),
                "sources": [
                    {"label": "Stripe Product Changelog", "url": "https://example.com/stripe-stablecoin-treasury", "role": "Primary"}
                ],
            },
            {
                "headline": "Browser Vendors Agree on Shared Prompt-Injection Isolation Spec for Web Agents",
                "rubric": "PLATFORM",
                "tldr": (
                    "Engineers from Chromium, WebKit, and Gecko published a joint draft defining an isolated DOM content "
                    "attribute that marks third-party comments and ad frames as untrusted for browser-use AI agents, "
                    "cutting indirect injection success rates from 38% to 7% in initial benchmarks."
                ),
                "why_it_matters": "",
                "more_details": (
                    "The working group targets origin trials in Q3 2026, though legacy sites without the markup will still "
                    "require client-side heuristics."
                ),
                "sources": [
                    {"label": "W3C Agent Security Draft", "url": "https://example.org/w3c-agent-dom-isolation", "role": "Primary"}
                ],
            },
        ],
    },
]


def _render_story_summary(bundle: dict[str, Any]) -> str:
    ed = (bundle.get("editions") or [{}])[0]
    lines: list[str] = []
    for idx, st in enumerate(ed.get("stories") or [], start=1):
        arc = f" [Arc: {st.get('arc')} (`{st.get('arc_id')}`)]" if st.get("arc_id") or st.get("arc") else ""
        lines.append(f"  {idx}. **{st.get('headline')}** ({st.get('rubric')}){arc}")
        lines.append(f"     - TL;DR: {_plain_text(st.get('tldr_md') or st.get('tldr_html') or '')}")
        lines.append(f"     - Why:   {_plain_text(st.get('why_md') or st.get('why_html') or '')}")
        det = _plain_text(st.get("details_md") or st.get("details_html") or "")
        if det:
            lines.append(f"     - More:  {det}")
        srcs = [f"{lk.get('label')} <{lk.get('url')}>" for lk in (st.get("links") or [])]
        lines.append(f"     - Links ({len(srcs)}): {', '.join(srcs)}")
    return "\n".join(lines)


def run_case(
    name: str,
    raw_bundle: dict[str, Any],
    *,
    reader_lens: str,
    hot_roster: list[dict[str, Any]] | None,
    model: str,
    timeout_s: float,
) -> dict[str, Any]:
    edited_bundle, report = maybe_edit_bundle(
        raw_bundle,
        reader_lens=reader_lens,
        hot_roster=hot_roster,
        mode="on",
        model=model,
        timeout_s=timeout_s,
    )
    comp = report.get("comparison") or {}
    print(f"\n{'=' * 78}")
    print(f"CASE: {name}")
    print(f"Model: {model} | Status: {report.get('status')} | Applied: {report.get('applied')}")
    if comp:
        print(
            f"Score: {comp['raw_score']} -> {comp['edited_score']} (delta {comp['score_delta']:+d}) | "
            f"Stories: {comp['raw_story_count']} -> {comp['edited_story_count']} | "
            f"Hype removed: {comp['hype_removed']} | Dupes merged: {comp['duplicates_resolved']} | "
            f"Echoes fixed: {comp['overlaps_resolved']} | Arcs added: {comp['arcs_added']} | "
            f"Guardrail OK: {comp['preservation_ok']} | Latency: {comp['latency_ms']}ms"
        )
        if comp.get("preservation_reasons"):
            print(f"Guardrail reasons: {comp['preservation_reasons']}")
    print("\n--- RAW HOST AGENT OUTPUT ---")
    print(_render_story_summary(raw_bundle))
    print("\n--- BROADSHEET GEMINI MANAGING EDITOR OUTPUT ---")
    print(_render_story_summary(edited_bundle))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Raw Host Agent vs. Gemini Managing Editor side-by-side.")
    parser.add_argument("--input", help="Optional path to a Markdown digest file to evaluate.")
    parser.add_argument("--lens", default="VP of Engineering Lens", help="Reader lens for Why It Matters.")
    parser.add_argument("--arcs", help="Optional JSON file containing hot_roster Story Arcs.")
    parser.add_argument("--model", default=DEFAULT_EDITOR_MODEL, help=f"Gemini model (default: {DEFAULT_EDITOR_MODEL}).")
    parser.add_argument("--timeout", type=float, default=20.0, help="API timeout in seconds.")
    args = parser.parse_args(argv)

    if not os.environ.get("GEMINI_API_KEY"):
        print("ERROR: GEMINI_API_KEY is not set in environment.", file=sys.stderr)
        return 2

    if args.input:
        md_text = Path(args.input).read_text(encoding="utf-8")
        roster = json.loads(Path(args.arcs).read_text(encoding="utf-8")) if args.arcs else []
        raw_bundle = ingest_markdown(md_text, reader_lens=args.lens, timestamp_iso="2026-12-25")
        run_case(
            f"File: {args.input}",
            raw_bundle,
            reader_lens=args.lens,
            hot_roster=roster,
            model=args.model,
            timeout_s=args.timeout,
        )
        return 0

    for case in BUILTIN_CASES:
        raw_bundle = ingest_stories(
            case["stories"],
            reader_lens=case["reader_lens"],
            timestamp_iso="2026-12-25",
        )
        run_case(
            case["name"],
            raw_bundle,
            reader_lens=case["reader_lens"],
            hot_roster=case["hot_roster"],
            model=args.model,
            timeout_s=args.timeout,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
