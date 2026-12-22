"""Quantitative callout extraction, editorial pull-quote selection, and paragraph chunking."""

from __future__ import annotations

import re
from typing import Any

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "for", "from", "had", "has", "have", "in", "into", "is", "it", "its",
    "of", "on", "or", "over", "per", "that", "the", "their", "them", "these",
    "they", "this", "to", "under", "up", "was", "were", "while", "with",
}


def unescape_md(text: str) -> str:
    """Unescape common Markdown backslash escapes emitted by LLMs (e.g., \\$)."""
    return re.sub(r"\\([\$*_\[\]()`#+-])", r"\1", text)


def _strip_md(text: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", unescape_md(text))
    s = re.sub(r"[*_`]", "", s)
    return re.sub(r"\s+", " ", s).strip()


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


CAPTION_NOISE = STOPWORDS | {
    "now", "runs", "run", "shows", "show", "remained", "remain", "reached",
    "reach", "hit", "topped", "exceed", "exceeds", "dropped", "fell", "rose",
    "jumped", "grew", "about", "nearly", "roughly", "around", "more", "than",
    "less", "just", "only", "still", "also", "even", "then", "that", "which",
    "have", "been", "into", "onto", "across", "within", "between", "through",
}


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
    """Extract magazine-style 'By the Numbers' stat objects: [{value, label}]."""
    plain = _strip_md(text)
    patterns = [
        r"\$\d[\d.,]*(?:\s*/\s*\$\d[\d.,]*)",
        r"\$\d[\d.,]*(?:[TBMK]\b|\s*(?:trillion|billion|million)\b)",
        r"\$\d[\d.,]+/(?:min|sec|month|year|task|M|hr)\b",
        r"\b\d{2,3}[–-]\d+\b(?=\s+(?:House|Senate|vote))",
        r"\b\d+(?:\.\d+)?\s*(?:tok/s|GWh|ms|%|x\b)",
        r"\b\d+(?:\.\d+)?[BMK]-?token\b",
    ]
    stats: list[dict[str, str]] = []
    seen_vals: list[str] = []

    for pat in patterns:
        for m in re.finditer(pat, plain, re.I):
            val = re.sub(r"\s+", " ", m.group(0)).strip()
            key = val.lower()
            if len(val) < 2 or any(key == s or key in s or s in key for s in seen_vals):
                continue
            label = _derive_stat_context(plain, m.start(), m.end())
            if len(val) > 16:
                continue
            seen_vals.append(key)
            stats.append({"value": val, "label": label})
            if len(stats) >= limit:
                return stats
    return stats


def extract_pull_quote(tldr: str, why: str, details: str) -> str:
    """Select a fresh editorial pull quote (direct quote first, else sharpest In-Depth thesis)."""
    for block in (details, why, tldr):
        plain = _strip_md(block)
        for qm in re.finditer(r'["“]([^"”]{45,165})["”]', plain):
            cand = qm.group(1).strip().rstrip(",;:")
            if len(cand.split()) >= 7:
                return cand

    # Prefer In Depth sentences so the pull quote never repeats the adjacent Why It Matters inset
    sent_split = re.compile(
        r"(?<!\bU\.S\.)(?<!\bU\.K\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bSen\.)(?<!\bRep\.)(?<!\bGov\.)(?<!\bvs\.)(?<!\bno\.)(?<=[.!?])\s+"
    )
    for block in (details, why):
        plain = _strip_md(block)
        sentences = [s.strip() for s in sent_split.split(plain) if s.strip()]
        ranked: list[tuple[int, str]] = []
        for s in sentences:
            if not (55 <= len(s) <= 170):
                continue
            if not s[0].isupper():
                continue
            if s.count("(") != s.count(")"):
                continue
            score = 2 if ("—" in s or ":" in s) else 1
            ranked.append((score, s))
        if ranked:
            ranked.sort(key=lambda x: (-x[0], abs(len(x[1]) - 115)))
            return ranked[0][1]

    return ""


def chunk_paragraphs(markdown_text: str, max_words: int = 75) -> list[str]:
    """Split dense single-paragraph prose into breathable 2-3 sentence magazine paragraphs."""
    raw_paras = [p.strip() for p in re.split(r"\n\s*\n", markdown_text.strip()) if p.strip()]
    result: list[str] = []
    sent_split = re.compile(
        r"(?<!\bU\.S\.)(?<!\bU\.K\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bSen\.)(?<!\bRep\.)(?<!\bGov\.)(?<!\bvs\.)(?<!\bno\.)(?<=[.!?])\s+(?=[A-Z0-9\[*`\"“])"
    )

    for para in raw_paras:
        words = para.split()
        if len(words) <= max_words:
            result.append(para)
            continue

        sentences = sent_split.split(para)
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
            # Avoid leaving a tiny 1-sentence orphan under 18 words
            if len(result) > 0 and buf_words < 18:
                result[-1] = result[-1] + " " + " ".join(buf)
            else:
                result.append(" ".join(buf))

    return result


def estimate_read_minutes(text: str, wpm: int = 210) -> int:
    """Estimate reading duration in whole minutes."""
    words = len(re.findall(r"\b\w+\b", text))
    return max(1, round(words / wpm))


def build_story_enrichment(tldr: str, why: str, details: str, headline: str) -> dict[str, Any]:
    """Convenience helper returning figures, structured stats, and editorial pull quote."""
    combined = f"{headline} {tldr} {details}"
    return {
        "key_figures": extract_key_figures(combined),
        "stats": extract_structured_stats(combined, limit=3),
        "pull_quote": extract_pull_quote(tldr, why, details),
    }
