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

import datetime as dt
import html
import json
import re
from pathlib import Path
from typing import Any

from core.sanitize import sanitize_bundle_for_render
from core.schema import compact_bundle_for_render, slugify_arc_id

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


def _format_short_date(raw_date: str) -> str:
    s = str(raw_date or "").strip()
    if len(s) >= 10:
        try:
            d = dt.date.fromisoformat(s[:10])
            return f"{d.strftime('%b')} {d.day}"
        except ValueError:
            pass
    return s[:20]


def _build_arc_label(milestones: list[dict[str, Any]]) -> str:
    n = len(milestones)
    if n <= 0:
        return ""
    count_str = "1 update" if n == 1 else f"{n} updates"
    parsed: list[dt.date] = []
    for m in milestones:
        ev = str(m.get("event_date") or m.get("date") or "").strip()
        if len(ev) >= 10:
            try:
                parsed.append(dt.date.fromisoformat(ev[:10]))
            except ValueError:
                pass
    if not parsed:
        dates = [str(m.get("date") or "").strip() for m in milestones if str(m.get("date") or "").strip()]
        if not dates:
            return count_str
        if len(dates) == 1 or dates[0] == dates[-1]:
            return f"{count_str} · {dates[0]}"
        return f"{count_str} · {dates[0]}–{dates[-1]}"
    first, last = parsed[0], parsed[-1]
    if first == last:
        return f"{count_str} · {first.strftime('%b')} {first.day}"
    if first.year == last.year and first.month == last.month:
        return f"{count_str} · {first.strftime('%b')} {first.day}–{last.day}"
    return f"{count_str} · {first.strftime('%b')} {first.day}–{last.strftime('%b')} {last.day}"


def _first_sentence(text: str) -> str:
    cleaned = " ".join(str(text or "").split()).strip()
    if not cleaned:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", cleaned, maxsplit=1)
    return parts[0].strip()


def _project_bundle_arcs(
    payload: dict[str, Any],
    *,
    memory_store: Any | None = None,
    memory_path: str | Path | None = None,
    auto_memory: bool = False,
) -> dict[str, Any]:
    """Populate `payload['arcs']` from SQLite memory or stateless multi-day synthesis.

    Note: `core.memory` (which imports `sqlite3`) is ONLY imported lazily when
    `memory_store` is absent and `auto_memory=True`, keeping remote HTTP MCP
    deployments 100% independent of `sqlite3`.
    """
    editions = payload.get("editions") or []
    existing_arcs = payload.get("arcs") if isinstance(payload.get("arcs"), dict) else {}
    arcs_map: dict[str, dict[str, Any]] = {}
    for aid, entry in existing_arcs.items():
        if not isinstance(entry, dict):
            continue
        ms = [m for m in (entry.get("milestones") or []) if isinstance(m, dict) and str(m.get("text") or "").strip()]
        if not ms:
            continue
        norm_ms = []
        for m in ms:
            ev = str(m.get("event_date") or "").strip()[:10]
            norm_ms.append(
                {
                    "date": str(m.get("date") or _format_short_date(ev)).strip(),
                    "event_date": ev,
                    "text": str(m.get("text") or "").strip(),
                }
            )
        key = str(entry.get("arc_id") or aid).strip()
        if not key:
            continue
        arcs_map[key] = {
            "arc_id": key,
            "title": str(entry.get("title") or key).strip(),
            "status": str(entry.get("status") or "active").strip(),
            "label": str(entry.get("label") or _build_arc_label(norm_ms)).strip(),
            "milestones": norm_ms,
            "question": str(entry.get("question") or "").strip(),
        }

    # Collect referenced arc keys across all editions
    raw_refs: list[str] = []
    story_ref_pairs: list[tuple[dict[str, Any], str, str]] = []
    for ed in editions:
        for st in ed.get("stories") or []:
            raw_aid = str(st.get("arc_id") or "").strip()
            raw_arc = str(st.get("arc") or "").strip()
            slug = raw_aid or slugify_arc_id(raw_arc)
            if raw_aid:
                raw_refs.append(raw_aid)
            if raw_arc:
                raw_refs.append(raw_arc)
            if slug and slug not in (raw_aid, raw_arc):
                raw_refs.append(slug)
            if slug or raw_arc:
                story_ref_pairs.append((st, raw_aid, raw_arc))

    # Step 1: Project from SQLite memory if store provided or auto_memory enabled
    if raw_refs and (memory_store is not None or auto_memory):
        db_projected: dict[str, dict[str, Any]] = {}
        alias_to_canonical: dict[str, str] = {}
        if memory_store is not None:
            db_projected = memory_store.project_arcs_for_render(raw_refs)
            resolver = getattr(memory_store, "_resolve_arc_row", None)
            if callable(resolver):
                for ref in set(raw_refs):
                    row = resolver(ref)
                    if row is not None:
                        alias_to_canonical[ref] = str(row["arc_id"])
        else:
            try:
                from core.memory import project_arcs_for_render as _project_from_db
            except ImportError:
                _project_from_db = None
            if _project_from_db is not None:
                db_projected = _project_from_db(raw_refs, memory_path=memory_path)

        for aid, proj in db_projected.items():
            if aid not in arcs_map:
                arcs_map[aid] = proj
            alias_to_canonical.setdefault(aid, aid)
            title_low = str(proj.get("title") or "").strip().lower()
            if title_low:
                alias_to_canonical.setdefault(title_low, aid)
                alias_to_canonical.setdefault(slugify_arc_id(proj.get("title") or ""), aid)

        # Normalize story.arc_id to canonical DB arc_id when resolved
        for st, raw_aid, raw_arc in story_ref_pairs:
            resolved = (
                alias_to_canonical.get(raw_aid)
                or alias_to_canonical.get(raw_arc)
                or alias_to_canonical.get(raw_arc.lower())
                or alias_to_canonical.get(slugify_arc_id(raw_arc))
            )
            if resolved and resolved in arcs_map:
                st["arc_id"] = resolved

    # Step 2: Stateless multi-day fallback synthesis when len(editions) > 1
    if len(editions) > 1:
        grouped: dict[str, list[tuple[str, int, int, str, dict[str, Any]]]] = {}
        for ed_idx, ed in enumerate(editions):
            ev_date = str(ed.get("date_iso") or "").strip()[:10]
            date_short = _format_short_date(ev_date) or str(ed.get("date_short") or "").strip()
            issue_num = int(ed.get("issue_number") or (len(editions) - ed_idx))
            for st_idx, st in enumerate(ed.get("stories") or []):
                aid = str(st.get("arc_id") or "").strip() or slugify_arc_id(str(st.get("arc") or ""))
                if not aid:
                    continue
                if not st.get("arc_id"):
                    st["arc_id"] = aid
                if aid in arcs_map:
                    continue
                grouped.setdefault(aid, []).append((ev_date, issue_num, st_idx, date_short, st))

        for aid, items in grouped.items():
            if len(items) < 2:
                continue
            items.sort(key=lambda row: (row[0], row[1], row[2]))
            milestones: list[dict[str, str]] = []
            seen_keys: set[tuple[str, str]] = set()
            title = ""
            for ev_date, _inum, _sidx, date_short, st in items:
                if not title and str(st.get("arc") or "").strip():
                    title = str(st.get("arc")).strip()
                tldr_plain = str(st.get("tldr") or "").strip() or re.sub(r"<[^>]+>", " ", str(st.get("tldr_html") or ""))
                text = (
                    str(st.get("delta") or "").strip()
                    or _first_sentence(tldr_plain)
                    or str(st.get("headline") or "").strip()
                )
                if not text:
                    continue
                dedup_k = (ev_date, text.lower())
                if dedup_k in seen_keys:
                    continue
                seen_keys.add(dedup_k)
                milestones.append(
                    {
                        "date": date_short or _format_short_date(ev_date),
                        "event_date": ev_date,
                        "text": text,
                    }
                )
            if len(milestones) >= 2:
                arcs_map[aid] = {
                    "arc_id": aid,
                    "title": title or aid.replace("-", " ").title(),
                    "status": "active",
                    "label": _build_arc_label(milestones),
                    "milestones": milestones,
                    "question": "",
                }

    # Ensure stories with `arc` matching an existing `arcs_map` key get `arc_id` linked
    title_to_aid = {str(v.get("title") or "").strip().lower(): k for k, v in arcs_map.items()}
    for st, raw_aid, raw_arc in story_ref_pairs:
        if raw_aid and raw_aid in arcs_map:
            st["arc_id"] = raw_aid
        elif raw_arc:
            slug = slugify_arc_id(raw_arc)
            if slug in arcs_map:
                st["arc_id"] = slug
            elif raw_arc.lower() in title_to_aid:
                st["arc_id"] = title_to_aid[raw_arc.lower()]

    if arcs_map:
        payload["arcs"] = arcs_map
    else:
        payload.pop("arcs", None)
    return payload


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
        "displayName": "Brief (Stories Closed)",
        "description": "The same page as Editorial. The stories start closed.",
    },
    "in-depth": {
        "displayName": "In-Depth (Stories Open)",
        "description": "The same page as Editorial. The stories start open.",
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


_LEADING_UPDATE_RE = re.compile(
    r"^(\s*(?:<p[^>]*>\s*)?)(?:<strong>\s*Update:\s*</strong>\s*|(<strong>)?\s*Update:\s*)", re.I
)


def _static_whats_new(story: dict[str, Any], arcs: dict[str, Any], issued: str) -> str:
    """The same rule as renderWhatsNew in issue_end.js: only for a story with an earlier update."""
    text = re.sub(r"^\s*Update:\s*", "", str(story.get("delta") or ""), flags=re.I).strip()
    past = [
        m for m in (arcs.get(str(story.get("arc_id") or "")) or {}).get("milestones") or []
        if str(m.get("event_date") or "") < issued
    ]
    shown = _words(f"{story.get('headline') or ''} {story.get('tldr_html') or ''}")
    words = _words(text)
    if not text or not past or sum(w in shown for w in words) >= len(words) * 0.8:
        return ""
    since = f" since {past[-1]['date']}" if past[-1].get("date") else ""
    return f'<p class="whats-new"><strong>{html.escape(f"New{since}:")}</strong> {html.escape(text)}</p>'


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", re.sub(r"<[^>]*>", " ", text).lower())


def _static_coverage(edition: dict[str, Any]) -> str:
    """How many articles the issue was made from, as coverageText in issue_end.js says it."""
    cov = edition.get("coverage") or {}
    articles, unchecked, failed = (cov.get(key) or 0 for key in ("articles", "unchecked", "failed"))
    if not articles or (articles <= len(edition.get("stories") or []) and not failed and not unchecked):
        return ""

    def plural(count: int, word: str) -> str:
        return f"{count:,} {word}{'' if count == 1 else 's'}"

    made = f"{plural(articles, 'article')} in {plural(cov.get('feeds') or 0, 'feed')}"
    text = f"Made from {articles - unchecked:,} of {made}. Ask in chat for the rest." if unchecked else f"Made from {made}."
    if failed:
        text += f" {plural(failed, 'feed')} didn\u2019t open."
    return f"<p>{text}</p>"


def _static_story(story: dict[str, Any], arcs: dict[str, Any], issued: str) -> str:
    esc = html.escape
    lead = str(story.get("tldr_html") or "")
    if story.get("arc") or story.get("arc_id"):
        lead = _LEADING_UPDATE_RE.sub(r"\1\2", lead)
    parts = [f'<h2 class="headline">{esc(str(story.get("headline") or ""))}</h2>']
    if story.get("correction"):
        parts.append(f'<p class="correction"><strong>Corrected:</strong> {esc(str(story["correction"]))}</p>')
    parts.append(_static_whats_new(story, arcs, issued))
    parts.append(f'<div class="lead">{lead}</div>')
    if story.get("why_html"):
        parts.append(f'<div class="takeaway"><span class="why-label">Why it matters:</span> {story["why_html"]}</div>')
    if story.get("differences"):
        items = "".join(f'<li><strong>{esc(d["source"])}:</strong> {esc(d["claim"])}</li>' for d in story["differences"])
        parts.append(f'<div class="differences"><p><strong>Where sources differ</strong></p><ul>{items}</ul></div>')
    parts += [f'<div class="prose">{story[key]}</div>' for key in ("details_html", "deeper_html") if story.get(key)]
    links = " ".join(
        f'<a href="{esc(str(lk["url"]))}" target="_blank" rel="noopener noreferrer">'
        f'{esc(str(lk.get("short_name") or lk.get("domain") or lk.get("label") or "Source"))}</a>'
        for lk in story.get("links") or []
        if isinstance(lk, dict) and lk.get("url")
    )
    if links:
        parts.append(f'<p class="source-line">{links}</p>')
    return f'<article class="story">{"".join(parts)}</article>'


def _static_page(payload: dict[str, Any]) -> dict[str, str]:
    """The whole issue as plain HTML, for readers and tools without JavaScript. The script replaces it.

    `payload` must be sanitized already.
    """
    editions = sorted(payload.get("editions") or [], key=lambda ed: str(ed.get("date_iso") or ""), reverse=True)
    latest = editions[0] if editions else {}
    coverage = _static_coverage(latest) if len(editions) == 1 else ""
    notes = f'<div class="issue-notes">{latest["housekeeping_html"]}</div>' if latest.get("housekeeping_html") else ""
    dates = [str(ed.get("date_short") or "") for ed in editions]
    brief = "".join(f'<li>{it["text_html"]}</li>' for it in latest.get("in_brief") or [] if it.get("text_html"))
    return {
        "STATIC_NAME": html.escape(str(payload.get("publication") or "BROADSHEET")),
        "STATIC_DATE": html.escape(dates[0] if len(dates) == 1 else f"{dates[-1]} \u2013 {dates[0]}" if dates else ""),
        "STATIC_STORIES": "".join(
            _static_story(st, payload.get("arcs") or {}, str(ed.get("date_iso") or "")[:10]) for ed in editions for st in ed.get("stories") or []
        ),
        "STATIC_BRIEF": (
            f'<section class="in-brief-section"><span class="in-brief-label">In brief</span>'
            f'<ul class="in-brief-list">{brief}</ul></section>' if brief else ""
        ),
        "STATIC_NOTES": (
            f'<section class="issue-end">{coverage}{notes}</section>' if coverage or notes else ""
        ),
    }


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
    memory_store: Any | None = None,
    memory_path: str | Path | None = None,
    auto_memory: bool = False,
) -> str:
    """Render a v1.0/v1.1 Issue Bundle dict into a single self-contained HTML string.

    Args:
        target: ``"antigravity"`` (default — honors host-injected semantic CSS tokens with
            no fallback overrides) or ``"browser"`` (injects standalone OS Light/Dark
            semantic CSS tokens for direct viewing in Chrome, Safari, or Firefox, e.g.
            from Claude Code, OpenAI Codex, or local CLI usage).
        offline: When True, strips all external CDN scripts (including Tailwind runtime)
            and Google Fonts links, inlines precompiled static utility CSS, and enforces
            zero remaining external resource dependencies.
        memory_store: Optional open ``TieredMemoryStore`` used to project Story Arc
            timelines into ``bundle["arcs"]``.
        memory_path: Optional explicit path to a local SQLite memory DB when
            ``auto_memory=True``.
        auto_memory: When True (used by CLI unless ``--no-memory`` is set), lazily opens
            the local SQLite memory DB if present to project referenced Story Arcs.
    """
    if target not in ("antigravity", "browser"):
        raise ValueError(f"Unsupported render target '{target}'. Expected 'antigravity' or 'browser'.")

    tdir = resolve_theme_dir(theme_name=theme_name, theme_dir=theme_dir)

    template = (tdir / "template.html").read_text(encoding="utf-8")
    styles = (tdir / "styles.css").read_text(encoding="utf-8")
    reader_js = (tdir / "reader.js").read_text(encoding="utf-8")
    issue_end_path = tdir / "issue_end.js"
    issue_end_js = issue_end_path.read_text(encoding="utf-8") if issue_end_path.exists() else ""
    spots_path = tdir / "spots.json"
    spots = json.loads(spots_path.read_text(encoding="utf-8")) if spots_path.exists() else {}

    compacted = compact_bundle_for_render(bundle)
    projected = _project_bundle_arcs(
        compacted,
        memory_store=memory_store,
        memory_path=memory_path,
        auto_memory=auto_memory,
    )
    payload = sanitize_bundle_for_render(projected)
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

    theme_meta_path = tdir / "theme.json"
    theme_meta = json.loads(theme_meta_path.read_text(encoding="utf-8")) if theme_meta_path.exists() else {}
    values = {
        "PAGE_TITLE": html.escape(page_title),
        "THEME_VERSION": html.escape(str(theme_meta.get("version", ""))),
        "STYLES": styles,
        "MAGAZINE_DATA_JSON": safe_data_json,
        "SPOT_SVGS_JSON": safe_spots_json,
        "ISSUE_END_JS": issue_end_js,
        "READER_JS": reader_js,
        **_static_page(payload),
    }
    # One pass, so a story that mentions a placeholder can't pull page code into its text.
    out = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values.get(m.group(1), m.group()), out)
    if target == "browser":
        snippet = STANDALONE_BROWSER_TOKENS_SNIPPET if offline else STANDALONE_BROWSER_HEAD_SNIPPET
        out = out.replace("</head>", f"{snippet}\n</head>", 1)

    if offline:
        leaked = scan_external_resource_urls(out)
        if leaked:
            raise RuntimeError(f"Offline render still contains external resource dependencies: {', '.join(leaked)}")

    return out

