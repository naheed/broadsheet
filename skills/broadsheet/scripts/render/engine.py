"""Theme loader and self-contained HTML magazine renderer.

Decouples layout and visuals (HTML, CSS, JS, SVG spot art inside assets/themes/<theme>/)
from content ingestion and parsing. Any theme directory containing:
  - theme.json
  - template.html
  - styles.css
  - reader.js
  - spots.json
can be rendered against any v1.0 Issue Bundle JSON.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from core.schema import compact_bundle_for_render

SKILL_ROOT = Path(__file__).resolve().parents[2]
THEMES_ROOT = SKILL_ROOT / "assets" / "themes"


def list_themes(themes_root: Path = THEMES_ROOT) -> list[dict[str, Any]]:
    """Discover all valid themes under `assets/themes/`."""
    found: list[dict[str, Any]] = []
    if not themes_root.exists():
        return found
    for child in sorted(themes_root.iterdir()):
        meta_file = child / "theme.json"
        if child.is_dir() and meta_file.exists():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            meta.setdefault("id", child.name)
            meta["path"] = str(child)
            found.append(meta)
    return found


def resolve_theme_dir(theme_name: str = "new-yorker", theme_dir: str | None = None) -> Path:
    """Resolve a theme directory from an explicit path or built-in theme name."""
    if theme_dir:
        p = Path(theme_dir).expanduser().resolve()
        if not p.is_dir():
            raise FileNotFoundError(f"Custom theme directory not found: {p}")
        return p

    p = THEMES_ROOT / theme_name
    if not p.is_dir():
        available = [t["id"] for t in list_themes()]
        raise FileNotFoundError(
            f"Unknown theme '{theme_name}'. Available themes: {', '.join(available) or '(none)'}"
        )
    return p


def render_bundle(
    bundle: dict[str, Any],
    *,
    theme_name: str = "new-yorker",
    theme_dir: str | None = None,
    publication_override: str | None = None,
    subtitle_override: str | None = None,
    lens_override: str | None = None,
) -> str:
    """Render a v1.0 Issue Bundle dict into a single self-contained HTML string."""
    tdir = resolve_theme_dir(theme_name=theme_name, theme_dir=theme_dir)

    template = (tdir / "template.html").read_text(encoding="utf-8")
    styles = (tdir / "styles.css").read_text(encoding="utf-8")
    reader_js = (tdir / "reader.js").read_text(encoding="utf-8")
    spots_path = tdir / "spots.json"
    spots = json.loads(spots_path.read_text(encoding="utf-8")) if spots_path.exists() else {}

    payload = compact_bundle_for_render(bundle)
    if publication_override:
        payload["publication"] = publication_override
    if subtitle_override:
        payload["subtitle"] = subtitle_override
    if lens_override:
        payload["reader_lens"] = lens_override

    pub = payload["publication"]
    editions = payload.get("editions") or []
    latest_date = editions[0].get("date_short", "") if editions else ""
    page_title = f"{pub} — {latest_date}" if latest_date else pub

    safe_data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    safe_spots_json = json.dumps(spots, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    out = template
    out = out.replace("{{PAGE_TITLE}}", html.escape(page_title))
    out = out.replace("{{STYLES}}", styles)
    out = out.replace("{{MAGAZINE_DATA_JSON}}", safe_data_json)
    out = out.replace("{{SPOT_SVGS_JSON}}", safe_spots_json)
    out = out.replace("{{READER_JS}}", reader_js)
    return out
