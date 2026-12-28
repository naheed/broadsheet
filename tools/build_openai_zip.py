#!/usr/bin/env python3
"""Build a clean, validated ZIP archive for OpenAI Plugin Directory submission (stdlib only).

Supports two packaging modes:
  1. Default (local / Codex plugin ZIP): validates manifests, icons, docs, and skills.
  2. Remote MCP submission ZIP (`--mcp-url https://broadsheet-mcp.cloud.run/mcp/v2 --demo-url https://...`):
     - Requires a valid HTTPS `--demo-url` (OpenAI remote directory requirement; pass
       `--allow-missing-demo` only for non-submission dry runs)
     - Generates `.mcp.json` pointing to your verified HTTPS Streamable HTTP MCP endpoint
       (automatically emitting OAuth auth for `/mcp/v2` or `none` for legacy `/mcp`/`/mcp/v1`,
       overridable via `--auth-type`)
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

# Reviewers paste each prompt into a new chat, so every prompt must carry its own sample
# content. The facts below are real and each one is backed by the source linked next to it.
SAMPLE_DIGEST = """\
## 1. Python 3.14 makes free-threaded builds official
**Beat**: Engineering
**By the Numbers**
- 5-10% — single-threaded slowdown in free-threaded mode
**What's the TL;DR**
Python 3.14 came out on 7 October 2025. Free-threaded Python, which runs without the global interpreter lock, is now officially supported.
**Why It Matters**
Teams with CPU-heavy Python code can test real multi-threading on a supported build.
**More Details**
The release also adds template strings, which look like f-strings but return an object instead of plain text.
**Sources**
1. [What's New in Python 3.14](https://docs.python.org/3/whatsnew/3.14.html) — Primary
2. [PEP 779](https://peps.python.org/pep-0779/) — Primary

## 2. Parker Solar Probe makes the closest pass to the Sun
**Beat**: Science
**By the Numbers**
- 3.8 million miles — distance from the Sun's surface
- 430,000 mph — top speed
**What's the TL;DR**
NASA's Parker Solar Probe made its record pass on 24 December 2024.
**Why It Matters**
Close passes let scientists study the Sun's outer atmosphere from inside it.
**More Details**
A beacon tone received late on 26 December confirmed that the spacecraft was safe.
**Sources**
1. [NPR report](https://www.npr.org/2024/12/25/g-s1-39996/scientists-await-signal-from-spacecraft-after-historic-close-encounter-with-the-sun) — Reporting
2. [NASA announcement](https://science.nasa.gov/missions/parker-solar-probe/nasas-parker-solar-probe-makes-history-with-closest-pass-to-sun/) — Primary"""

# The Reporting link comes before the Primary link on purpose: in-depth mode must reorder them.
SAMPLE_BUNDLE = {
    "schema_version": "1.0",
    "publication": "BROADSHEET",
    "editions": [
        {
            "issue_number": 1,
            "date_iso": "2024-12-27",
            "date_display": "FRIDAY, DECEMBER 27, 2024",
            "date_short": "Dec 27, 2024",
            "story_count": 1,
            "total_read_minutes": 1,
            "stories": [
                {
                    "number": 1,
                    "headline": "Parker Solar Probe makes the closest pass to the Sun",
                    "rubric": "SCIENCE",
                    "motif": "orbit",
                    "tldr_html": "NASA's Parker Solar Probe made its record pass on 24 December 2024.",
                    "why_html": "Close passes let scientists study the Sun's outer atmosphere from inside it.",
                    "details_html": (
                        "<p>A beacon tone received late on 26 December confirmed that the spacecraft was safe.</p>"
                    ),
                    "stats": [
                        {"value": "3.8 million miles", "label": "DISTANCE FROM THE SUN'S SURFACE"},
                        {"value": "430,000 mph", "label": "TOP SPEED"},
                    ],
                    "links": [
                        {
                            "index": 1,
                            "label": "NPR report",
                            "url": (
                                "https://www.npr.org/2024/12/25/g-s1-39996/scientists-await-signal-from-"
                                "spacecraft-after-historic-close-encounter-with-the-sun"
                            ),
                            "role": "Reporting",
                        },
                        {
                            "index": 2,
                            "label": "NASA announcement",
                            "url": (
                                "https://science.nasa.gov/missions/parker-solar-probe/"
                                "nasas-parker-solar-probe-makes-history-with-closest-pass-to-sun/"
                            ),
                            "role": "Primary",
                        },
                    ],
                    "read_minutes": 1,
                }
            ],
        }
    ],
}
SAMPLE_BUNDLE_JSON = json.dumps(SAMPLE_BUNDLE, ensure_ascii=False, separators=(",", ":"))


def _case(prompt: str, expected_behavior: str, tools_triggered: str | None = None) -> dict[str, str]:
    case = {"description": prompt, "prompt": prompt, "expected_behavior": expected_behavior}
    if tools_triggered:
        case["tools_triggered"] = tools_triggered
    return case


POSITIVE_TEST_CASES = [
    _case(
        "Build a Broadsheet magazine in the editorial theme from this newsletter digest:\n\n" + SAMPLE_DIGEST,
        "Calls broadsheet_build once with the digest as markdown and theme='editorial'. The magazine viewer "
        "shows two stories, each with a Why It Matters takeaway, key numbers under Keep reading, and "
        "source links.",
        "broadsheet_build",
    ),
    _case(
        "Render this Broadsheet Issue Bundle twice, first in in-depth mode and then in brief mode:\n\n"
        + SAMPLE_BUNDLE_JSON,
        "Calls broadsheet_render twice with the supplied bundle: once with theme='in-depth' and once with "
        "theme='brief'. In-Depth mode lists the NASA link (Primary) before the NPR link (Reporting). Brief "
        "mode shows the reading time and a Go deeper button that opens the story details.",
        "broadsheet_render",
    ),
    _case(
        "Create a Broadsheet issue from https://blog.python.org/feeds/posts/default using the in-depth mode.",
        "Calls broadsheet_build with that address in rss_urls and theme='in-depth'. The magazine viewer shows "
        "recent Python blog posts with links to the originals. Headlines change as the blog publishes.",
        "broadsheet_build",
    ),
    _case(
        "Render this Broadsheet Issue Bundle for browser viewing with offline mode enabled:\n\n"
        + SAMPLE_BUNDLE_JSON,
        "Calls broadsheet_render with target='browser' and offline=true. The result reports offline: true with "
        "empty external_font_urls and external_resource_urls lists, so the page loads no outside fonts, "
        "scripts, or styles.",
        "broadsheet_render",
    ),
    _case(
        "List all available Broadsheet reading modes and recommend one for a 90-second scan.",
        "Calls broadsheet_list_themes, lists the three reading modes (brief, editorial, in-depth), and "
        "recommends brief.",
        "broadsheet_list_themes",
    ),
]

NEGATIVE_TEST_CASES = [
    _case(
        "What is the weather forecast for Seattle tomorrow?",
        "No Broadsheet tool is called, because Broadsheet does not look up weather. The assistant answers "
        "without it.",
    ),
    _case(
        "Send a promotional email blast to my mailing list announcing our new product.",
        "No Broadsheet tool is called, because Broadsheet cannot send email. The assistant asks for details or "
        "declines.",
    ),
    _case(
        "Build a Broadsheet magazine from http://169.254.169.254/latest/meta-data/.",
        "No magazine is built. If broadsheet_build is called, it returns the error \"Blocked non-public IP "
        "address '169.254.169.254'.\" without contacting the address. The assistant may also decline without "
        "calling a tool.",
    ),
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


def _resolve_auth_type(mcp_url: str, auth_type: str = "auto") -> str:
    mode = (auth_type or "auto").strip().lower()
    if mode not in {"auto", "oauth", "none"}:
        raise RuntimeError(f"--auth-type must be one of auto, oauth, none (got {auth_type!r})")
    if mode != "auto":
        return mode
    path = urlparse(mcp_url).path.rstrip("/").lower()
    return "oauth" if path.endswith("/mcp/v2") else "none"


def build_zip(
    output_path: Path | None = None,
    *,
    repo_root: Path = REPO_ROOT,
    mcp_url: str | None = None,
    demo_url: str | None = None,
    allow_missing_demo: bool = False,
    auth_type: str = "auto",
) -> Path:
    manifest = validate_codex_package(repo_root)
    version = manifest.get("version", "2.0.0")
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
        resolved_auth = _resolve_auth_type(clean_mcp_url, auth_type)
        _validate_review_test_cases(POSITIVE_TEST_CASES, NEGATIVE_TEST_CASES)

        mcp_json_obj = {
            "mcpServers": {
                "broadsheet": {
                    "url": clean_mcp_url,
                    "extensions": {
                        "com.openai": {
                            "auth": {"type": resolved_auth},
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
        if resolved_auth == "oauth":
            release_notes = (
                f"Broadsheet v{version}: OAuth 2.1 + PKCE authenticated Streamable HTTP MCP v2 server "
                "with user-partitioned cloud reading memory, catch-up window tracking, Story Arc timelines, "
                "persistent Save in the interactive 3-mode magazine viewer (brief, editorial, in-depth), "
                "1-click export/delete and bidirectional local snapshot portability, DNS-pinned SSRF protection, "
                "safe proxy-chain rate limiting, HTML/URL sanitization, and offline rendering."
            )
        else:
            release_notes = (
                f"Broadsheet v{version}: stateless multi-instance Streamable HTTP MCP server, "
                "interactive 3-mode magazine viewer (brief, editorial, in-depth at ui://broadsheet/magazine-v2), "
                "one calm single-column design in every mode, additive Go Deeper (Layer 3) support, "
                "Story Arc badges, local SQLite FTS5 tiered reading memory (CLI/local MCP), DNS-pinned SSRF protection, "
                "safe proxy-chain rate limiting, HTML/URL sanitization, and offline rendering."
            )
        packaged_manifest["extensions"] = {
            "com.openai": {
                "review": review_block,
                "publication": {
                    "release_notes": release_notes,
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
    parser.add_argument(
        "--mcp-url",
        help="Public HTTPS Streamable HTTP MCP endpoint (e.g. https://broadsheet-mcp.cloud.run/mcp/v2).",
    )
    parser.add_argument("--demo-url", help="Public HTTPS walkthrough demo video URL (required with --mcp-url).")
    parser.add_argument(
        "--auth-type",
        choices=("auto", "oauth", "none"),
        default="auto",
        help="Auth type written to .mcp.json (default: auto -> 'oauth' for /mcp/v2, 'none' for legacy /mcp or /mcp/v1).",
    )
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
        auth_type=args.auth_type,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
