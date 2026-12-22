"""Domain-agnostic editorial rubric classifier and spot-illustration motif selector."""

from __future__ import annotations

# (Rubric label, SVG motif key, keywords)
RUBRIC_RULES: list[tuple[str, str, list[str]]] = [
    (
        "SECURITY & TRUST",
        "shield",
        [
            "security",
            "cyber",
            "breach",
            "zero-day",
            "vulnerability",
            "kill switch",
            "goal drift",
            "misalignment",
            "oversight",
            "safeguard",
            "privacy",
            "encryption",
            "fraud",
            "safety",
        ],
    ),
    (
        "POLICY & WORLD",
        "capitol",
        [
            "congress",
            "senate",
            "parliament",
            "house vote",
            "export control",
            "regulation",
            "antitrust",
            "tariff",
            "treaty",
            "white house",
            "supreme court",
            "bipartisan",
            "legislation",
            "lawsuit",
            "geopolitic",
            "eu ",
            "government",
        ],
    ),
    (
        "MARKETS & FINANCE",
        "ledger",
        [
            "valuation",
            "ipo",
            "earnings",
            "revenue",
            "series ",
            "funding",
            "capex",
            "acquisition",
            "merger",
            "fed ",
            "interest rate",
            "inflation",
            "stock",
            "market",
            "pricing",
            "margin",
            "venture",
            "billion",
            "trillion",
        ],
    ),
    (
        "SCIENCE & HEALTH",
        "compass",
        [
            "biology",
            "biomed",
            "medical",
            "clinical",
            "health",
            "climate",
            "energy",
            "grid",
            "physics",
            "fusion",
            "space",
            "scientific",
            "research",
            "paper",
            "genome",
            "drug",
        ],
    ),
    (
        "ENGINEERING & CRAFT",
        "orbit",
        [
            "agent",
            "developer",
            "compiler",
            "runtime",
            "open-source",
            "open source",
            "open-weight",
            "open weight",
            "database",
            "kubernetes",
            "cloud",
            "workflow",
            "architecture",
            "coding",
            "sdk",
            "api",
            "mobile app",
            "gpu",
            "chip",
            "semiconductor",
        ],
    ),
    (
        "MEDIA & CULTURE",
        "quill",
        [
            "publishing",
            "journalism",
            "creator",
            "cinema",
            "music",
            "design",
            "book",
            "education",
            "student",
            "university",
            "social media",
            "podcast",
            "streaming",
            "copyright",
        ],
    ),
    (
        "TECHNOLOGY & AI",
        "monocle",
        [
            "ai",
            "llm",
            "model",
            "claude",
            "gpt",
            "gemini",
            "openai",
            "anthropic",
            "mistral",
            "nvidia",
            "robot",
            "multimodal",
            "context window",
            "benchmark",
            "startup",
            "software",
            "platform",
        ],
    ),
]


RUBRIC_MOTIFS: dict[str, str] = {
    "SECURITY & TRUST": "shield",
    "SAFETY & ALIGNMENT": "shield",
    "POLICY & WORLD": "capitol",
    "POLICY & GEOPOLITICS": "capitol",
    "MARKETS & FINANCE": "ledger",
    "MARKETS & STRATEGY": "ledger",
    "SCIENCE & HEALTH": "compass",
    "SCIENCE & DISCOVERY": "compass",
    "ENGINEERING & CRAFT": "orbit",
    "AGENTS & WORKFLOWS": "orbit",
    "OPEN WEIGHTS & SILICON": "orbit",
    "MEDIA & CULTURE": "quill",
    "TECHNOLOGY & AI": "monocle",
    "FRONTIER MODELS": "monocle",
    "THE DISPATCH": "monocle",
}


def motif_for_rubric(rubric: str) -> str:
    """Resolve the matching SVG spot-illustration motif for an explicit rubric label."""
    key = rubric.strip().upper()
    if key in RUBRIC_MOTIFS:
        return RUBRIC_MOTIFS[key]
    _, motif = classify_rubric(key, "")
    return motif


def classify_rubric(title: str, body: str = "") -> tuple[str, str]:
    """Return (RUBRIC_LABEL, motif_key) using weighted headline + body keyword matching."""
    title_l = title.lower()
    haystack = f"{title_l} {body[:700].lower()}"
    best = ("THE DISPATCH", "monocle")
    best_score = 0

    for rubric, motif, keywords in RUBRIC_RULES:
        score = sum(2 if kw in title_l else 1 for kw in keywords if kw in haystack)
        if score > best_score:
            best_score = score
            best = (rubric, motif)

    return best
