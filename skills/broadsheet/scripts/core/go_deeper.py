"""On-demand inline deep-dive enrichment for Broadsheet (/mcp/v2).

Standard library only (zero third-party packages, zero sqlite3 imports).
Combines:
  1. In-memory TTL cache keyed by story fingerprint + UTC date for instant repeats.
  2. SSRF-safe primary-source fetching via core.net.safe_fetch_text.
  3. Optional Gemini Search Grounding via REST when GEMINI_API_KEY is configured.
  4. Past Story Arc milestones passed from CloudMemory.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .net import safe_fetch_text
from .sanitize import is_safe_http_url, sanitize_html_fragment
from .urls import is_private_webmail_url

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 6 * 3600
_CACHE_MAX_ENTRIES = 256

_FETCH_UA = "Broadsheet/2.1 (+https://github.com/naheed/broadsheet)"
_GEMINI_MODEL = os.environ.get("BROADSHEET_DEEPER_MODEL", "gemini-2.5-flash")

_STRIP_BLOCKS_RE = re.compile(
    r"<(script|style|noscript|svg|nav|header|footer|aside|form)[^>]*>.*?</\1>",
    re.I | re.S,
)
_P_TAG_RE = re.compile(r"<p\b[^>]*>(.*?)</p>", re.I | re.S)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_META_DESC_RE = re.compile(
    r'<meta\b[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']+)["\']',
    re.I,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clear_cache() -> None:
    """Clear the in-memory deep-dive cache (primarily for tests)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _domain_of(url: str) -> str:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _clean_text(raw: str) -> str:
    txt = _TAG_RE.sub(" ", raw or "")
    txt = html.unescape(txt)
    return _WS_RE.sub(" ", txt).strip()


def _extract_readable_excerpt(raw_html: str, *, max_chars: int = 1200) -> tuple[str, str]:
    """Return (page_title, excerpt_text) from raw HTML using stdlib regexes."""
    title_match = _TITLE_RE.search(raw_html or "")
    title = _clean_text(title_match.group(1))[:180] if title_match else ""

    stripped = _STRIP_BLOCKS_RE.sub(" ", raw_html or "")
    paragraphs: list[str] = []
    for match in _P_TAG_RE.finditer(stripped):
        p_txt = _clean_text(match.group(1))
        if len(p_txt) >= 60:
            paragraphs.append(p_txt)
        if sum(len(p) for p in paragraphs) >= max_chars:
            break

    if not paragraphs:
        meta_m = _META_DESC_RE.search(raw_html or "")
        if meta_m:
            desc = _clean_text(meta_m.group(1))
            if desc:
                paragraphs.append(desc)

    excerpt = " ".join(paragraphs)[:max_chars].strip()
    return title, excerpt


def _fetch_primary_source(url: str, *, timeout: float = 3.5) -> dict[str, str] | None:
    """SSRF-safe fetch of a single primary source URL, returning title + excerpt."""
    if not is_safe_http_url(url):
        return None
    try:
        body = safe_fetch_text(
            url,
            timeout=timeout,
            max_bytes=250_000,
            max_redirects=3,
            headers={"User-Agent": _FETCH_UA, "Accept": "text/html, text/plain;q=0.9"},
        )
    except Exception:
        return None
    title, excerpt = _extract_readable_excerpt(body)
    if not excerpt:
        return None
    return {
        "url": url,
        "domain": _domain_of(url),
        "title": title or _domain_of(url) or "Primary source",
        "excerpt": excerpt,
    }


def _call_gemini_grounded_search(
    *,
    headline: str,
    summary: str,
    question: str,
    primary_excerpts: list[dict[str, str]],
    arc_milestones: list[dict[str, Any]],
    api_key: str,
    timeout: float = 6.0,
) -> tuple[str, list[dict[str, Any]]] | None:
    """Call Gemini REST API with Google Search grounding (stdlib urllib only)."""
    if not api_key:
        return None

    context_lines = [f"Headline: {headline}"]
    if summary:
        context_lines.append(f"Summary already shown to reader: {summary[:500]}")
    if question:
        context_lines.append(f"Reader angle: {question[:240]}")
    if primary_excerpts:
        for idx, ex in enumerate(primary_excerpts[:2], 1):
            context_lines.append(
                f"Primary source {idx} ({ex['domain']}): {ex['excerpt'][:700]}"
            )
    if arc_milestones:
        hist = "; ".join(
            f"{m.get('date', '')}: {m.get('text', '')}"
            for m in arc_milestones[-4:]
            if m.get("text")
        )
        if hist:
            context_lines.append(f"Past Story Arc milestones: {hist[:500]}")

    prompt = (
        "You are Broadsheet's concise research desk. The reader clicked 'Go deeper' "
        "on a story and values their time. Do NOT repeat the headline or summary.\n"
        "In 2 to 3 tight, concrete sentences (plain text, no markdown headings, no bullet lists), "
        "provide the hardest-to-reach high-signal facts: what the primary paper, filing, or data "
        "actually shows (key numbers or caveats), any major counter-argument or update since "
        "publication, and how it fits ongoing history if relevant.\n\n"
        + "\n".join(context_lines)
    )

    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{urllib.parse.quote(_GEMINI_MODEL, safe='')}:generateContent"
    )
    payload = json.dumps(
        {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 280,
            },
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": _FETCH_UA,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None

    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return None
    cand = candidates[0] if isinstance(candidates[0], dict) else {}
    parts = ((cand.get("content") or {}).get("parts")) or []
    text = " ".join(
        str(p.get("text") or "").strip() for p in parts if isinstance(p, dict) and p.get("text")
    ).strip()
    if not text:
        return None

    grounding_links: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    gm = cand.get("groundingMetadata") or {}
    for chunk in gm.get("groundingChunks") or []:
        if not isinstance(chunk, dict):
            continue
        web = chunk.get("web") or {}
        url = str(web.get("uri") or "").strip()
        title = str(web.get("title") or "").strip()
        if not url or not is_safe_http_url(url) or url in seen_urls:
            continue
        seen_urls.add(url)
        grounding_links.append(
            {
                "label": title or _domain_of(url) or "Web source",
                "url": url,
                "domain": _domain_of(url),
                "role": "Web",
                "is_deeper": True,
            }
        )
        if len(grounding_links) >= 4:
            break

    return text, grounding_links


def _text_to_safe_html(text: str) -> str:
    paras = [p.strip() for p in re.split(r"\n{2,}", text.strip()) if p.strip()]
    if not paras:
        return ""
    raw = "".join(f"<p>{html.escape(p)}</p>" for p in paras[:3])
    return sanitize_html_fragment(raw)


def _trim_sentence(text: str, max_chars: int = 380) -> str:
    cleaned = _WS_RE.sub(" ", text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    cut = cleaned[:max_chars]
    last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if last_dot >= max_chars // 2:
        return cut[: last_dot + 1].strip()
    return cut.rstrip(" ,;:-") + "…"


def run_go_deeper(
    *,
    headline: str,
    urls: list[str] | None = None,
    summary: str = "",
    question: str = "",
    arc_title: str = "",
    arc_milestones: list[dict[str, Any]] | None = None,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Run fast inline deep-dive enrichment for a single story.

    Returns a dict with:
      - deeper_html: sanitized HTML fragment ready for inline rendering
      - links: list of verified source link objects (is_deeper=True)
      - cached: bool
      - mode: "grounded_search" | "primary_source" | "arc_context" | "unavailable"
    """
    clean_headline = _WS_RE.sub(" ", str(headline or "")).strip()[:280]
    if not clean_headline:
        raise ValueError("'headline' must be a non-empty string.")

    clean_urls: list[str] = []
    seen_in: set[str] = set()
    for u in (urls or [])[:5]:
        u_str = str(u or "").strip()
        # A webmail link is private and only ever returns a sign-in page to the server.
        if u_str and is_safe_http_url(u_str) and not is_private_webmail_url(u_str) and u_str not in seen_in:
            seen_in.add(u_str)
            clean_urls.append(u_str)
        if len(clean_urls) >= 3:
            break

    clean_summary = _WS_RE.sub(" ", str(summary or "")).strip()[:600]
    clean_question = _WS_RE.sub(" ", str(question or "")).strip()[:240]
    milestones = [m for m in (arc_milestones or []) if isinstance(m, dict) and m.get("text")]

    today_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    arc_sig = "|".join(f"{m.get('date', '')}:{m.get('text', '')[:40]}" for m in milestones[-3:])
    cache_key = hashlib.sha256(
        f"{today_utc}|{clean_headline.lower()}|{','.join(sorted(clean_urls))}|{clean_question.lower()}|{arc_sig}".encode(
            "utf-8"
        )
    ).hexdigest()

    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(cache_key)
        if hit and (now - hit[0]) < _CACHE_TTL_SECONDS:
            return {**hit[1], "cached": True}

    primary_excerpts: list[dict[str, str]] = []
    if allow_network and clean_urls:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(2, len(clean_urls)))
        try:
            futs = [pool.submit(_fetch_primary_source, u, timeout=3.5) for u in clean_urls[:2]]
            try:
                for fut in concurrent.futures.as_completed(futs, timeout=4.2):
                    try:
                        res = fut.result()
                        if res:
                            primary_excerpts.append(res)
                    except Exception:
                        continue
            except (TimeoutError, concurrent.futures.TimeoutError):
                pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    api_key = os.environ.get("GEMINI_API_KEY", "").strip() if allow_network else ""
    grounded: tuple[str, list[dict[str, Any]]] | None = None
    if api_key:
        grounded = _call_gemini_grounded_search(
            headline=clean_headline,
            summary=clean_summary,
            question=clean_question,
            primary_excerpts=primary_excerpts,
            arc_milestones=milestones,
            api_key=api_key,
        )

    out_links: list[dict[str, Any]] = []
    seen_out: set[str] = set()
    deeper_html = ""
    mode = "unavailable"

    if grounded:
        text, g_links = grounded
        deeper_html = _text_to_safe_html(text)
        mode = "grounded_search"
        for lk in g_links:
            if lk["url"] not in seen_out:
                seen_out.add(lk["url"])
                out_links.append(lk)
        for ex in primary_excerpts:
            if ex["url"] not in seen_out:
                seen_out.add(ex["url"])
                out_links.append(
                    {
                        "label": ex["title"],
                        "url": ex["url"],
                        "domain": ex["domain"],
                        "role": "Primary",
                        "is_deeper": True,
                    }
                )
    elif primary_excerpts:
        parts: list[str] = []
        for ex in primary_excerpts[:2]:
            parts.append(f"From {ex['domain']}: {_trim_sentence(ex['excerpt'], 340)}")
            if ex["url"] not in seen_out:
                seen_out.add(ex["url"])
                out_links.append(
                    {
                        "label": ex["title"],
                        "url": ex["url"],
                        "domain": ex["domain"],
                        "role": "Primary",
                        "is_deeper": True,
                    }
                )
        if milestones:
            latest = milestones[-1]
            parts.append(
                f"Prior context ({arc_title or 'Story Arc'}, {latest.get('date', '')}): {latest.get('text', '')}"
            )
        deeper_html = _text_to_safe_html("\n\n".join(parts))
        mode = "primary_source"
    elif milestones:
        lines = [
            f"{m.get('date', '')}: {m.get('text', '')}".strip(": ")
            for m in milestones[-3:]
        ]
        deeper_html = _text_to_safe_html(
            f"From past issues ({arc_title or 'Story Arc'}): " + " ".join(lines)
        )
        mode = "arc_context"
    else:
        deeper_html = _text_to_safe_html(
            "No additional public source excerpt could be retrieved right now. Open the linked primary source directly."
        )
        mode = "unavailable"

    for idx, lk in enumerate(out_links, 1):
        lk["index"] = idx

    result = {
        "deeper_html": deeper_html,
        "links": out_links,
        "cached": False,
        "mode": mode,
    }

    if mode != "unavailable":
        with _CACHE_LOCK:
            if len(_CACHE) >= _CACHE_MAX_ENTRIES:
                oldest_key = min(_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _CACHE.pop(oldest_key, None)
            _CACHE[cache_key] = (now, result)

    return result
