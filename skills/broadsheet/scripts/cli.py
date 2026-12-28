#!/usr/bin/env python3
"""Broadsheet CLI — decoupled content ingestion, local reading memory, and magazine rendering.

Commands:
  ingest          Convert markdown, RSS/Atom, or Gemini share URLs into Issue Bundle JSON.
  collate         Merge multiple daily Issue Bundle JSONs and/or markdown digests into one multi-day bundle.
  render          Render Issue Bundle JSON using any built-in mode ('brief', 'editorial', 'in-depth').
  build           One-shot ingest + render pipeline.
  themes          List available built-in reading modes/themes.
  validate        Validate an Issue Bundle JSON file against v1.0/v1.1 schema.
  init-profile    Create or merge updates into a local personalization profile (~/.config/broadsheet/profile.json).
  profile         Inspect the active local personalization profile (`profile show`).
  catchup-window  Figure out the catch-up window since your last check-in.
  filter-digested Split candidate external source IDs (e.g., Gmail IDs) into new vs already digested locally.
  mark-digested   Record hashed external source IDs locally (zero Gmail mutations; useful on quiet windows).
  mark-seen       Record URL hashes, digested source hashes, and Story Arc updates from an Issue Bundle.
  save            Save a story from an Issue Bundle into local reading memory.
  recall          Search past stories, saved stories, and bi-temporal Story Arcs in local memory.
  arcs            List, match, alias, or add updates to Story Arcs in local memory.
  memory-context  Get depth-adaptive memory slice (brief, editorial, go-deeper, in-depth).
  memory-export   Export local reading memory as JSON.
  memory-import   Import a JSON reading-memory snapshot into SQLite (`--merge` or `--replace`).
  memory-clear    Delete local reading memory (~/.config/broadsheet/memory.db).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.clean import drop_redirect_links  # noqa: E402
from core.editor import lint_bundle  # noqa: E402
from core.memory import (  # noqa: E402
    clear_memory,
    clear_story_history,
    drop_seen_stories,
    export_memory_json,
    filter_undigested_sources,
    filter_unseen_urls,
    get_hot_arc_roster,
    get_issue_memory_context,
    get_recent_headlines,
    get_story_go_deeper_context,
    import_memory_json,
    list_story_arcs,
    load_memory,
    mark_edition_seen,
    mark_sources_digested,
    match_story_arc,
    recall_memory,
    register_arc_aliases,
    save_dispatch,
    upsert_story_arc,
)
from core.profile import (  # noqa: E402
    compute_catchup_window,
    load_profile,
    profile_exists,
    resolve_profile_path,
    update_last_seen,
    write_profile_template,
)
from core.sanitize import SKIP_REASONS, clean_since, clean_skipped  # noqa: E402
from core.schema import build_bundle, validate_bundle  # noqa: E402
from ingest.gemini_share_adapter import ingest_gemini_share  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import NothingNewError, ingest_rss  # noqa: E402
from render.engine import list_themes, render_bundle  # noqa: E402

_ISO_DATE_IN_NAME_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})")


def _collect_source_ids(source_ids: list[str] | None, source_ids_file: str | None) -> list[str]:
    """Collect external source IDs from repeatable flags and/or a file ('-' for stdin)."""
    out: list[str] = []
    for raw in source_ids or []:
        for part in str(raw).replace(",", "\n").splitlines():
            sid = part.strip()
            if sid:
                out.append(sid)
    if source_ids_file:
        text = sys.stdin.read() if source_ids_file == "-" else Path(source_ids_file).read_text(encoding="utf-8")
        for part in text.replace(",", "\n").splitlines():
            sid = part.strip()
            if sid:
                out.append(sid)
    return out


def _collate_inputs(
    inputs: list[str],
    *,
    publication: str,
    subtitle: str,
    reader_lens: str,
    source_kind: str = "markdown",
) -> dict:
    """Collate multiple Issue Bundle JSONs and/or markdown digests into one multi-day bundle."""
    if not inputs:
        raise SystemExit("Error: provide at least one Issue Bundle JSON or markdown file to collate.")

    collected_editions: list[tuple[int, dict]] = []
    merged_arcs: dict = {}
    detected_pub = publication
    detected_sub = subtitle
    detected_lens = reader_lens
    detected_kind = source_kind

    for idx, raw_path in enumerate(inputs):
        p = Path(raw_path)
        if not p.exists():
            raise SystemExit(f"Error: input file not found: {raw_path}")
        text = p.read_text(encoding="utf-8")
        if p.suffix.lower() == ".json":
            data = json.loads(text)
            errors = validate_bundle(data)
            if errors:
                raise SystemExit(f"Error: invalid Issue Bundle '{raw_path}': {'; '.join(errors)}")
            if not detected_pub and data.get("publication"):
                detected_pub = str(data["publication"])
            if not detected_sub and data.get("subtitle"):
                detected_sub = str(data["subtitle"])
            if not detected_lens and data.get("reader_lens"):
                detected_lens = str(data["reader_lens"])
            if data.get("source_kind"):
                detected_kind = str(data["source_kind"])
            if isinstance(data.get("arcs"), dict):
                merged_arcs.update(data["arcs"])
            for ed in data.get("editions") or []:
                collected_editions.append((idx, dict(ed)))
        else:
            date_match = _ISO_DATE_IN_NAME_RE.search(p.name)
            ts_iso = date_match.group(1) if date_match else None
            b = ingest_markdown(
                text,
                issue_number=idx + 1,
                timestamp_iso=ts_iso,
                publication=detected_pub,
                subtitle=detected_sub,
                reader_lens=detected_lens,
                source_kind=detected_kind or "markdown",
            )
            for ed in b.get("editions") or []:
                collected_editions.append((idx, dict(ed)))

    # Sort newest-first by date_iso (stable tie-breaker by input order reversed)
    collected_editions.sort(
        key=lambda pair: (str(pair[1].get("date_iso") or ""), pair[0]),
        reverse=True,
    )
    total = len(collected_editions)
    editions_out: list[dict] = []
    for pos, (_idx, ed) in enumerate(collected_editions):
        ed_copy = dict(ed)
        ed_copy["issue_number"] = total - pos
        editions_out.append(ed_copy)

    return build_bundle(
        editions=editions_out,
        publication=detected_pub,
        subtitle=detected_sub,
        reader_lens=detected_lens,
        source_kind=detected_kind or "markdown",
        arcs=merged_arcs or None,
    )


def _run_ingest(args: argparse.Namespace, profile: dict) -> dict:
    """Read the sources, then finish and check the issue the way the MCP server does."""
    since = clean_since(args.since)
    if args.since and not since:
        raise SystemExit("Error: --since must be a past ISO-8601 time, such as 2026-12-26T18:00:00Z.")
    skipped: list[dict[str, str]] = []
    if args.skipped:
        try:
            raw = json.loads(Path(args.skipped).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"Error: could not read --skipped file: {exc}") from None
        skipped = clean_skipped(raw)
        if raw and not skipped:
            raise SystemExit(
                f'Error: --skipped needs a list like [{{"title": "...", "reason": "..."}}]. Reasons: {", ".join(SKIP_REASONS)}.'
            )

    bundle, warnings = drop_redirect_links(_read_sources(args, profile))
    if bundle["editions"]:
        if since:
            bundle["editions"][0]["since"] = since
        if skipped:
            bundle["editions"][0]["skipped"] = skipped
    # Feed items are raw material, so the writing checks apply only to a written digest.
    if args.source_type == "markdown":
        warnings += lint_bundle(bundle, hot_roster=get_hot_arc_roster(memory_path=args.memory))["warnings"]
    for warning in warnings:
        print(f"Check: {warning}", file=sys.stderr)
    return bundle


def _read_sources(args: argparse.Namespace, profile: dict) -> dict:
    publication = args.title or profile["publication"]
    subtitle = args.subtitle or profile["subtitle"]
    reader_lens = args.lens or profile["reader_lens"]

    if args.source_type == "markdown":
        if not args.sources:
            raise SystemExit("Error: provide a markdown file path or '-' for stdin.")
        if len(args.sources) > 1:
            return _collate_inputs(
                args.sources,
                publication=publication,
                subtitle=subtitle,
                reader_lens=reader_lens,
                source_kind=args.source_kind or "markdown",
            )
        src = args.sources[0]
        md = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        bundle = ingest_markdown(
            md,
            issue_number=args.issue_number,
            timestamp_iso=args.date,
            publication=publication,
            subtitle=subtitle,
            reader_lens=reader_lens,
            source_kind=args.source_kind or "markdown",
        )
        if not args.since_last_seen:
            return bundle
        bundle, dropped = drop_seen_stories(bundle, memory_path=args.memory)
        if dropped:
            print(f"Left out {len(dropped)} already-read: " + "; ".join(dropped), file=sys.stderr)
            if not any(ed["stories"] for ed in bundle["editions"]):
                # Same contract as a quiet RSS run: exit 0 and write nothing.
                print("Little has changed: you have already read every story here.", file=sys.stderr)
                raise SystemExit(0)
        return bundle

    if args.source_type == "gemini-share":
        src = args.sources[0] if args.sources else profile.get("gemini_share_url")
        if not src:
            raise SystemExit(
                "Error: provide a Gemini share URL/HTML file or set 'gemini_share_url' in your profile."
            )
        count = args.count or int(profile.get("issue_count") or 5)
        return ingest_gemini_share(
            src,
            count=count,
            publication=publication,
            subtitle=subtitle,
            reader_lens=reader_lens,
        )

    if args.source_type == "rss":
        feeds = args.sources or list(profile.get("rss_feeds") or [])
        if not feeds:
            raise SystemExit("Error: provide one or more RSS/Atom URLs/files or set 'rss_feeds' in your profile.")
        since_hours = args.since_hours
        since_last_seen = bool(getattr(args, "since_last_seen", False))
        memory_path = getattr(args, "memory", None)
        if since_hours is None and since_last_seen:
            mem = load_memory(memory_path)
            window = compute_catchup_window(profile, memory_last_seen=mem.get("last_seen_at", ""))
            since_hours = int(window["since_hours"])
        seen_url_filter = (
            (lambda urls: set(filter_unseen_urls(urls, memory_path=memory_path)["unseen"]))
            if since_last_seen
            else None
        )
        try:
            return ingest_rss(
                feeds,
                max_stories=args.max_stories,
                since_hours=since_hours,
                issue_number=args.issue_number,
                publication=publication,
                subtitle=subtitle,
                reader_lens=reader_lens,
                timezone=args.timezone,
                seen_url_filter=seen_url_filter,
            )
        except NothingNewError as quiet:
            # A quiet period is a normal result: exit 0, and keep stdout clean for JSON.
            print(quiet, file=sys.stderr)
            raise SystemExit(0) from None
        except (OSError, ValueError) as exc:
            raise SystemExit(f"Error: {exc}") from None

    raise SystemExit(f"Unsupported source type: {args.source_type}")


def _add_ingest_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--from",
        dest="source_type",
        required=True,
        choices=["markdown", "rss", "gemini-share"],
        help="Content ingestion adapter to use.",
    )
    p.add_argument("sources", nargs="*", help="Input path(s), URL(s), or '-' for stdin.")
    p.add_argument("--profile", help="Optional path to a personalization profile JSON.")
    p.add_argument("--memory", help="Optional path to a local reading memory JSON.")
    p.add_argument("--title", help="Override masthead publication title.")
    p.add_argument("--subtitle", help="Override masthead editorial subtitle.")
    p.add_argument("--lens", help="Override 'Why It Matters' reader lens label.")
    p.add_argument("--issue-number", type=int, default=1, help="Issue number (default: 1).")
    p.add_argument("--date", help="ISO date/timestamp (e.g. 2026-12-22).")
    p.add_argument("--count", type=int, help="Number of editions to extract (gemini-share).")
    p.add_argument("--max-stories", type=int, default=8, help="Max items for RSS ingestion (default: 8).")
    p.add_argument("--since-hours", type=int, help="Filter RSS items newer than N hours.")
    p.add_argument("--timezone", help="Optional IANA publication timezone for RSS edition dates (e.g. America/Los_Angeles).")
    p.add_argument(
        "--since-last-seen",
        action="store_true",
        help="Leave out stories you have already read. For RSS, also cover the time since your last visit.",
    )
    p.add_argument("--source-kind", help="Optional source_kind tag (e.g., gmail, markdown).")
    p.add_argument("--since", help="Start of the period you checked, as an ISO-8601 UTC time. The page shows it.")
    p.add_argument(
        "--skipped",
        help=f"JSON file listing what you read and left out, each with a title and a reason ({', '.join(SKIP_REASONS)}).",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="broadsheet",
        description="Broadsheet — modular newsletter/feed ingestion, reading memory, and magazine renderer.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ingest
    p_ing = sub.add_parser("ingest", help="Ingest content into Issue Bundle JSON v1.1.")
    _add_ingest_args(p_ing)
    p_ing.add_argument("-o", "--output", help="Output JSON file path (default: stdout).")

    # collate
    p_col = sub.add_parser(
        "collate",
        help="Collate multiple daily Issue Bundle JSONs and/or markdown digests into one multi-day bundle.",
    )
    p_col.add_argument("inputs", nargs="+", help="Paths to daily Issue Bundle JSON and/or markdown digest files.")
    p_col.add_argument("-o", "--output", help="Output collated JSON file path (default: stdout).")
    p_col.add_argument("--profile", help="Optional personalization profile JSON.")
    p_col.add_argument("--title", help="Override masthead publication title.")
    p_col.add_argument("--subtitle", help="Override masthead editorial subtitle.")
    p_col.add_argument("--lens", help="Override reader lens label.")
    p_col.add_argument("--source-kind", help="Optional source_kind tag (e.g., gmail, markdown).")

    # render
    p_ren = sub.add_parser("render", help="Render Issue Bundle JSON into standalone HTML.")
    p_ren.add_argument("input", help="Path to Issue Bundle JSON (or '-' for stdin).")
    p_ren.add_argument("-o", "--output", required=True, help="Output HTML file path.")
    p_ren.add_argument("--profile", help="Optional personalization profile JSON.")
    p_ren.add_argument("--memory", help="Optional local reading memory DB/JSON path for Story Arc projection.")
    p_ren.add_argument(
        "--no-memory",
        action="store_true",
        help="Disable auto-loading local memory.db when projecting Story Arc timelines.",
    )
    p_ren.add_argument("--theme", help="Reading mode/theme under assets/themes/ (default from profile or editorial).")
    p_ren.add_argument("--theme-dir", help="Custom theme directory path (overrides --theme).")
    p_ren.add_argument(
        "--target",
        choices=["antigravity", "browser"],
        default="antigravity",
        help="CSS token mode: 'antigravity' (host-injected tokens) or 'browser' (standalone OS light/dark tokens).",
    )
    p_ren.add_argument(
        "--offline",
        action="store_true",
        help="Produce 100% self-contained HTML with zero external scripts, fonts, or stylesheets.",
    )
    p_ren.add_argument("--title", help="Override publication masthead title at render time.")
    p_ren.add_argument("--subtitle", help="Override publication subtitle at render time.")
    p_ren.add_argument("--lens", help="Override reader lens label at render time.")

    # build
    p_bld = sub.add_parser("build", help="One-shot ingest + render into standalone HTML.")
    _add_ingest_args(p_bld)
    p_bld.add_argument("-o", "--output", required=True, help="Output HTML file path.")
    p_bld.add_argument(
        "--no-memory",
        action="store_true",
        help="Disable auto-loading local memory.db when projecting Story Arc timelines.",
    )
    p_bld.add_argument("--theme", help="Reading mode/theme under assets/themes/ (default from profile or editorial).")
    p_bld.add_argument("--theme-dir", help="Custom theme directory path (overrides --theme).")
    p_bld.add_argument(
        "--target",
        choices=["antigravity", "browser"],
        default="antigravity",
        help="CSS token mode: 'antigravity' (host-injected tokens) or 'browser' (standalone OS light/dark tokens).",
    )
    p_bld.add_argument(
        "--offline",
        action="store_true",
        help="Produce 100% self-contained HTML with zero external scripts, fonts, or stylesheets.",
    )
    p_bld.add_argument("--save-json", help="Optionally save intermediate Issue Bundle JSON.")

    # themes
    sub.add_parser("themes", help="List available built-in reading modes/themes.")

    # validate
    p_val = sub.add_parser("validate", help="Validate an Issue Bundle JSON file.")
    p_val.add_argument("input", help="Path to Issue Bundle JSON file.")

    # init-profile
    p_prof = sub.add_parser(
        "init-profile",
        help="Create or merge updates into a local Broadsheet personalization profile.",
    )
    p_prof.add_argument(
        "-o",
        "--output",
        default=str(Path.home() / ".config" / "broadsheet" / "profile.json"),
        help="Target profile JSON path (default: ~/.config/broadsheet/profile.json).",
    )
    p_prof.add_argument("--publication", help="Custom masthead title (e.g., 'THE MORNING DISPATCH').")
    p_prof.add_argument("--subtitle", help="Custom masthead subtitle.")
    p_prof.add_argument("--lens", help="Custom reader lens (e.g., 'Product Leader Lens').")
    p_prof.add_argument("--theme", help="Default reading mode ('brief', 'editorial', or 'in-depth').")
    p_prof.add_argument("--gmail-query", help="Custom read-only Gmail search query (e.g., 'label:Newsletters').")
    p_prof.add_argument(
        "--priority-source",
        action="append",
        dest="priority_sources",
        help="Priority newsletter or publication name (repeatable; publication names only, never email addresses).",
    )
    p_prof.add_argument(
        "--digested-label",
        help="Deprecated (legacy only): Broadsheet keeps Gmail read-only and tracks digested items locally in memory.db.",
    )
    p_prof.add_argument("--gemini-share-url", help="Optional personal Gemini shared digest URL.")
    p_prof.add_argument("--rss-feed", action="append", dest="rss_feeds", help="RSS/Atom feed URL (repeatable).")
    p_prof.add_argument(
        "--story-history",
        choices=["on", "off"],
        help="Keep past stories for search (default: on). 'off' also deletes the ones kept.",
    )
    p_prof.add_argument(
        "--reset",
        action="store_true",
        help="Overwrite an existing profile from defaults instead of merging.",
    )

    # profile
    p_profile = sub.add_parser("profile", help="Inspect the active local Broadsheet profile.")
    prof_sub = p_profile.add_subparsers(dest="profile_command", required=True)
    p_prof_show = prof_sub.add_parser("show", help="Show resolved profile settings and file path.")
    p_prof_show.add_argument("--profile", help="Optional personalization profile JSON path.")
    p_prof_show.add_argument("--json", action="store_true", help="Output structured JSON.")

    # catchup-window
    p_cw = sub.add_parser("catchup-window", help="Figure out the catch-up window since your last check-in.")
    p_cw.add_argument("--profile", help="Optional personalization profile JSON path.")
    p_cw.add_argument("--memory", help="Optional local memory JSON path.")
    p_cw.add_argument("--json", action="store_true", help="Output structured JSON.")

    # filter-digested
    p_fd = sub.add_parser(
        "filter-digested",
        help="Filter candidate external source IDs (e.g., Gmail IDs) into new vs already digested locally.",
    )
    p_fd.add_argument(
        "--source-id",
        action="append",
        dest="source_ids",
        help="Candidate external source/message/thread ID (repeatable or comma-separated).",
    )
    p_fd.add_argument(
        "--source-ids-file",
        help="Optional file containing newline- or comma-separated source IDs ('-' for stdin).",
    )
    p_fd.add_argument("--source-kind", default="gmail", help="Source namespace (default: gmail).")
    p_fd.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_fd.add_argument("--json", action="store_true", help="Output structured JSON.")

    # mark-digested
    p_md = sub.add_parser(
        "mark-digested",
        help="Record one-way hashes of processed external source IDs locally (zero Gmail mutations).",
    )
    p_md.add_argument(
        "--source-id",
        action="append",
        dest="source_ids",
        help="Processed external source/message/thread ID (repeatable or comma-separated).",
    )
    p_md.add_argument(
        "--source-ids-file",
        help="Optional file containing newline- or comma-separated source IDs ('-' for stdin).",
    )
    p_md.add_argument("--source-kind", default="gmail", help="Source namespace (default: gmail).")
    p_md.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_md.add_argument("--profile", help="Optional personalization profile JSON path.")
    p_md.add_argument("--timestamp", help="Optional ISO-8601 timestamp override.")
    p_md.add_argument(
        "--advance-window",
        action="store_true",
        help="Also advance last_seen_at (useful after a quiet window with only promos/repeats).",
    )

    # mark-seen
    p_ms = sub.add_parser("mark-seen", help="Record an issue as read: its links, digested source hashes, and save Story Arc updates.")
    p_ms.add_argument("input", help="Path to Issue Bundle JSON file.")
    p_ms.add_argument("--profile", help="Optional personalization profile JSON path.")
    p_ms.add_argument("--memory", help="Optional local memory JSON path.")
    p_ms.add_argument("--timestamp", help="Optional ISO-8601 timestamp override.")
    p_ms.add_argument(
        "--source-id",
        action="append",
        dest="source_ids",
        help="Processed external source/message/thread ID to hash locally (repeatable or comma-separated).",
    )
    p_ms.add_argument(
        "--source-ids-file",
        help="Optional file containing newline- or comma-separated source IDs ('-' for stdin).",
    )
    p_ms.add_argument("--source-kind", default="gmail", help="Source namespace for --source-id (default: gmail).")

    # save
    p_save = sub.add_parser("save", help="Save a story from an Issue Bundle into local reading memory.")
    p_save.add_argument("input", help="Path to Issue Bundle JSON file.")
    p_save.add_argument("--story", type=int, required=True, help="Story number to save.")
    p_save.add_argument("--tag", action="append", dest="tags", help="Optional tag (repeatable).")
    p_save.add_argument("--arc", help="Optional Story Arc title to associate.")
    p_save.add_argument("--memory", help="Optional local memory JSON path.")

    # recall
    p_rec = sub.add_parser("recall", help="Search saved dispatches and bi-temporal Story Arcs.")
    p_rec.add_argument("query", nargs="*", help="Search query words.")
    p_rec.add_argument("--kind", choices=["all", "saved", "arcs", "delivered"], default="all", help="Memory record type.")
    p_rec.add_argument("--from", dest="date_from", default="", help="Earliest issue date for past stories (YYYY-MM-DD).")
    p_rec.add_argument("--to", dest="date_to", default="", help="Latest issue date for past stories (YYYY-MM-DD).")
    p_rec.add_argument("--as-of", dest="as_of", default="", help="Optional YYYY-MM-DD bi-temporal cutoff date.")
    p_rec.add_argument("--mode", choices=["auto", "current", "as_of", "reversal"], default="auto", help="Temporal ranking mode.")
    p_rec.add_argument("--limit", type=int, default=10, help="Max results per section.")
    p_rec.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_rec.add_argument("--json", action="store_true", help="Output structured JSON.")

    # arcs
    p_arcs = sub.add_parser("arcs", help="List, match, alias, or update living Story Arcs.")
    arcs_sub = p_arcs.add_subparsers(dest="arcs_command", required=True)

    p_arcs_list = arcs_sub.add_parser("list", help="List tracked Story Arcs.")
    p_arcs_list.add_argument("--status", choices=["active", "dormant", "resolved", "archived", "all"], default="active")
    p_arcs_list.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_arcs_list.add_argument("--json", action="store_true", help="Output structured JSON.")

    p_arcs_add = arcs_sub.add_parser("add", help="Create or add a milestone to a Story Arc.")
    p_arcs_add.add_argument("--title", required=True, help="Story Arc title.")
    p_arcs_add.add_argument("--headline", default="", help="Milestone headline.")
    p_arcs_add.add_argument("--delta", default="", help="What changed in this milestone.")
    p_arcs_add.add_argument("--url", action="append", dest="urls", help="Canonical source URL (repeatable).")
    p_arcs_add.add_argument("--rubric", default="", help="Optional beat/rubric label.")
    p_arcs_add.add_argument("--date", default="", help="Milestone date (YYYY-MM-DD).")
    p_arcs_add.add_argument("--kind", choices=["origin", "update", "reversal", "resolution"], default="update")
    p_arcs_add.add_argument("--entity", action="append", dest="entities", help="Stakeholder/system entity (repeatable).")
    p_arcs_add.add_argument("--alias", action="append", dest="aliases", help="Alternate arc title/phrase (repeatable).")
    p_arcs_add.add_argument("--status", choices=["active", "dormant", "resolved", "archived"], default="active")
    p_arcs_add.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_arcs_add.add_argument("--json", action="store_true", help="Output structured JSON.")

    p_arcs_match = arcs_sub.add_parser("match", help="Match an incoming story against active & dormant Story Arcs.")
    p_arcs_match.add_argument("--headline", required=True, help="Candidate story headline.")
    p_arcs_match.add_argument("--text", default="", help="Candidate summary/delta text.")
    p_arcs_match.add_argument("--entity", action="append", dest="entities", help="Entity/stakeholder (repeatable).")
    p_arcs_match.add_argument("--rubric", default="", help="Optional beat/rubric label.")
    p_arcs_match.add_argument("--date", default="", help="Optional ISO date/timestamp override.")
    p_arcs_match.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_arcs_match.add_argument("--json", action="store_true", help="Output structured JSON.")

    p_arcs_alias = arcs_sub.add_parser("alias", help="Register alternate titles/phrases for an existing Story Arc.")
    p_arcs_alias.add_argument("--arc-id", required=True, dest="arc_id", help="Target arc_id.")
    p_arcs_alias.add_argument("--alias", action="append", dest="aliases", required=True, help="Alias phrase (repeatable).")
    p_arcs_alias.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_arcs_alias.add_argument("--json", action="store_true", help="Output structured JSON.")

    # memory-context
    p_mctx = sub.add_parser("memory-context", help="Fetch depth-adaptive memory slice (Brief -> Editorial -> Go Deeper).")
    p_mctx.add_argument("--depth", choices=["brief", "editorial", "go-deeper", "in-depth"], default="editorial")
    p_mctx.add_argument("--arc", action="append", dest="arcs", help="Matched arc_id (repeatable).")
    p_mctx.add_argument("--headline", default="", help="Single-story headline for non-arc Go Deeper.")
    p_mctx.add_argument("--entity", action="append", dest="entities", help="Entity for non-arc Go Deeper (repeatable).")
    p_mctx.add_argument("--query", default="", help="Optional query hint for Go Deeper.")
    p_mctx.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_mctx.add_argument("--json", action="store_true", help="Output structured JSON.")

    # memory-export
    p_mexp = sub.add_parser("memory-export", help="Export local reading memory as JSON.")
    p_mexp.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_mexp.add_argument("-o", "--output", help="Optional file path to write JSON export.")

    # memory-import
    p_mimp = sub.add_parser(
        "memory-import",
        help="Import a JSON reading-memory snapshot into SQLite (`--merge` or `--replace`).",
    )
    p_mimp.add_argument("input", help="Path to exported memory JSON snapshot (or '-' for stdin).")
    mode_group = p_mimp.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--merge",
        action="store_true",
        help="Merge snapshot into existing memory without discarding local history (default).",
    )
    mode_group.add_argument(
        "--replace",
        action="store_true",
        help="Replace existing memory tables with snapshot contents.",
    )
    p_mimp.add_argument("--memory", help="Optional local memory DB/JSON path.")
    p_mimp.add_argument("--json", action="store_true", help="Output structured JSON.")

    # memory-clear
    p_clr = sub.add_parser("memory-clear", help="Delete local reading memory DB (~/.config/broadsheet/memory.db).")
    p_clr.add_argument("--memory", help="Optional local memory DB/JSON path.")

    args = parser.parse_args(argv)

    if args.command == "themes":
        for meta in list_themes():
            print(f"{meta['id']:16s}  {meta.get('displayName', meta['id'])} — {meta.get('description', '')}")
        return 0

    if args.command == "validate":
        data = json.loads(Path(args.input).read_text(encoding="utf-8"))
        errors = validate_bundle(data)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print(f"Valid Issue Bundle v{data['schema_version']} ({len(data['editions'])} edition(s)).")
        return 0

    if args.command == "init-profile":
        overrides = {
            "publication": args.publication,
            "subtitle": args.subtitle,
            "reader_lens": args.lens,
            "theme": args.theme,
            "gmail_query": args.gmail_query,
            "priority_sources": args.priority_sources,
            "digested_label": args.digested_label,
            "gemini_share_url": args.gemini_share_url,
            "rss_feeds": args.rss_feeds,
            "story_history": None if args.story_history is None else args.story_history == "on",
        }
        try:
            written = write_profile_template(
                Path(args.output),
                overrides=overrides,
                merge=not args.reset,
            )
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if args.story_history == "off":
            clear_story_history()
        print(f"Saved Broadsheet personalization profile -> {written}")
        return 0

    if args.command == "profile":
        if args.profile_command == "show":
            resolved_path = resolve_profile_path(args.profile)
            profile = load_profile(args.profile)
            payload = {
                "profile_configured": resolved_path is not None,
                "profile_path": str(resolved_path) if resolved_path is not None else "",
                "profile": profile,
            }
            if args.json:
                print(json.dumps(payload, indent=2, ensure_ascii=False))
            else:
                if resolved_path is not None:
                    print(f"Profile path: {resolved_path}")
                else:
                    print("Profile path: (not configured yet — using defaults)")
                print(f"Publication: {profile.get('publication') or ''}")
                print(f"Reader lens: {profile.get('reader_lens') or ''}")
                print(f"Theme: {profile.get('theme') or 'editorial'}")
                print(f"Gmail query: {profile.get('gmail_query') or ''}")
                ps = list(profile.get("priority_sources") or [])
                if ps:
                    print("Priority sources: " + ", ".join(ps))
                print(f"Last seen: {profile.get('last_seen_at') or '(first check-in)'}")
            return 0

    if args.command == "catchup-window":
        profile = load_profile(args.profile)
        mem = load_memory(args.memory)
        window = compute_catchup_window(profile, memory_last_seen=mem.get("last_seen_at", ""))
        hot_roster = get_hot_arc_roster(memory_path=args.memory)
        active_arcs = [a["title"] for a in hot_roster]
        configured = profile_exists(args.profile)
        priority_sources = list(profile.get("priority_sources") or [])
        payload = {
            **window,
            "profile_configured": configured,
            "reader_lens": profile.get("reader_lens") or "",
            "publication": profile.get("publication") or "",
            "theme": profile.get("theme") or "editorial",
            "priority_sources": priority_sources,
            "active_arcs": active_arcs,
            "hot_roster": hot_roster,
            "recent_headlines": get_recent_headlines(memory_path=args.memory),
        }
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"Window: {payload['window_label']} (since_hours={payload['since_hours']}, days={payload['days']})")
            print(f"Issue style: {payload['issue_style']}")
            print(f"Profile configured: {'yes' if configured else 'no (using defaults)'}")
            print(f"Gmail query: {payload['gmail_query']}")
            if payload["reader_lens"]:
                print(f"Reader lens: {payload['reader_lens']}")
            if priority_sources:
                print("Priority sources: " + ", ".join(priority_sources))
            print(f"Last seen: {payload['last_seen_at'] or '(first check-in)'}")
            if active_arcs:
                print(f"Active arcs ({len(active_arcs)}): " + "; ".join(active_arcs))
        return 0

    if args.command == "filter-digested":
        source_ids = _collect_source_ids(args.source_ids, args.source_ids_file)
        res = filter_undigested_sources(
            source_ids,
            source_kind=args.source_kind,
            memory_path=args.memory,
        )
        payload = {
            "source_kind": args.source_kind,
            "total": len(res["new"]) + len(res["already_digested"]),
            "new": res["new"],
            "already_digested": res["already_digested"],
        }
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"New ({len(res['new'])}): " + (", ".join(res["new"]) if res["new"] else "(none)"))
            print(
                f"Already digested ({len(res['already_digested'])}): "
                + (", ".join(res["already_digested"]) if res["already_digested"] else "(none)")
            )
        return 0

    if args.command == "mark-digested":
        source_ids = _collect_source_ids(args.source_ids, args.source_ids_file)
        result = mark_sources_digested(
            source_ids,
            source_kind=args.source_kind,
            memory_path=args.memory,
            timestamp_iso=args.timestamp,
            advance_last_seen=bool(args.advance_window),
        )
        if args.advance_window and result.get("last_seen_at"):
            prof_path = Path(args.profile).expanduser() if args.profile else None
            updated_prof, _ = update_last_seen(prof_path, timestamp_iso=result["last_seen_at"])
            if updated_prof is not None:
                result["profile_updated"] = str(updated_prof)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.command == "mark-seen":
        bundle = json.loads(Path(args.input).read_text(encoding="utf-8"))
        errors = validate_bundle(bundle)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        source_ids = _collect_source_ids(args.source_ids, args.source_ids_file)
        result = mark_edition_seen(
            bundle,
            memory_path=args.memory,
            timestamp_iso=args.timestamp,
            source_ids=source_ids or None,
            source_kind=args.source_kind,
            keep_history=load_profile(args.profile).get("story_history") is not False,
        )
        prof_path = Path(args.profile).expanduser() if args.profile else None
        updated_prof, _ = update_last_seen(prof_path, timestamp_iso=result["last_seen_at"])
        if updated_prof is not None:
            result["profile_updated"] = str(updated_prof)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.command == "save":
        bundle = json.loads(Path(args.input).read_text(encoding="utf-8"))
        errors = validate_bundle(bundle)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        ed = bundle["editions"][0]
        match = next((s for s in ed.get("stories") or [] if int(s.get("number") or 0) == args.story), None)
        if match is None:
            print(f"ERROR: Story #{args.story} not found in {args.input}.", file=sys.stderr)
            return 1
        record = save_dispatch(
            match,
            issue_date=str(ed.get("date_iso") or ""),
            tags=args.tags,
            arc_title=args.arc or "",
            memory_path=args.memory,
        )
        print(json.dumps(record, indent=2, ensure_ascii=False))
        return 0

    if args.command == "recall":
        query = " ".join(args.query).strip()
        hits = recall_memory(
            query,
            kind=args.kind,
            as_of_date=args.as_of or None,
            mode=args.mode,
            limit=args.limit,
            memory_path=args.memory,
            date_from=args.date_from,
            date_to=args.date_to,
        )
        if args.json:
            print(json.dumps(hits, indent=2, ensure_ascii=False))
        else:
            saved = hits["saved_dispatches"]
            arcs = hits["story_arcs"]
            delivered = hits["delivered_stories"]
            if not saved and not arcs and not delivered:
                print("No matching stories or Story Arcs found.")
                return 0
            if saved:
                print(f"Saved Dispatches ({len(saved)}):")
                for item in saved:
                    print(f"- [{item.get('issue_date', '')}] {item.get('headline', '')}")
                    if item.get("tldr"):
                        print(f"  {item['tldr']}")
                    for src in item.get("sources") or []:
                        print(f"  Source: {src.get('label', '')} ({src.get('url', '')})")
            if delivered:
                print(f"Past Stories ({len(delivered)}):")
                for item in delivered:
                    print(f"- [{item['issue_date']}] {item['headline']}")
                    if item.get("tldr"):
                        print(f"  {item['tldr']}")
                    for src in item.get("sources") or []:
                        print(f"  Source: {src['label']} ({src['url']})")
            if arcs:
                print(f"Story Arcs ({len(arcs)}):")
                for arc in arcs:
                    print(f"- {arc.get('title', '')} [{arc.get('status', 'active')}] ({len(arc.get('milestones') or [])} milestone(s))")
                    for m in (arc.get("milestones") or [])[-3:]:
                        print(f"  * [{m.get('date', '')}] {m.get('headline', '')}")
        return 0

    if args.command == "arcs":
        if args.arcs_command == "list":
            arcs = list_story_arcs(status=args.status, memory_path=args.memory)
            if args.json:
                print(json.dumps({"story_arcs": arcs}, indent=2, ensure_ascii=False))
            elif not arcs:
                print("No Story Arcs tracked yet.")
            else:
                for arc in arcs:
                    print(f"- {arc['title']} [{arc.get('status', 'active')}] ({len(arc.get('milestones') or [])} milestone(s))")
            return 0
        if args.arcs_command == "add":
            sources = [{"url": u, "label": u} for u in (args.urls or [])]
            arc = upsert_story_arc(
                args.title,
                milestone_headline=args.headline,
                delta=args.delta,
                sources=sources,
                rubric=args.rubric,
                date_iso=args.date,
                status=args.status,
                kind=args.kind,
                entities=args.entities,
                aliases=args.aliases,
                memory_path=args.memory,
            )
            if args.json:
                print(json.dumps(arc, indent=2, ensure_ascii=False))
            else:
                print(f"Updated Story Arc '{arc['title']}' ({len(arc.get('milestones') or [])} milestone(s)).")
            return 0
        if args.arcs_command == "match":
            res = match_story_arc(
                headline=args.headline,
                text=args.text,
                entities=args.entities,
                rubric=args.rubric,
                as_of_iso=args.date or None,
                memory_path=args.memory,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
        if args.arcs_command == "alias":
            ok = register_arc_aliases(args.arc_id, args.aliases, memory_path=args.memory)
            if args.json:
                print(json.dumps({"arc_id": args.arc_id, "updated": ok}))
            else:
                print(f"Updated aliases for '{args.arc_id}'." if ok else f"Arc '{args.arc_id}' not found.")
            return 0 if ok else 1

    if args.command == "memory-context":
        if args.depth == "go-deeper":
            arc_id = args.arcs[0] if args.arcs else None
            ctx = get_story_go_deeper_context(
                arc_id=arc_id,
                headline=args.headline,
                entities=args.entities,
                query=args.query,
                memory_path=args.memory,
            )
        else:
            ctx = get_issue_memory_context(
                depth=args.depth,
                matched_arc_ids=args.arcs or [],
                memory_path=args.memory,
            )
        print(json.dumps(ctx, indent=2, ensure_ascii=False))
        return 0

    if args.command == "memory-export":
        data = export_memory_json(args.memory)
        rendered = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            out_p = Path(args.output)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(rendered, encoding="utf-8")
            print(f"Exported reading memory -> {out_p}")
        else:
            print(rendered, end="")
        return 0

    if args.command == "memory-import":
        raw_text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        try:
            snapshot = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            print(f"ERROR: invalid JSON snapshot: {exc}", file=sys.stderr)
            return 1
        mode = "replace" if args.replace else "merge"
        try:
            summary = import_memory_json(snapshot, mode=mode, memory_path=args.memory)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(summary, indent=2, ensure_ascii=False))
        else:
            print(
                f"Imported reading memory ({summary['mode']}): "
                f"{summary['arcs_imported']} arc(s), "
                f"{summary['milestones_imported']} milestone(s), "
                f"{summary['seen_urls_imported']} seen URL(s), "
                f"{summary['digested_sources_imported']} digested source(s), "
                f"{summary['saved_dispatches_imported']} saved dispatch(es)."
            )
        return 0

    if args.command == "memory-clear":
        removed = clear_memory(args.memory)
        print("Cleared local reading memory." if removed else "No local reading memory file found.")
        return 0

    profile = load_profile(getattr(args, "profile", None))

    if args.command == "ingest":
        bundle = _run_ingest(args, profile)
        out_json = json.dumps(bundle, indent=2, ensure_ascii=False)
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(out_json + "\n", encoding="utf-8")
            print(f"Ingested {len(bundle['editions'])} edition(s) -> {out_path}", file=sys.stderr)
        else:
            print(out_json)
        return 0

    if args.command == "collate":
        bundle = _collate_inputs(
            args.inputs,
            publication=args.title or profile["publication"],
            subtitle=args.subtitle or profile["subtitle"],
            reader_lens=args.lens or profile["reader_lens"],
            source_kind=args.source_kind or "markdown",
        )
        out_json = json.dumps(bundle, indent=2, ensure_ascii=False)
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(out_json + "\n", encoding="utf-8")
            print(f"Collated {len(bundle['editions'])} edition(s) -> {out_path}", file=sys.stderr)
        else:
            print(out_json)
        return 0

    if args.command == "render":
        raw = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        bundle = json.loads(raw)
        errors = validate_bundle(bundle)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        theme = args.theme or profile.get("theme") or "editorial"
        html_out = render_bundle(
            bundle,
            theme_name=theme,
            theme_dir=args.theme_dir,
            target=args.target,
            offline=args.offline,
            publication_override=args.title,
            subtitle_override=args.subtitle,
            lens_override=args.lens,
            memory_path=args.memory,
            auto_memory=not args.no_memory,
        )
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_out, encoding="utf-8")
        print(f"Rendered {len(bundle['editions'])} edition(s) with mode '{theme}' ({args.target}) -> {out_path}", file=sys.stderr)
        return 0

    if args.command == "build":
        bundle = _run_ingest(args, profile)
        if args.save_json:
            jp = Path(args.save_json)
            jp.parent.mkdir(parents=True, exist_ok=True)
            jp.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        theme = args.theme or profile.get("theme") or "editorial"
        html_out = render_bundle(
            bundle,
            theme_name=theme,
            theme_dir=args.theme_dir,
            target=args.target,
            offline=args.offline,
            memory_path=getattr(args, "memory", None),
            auto_memory=not args.no_memory,
        )
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_out, encoding="utf-8")
        print(f"Built {len(bundle['editions'])} edition(s) with mode '{theme}' ({args.target}) -> {out_path}", file=sys.stderr)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
