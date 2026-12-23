#!/usr/bin/env python3
"""Broadsheet CLI — decoupled content ingestion and pluggable magazine rendering.

Commands:
  ingest        Convert markdown, RSS/Atom, or Gemini share URLs into Issue Bundle JSON.
  render        Render Issue Bundle JSON using any theme under assets/themes/.
  build         One-shot ingest + render pipeline.
  themes        List available visual themes.
  validate      Validate an Issue Bundle JSON file against v1.0 schema.
  init-profile  Create or update a local personalization profile (~/.config/broadsheet/profile.json).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.profile import load_profile, write_profile_template  # noqa: E402
from core.schema import validate_bundle  # noqa: E402
from ingest.gemini_share_adapter import ingest_gemini_share  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import ingest_rss  # noqa: E402
from render.engine import list_themes, render_bundle  # noqa: E402


def _run_ingest(args: argparse.Namespace, profile: dict) -> dict:
    publication = args.title or profile["publication"]
    subtitle = args.subtitle or profile["subtitle"]
    reader_lens = args.lens or profile["reader_lens"]

    if args.source_type == "markdown":
        if not args.sources:
            raise SystemExit("Error: provide a markdown file path or '-' for stdin.")
        src = args.sources[0]
        md = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        return ingest_markdown(
            md,
            issue_number=args.issue_number,
            timestamp_iso=args.date,
            publication=publication,
            subtitle=subtitle,
            reader_lens=reader_lens,
            source_kind=args.source_kind or "markdown",
        )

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
        return ingest_rss(
            feeds,
            max_stories=args.max_stories,
            since_hours=args.since_hours,
            issue_number=args.issue_number,
            publication=publication,
            subtitle=subtitle,
            reader_lens=reader_lens,
            timezone=args.timezone,
        )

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
    p.add_argument("--title", help="Override masthead publication title.")
    p.add_argument("--subtitle", help="Override masthead editorial subtitle.")
    p.add_argument("--lens", help="Override 'Why It Matters' reader lens label.")
    p.add_argument("--issue-number", type=int, default=1, help="Issue number (default: 1).")
    p.add_argument("--date", help="ISO date/timestamp (e.g. 2026-12-22).")
    p.add_argument("--count", type=int, help="Number of editions to extract (gemini-share).")
    p.add_argument("--max-stories", type=int, default=8, help="Max items for RSS ingestion (default: 8).")
    p.add_argument("--since-hours", type=int, help="Filter RSS items newer than N hours.")
    p.add_argument("--timezone", help="Optional IANA publication timezone for RSS edition dates (e.g. America/Los_Angeles).")
    p.add_argument("--source-kind", help="Optional source_kind tag (e.g., gmail, markdown).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="broadsheet",
        description="Broadsheet — modular newsletter/feed ingestion and print-inspired magazine renderer.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ingest
    p_ing = sub.add_parser("ingest", help="Ingest content into Issue Bundle JSON v1.0.")
    _add_ingest_args(p_ing)
    p_ing.add_argument("-o", "--output", help="Output JSON file path (default: stdout).")

    # render
    p_ren = sub.add_parser("render", help="Render Issue Bundle JSON into standalone HTML.")
    p_ren.add_argument("input", help="Path to Issue Bundle JSON (or '-' for stdin).")
    p_ren.add_argument("-o", "--output", required=True, help="Output HTML file path.")
    p_ren.add_argument("--profile", help="Optional personalization profile JSON.")
    p_ren.add_argument("--theme", help="Theme name under assets/themes/ (default from profile or editorial).")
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
    p_bld.add_argument("--theme", help="Theme name under assets/themes/ (default from profile or editorial).")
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
    sub.add_parser("themes", help="List available built-in visual themes.")

    # validate
    p_val = sub.add_parser("validate", help="Validate an Issue Bundle JSON file.")
    p_val.add_argument("input", help="Path to Issue Bundle JSON file.")

    # init-profile
    p_prof = sub.add_parser("init-profile", help="Create or update a local Broadsheet personalization profile.")
    p_prof.add_argument(
        "-o",
        "--output",
        default=str(Path.home() / ".config" / "broadsheet" / "profile.json"),
        help="Target profile JSON path (default: ~/.config/broadsheet/profile.json).",
    )
    p_prof.add_argument("--publication", help="Custom masthead title (e.g., 'THE MORNING DISPATCH').")
    p_prof.add_argument("--subtitle", help="Custom masthead subtitle.")
    p_prof.add_argument("--lens", help="Custom reader lens (e.g., 'Product Leader Lens').")
    p_prof.add_argument("--theme", help="Default visual theme ('editorial' or 'minimal-brief').")
    p_prof.add_argument("--gmail-query", help="Custom Gmail search query (e.g., 'label:Newsletters newer_than:2d').")
    p_prof.add_argument("--digested-label", help="Optional Gmail label applied after digesting threads.")
    p_prof.add_argument("--gemini-share-url", help="Optional personal Gemini shared digest URL.")
    p_prof.add_argument("--rss-feed", action="append", dest="rss_feeds", help="RSS/Atom feed URL (repeatable).")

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
            "digested_label": args.digested_label,
            "gemini_share_url": args.gemini_share_url,
            "rss_feeds": args.rss_feeds,
        }
        written = write_profile_template(Path(args.output), overrides=overrides)
        print(f"Saved Broadsheet personalization profile -> {written}")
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
        )
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_out, encoding="utf-8")
        print(f"Rendered {len(bundle['editions'])} edition(s) with theme '{theme}' ({args.target}) -> {out_path}", file=sys.stderr)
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
        )
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_out, encoding="utf-8")
        print(f"Built {len(bundle['editions'])} edition(s) with theme '{theme}' ({args.target}) -> {out_path}", file=sys.stderr)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
