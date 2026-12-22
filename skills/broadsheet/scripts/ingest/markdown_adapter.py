"""Parse structured 3-act Markdown newsletter digests into Issue Bundle JSON."""

from __future__ import annotations

import datetime as dt
import html
import re
from typing import Any

from core.metrics import estimate_read_minutes, extract_key_figures, unescape_md
from core.rubrics import classify_rubric
from core.schema import (
    DEFAULT_PUBLICATION,
    DEFAULT_READER_LENS,
    DEFAULT_SUBTITLE,
    build_bundle,
)
from core.urls import publisher_from_url, unwrap_url


def extract_links(md_text: str) -> list[dict[str, str]]:
    """Extract deduplicated markdown links with unwrapped, tracker-free URLs."""
    seen: set[str] = set()
    links: list[dict[str, str]] = []
    for match in re.finditer(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", md_text):
        label = re.sub(r"[*`]", "", unescape_md(match.group(1))).strip()
        url = unwrap_url(match.group(2))
        if url and url not in seen and "invalid URL" not in label:
            seen.add(url)
            links.append(
                {
                    "label": label or publisher_from_url(url),
                    "url": url,
                    "domain": publisher_from_url(url),
                }
            )
    return links


def md_inline_to_html(text: str) -> str:
    """Safely convert inline Markdown (links, inline code, bold, italic) to HTML."""
    text = unescape_md(text.strip())
    tokens: list[str] = []

    def _replace_link(match: re.Match[str]) -> str:
        raw_label = match.group(1).strip()
        label_html = html.escape(raw_label)
        label_html = re.sub(r"`([^`]+)`", r'<code class="bs-code">\1</code>', label_html)
        label_html = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", label_html)
        url = html.escape(unwrap_url(match.group(2)), quote=True)
        idx = len(tokens)
        tokens.append(
            f'<a href="{url}" target="_blank" rel="noopener noreferrer" '
            f'class="bs-link">{label_html}</a>'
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


def parse_markdown_edition(
    markdown_text: str,
    *,
    issue_number: int = 1,
    timestamp_iso: str | None = None,
    edition_title: str | None = None,
) -> dict[str, Any]:
    """Parse a single digest Markdown document into an Edition dict."""
    raw = markdown_text.strip()
    date_iso, date_display, date_short, iso_ts = _format_date(timestamp_iso)

    heading_re = re.compile(r"(?m)^#{1,3}\s+(\d+)\.\s+(.+?)\s*$")
    matches = list(heading_re.finditer(raw))

    intro = ""
    stories: list[dict[str, Any]] = []
    housekeeping_parts: list[str] = []

    if matches:
        intro_raw = raw[: matches[0].start()].strip()
        intro_lines = [ln for ln in intro_raw.splitlines() if not ln.startswith("#")]
        intro = "\n".join(intro_lines).strip()

        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
            story_num = int(m.group(1))
            headline = unescape_md(m.group(2)).strip()
            block = raw[start:end].strip()

            if idx == len(matches) - 1:
                hk_re = re.compile(
                    r"(?ms)\n+(?:\*Housekeeping note:\*|Housekeeping note:|"
                    r"All \d+ processed threads|Both processed threads|Processed threads).+$"
                )
                hk_m = hk_re.search(block)
                if hk_m:
                    housekeeping_parts.append(hk_m.group(0).strip())
                    block = block[: hk_m.start()].strip()

            section_re = re.compile(
                r"(?i)\*\*\s*(What'?s the TL;?DR|TL;?DR|The Brief|Why It Matters|"
                r"More Details|In Depth)\s*:?\s*\*\*\s*:?\s*"
            )
            sec_matches = list(section_re.finditer(block))
            tldr = ""
            why = ""
            details = ""

            if sec_matches:
                for s_i, sm in enumerate(sec_matches):
                    label = sm.group(1).lower()
                    s_start = sm.end()
                    s_end = sec_matches[s_i + 1].start() if s_i + 1 < len(sec_matches) else len(block)
                    val = block[s_start:s_end].strip()
                    if "tl" in label or "brief" in label:
                        tldr = val
                    elif "why" in label:
                        why = val
                    elif "detail" in label or "depth" in label:
                        details = val
            else:
                paras = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
                tldr = paras[0] if len(paras) > 0 else ""
                why = paras[1] if len(paras) > 1 else ""
                details = "\n\n".join(paras[2:]) if len(paras) > 2 else ""

            rubric, motif = classify_rubric(headline, f"{tldr} {details}")
            story_links = extract_links(f"{tldr}\n{why}\n{details}")
            key_figures = extract_key_figures(f"{headline} {tldr} {details}")
            full_text = f"{tldr} {why} {details}"

            stories.append(
                {
                    "number": story_num,
                    "headline": headline,
                    "rubric": rubric,
                    "motif": motif,
                    "tldr_md": tldr,
                    "why_md": why,
                    "details_md": details,
                    "tldr_html": md_inline_to_html(tldr),
                    "why_html": md_inline_to_html(why) if why else "",
                    "details_html": "\n".join(
                        f"<p>{md_inline_to_html(p)}</p>"
                        for p in re.split(r"\n\s*\n", details)
                        if p.strip()
                    ),
                    "links": story_links,
                    "key_figures": key_figures,
                    "read_minutes": estimate_read_minutes(full_text),
                }
            )
    else:
        rubric, motif = classify_rubric(edition_title or "Morning Dispatch", raw)
        stories.append(
            {
                "number": 1,
                "headline": edition_title or "Morning Dispatch",
                "rubric": rubric,
                "motif": motif,
                "tldr_md": raw[:420],
                "why_md": "",
                "details_md": raw,
                "tldr_html": md_inline_to_html(raw[:420]),
                "why_html": "",
                "details_html": "\n".join(
                    f"<p>{md_inline_to_html(p)}</p>"
                    for p in re.split(r"\n\s*\n", raw)
                    if p.strip()
                ),
                "links": extract_links(raw),
                "key_figures": extract_key_figures(raw),
                "read_minutes": estimate_read_minutes(raw),
            }
        )

    all_links: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for st in stories:
        for lk in st["links"]:
            if lk["url"] not in seen_urls:
                seen_urls.add(lk["url"])
                all_links.append({**lk, "story_number": str(st["number"])})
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
    """Ingest a Markdown digest into a complete Issue Bundle v1.0 dict."""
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
