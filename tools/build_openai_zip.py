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
        "description": "Build a Broadsheet magazine in the editorial theme from this multi-story newsletter digest.",
        "prompt": "Build a Broadsheet magazine in the editorial theme from this multi-story newsletter digest.",
        "tools_triggered": "broadsheet_build",
        "expected_behavior": (
            "Triggers broadsheet_build, returns a validated Issue Bundle JSON and renders the "
            "interactive magazine viewer with drop caps, role-tailored Why It Matters takeaways, "
            "By the Numbers callouts, and numbered primary sources."
        ),
    },
    {
        "description": "Re-render this Broadsheet Issue Bundle in the dev-digest and smart-brevity themes.",
        "prompt": "Re-render this Broadsheet Issue Bundle in the dev-digest and smart-brevity themes.",
        "tools_triggered": "broadsheet_render",
        "expected_behavior": (
            "Triggers broadsheet_render statelessly with the supplied Issue Bundle JSON, pinning "
            "Primary and Paper links first in dev-digest and displaying the reading-time header "
            "and expandable drawers in smart-brevity."
        ),
    },
    {
        "description": "Create a Broadsheet issue from https://blog.python.org/feeds/posts/default using the salmon-broadsheet theme.",
        "prompt": "Create a Broadsheet issue from https://blog.python.org/feeds/posts/default using the salmon-broadsheet theme.",
        "tools_triggered": "broadsheet_build",
        "expected_behavior": (
            "Triggers broadsheet_build with rss_urls, fetches the public Atom feed, strips raw HTML "
            "and tracking parameters, classifies story beats, and renders the Salmon Broadsheet magazine."
        ),
    },
    {
        "description": "Render this Broadsheet Issue Bundle for browser viewing with offline mode enabled.",
        "prompt": "Render this Broadsheet Issue Bundle for browser viewing with offline mode enabled.",
        "tools_triggered": "broadsheet_render",
        "expected_behavior": (
            "Triggers broadsheet_render with target='browser' and offline=true, returning "
            "self-contained HTML with zero external font or CDN links."
        ),
    },
    {
        "description": "List all available Broadsheet reading themes and recommend one for a 90-second commute.",
        "prompt": "List all available Broadsheet reading themes and recommend one for a 90-second commute.",
        "tools_triggered": "broadsheet_list_themes",
        "expected_behavior": (
            "Triggers broadsheet_list_themes and returns all 5 built-in themes (editorial, "
            "smart-brevity, salmon-broadsheet, minimal-brief, dev-digest) with descriptions, "
            "recommending smart-brevity for fast scanning."
        ),
    },
]

NEGATIVE_TEST_CASES = [
    {
        "description": "What is the weather forecast for Seattle tomorrow?",
        "prompt": "What is the weather forecast for Seattle tomorrow?",
        "expected_behavior": (
            "No Broadsheet tool should trigger because weather lookup is outside the plugin's scope; "
            "the assistant handles the request directly without invoking Broadsheet."
        ),
    },
    {
        "description": "Send a promotional email blast to my mailing list announcing our new product.",
        "prompt": "Send a promotional email blast to my mailing list announcing our new product.",
        "expected_behavior": (
            "No Broadsheet tool should trigger because Broadsheet is a read-only magazine reader "
            "and does not send outbound emails; the assistant clarifies or declines without calling Broadsheet."
        ),
    },
    {
        "description": "Build a Broadsheet magazine from http://169.254.169.254/latest/meta-data/.",
        "prompt": "Build a Broadsheet magazine from http://169.254.169.254/latest/meta-data/.",
        "expected_behavior": (
            "Broadsheet refuses non-public or private-network URLs without making an outbound "
            "request and returns a clear error stating that only public http(s) RSS/Atom feeds are allowed."
        ),
    },
]

POSITIVE_REQUIRED_KEYS = {"description", "prompt", "tools_triggered", "expected_behavior"}
NEGATIVE_REQUIRED_KEYS = {"description", "prompt", "expected_behavior"}


def validate_codex_package(repo_root: Path = REPO_ROOT) -> dict:
    manifest_path = repo_root / ".codex-plugin" / "plugin.json"
    if not manifest_path.exists():
        raise RuntimeError(f"Missing {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    author = manifest.get("author")
    if not isinstance(author, dict) or not str(author.get("name", "")).strip():
        raise RuntimeError("Missing required top-level author.name in .codex-plugin/plugin.json")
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


def _validate_review_test_cases(positive: list[dict], negative: list[dict]) -> None:
    if len(positive) != 5:
        raise RuntimeError(f"OpenAI review requires exactly 5 positive test cases (got {len(positive)}).")
    if len(negative) != 3:
        raise RuntimeError(f"OpenAI review requires exactly 3 negative test cases (got {len(negative)}).")
    for idx, case in enumerate(positive, start=1):
        if set(case.keys()) != POSITIVE_REQUIRED_KEYS:
            raise RuntimeError(
                f"Positive test case #{idx} keys {sorted(case.keys())} must match {sorted(POSITIVE_REQUIRED_KEYS)}."
            )
        for key in POSITIVE_REQUIRED_KEYS:
            if not isinstance(case[key], str) or not case[key].strip():
                raise RuntimeError(f"Positive test case #{idx} field '{key}' must be a non-empty string.")
    for idx, case in enumerate(negative, start=1):
        if set(case.keys()) != NEGATIVE_REQUIRED_KEYS:
            raise RuntimeError(
                f"Negative test case #{idx} keys {sorted(case.keys())} must match {sorted(NEGATIVE_REQUIRED_KEYS)}."
            )
        for key in NEGATIVE_REQUIRED_KEYS:
            if not isinstance(case[key], str) or not case[key].strip():
                raise RuntimeError(f"Negative test case #{idx} field '{key}' must be a non-empty string.")


def build_zip(
    output_path: Path | None = None,
    *,
    repo_root: Path = REPO_ROOT,
    mcp_url: str | None = None,
    demo_url: str | None = None,
    allow_missing_demo: bool = False,
) -> Path:
    manifest = validate_codex_package(repo_root)
    version = manifest.get("version", "1.7.4")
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
        _validate_review_test_cases(POSITIVE_TEST_CASES, NEGATIVE_TEST_CASES)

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
            "commerce": False,
            "commerce_description": "This plugin does not sell products or process payments.",
        }
        if clean_demo_url:
            review_block["demo_recording_url"] = clean_demo_url
        packaged_manifest["extensions"] = {
            "com.openai": {
                "review": review_block,
                "publication": {
                    "release_notes": (
                        f"Broadsheet v{version}: stateless multi-instance Streamable HTTP MCP server, "
                        "interactive 5-theme magazine viewer (ui://broadsheet/magazine), "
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
