#!/usr/bin/env python3
"""Build a clean, validated ZIP archive for OpenAI Plugin Directory submission (stdlib only)."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CODEX_MANIFEST = REPO_ROOT / ".codex-plugin" / "plugin.json"

INCLUDE_PATHS = [
    ".codex-plugin/plugin.json",
    ".agents/plugins/marketplace.json",
    "skills/broadsheet",
    "assets/logo.svg",
    "assets/composer-icon.svg",
    "README.md",
    "PRIVACY.md",
    "LICENSE",
    "docs/PLATFORM_EXPERIENCE.md",
]

EXCLUDE_NAMES = {"__pycache__", ".DS_Store"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo")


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
    return manifest


def build_zip(output_path: Path | None = None, repo_root: Path = REPO_ROOT) -> Path:
    manifest = validate_codex_package(repo_root)
    version = manifest.get("version", "1.6.0")
    out = output_path or (repo_root / "dist" / f"broadsheet-openai-plugin-v{version}.zip")
    out.parent.mkdir(parents=True, exist_ok=True)

    added = 0
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_str in INCLUDE_PATHS:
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

    print(f"Built {out} ({added} files, {out.stat().st_size:,} bytes)")
    return out


def main() -> int:
    out_arg = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    build_zip(out_arg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
