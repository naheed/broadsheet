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
import re
from pathlib import Path
from typing import Any

from core.sanitize import sanitize_bundle_for_render
from core.schema import compact_bundle_for_render

SKILL_ROOT = Path(__file__).resolve().parents[2]
THEMES_ROOT = SKILL_ROOT / "assets" / "themes"
OFFLINE_UTILITIES_CSS_PATH = THEMES_ROOT / "offline_utilities.css"

_TAILWIND_CDN_SCRIPT_RE = re.compile(
    r'\s*<script\s+[^>]*src=["\']https?://[^"\']*tailwindcss[^"\']*["\'][^>]*>\s*</script>',
    re.I,
)
_INLINE_SCRIPT_BODY_RE = re.compile(r"(?is)(<script(?![^>]*\bsrc=)[^>]*>).*?(</script>)")
_EXTERNAL_TAG_URL_RE = re.compile(
    r"""<(?:script|img|iframe|source|embed)\b[^>]*\bsrc\s*=\s*["'](https?://[^"']+)["']"""
    r"""|<link\b[^>]*\bhref\s*=\s*["'](https?://[^"']+)["']""",
    re.I,
)
_CSS_EXTERNAL_URL_RE = re.compile(r"""(?i)url\(\s*["']?(https?://[^"')]+)["']?\s*\)""")


def scan_external_resource_urls(html_text: str) -> list[str]:
    """Scan HTML for external resource-loading URLs (scripts, stylesheets, fonts, images, iframes).

    Ignores ordinary outbound hyperlinks (``<a href>``) and inline JSON data payloads inside
    ``<script>...</script>`` blocks.
    """
    scrubbed = _INLINE_SCRIPT_BODY_RE.sub(r"\1\2", html_text)
    found: set[str] = set()
    for m in _EXTERNAL_TAG_URL_RE.finditer(scrubbed):
        url = m.group(1) or m.group(2)
        if url:
            found.add(url.strip())
    for style_body in re.findall(r"(?is)<style[^>]*>(.*?)</style>", scrubbed):
        for m in _CSS_EXTERNAL_URL_RE.finditer(style_body):
            found.add(m.group(1).strip())
    return sorted(found)


THEME_ALIASES = {
    "brief": "editorial",
    "in-depth": "editorial",
}

INITIAL_DEPTH_BY_MODE = {
    "brief": 0,
    "editorial": 0,
    "in-depth": 1,
}

_ALIAS_METADATA = {
    "brief": {
        "displayName": "Brief (Starts Compact)",
        "description": "Starts stories at headline, summary, and Why it matters on the unified layered reader.",
    },
    "in-depth": {
        "displayName": "In-Depth (Starts Expanded)",
        "description": "Starts stories open to Keep reading with Go deeper ready on the unified layered reader.",
    },
}


def list_themes(themes_root: Path = THEMES_ROOT) -> list[dict[str, Any]]:
    """Discover all valid themes under `assets/themes/`, plus compatibility aliases."""
    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    unified_dir: Path | None = None
    if not themes_root.exists():
        return found
    for child in sorted(themes_root.iterdir()):
        meta_file = child / "theme.json"
        if child.is_dir() and meta_file.exists():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            meta.setdefault("id", child.name)
            meta["path"] = str(child)
            found.append(meta)
            seen_ids.add(meta["id"])
            if meta["id"] == "editorial":
                unified_dir = child

    if unified_dir is not None:
        unified_meta = next(t for t in found if t["id"] == "editorial")
        for alias_id, target_id in THEME_ALIASES.items():
            if target_id == "editorial" and alias_id not in seen_ids:
                info = _ALIAS_METADATA.get(alias_id, {})
                found.append(
                    {
                        "id": alias_id,
                        "displayName": info.get("displayName", alias_id.title()),
                        "version": unified_meta.get("version", "2.0.0"),
                        "description": info.get("description", unified_meta.get("description", "")),
                        "unified_theme": target_id,
                        "path": str(unified_dir),
                    }
                )
        found.sort(key=lambda item: item["id"])
    return found


def resolve_theme_dir(theme_name: str = "editorial", theme_dir: str | None = None) -> Path:
    """Resolve a theme directory from an explicit path or built-in theme name (including aliases)."""
    if theme_dir:
        p = Path(theme_dir).expanduser().resolve()
        if not p.is_dir():
            raise FileNotFoundError(f"Custom theme directory not found: {p}")
        return p

    resolved_name = THEME_ALIASES.get(theme_name, theme_name)
    p = THEMES_ROOT / resolved_name
    if not p.is_dir():
        available = [t["id"] for t in list_themes()]
        raise FileNotFoundError(
            f"Unknown theme '{theme_name}'. Available themes: {', '.join(available) or '(none)'}"
        )
    return p


STANDALONE_BROWSER_FONTS_SNIPPET = """  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,500;0,6..72,600;0,6..72,700;1,6..72,400;1,6..72,500&display=swap" rel="stylesheet" />"""

STANDALONE_BROWSER_TOKENS_SNIPPET = """  <script>
    (function () {
      var mq = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)");
      function sync() {
        var dark = mq ? mq.matches : false;
        document.documentElement.classList.toggle("dark", dark);
        document.documentElement.classList.toggle("light", !dark);
      }
      sync();
      if (mq && mq.addEventListener) mq.addEventListener("change", sync);
    })();
  </script>
  <style data-broadsheet-target="browser">
    html, html.light {
      --background: #ffffff;
      --card: #f8f8f7;
      --foreground: #141413;
      --muted-foreground: #666560;
      --border: #e6e4de;
      --link: #1d4ed8;
      --primary: #141413;
      --primary-foreground: #ffffff;
      color-scheme: light;
    }
    html.dark {
      --background: #0e0f12;
      --card: #16171c;
      --foreground: #eceef2;
      --muted-foreground: #8c909c;
      --border: #262830;
      --link: #8ab4f8;
      --primary: #eceef2;
      --primary-foreground: #0e0f12;
      color-scheme: dark;
    }
    .font-masthead, .font-editorial, .ft-masthead, .ft-serif {
      font-family: "Newsreader", "Charter", "Iowan Old Style", "Georgia", serif;
      font-optical-sizing: auto;
    }
    .font-kicker, .ft-sans, .dd-sans, body {
      font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", ui-sans-serif, sans-serif;
    }
    .font-mono-meta, .ft-mono, .dd-mono, .bs-code {
      font-family: "JetBrains Mono", "SF Mono", ui-monospace, Menlo, monospace;
    }
  </style>"""

STANDALONE_BROWSER_HEAD_SNIPPET = f"{STANDALONE_BROWSER_FONTS_SNIPPET}\n{STANDALONE_BROWSER_TOKENS_SNIPPET}"


def render_bundle(
    bundle: dict[str, Any],
    *,
    theme_name: str = "editorial",
    theme_dir: str | None = None,
    target: str = "antigravity",
    offline: bool = False,
    publication_override: str | None = None,
    subtitle_override: str | None = None,
    lens_override: str | None = None,
) -> str:
    """Render a v1.0 Issue Bundle dict into a single self-contained HTML string.

    Args:
        target: ``"antigravity"`` (default — honors host-injected semantic CSS tokens with
            no fallback overrides) or ``"browser"`` (injects standalone OS Light/Dark
            semantic CSS tokens for direct viewing in Chrome, Safari, or Firefox, e.g.
            from Claude Code, OpenAI Codex, or local CLI usage).
        offline: When True, strips all external CDN scripts (including Tailwind runtime)
            and Google Fonts links, inlines precompiled static utility CSS, and enforces
            zero remaining external resource dependencies.
    """
    if target not in ("antigravity", "browser"):
        raise ValueError(f"Unsupported render target '{target}'. Expected 'antigravity' or 'browser'.")

    tdir = resolve_theme_dir(theme_name=theme_name, theme_dir=theme_dir)

    template = (tdir / "template.html").read_text(encoding="utf-8")
    styles = (tdir / "styles.css").read_text(encoding="utf-8")
    reader_js = (tdir / "reader.js").read_text(encoding="utf-8")
    spots_path = tdir / "spots.json"
    spots = json.loads(spots_path.read_text(encoding="utf-8")) if spots_path.exists() else {}

    payload = sanitize_bundle_for_render(compact_bundle_for_render(bundle))
    payload["initial_depth"] = INITIAL_DEPTH_BY_MODE.get(theme_name, 0)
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
    if offline:
        offline_css = OFFLINE_UTILITIES_CSS_PATH.read_text(encoding="utf-8")
        offline_style_tag = f'\n  <style data-broadsheet-offline-css="true">\n{offline_css}\n  </style>'
        out = _TAILWIND_CDN_SCRIPT_RE.sub(lambda _m: offline_style_tag, out)

    out = out.replace("{{PAGE_TITLE}}", html.escape(page_title))
    out = out.replace("{{STYLES}}", styles)
    out = out.replace("{{MAGAZINE_DATA_JSON}}", safe_data_json)
    out = out.replace("{{SPOT_SVGS_JSON}}", safe_spots_json)
    out = out.replace("{{READER_JS}}", reader_js)
    if target == "browser":
        snippet = STANDALONE_BROWSER_TOKENS_SNIPPET if offline else STANDALONE_BROWSER_HEAD_SNIPPET
        out = out.replace("</head>", f"{snippet}\n</head>", 1)

    if offline:
        leaked = scan_external_resource_urls(out)
        if leaked:
            raise RuntimeError(f"Offline render still contains external resource dependencies: {', '.join(leaked)}")

    return out
