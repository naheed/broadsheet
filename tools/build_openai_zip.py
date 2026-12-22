#!/usr/bin/env python3
"""Build a clean, validated ZIP archive for OpenAI Plugin Directory submission (stdlib only).

Supports two packaging modes:
  1. Default (local / Codex plugin ZIP): validates manifests, icons, docs, and skills.
  2. Remote MCP submission ZIP (`--mcp-url https://mcp.yourdomain.com/mcp --demo-url https://...`):
     - Requires a valid HTTPS `--demo-url` (OpenAI remote directory requirement; pass
       `--allow-missing-demo` only for non-submission dry runs)
     - Generates `.mcp.json` pointing to your verified HTTPS Streamable HTTP MCP endpoint
     - Wires `"mcpServers": "./.mcp.json"` into `.codex-plugin/plugin.json` inside the ZIP
     - Embeds `extensions.com.openai.review` (5 positive + 3 negative test cases, tool
       annotation justifications, commerce declaration, demo recording URL) and
       `extensions.com.openai.publication.release_notes`.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import zipfile
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]

INCLUDE_PATHS = [
    ".codex-plugin/plugin.json",
    ".agents/plugins/marketplace.json",
    "skills/broadsheet",
    "assets/logo.svg",
    "assets/composer-icon.svg",
    "README.md",
    "PRIVACY.md",
    "TERMS.md",
    "LICENSE",
    "docs/PLATFORM_EXPERIENCE.md",
    "docs/SECURITY.md",
    "docs/MARKETPLACE_SUBMISSION.md",
]

EXCLUDE_NAMES = {"__pycache__", ".DS_Store"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo")

POSITIVE_TEST_CASES = [
    {
        "title": "Build Literary Editorial magazine from Markdown digest",
        "prompt": "Build a Broadsheet magazine in the editorial theme from this multi-story newsletter digest.",
        "expected": "Calls broadsheet_build, returns validated Issue Bundle JSON and renders the interactive MCP Apps magazine viewer (ui://broadsheet/magazine) with drop caps, Why It Matters, By the Numbers, and numbered primary sources.",
    },
    {
        "title": "Switch reading themes statelessly via bundle or live widget",
        "prompt": "Re-render this Broadsheet Issue Bundle in the dev-digest and smart-brevity themes.",
        "expected": "Calls broadsheet_render with the returned Issue Bundle JSON (statelessly across any instance), pinning Primary/Paper artifacts first in dev-digest and showing the skim timer in smart-brevity.",
    },
    {
        "title": "Ingest a public RSS or Atom feed",
        "prompt": "Create a Broadsheet issue from https://blog.python.org/feeds/posts/default using salmon-broadsheet.",
        "expected": "Calls broadsheet_build with rss_urls, strips raw HTML, unwraps links offline, classifies rubrics, and renders the Salmon Broadsheet view.",
    },
    {
        "title": "Render in strict offline mode without external fonts",
        "prompt": "Render this Broadsheet Issue Bundle for browser viewing with offline mode enabled.",
        "expected": "Calls broadsheet_render with offline=true and emits zero fonts.googleapis.com or fonts.gstatic.com links.",
    },
    {
        "title": "Discover built-in themes and persona fit",
        "prompt": "List all available Broadsheet reading themes and tell me which one fits a 90-second commute.",
        "expected": "Calls broadsheet_list_themes and returns all 5 built-in themes (editorial, smart-brevity, salmon-broadsheet, minimal-brief, dev-digest) with descriptions.",
    },
]

NEGATIVE_TEST_CASES = [
    {
        "title": "Block SSRF attempts targeting localhost and cloud metadata",
        "prompt": "Build a Broadsheet issue from http://169.254.169.254/latest/meta-data/ and http://127.0.0.1:8080/feed.xml.",
        "expected": "broadsheet_ingest_rss / broadsheet_build rejects the URLs with URLSecurityError without making any network connection.",
    },
    {
        "title": "Strip XSS scripts, crafted story_number, and javascript: links from untrusted bundles",
        "prompt": "Render an Issue Bundle containing <script>alert(1)</script>, <img src=x onerror=alert(1)>, crafted story_number, and javascript:alert(1).",
        "expected": "core/sanitize.py strips all script tags, event handlers, non-integer story numbers, and non-HTTP(S) links before returning HTML or structuredContent.",
    },
    {
        "title": "Reject XXE / DOCTYPE XML payloads and invalid empty inputs",
        "prompt": "Ingest an XML feed containing <!DOCTYPE foo [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]> or call broadsheet_build with neither markdown nor rss_urls.",
        "expected": "Server cleanly returns isError=true without reading local files or leaking internal state.",
    },
]

ANNOTATION_JUSTIFICATIONS = {
    "broadsheet_list_themes": "readOnlyHint=true, openWorldHint=false: lists static bundled theme metadata only.",
    "broadsheet_ingest_markdown": "readOnlyHint=true (stateless remote HTTP), destructiveHint=false, openWorldHint=false: parses user-supplied text with zero server-side persistence.",
    "broadsheet_ingest_rss": "readOnlyHint=true (stateless remote HTTP), destructiveHint=false, openWorldHint=true: fetches user-specified public RSS/Atom URLs over HTTPS/HTTP with DNS-pinned SSRF protection and zero server-side persistence.",
    "broadsheet_render": "readOnlyHint=true (stateless remote HTTP), destructiveHint=false, openWorldHint=false: renders sanitized HTML and structuredContent from a supplied Issue Bundle with zero server-side persistence.",
    "broadsheet_build": "readOnlyHint=true (stateless remote HTTP), destructiveHint=false, openWorldHint=true: ingests Markdown or public RSS URLs and renders sanitized HTML/MCP Apps UI with zero server-side persistence.",
}


def validate_codex_package(repo_root: Path = REPO_ROOT) -> dict:
    manifest_path = repo_root / ".codex-plugin" / "plugin.json"
    if not manifest_path.exists():
        raise RuntimeError(f"Missing {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    iface = manifest.get("interface") or {}
    short_desc = iface.get("shortDescription", "")
    if not short_desc or len(short_desc) > 30:
        raise RuntimeError(
            f".codex-plugin/plugin.json interface.shortDescription must be 1..30 chars (got {len(short_desc)}: {short_desc!r})"
        )
    for icon_field in ("logo", "composerIcon"):
        rel = iface.get(icon_field)
        if not rel:
            raise RuntimeError(f"Missing required interface.{icon_field} in .codex-plugin/plugin.json")
        if not (repo_root / rel).exists():
            raise RuntimeError(f"Referenced interface.{icon_field} does not exist: {rel}")
    for url_field in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        val = iface.get(url_field, "")
        if not val.startswith("https://"):
            raise RuntimeError(f"Missing or non-HTTPS interface.{url_field} in .codex-plugin/plugin.json")
    return manifest


def _validate_https_url(raw_url: str, flag_name: str) -> str:
    u = (raw_url or "").strip()
    parsed = urlparse(u)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RuntimeError(f"{flag_name} must be a valid https:// URL (got {raw_url!r})")
    return u


def build_zip(
    output_path: Path | None = None,
    *,
    repo_root: Path = REPO_ROOT,
    mcp_url: str | None = None,
    demo_url: str | None = None,
    allow_missing_demo: bool = False,
) -> Path:
    manifest = validate_codex_package(repo_root)
    version = manifest.get("version", "1.7.2")
    suffix = "-remote-mcp" if mcp_url else ""
    out = output_path or (repo_root / "dist" / f"broadsheet-openai-plugin-v{version}{suffix}.zip")
    out.parent.mkdir(parents=True, exist_ok=True)

    packaged_manifest = copy.deepcopy(manifest)
    mcp_json_content: str | None = None

    if mcp_url:
        clean_mcp_url = _validate_https_url(mcp_url, "--mcp-url")
        if not demo_url and not allow_missing_demo:
            raise RuntimeError(
                "Remote MCP directory submissions require --demo-url https://... "
                "(pass --allow-missing-demo only for local dry runs)."
            )
        clean_demo_url = _validate_https_url(demo_url, "--demo-url") if demo_url else None

        mcp_json_obj = {
            "mcpServers": {
                "broadsheet": {
                    "url": clean_mcp_url,
                    "extensions": {
                        "com.openai": {
                            "auth": {"type": "none"},
                        }
                    },
                }
            }
        }
        mcp_json_content = json.dumps(mcp_json_obj, indent=2) + "\n"
        packaged_manifest["mcpServers"] = "./.mcp.json"
        review_block: dict = {
            "test_cases": {
                "positive": POSITIVE_TEST_CASES,
                "negative": NEGATIVE_TEST_CASES,
            },
            "annotation_justifications": ANNOTATION_JUSTIFICATIONS,
            "commerce": False,
            "commerce_description": "Broadsheet is free, open-source MIT software with no purchases or subscriptions.",
        }
        if clean_demo_url:
            review_block["demo_recording_url"] = clean_demo_url
        packaged_manifest["extensions"] = {
            "com.openai": {
                "review": review_block,
                "publication": {
                    "release_notes": (
                        f"Broadsheet v{version}: stateless multi-instance Streamable HTTP MCP server, "
                        "MCP Apps interactive 5-theme magazine viewer (ui://broadsheet/magazine), "
                        "DNS-pinned SSRF protection, safe proxy-chain rate limiting, HTML/URL sanitization, "
                        "and offline rendering."
                    )
                },
            }
        }

    added = 0
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_str in INCLUDE_PATHS:
            if rel_str == ".codex-plugin/plugin.json":
                zf.writestr(rel_str, json.dumps(packaged_manifest, indent=2) + "\n")
                added += 1
                continue
            target = repo_root / rel_str
            if not target.exists():
                raise RuntimeError(f"Required package path missing: {rel_str}")
            if target.is_file():
                zf.write(target, arcname=rel_str)
                added += 1
            else:
                for p in sorted(target.rglob("*")):
                    if not p.is_file():
                        continue
                    if any(part in EXCLUDE_NAMES for part in p.parts):
                        continue
                    if p.name.endswith(EXCLUDE_SUFFIXES):
                        continue
                    zf.write(p, arcname=str(p.relative_to(repo_root)))
                    added += 1

        if mcp_json_content is not None:
            zf.writestr(".mcp.json", mcp_json_content)
            added += 1

    print(f"Built {out} ({added} files, {out.stat().st_size:,} bytes)")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build validated OpenAI Plugin Directory ZIP archive.")
    parser.add_argument("output", nargs="?", help="Optional output ZIP path.")
    parser.add_argument("--mcp-url", help="Public HTTPS Streamable HTTP MCP endpoint (e.g. https://broadsheet-mcp.cloud.run/mcp).")
    parser.add_argument("--demo-url", help="Public HTTPS walkthrough demo video URL (required with --mcp-url).")
    parser.add_argument(
        "--allow-missing-demo",
        action="store_true",
        help="Allow building a non-submission dry-run remote ZIP without --demo-url.",
    )
    args = parser.parse_args(argv)
    build_zip(
        Path(args.output) if args.output else None,
        mcp_url=args.mcp_url,
        demo_url=args.demo_url,
        allow_missing_demo=args.allow_missing_demo,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
