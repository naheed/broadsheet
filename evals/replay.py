"""Multi-session longitudinal replay for Story Arcs (J5) and Save & Recall (J6).

Runs sequential dated checkpoints through Broadsheet's REAL `core/memory.py` inside a
temporary directory so we test compounding reading memory across weeks without touching
the user's live `~/.config/broadsheet/memory.json`.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BROADSHEET_SCRIPTS = REPO_ROOT / "skills" / "broadsheet" / "scripts"
if str(BROADSHEET_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BROADSHEET_SCRIPTS))

from core.memory import (  # noqa: E402
    filter_unseen_urls,
    list_story_arcs,
    mark_edition_seen,
    recall_memory,
    save_dispatch,
)
from ingest.markdown_adapter import ingest_markdown  # noqa: E402

from evals.stages import evaluate_pipeline  # noqa: E402

DEFAULT_REPLAY_SPEC = REPO_ROOT / "evals" / "corpus" / "arcs" / "multi_week_replay.json"


def _memory_snapshot_for_eval(memory_path: Path) -> dict[str, Any]:
    arcs = list_story_arcs(status="active", memory_path=memory_path)
    formatted_arcs = []
    for a in arcs:
        milestones = a.get("milestones") or []
        last = milestones[-1] if milestones else {}
        formatted_arcs.append(
            {
                "title": a.get("title", ""),
                "last_updated": last.get("date", ""),
                "last_summary": last.get("delta") or last.get("headline") or "",
                "keywords": [],
            }
        )
    raw = json.loads(memory_path.read_text(encoding="utf-8")) if memory_path.exists() else {}
    return {"active_arcs": formatted_arcs, "seen_urls": list(raw.get("seen_urls") or [])}


def run_multi_session_replay(spec_path: str | Path = DEFAULT_REPLAY_SPEC) -> dict[str, Any]:
    """Execute a multi-week checkpoint replay and verify Arc progression + Save/Recall."""
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    checkpoints = spec.get("checkpoints") or []
    recall_checks = spec.get("recall_checks") or []
    expected_arc_title = spec.get("expected_arc_title", "")
    expected_min_milestones = int(spec.get("expected_min_milestones", len(checkpoints)))

    checkpoint_results: list[dict[str, Any]] = []
    recall_results: list[dict[str, Any]] = []
    errors: list[str] = []

    with tempfile.TemporaryDirectory() as td:
        mem_path = Path(td) / "memory.json"

        for idx, cp in enumerate(checkpoints, start=1):
            md = cp["digest_md"]
            date_iso = cp["date_iso"]
            mem_snap = _memory_snapshot_for_eval(mem_path)
            pack = cp.get("source_pack")

            wf = evaluate_pipeline(
                md,
                stages=["1", "2", "3", "4", "5"],
                depth=cp.get("depth", "editorial"),
                source_pack=pack,
                memory_pack=mem_snap if idx > 1 else None,
            )

            bundle = ingest_markdown(md, issue_number=idx, timestamp_iso=date_iso)
            mark_res = mark_edition_seen(bundle, memory_path=mem_path, timestamp_iso=date_iso)

            # Re-marking the same edition must add 0 new URLs and duplicate 0 milestones
            dup_res = mark_edition_seen(bundle, memory_path=mem_path, timestamp_iso=date_iso)
            if dup_res["urls_added"] != 0:
                errors.append(f"Checkpoint {cp['id']}: idempotent mark-seen added {dup_res['urls_added']} duplicate URL(s).")

            for save_req in cp.get("save_stories") or []:
                story_num = int(save_req.get("story_number", 1))
                story = next(
                    (s for s in bundle["editions"][0]["stories"] if s["number"] == story_num),
                    None,
                )
                if story is None:
                    errors.append(f"Checkpoint {cp['id']}: story #{story_num} missing for save.")
                    continue
                save_dispatch(
                    story,
                    issue_date=date_iso[:10],
                    tags=list(save_req.get("tags") or []),
                    arc_title=save_req.get("arc_title"),
                    memory_path=mem_path,
                )

            if wf["status"] != "PASS" or wf["deterministic_score"] < 85:
                errors.append(
                    f"Checkpoint {cp['id']}: status={wf['status']} score={wf['deterministic_score']}/100 gates={wf['failed_gates']}"
                )

            checkpoint_results.append(
                {
                    "id": cp["id"],
                    "date_iso": date_iso,
                    "status": wf["status"],
                    "score": wf["deterministic_score"],
                    "urls_added": mark_res["urls_added"],
                    "arcs_updated": mark_res["arcs_updated"],
                    "failed_gates": wf["failed_gates"],
                }
            )

        arcs = list_story_arcs(status="active", memory_path=mem_path)
        target_arc = next((a for a in arcs if a.get("title", "").lower() == expected_arc_title.lower()), None)
        milestone_count = len((target_arc or {}).get("milestones") or [])
        if expected_arc_title and milestone_count < expected_min_milestones:
            errors.append(
                f"Story Arc '{expected_arc_title}' has {milestone_count} milestone(s), expected >= {expected_min_milestones}."
            )

        # Verify unseen-URL deduplication works on a previously seen link
        dedupe_url = spec.get("dedupe_check_url")
        dedupe_ok = True
        if dedupe_url:
            split = filter_unseen_urls([dedupe_url, "https://example.org/brand-new-unseen"], memory_path=mem_path)
            dedupe_ok = len(split["seen"]) == 1 and split["unseen"] == ["https://example.org/brand-new-unseen"]
            if not dedupe_ok:
                errors.append(f"URL deduplication failed for '{dedupe_url}'.")

        for rc in recall_checks:
            hits = recall_memory(rc["query"], memory_path=mem_path)
            saved_hits = hits.get("saved_dispatches") or []
            arc_hits = hits.get("story_arcs") or []
            top_blob = json.dumps(saved_hits[:1] + arc_hits[:1], ensure_ascii=False).lower()
            missing = [kw for kw in (rc.get("must_contain") or []) if kw.lower() not in top_blob]
            passed = bool(saved_hits or arc_hits) and not missing
            if not passed:
                errors.append(f"Recall '{rc['query']}' failed (missing: {missing}, hits={len(saved_hits)} saved / {len(arc_hits)} arcs).")
            recall_results.append(
                {
                    "query": rc["query"],
                    "passed": passed,
                    "saved_hits": len(saved_hits),
                    "arc_hits": len(arc_hits),
                    "missing": missing,
                }
            )

    return {
        "replay_id": spec.get("replay_id", "multi-week-replay"),
        "passed": len(errors) == 0,
        "checkpoints": checkpoint_results,
        "arc_title": expected_arc_title,
        "milestone_count": milestone_count,
        "dedupe_ok": dedupe_ok,
        "recall_checks": recall_results,
        "errors": errors,
    }
