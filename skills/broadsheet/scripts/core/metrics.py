"""Quantitative callout extraction, editorial pull-quote selection, paragraph chunking, and anti-repetition guardrails."""

from __future__ import annotations

import re
from typing import Any

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "for", "from", "had", "has", "have", "in", "into", "is", "it", "its",
    "of", "on", "or", "over", "per", "that", "the", "their", "them", "these",
    "they", "this", "to", "under", "up", "was", "were", "while", "with",
}

CAPTION_NOISE = STOPWORDS | {
    "now", "runs", "run", "shows", "show", "remained", "remain", "reached",
    "reach", "hit", "topped", "exceed", "exceeds", "dropped", "fell", "rose",
    "jumped", "grew", "about", "nearly", "roughly", "around", "more", "than",
    "less", "just", "only", "still", "also", "even", "then", "that", "which",
    "have", "been", "into", "onto", "across", "within", "between", "through",
}

SENT_SPLIT_RE = re.compile(
    r"(?<!\bU\.S\.)(?<!\bU\.K\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)"
    r"(?<!\bSen\.)(?<!\bRep\.)(?<!\bGov\.)(?<!\bvs\.)(?<!\bno\.)(?<=[.!?])\s+"
)

SENT_SPLIT_CHUNK_RE = re.compile(
    r"(?<!\bU\.S\.)(?<!\bU\.K\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)"
    r"(?<!\bSen\.)(?<!\bRep\.)(?<!\bGov\.)(?<!\bvs\.)(?<!\bno\.)(?<=[.!?])\s+(?=[A-Z0-9\[*`\"“])"
)


def unescape_md(text: str) -> str:
    """Unescape common Markdown backslash escapes emitted by LLMs (e.g., \\$)."""
    return re.sub(r"\\([\$*_\[\]()`#+-])", r"\1", text)


def _strip_md(text: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", unescape_md(text))
    s = re.sub(r"[*_`]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _content_tokens(text: str) -> set[str]:
    """Return normalized meaningful tokens (excluding short stopwords) for overlap scoring."""
    plain = _strip_md(text).lower()
    words = re.findall(r"[a-z0-9]+(?:\.[a-z0-9]+)?", plain)
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def text_overlap_ratio(candidate: str, reference: str) -> float:
    """Measure how much of `candidate`'s content words already appear in `reference` (0.0–1.0)."""
    cand_toks = _content_tokens(candidate)
    if not cand_toks:
        return 0.0
    ref_toks = _content_tokens(reference)
    if not ref_toks:
        return 0.0
    return len(cand_toks & ref_toks) / len(cand_toks)


def _numeric_roots(value: str) -> set[str]:
    """Extract normalized numeric roots so `$0.105/$0.30` and `$0.105/M` map to the same root."""
    nums = re.findall(r"\d+(?:\.\d+)?", value.replace(",", ""))
    return {n.lstrip("0") or "0" for n in nums}


def dedupe_stats(stats: list[dict[str, str]], limit: int = 3) -> list[dict[str, str]]:
    """Deduplicate stat cards that repeat the same numeric root (e.g., `$0.105/$0.30` and `$0.105/M`)."""
    out: list[dict[str, str]] = []
    seen_roots: set[str] = set()
    seen_vals: set[str] = set()

    for st in stats:
        val = str(st.get("value", "")).strip()
        label = str(st.get("label", "")).strip()
        if not val:
            continue
        key = val.lower()
        roots = _numeric_roots(val)
        if key in seen_vals:
            continue
        if roots and roots.issubset(seen_roots):
            continue
        seen_vals.add(key)
        seen_roots.update(roots)
        out.append({"value": val, "label": label or "KEY FIGURE"})
        if len(out) >= limit:
            break
    return out


def extract_key_figures(text: str, limit: int = 4) -> list[str]:
    """Extract up to `limit` non-overlapping quantitative highlights (prices, votes, speeds, %)."""
    plain = _strip_md(text)
    patterns = [
        r"\$\d[\d.,]*(?:\s*/\s*\$\d[\d.,]*)(?:\s*(?:per\s+\w+|/\w+))?",
        r"\$\d[\d.,]*(?:\s*(?:trillion|billion|million|thousand)\b|[TBMK]\b)(?:/\w+)?",
        r"\$\d[\d.,]+/(?:min|sec|month|year|task|M|hr)\b",
        r"\b\d+(?:\.\d+)?[BMK]-?token\b|\b\d+(?:\.\d+)?M(?:-|\s+)context\b",
        r"\b\d{2,3}[–-]\d+\s+(?:House|Senate|vote)\b",
        r"\b\d+(?:\.\d+)?\s*(?:tok/s|GWh|GW|MW|ms|%|x\b)",
    ]
    found: list[str] = []
    seen: list[str] = []
    for pat in patterns:
        for m in re.finditer(pat, plain, re.I):
            val = re.sub(r"\s+", " ", m.group(0)).strip()
            key = val.lower()
            if len(val) < 2:
                continue
            if any(key == s or key in s for s in seen):
                continue
            seen.append(key)
            found.append(val)
            if len(found) >= limit:
                return found
    return found


def _derive_stat_context(plain: str, start: int, end: int) -> str:
    """Derive a concise 2–4 word uppercase editorial caption for a quantitative figure."""
    after = plain[end : end + 56]
    before = plain[max(0, start - 56) : start]

    def _clean_words(fragment: str) -> list[str]:
        out = []
        for raw_w in fragment.split():
            w = raw_w.strip(".,;:()\"'—–")
            if len(w) > 1 and w.lower() not in CAPTION_NOISE and not w[0].isdigit():
                out.append(w)
        return out

    after_clause = re.split(r"[,.;:()—–]|\b(?:while|with|compared|after|and|as)\b", after, maxsplit=1)[0]
    after_words = _clean_words(after_clause)
    if 1 <= len(after_words) <= 4:
        return " ".join(after_words[:3]).upper()

    before_clause = re.split(r"[,.;:()—–]", before)[-1]
    before_words = _clean_words(before_clause)
    if before_words:
        return " ".join(before_words[-3:]).upper()

    if after_words:
        return " ".join(after_words[:3]).upper()
    return "KEY FIGURE"


def extract_structured_stats(text: str, limit: int = 3) -> list[dict[str, str]]:
    """Extract magazine-style 'By the Numbers' stat objects with numeric-root deduplication."""
    plain = _strip_md(text)
    patterns = [
        r"\$\d[\d.,]*(?:\s*/\s*\$\d[\d.,]*)",
        r"\$\d[\d.,]*(?:[TBMK]\b|\s*(?:trillion|billion|million)\b)",
        r"\$\d[\d.,]+/(?:min|sec|month|year|task|M|hr)\b",
        r"\b\d{2,3}[–-]\d+\b(?=\s+(?:House|Senate|vote))",
        r"\b\d+(?:\.\d+)?\s*(?:tok/s|GWh|ms|%|x\b)",
        r"\b\d+(?:\.\d+)?[BMK]-?token\b",
    ]
    raw_stats: list[dict[str, str]] = []
    for pat in patterns:
        for m in re.finditer(pat, plain, re.I):
            val = re.sub(r"\s+", " ", m.group(0)).strip()
            if len(val) < 2 or len(val) > 16:
                continue
            label = _derive_stat_context(plain, m.start(), m.end())
            raw_stats.append({"value": val, "label": label})
    return dedupe_stats(raw_stats, limit=limit)


def filter_redundant_pull_quote(
    candidate: str,
    tldr: str,
    why: str,
    *,
    max_overlap: float = 0.58,
) -> str:
    """Drop a pull quote if it largely echoes TL;DR or Why It Matters."""
    q = candidate.strip()
    if not q:
        return ""
    if tldr and text_overlap_ratio(q, tldr) >= max_overlap:
        return ""
    if why and text_overlap_ratio(q, why) >= max_overlap:
        return ""
    return q


def extract_pull_quote(tldr: str, why: str, details: str) -> str:
    """Select a fresh editorial pull quote that never duplicates TL;DR or Why It Matters."""
    for block in (details, why, tldr):
        plain = _strip_md(block)
        for qm in re.finditer(r'["“]([^"”]{45,165})["”]', plain):
            cand = qm.group(1).strip().rstrip(",;:")
            if len(cand.split()) >= 7:
                fresh = filter_redundant_pull_quote(cand, tldr, why, max_overlap=0.72)
                if fresh:
                    return fresh

    # Pick a crisp, non-overlapping sentence from In Depth (never echoing Why It Matters)
    plain_details = _strip_md(details)
    sentences = [s.strip() for s in SENT_SPLIT_RE.split(plain_details) if s.strip()]
    ranked: list[tuple[int, str]] = []
    for s in sentences:
        if not (55 <= len(s) <= 170):
            continue
        if not s[0].isupper():
            continue
        if s.count("(") != s.count(")"):
            continue
        if not filter_redundant_pull_quote(s, tldr, why):
            continue
        score = 2 if ("—" in s or ":" in s) else 1
        ranked.append((score, s))
    if ranked:
        ranked.sort(key=lambda x: (-x[0], abs(len(x[1]) - 115)))
        return ranked[0][1]

    return ""


def trim_tldr_echo(details_md: str, tldr_md: str, *, threshold: float = 0.65) -> str:
    """Trim a redundant opening sentence in More Details if it merely recaps TL;DR.

    Preserves inline links by only trimming when the opening sentence has >= `threshold`
    content-word overlap with TL;DR, contains no markdown links that would be lost,
    and at least one substantive sentence remains.
    """
    if not details_md.strip() or not tldr_md.strip():
        return details_md

    paras = [p.strip() for p in re.split(r"\n\s*\n", details_md.strip()) if p.strip()]
    if not paras:
        return details_md

    first_sents = SENT_SPLIT_CHUNK_RE.split(paras[0])
    total_sents = len(first_sents) + sum(len(SENT_SPLIT_CHUNK_RE.split(p)) for p in paras[1:])
    if total_sents <= 1:
        return details_md

    lead = first_sents[0]
    # Never strip a sentence that introduces primary source markdown links
    if "](" in lead:
        return details_md

    if text_overlap_ratio(lead, tldr_md) >= threshold:
        remaining_first = " ".join(first_sents[1:]).strip()
        new_paras = ([remaining_first] if remaining_first else []) + paras[1:]
        return "\n\n".join(new_paras)

    return details_md


def chunk_paragraphs(markdown_text: str, max_words: int = 75) -> list[str]:
    """Split dense single-paragraph prose into breathable 2-3 sentence magazine paragraphs."""
    raw_paras = [p.strip() for p in re.split(r"\n\s*\n", markdown_text.strip()) if p.strip()]
    result: list[str] = []

    for para in raw_paras:
        words = para.split()
        if len(words) <= max_words:
            result.append(para)
            continue

        sentences = SENT_SPLIT_CHUNK_RE.split(para)
        if len(sentences) <= 2:
            result.append(para)
            continue

        buf: list[str] = []
        buf_words = 0
        for sent in sentences:
            sw = len(sent.split())
            if buf and buf_words + sw > max_words and len(buf) >= 2:
                result.append(" ".join(buf))
                buf = [sent]
                buf_words = sw
            else:
                buf.append(sent)
                buf_words += sw
        if buf:
            if len(result) > 0 and buf_words < 18:
                result[-1] = result[-1] + " " + " ".join(buf)
            else:
                result.append(" ".join(buf))

    return result


def estimate_read_minutes(text: str, wpm: int = 210) -> int:
    """Estimate reading duration in whole minutes."""
    words = len(re.findall(r"\b\w+\b", text))
    return max(1, round(words / wpm))


def scan_seconds(stories: list[dict[str, Any]], wpm: int = 210) -> int:
    """Estimate the time to read an issue without opening a story: each headline, what's new, summary, and why."""
    shown = ("headline", "delta", "tldr_html", "tldr", "why_html", "why_it_matters")
    text = " ".join(re.sub(r"<[^>]+>", " ", str(st.get(f) or "")) for st in stories for f in shown)
    words = len(re.findall(r"\b\w+\b", text))
    return 5 * round(words * 60 / wpm / 5) if words else 0


def build_story_enrichment(tldr: str, why: str, details: str, headline: str) -> dict[str, Any]:
    """Convenience helper returning deduplicated figures, structured stats, and fresh pull quote."""
    combined = f"{headline} {tldr} {details}"
    return {
        "key_figures": extract_key_figures(combined),
        "stats": extract_structured_stats(combined, limit=3),
        "pull_quote": extract_pull_quote(tldr, why, details),
    }
