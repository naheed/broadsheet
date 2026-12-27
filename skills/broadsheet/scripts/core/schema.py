"""Versioned Issue Bundle JSON contract (v1.0 / v1.1) between Content and Presentation layers."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

SCHEMA_VERSION = "1.1"
SUPPORTED_SCHEMA_VERSIONS = ("1.0", "1.1")

DEFAULT_PUBLICATION = "BROADSHEET"
DEFAULT_SUBTITLE = "A Morning Chronicle of Technology, Markets, Policy & Craft"
DEFAULT_READER_LENS = "Strategic Lens"


SOURCE_ROLES = ("Primary", "Paper", "Reporting", "Analysis")
SOURCE_ACCESS = ("free", "paid", "preview")
KNOWN_ROLES = {
    "primary": "Primary",
    "official": "Primary",
    "announcement": "Primary",
    "paper": "Paper",
    "research": "Paper",
    "study": "Paper",
    "report": "Paper",
    "reporting": "Reporting",
    "news": "Reporting",
    "analysis": "Analysis",
    "commentary": "Analysis",
    "newsletter": "Analysis",
}


def normalize_source_role(raw: Any) -> str:
    """Return one of `SOURCE_ROLES`, or an empty string for any other label."""
    cleaned = re.sub(r"[*_`\[\]]", "", str(raw or "")).strip()
    return KNOWN_ROLES.get(re.split(r"[|/,]", cleaned)[0].strip().lower(), "")


def normalize_access(raw: Any) -> str:
    """Return one of `SOURCE_ACCESS`, or an empty string when it isn't known."""
    value = str(raw or "").strip().lower()
    return value if value in SOURCE_ACCESS else ""


def normalize_day(raw: Any) -> str:
    """Return a date as `YYYY-MM-DD`, or an empty string when it isn't one."""
    try:
        return dt.date.fromisoformat(str(raw or "").strip()[:10]).isoformat()
    except ValueError:
        return ""


def slugify_arc_id(title: str | None) -> str:
    """Return a canonical URL-safe arc_id slug for an arc title (empty if blank)."""
    raw = str(title or "").strip()
    if not raw:
        return ""
    return re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")[:64]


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
    arcs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble a schema-compliant Issue Bundle dictionary."""
    bundle: dict[str, Any] = {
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
    if arcs:
        bundle["arcs"] = arcs
    return bundle


def validate_bundle(data: Any) -> list[str]:
    """Validate an Issue Bundle JSON object and return a list of error strings (empty = valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Top-level Issue Bundle must be a JSON object."]

    version = data.get("schema_version")
    if version not in SUPPORTED_SCHEMA_VERSIONS:
        errors.append(
            f"Unsupported or missing schema_version: {version!r} "
            f"(expected one of {', '.join(SUPPORTED_SCHEMA_VERSIONS)})."
        )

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
            if "arc_id" in st and st["arc_id"] is not None and not isinstance(st["arc_id"], str):
                errors.append(f"{sp}.arc_id must be a string or null.")

    if "arcs" in data and data["arcs"] is not None:
        arcs = data["arcs"]
        if not isinstance(arcs, dict):
            errors.append("'arcs' must be a JSON object keyed by arc_id.")
        else:
            for key, entry in arcs.items():
                if not isinstance(entry, dict):
                    errors.append(f"arcs[{key!r}] must be an object.")
                    continue
                if "milestones" in entry and not isinstance(entry["milestones"], list):
                    errors.append(f"arcs[{key!r}].milestones must be a list.")

    return errors


def compact_bundle_for_render(data: dict[str, Any]) -> dict[str, Any]:
    """Drop redundant *_md fields before embedding JSON into rendered HTML while preserving v1.1 arcs."""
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

    out: dict[str, Any] = {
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
    if isinstance(data.get("arcs"), dict) and data["arcs"]:
        out["arcs"] = data["arcs"]
    return out
