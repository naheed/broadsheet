"""Local user personalization profile loader (keeps personal preferences outside the repo)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .schema import DEFAULT_PUBLICATION, DEFAULT_READER_LENS, DEFAULT_SUBTITLE

DEFAULT_PROFILE_PATHS = (
    Path(".broadsheet.json"),
    Path.home() / ".config" / "broadsheet" / "profile.json",
)

DEFAULT_PROFILE: dict[str, Any] = {
    "publication": DEFAULT_PUBLICATION,
    "subtitle": DEFAULT_SUBTITLE,
    "reader_lens": DEFAULT_READER_LENS,
    "theme": "new-yorker",
    "gmail_query": 'newer_than:1d (newsletter OR Substack OR digest) -category:promotions',
    "digested_label": "",
    "priority_sources": [],
    "rss_feeds": [],
    "gemini_share_url": "",
    "issue_count": 5,
}


def resolve_profile_path(explicit_path: str | None = None) -> Path | None:
    """Return the first existing profile JSON path (explicit > env > local > ~/.config)."""
    if explicit_path:
        p = Path(explicit_path).expanduser()
        return p if p.exists() else None

    env_path = os.environ.get("BROADSHEET_PROFILE")
    if env_path:
        p = Path(env_path).expanduser()
        if p.exists():
            return p

    for candidate in DEFAULT_PROFILE_PATHS:
        if candidate.exists():
            return candidate
    return None


def load_profile(explicit_path: str | None = None) -> dict[str, Any]:
    """Load personalization preferences merged over safe generic defaults."""
    merged = dict(DEFAULT_PROFILE)
    path = resolve_profile_path(explicit_path)
    if path is None:
        return merged

    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is not None:
                merged[k] = v
    return merged


def write_profile_template(target_path: Path, overrides: dict[str, Any] | None = None) -> Path:
    """Write a clean personalization profile JSON file."""
    data = dict(DEFAULT_PROFILE)
    if overrides:
        for k, v in overrides.items():
            if v is not None:
                data[k] = v
    target_path = target_path.expanduser()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target_path
