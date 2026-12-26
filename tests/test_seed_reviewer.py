#!/usr/bin/env python3
"""Tests for tools/seed_reviewer.py (#36): determinism, counts, and safety."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
TOOLS_DIR = REPO_ROOT / "tools"

for p in (SCRIPTS_DIR, TOOLS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import seed_reviewer  # noqa: E402
from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient  # noqa: E402


class TestSeedReviewer(unittest.TestCase):
    def test_seed_payload_counts_and_determinism(self) -> None:
        prof1 = seed_reviewer.build_reviewer_profile()
        prof2 = seed_reviewer.build_reviewer_profile()
        self.assertEqual(prof1, prof2)
        self.assertEqual(len(prof1["rss_feeds"]), 8)
        self.assertTrue(all(u.startswith("https://") for u in prof1["rss_feeds"]))

        snap1 = seed_reviewer.build_reviewer_snapshot()
        snap2 = seed_reviewer.build_reviewer_snapshot()
        self.assertEqual(snap1, snap2)
        self.assertEqual(len(snap1["saved_dispatches"]), 4)
        self.assertEqual(len(snap1["story_arcs"]), 2)
        self.assertEqual(len(snap1["seen_urls"]), 5)
        self.assertEqual(len(snap1["digested_sources"]), 3)

    def test_seed_reviewer_account_is_idempotent_across_runs(self) -> None:
        store = FirestoreMemoryStore(InMemoryFirestoreClient())
        uid = "reviewer_test_uid_001"

        res1 = seed_reviewer.seed_reviewer_account(store, uid, reset=True)
        self.assertEqual(res1["profile_feeds"], 8)
        self.assertEqual(res1["saved_dispatches_imported"], 4)
        self.assertEqual(res1["story_arcs_imported"], 2)
        self.assertEqual(res1["seen_urls_imported"], 5)
        self.assertEqual(res1["digested_sources_imported"], 3)
        self.assertEqual(res1["last_seen_at"], seed_reviewer.SEED_LAST_SEEN_AT)

        def _normalized_state() -> dict[str, object]:
            prof, existed = store.get_profile(uid)
            self.assertTrue(existed)
            snap = store.export_snapshot(uid)
            # Strip rolling expires_at/ttl timestamps so determinism compares exact seeded data
            for sec in ("seen_urls", "digested_sources"):
                for item in snap.get(sec, []):
                    item.pop("expires_at", None)
            snap.pop("exported_at", None)
            return {"profile": prof, "snapshot": snap}

        state_after_run_1 = _normalized_state()

        # Run a second time and verify identical resulting account state
        res2 = seed_reviewer.seed_reviewer_account(store, uid, reset=True)
        self.assertEqual(res2["profile_feeds"], 8)
        self.assertEqual(res2["saved_dispatches_imported"], 4)
        state_after_run_2 = _normalized_state()
        self.assertEqual(state_after_run_1, state_after_run_2)

        # Verify catch-up state, persisted tldr/why summaries, and recall work cleanly
        state = store.get_catchup_state(uid)
        self.assertTrue(state["profile_configured"])
        self.assertEqual(len(state_after_run_2["profile"]["rss_feeds"]), 8)
        self.assertEqual(len(state["hot_roster"]), 2)
        saved_items = state_after_run_2["snapshot"]["saved_dispatches"]
        self.assertEqual(len(saved_items), 4)
        for item in saved_items:
            self.assertTrue(str(item.get("tldr") or "").strip(), f"Missing tldr on {item.get('headline')}")
            self.assertTrue(str(item.get("why") or "").strip(), f"Missing why on {item.get('headline')}")
        recalled = store.recall(uid, query="single-GPU", limit=5)
        self.assertGreaterEqual(len(recalled["saved_dispatches"]), 1)

    def test_no_reset_preserves_existing_profile_and_newer_last_seen(self) -> None:
        store = FirestoreMemoryStore(InMemoryFirestoreClient())
        uid = "reviewer_merge_uid_002"
        store.update_profile(
            uid,
            {"gemini_share_url": "https://gemini.google.com/share/abc123"},
            timestamp_iso="2026-12-25T12:00:00Z",
        )
        store._set_last_seen(uid, "2026-12-25T12:00:00Z")

        res = seed_reviewer.seed_reviewer_account(store, uid, reset=False)
        prof, _ = store.get_profile(uid)
        self.assertEqual(prof["gemini_share_url"], "https://gemini.google.com/share/abc123")
        self.assertEqual(prof["last_seen_at"], "2026-12-25T12:00:00Z")
        self.assertEqual(res["last_seen_at"], "2026-12-25T12:00:00Z")

    def test_build_firestore_client_uses_metadata_token_provider(self) -> None:
        client = seed_reviewer.build_firestore_client(
            project_id="sample-project",
            database_id="broadsheet-db",
            token="dummy-test-token",
        )
        self.assertEqual(client.token_provider.get_token(), "dummy-test-token")

    def test_dry_run_cli_outputs_valid_json(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(TOOLS_DIR / "seed_reviewer.py"), "--dry-run"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(len(data["profile"]["rss_feeds"]), 8)
        self.assertEqual(len(data["snapshot"]["saved_dispatches"]), 4)


if __name__ == "__main__":
    unittest.main()
