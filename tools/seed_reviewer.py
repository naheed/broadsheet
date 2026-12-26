#!/usr/bin/env python3
"""Deterministic reviewer account seed script for Broadsheet Hosted MCP v2 (#36).

Populates a Google/OpenAI reviewer account (`users/{uid}` in Firestore) with identical,
reproducible sample data on every run:
  - Profile with neutral publication title, reader lens, and 8 active primary-source feeds
    drawn from Broadsheet's curated starter topic packs (`skills/broadsheet/assets/topic_packs/`)
  - 4 saved stories (`saved_dispatches`) across AI, Systems, Markets, and Biotech
  - Reading history (`seen_urls`, `digested_sources` hashes, 2 active Story Arcs with milestones,
    and deterministic `last_seen_at`)

Zero credentials, personal emails, or project IDs are stored in this repository.

Usage:
  # Inspect the deterministic seed payload without touching Firestore:
  python3 tools/seed_reviewer.py --dry-run

  # Seed a Firestore reviewer UID (uses gcloud auth print-access-token or GOOGLE_OAUTH_ACCESS_TOKEN):
  python3 tools/seed_reviewer.py --uid <REVIEWER_FIREBASE_UID> --project <GCP_PROJECT_ID> --database broadsheet-db
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
PACKS_DIR = REPO_ROOT / "skills" / "broadsheet" / "assets" / "topic_packs"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.cloud_memory import (  # noqa: E402
    FirestoreMemoryStore,
    MetadataTokenProvider,
    RestFirestoreClient,
    canonical_source_hash,
)

# Fixed deterministic anchor timestamps so every run produces identical content & history
SEED_CREATED_AT = "2026-12-10T08:00:00Z"
SEED_LAST_SEEN_AT = "2026-12-20T08:00:00Z"


def load_reviewer_feeds() -> list[str]:
    """Deterministically select 8 active HTTPS primary-source feeds from starter topic packs."""
    pack_specs = [
        ("ai-frontier.json", 3),
        ("systems-engineering.json", 3),
        ("markets-macro.json", 1),
        ("biotech.json", 1),
    ]
    feeds: list[str] = []
    seen: set[str] = set()
    for filename, count in pack_specs:
        data = json.loads((PACKS_DIR / filename).read_text(encoding="utf-8"))
        taken = 0
        for entry in data.get("feeds") or []:
            url = str(entry.get("url") or "").strip()
            if url.startswith("https://") and url not in seen:
                seen.add(url)
                feeds.append(url)
                taken += 1
                if taken >= count:
                    break
    if len(feeds) != 8:
        raise RuntimeError(f"Expected 8 starter feeds for reviewer account, got {len(feeds)}.")
    return feeds


def build_reviewer_profile() -> dict[str, Any]:
    """Return the deterministic reviewer profile updates (8 active feeds)."""
    return {
        "publication": "Broadsheet Reviewer Desk",
        "subtitle": "Sample cross-domain catch-up briefing for review",
        "reader_lens": "Engineering & Product Leader Lens",
        "theme": "editorial",
        "gmail_query": "category:updates OR label:newsletters",
        "priority_sources": [
            "Google DeepMind Blog",
            "Hugging Face Blog",
            "The Rust Programming Language Blog",
            "FRED Blog",
        ],
        "rss_feeds": load_reviewer_feeds(),
        "issue_count": 5,
    }


def build_reviewer_snapshot() -> dict[str, Any]:
    """Return a deterministic portable v2.0 snapshot with 4 saved stories, 2 arcs, and history."""
    saved_dispatches = [
        {
            "headline": "Open-Weight Reasoning Models Reach Single-GPU Production Parity",
            "rubric": "AI INFRASTRUCTURE",
            "arc": "Open-Weight Inference Economics",
            "tldr": (
                "Hybrid open-weight models now sustain 350 tok/s on a single datacenter GPU with a 1M-token "
                "context window at $0.15/$0.45 per million tokens."
            ),
            "why": (
                "Route high-volume classification and triage workloads to compact open models while keeping "
                "frontier APIs for complex reasoning."
            ),
            "links": [
                {
                    "label": "OpenBench 2026 Evaluation Report",
                    "url": "https://example.org/reviewer/openbench-2026",
                    "role": "Paper",
                },
                {
                    "label": "Systems Weekly Single-GPU Deep Dive",
                    "url": "https://example.org/reviewer/single-gpu-inference",
                    "role": "Analysis",
                },
            ],
            "tags": ["ai", "inference", "open-weight"],
            "issue_date": "2026-12-18",
            "saved_at": "2026-12-18T09:15:00Z",
        },
        {
            "headline": "Cloud Hosts Enable Default Read-Only Sandboxes for Coding Agents",
            "rubric": "SECURITY",
            "arc": "Agent Sandbox Containment",
            "tldr": (
                "Major cloud providers turned on default read-only root filesystems and outbound allowlists "
                "for hosted agent containers with under 4ms cold-start overhead."
            ),
            "why": (
                "Platform teams can adopt hosted coding agents with tighter blast-radius bounds and no build regressions."
            ),
            "links": [
                {
                    "label": "Cloud Security Isolation Advisory",
                    "url": "https://example.org/reviewer/agent-sandbox-ga",
                    "role": "Primary",
                }
            ],
            "tags": ["security", "agents", "sandboxing"],
            "issue_date": "2026-12-19",
            "saved_at": "2026-12-19T10:30:00Z",
        },
        {
            "headline": "Cloud Capex Tops $320B as Central Banks Slow Rate Cuts",
            "rubric": "MARKETS & MACRO",
            "tldr": (
                "Annual hyperscaler infrastructure spending passed $320B, up 28% year-over-year, while central "
                "banks signaled slower rate cuts entering Q2."
            ),
            "why": (
                "Tie software procurement and tooling budgets to measured workflow outcomes while capital remains costly."
            ),
            "links": [
                {
                    "label": "Macro Capex Filing Summary",
                    "url": "https://example.org/reviewer/cloud-capex-320b",
                    "role": "Reporting",
                }
            ],
            "tags": ["macro", "cloud", "budgets"],
            "issue_date": "2026-12-19",
            "saved_at": "2026-12-19T11:05:00Z",
        },
        {
            "headline": "Grid-Scale Solid-State Storage Passes 18-Month Utility Field Trial",
            "rubric": "SCIENCE & BIOTECH",
            "tldr": (
                "Regional utilities completed an 18-month modular solid-state battery trial with 94% efficiency, "
                "under 3% degradation, and zero thermal events."
            ),
            "why": (
                "Safer storage chemistry shortens urban fire-code reviews by 12 to 18 months near datacenters."
            ),
            "links": [
                {
                    "label": "Energy Systems Utility Trial Data",
                    "url": "https://example.org/reviewer/solid-state-grid-trial",
                    "role": "Primary",
                }
            ],
            "tags": ["energy", "grid", "storage"],
            "issue_date": "2026-12-20",
            "saved_at": "2026-12-20T07:45:00Z",
        },
    ]

    story_arcs = [
        {
            "arc_id": "open-weight-inference-economics",
            "title": "Open-Weight Inference Economics",
            "status": "active",
            "aliases": ["open-weight reasoning", "single-gpu inference", "serverless token pricing"],
            "entities": ["FP8", "MoE", "inference"],
            "current_state": "Open-weight reasoning checkpoints hit single-GPU production parity, triggering 35% serverless price cuts.",
            "first_seen_at": "2026-12-12T08:00:00Z",
            "last_updated_at": "2026-12-18T09:15:00Z",
            "milestones": [
                {
                    "id": 1,
                    "date": "2026-12-12",
                    "delta": "Quantized FP8 sparse checkpoints narrowed the reasoning gap on enterprise extraction tasks.",
                    "sources": [
                        {"label": "Sparse Routing Benchmark", "url": "https://example.org/reviewer/sparse-fp8-bench"}
                    ],
                },
                {
                    "id": 2,
                    "date": "2026-12-18",
                    "delta": "Single-GPU hybrid models reached 350 tok/s at $0.15/$0.45 per million tokens.",
                    "sources": [
                        {"label": "OpenBench 2026 Evaluation Report", "url": "https://example.org/reviewer/openbench-2026"}
                    ],
                },
            ],
        },
        {
            "arc_id": "agent-sandbox-containment",
            "title": "Agent Sandbox Containment",
            "status": "active",
            "aliases": ["agent sandboxing", "read-only container isolation"],
            "entities": ["sandbox", "isolation", "allowlist"],
            "current_state": "Major cloud hosts enabled default read-only root filesystems and outbound allowlists under 4ms overhead.",
            "first_seen_at": "2026-12-14T08:00:00Z",
            "last_updated_at": "2026-12-19T10:30:00Z",
            "milestones": [
                {
                    "id": 1,
                    "date": "2026-12-14",
                    "delta": "Cloud providers published draft filesystem containment specs for autonomous coding agents.",
                    "sources": [
                        {"label": "Draft Isolation Spec", "url": "https://example.org/reviewer/agent-sandbox-draft"}
                    ],
                },
                {
                    "id": 2,
                    "date": "2026-12-19",
                    "delta": "Default read-only sandboxes rolled out to GA with <4ms cold-start overhead.",
                    "sources": [
                        {"label": "Cloud Security Isolation Advisory", "url": "https://example.org/reviewer/agent-sandbox-ga"}
                    ],
                },
            ],
        },
    ]

    seen_urls = [
        {
            "canonical_url": "https://example.org/reviewer/openbench-2026",
            "headline": "Open-Weight Reasoning Models Reach Single-GPU Production Parity",
            "seen_at": "2026-12-18T09:15:00Z",
        },
        {
            "canonical_url": "https://example.org/reviewer/single-gpu-inference",
            "headline": "Systems Weekly Single-GPU Deep Dive",
            "seen_at": "2026-12-18T09:15:00Z",
        },
        {
            "canonical_url": "https://example.org/reviewer/agent-sandbox-ga",
            "headline": "Cloud Hosts Enable Default Read-Only Sandboxes for Coding Agents",
            "seen_at": "2026-12-19T10:30:00Z",
        },
        {
            "canonical_url": "https://example.org/reviewer/cloud-capex-320b",
            "headline": "Cloud Capex Tops $320B as Central Banks Slow Rate Cuts",
            "seen_at": "2026-12-19T11:05:00Z",
        },
        {
            "canonical_url": "https://example.org/reviewer/solid-state-grid-trial",
            "headline": "Grid-Scale Solid-State Storage Passes 18-Month Utility Field Trial",
            "seen_at": "2026-12-20T07:45:00Z",
        },
    ]

    digested_sources = [
        {
            "source_hash": canonical_source_hash(f"reviewer-sample-digest-{idx:02d}", "gmail"),
            "source_kind": "gmail",
            "digested_at": ts,
        }
        for idx, ts in (
            (1, "2026-12-18T09:15:00Z"),
            (2, "2026-12-19T10:30:00Z"),
            (3, "2026-12-20T07:45:00Z"),
        )
    ]

    return {
        "schema_version": "2.0",
        "last_seen_at": SEED_LAST_SEEN_AT,
        "saved_dispatches": saved_dispatches,
        "story_arcs": story_arcs,
        "seen_urls": seen_urls,
        "digested_sources": digested_sources,
    }


def seed_reviewer_account(
    store: FirestoreMemoryStore,
    uid: str,
    *,
    reset: bool = True,
) -> dict[str, Any]:
    """Deterministically seed `users/{uid}` in `store` with profile, 8 feeds, 4 saved stories, and history."""
    deleted: dict[str, Any] | None = None
    if reset:
        deleted = store.delete_all_user_data(uid)

    profile_updates = build_reviewer_profile()
    profile = store.update_profile(
        uid,
        profile_updates,
        reset=reset,
        timestamp_iso=SEED_CREATED_AT,
    )
    snapshot = build_reviewer_snapshot()
    import_summary = store.import_snapshot(uid, snapshot)
    return {
        "uid": uid,
        "reset": reset,
        "deleted_before_seed": deleted,
        "profile_feeds": len(profile.get("rss_feeds") or []),
        "saved_dispatches_imported": import_summary["saved_dispatches_imported"],
        "story_arcs_imported": import_summary["story_arcs_imported"],
        "seen_urls_imported": import_summary["seen_urls_imported"],
        "digested_sources_imported": import_summary["digested_sources_imported"],
        "last_seen_at": import_summary["last_seen_at"],
    }


def _resolve_access_token(token_env: str) -> str:
    env_val = os.environ.get(token_env, "").strip()
    if env_val:
        return env_val
    proc = subprocess.run(
        ["gcloud", "auth", "print-access-token"],
        capture_output=True,
        text=True,
        check=False,
    )
    tok = proc.stdout.strip()
    if proc.returncode == 0 and tok:
        return tok
    raise RuntimeError(
        f"No OAuth access token available. Set {token_env} or sign in with gcloud before seeding Firestore."
    )


def build_firestore_client(*, project_id: str, database_id: str, token: str) -> RestFirestoreClient:
    """Construct a RestFirestoreClient backed by an explicit static OAuth token."""
    return RestFirestoreClient(
        project_id=project_id,
        database_id=database_id,
        token_provider=MetadataTokenProvider(static_token=token),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministically seed a Broadsheet MCP v2 reviewer account (#36)."
    )
    parser.add_argument("--dry-run", action="store_true", help="Print the deterministic seed payload without writing.")
    parser.add_argument("--uid", help="Firebase Auth UID of the reviewer test account.")
    parser.add_argument("--project", default=os.environ.get("BROADSHEET_FIRESTORE_PROJECT", ""), help="GCP project ID.")
    parser.add_argument(
        "--database",
        default=os.environ.get("BROADSHEET_FIRESTORE_DB", "broadsheet-db"),
        help="Named Firestore database ID (default: broadsheet-db).",
    )
    parser.add_argument(
        "--token-env",
        default="GOOGLE_OAUTH_ACCESS_TOKEN",
        help="Environment variable holding an OAuth access token (falls back to gcloud auth print-access-token).",
    )
    parser.add_argument("--no-reset", action="store_true", help="Merge into existing account data instead of resetting first.")
    args = parser.parse_args(argv)

    if args.dry_run:
        payload = {
            "profile": build_reviewer_profile(),
            "snapshot": build_reviewer_snapshot(),
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if not args.uid:
        parser.error("--uid is required unless --dry-run is set.")
    if not args.project:
        parser.error("--project (or BROADSHEET_FIRESTORE_PROJECT) is required unless --dry-run is set.")

    token = _resolve_access_token(args.token_env)
    client = build_firestore_client(project_id=args.project, database_id=args.database, token=token)
    store = FirestoreMemoryStore(client)
    result = seed_reviewer_account(store, args.uid, reset=not args.no_reset)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
