"""Quantitative callout extraction and reading-time estimation."""

from __future__ import annotations

import re


def unescape_md(text: str) -> str:
    """Unescape common Markdown backslash escapes emitted by LLMs (e.g., \\$)."""
    return re.sub(r"\\([\$*_\[\]()`#+-])", r"\1", text)


def extract_key_figures(text: str, limit: int = 4) -> list[str]:
    """Extract up to `limit` non-overlapping quantitative highlights (prices, votes, speeds, %)."""
    plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", unescape_md(text))
    patterns = [
        r"\$\d[\d.,]*(?:\s*/\s*\$\d[\d.,]*)(?:\s*(?:per\s+\w+|/\w+))?",
        r"\$\d[\d.,]*(?:\s*(?:trillion|billion|million|thousand)\b|[TBMK]\b)(?:/\w+)?",
        r"\$\d[\d.,]+/(?:min|sec|month|year|task|M|hr)\b",
        r"\b\d+(?:\.\d+)?[BMK]-?token\b|\b\d+(?:\.\d+)?M(?:-|\s+)context\b",
        r"\b\d{2,3}[–-]\d+\s+(?:House|Senate|vote)\b",
        r"\b\d+(?:\.\d+)?\s*(?:tok/s|%|x\b)",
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


def estimate_read_minutes(text: str, wpm: int = 210) -> int:
    """Estimate reading duration in whole minutes."""
    words = len(re.findall(r"\b\w+\b", text))
    return max(1, round(words / wpm))
