r"""Parse structured Broadsheet editorial Markdown digests into Issue Bundle JSON v1.0.

Supports explicit structured editorial blocks emitted by scheduled aggregator workers:
- `> **Editor's Note:** ...`
- `**Beat**: <RUBRIC>`
- `**By the Numbers**` bullet list (`- `$4 / $20` — Opus 5.6 per 1M tokens`)
- `**What's the TL;DR**` / `**Why It Matters**` / `**Pull Quote**` / `**More Details**`
- `**Sources**` numbered/bulleted list (`1. [Title](https://...) — Primary | Paper | Reporting | Analysis`)
- `**Housekeeping**` section
"""

from __future__ import annotations

import datetime as dt
import html
import re
from typing import Any

from core.metrics import (
    build_story_enrichment,
    chunk_paragraphs,
    dedupe_stats,
    estimate_read_minutes,
    filter_redundant_pull_quote,
    trim_tldr_echo,
    unescape_md,
)
from core.rubrics import classify_rubric, motif_for_rubric
from core.schema import (
    DEFAULT_PUBLICATION,
    DEFAULT_READER_LENS,
    DEFAULT_SUBTITLE,
    build_bundle,
    slugify_arc_id,
)
from core.urls import publisher_from_url, unwrap_url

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


def normalize_source_role(raw_role: str) -> str:
    """Normalize an explicit source role tag (Primary, Paper, Reporting, Analysis)."""
    cleaned = re.sub(r"[*_`\[\]]", "", raw_role).strip()
    if not cleaned:
        return ""
    first = re.split(r"[|/,]", cleaned)[0].strip()
    return KNOWN_ROLES.get(first.lower(), first.title()[:18])


def parse_by_the_numbers(block: str) -> list[dict[str, str]]:
    """Parse explicit `**By the Numbers**` bullets into [{value, label}] stat cards."""
    stats: list[dict[str, str]] = []
    for raw_line in block.splitlines():
        line = unescape_md(raw_line).strip()
        if not line:
            continue
        line = re.sub(r"^[-*•]\s+", "", line)
        # Match `` `value` — label ``, `**value** — label`, or `value — label` / `value: label`
        m = re.match(
            r"^(?:`([^`]+)`|\*\*([^*]+)\*\*|([^—–:|]+?))\s*(?:[—–:]|\s+-\s+|\s*\|\s*)\s*(.+)$",
            line,
        )
        if not m:
            continue
        value = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        label = re.sub(r"[*_`]", "", m.group(4)).strip().rstrip(".")
        if value and label:
            stats.append({"value": value, "label": label.upper()})
    return stats[:4]


def _clean_deeper_lead(text: str) -> str:
    """Strip robotic 'What the deeper check adds:' lead-in and capitalize cleanly."""
    cleaned = re.sub(r"(?i)^\s*what\s+the\s+deeper\s+check\s+adds\s*:\s*", "", text.strip())
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def _short_source_name(label: str, domain: str) -> str:
    """Produce a concise publisher display name for the single-line source strip."""
    raw = re.sub(r"[*_`]", "", (label or "")).strip()
    if raw:
        parts = re.split(r"\s+[—–]\s+|:\s+", raw, maxsplit=1)
        candidate = parts[0].strip() if parts else raw
        if len(candidate) > 34:
            cut = candidate[:33].rsplit(" ", 1)[0].rstrip(" ,;-–—")
            candidate = cut if len(cut) >= 10 else candidate[:33].rstrip(" ,;-–—")
            candidate = f"{candidate}…"
        if candidate:
            return candidate
    return (domain or "").strip()[:34]


# Fixed Go deeper lead-ins. They say nothing about the story, so they make poor hints.
_FIXED_LEAD_INS = {"background", "what the original shows", "what's disputed or new", "read the original"}


def _derive_hint_from_html(section_html: str) -> str:
    """Derive a concise preview hint from up to 2-3 short bold micro-paragraph lead-ins."""
    if not section_html:
        return ""
    items: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(r"<strong\b[^>]*>(.*?)</strong>", section_html, re.I | re.S):
        txt = html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()
        txt = re.sub(r"\s+", " ", txt).rstrip(".:;,—– ")
        if not txt or len(txt) > 38:
            continue
        key = txt.lower()
        if key in seen or key.replace("\u2019", "'") in _FIXED_LEAD_INS:
            continue
        candidate = " · ".join(items + [txt])
        if len(candidate) > 72:
            break
        seen.add(key)
        items.append(txt)
        if len(items) >= 3:
            break
    return " · ".join(items)


def _clean_plain_hint(text: str) -> str:
    """Normalize an explicit Keep Reading / Go Deeper hint string."""
    cleaned = re.sub(r"<[^>]+>", "", unescape_md(text or ""))
    cleaned = re.sub(r"[*_`]", "", cleaned)
    first_line = cleaned.strip().splitlines()[0] if cleaned.strip() else ""
    return re.sub(r"\s+", " ", first_line).strip(" ·—–:.")[:90]


def parse_sources_block(block: str) -> list[dict[str, Any]]:
    """Parse explicit `**Sources**` list with optional role tags (`— Primary | Paper | Reporting | Analysis`)."""
    sources: list[dict[str, Any]] = []
    seen: set[str] = set()
    link_re = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")

    for raw_line in block.splitlines():
        line = unescape_md(raw_line).strip()
        if not line:
            continue
        m = link_re.search(line)
        if not m:
            continue
        label = re.sub(r"[*`]", "", m.group(1)).strip()
        url = unwrap_url(m.group(2))
        if not url or url in seen or "invalid URL" in label:
            continue
        seen.add(url)

        # Look for explicit leading number `1. ` or `[1]`
        num_m = re.match(r"^(?:[-*•]\s+)?(?:\[(\d+)\]|(\d+)[.)])\s+", line)
        explicit_idx = int(num_m.group(1) or num_m.group(2)) if num_m else len(sources) + 1

        # Extract trailing role after `—`, `–`, `·`, `|`, ` - `, or wrapped in `(...)` / `[...]`
        tail = line[m.end() :].strip()
        explicit_deeper = bool(re.search(r"\bgo\s+deeper\b", tail, re.I))
        role_tail = re.sub(
            r"(?i)(?:[\(\[]\s*go\s+deeper\s*[\)\]]|(?:[—–·|:]|\s*-\s+)\s*go\s+deeper\b)",
            "",
            tail,
        ).strip()
        role = ""
        role_m = re.match(r"^(?:(?:[—–·|:]|\s*-\s+)\s*(.+?)|[\(\[]\s*([^\)\]]+?)\s*[\)\]])$", role_tail)
        if role_m:
            role = normalize_source_role(role_m.group(1) or role_m.group(2) or "")

        domain = publisher_from_url(url)
        item: dict[str, Any] = {
            "index": explicit_idx,
            "label": label or domain,
            "short_name": _short_source_name(label or domain, domain),
            "url": url,
            "domain": domain,
            "role": role,
        }
        if explicit_deeper:
            item["is_deeper"] = True
        sources.append(item)

    # Ensure sequential 1..N indices if duplicates/gaps occurred
    if sources and len({s["index"] for s in sources}) != len(sources):
        for i, s in enumerate(sources, start=1):
            s["index"] = i
    return sources


def extract_links(
    md_text: str,
    *,
    explicit_sources: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Merge explicit `**Sources**` (preserving exact indices & roles) with any extra inline links."""
    links: list[dict[str, Any]] = []
    seen: set[str] = set()

    for src in explicit_sources or []:
        if src["url"] not in seen:
            seen.add(src["url"])
            links.append(dict(src))

    next_idx = max((lk["index"] for lk in links), default=0) + 1
    for match in re.finditer(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", md_text):
        label = re.sub(r"[*`]", "", unescape_md(match.group(1))).strip()
        url = unwrap_url(match.group(2))
        if url and url not in seen and "invalid URL" not in label:
            seen.add(url)
            domain = publisher_from_url(url)
            links.append(
                {
                    "index": next_idx,
                    "label": label or domain,
                    "short_name": _short_source_name(label or domain, domain),
                    "url": url,
                    "domain": domain,
                    "role": "",
                }
            )
            next_idx += 1

    return links


def md_inline_to_html(
    text: str,
    *,
    cite_map: dict[str, int] | None = None,
    story_key: str = "",
) -> str:
    """Safely convert inline Markdown (links + optional [N] citation badges, code, bold, italic)."""
    text = unescape_md(text.strip())
    tokens: list[str] = []

    def _replace_link(match: re.Match[str]) -> str:
        raw_label = match.group(1).strip()
        label_html = html.escape(raw_label)
        label_html = re.sub(r"`([^`]+)`", r'<code class="bs-code">\1</code>', label_html)
        label_html = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", label_html)
        clean_url = unwrap_url(match.group(2))
        url_attr = html.escape(clean_url, quote=True)
        cite_num = cite_map.get(clean_url) if cite_map else None
        cite_badge = ""
        if cite_num is not None:
            cite_key = html.escape(f"{story_key}:{cite_num}" if story_key else str(cite_num), quote=True)
            cite_badge = (
                f'<sup class="bs-cite" data-cite-ref="{cite_key}" '
                f'title="Source [{cite_num}]">{cite_num}</sup>'
            )
        idx = len(tokens)
        tokens.append(
            f'<a href="{url_attr}" target="_blank" rel="noopener noreferrer" '
            f'class="bs-link">{label_html}</a>{cite_badge}'
        )
        return f"\x00TOK{idx}\x00"

    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", _replace_link, text)

    def _replace_code(match: re.Match[str]) -> str:
        code = html.escape(match.group(1))
        idx = len(tokens)
        tokens.append(f'<code class="bs-code">{code}</code>')
        return f"\x00TOK{idx}\x00"

    text = re.sub(r"`([^`]+)`", _replace_code, text)

    text = html.escape(text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)

    for idx, tok in enumerate(tokens):
        text = text.replace(f"\x00TOK{idx}\x00", tok)

    return text


def _clean_intro(intro_raw: str) -> str:
    """Clean leading `> **Editor's Note:**` prefix so the masthead doesn't duplicate the label."""
    lines = []
    for ln in intro_raw.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        s = re.sub(r"^>\s*", "", s)
        s = re.sub(r"(?i)^\*{0,2}Editor'?s?\s+Note:?\*{0,2}:?\s*", "", s)
        if s:
            lines.append(s)
    return " ".join(lines).strip()


def _clean_housekeeping(text: str) -> str:
    """Strip redundant leading 'Housekeeping:' / 'Housekeeping note:' prefix."""
    cleaned = text.strip()
    cleaned = re.sub(r"(?i)^\*{0,2}Housekeeping(?:\s+note)?:?\*{0,2}:?\s*", "", cleaned).strip()
    return cleaned


def _format_date(timestamp_iso: str | None) -> tuple[str, str, str, str]:
    if timestamp_iso:
        try:
            parsed = dt.datetime.fromisoformat(timestamp_iso.replace("Z", "+00:00"))
        except ValueError:
            parsed = dt.datetime.now(dt.timezone.utc)
    else:
        parsed = dt.datetime.now(dt.timezone.utc)

    date_iso = parsed.strftime("%Y-%m-%d")
    day = parsed.day
    date_display = f"{parsed.strftime('%A, %B')} {day}, {parsed.year}".upper()
    date_short = f"{parsed.strftime('%b')} {day}, {parsed.year}"
    return date_iso, date_display, date_short, parsed.isoformat()


def parse_in_brief_block(block: str, *, issue_number: int = 1) -> list[dict[str, Any]]:
    """Parse an optional `**In Brief**` / `## In Brief` block into structured one-liner items."""
    items: list[dict[str, Any]] = []
    raw_lines: list[str] = []
    for raw_line in block.splitlines():
        line = unescape_md(raw_line).strip()
        if not line:
            continue
        cleaned = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", line).strip()
        if cleaned:
            raw_lines.append(cleaned)

    for item_md in raw_lines:
        item_links = extract_links(item_md)
        for lk in item_links:
            lk["is_deeper"] = False
        items.append(
            {
                "text_md": item_md,
                "text_html": md_inline_to_html(item_md),
                "links": item_links,
            }
        )
    return items


def parse_markdown_edition(
    markdown_text: str,
    *,
    issue_number: int = 1,
    timestamp_iso: str | None = None,
    edition_title: str | None = None,
) -> dict[str, Any]:
    """Parse a single structured digest Markdown document into an Edition dict."""
    raw = markdown_text.strip()
    date_iso, date_display, date_short, iso_ts = _format_date(timestamp_iso)

    heading_re = re.compile(r"(?m)^#{1,3}\s+(\d+)\.\s+(.+?)\s*$")
    matches = list(heading_re.finditer(raw))

    intro = ""
    stories: list[dict[str, Any]] = []
    in_brief_items: list[dict[str, Any]] = []
    housekeeping_parts: list[str] = []

    if matches:
        intro = _clean_intro(raw[: matches[0].start()])

        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
            story_num = int(m.group(1))
            headline = unescape_md(m.group(2)).strip()
            block = raw[start:end].strip()

            if idx == len(matches) - 1:
                tail_sec_re = re.compile(
                    r"(?im)^(?:#{1,3}\s+(In Brief|Housekeeping(?:\s+note)?)\s*:?\s*$"
                    r"|\*\*\s*(In Brief|Housekeeping(?:\s+note)?)\s*:?\s*\*\*\s*:?\s*"
                    r"|\*Housekeeping note:\*|Housekeeping note:|"
                    r"(?:All \d+ processed threads|Both processed threads|Processed threads).+$)"
                )
                tail_matches = list(tail_sec_re.finditer(block))
                if tail_matches:
                    first_tail_start = tail_matches[0].start()
                    for t_i, tm in enumerate(tail_matches):
                        t_end = tail_matches[t_i + 1].start() if t_i + 1 < len(tail_matches) else len(block)
                        heading_name = (tm.group(1) or tm.group(2) or "").lower()
                        raw_seg = block[tm.end() : t_end].strip()
                        if heading_name == "in brief":
                            in_brief_items.extend(parse_in_brief_block(raw_seg, issue_number=issue_number))
                        elif heading_name.startswith("housekeeping"):
                            if raw_seg:
                                housekeeping_parts.append(_clean_housekeeping(raw_seg))
                        else:
                            full_seg = block[tm.start() : t_end].strip()
                            if full_seg:
                                housekeeping_parts.append(_clean_housekeeping(full_seg))
                    block = block[:first_tail_start].strip()

            section_re = re.compile(
                r"(?im)^\s*\*\*\s*(Beat|Arc|By the Numbers|What'?s the TL;?DR|TL;?DR|The Brief|"
                r"Why It Matters|Pull Quote|Keep Reading Hint|Details Hint|More Details|In Depth|"
                r"Go Deeper Hint|Go Deeper|Sources)\s*:?\s*\*\*\s*:?\s*"
            )
            sec_matches = list(section_re.finditer(block))

            explicit_beat = ""
            explicit_arc = ""
            numbers_block = ""
            tldr = ""
            why = ""
            explicit_quote = ""
            explicit_keep_hint = ""
            explicit_deeper_hint = ""
            details = ""
            deeper = ""
            sources_block = ""

            if sec_matches:
                for s_i, sm in enumerate(sec_matches):
                    label = sm.group(1).lower()
                    s_start = sm.end()
                    s_end = sec_matches[s_i + 1].start() if s_i + 1 < len(sec_matches) else len(block)
                    val = block[s_start:s_end].strip()
                    if label == "beat":
                        explicit_beat = re.sub(r"[*_`]", "", val.splitlines()[0]).strip().upper()
                    elif label == "arc":
                        explicit_arc = re.sub(r"[*_`]", "", val.splitlines()[0]).strip()[:140]
                    elif "numbers" in label:
                        numbers_block = val
                    elif "tl" in label or "brief" in label:
                        tldr = val
                    elif "why" in label:
                        why = val
                    elif "quote" in label:
                        explicit_quote = re.sub(r"^>\s*", "", val).strip('"“”* \n')
                    elif label in ("keep reading hint", "details hint"):
                        explicit_keep_hint = _clean_plain_hint(val)
                    elif label == "go deeper hint":
                        explicit_deeper_hint = _clean_plain_hint(val)
                    elif "go deeper" in label:
                        deeper = val
                    elif "detail" in label or "depth" in label:
                        details = val
                    elif label == "sources":
                        sources_block = val
            else:
                paras = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
                tldr = paras[0] if len(paras) > 0 else ""
                why = paras[1] if len(paras) > 1 else ""
                details = "\n\n".join(paras[2:]) if len(paras) > 2 else ""

            if explicit_beat:
                rubric = explicit_beat
                motif = motif_for_rubric(explicit_beat)
            else:
                rubric, motif = classify_rubric(headline, f"{tldr} {details} {deeper}")

            deeper = _clean_deeper_lead(deeper) if deeper else ""
            explicit_sources = parse_sources_block(sources_block) if sources_block else []
            story_links = extract_links(f"{tldr}\n{why}\n{details}\n{deeper}", explicit_sources=explicit_sources)
            base_urls = {lk["url"] for lk in extract_links(f"{tldr}\n{why}\n{details}")}
            deeper_urls = {lk["url"] for lk in extract_links(deeper)} if deeper else set()
            for lk in story_links:
                lk["is_deeper"] = bool(
                    lk.get("is_deeper") or (deeper and lk["url"] in deeper_urls and lk["url"] not in base_urls)
                )
            cite_map = {lk["url"]: lk["index"] for lk in story_links}
            story_key = f"{issue_number}:{story_num}"

            details = trim_tldr_echo(details, tldr)
            deeper = trim_tldr_echo(deeper, tldr) if deeper else ""
            explicit_stats = dedupe_stats(parse_by_the_numbers(numbers_block), limit=3) if numbers_block else []
            if sec_matches:
                # Structured Broadsheet Markdown: respect the editor's decision to omit optional blocks.
                stats = explicit_stats
                key_figures = [s["value"] for s in stats]
                pull_quote = (
                    filter_redundant_pull_quote(explicit_quote, tldr, why, max_overlap=0.72)
                    if explicit_quote
                    else ""
                )
            else:
                # Plain unstructured Markdown pasted by a user: derive light enrichment automatically.
                enrichment = build_story_enrichment(tldr, why, details, headline)
                stats = explicit_stats if explicit_stats else enrichment["stats"]
                key_figures = [s["value"] for s in stats] if explicit_stats else enrichment["key_figures"]
                pull_quote = (
                    filter_redundant_pull_quote(explicit_quote, tldr, why, max_overlap=0.72) or enrichment["pull_quote"]
                    if explicit_quote
                    else enrichment["pull_quote"]
                )

            detail_paras = chunk_paragraphs(details, max_words=75) if details else []
            details_html = "\n".join(
                f"<p>{md_inline_to_html(p, cite_map=cite_map, story_key=story_key)}</p>"
                for p in detail_paras
            )
            deeper_paras = chunk_paragraphs(deeper, max_words=85) if deeper else []
            deeper_html = "\n".join(
                f"<p>{md_inline_to_html(p, cite_map=cite_map, story_key=story_key)}</p>"
                for p in deeper_paras
            )
            keep_reading_hint = explicit_keep_hint or _derive_hint_from_html(details_html)
            go_deeper_hint = (
                (explicit_deeper_hint or _derive_hint_from_html(deeper_html))
                if deeper_html
                else ""
            )

            full_text = f"{tldr} {why} {details} {deeper}"

            stories.append(
                {
                    "number": story_num,
                    "headline": headline,
                    "rubric": rubric,
                    "arc": explicit_arc,
                    "arc_id": slugify_arc_id(explicit_arc) or None,
                    "motif": motif,
                    "tldr_md": tldr,
                    "why_md": why,
                    "details_md": details,
                    "deeper_md": deeper,
                    "tldr_html": md_inline_to_html(tldr, cite_map=cite_map, story_key=story_key),
                    "why_html": md_inline_to_html(why, cite_map=cite_map, story_key=story_key) if why else "",
                    "details_html": details_html,
                    "deeper_html": deeper_html,
                    "keep_reading_hint": keep_reading_hint,
                    "go_deeper_hint": go_deeper_hint,
                    "links": story_links,
                    "key_figures": key_figures,
                    "stats": stats,
                    "pull_quote": pull_quote,
                    "read_minutes": estimate_read_minutes(full_text),
                }
            )
    else:
        rubric, motif = classify_rubric(edition_title or "Morning Dispatch", raw)
        story_links = extract_links(raw)
        for lk in story_links:
            lk["is_deeper"] = False
        cite_map = {lk["url"]: lk["index"] for lk in story_links}
        story_key = f"{issue_number}:1"
        enrichment = build_story_enrichment(raw[:420], "", raw, edition_title or "Morning Dispatch")
        stories.append(
            {
                "number": 1,
                "headline": edition_title or "Morning Dispatch",
                "rubric": rubric,
                "motif": motif,
                "tldr_md": raw[:420],
                "why_md": "",
                "details_md": raw,
                "deeper_md": "",
                "tldr_html": md_inline_to_html(raw[:420], cite_map=cite_map, story_key=story_key),
                "why_html": "",
                "details_html": "\n".join(
                    f"<p>{md_inline_to_html(p, cite_map=cite_map, story_key=story_key)}</p>"
                    for p in chunk_paragraphs(raw, max_words=75)
                ),
                "deeper_html": "",
                "keep_reading_hint": "",
                "go_deeper_hint": "",
                "links": story_links,
                "key_figures": enrichment["key_figures"],
                "stats": enrichment["stats"],
                "pull_quote": enrichment["pull_quote"],
                "read_minutes": estimate_read_minutes(raw),
            }
        )

    all_links: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for st in stories:
        for lk in st["links"]:
            if lk["url"] not in seen_urls:
                seen_urls.add(lk["url"])
                all_links.append({**lk, "story_number": str(st["number"])})
    for ib in in_brief_items:
        for lk in ib.get("links") or []:
            if lk["url"] not in seen_urls:
                seen_urls.add(lk["url"])
                all_links.append({**lk, "story_number": "In Brief"})
    for hk in housekeeping_parts:
        for lk in extract_links(hk):
            if lk["url"] not in seen_urls:
                seen_urls.add(lk["url"])
                all_links.append({**lk, "story_number": "Notes"})

    housekeeping_md = "\n\n".join(housekeeping_parts).strip()

    return {
        "issue_number": issue_number,
        "date_iso": date_iso,
        "date_display": date_display,
        "date_short": date_short,
        "timestamp": iso_ts,
        "intro_md": intro,
        "intro_html": md_inline_to_html(intro) if intro else "",
        "stories": stories,
        "story_count": len(stories),
        "total_read_minutes": max(1, sum(s["read_minutes"] for s in stories)),
        "sources": all_links,
        "source_count": len(all_links),
        "in_brief": in_brief_items,
        "housekeeping_md": housekeeping_md,
        "housekeeping_html": md_inline_to_html(housekeeping_md) if housekeeping_md else "",
    }


def ingest_markdown(
    markdown_text: str,
    *,
    issue_number: int = 1,
    timestamp_iso: str | None = None,
    publication: str = DEFAULT_PUBLICATION,
    subtitle: str = DEFAULT_SUBTITLE,
    reader_lens: str = DEFAULT_READER_LENS,
    source_kind: str = "markdown",
) -> dict[str, Any]:
    """Ingest a structured Markdown digest into a complete Issue Bundle v1.0 dict."""
    edition = parse_markdown_edition(
        markdown_text,
        issue_number=issue_number,
        timestamp_iso=timestamp_iso,
    )
    return build_bundle(
        [edition],
        publication=publication,
        subtitle=subtitle,
        reader_lens=reader_lens,
        source_kind=source_kind,
    )
