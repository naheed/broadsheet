#!/usr/bin/env python3
"""Build a clean, validated ZIP archive for OpenAI Plugin Directory submission (stdlib only).

Supports two packaging modes:
  1. Default (local / Codex plugin ZIP): validates manifests, icons, docs, and skills.
  2. Remote MCP submission ZIP (`--mcp-url https://broadsheet-mcp.cloud.run/mcp/v2 --demo-url https://...`):
     - Uses the Agent Plugins layout, which OpenAI recommends for new packages: `plugin.json` and
       `mcp.json` at the root, with OpenAI's settings under `extensions.com.openai`
     - Holds only what the directory needs: those two files, icons, license, and the
       hosted-server skill from `openai-plugin/`
     - Requires a valid HTTPS `--demo-url` (pass `--allow-missing-demo` only for dry runs)
     - Writes the server address and its OAuth endpoints to `mcp.json`
     - Embeds `extensions.com.openai.review` (5 positive and 3 negative test cases, commerce
       declaration, demo recording URL) and `extensions.com.openai.publication.release_notes`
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
AGENT_PLUGINS_SCHEMAS = "https://agent-plugins.org/schemas/1.0.0"

INCLUDE_PATHS = [
    ".codex-plugin/plugin.json",
    ".agents/plugins/marketplace.json",
    "skills/broadsheet",
    "assets/logo.png",
    "assets/icon-512.png",
    "README.md",
    "PRIVACY.md",
    "TERMS.md",
    "LICENSE",
    "docs/PLATFORM_EXPERIENCE.md",
    "docs/setup",
    "docs/SECURITY.md",
]

# The submission runs on the hosted server, so it leaves out the local scripts and docs.
# Each entry is (path in the repository, path in the ZIP).
REMOTE_INCLUDE_PATHS = [
    ("openai-plugin/skills/broadsheet", "skills/broadsheet"),
    ("assets/logo.png", "assets/logo.png"),
    ("assets/icon-512.png", "assets/icon-512.png"),
    ("LICENSE", "LICENSE"),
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


def _case(description: str, prompt: str, expected_behavior: str = "", tools_triggered: str = "") -> dict[str, str]:
    case = {"description": description, "prompt": prompt}
    if tools_triggered:
        case["tools_triggered"] = tools_triggered
    if expected_behavior:
        case["expected_behavior"] = expected_behavior
    return case


# Made-up stories that we host in docs/try/samples/, so the right answers don't change.
SAMPLE_FEEDS = [
    "https://naheed.github.io/broadsheet/samples/harbor-post.xml",
    "https://naheed.github.io/broadsheet/samples/grid-ledger.xml",
]

# Cases 3 and 4 use the sample data that tools/seed_reviewer.py puts in the review account.
POSITIVE_TEST_CASES = [
    _case(
        "Build an issue from pasted text",
        "Turn these notes into a Broadsheet issue:\n\n" + SAMPLE_DIGEST,
        "Opens a Broadsheet issue with two stories: Python 3.14 and the Parker Solar Probe. Each story shows a "
        "summary, why it matters, and links to its sources. Keep reading opens the full story.",
        "broadsheet_build",
    ),
    _case(
        "Merge the same story from two feeds",
        "Build a Broadsheet issue from these two feeds, and merge any story that both of them cover: "
        f"{SAMPLE_FEEDS[0]} and {SAMPLE_FEEDS[1]}",
        "Opens a Broadsheet issue with three stories from four articles: the Orrin Robotics recall, the Port of "
        "Calder's electric trucks, and the Tallis Energy battery site. The recall appears once, links to both "
        "articles, and gives both counts (3,100 and 2,900 arms). A story marked read is left out of later issues. To "
        "bring it back, send 'Reset my Broadsheet reading history' and confirm.",
        "broadsheet_ingest_rss, broadsheet_build",
    ),
    _case(
        "Catch up from saved feeds",
        "Catch me up in Broadsheet from my saved feeds.",
        "Reads the two feeds saved in the review account, and opens an issue with the Orrin Robotics recall, the "
        "Port of Calder's electric trucks, and the Tallis Energy battery site. Then it records the visit. To run this "
        "again, first send 'Reset my Broadsheet reading history' and confirm. Feeds and saved stories stay.",
        "broadsheet_catchup_state, broadsheet_ingest_rss, broadsheet_build, broadsheet_commit_issue",
    ),
    _case(
        "Find a saved story",
        "Find my saved Broadsheet stories about inference.",
        "Finds the saved story 'Open-Weight Reasoning Models Reach Single-GPU Production Parity', with its summary "
        "and source links.",
        "broadsheet_recall",
    ),
    _case(
        "Change the issue's title",
        "Change the title of my Broadsheet to The Harbor Morning.",
        "Saves the title The Harbor Morning and confirms it. The reader's next issue shows it at the top.",
        "broadsheet_profile",
    ),
]

NEGATIVE_TEST_CASES = [
    _case(
        "Writing a newsletter: Broadsheet sums up what the reader follows, and doesn't write announcements, so no Broadsheet tool runs",
        "Write a short newsletter announcing our new office in Austin.",
    ),
    _case(
        "Fixing a feed: Broadsheet reads feeds but doesn't repair them, so no Broadsheet tool runs",
        "My RSS feed shows an XML parsing error on line 12. How do I fix it?",
    ),
    _case(
        "Changing subscriptions: Broadsheet can't change an inbox, so no Broadsheet tool runs",
        "Unsubscribe me from every newsletter in my inbox.",
    ),
]

POSITIVE_REQUIRED_KEYS = {"description", "prompt", "tools_triggered", "expected_behavior"}
NEGATIVE_REQUIRED_KEYS = {"description", "prompt"}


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


def _validate_listing(iface: dict) -> None:
    """Apply OpenAI's final directory limits, which are stricter than its upload checks."""
    for field, limit in (("displayName", 30), ("shortDescription", 30), ("longDescription", 4000), ("developerName", 80)):
        value = str(iface.get(field) or "")
        if not value.strip() or len(value) > limit:
            raise RuntimeError(f"interface.{field} must be 1..{limit} chars (got {len(value)}).")
    prompts = iface.get("defaultPrompt")
    if not isinstance(prompts, list) or not 1 <= len(prompts) <= 3 or len({p.strip().lower() for p in prompts}) != len(prompts):
        raise RuntimeError("interface.defaultPrompt must hold 1 to 3 different prompts.")
    for prompt in prompts:
        if not prompt.strip() or len(prompt) > 128 or "\n" in prompt or "@" in prompt:
            raise RuntimeError(f"Each default prompt must be one line of 1..128 chars with no @mention: {prompt!r}")


def _auth_config(mcp_url: str) -> dict:
    """Return the sign-in settings that OpenAI requires for a remote server."""
    parsed = urlparse(mcp_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return {
        "type": "oauth",
        "authorizationUrl": f"{origin}/oauth/authorize",
        "tokenUrl": f"{origin}/oauth/token",
        "registrationUrl": f"{origin}/oauth/register",
        "client": {"mode": "dcr"},
    }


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
        if not urlparse(clean_mcp_url).path.rstrip("/").endswith("/mcp/v2"):
            raise RuntimeError("--mcp-url must end in /mcp/v2. The test cases need tools that only a signed-in reader has.")
        _validate_review_test_cases(POSITIVE_TEST_CASES, NEGATIVE_TEST_CASES)
        _validate_listing(packaged_manifest["interface"])

        mcp_json_obj = {
            "$schema": f"{AGENT_PLUGINS_SCHEMAS}/mcp.schema.json",
            "mcpServers": {
                "broadsheet": {
                    "type": "streamable-http",
                    "url": clean_mcp_url,
                    "extensions": {
                        "com.openai": {
                            "auth": _auth_config(clean_mcp_url),
                        }
                    },
                }
            }
        }
        mcp_json_content = json.dumps(mcp_json_obj, indent=2) + "\n"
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
        release_notes = (
            f"First release of Broadsheet (version {version}). Build one short issue from public feeds, links, or "
            "pasted text, with repeat stories merged and links to the original sources. "
            "Sign in with Google to catch up since your last visit, save stories, and find them later. "
            "You can export or delete your data at any time."
        )
        packaged_manifest = {
            "$schema": f"{AGENT_PLUGINS_SCHEMAS}/plugin.schema.json",
            "name": manifest["name"],
            "version": version,
            "description": manifest["description"],
            "author": manifest["author"],
            "license": "MIT",
            "extensions": {
                "com.openai": {
                    "interface": manifest["interface"],
                    "review": review_block,
                    "publication": {"release_notes": release_notes},
                }
            },
        }

    added = 0
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        include = REMOTE_INCLUDE_PATHS if mcp_url else [(rel, rel) for rel in INCLUDE_PATHS if rel != ".codex-plugin/plugin.json"]
        zf.writestr("plugin.json" if mcp_url else ".codex-plugin/plugin.json", json.dumps(packaged_manifest, indent=2) + "\n")
        added += 1
        for rel_str, arc_str in include:
            target = repo_root / rel_str
            if not target.exists():
                raise RuntimeError(f"Required package path missing: {rel_str}")
            files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
            for p in files:
                if any(part in EXCLUDE_NAMES for part in p.parts) or p.name.endswith(EXCLUDE_SUFFIXES):
                    continue
                arcname = arc_str if p == target else f"{arc_str}/{p.relative_to(target).as_posix()}"
                zf.write(p, arcname=arcname)
                added += 1

        if mcp_json_content is not None:
            zf.writestr("mcp.json", mcp_json_content)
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
