"""Versioned Issue Bundle JSON contract (v1.0) between Content and Presentation layers."""

from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "1.0"

DEFAULT_PUBLICATION = "BROADSHEET"
DEFAULT_SUBTITLE = "A Morning Chronicle of Technology, Markets, Policy & Craft"
DEFAULT_READER_LENS = "Strategic Lens"


def build_bundle(
    editions: list[dict[str, Any]],
    *,
    publication: str = DEFAULT_PUBLICATION,
    subtitle: str = DEFAULT_SUBTITLE,
    reader_lens: str = DEFAULT_READER_LENS,
    source_kind: str = "markdown",
    source_title: str = "",
    source_url: str = "",
    total_turns_in_archive: int | None = None,
) -> dict[str, Any]:
    """Assemble a schema-compliant Issue Bundle dictionary."""
    return {
        "schema_version": SCHEMA_VERSION,
        "publication": publication or DEFAULT_PUBLICATION,
        "subtitle": subtitle or DEFAULT_SUBTITLE,
        "reader_lens": reader_lens or DEFAULT_READER_LENS,
        "source_kind": source_kind,
        "source_title": source_title,
        "source_url": source_url,
        "total_turns_in_archive": (
            total_turns_in_archive if total_turns_in_archive is not None else len(editions)
        ),
        "editions": editions,
    }


def validate_bundle(data: Any) -> list[str]:
    """Validate an Issue Bundle JSON object and return a list of error strings (empty = valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Top-level Issue Bundle must be a JSON object."]

    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        errors.append(f"Unsupported or missing schema_version: {version!r} (expected {SCHEMA_VERSION!r}).")

    if not isinstance(data.get("publication"), str) or not data["publication"].strip():
        errors.append("Missing non-empty 'publication' string.")

    editions = data.get("editions")
    if not isinstance(editions, list) or not editions:
        errors.append("'editions' must be a non-empty list.")
        return errors

    for e_idx, ed in enumerate(editions):
        prefix = f"editions[{e_idx}]"
        if not isinstance(ed, dict):
            errors.append(f"{prefix} must be an object.")
            continue
        for req in ("issue_number", "date_iso", "date_display", "date_short", "stories"):
            if req not in ed:
                errors.append(f"{prefix} missing required field '{req}'.")
        stories = ed.get("stories")
        if not isinstance(stories, list) or not stories:
            errors.append(f"{prefix}.stories must be a non-empty list.")
            continue
        for s_idx, st in enumerate(stories):
            sp = f"{prefix}.stories[{s_idx}]"
            if not isinstance(st, dict):
                errors.append(f"{sp} must be an object.")
                continue
            for req in ("number", "headline", "rubric", "motif", "tldr_html"):
                if req not in st:
                    errors.append(f"{sp} missing required field '{req}'.")
            if "links" in st and not isinstance(st["links"], list):
                errors.append(f"{sp}.links must be a list.")

    return errors


def compact_bundle_for_render(data: dict[str, Any]) -> dict[str, Any]:
    """Drop redundant *_md fields before embedding JSON into rendered HTML."""
    compact_editions = []
    for ed in data.get("editions") or []:
        ed_copy = {k: v for k, v in ed.items() if not k.endswith("_md")}
        ed_copy["stories"] = [
            {k: v for k, v in st.items() if not k.endswith("_md")}
            for st in ed.get("stories") or []
        ]
        if isinstance(ed.get("in_brief"), list):
            ed_copy["in_brief"] = [
                {k: v for k, v in item.items() if not k.endswith("_md")}
                for item in ed["in_brief"]
                if isinstance(item, dict)
            ]
        compact_editions.append(ed_copy)

    return {
        "schema_version": data.get("schema_version") or SCHEMA_VERSION,
        "publication": data.get("publication") or DEFAULT_PUBLICATION,
        "subtitle": data.get("subtitle") or DEFAULT_SUBTITLE,
        "reader_lens": data.get("reader_lens") or DEFAULT_READER_LENS,
        "source_kind": data.get("source_kind") or "markdown",
        "source_title": data.get("source_title") or "",
        "source_url": data.get("source_url") or "",
        "total_turns_in_archive": data.get("total_turns_in_archive") or len(compact_editions),
        "editions": compact_editions,
    }
