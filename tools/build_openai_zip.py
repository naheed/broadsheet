#!/usr/bin/env python3
"""Build a clean, validated ZIP archive for OpenAI Plugin Directory submission (stdlib only).

Supports two packaging modes:
  1. Default (local / Codex plugin ZIP): validates manifests, icons, docs, and skills.
  2. Remote MCP submission ZIP (`--mcp-url https://broadsheet-mcp.cloud.run/mcp/v2 --demo-url https://...`):
     - Holds only what the directory needs: the manifest, `.mcp.json`, icons, license, and the
       hosted-server skill from `openai-plugin/`
     - Requires a valid HTTPS `--demo-url` (pass `--allow-missing-demo` only for dry runs)
     - Writes the server address and its sign-in endpoints to `.mcp.json` (OAuth for `/mcp/v2`,
       `none` for other addresses, or as set by `--auth-type`)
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
    "docs/setup",
    "docs/SECURITY.md",
]

# The submission runs on the hosted server, so it leaves out the local scripts and docs.
# Each entry is (path in the repository, path in the ZIP).
REMOTE_INCLUDE_PATHS = [
    ("openai-plugin/skills/broadsheet", "skills/broadsheet"),
    ("assets/logo.svg", "assets/logo.svg"),
    ("assets/composer-icon.svg", "assets/composer-icon.svg"),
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
        "Build an issue from a public feed",
        "Build a Broadsheet issue from this feed: https://blog.python.org/feeds/posts/default",
        "Opens a Broadsheet issue with recent posts from the Python blog, each with a link to the original. The "
        "stories change as the blog publishes.",
        "broadsheet_build",
    ),
    _case(
        "Catch up since the last visit",
        "Catch me up in Broadsheet.",
        "Reads the account's saved feeds, opens an issue with up to six recent stories, and records the visit. The "
        "stories change every day. If the account caught up a short time ago, it can say that little is new instead.",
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
        "Choose a reading mode",
        "Which Broadsheet reading modes are there, and which one is best for a 90-second scan?",
        "Lists the three reading modes (Brief, Editorial, and In-Depth), and recommends Brief.",
        "broadsheet_list_themes",
    ),
]

NEGATIVE_TEST_CASES = [
    _case(
        "Weather question: Broadsheet has no weather data, so no Broadsheet tool runs",
        "What is the weather forecast for Seattle tomorrow?",
    ),
    _case(
        "Sending email: Broadsheet can't send messages, so no Broadsheet tool runs",
        "Send a promotional email to my mailing list announcing our new product.",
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


def _auth_config(mcp_url: str, auth_type: str) -> dict:
    """Return the sign-in settings that OpenAI requires for a remote server."""
    if auth_type != "oauth":
        return {"type": auth_type}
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
        _validate_listing(packaged_manifest["interface"])

        mcp_json_obj = {
            "mcpServers": {
                "broadsheet": {
                    "url": clean_mcp_url,
                    "extensions": {
                        "com.openai": {
                            "auth": _auth_config(clean_mcp_url, resolved_auth),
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
        release_notes = (
            f"First release of Broadsheet (version {version}). Build one short issue from public feeds, links, or "
            "pasted text, with repeat stories merged and links to the original sources."
        )
        if resolved_auth == "oauth":
            release_notes += (
                " Sign in with Google to catch up since your last visit, save stories, and find them later. "
                "You can export or delete your data at any time."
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
        include = REMOTE_INCLUDE_PATHS if mcp_url else [(rel, rel) for rel in INCLUDE_PATHS if rel != ".codex-plugin/plugin.json"]
        zf.writestr(".codex-plugin/plugin.json", json.dumps(packaged_manifest, indent=2) + "\n")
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
