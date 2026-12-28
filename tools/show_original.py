#!/usr/bin/env python3
"""Show what an assistant sent for an issue beside the page that Broadsheet makes from it.

The page is made again with the code in this checkout, so it also shows how a design change looks on a real issue.
Originals can hold passages from a reader's emails. Open another reader's only when they ask you to.

Usage (uses gcloud auth print-access-token or GOOGLE_OAUTH_ACCESS_TOKEN):
  python3 tools/show_original.py --project <GCP_PROJECT_ID> --uid <READER_UID>
  python3 tools/show_original.py --project <GCP_PROJECT_ID> --uid <READER_UID> --id <ORIGINAL_ID> -o /tmp/original.html

From a file with the result of `broadsheet_recall(original_id=...)`:
  python3 tools/show_original.py --file original.json -o /tmp/original.html
"""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "broadsheet" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.cloud_memory import FirestoreMemoryStore, MetadataTokenProvider, RestFirestoreClient  # noqa: E402
from core.sanitize import sanitize_bundle_for_render  # noqa: E402
from render.engine import render_bundle  # noqa: E402

STYLE = """
body{margin:0;font:15px/1.5 system-ui,sans-serif;color-scheme:light dark}
main{display:grid;grid-template-columns:1fr 1fr;height:100vh}
section{overflow:auto;padding:16px;box-sizing:border-box}
section+section{padding:0;border-left:1px solid #8886}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 ui-monospace,monospace}
iframe{width:100%;height:100%;border:0;display:block}
"""


def _block(title: str, value: Any, *, is_open: bool = False) -> str:
    # A raw "\\n" is hard to read, so show line breaks as they were sent.
    text = json.dumps(value, ensure_ascii=False, indent=2).replace("\\n", "\n")
    return (
        f"<details{' open' if is_open else ''}><summary>{html.escape(title)}</summary>"
        f"<pre>{html.escape(text)}</pre></details>"
    )


def compare_page(original: dict[str, Any]) -> str:
    details = {k: v for k, v in original.items() if k not in ("received", "fetched", "presented")}
    left = [_block("Details", details), _block("What the assistant sent", original.get("received"), is_open=True)]
    if original.get("fetched"):
        left.append(_block("What the server fetched from the feeds", original["fetched"]))
    right = "<p>No issue was shown.</p>"
    if original.get("presented"):
        issue = sanitize_bundle_for_render(original["presented"])
        issue_page = render_bundle(issue, target="browser", offline=True)
        right = f'<iframe title="What the reader saw" sandbox="allow-scripts" srcdoc="{html.escape(issue_page)}"></iframe>'
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Original and issue</title>'
        f"<style>{STYLE}</style><main><section>{''.join(left)}</section><section>{right}</section></main></html>"
    )


def _open_store(project: str, database: str) -> FirestoreMemoryStore:
    token = os.environ.get("GOOGLE_OAUTH_ACCESS_TOKEN", "").strip()
    if not token:
        token = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
    provider = MetadataTokenProvider(static_token=token)
    return FirestoreMemoryStore(RestFirestoreClient(project, database, token_provider=provider))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--file", help="A saved result of broadsheet_recall(original_id=...)")
    parser.add_argument("--project")
    parser.add_argument("--database", default="broadsheet-db")
    parser.add_argument("--uid")
    parser.add_argument("--id", help="Leave out to list the newest originals")
    parser.add_argument("-o", "--output", default="original.html")
    args = parser.parse_args(argv)

    if args.file:
        loaded = json.loads(Path(args.file).read_text(encoding="utf-8"))
        original = loaded.get("original", loaded)
    elif args.project and args.uid:
        store = _open_store(args.project, args.database)
        if not args.id:
            print(json.dumps(store.list_originals(args.uid, limit=50), ensure_ascii=False, indent=2))
            return 0
        original = store.get_original(args.uid, args.id)
    else:
        parser.error("Give --file, or --project and --uid.")
    Path(args.output).write_text(compare_page(original), encoding="utf-8", errors="replace")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
