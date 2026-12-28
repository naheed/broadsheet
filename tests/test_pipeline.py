"""End-to-end test suite for Broadsheet (content layer, visual themes, manifest, and PII guard)."""

from __future__ import annotations

import datetime as dt
import email.utils
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "broadsheet" / "scripts"
CLI = SCRIPTS_DIR / "cli.py"
sys.path.insert(0, str(SCRIPTS_DIR))
os.environ.setdefault("BROADSHEET_READ_ARTICLES", "off")  # Never open the made-up links in these tests

from core.metrics import (  # noqa: E402
    chunk_paragraphs,
    dedupe_stats,
    extract_key_figures,
    extract_pull_quote,
    extract_structured_stats,
    filter_redundant_pull_quote,
    trim_tldr_echo,
)
from core.memory import (  # noqa: E402
    clear_memory,
    filter_unseen_urls,
    is_seen_or_duplicate,
    list_story_arcs,
    mark_edition_seen,
    recall_memory,
    record_memory_event,
    save_dispatch,
    upsert_story_arc,
)
from core.profile import compute_catchup_window, load_profile, write_profile_template  # noqa: E402
from core.rubrics import classify_rubric  # noqa: E402
from core.schema import validate_bundle  # noqa: E402
from core.urls import publisher_from_url, unwrap_url  # noqa: E402
from ingest.gemini_share_adapter import ingest_gemini_share  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import FeedError, NothingNewError, ingest_rss, parse_feed_xml  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402
from render.engine import list_themes, render_bundle  # noqa: E402


class TestCoreUtilities(unittest.TestCase):
    def test_url_unwrap_and_utm_strip(self) -> None:
        raw = (
            "https://www.google.com/url?sa=E&source=gmail&q="
            "https://www.example.com/post?id=42%26utm_source%3Dnewsletter%26fbclid%3Dabc"
        )
        cleaned = unwrap_url(raw)
        self.assertEqual(cleaned, "https://www.example.com/post?id=42")
        self.assertEqual(publisher_from_url(cleaned), "example.com")

    def test_rubrics_multi_domain(self) -> None:
        self.assertEqual(classify_rubric("Central Banks Signal Rate Normalization & $320B Capex")[0], "MARKETS & FINANCE")
        self.assertEqual(classify_rubric("Congress Passes Bipartisan Export Control Legislation")[0], "POLICY & WORLD")
        self.assertEqual(classify_rubric("Zero-Day Vulnerability and Cyber Breach Oversight")[0], "SECURITY & TRUST")
        self.assertEqual(classify_rubric("Solid-State Grid Energy Storage Clinical & Physics Trial")[0], "SCIENCE & HEALTH")

    def test_key_figures_and_structured_stats(self) -> None:
        text = "Pricing stays at $4/$20 per million with 1M-token context, 372 tok/s output speed, and 68% inference savings."
        figs = extract_key_figures(text)
        self.assertIn("$4/$20 per million", figs)
        self.assertIn("1M-token", figs)
        self.assertNotIn("$4", figs)

        stats = extract_structured_stats(text, limit=3)
        self.assertGreaterEqual(len(stats), 2)
        self.assertTrue(all("value" in s and "label" in s and s["label"] for s in stats))

    def test_pull_quote_and_paragraph_chunking(self) -> None:
        pq = extract_pull_quote(
            "Short summary.",
            "Teams should audit multi-model fallback budgets this quarter.",
            "Architecture discipline matters: routing layers unlock gross margin without locking teams into one vendor.",
        )
        self.assertIn("routing layers", pq)

        dense = " ".join(
            [
                "First sentence introduces the architectural shift across distributed inference clusters today.",
                "Second sentence explains how sparse mixture-of-experts models achieve sub-200ms latency on single GPUs.",
                "Third sentence details quantized FP8 serving benchmarks across three independent enterprise evaluations.",
                "Fourth sentence highlights compliance benefits for regulated healthcare and financial organizations.",
                "Fifth sentence concludes that evaluation discipline now outweighs raw parameter count in production.",
            ]
        )
        chunks = chunk_paragraphs(dense, max_words=35)
        self.assertGreaterEqual(len(chunks), 2)

    def test_anti_repetition_guardrails(self) -> None:
        # Numeric-root stat deduplication
        raw_stats = [
            {"value": "$0.105 / $0.30", "label": "PRICING PER 1M TOKENS"},
            {"value": "$0.105/M", "label": "INPUT COST"},
            {"value": "68%", "label": "INFERENCE COST REDUCTION"},
            {"value": "372 tok/s", "label": "OUTPUT SPEED"},
            {"value": "1M tokens", "label": "CONTEXT WINDOW"},
        ]
        deduped = dedupe_stats(raw_stats, limit=3)
        self.assertEqual(len(deduped), 3)
        self.assertEqual([s["value"] for s in deduped], ["$0.105 / $0.30", "68%", "372 tok/s"])

        # Pull quote redundancy filter drops verbatim/near-verbatim echoes of TL;DR or Why It Matters
        tldr = "Sparse MoE inference cuts production serving costs by 68% across enterprise clusters."
        why = "Routing layers now separate gross margin leaders from single-vendor wrappers."
        echo_quote = "Sparse MoE inference cuts production serving costs by 68% across enterprise clusters today."
        self.assertEqual(filter_redundant_pull_quote(echo_quote, tldr, why), "")
        distinct_quote = "Evaluation discipline—not raw parameter count—determines production reliability."
        self.assertEqual(filter_redundant_pull_quote(distinct_quote, tldr, why), distinct_quote)

        # TL;DR echo trimming drops link-free recap first sentence while preserving sentences with links
        details_echo = (
            "Sparse MoE inference cuts production serving costs by 68% across enterprise clusters. "
            "Benchmarks across FP8 kernels also show sub-200ms p95 latency on single-node H100 hosts."
        )
        trimmed = trim_tldr_echo(details_echo, tldr)
        self.assertNotIn("68%", trimmed)
        self.assertIn("sub-200ms p95 latency", trimmed)

        details_with_link = (
            "Sparse MoE inference cuts production serving costs by 68% per [Open Weights Lab](https://example.org/paper). "
            "Benchmarks show sub-200ms latency."
        )
        kept = trim_tldr_echo(details_with_link, tldr)
        self.assertIn("https://example.org/paper", kept)

    def test_profile_roundtrip_and_catchup_window(self) -> None:
        import datetime as dt

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "profile.json"
            write_profile_template(
                p,
                overrides={
                    "publication": "THE CUSTOM DISPATCH",
                    "theme": "brief",
                    "reader_lens": "Staff Engineer Lens",
                },
            )
            loaded = load_profile(str(p))
            self.assertEqual(loaded["publication"], "THE CUSTOM DISPATCH")
            self.assertEqual(loaded["theme"], "brief")
            self.assertEqual(loaded["reader_lens"], "Staff Engineer Lens")
            self.assertEqual(loaded["last_seen_at"], "")

        now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
        # First run defaults to 48h / newer_than:2d
        w_first = compute_catchup_window({"gmail_query": "label:Newsletters"}, now=now)
        self.assertTrue(w_first["is_first_run"])
        self.assertEqual(w_first["since_hours"], 48)
        self.assertEqual(w_first["days"], 2)
        self.assertEqual(w_first["gmail_query"], "newer_than:2d label:Newsletters")
        self.assertEqual(w_first["issue_style"], "first-issue")
        self.assertEqual(w_first["window_label"], "last 2 days")

        # 4-day gap replaces stale newer_than:1d cleanly
        four_days_ago = (now - dt.timedelta(days=4)).isoformat().replace("+00:00", "Z")
        w_gap = compute_catchup_window(
            {"gmail_query": "newer_than:1d label:Newsletters -category:promotions"},
            memory_last_seen=four_days_ago,
            now=now,
        )
        self.assertFalse(w_gap["is_first_run"])
        self.assertEqual(w_gap["days"], 4)
        self.assertEqual(w_gap["since_hours"], 96)
        self.assertIn("newer_than:4d", w_gap["gmail_query"])
        self.assertNotIn("newer_than:1d", w_gap["gmail_query"])

        # Longer gaps change the kind of issue, and the label never hides time that was skipped
        for away, style, days, label in (
            (0.2, "catch-up", 1, "last 24 hours"),
            (14, "catch-up", 14, "since last check-in (14 days)"),
            (15, "what-still-matters", 15, "since last check-in (15 days)"),
            (60, "what-still-matters", 60, "since last check-in (60 days)"),
            (61, "where-things-stand", 7, "last 7 days, after 61 days away"),
        ):
            with self.subTest(days_away=away):
                last = (now - dt.timedelta(days=away)).isoformat().replace("+00:00", "Z")
                w = compute_catchup_window({"gmail_query": "label:Newsletters"}, memory_last_seen=last, now=now)
                self.assertEqual((w["issue_style"], w["days"], w["window_label"]), (style, days, label))
                self.assertEqual(w["since_hours"], days * 24)
                self.assertEqual(w["gmail_query"], f"newer_than:{days}d label:Newsletters")

        # Explicit after: filter is preserved
        w_after = compute_catchup_window({"gmail_query": "after:2026/12/01 label:Newsletters"}, memory_last_seen=four_days_ago, now=now)
        self.assertEqual(w_after["gmail_query"], "after:2026/12/01 label:Newsletters")

    def _cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "cli.py"), *args], capture_output=True, text=True, check=check
        )

    def test_init_profile_changes_only_what_you_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td) / "profile.json"
            self._cli("init-profile", "-o", str(prof), "--gmail-query", "from:a@example.com", "--rss-feed", "https://example.com/feed")
            self._cli("init-profile", "-o", str(prof), "--lens", "Investor Lens")
            saved = json.loads(prof.read_text(encoding="utf-8"))
            self.assertEqual(saved["reader_lens"], "Investor Lens")
            self.assertEqual(saved["gmail_query"], "from:a@example.com")
            self.assertEqual(saved["rss_feeds"], ["https://example.com/feed"])

            prof.write_text("{broken", encoding="utf-8")
            failed = self._cli("init-profile", "-o", str(prof), "--lens", "X", check=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertNotIn("Traceback", failed.stderr)
            self.assertEqual(prof.read_text(encoding="utf-8"), "{broken")

    def test_email_issue_leaves_out_stories_already_read(self) -> None:
        def digest(*stories: tuple[str, str]) -> str:
            return "\n\n".join(
                f"## {i}. {title}\n\n**What's the TL;DR**\nSomething happened [1]({links.split('](')[1].split(')')[0]}).\n\n**Why It Matters**\nIt matters."
                f"\n\n**Sources**\n{links}"
                for i, (title, links) in enumerate(stories, start=1)
            )

        old = ("Old story here", "- [A](https://example.com/a?utm_source=x) — Reporting")
        updated = ("Old story moves on", "- [A](https://example.com/a) — Reporting\n- [B](https://example.org/b) — Primary")
        homepage = ("Homepage only story", "- [Home](https://example.net/) — Analysis")
        with tempfile.TemporaryDirectory() as td:
            mem, md, issue = str(Path(td) / "memory.db"), Path(td) / "digest.md", Path(td) / "issue.json"
            ingest = ("ingest", "--from", "markdown", str(md), "--memory", mem, "--since-last-seen", "-o", str(issue))
            md.write_text(digest(old, homepage), encoding="utf-8")
            self._cli(*ingest)
            self._cli("mark-seen", str(issue), "--memory", mem)

            md.write_text(digest(old, updated, homepage), encoding="utf-8")
            run = self._cli(*ingest)
            self.assertIn("Old story here", run.stderr)
            edition = json.loads(issue.read_text(encoding="utf-8"))["editions"][0]
            self.assertEqual([(s["number"], s["headline"]) for s in edition["stories"]], [("1", updated[0]), ("2", homepage[0])])
            for story in edition["stories"]:
                self.assertIn(f'data-cite-ref="1:{story["number"]}:1"', story["tldr_html"])
            self.assertEqual({s["story_number"] for s in edition["sources"]}, {"1", "2"})
            self.assertEqual((edition["story_count"], edition["source_count"]), (2, 3))

            # Nothing new: a calm message, success, and no issue file
            issue.unlink()
            md.write_text(digest(old), encoding="utf-8")
            quiet = self._cli(*ingest)
            self.assertIn("Little has changed", quiet.stderr)
            self.assertFalse(issue.exists())

    def test_plugin_issue_gets_the_same_finish_and_checks_as_the_server(self) -> None:
        redirect = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc"
        summary = " ".join(["word"] * 40)
        md_text = (
            f"## 1. A story\n\n**What's the TL;DR**\n{summary}.\n\n**Why It Matters**\nIt matters.\n\n"
            f"**Sources**\n- [A](https://example.com/a) — Reporting\n- [Search]({redirect}) — Reporting"
        )
        with tempfile.TemporaryDirectory() as td:
            md, skipped, issue, page = (Path(td) / n for n in ("digest.md", "skipped.json", "issue.json", "page.html"))
            md.write_text(md_text, encoding="utf-8")
            skipped.write_text(json.dumps([{"title": "Big <b>sale</b>", "reason": "promotion"}]), encoding="utf-8")
            base = ("build", "--from", "markdown", str(md), "--memory", str(Path(td) / "memory.db"), "-o", str(page))
            run = self._cli(*base, "--save-json", str(issue), "--since", "2026-12-20T18:00:00Z", "--skipped", str(skipped))
            edition = json.loads(issue.read_text(encoding="utf-8"))["editions"][0]
            self.assertEqual(edition["since"], "2026-12-20T18:00:00Z")
            self.assertEqual(edition["skipped"], [{"title": "Big sale", "reason": "promotion"}])
            self.assertIn("Check: ", run.stderr)
            self.assertIn("long summary", run.stderr)
            self.assertNotIn("grounding-api-redirect", page.read_text(encoding="utf-8"))
            self.assertNotIn("localStorage", page.read_text(encoding="utf-8"))

            skipped.write_text(json.dumps([{"title": "Sale", "reason": "other"}]), encoding="utf-8")
            for bad in (("--since", "last Tuesday"), ("--skipped", str(skipped)), ("--skipped", str(Path(td) / "none.json"))):
                with self.subTest(bad=bad):
                    failed = self._cli(*base, *bad, check=False)
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertNotIn("Traceback", failed.stderr)

    def test_local_memory_saved_recall_arcs_and_cli(self) -> None:
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        bundle = ingest_markdown(md, issue_number=7, timestamp_iso="2026-12-22T10:00:00Z")
        with tempfile.TemporaryDirectory() as td:
            mem_path = Path(td) / "memory.json"
            prof_path = Path(td) / "profile.json"
            write_profile_template(prof_path, overrides={"theme": "editorial", "reader_lens": "Product Leader Lens"})

            # mark_edition_seen hashes URLs and syncs Story Arc from Story 1
            res = mark_edition_seen(bundle, memory_path=mem_path, timestamp_iso="2026-12-22T10:00:00Z")
            self.assertGreaterEqual(res["urls_added"], 3)
            self.assertEqual(res["arcs_updated"], ["open-weight-inference-economics"])

            # Idempotent re-mark adds 0 duplicate URLs and keeps 1 milestone
            res2 = mark_edition_seen(bundle, memory_path=mem_path, timestamp_iso="2026-12-22T11:00:00Z")
            self.assertEqual(res2["urls_added"], 0)
            arcs = list_story_arcs(status="active", memory_path=mem_path)
            self.assertEqual(len(arcs), 1)
            self.assertEqual(len(arcs[0]["milestones"]), 1)

            # URL deduplication strips tracking params before matching
            split = filter_unseen_urls(
                [
                    "https://example.org/openbench-2026?utm_source=newsletter",
                    "https://example.org/brand-new-paper",
                ],
                memory_path=mem_path,
            )
            self.assertEqual(len(split["seen"]), 1)
            self.assertEqual(split["unseen"], ["https://example.org/brand-new-paper"])

            # Save dispatch strips HTML and drops unsafe javascript: URLs
            story = dict(bundle["editions"][0]["stories"][0])
            story["tldr_html"] = "<p>Hybrid MoE pricing hit $0.15/$0.45 per million.</p>"
            story["links"] = list(story["links"]) + [
                {"index": 9, "label": "Evil", "url": "javascript:alert(1)", "domain": "evil.test"}
            ]
            saved = save_dispatch(story, issue_date="2026-12-22", tags=["pricing"], memory_path=mem_path)
            self.assertNotIn("<p>", saved["tldr"])
            self.assertTrue(all(lk["url"].startswith("https://") for lk in saved["sources"]))

            # Recall ranks matches across saved dispatches & arcs
            hits = recall_memory("open-weight pricing", memory_path=mem_path)
            self.assertEqual(len(hits["saved_dispatches"]), 1)
            self.assertEqual(len(hits["story_arcs"]), 1)

            # Manual upsert_story_arc appends second milestone cleanly
            upsert_story_arc(
                "Open-Weight Inference Economics",
                milestone_headline="FP8 kernels cut TTFT under 150ms",
                delta="Follow-up benchmark lowered latency another 17%.",
                sources=[{"url": "https://example.org/fp8-update", "label": "FP8 Update"}],
                date_iso="2026-12-23",
                memory_path=mem_path,
            )
            arcs_after = list_story_arcs(status="active", memory_path=mem_path)
            self.assertEqual(len(arcs_after[0]["milestones"]), 2)

            # Verify CLI subprocess round-trip (catchup-window, mark-seen, save, recall, arcs, memory-clear)
            issue_file = Path(td) / "issue.json"
            issue_file.write_text(json.dumps(bundle), encoding="utf-8")
            cli = [sys.executable, str(SCRIPTS_DIR / "cli.py")]

            cw = subprocess.run(
                cli + ["catchup-window", "--profile", str(prof_path), "--memory", str(mem_path), "--json"],
                capture_output=True, text=True, check=True,
            )
            cw_data = json.loads(cw.stdout)
            self.assertIn("Open-Weight Inference Economics", cw_data["active_arcs"])
            self.assertEqual(cw_data["reader_lens"], "Product Leader Lens")
            self.assertEqual(cw_data["theme"], "editorial")
            self.assertTrue(cw_data["publication"])

            subprocess.run(
                cli + ["mark-seen", str(issue_file), "--profile", str(prof_path), "--memory", str(mem_path)],
                capture_output=True, text=True, check=True,
            )
            subprocess.run(
                cli + ["save", str(issue_file), "--story", "2", "--tag", "capex", "--memory", str(mem_path)],
                capture_output=True, text=True, check=True,
            )
            rec = subprocess.run(
                cli + ["recall", "capex", "--memory", str(mem_path), "--json"],
                capture_output=True, text=True, check=True,
            )
            self.assertEqual(len(json.loads(rec.stdout)["saved_dispatches"]), 1)

            arcs_cli = subprocess.run(
                cli + ["arcs", "list", "--memory", str(mem_path), "--json"],
                capture_output=True, text=True, check=True,
            )
            self.assertEqual(len(json.loads(arcs_cli.stdout)["story_arcs"]), 1)

            subprocess.run(
                cli + ["arcs", "add", "--title", "Grid Storage", "--headline", "Pilot complete", "--url", "https://example.edu/grid", "--memory", str(mem_path)],
                capture_output=True, text=True, check=True,
            )
            subprocess.run(
                cli + ["memory-clear", "--memory", str(mem_path)],
                capture_output=True, text=True, check=True,
            )
            self.assertFalse(mem_path.exists())
            self.assertFalse(clear_memory(mem_path))

    def test_v2_memory_migration_dedupe_stitching_and_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            legacy_json = tmp_path / "memory.json"
            db_path = tmp_path / "memory.db"

            # 1. Seed a v1.9 legacy memory.json and verify lossless auto-migration to memory.db
            legacy_payload = {
                "schema_version": "1.0",
                "last_seen_at": "2026-10-01T12:00:00Z",
                "seen_urls": [
                    {
                        "url_hash": "hash-legacy-1",
                        "url": "https://example.org/legacy/grid-battery",
                        "domain": "example.org",
                        "headline": "Utility unveils solid-state grid battery pilot in Texas",
                        "seen_at": "2026-10-01T11:30:00Z",
                    }
                ],
                "saved_dispatches": [
                    {
                        "id": "disp-legacy-1",
                        "headline": "Grid Battery Economics Beat Peaker Plants",
                        "tldr": "Four-hour LFP packs fell below gas peaker buildout cost.",
                        "rubric": "Energy",
                        "saved_at": "2026-10-01T12:00:00Z",
                        "tags": ["storage", "capex"],
                        "sources": [{"label": "Example Org", "url": "https://example.org/legacy/grid-battery"}],
                    }
                ],
                "story_arcs": [
                    {
                        "arc_id": "grid-battery-pilot",
                        "title": "Grid Battery Pilot",
                        "status": "active",
                        "rubric": "Energy",
                        "updated_at": "2026-10-01T12:00:00Z",
                        "milestones": [
                            {
                                "date": "2026-10-01",
                                "headline": "Utility launches 400 MWh solid-state pilot",
                                "delta": "Initial 400 MWh deployment announced in ERCOT.",
                                "sources": [{"label": "Example Org", "url": "https://example.org/legacy/grid-battery"}],
                            }
                        ],
                    }
                ],
            }
            legacy_json.write_text(json.dumps(legacy_payload), encoding="utf-8")

            migrated_arcs = list_story_arcs(memory_path=legacy_json)
            self.assertTrue(db_path.exists())
            self.assertEqual(len(migrated_arcs), 1)
            self.assertEqual(migrated_arcs[0]["arc_id"], "grid-battery-pilot")
            legacy_json.unlink()

            migrated_recall = recall_memory("peaker", memory_path=db_path)
            self.assertEqual(len(migrated_recall["saved_dispatches"]), 1)
            self.assertEqual(migrated_recall["last_seen_at"], "2026-10-01T12:00:00Z")

            # 2. Syndicated 48h near-duplicate headline check across different domains
            dup = is_seen_or_duplicate(
                "https://syndicate.example.com/wire/grid-battery-tx",
                "Utility unveils solid-state grid battery pilot in Texas",
                as_of_iso="2026-10-02T10:00:00Z",
                memory_path=db_path,
            )
            self.assertTrue(dup["seen"])
            self.assertEqual(dup["reason"], "syndicated_title")

            fresh = is_seen_or_duplicate(
                "https://example.edu/unrelated-observatory",
                "New radio telescope array begins mapping deep space",
                as_of_iso="2026-10-02T10:00:00Z",
                memory_path=db_path,
            )
            self.assertFalse(fresh["seen"])

            # 3. 2-hit auto-promotion for emerging topics (and non-promotion of unrelated one-off)
            hit1 = record_memory_event(
                {
                    "headline": "OpenCore Labs cuts connector surcharge to 0%",
                    "delta": "First fee reduction for managed data connectors.",
                    "rubric": "Infrastructure",
                    "entities": ["OpenCore Labs", "connector surcharge"],
                    "sources": [{"label": "Example", "url": "https://example.com/opencore-1"}],
                    "kind": "origin",
                },
                date_iso="2026-10-05T09:00:00Z",
                memory_path=db_path,
            )
            self.assertTrue(hit1["accepted"])
            self.assertFalse(hit1["promoted"])

            unrelated = record_memory_event(
                {
                    "headline": "Indie studio ships pixel-art gardening sim",
                    "delta": "Solo developer releases cozy farming game.",
                    "rubric": "Culture",
                    "entities": ["Moss Garden"],
                    "sources": [{"label": "Example", "url": "https://example.com/moss-garden"}],
                    "kind": "origin",
                },
                date_iso="2026-10-06T09:00:00Z",
                memory_path=db_path,
            )
            self.assertTrue(unrelated["accepted"])
            self.assertFalse(unrelated["promoted"])

            hit2 = record_memory_event(
                {
                    "headline": "OpenCore Labs waives connector surcharge through Q4",
                    "delta": "Update extends 0% surcharge across enterprise tiers.",
                    "rubric": "Infrastructure",
                    "entities": ["OpenCore Labs", "connector surcharge"],
                    "sources": [{"label": "Example", "url": "https://example.com/opencore-2"}],
                    "kind": "reversal",
                    "stances": [{"source": "OpenCore Labs", "stance": "waived"}],
                },
                date_iso="2026-10-12T09:00:00Z",
                memory_path=db_path,
            )
            self.assertTrue(hit2["accepted"])
            self.assertTrue(hit2["promoted"])
            promoted_arc_id = hit2["arc_id"]
            self.assertIsNotNone(promoted_arc_id)

            # 4. CLI round-trip: arcs alias, arcs match, memory-context, recall --as-of/--mode, memory-export
            cli = [sys.executable, str(SCRIPTS_DIR / "cli.py")]

            alias_res = subprocess.run(
                cli + ["arcs", "alias", "--arc-id", promoted_arc_id, "--alias", "connector fees", "--alias", "OpenCore pricing", "--memory", str(db_path), "--json"],
                capture_output=True, text=True, check=True,
            )
            self.assertTrue(json.loads(alias_res.stdout)["updated"])

            match_res = subprocess.run(
                cli + [
                    "arcs", "match",
                    "--headline", "OpenCore pricing backlash after connector fees change",
                    "--entity", "OpenCore Labs",
                    "--memory", str(db_path), "--json",
                ],
                capture_output=True, text=True, check=True,
            )
            match_data = json.loads(match_res.stdout)
            self.assertEqual(match_data["arc_id"], promoted_arc_id)

            for depth in ("brief", "editorial", "go-deeper"):
                ctx_res = subprocess.run(
                    cli + [
                        "memory-context",
                        "--depth", depth,
                        "--arc", promoted_arc_id,
                        "--headline", "OpenCore Labs connector surcharge",
                        "--memory", str(db_path), "--json",
                    ],
                    capture_output=True, text=True, check=True,
                )
                ctx_data = json.loads(ctx_res.stdout)
                self.assertIn(depth if depth != "go-deeper" else "go_deeper", json.dumps(ctx_data))

            as_of_res = subprocess.run(
                cli + [
                    "recall", "OpenCore surcharge",
                    "--as-of", "2026-10-08",
                    "--mode", "as_of",
                    "--memory", str(db_path), "--json",
                ],
                capture_output=True, text=True, check=True,
            )
            as_of_data = json.loads(as_of_res.stdout)
            self.assertEqual(as_of_data["as_of_date"], "2026-10-08")
            self.assertTrue(as_of_data["hits"])

            rev_res = subprocess.run(
                cli + [
                    "recall", "OpenCore surcharge",
                    "--mode", "reversal",
                    "--memory", str(db_path), "--json",
                ],
                capture_output=True, text=True, check=True,
            )
            rev_data = json.loads(rev_res.stdout)
            self.assertTrue(any(h.get("kind") == "reversal" for h in rev_data.get("hits", [])))

            exp_res = subprocess.run(
                cli + ["memory-export", "--memory", str(db_path)],
                capture_output=True, text=True, check=True,
            )
            exp_data = json.loads(exp_res.stdout)
            self.assertEqual(exp_data["schema_version"], "2.0")
            self.assertGreaterEqual(len(exp_data["story_arcs"]), 2)



class TestIngestionAndRendering(unittest.TestCase):
    def test_reading_column_does_not_use_tailwind_container(self) -> None:
        """Tailwind's own .container loads after the theme and stretches the text."""
        theme = REPO_ROOT / "skills" / "broadsheet" / "assets" / "themes" / "editorial"
        template = (theme / "template.html").read_text(encoding="utf-8")
        styles = (theme / "styles.css").read_text(encoding="utf-8")
        self.assertIn('<main class="reading-column">', template)
        self.assertRegex(styles, r"\.reading-column \{\s*max-width: 680px;")
        self.assertNotRegex(template, r'class="[^"]*\bcontainer\b')
        self.assertNotRegex(styles, r"\.container\b")

    def _assert_valid_html_and_js(self, html_text: str, *, target: str = "antigravity") -> None:
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertIn("</html>", html_text)
        self.assertIn("https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js", html_text)
        self.assertNotIn("google.com/url?", html_text)
        self.assertNotIn("utm_source=", html_text)
        self.assertNotIn(":root", html_text)
        if target == "antigravity":
            self.assertNotIn('data-broadsheet-target="browser"', html_text)
        else:
            self.assertIn('data-broadsheet-target="browser"', html_text)
            self.assertIn("prefers-color-scheme: dark", html_text)
            self.assertIn("html.dark", html_text)

        scripts = re.findall(r"<script>\s*(.*?)\s*</script>", html_text, re.S)
        self.assertTrue(scripts, "Expected inline <script> block in rendered HTML")
        for idx, js_body in enumerate(scripts):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tmp:
                tmp.write(js_body)
                tmp_path = tmp.name
            try:
                res = subprocess.run(["node", "--check", tmp_path], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"JS syntax error in script #{idx}: {res.stderr}")
            finally:
                os.unlink(tmp_path)

    def test_markdown_ingest_and_all_themes(self) -> None:
        md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        bundle = ingest_markdown(md, issue_number=7, timestamp_iso="2026-12-22")
        self.assertEqual(validate_bundle(bundle), [])
        ed = bundle["editions"][0]
        self.assertEqual(ed["story_count"], 3)
        self.assertTrue(ed["intro_html"])
        self.assertNotIn("Editor's Note", ed["intro_html"])
        self.assertTrue(ed["housekeeping_html"])
        self.assertNotIn("Housekeeping note:", ed["housekeeping_html"])

        st0 = ed["stories"][0]
        self.assertEqual(st0["rubric"], "ENGINEERING & CRAFT")
        self.assertEqual(st0["arc"], "Open-Weight Inference Economics")
        self.assertEqual(st0["stats"][0], {"value": "$0.15 / $0.45", "label": "HYBRID MOE PER 1M TOKENS"})
        self.assertEqual(
            st0["pull_quote"],
            "Evaluation discipline—not raw parameter count—has become the deciding factor in production reliability.",
        )
        self.assertIn("data-cite-ref", st0["details_html"])
        self.assertEqual(st0["links"][0]["index"], 1)
        self.assertEqual(st0["links"][0]["role"], "Paper")
        self.assertEqual(st0["links"][1]["role"], "Analysis")
        self.assertEqual(ed["stories"][2]["links"][0]["role"], "Primary")

        self.assertEqual(len(ed["in_brief"]), 1)
        self.assertIn("Point-tool consolidation continues", ed["in_brief"][0]["text_html"])

        themes = list_themes()
        theme_ids = {t["id"] for t in themes}
        self.assertEqual(theme_ids, {"brief", "editorial", "in-depth"})
        with self.assertRaises((FileNotFoundError, ValueError)):
            render_bundle(bundle, theme_name="technical", target="antigravity")

        for tid in sorted(theme_ids):
            rendered_agy = render_bundle(bundle, theme_name=tid, target="antigravity")
            self._assert_valid_html_and_js(rendered_agy, target="antigravity")
            self.assertIn("Open-Weight Inference Models", rendered_agy)

            rendered_browser = render_bundle(bundle, theme_name=tid, target="browser")
            self._assert_valid_html_and_js(rendered_browser, target="browser")

            self.assertIn("Keep reading", rendered_agy)
            self.assertIn("Go deeper", rendered_agy)
            self.assertIn("Show less", rendered_agy)
            self.assertIn('id="aaToggleBtn"', rendered_agy)
            self.assertIn('id="inBriefHost"', rendered_agy)
            self.assertNotIn("The Brief — What", rendered_agy)
            self.assertNotIn("Layer 1", rendered_agy)
            expected_depth = 1 if tid == "in-depth" else 0
            self.assertIn(f'"initial_depth":{expected_depth}', rendered_agy)

    def test_in_brief_rail_ingests_sanitizes_and_renders(self) -> None:
        from core.sanitize import sanitize_bundle_for_render
        from render.engine import scan_external_resource_urls

        md_brief_first = (
            "## 1. Main Story\n\n"
            "**Beat**: TECHNOLOGY & AI\n\n"
            "**What's the TL;DR**\n"
            "Main event summary.\n\n"
            "**Sources**\n"
            "1. [Main Source](https://example.org/main) — Primary\n\n"
            "**In Brief**\n"
            "- **Side note one:** Quick update ([Side Wire](https://example.org/side-1)).\n"
            "- Side note two with <script>alert(1)</script> and [Bad](javascript:alert(2)).\n\n"
            "**Housekeeping**\n"
            "Merged 2 repeat threads.\n"
        )
        bundle = ingest_markdown(md_brief_first, timestamp_iso="2026-12-23T08:00:00Z")
        self.assertEqual(validate_bundle(bundle), [])
        ed = bundle["editions"][0]
        self.assertEqual(len(ed["in_brief"]), 2)
        self.assertIn("Merged 2 repeat threads.", ed["housekeeping_html"])
        self.assertNotIn("In Brief", ed["housekeeping_html"])
        self.assertEqual(ed["in_brief"][0]["links"][0]["url"], "https://example.org/side-1")

        # Reverse order: Housekeeping before In Brief
        md_hk_first = (
            "## 1. Main Story\n\n"
            "**What's the TL;DR**\n"
            "Main event summary.\n\n"
            "**Housekeeping**\n"
            "Merged 3 repeat threads.\n\n"
            "## In Brief\n"
            "- **Trailing note:** Still parsed cleanly ([Tail Wire](https://example.org/tail)).\n"
        )
        bundle_rev = ingest_markdown(md_hk_first, timestamp_iso="2026-12-23T08:00:00Z")
        ed_rev = bundle_rev["editions"][0]
        self.assertEqual(len(ed_rev["in_brief"]), 1)
        self.assertIn("Trailing note", ed_rev["in_brief"][0]["text_html"])
        self.assertIn("Merged 3 repeat threads.", ed_rev["housekeeping_html"])
        self.assertNotIn("Trailing note", ed_rev["housekeeping_html"])

        # Sanitization drops script tags and javascript: href attributes in in_brief
        ed["in_brief"][1]["text_html"] += '<script>evil()</script><a href="javascript:bad()">x</a>'
        cleaned = sanitize_bundle_for_render(bundle)
        safe_item = cleaned["editions"][0]["in_brief"][1]["text_html"]
        self.assertNotIn("<script", safe_item)
        self.assertNotIn("evil()", safe_item)
        self.assertNotIn('href="javascript:', safe_item)

        # Render offline and verify zero external URLs and no text_md leak
        offline_html = render_bundle(bundle, theme_name="editorial", target="browser", offline=True)
        self.assertEqual(scan_external_resource_urls(offline_html), [])
        self.assertIn("Side note one:", offline_html)
        self.assertNotIn('"text_md"', offline_html)

    def test_structured_markdown_respects_omitted_optional_blocks(self) -> None:
        md = (
            "> **Editor's Note:** Two shifts tested whether optional boxes are earned.\n\n"
            "## 1. Consortium Drops Mandatory Signing Rule\n\n"
            "**Beat**: POLICY & WORLD\n\n"
            "**What's the TL;DR**\n"
            "The consortium dropped mandatory signing after pushback from 40 maintainers.\n\n"
            "**Why It Matters**\n"
            "Self-hosted teams avoid gatekeepers and keep shipping standard manifests.\n\n"
            "**Pull Quote**\n"
            "\"Mandatory signing would have turned an open protocol into an app store overnight.\" — Tomas Lindqvist\n\n"
            "**More Details**\n"
            "Members moved to voluntary signed manifests without an enforcement date.\n\n"
            "**Sources**\n"
            "1. [Consortium Notice](https://example.org/consortium/signing-update) — Primary\n\n"
            "## 2. Kestrel Cuts Batch Cost by 55%\n\n"
            "**Beat**: ENGINEERING & CRAFT\n\n"
            "**By the Numbers**\n"
            "- `55%` — Lower batch inference cost\n"
            "- `$0.18 / $0.54` — Input and output per 1M tokens\n\n"
            "**What's the TL;DR**\n"
            "Kestrel AI launched Kestrel-32B-Fast, cutting batch inference prices by 55%.\n\n"
            "**Why It Matters**\n"
            "Extraction pipelines can shift overnight jobs off larger frontier endpoints.\n\n"
            "**More Details**\n"
            "Lab tests show \"consistent accuracy matters far more than headline speed in daily production work.\" "
            "Multi-step coding still trails larger systems by 14 points.\n\n"
            "**Sources**\n"
            "1. [Kestrel Lab](https://example.org/kestrel/32b-fast) — Primary\n"
        )
        bundle = ingest_markdown(md, timestamp_iso="2026-12-23T08:00:00Z")
        self.assertEqual(validate_bundle(bundle), [])
        st1, st2 = bundle["editions"][0]["stories"]

        # Story 1 omitted By the Numbers -> must stay empty even though TL;DR mentions "40"
        self.assertEqual(st1["stats"], [])
        self.assertEqual(st1["key_figures"], [])
        self.assertIn("Mandatory signing", st1["pull_quote"])

        # Story 2 omitted Pull Quote -> must stay empty even though body contains a quoted sentence
        self.assertEqual(len(st2["stats"]), 2)
        self.assertEqual(st2["pull_quote"], "")

        rendered = render_bundle(bundle, theme_name="editorial", target="browser", offline=False)
        self._assert_valid_html_and_js(rendered, target="browser")
        self.assertIn("Consortium Drops Mandatory Signing Rule", rendered)
        self.assertIn("Kestrel Cuts Batch Cost by 55%", rendered)
        offline_html = render_bundle(bundle, theme_name="editorial", target="browser", offline=True)
        from render.engine import scan_external_resource_urls
        self.assertEqual(scan_external_resource_urls(offline_html), [])

    def test_go_deeper_layer_ingests_and_sanitizes(self) -> None:
        from core.sanitize import sanitize_bundle_for_render
        from render.engine import scan_external_resource_urls

        md = (
            "## 1. Layered Story Test\n\n"
            "**Beat**: Markets & Finance\n\n"
            "**What's the TL;DR**\n"
            "Meridian shifted $1.1B from buybacks into two U.S. factories.\n\n"
            "**Why It Matters**\n"
            "Holders wait 18 months for payback.\n\n"
            "**Keep Reading Hint**: Order growth & payback lag\n\n"
            "**More Details**\n"
            "Orders rose 22% from North American warehouses.\n\n"
            "**Go Deeper Hint**: Customer mix & debt cushion\n\n"
            "**Go Deeper**\n"
            "What the deeper check adds: the call revealed 42% of backlog sits with two auto customers.\n\n"
            "Credit notes from [Crest Credit](https://example.org/crest/note) show net debt at 1.2x EBITDA.\n\n"
            "**Sources**\n"
            "1. [Meridian Release — Q3 Earnings](https://example.org/meridian/release) — Primary\n"
            "2. [Q3 Call Transcript — Full Text](https://example.org/meridian/call) — Primary (Go Deeper)\n\n"
            "## 2. Auto-Derived Hint Story\n\n"
            "**Beat**: Technology & AI\n\n"
            "**What's the TL;DR**\n"
            "Kestrel cut hosted batch prices by 55%.\n\n"
            "**More Details**\n"
            "**Price a real batch.** Monthly invoice jobs drop to $288.\n\n"
            "**Open is not light.** Full serving needs an 80GB GPU.\n\n"
            "**Sources**\n"
            "1. [Kestrel Lab — Release Notes](https://example.org/kestrel/release) — Primary\n"
        )
        bundle = ingest_markdown(md, timestamp_iso="2026-12-23T08:00:00Z")
        self.assertEqual(validate_bundle(bundle), [])
        st, st_auto = bundle["editions"][0]["stories"]

        self.assertIn("42% of backlog", st["deeper_md"])
        self.assertNotIn("What the deeper check adds", st["deeper_md"])
        self.assertTrue(st["deeper_md"].startswith("The call revealed"))
        self.assertEqual(st["keep_reading_hint"], "Order growth & payback lag")
        self.assertEqual(st["go_deeper_hint"], "Customer mix & debt cushion")
        self.assertIn("data-cite-ref", st["deeper_html"])

        by_url = {lk["url"]: lk for lk in st["links"]}
        self.assertEqual(by_url["https://example.org/meridian/release"]["short_name"], "Meridian Release")
        self.assertFalse(by_url["https://example.org/meridian/release"]["is_deeper"])
        self.assertTrue(by_url["https://example.org/meridian/call"]["is_deeper"])
        self.assertEqual(by_url["https://example.org/meridian/call"]["role"], "Primary")
        self.assertTrue(by_url["https://example.org/crest/note"]["is_deeper"])

        self.assertEqual(st_auto["keep_reading_hint"], "Price a real batch · Open is not light")
        self.assertEqual(st_auto["go_deeper_hint"], "")
        self.assertEqual(st_auto["deeper_html"], "")

        # Confirm editorial theme renders cleanly across antigravity, browser, and offline targets
        agy_html = render_bundle(bundle, theme_name="editorial", target="antigravity")
        self._assert_valid_html_and_js(agy_html, target="antigravity")
        self.assertNotIn("Go deeper with live search", agy_html)
        self.assertIn("From the web", agy_html)
        self.assertIn("Order growth & payback lag", agy_html)

        browser_html = render_bundle(bundle, theme_name="editorial", target="browser", offline=False)
        self._assert_valid_html_and_js(browser_html, target="browser")
        offline_html = render_bundle(bundle, theme_name="editorial", target="browser", offline=True)
        self.assertEqual(scan_external_resource_urls(offline_html), [])

        # Confirm sanitize_bundle_for_render strips unsafe tags/links inside deeper_html, hints, and short_name
        st["deeper_html"] += '<script>alert(1)</script><a href="javascript:evil()">bad</a>'
        st["keep_reading_hint"] = '<b>Hint</b> <script>x</script>'
        st["go_deeper_hint"] = '<img src=x>Deeper'
        st["links"][0]["short_name"] = '<i>Pub</i>'
        cleaned = sanitize_bundle_for_render(bundle)
        cst = cleaned["editions"][0]["stories"][0]
        self.assertNotIn("<script", cst["deeper_html"])
        self.assertNotIn("javascript:", cst["deeper_html"])
        self.assertNotIn("<", cst["keep_reading_hint"])
        self.assertNotIn("<", cst["go_deeper_hint"])
        self.assertNotIn("<", cst["links"][0]["short_name"])

    def test_rss_ingest_and_render(self) -> None:
        feed_path = str(REPO_ROOT / "examples" / "sample-feed.xml")
        bundle = ingest_rss([feed_path], max_stories=5)
        self.assertEqual(validate_bundle(bundle), [])
        self.assertEqual(bundle["editions"][0]["story_count"], 2)
        rendered = render_bundle(bundle, theme_name="editorial")
        self._assert_valid_html_and_js(rendered)
        self.assertIn("Zero-Trust Provenance Standards", rendered)

    def test_rss_round_robin_balance_and_no_garbled_stats(self) -> None:
        feed_a = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>High-Frequency Microblog</title>
          <entry>
            <title>Microblog Release Note 1</title>
            <link href="https://micro.example.com/1"/>
            <updated>2026-12-22T12:00:00Z</updated>
            <summary>96% high latency 4.2 ms two peers benchmark snippet.</summary>
          </entry>
          <entry>
            <title>Microblog Release Note 2</title>
            <link href="https://micro.example.com/2"/>
            <updated>2026-12-22T11:00:00Z</updated>
            <summary>Cut memory overhead by 40% across 3 nodes.</summary>
          </entry>
          <entry>
            <title>Microblog Release Note 3</title>
            <link href="https://micro.example.com/3"/>
            <updated>2026-12-22T10:00:00Z</updated>
            <summary>Another quick release stub with $5M number.</summary>
          </entry>
        </feed>
        """
        feed_b = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <title>Deep Engineering Blog</title>
          <item>
            <title>Deep Post 1</title>
            <link>https://eng.example.org/deep-1</link>
            <pubDate>Mon, 21 Dec 2026 12:00:00 GMT</pubDate>
            <description>BGP RPKI propagation drops 98% invalid routes in 15 ms across 335 cities.</description>
          </item>
          <item>
            <title>Deep Post 2</title>
            <link>https://eng.example.org/deep-2</link>
            <pubDate>Sun, 20 Dec 2026 12:00:00 GMT</pubDate>
            <description>QUIC packet pacing reduces tail latency by 25% under congestion.</description>
          </item>
        </channel></rss>
        """
        with tempfile.TemporaryDirectory() as td:
            pa = Path(td) / "a.xml"
            pb = Path(td) / "b.xml"
            pa.write_text(feed_a, encoding="utf-8")
            pb.write_text(feed_b, encoding="utf-8")
            bundle = ingest_rss([str(pa), str(pb)], max_stories=4)

        self.assertEqual(validate_bundle(bundle), [])
        stories = bundle["editions"][0]["stories"]
        self.assertEqual(
            [s["headline"] for s in stories],
            [
                "Microblog Release Note 1",
                "Deep Post 1",
                "Microblog Release Note 2",
                "Deep Post 2",
            ],
        )
        for st in stories:
            self.assertEqual(st["stats"], [])
            self.assertEqual(st["key_figures"], [])
            self.assertEqual(st["pull_quote"], "")
            self.assertEqual(st["why_html"], "")

    # Dated years ago, so it is always outside the window whatever day the tests run
    OLD_FEED = (
        '<rss version="2.0"><channel><title>Old News</title><item><title>Old Story</title>'
        "<link>https://example.org/old</link><pubDate>Wed, 01 Jan 2020 00:00:00 GMT</pubDate>"
        "</item></channel></rss>"
    )

    def _build_rss(self, feed: Path, out: Path, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "cli.py"), "build", "--from", "rss", str(feed),
             "--target", "browser", "-o", str(out), *extra],
            capture_output=True, text=True,
        )

    def test_rss_empty_window_prints_plain_message(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            feed, out = Path(td) / "old.xml", Path(td) / "issue.html"
            feed.write_text(self.OLD_FEED, encoding="utf-8")
            res = self._build_rss(feed, out, "--since-hours", "1")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(
                res.stderr.strip(),
                "Little has changed: your feeds have no new stories from the last hour, "
                "so there is no new issue to read.",
            )
            self.assertEqual(res.stdout, "")
            self.assertFalse(out.exists())

            # A valid feed that lists nothing is quiet too
            feed.write_text('<rss version="2.0"><channel><title>Empty</title></channel></rss>', encoding="utf-8")
            with self.assertRaisesRegex(NothingNewError, "list no stories right now"):
                ingest_rss([str(feed)])

            # Asking for zero stories is a mistake, not a quiet period
            with self.assertRaisesRegex(ValueError, "max_stories"):
                ingest_rss([str(feed)], max_stories=0)

    def test_rss_failed_feed_is_not_reported_as_quiet(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "issue.html"
            broken, page = Path(td) / "broken.xml", Path(td) / "page.xml"
            broken.write_text("<rss><channel>", encoding="utf-8")
            page.write_text("<html><body><p>Not found</p></body></html>", encoding="utf-8")
            for feed in (Path(td) / "missing.xml", broken, page):
                with self.subTest(feed=feed.name):
                    res = self._build_rss(feed, out, "--since-hours", "1")
                    self.assertEqual(res.returncode, 1)
                    self.assertIn(f"Error: Could not read the feed '{feed}'", res.stderr)
                    self.assertNotIn("Traceback", res.stderr)
                    self.assertNotIn("Little has changed", res.stderr)
                    self.assertFalse(out.exists())

            # One quiet feed must not hide another feed's failure
            old = Path(td) / "old.xml"
            old.write_text(self.OLD_FEED, encoding="utf-8")
            with self.assertRaises(FeedError):
                ingest_rss([str(old), str(broken)], since_hours=1)

    def test_rss_1_0_items_beside_channel_are_found(self) -> None:
        items = parse_feed_xml(
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">'
            "<channel><title>RDF Feed</title></channel>"
            "<item><title>RDF Story</title><link>https://example.org/rdf</link></item></rdf:RDF>"
        )
        self.assertEqual([(i["title"], i["feed"]) for i in items], [("RDF Story", "RDF Feed")])

    def test_rss_excerpt_cap_handles_long_and_unbroken_entries(self) -> None:
        now_rfc = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))
        long_paras = " ".join(f"word{i}" for i in range(1, 2101))
        long_multi = "\n\n".join(
            " ".join(f"token{p}_{w}." for w in range(1, 51)) for p in range(1, 43)
        )
        feed_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'
            "<title>Long Feed</title>"
            f"<item><title>Multi Para</title><link>https://example.org/multi</link><pubDate>{now_rfc}</pubDate>"
            f"<description>{' '.join(f'sum{i}' for i in range(1, 81))}</description>"
            f"<content:encoded>{long_multi}</content:encoded></item>"
            f"<item><title>No Breaks</title><link>https://example.org/nobreaks</link><pubDate>{now_rfc}</pubDate>"
            f"<description></description>"
            f"<content:encoded>{long_paras}</content:encoded></item>"
            "</channel></rss>"
        )

        def _plain_words(h: str) -> int:
            txt = re.sub(r"<[^>]+>", " ", h or "")
            return len(txt.split())

        with tempfile.TemporaryDirectory() as td:
            feed = Path(td) / "long.xml"
            feed.write_text(feed_xml, encoding="utf-8")
            bundle = ingest_rss([str(feed)], max_stories=5)
            stories = {s["headline"]: s for s in bundle["editions"][0]["stories"]}
            for name, url in (("Multi Para", "https://example.org/multi"), ("No Breaks", "https://example.org/nobreaks")):
                st = stories[name]
                total_words = _plain_words(st["tldr_html"]) + _plain_words(st["details_html"])
                self.assertLessEqual(total_words, 100, f"{name} exceeded 100-word cap: {total_words}")
                self.assertEqual(st["links"][0]["url"], url)

    def test_rss_partial_failure_and_parallel_deadline(self) -> None:
        now_rfc = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))
        good_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0"><channel><title>Good</title>'
            f"<item><title>Fresh Story</title><link>https://example.org/fresh</link>"
            f"<pubDate>{now_rfc}</pubDate><description>Short blurb.</description></item>"
            "</channel></rss>"
        )
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good.xml"
            broken = Path(td) / "broken.xml"
            good.write_text(good_xml, encoding="utf-8")
            broken.write_text("<rss><unclosed", encoding="utf-8")

            bundle = ingest_rss([str(good), str(broken)], max_stories=5)
            ed = bundle["editions"][0]
            self.assertEqual([s["headline"] for s in ed["stories"]], ["Fresh Story"])
            self.assertEqual(ed["failed_feeds"], [str(broken)])
            self.assertIn(str(broken), ed["housekeeping_html"])

        # 20 slow feeds: 1 fast + 19 slow must finish well inside sequential budget
        import time as _time

        slow_urls = ["https://fast.example/rss.xml"] + [
            f"https://slow{i}.example/rss.xml" for i in range(19)
        ]

        def _fake_fetch(src: str, timeout: float = 10.0, *, allow_local_files: bool = True) -> str:
            if "fast.example" in src:
                return good_xml
            _time.sleep(0.8)
            return good_xml

        t0 = _time.monotonic()
        with mock.patch("ingest.rss_adapter._fetch_xml", side_effect=_fake_fetch):
            bundle = ingest_rss(slow_urls, max_stories=5, total_timeout=0.35)
        elapsed = _time.monotonic() - t0
        self.assertLess(elapsed, 1.2, f"Expected parallel deadline enforcement, took {elapsed:.2f}s")
        ed = bundle["editions"][0]
        self.assertEqual([s["headline"] for s in ed["stories"]], ["Fresh Story"])
        self.assertEqual(len(ed["failed_feeds"]), 19)

        # All 20 slow feeds must raise FeedError promptly
        def _all_slow(src: str, timeout: float = 10.0, *, allow_local_files: bool = True) -> str:
            _time.sleep(0.8)
            return good_xml

        t1 = _time.monotonic()
        with mock.patch("ingest.rss_adapter._fetch_xml", side_effect=_all_slow):
            with self.assertRaises(FeedError):
                ingest_rss(slow_urls, max_stories=5, total_timeout=0.3)
        self.assertLess(_time.monotonic() - t1, 1.2)

    def test_rss_since_last_seen_filters_seen_urls_before_max_stories(self) -> None:
        now_dt = dt.datetime.now(dt.timezone.utc)
        newer_rfc = email.utils.format_datetime(now_dt - dt.timedelta(minutes=5))
        older_rfc = email.utils.format_datetime(now_dt - dt.timedelta(minutes=20))
        feed_one_item = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0"><channel><title>Feed</title>'
            f"<item><title>Seen Story</title><link>https://example.org/seen-1</link>"
            f"<pubDate>{newer_rfc}</pubDate><description>First blurb.</description></item>"
            "</channel></rss>"
        )
        feed_two_items = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0"><channel><title>Feed</title>'
            f"<item><title>Seen Story</title><link>https://example.org/seen-1</link>"
            f"<pubDate>{newer_rfc}</pubDate><description>First blurb.</description></item>"
            f"<item><title>New Story</title><link>https://example.org/new-2</link>"
            f"<pubDate>{older_rfc}</pubDate><description>Second blurb.</description></item>"
            "</channel></rss>"
        )
        with tempfile.TemporaryDirectory() as td:
            feed = Path(td) / "feed.xml"
            mem_db = Path(td) / "memory.db"
            bundle_json = Path(td) / "issue1.json"
            out1 = Path(td) / "issue1.html"
            out2 = Path(td) / "issue2.html"
            out3 = Path(td) / "issue3.html"
            out_plain = Path(td) / "plain.html"
            feed.write_text(feed_one_item, encoding="utf-8")

            # Build issue 1 and ingest JSON to mark seen
            r_ing = subprocess.run(
                [sys.executable, str(CLI), "ingest", "--from", "rss", str(feed), "-o", str(bundle_json), "--memory", str(mem_db)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ing.returncode, 0, r_ing.stderr)
            r_mark = subprocess.run(
                [sys.executable, str(CLI), "mark-seen", str(bundle_json), "--memory", str(mem_db)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_mark.returncode, 0, r_mark.stderr)

            # Re-running with --since-last-seen on same feed prints quiet message and emits no file
            r_quiet = subprocess.run(
                [sys.executable, str(CLI), "build", "--from", "rss", str(feed), "-o", str(out2), "--since-last-seen", "--memory", str(mem_db)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_quiet.returncode, 0, r_quiet.stderr)
            self.assertIn("already seen", r_quiet.stderr)
            self.assertFalse(out2.exists())

            # With 1 seen + 1 new item and --max-stories 1 --since-last-seen, ONLY the new item appears
            feed.write_text(feed_two_items, encoding="utf-8")
            r_new = subprocess.run(
                [sys.executable, str(CLI), "build", "--from", "rss", str(feed), "-o", str(out3), "--max-stories", "1", "--since-last-seen", "--memory", str(mem_db)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_new.returncode, 0, r_new.stderr)
            html_new = out3.read_text(encoding="utf-8")
            self.assertIn("New Story", html_new)
            self.assertNotIn("Seen Story", html_new)

            # Plain build without --since-last-seen stays unchanged (returns newest seen story)
            r_plain = subprocess.run(
                [sys.executable, str(CLI), "build", "--from", "rss", str(feed), "-o", str(out_plain), "--max-stories", "1", "--memory", str(mem_db)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_plain.returncode, 0, r_plain.stderr)
            html_plain = out_plain.read_text(encoding="utf-8")
            self.assertIn("Seen Story", html_plain)
            self.assertNotIn("New Story", html_plain)
            self.assertFalse(out1.exists())

    def test_hosted_rss_tools_return_plain_quiet_message(self) -> None:
        server = BroadsheetMCPServer(remote_mode=True)
        schemas = {t["name"]: t["outputSchema"] for t in server.list_tools() if "outputSchema" in t}
        for tool, key in (("broadsheet_ingest_rss", "urls"), ("broadsheet_build", "rss_urls")):
            args = {key: ["https://example.org/feed.xml"], "since_hours": 1}
            with self.subTest(tool=tool):
                with mock.patch("ingest.rss_adapter.safe_fetch_text", return_value=self.OLD_FEED):
                    res = server.call_tool(tool, args)
                self.assertFalse(res["isError"])
                self.assertIn("Little has changed", res["structuredContent"]["message"])
                self.assertIn("Little has changed", res["content"][0]["text"])
                self.assertLessEqual(set(schemas[tool]["required"]), set(res["structuredContent"]))

                with mock.patch("ingest.rss_adapter.safe_fetch_text", return_value="<rss>"):
                    res = server.call_tool(tool, args)
                self.assertTrue(res["isError"])
                self.assertIn("Could not read the feed", res["content"][0]["text"])

    def test_gemini_share_adapter_mock(self) -> None:
        sample_md = (REPO_ROOT / "examples" / "sample-digest.md").read_text(encoding="utf-8")
        inner = [
            {
                "data": {
                    "viewer": {
                        "rpcs": {
                            "getSharedConversation": {
                                "sharedConversation": {
                                    "landingPageMetadata": {"title": "Synthetic Shared Digest"},
                                    "content": {
                                        "conversation": {
                                            "turns": [
                                                {
                                                    "timestamp": "2026-12-22T15:00:00Z",
                                                    "response": {
                                                        "modelResponses": [
                                                            {"textResponse": {"text": sample_md}}
                                                        ]
                                                    },
                                                }
                                            ]
                                        }
                                    },
                                }
                            }
                        }
                    }
                }
            }
        ]
        wrapper = {"events": [{"id": "sharedConversation:0", "kind": "chunk", "chunk": json.dumps(inner)}]}
        fake_html = f"<html><body><script>{json.dumps(wrapper)}</script></body></html>"
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as tmp:
            tmp.write(fake_html)
            tmp_path = tmp.name
        try:
            bundle = ingest_gemini_share(tmp_path, count=3)
            self.assertEqual(validate_bundle(bundle), [])
            self.assertEqual(len(bundle["editions"]), 1)
            self.assertEqual(bundle["source_kind"], "gemini-share")
        finally:
            os.unlink(tmp_path)


class TestMarketplaceComplianceAndPrivacy(unittest.TestCase):
    def test_plugin_manifest_and_permissions(self) -> None:
        manifest = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertRegex(manifest["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertTrue(manifest["displayName"])
        self.assertNotIn("plugin", manifest["displayName"].lower())
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(1 <= len(manifest["suggestedPrompts"]) <= 3)
        self.assertTrue((REPO_ROOT / manifest["logo"]).is_file())

        skill_md = (REPO_ROOT / "skills" / "broadsheet" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: broadsheet", skill_md)

        cli_mode = (SCRIPTS_DIR / "cli.py").stat().st_mode
        self.assertTrue(bool(cli_mode & stat.S_IXUSR), "scripts/cli.py must be executable (0755)")

    def test_cross_agent_manifests_and_marketplaces(self) -> None:
        root_manifest = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
        version = root_manifest["version"]

        # Claude Code manifest & marketplace
        claude_plugin = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        claude_market = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_plugin["name"], "broadsheet")
        self.assertEqual(claude_plugin["version"], version)
        self.assertTrue((REPO_ROOT / claude_plugin["icon"]).is_file())
        self.assertFalse((REPO_ROOT / "CLAUDE.md").exists(), "CLAUDE.md at plugin root triggers claude plugin validate warning")
        self.assertEqual(claude_market["plugins"][0]["name"], "broadsheet")
        self.assertEqual(claude_market["plugins"][0]["version"], version)
        self.assertEqual(claude_market["plugins"][0]["source"], "./")

        # OpenAI Codex manifest overlay & marketplace
        codex_plugin = json.loads((REPO_ROOT / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        codex_market = json.loads((REPO_ROOT / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(codex_plugin["name"], "broadsheet")
        self.assertEqual(codex_plugin["version"], version)
        self.assertTrue((REPO_ROOT / codex_plugin["skills"]).is_dir())
        self.assertTrue((REPO_ROOT / codex_plugin["interface"]["logo"]).is_file())
        self.assertEqual(codex_market["plugins"][0]["name"], "broadsheet")
        self.assertEqual(codex_market["plugins"][0]["source"]["path"], "./")

    def test_zero_personal_data_leakage(self) -> None:
        patterns = [
            (r"[\w.+-]+@gmail\.com", "personal Gmail address"),
            (r"https?://share\.gemini\.google/[A-Za-z0-9_-]{8,}", "concrete Gemini share ID"),
            (r"skid=[0-9a-f-]{16,}", "Gemini share session key"),
            (r'label:"?\d+-[A-Za-z]', "numbered personal Gmail label"),
        ]
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in (".git", "__pycache__") for part in path.parts):
                continue
            if path.suffix in (".pyc", ".pyo"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat, label in patterns:
                m = re.search(pat, text)
                self.assertIsNone(m, f"Potential {label} ({m.group(0) if m else ''}) found in {path}")

    def test_gmail_onboarding_skill_and_docs_contract(self) -> None:
        onboarding_doc = REPO_ROOT / "skills" / "broadsheet" / "references" / "gmail-onboarding.md"
        self.assertTrue(onboarding_doc.is_file(), "gmail-onboarding.md must exist")
        skill_md = (REPO_ROOT / "skills" / "broadsheet" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("references/gmail-onboarding.md", skill_md)
        self.assertIn("Never modify Gmail", skill_md)
        self.assertIn("filter-digested", skill_md)
        self.assertIn("mark-seen issue.json", skill_md)

        claude_skill_md = (
            REPO_ROOT / "claude-directory-plugin" / "skills" / "broadsheet" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("Never modify Gmail", claude_skill_md)
        # Without `since_hours`, a feed has no date limit, so old articles come back.
        self.assertRegex(claude_skill_md, r"broadsheet_ingest_rss` with their saved feeds.*`since_hours`.*`source_windows`")

    def test_other_inbox_guide_is_linked_and_ids_stay_separate(self) -> None:
        refs = REPO_ROOT / "skills" / "broadsheet" / "references"
        guide = (refs / "email-providers.md").read_text(encoding="utf-8")
        self.assertIn("Not tested with Broadsheet yet", guide)
        self.assertIn("Only search and read", guide)
        for path in (
            REPO_ROOT / "skills" / "broadsheet" / "SKILL.md",
            refs / "gmail-onboarding.md",
        ):
            self.assertIn("email-providers.md", path.read_text(encoding="utf-8"), path)

        # The guide tells agents to pass --source-kind, so the same ID must not match across inboxes.
        with tempfile.TemporaryDirectory() as tmp:
            cli = [sys.executable, str(REPO_ROOT / "skills" / "broadsheet" / "scripts" / "cli.py")]
            opts = ["--memory", str(Path(tmp) / "memory.db"), "--source-id", "same-id"]
            subprocess.run(
                [*cli, "mark-digested", "--source-kind", "outlook", *opts], check=True, capture_output=True
            )
            for kind, expected in (("outlook", []), ("gmail", ["same-id"])):
                out = subprocess.run(
                    [*cli, "filter-digested", "--source-kind", kind, *opts, "--json"],
                    check=True, capture_output=True, text=True,
                ).stdout
                self.assertEqual(json.loads(out)["new"], expected)


class TestReadOnlyGmailOnboardingAndContinuity(unittest.TestCase):
    def test_init_profile_merges_by_default_resets_and_validates_priority_sources(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prof_path = Path(td) / "profile.json"
            mem_path = Path(td) / "memory.db"
            cli = [sys.executable, str(CLI)]

            # Before profile exists: profile_configured is False
            cw_before = subprocess.run(
                cli + ["catchup-window", "--profile", str(prof_path), "--memory", str(mem_path), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            cw0 = json.loads(cw_before.stdout)
            self.assertFalse(cw0["profile_configured"])
            self.assertEqual(cw0["priority_sources"], [])

            ps_before = subprocess.run(
                cli + ["profile", "show", "--profile", str(prof_path), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertFalse(json.loads(ps_before.stdout)["profile_configured"])

            # Create initial profile with gmail_query, priority sources, RSS feed, and title
            subprocess.run(
                cli
                + [
                    "init-profile",
                    "-o",
                    str(prof_path),
                    "--publication",
                    "THE MORNING BRIEF",
                    "--lens",
                    "Product Leader Lens",
                    "--gmail-query",
                    "label:Newsletters -category:promotions",
                    "--priority-source",
                    "Interconnects",
                    "--priority-source",
                    "Stratechery",
                    "--priority-source",
                    "interconnects",  # case-insensitive duplicate should dedupe
                    "--rss-feed",
                    "https://example.com/feed.xml",
                ],
                capture_output=True,
                text=True,
                check=True,
            )

            # Seed last_seen_at so we verify merge preserves it
            raw = json.loads(prof_path.read_text(encoding="utf-8"))
            raw["last_seen_at"] = "2026-12-23T14:00:00Z"
            prof_path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")

            # Updating only --lens must merge and preserve every other field
            subprocess.run(
                cli + ["init-profile", "-o", str(prof_path), "--lens", "Staff Engineer Lens"],
                capture_output=True,
                text=True,
                check=True,
            )
            merged = json.loads(prof_path.read_text(encoding="utf-8"))
            self.assertEqual(merged["reader_lens"], "Staff Engineer Lens")
            self.assertEqual(merged["publication"], "THE MORNING BRIEF")
            self.assertEqual(merged["gmail_query"], "label:Newsletters -category:promotions")
            self.assertEqual(merged["priority_sources"], ["Interconnects", "Stratechery"])
            self.assertEqual(merged["rss_feeds"], ["https://example.com/feed.xml"])
            self.assertEqual(merged["last_seen_at"], "2026-12-23T14:00:00Z")

            # Reject email addresses / angle-bracket headers in --priority-source
            for bad in ("writer@newsletter.example", "Daily News <news@example.com>"):
                bad_run = subprocess.run(
                    cli + ["init-profile", "-o", str(prof_path), "--priority-source", bad],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(bad_run.returncode, 0)
                self.assertIn("publication names only", bad_run.stderr)

            # Profile remains untouched after rejected writes
            after_bad = json.loads(prof_path.read_text(encoding="utf-8"))
            self.assertEqual(after_bad["priority_sources"], ["Interconnects", "Stratechery"])

            # catchup-window and profile show report configured state & priority sources
            cw_after = subprocess.run(
                cli + ["catchup-window", "--profile", str(prof_path), "--memory", str(mem_path), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            cw1 = json.loads(cw_after.stdout)
            self.assertTrue(cw1["profile_configured"])
            self.assertEqual(cw1["priority_sources"], ["Interconnects", "Stratechery"])
            self.assertIn("label:Newsletters", cw1["gmail_query"])

            ps_after = subprocess.run(
                cli + ["profile", "show", "--profile", str(prof_path), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            ps1 = json.loads(ps_after.stdout)
            self.assertTrue(ps1["profile_configured"])
            self.assertEqual(ps1["profile_path"], str(prof_path))

            # Explicit --reset overwrites back to defaults + supplied overrides
            subprocess.run(
                cli + ["init-profile", "-o", str(prof_path), "--reset", "--lens", "Investor Lens"],
                capture_output=True,
                text=True,
                check=True,
            )
            reset_data = json.loads(prof_path.read_text(encoding="utf-8"))
            self.assertEqual(reset_data["reader_lens"], "Investor Lens")
            self.assertEqual(reset_data["priority_sources"], [])
            self.assertEqual(reset_data["last_seen_at"], "")
            self.assertNotIn("label:Newsletters", reset_data["gmail_query"])

    def test_readonly_gmail_digested_tracking_privacy_ttl_and_multiday_continuity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prof_path = Path(td) / "profile.json"
            mem_path = Path(td) / "memory.db"
            cli = [sys.executable, str(CLI)]

            # Step 1: Onboard profile
            subprocess.run(
                cli
                + [
                    "init-profile",
                    "-o",
                    str(prof_path),
                    "--publication",
                    "DAILY SIGNAL",
                    "--lens",
                    "Product Leader Lens",
                    "--gmail-query",
                    "label:AI-Reading -category:promotions",
                    "--priority-source",
                    "Interconnects",
                ],
                capture_output=True,
                text=True,
                check=True,
            )

            # Day 1: Filter candidate Gmail IDs before reading -> all new
            f1 = subprocess.run(
                cli
                + [
                    "filter-digested",
                    "--memory",
                    str(mem_path),
                    "--source-id",
                    "19b4a001day1msgA",
                    "--source-id",
                    "19b4a001day1msgB",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            f1_data = json.loads(f1.stdout)
            self.assertEqual(f1_data["new"], ["19b4a001day1msgA", "19b4a001day1msgB"])
            self.assertEqual(f1_data["already_digested"], [])

            # Day 1: Ingest, render, and mark-seen with digested Gmail IDs
            day1_md = Path(td) / "day1.md"
            day1_md.write_text(
                "> **Editor's Note:** Inference API pricing dropped across open-weight providers.\n\n"
                "## 1. Open-Weight Providers Cut Inference Prices by 40%\n\n"
                "**Beat**: TECHNOLOGY & AI\n\n"
                "**Arc**: Open-Weight Inference Economics\n\n"
                "**By the Numbers**\n"
                "- `40%` — Average input token price cut across three major hosts\n"
                "- `$0.30` — New per-million input token floor\n\n"
                "**What's the TL;DR**\n"
                "Three major inference hosts cut open-weight token pricing by 40% today, setting a $0.30 floor.\n\n"
                "**Why It Matters**\n"
                "Re-price batch agent jobs and stop locking into annual reserved-capacity contracts until rates settle.\n\n"
                "**More Details**\n"
                "New quantized serving stacks reduced idle GPU overhead during off-peak hours.\n\n"
                "**Sources**\n"
                "1. [Provider Pricing Update](https://example.com/pricing-cut-day1) — Primary\n",
                encoding="utf-8",
            )
            day1_json = Path(td) / "day1.json"
            day1_html = Path(td) / "day1.html"
            subprocess.run(
                cli
                + [
                    "ingest",
                    "--from",
                    "markdown",
                    str(day1_md),
                    "--profile",
                    str(prof_path),
                    "--source-kind",
                    "gmail",
                    "--date",
                    "2026-12-23",
                    "-o",
                    str(day1_json),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            subprocess.run(
                cli
                + [
                    "render",
                    str(day1_json),
                    "--profile",
                    str(prof_path),
                    "--target",
                    "antigravity",
                    "-o",
                    str(day1_html),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            ms1 = subprocess.run(
                cli
                + [
                    "mark-seen",
                    str(day1_json),
                    "--profile",
                    str(prof_path),
                    "--memory",
                    str(mem_path),
                    "--timestamp",
                    "2026-12-23T15:00:00Z",
                    "--source-id",
                    "19b4a001day1msgA",
                    "--source-id",
                    "19b4a001day1msgB",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            ms1_data = json.loads(ms1.stdout)
            self.assertEqual(ms1_data["digested_sources_added"], 2)
            self.assertEqual(ms1_data["total_digested_sources"], 2)
            self.assertEqual(ms1_data["arcs_updated"], ["open-weight-inference-economics"])

            # Privacy invariant: raw Gmail IDs must NEVER appear anywhere in SQLite bytes or export JSON
            db_bytes = mem_path.read_bytes()
            self.assertNotIn(b"19b4a001day1msgA", db_bytes)
            self.assertNotIn(b"19b4a001day1msgB", db_bytes)
            exported = subprocess.run(
                cli + ["memory-export", "--memory", str(mem_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertNotIn("19b4a001day1msgA", exported.stdout)
            exp_data = json.loads(exported.stdout)
            self.assertEqual(len(exp_data["digested_sources"]), 2)

            # Day 2: Overlapping Gmail query returns Day 1 IDs + 1 new Day 2 ID
            ids_file = Path(td) / "cand_ids.txt"
            ids_file.write_text("19b4a001day1msgA\n19b4a001day1msgB\n19b4a002day2msgC\n", encoding="utf-8")
            f2 = subprocess.run(
                cli + ["filter-digested", "--memory", str(mem_path), "--source-ids-file", str(ids_file), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            f2_data = json.loads(f2.stdout)
            self.assertEqual(f2_data["new"], ["19b4a002day2msgC"])
            self.assertEqual(f2_data["already_digested"], ["19b4a001day1msgA", "19b4a001day1msgB"])

            # Day 2 continuity: catchup-window surfaces hot_roster, arcs match links to Day 1 arc, memory-context gives history
            cw2 = json.loads(
                subprocess.run(
                    cli + ["catchup-window", "--profile", str(prof_path), "--memory", str(mem_path), "--json"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            self.assertFalse(cw2["is_first_run"])
            self.assertIn("Open-Weight Inference Economics", cw2["active_arcs"])

            m2 = json.loads(
                subprocess.run(
                    cli
                    + [
                        "arcs",
                        "match",
                        "--memory",
                        str(mem_path),
                        "--headline",
                        "Open-weight inference economics: rival cloud hosts match the $0.30 floor",
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            self.assertEqual(m2["arc_id"], "open-weight-inference-economics")
            self.assertIn(m2["confidence"], ("high", "medium"))

            ctx2 = json.loads(
                subprocess.run(
                    cli
                    + [
                        "memory-context",
                        "--memory",
                        str(mem_path),
                        "--depth",
                        "go-deeper",
                        "--arc",
                        "open-weight-inference-economics",
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            self.assertEqual(ctx2["title"], "Open-Weight Inference Economics")
            self.assertGreaterEqual(len(ctx2["milestones"]), 1)

            # Day 2: Render continuation story and verify Ongoing arc badge in Broadsheet view
            day2_md = Path(td) / "day2.md"
            day2_md.write_text(
                "> **Editor's Note:** Rival hosts matched yesterday's open-weight token price cuts.\n\n"
                "## 1. Update: Rival Cloud Hosts Match the $0.30 Open-Weight Floor\n\n"
                "**Beat**: TECHNOLOGY & AI\n\n"
                "**Arc**: Open-Weight Inference Economics\n\n"
                "**What's the TL;DR**\n"
                "Update: Two additional cloud hosts matched yesterday's $0.30 open-weight token floor within 24 hours.\n\n"
                "**Why It Matters**\n"
                "Keep routing portable across two providers so you capture spot reductions without rewriting prompts.\n\n"
                "**More Details**\n"
                "Benchmarks show tail latency stayed flat even as batch traffic doubled overnight.\n\n"
                "**Sources**\n"
                "1. [Second Host Announcement](https://example.com/pricing-cut-day2) — Primary\n",
                encoding="utf-8",
            )
            day2_json = Path(td) / "day2.json"
            day2_html = Path(td) / "day2.html"
            subprocess.run(
                cli
                + [
                    "ingest",
                    "--from",
                    "markdown",
                    str(day2_md),
                    "--profile",
                    str(prof_path),
                    "--source-kind",
                    "gmail",
                    "--date",
                    "2026-12-24",
                    "-o",
                    str(day2_json),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            subprocess.run(
                cli
                + [
                    "render",
                    str(day2_json),
                    "--profile",
                    str(prof_path),
                    "--target",
                    "browser",
                    "--offline",
                    "-o",
                    str(day2_html),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            html2 = day2_html.read_text(encoding="utf-8")
            self.assertIn("DAILY SIGNAL", html2)
            self.assertIn("Product Leader Lens", html2)
            self.assertIn("Open-Weight Inference Economics", html2)
            subprocess.run(
                cli
                + [
                    "mark-seen",
                    str(day2_json),
                    "--profile",
                    str(prof_path),
                    "--memory",
                    str(mem_path),
                    "--timestamp",
                    "2026-12-24T15:00:00Z",
                    "--source-id",
                    "19b4a002day2msgC",
                ],
                capture_output=True,
                text=True,
                check=True,
            )

            # Quiet-window mark-digested records promo ID & advances window
            md_res = json.loads(
                subprocess.run(
                    cli
                    + [
                        "mark-digested",
                        "--memory",
                        str(mem_path),
                        "--profile",
                        str(prof_path),
                        "--source-id",
                        "19b4a003promoX",
                        "--timestamp",
                        "2026-12-25T07:00:00Z",
                        "--advance-window",
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            self.assertEqual(md_res["digested_sources_added"], 1)
            self.assertEqual(md_res["last_seen_at"], "2026-12-25T07:00:00Z")

            f3 = json.loads(
                subprocess.run(
                    cli + ["filter-digested", "--memory", str(mem_path), "--source-id", "19b4a003promoX", "--json"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            self.assertEqual(f3["new"], [])
            self.assertEqual(f3["already_digested"], ["19b4a003promoX"])

            # TTL pruning: >180 days later, old digested hashes are pruned during lifecycle
            pruned = json.loads(
                subprocess.run(
                    cli
                    + [
                        "mark-digested",
                        "--memory",
                        str(mem_path),
                        "--source-id",
                        "19b9futureMsg",
                        "--timestamp",
                        "2027-08-01T07:00:00Z",
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            self.assertEqual(pruned["lifecycle"]["digested_pruned"], 4)
            self.assertEqual(pruned["total_digested_sources"], 1)


class TestV21ArcContinuityAndCollation(unittest.TestCase):
    """Broadsheet v2.1 tests: Schema v1.1, DB arc projection, stateless fallback, memory-import, and collation."""

    @staticmethod
    def _extract_magazine_data(html_text: str) -> dict:
        m = re.search(r"const MAGAZINE_DATA = (\{.*?\});\n", html_text, re.S)
        assert m is not None, "MAGAZINE_DATA JSON payload missing from rendered HTML"
        return json.loads(m.group(1).replace("<\\/", "</"))

    def test_schema_v11_backwards_compat(self) -> None:
        v10_bundle = {
            "schema_version": "1.0",
            "publication": "BROADSHEET",
            "editions": [
                {
                    "issue_number": 1,
                    "date_iso": "2026-12-22",
                    "date_display": "TUESDAY, DECEMBER 22, 2026",
                    "date_short": "Dec 22, 2026",
                    "stories": [
                        {
                            "number": 1,
                            "headline": "Plain v1.0 Dispatch",
                            "rubric": "TECHNOLOGY & AI",
                            "motif": "monocle",
                            "tldr_html": "Single day v1.0 dispatch without arcs.",
                        }
                    ],
                }
            ],
        }
        self.assertEqual(validate_bundle(v10_bundle), [])
        rendered = render_bundle(v10_bundle, theme_name="editorial", target="browser", offline=True)
        payload = self._extract_magazine_data(rendered)
        self.assertNotIn("arcs", payload)
        self.assertNotIn("arc_id", payload["editions"][0]["stories"][0])

        v11_bundle = {
            "schema_version": "1.1",
            "publication": "BROADSHEET",
            "arcs": {
                "agent-containment": {
                    "arc_id": "agent-containment",
                    "title": "Agent Containment",
                    "status": "active",
                    "label": "2 updates · Dec 22–23",
                    "milestones": [
                        {"date": "Dec 22", "event_date": "2026-12-22", "text": "Initial sandbox launch."},
                        {"date": "Dec 23", "event_date": "2026-12-23", "text": "Enterprise vendors adopt default limits."},
                    ],
                    "question": "Will OS kernels enforce agent isolation natively?",
                }
            },
            "editions": [
                {
                    "issue_number": 1,
                    "date_iso": "2026-12-23",
                    "date_display": "WEDNESDAY, DECEMBER 23, 2026",
                    "date_short": "Dec 23, 2026",
                    "stories": [
                        {
                            "number": 1,
                            "headline": "Vendors Adopt Default Agent Limits",
                            "rubric": "SECURITY & TRUST",
                            "motif": "shield",
                            "arc": "Agent Containment",
                            "arc_id": "agent-containment",
                            "tldr_html": "Enterprise tools now default to strict filesystem boundaries.",
                        }
                    ],
                }
            ],
        }
        self.assertEqual(validate_bundle(v11_bundle), [])

    def test_render_projects_db_arcs(self) -> None:
        from core.memory import TieredMemoryStore, upsert_story_arc

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "memory.db"
            upsert_story_arc(
                "Agent Containment",
                milestone_headline="Day 1: Initial sandboxing proposal",
                delta="Cloud providers propose default read-only sandboxes for agents.",
                date_iso="2026-12-22",
                kind="origin",
                rubric="SECURITY & TRUST",
                entities=["OpenAI", "Microsoft"],
                memory_path=db_path,
            )
            upsert_story_arc(
                "Agent Containment",
                milestone_headline="Day 2: Draft spec leaked (superseded)",
                delta="Unconfirmed rumor of 10-second timeout cap.",
                date_iso="2026-12-23",
                kind="update",
                rubric="SECURITY & TRUST",
                entities=["OpenAI", "Microsoft"],
                memory_path=db_path,
            )
            with TieredMemoryStore(db_path) as store:
                # Insert a correction milestone that explicitly supersedes Day 2's rumor
                sup_target = store.conn.execute(
                    "SELECT milestone_id FROM milestones WHERE event_date = '2026-12-23'"
                ).fetchone()["milestone_id"]
                store.conn.execute(
                    "INSERT INTO milestones (arc_id, event_date, recorded_at, kind, headline, delta, supersedes_milestone_id) "
                    "VALUES ('agent-containment', '2026-12-23', '2026-12-23T18:00:00Z', 'reversal', "
                    "'Day 2: Confirmed spec drops timeout cap', "
                    "'Published spec sets memory caps instead of a 10-second timeout.', ?)",
                    (sup_target,),
                )
                store.conn.commit()
            upsert_story_arc(
                "Agent Containment",
                milestone_headline="Day 3: Enterprise pilots launch",
                delta="Three Fortune 500 banks enable sandboxed agents in staging.",
                date_iso="2026-12-24",
                kind="update",
                rubric="SECURITY & TRUST",
                memory_path=db_path,
            )
            upsert_story_arc(
                "Agent Containment",
                milestone_headline="Day 4: GA release ships",
                delta="Default agent containment reaches general availability across regions.",
                date_iso="2026-12-25",
                kind="update",
                rubric="SECURITY & TRUST",
                memory_path=db_path,
            )
            with TieredMemoryStore(db_path) as store:
                store.conn.execute(
                    "UPDATE arcs SET open_questions = ? WHERE arc_id = 'agent-containment'",
                    ("Will local developer laptops enforce the same policy by default?",),
                )
                store.conn.commit()

                bundle = {
                    "schema_version": "1.1",
                    "publication": "BROADSHEET",
                    "editions": [
                        {
                            "issue_number": 2,
                            "date_iso": "2026-12-25",
                            "date_display": "FRIDAY, DECEMBER 25, 2026",
                            "date_short": "Dec 25, 2026",
                            "stories": [
                                {
                                    "number": 1,
                                    "headline": "Default Agent Containment Reaches General Availability",
                                    "rubric": "SECURITY & TRUST",
                                    "motif": "shield",
                                    "arc": "Agent Containment",
                                    "arc_id": "agent-containment",
                                    "tldr_html": "General availability rolled out across all enterprise regions today.",
                                },
                                {
                                    "number": 2,
                                    "headline": "Standalone Open-Source Compiler Release",
                                    "rubric": "ENGINEERING & CRAFT",
                                    "motif": "lattice",
                                    "tldr_html": "Compiler 4.0 cuts cold build times by 18%.",
                                },
                            ],
                        },
                        {
                            "issue_number": 1,
                            "date_iso": "2026-12-22",
                            "date_display": "TUESDAY, DECEMBER 22, 2026",
                            "date_short": "Dec 22, 2026",
                            "stories": [
                                {
                                    "number": 1,
                                    "headline": "Cloud Providers Propose Agent Sandboxes",
                                    "rubric": "SECURITY & TRUST",
                                    "motif": "shield",
                                    "arc": "Agent Containment",
                                    "arc_id": "agent-containment",
                                    "tldr_html": "Initial proposal sets read-only defaults.",
                                }
                            ],
                        },
                    ],
                }

                html_out = render_bundle(bundle, theme_name="editorial", target="browser", offline=True, memory_store=store)
                payload = self._extract_magazine_data(html_out)
                self.assertIn("arcs", payload)
                arc = payload["arcs"]["agent-containment"]
                self.assertEqual(arc["label"], "4 updates · Dec 22–25")
                self.assertEqual(arc["question"], "Will local developer laptops enforce the same policy by default?")
                dates = [m["event_date"] for m in arc["milestones"]]
                self.assertEqual(dates, ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25"])
                texts = " ".join(m["text"] for m in arc["milestones"])
                self.assertNotIn("Unconfirmed rumor", texts)
                self.assertIn("memory caps instead of a 10-second timeout", texts)

            # Verify CLI render honors --memory and --no-memory
            bundle_path = Path(td) / "bundle.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            out_with = Path(td) / "with_mem.html"
            out_without = Path(td) / "no_mem.html"
            cli = [sys.executable, str(CLI)]
            subprocess.run(
                cli + ["render", str(bundle_path), "--memory", str(db_path), "-o", str(out_with)],
                check=True,
                capture_output=True,
            )
            p_with = self._extract_magazine_data(out_with.read_text(encoding="utf-8"))
            self.assertEqual(p_with["arcs"]["agent-containment"]["label"], "4 updates · Dec 22–25")

            # Single-day bundle with --no-memory should NOT pull DB arcs
            single_path = Path(td) / "single.json"
            single_bundle = dict(bundle, editions=[bundle["editions"][0]])
            single_path.write_text(json.dumps(single_bundle), encoding="utf-8")
            subprocess.run(
                cli + ["render", str(single_path), "--memory", str(db_path), "--no-memory", "-o", str(out_without)],
                check=True,
                capture_output=True,
            )
            p_without = self._extract_magazine_data(out_without.read_text(encoding="utf-8"))
            self.assertNotIn("arcs", p_without)

    def test_stateless_fallback_rollup(self) -> None:
        multi_bundle = {
            "schema_version": "1.1",
            "publication": "BROADSHEET",
            "editions": [
                {
                    "issue_number": 3,
                    "date_iso": "2026-12-24",
                    "date_display": "THURSDAY, DECEMBER 24, 2026",
                    "date_short": "Dec 24, 2026",
                    "stories": [
                        {
                            "number": 1,
                            "headline": "Grid Battery Contracts Cross 12 GWh",
                            "rubric": "SCIENCE & HEALTH",
                            "motif": "compass",
                            "arc": "Grid Battery Storage",
                            "arc_id": "grid-battery-storage",
                            "tldr_html": "Utilities signed 4 GWh of additional sodium-ion storage contracts today. Pricing dropped another 8%.",
                        },
                        {
                            "number": 2,
                            "headline": "Standalone Maritime Fiber Cable Completed",
                            "rubric": "POLICY & WORLD",
                            "motif": "orbit",
                            "tldr_html": "Subsea cable links Lisbon and Fortaleza with 400 Tbps capacity.",
                        },
                    ],
                },
                {
                    "issue_number": 2,
                    "date_iso": "2026-12-22",
                    "date_display": "TUESDAY, DECEMBER 22, 2026",
                    "date_short": "Dec 22, 2026",
                    "stories": [
                        {
                            "number": 1,
                            "headline": "Sodium-Ion Grid Pilots Pass Cold-Weather Tests",
                            "rubric": "SCIENCE & HEALTH",
                            "motif": "compass",
                            "arc": "Grid Battery Storage",
                            "arc_id": "grid-battery-storage",
                            "tldr_html": "Winter trials verified 94% discharge retention at -20C. Utilities opened bidding.",
                        }
                    ],
                },
            ],
        }
        rendered = render_bundle(multi_bundle, theme_name="editorial", target="browser", offline=True, memory_store=None)
        payload = self._extract_magazine_data(rendered)
        self.assertIn("arcs", payload)
        arc = payload["arcs"]["grid-battery-storage"]
        self.assertEqual(arc["title"], "Grid Battery Storage")
        self.assertEqual(arc["label"], "2 updates · Dec 22–24")
        self.assertEqual([m["event_date"] for m in arc["milestones"]], ["2026-12-22", "2026-12-24"])
        self.assertIn("94% discharge retention", arc["milestones"][0]["text"])
        self.assertIn("4 GWh of additional sodium-ion", arc["milestones"][1]["text"])

    def test_memory_export_import_roundtrip(self) -> None:
        from core.memory import TieredMemoryStore, upsert_story_arc

        with tempfile.TemporaryDirectory() as td:
            src_db = Path(td) / "src.db"
            dst_db = Path(td) / "dst.db"
            snap_path = Path(td) / "broadsheet-memory.json"
            cli = [sys.executable, str(CLI)]

            upsert_story_arc(
                "Agent Containment",
                milestone_headline="Day 1 Sandbox Draft",
                delta="Initial draft proposed read-only sandboxes.",
                date_iso="2026-12-22",
                kind="origin",
                rubric="SECURITY & TRUST",
                entities=["OpenAI", "Anthropic"],
                aliases=["Sandbox Policy"],
                memory_path=src_db,
            )
            upsert_story_arc(
                "Agent Containment",
                milestone_headline="Day 2 Rumor",
                delta="Rumor of 10-second timeout.",
                date_iso="2026-12-23",
                kind="update",
                rubric="SECURITY & TRUST",
                memory_path=src_db,
            )
            with TieredMemoryStore(src_db) as src:
                src.record_seen_url("https://example.org/story-1", "Story One", seen_at="2026-12-22T09:00:00Z")
                src.record_digested_sources(["gmail-msg-alpha", "gmail-msg-beta"], source_kind="gmail", digested_at="2026-12-22T09:00:00Z")
                sup_id = src.conn.execute(
                    "SELECT milestone_id FROM milestones WHERE headline = 'Day 2 Rumor'"
                ).fetchone()["milestone_id"]
                src.conn.execute(
                    "INSERT INTO milestones (arc_id, event_date, recorded_at, kind, headline, delta, supersedes_milestone_id) "
                    "VALUES ('agent-containment', '2026-12-23', '2026-12-23T18:00:00Z', 'reversal', "
                    "'Day 2 Official Spec', 'Official spec removes 10-second timeout.', ?)",
                    (sup_id,),
                )
                src.conn.execute(
                    "UPDATE arcs SET open_questions = 'Will laptops enforce containment by default?' WHERE arc_id = 'agent-containment'"
                )
                src.save_dispatch(
                    {
                        "headline": "Saved Containment Benchmark",
                        "rubric": "SECURITY & TRUST",
                        "tldr_html": "Sandboxed agent latency overhead measured at 3.2ms.",
                        "why_html": "Confirms isolation is cheap enough for default-on.",
                        "stats": [{"value": "3.2ms", "label": "Sandbox overhead"}],
                        "links": [{"url": "https://example.org/bench", "label": "Benchmark", "role": "Paper"}],
                    },
                    issue_date="2026-12-23",
                    tags=["security", "agents"],
                    arc_title="Agent Containment",
                )
                src._set_meta("last_seen_at", "2026-12-23T18:00:00Z", commit=True)

            # Export via CLI
            subprocess.run(
                cli + ["memory-export", "--memory", str(src_db), "-o", str(snap_path)],
                check=True,
                capture_output=True,
            )

            # Import into fresh DB via CLI --replace
            imp = subprocess.run(
                cli + ["memory-import", str(snap_path), "--replace", "--memory", str(dst_db), "--json"],
                check=True,
                capture_output=True,
                text=True,
            )
            summary = json.loads(imp.stdout)
            self.assertEqual(summary["mode"], "replace")
            self.assertEqual(summary["arcs_imported"], 1)
            self.assertEqual(summary["milestones_imported"], 4)
            self.assertEqual(summary["seen_urls_imported"], 2)
            self.assertEqual(summary["digested_sources_imported"], 2)
            self.assertEqual(summary["saved_dispatches_imported"], 1)

            # Verify identical projection (superseded milestone STILL excluded!), digested filter, and FTS5 recall
            with TieredMemoryStore(dst_db) as dst:
                proj = dst.project_arcs_for_render(["agent-containment"])
                self.assertIn("agent-containment", proj)
                ms_texts = [m["text"] for m in proj["agent-containment"]["milestones"]]
                self.assertEqual(len(ms_texts), 3)
                self.assertNotIn("Rumor of 10-second timeout.", ms_texts)
                self.assertIn("Official spec removes 10-second timeout.", ms_texts)
                self.assertEqual(proj["agent-containment"]["question"], "Will laptops enforce containment by default?")

                dig = dst.filter_undigested_sources(["gmail-msg-alpha", "gmail-msg-gamma"], source_kind="gmail")
                self.assertEqual(dig["already_digested"], ["gmail-msg-alpha"])
                self.assertEqual(dig["new"], ["gmail-msg-gamma"])

                rec = dst.recall("3.2ms latency overhead")
                self.assertGreaterEqual(len(rec["saved_dispatches"]), 1)
                self.assertEqual(rec["saved_dispatches"][0]["headline"], "Saved Containment Benchmark")

                # Add a local-only alias, then re-import with --merge and verify it's preserved!
                dst.register_arc_aliases("agent-containment", ["Local Custom Alias"])
            subprocess.run(
                cli + ["memory-import", str(snap_path), "--merge", "--memory", str(dst_db), "--json"],
                check=True,
                capture_output=True,
            )
            with TieredMemoryStore(dst_db) as dst:
                arc_view = dst.get_arc_view("agent-containment")
                self.assertIsNotNone(arc_view)
                assert arc_view is not None
                self.assertIn("Local Custom Alias", arc_view["aliases"])
                self.assertIn("Sandbox Policy", arc_view["aliases"])

    def test_cli_multiday_collation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d1 = Path(td) / "2026-12-22.md"
            d2 = Path(td) / "2026-12-24.md"
            d1.write_text(
                "## 1. Day One Arc Dispatch\n\n"
                "**Beat**: SECURITY & TRUST\n\n"
                "**Arc**: Agent Containment\n\n"
                "**What's the TL;DR**\nDay 1 proposal published.\n\n"
                "**Sources**\n1. [Spec Day 1](https://example.org/d1) — Primary\n",
                encoding="utf-8",
            )
            d2.write_text(
                "## 1. Day Three Arc Update\n\n"
                "**Beat**: SECURITY & TRUST\n\n"
                "**Arc**: Agent Containment\n\n"
                "**What's the TL;DR**\nDay 3 update shipped to production.\n\n"
                "**Sources**\n1. [Spec Day 3](https://example.org/d3) — Primary\n",
                encoding="utf-8",
            )
            out_json = Path(td) / "weekly.json"
            cli = [sys.executable, str(CLI)]
            subprocess.run(
                cli + ["collate", str(d1), str(d2), "-o", str(out_json)],
                check=True,
                capture_output=True,
            )
            collated = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(validate_bundle(collated), [])
            self.assertEqual(collated["schema_version"], "1.1")
            self.assertEqual(len(collated["editions"]), 2)
            # Newest first, sequential issue numbers
            self.assertEqual(collated["editions"][0]["date_iso"], "2026-12-24")
            self.assertEqual(collated["editions"][0]["issue_number"], 2)
            self.assertEqual(collated["editions"][1]["date_iso"], "2026-12-22")
            self.assertEqual(collated["editions"][1]["issue_number"], 1)
            self.assertEqual(collated["editions"][0]["stories"][0]["arc_id"], "agent-containment")


if __name__ == "__main__":
    unittest.main()
