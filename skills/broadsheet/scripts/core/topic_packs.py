"""Loader and resolver for Broadsheet's curated primary-source starter RSS topic packs.

Python standard library only (zero third-party dependencies, zero sqlite3).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.sanitize import is_safe_http_url

TOPIC_PACKS_DIR = Path(__file__).resolve().parents[2] / "assets" / "topic_packs"


@lru_cache(maxsize=1)
def _load_index() -> list[dict[str, Any]]:
    index_path = TOPIC_PACKS_DIR / "index.json"
    if not index_path.is_file():
        return []
    data = json.loads(index_path.read_text(encoding="utf-8"))
    packs = data.get("packs")
    if not isinstance(packs, list):
        return []
    return [dict(p) for p in packs if isinstance(p, dict) and p.get("id") and p.get("file")]


def topic_pack_ids() -> list[str]:
    """Return the ordered list of available starter topic pack IDs."""
    return [str(p["id"]) for p in _load_index()]


def list_topic_packs() -> list[dict[str, Any]]:
    """Return compact metadata for all available starter topic packs."""
    return [
        {
            "id": str(p["id"]),
            "title": str(p.get("title") or p["id"]),
            "description": str(p.get("description") or ""),
            "default_reader_lens": str(p.get("default_reader_lens") or ""),
            "feed_count": int(p.get("feed_count") or 0),
        }
        for p in _load_index()
    ]


@lru_cache(maxsize=16)
def _load_pack_file(filename: str) -> dict[str, Any]:
    path = (TOPIC_PACKS_DIR / filename).resolve()
    if path.parent != TOPIC_PACKS_DIR.resolve() or not path.is_file():
        raise FileNotFoundError(f"Starter topic pack file not found: {filename}")
    return json.loads(path.read_text(encoding="utf-8"))


def get_topic_pack(pack_id: str) -> dict[str, Any]:
    """Return full starter topic pack metadata and feeds for `pack_id`."""
    cleaned = str(pack_id or "").strip().lower()
    index = {str(p["id"]): p for p in _load_index()}
    if cleaned not in index:
        supported = ", ".join(sorted(index.keys()))
        raise ValueError(f"Unknown topic_pack '{pack_id}'. Supported starter packs: {supported}.")
    raw = _load_pack_file(str(index[cleaned]["file"]))
    return json.loads(json.dumps(raw))


def resolve_topic_pack_urls(pack_id: str) -> tuple[list[str], dict[str, Any]]:
    """Return `(safe_https_urls, pack_meta)` for `pack_id`."""
    pack = get_topic_pack(pack_id)
    urls: list[str] = []
    seen: set[str] = set()
    for feed in pack.get("feeds") or []:
        if not isinstance(feed, dict):
            continue
        url = str(feed.get("url") or "").strip()
        if url.startswith("https://") and is_safe_http_url(url) and url not in seen:
            seen.add(url)
            urls.append(url)
    if not urls:
        raise ValueError(f"Starter topic pack '{pack_id}' contains no valid HTTPS feed URLs.")
    return urls, pack
