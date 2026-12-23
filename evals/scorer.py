"""Layer A deterministic content & aggregation scorer (40 points + Hard-Fail Gates).

Reuses Broadsheet's own `ingest_markdown` and `validate_bundle` for schema checks,
while inspecting the *raw* Markdown before normalization so wrapped redirect URLs,
tracking params, duplicate stats, topic splices, and TL;DR echoes are caught accurately.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
BROADSHEET_SCRIPTS = REPO_ROOT / "skills" / "broadsheet" / "scripts"
if str(BROADSHEET_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BROADSHEET_SCRIPTS))

from core.metrics import (  # noqa: E402
    SENT_SPLIT_RE,
    _content_tokens,
    _numeric_roots,
    _strip_md,
    text_overlap_ratio,
    unescape_md,
)
from core.schema import validate_bundle  # noqa: E402
from ingest.markdown_adapter import (  # noqa: E402
    KNOWN_ROLES,
    ingest_markdown,
    parse_by_the_numbers,
)

VALID_ROLE_TAGS = {"Primary", "Paper", "Reporting", "Analysis"}

SPLICE_PATTERNS = [
    re.compile(r"\bmeanwhile,", re.I),
    re.compile(r"\bseparately,", re.I),
    re.compile(r"\bin other news\b", re.I),
    re.compile(r"\bon a related note\b", re.I),
    re.compile(r"\belsewhere,", re.I),
    re.compile(r"\bin unrelated news\b", re.I),
]

BANNED_CLICHES = [
    "underscores",
    "navigating",
    "bifurcating",
    "landscape",
    "operational risks",
    "double down",
    "delve",
    "seamless",
    "unlock",
    "leverage",
    "empower",
    "robust",
    "comprehensive",
    "holistic",
    "nuanced",
    "foster",
    "synergy",
    "paradigm",
    "streamline",
    "system-of-record",
    "execution layer",
    "closely monitor this space",
]

REDIRECT_HOST_PATHS = (
    ("google.com", "/url"),
    ("www.google.com", "/url"),
    ("substack.com", "/redirect"),
    ("open.substack.com", "/redirect"),
    ("mail.beehiiv.com", "/c/"),
    ("link.mail.beehiiv.com", "/"),
    ("email.mg2.substack.com", "/"),
    ("url.emailprotection.link", "/"),
)

TRACKING_QUERY_PARAMS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "mkt_tok",
    "oly_anon_id",
    "oly_enc_id",
    "s",
    "ref",
    "ref_src",
}

URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
QUANT_FIGURE_RE = re.compile(
    r"(?:"
    r"~\s*\$\d[\d.,]*(?:\s*[TBMK]\b|\s*(?:trillion|billion|million|thousand)\b)?"
    r"|\$\d[\d.,]*(?:\s*/\s*\$\d[\d.,]*)?(?:\s*[TBMK]\b|\s*(?:trillion|billion|million|thousand)\b)?"
    r"|\b\d+(?:\.\d+)?¢(?:\s*[–-]\s*\d+(?:\.\d+)?¢)?"
    r"|\b\d+(?:\.\d+)?:\d+\b"
    r"|\b\d+(?:\.\d+)?%"
    r"|\b\d+(?:\.\d+)?x\b"
    r"|\b\d+(?:\.\d+)?\s*(?:tok/s|GWh|GW|MW|ms|MHz|GHz)\b"
    r"|\b\d+(?:\.\d+)?\s*[BMK](?:-|\s+)tokens?\b"
    r")",
    re.I,
)

# Strip small/common words that are not real quotes when checking attribution
ATTR_SPLIT_RE = re.compile(r"\s+[—–-]{1,2}\s+(?=[A-Z])")
STORY_HEADING_RE = re.compile(r"(?m)^#{1,3}\s+(\d+)\.\s+(.+?)\s*$")
SECTION_RE = re.compile(
    r"(?im)^\s*\*\*\s*(Beat|Arc|By the Numbers|What'?s the TL;?DR|TL;?DR|The Brief|"
    r"Why It Matters|Pull Quote|More Details|In Depth|Go Deeper|Sources|Housekeeping|In Brief)\s*:?\s*\*\*\s*:?\s*"
)


def _normalize_text(text: str) -> str:
    s = unescape_md(text)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = s.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _normalize_quote_for_match(text: str) -> str:
    """Normalize a quote for substring matching, stripping bracketed clarifications and punctuation."""
    s = _normalize_text(text).lower()
    s = re.sub(r"\[[^\]]+\]", "", s)
    s = re.sub(r"[^a-z0-9\s']", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _split_quote_and_attribution(raw_quote: str) -> tuple[str, str]:
    cleaned = unescape_md(raw_quote).strip()
    cleaned = re.sub(r"^>\s*", "", cleaned).strip()
    # Match `"quote" — Attribution` or `quote — Attribution`
    parts = ATTR_SPLIT_RE.split(cleaned, maxsplit=1)
    quote_body = parts[0].strip().strip('"“”* ')
    attribution = parts[1].strip().strip("* ") if len(parts) > 1 else ""
    return quote_body, attribution


def _count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    groups = re.findall(r"[aeiouy]{1,2}", w)
    return max(1, len(groups))


def _prose_sentences(text: str) -> list[str]:
    plain = _strip_md(text)
    if not plain:
        return []
    return [s.strip() for s in SENT_SPLIT_RE.split(plain) if len(re.findall(r"[A-Za-z0-9]+", s)) >= 3]


def _word_list(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", _strip_md(text))


def compute_readability(text: str) -> dict[str, Any]:
    """Compute sentence rhythm and Flesch-Kincaid Grade Level using pure Python."""
    sentences = _prose_sentences(text)
    if not sentences:
        return {
            "sentence_count": 0,
            "word_count": 0,
            "mean_sentence_length": 0.0,
            "long_sentences": [],
            "fk_grade": 0.0,
        }
    sent_lengths = [len(_word_list(s)) for s in sentences]
    words = [w for s in sentences for w in _word_list(s)]
    syllables = sum(_count_syllables(w) for w in words)
    n_sents = len(sentences)
    n_words = max(1, len(words))
    mean_len = len(words) / n_sents
    fk_grade = 0.39 * mean_len + 11.8 * (syllables / n_words) - 15.59
    long_sents = [
        {"words": length, "excerpt": s[:140] + ("..." if len(s) > 140 else "")}
        for s, length in zip(sentences, sent_lengths)
        if length > 32
    ]
    return {
        "sentence_count": n_sents,
        "word_count": len(words),
        "mean_sentence_length": round(mean_len, 2),
        "long_sentences": long_sents,
        "fk_grade": round(max(0.0, fk_grade), 2),
    }


def _ngrams(text: str, n: int = 4) -> set[tuple[str, ...]]:
    toks = [w.lower() for w in _word_list(text)]
    if len(toks) < n:
        return set()
    return {tuple(toks[i : i + n]) for i in range(len(toks) - n + 1)}


def _ngram_overlap(candidate: str, reference: str, n: int = 4) -> float:
    cand_g = _ngrams(candidate, n=n)
    if not cand_g:
        return 0.0
    ref_g = _ngrams(reference, n=n)
    if not ref_g:
        return 0.0
    return len(cand_g & ref_g) / len(cand_g)


def find_dirty_urls(text: str) -> list[dict[str, str]]:
    """Find wrapped redirect URLs or tracking query parameters in raw text."""
    dirty: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw_url in URL_RE.findall(text):
        url = raw_url.rstrip(".,;:!?\"'")
        if url in seen:
            continue
        seen.add(url)
        try:
            parsed = urlparse(url)
        except ValueError:
            continue
        host = (parsed.netloc or "").lower()
        path = parsed.path or ""
        reasons: list[str] = []
        for bad_host, bad_path in REDIRECT_HOST_PATHS:
            if (host == bad_host or host.endswith("." + bad_host)) and path.startswith(bad_path):
                reasons.append(f"wrapped redirect ({bad_host}{bad_path})")
                break
        if host.startswith(("click.", "links.", "track.", "tracking.")):
            reasons.append(f"tracking redirect host ({host})")
        qs = parse_qs(parsed.query, keep_blank_values=True)
        for key in qs:
            kl = key.lower()
            if kl.startswith("utm_") or kl in TRACKING_QUERY_PARAMS:
                reasons.append(f"tracking param ({key})")
        if reasons:
            dirty.append({"url": url, "reason": "; ".join(sorted(set(reasons)))})
    return dirty


def parse_raw_stories(md_text: str) -> list[dict[str, Any]]:
    """Parse raw Markdown stories without modifying links, echoes, or quotes."""
    raw = md_text.strip()
    matches = list(STORY_HEADING_RE.finditer(raw))
    stories: list[dict[str, Any]] = []

    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
        story_num = int(m.group(1))
        headline = unescape_md(m.group(2)).strip()
        block = raw[start:end].strip()

        sec_matches = list(SECTION_RE.finditer(block))
        story: dict[str, Any] = {
            "number": story_num,
            "headline": headline,
            "beat": "",
            "arc": "",
            "numbers_raw": "",
            "numbers": [],
            "tldr": "",
            "why": "",
            "pull_quote_raw": "",
            "details": "",
            "deeper": "",
            "sources_raw": "",
            "sources": [],
            "raw_block": block,
        }

        if sec_matches:
            for s_i, sm in enumerate(sec_matches):
                label = sm.group(1).lower()
                s_start = sm.end()
                s_end = sec_matches[s_i + 1].start() if s_i + 1 < len(sec_matches) else len(block)
                val = block[s_start:s_end].strip()
                if label == "beat":
                    story["beat"] = re.sub(r"[*_`]", "", val.splitlines()[0]).strip().upper()
                elif label == "arc":
                    story["arc"] = re.sub(r"[*_`]", "", val.splitlines()[0]).strip()
                elif "numbers" in label:
                    story["numbers_raw"] = val
                    story["numbers"] = parse_by_the_numbers(val)
                elif "tl" in label or "brief" == label:
                    story["tldr"] = val
                elif "why" in label:
                    story["why"] = val
                elif "quote" in label:
                    story["pull_quote_raw"] = val
                elif "go deeper" in label:
                    story["deeper"] = val
                elif "detail" in label or "depth" in label:
                    story["details"] = val
                elif label == "sources":
                    story["sources_raw"] = val
                    story["sources"] = _parse_raw_sources(val)
                elif label in ("housekeeping", "in brief"):
                    # Do not count footer sections inside the last story's prose
                    continue
        else:
            paras = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
            story["tldr"] = paras[0] if len(paras) > 0 else ""
            story["why"] = paras[1] if len(paras) > 1 else ""
            story["details"] = "\n\n".join(paras[2:]) if len(paras) > 2 else ""

        stories.append(story)

    return stories


def _parse_raw_sources(block: str) -> list[dict[str, str]]:
    sources: list[dict[str, str]] = []
    for raw_line in block.splitlines():
        line = unescape_md(raw_line).strip()
        if not line:
            continue
        m = MD_LINK_RE.search(line)
        if not m:
            continue
        tail = line[m.end() :].strip()
        role = ""
        role_m = re.match(r"^(?:(?:[—–·|:]|\s*-\s+)\s*(.+?)|[\(\[]\s*([^\)\]]+?)\s*[\)\]])$", tail)
        if role_m:
            raw_role = re.sub(r"[*_`\[\]()]", "", role_m.group(1) or role_m.group(2) or "").strip()
            first = re.split(r"[|/,]", raw_role)[0].strip()
            role = KNOWN_ROLES.get(first.lower(), first.title())
        sources.append({"label": m.group(1).strip(), "url": m.group(2).strip(), "role": role})
    return sources


def _html_to_text(html_text: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", html_text or "", flags=re.I)
    s = re.sub(r"</p\s*>", "\n\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _stories_from_bundle(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    editions = bundle.get("editions") or []
    if not editions:
        return []
    out: list[dict[str, Any]] = []
    for st in editions[0].get("stories") or []:
        tldr = st.get("tldr_md") or _html_to_text(st.get("tldr_html", ""))
        why = st.get("why_md") or _html_to_text(st.get("why_html", ""))
        details = st.get("details_md") or _html_to_text(st.get("details_html", ""))
        stats = st.get("stats") or []
        links = st.get("links") or []
        out.append(
            {
                "number": st.get("number", len(out) + 1),
                "headline": st.get("headline", ""),
                "beat": st.get("rubric", ""),
                "arc": st.get("arc", ""),
                "numbers_raw": "\n".join(f"- {x.get('value', '')} — {x.get('label', '')}" for x in stats),
                "numbers": stats,
                "tldr": tldr,
                "why": why,
                "pull_quote_raw": st.get("pull_quote", ""),
                "details": details,
                "sources_raw": "\n".join(
                    f"- [{lk.get('label', '')}]({lk.get('url', '')})"
                    + (f" — {lk.get('role')}" if lk.get("role") else "")
                    for lk in links
                ),
                "sources": [
                    {"label": lk.get("label", ""), "url": lk.get("url", ""), "role": lk.get("role", "")}
                    for lk in links
                ],
                "raw_block": f"{tldr}\n\n{why}\n\n{details}",
            }
        )
    return out


def _normalize_source_pack(source_pack: str | dict[str, Any] | None) -> dict[str, Any] | None:
    if source_pack is None:
        return None
    if isinstance(source_pack, dict):
        return source_pack
    stripped = source_pack.strip()
    if stripped.startswith("{"):
        return json.loads(stripped)
    return {"raw_text": source_pack}


def load_source_pack(path: str | Path | None) -> dict[str, Any] | None:
    if not path:
        return None
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        return json.loads(text)
    return {"raw_text": text}


def _collect_source_text(pack: dict[str, Any]) -> str:
    parts: list[str] = []
    if pack.get("raw_text"):
        parts.append(str(pack["raw_text"]))
    for key in ("items", "primary_items", "secondary_items", "stories"):
        for item in pack.get(key) or []:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                for fld in ("title", "source", "body", "text", "summary", "quote", "notes", "url"):
                    if item.get(fld):
                        parts.append(str(item[fld]))
                for q in item.get("quotes") or []:
                    parts.append(str(q if isinstance(q, str) else q.get("text", "")))
                for f in item.get("facts") or []:
                    parts.append(str(f))
    for q in pack.get("verbatim_quotes") or []:
        parts.append(str(q if isinstance(q, str) else q.get("text", "")))
    return "\n".join(parts)


def _extract_numeric_tokens(text: str) -> set[str]:
    """Normalize quantitative tokens so `~$500M`, `$500M`, and `500` match cleanly."""
    tokens: set[str] = set()
    plain = _normalize_text(text)
    for m in QUANT_FIGURE_RE.findall(plain):
        compact = re.sub(r"[\s,~]", "", m.lower())
        tokens.add(compact)
        for root in _numeric_roots(m):
            tokens.add(root)
    return tokens


def _check_ungrounded_figures(stories: list[dict[str, Any]], source_text: str) -> list[dict[str, Any]]:
    source_nums = _extract_numeric_tokens(source_text)
    source_raw_roots = _numeric_roots(source_text)
    all_source_roots = source_nums | source_raw_roots
    ungrounded: list[dict[str, Any]] = []

    for st in stories:
        # Check explicit By the Numbers values + TL;DR quantitative figures
        check_fields = [
            ("By the Numbers", " ".join(str(x.get("value", "")) for x in st["numbers"])),
            ("TL;DR", _strip_md(st["tldr"])),
        ]
        seen_fig: set[str] = set()
        for field_name, content in check_fields:
            for fig in QUANT_FIGURE_RE.findall(content):
                fig_clean = fig.strip()
                norm = re.sub(r"[\s,~]", "", fig_clean.lower())
                if norm in seen_fig:
                    continue
                seen_fig.add(norm)
                roots = _numeric_roots(fig_clean)
                if not roots:
                    continue
                # Every numeric root in a range/ratio (e.g., 1¢–10¢, 20:1) must appear in source
                if norm not in source_nums and not roots.issubset(all_source_roots):
                    ungrounded.append(
                        {
                            "story": st["number"],
                            "field": field_name,
                            "figure": fig_clean,
                        }
                    )
    return ungrounded


def _check_quotes(stories: list[dict[str, Any]], source_pack: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (hygiene_issues, fabricated_quotes)."""
    hygiene: list[dict[str, Any]] = []
    fabricated: list[dict[str, Any]] = []

    source_norm = ""
    if source_pack is not None:
        source_norm = _normalize_quote_for_match(_collect_source_text(source_pack))

    for st in stories:
        raw_q = (st.get("pull_quote_raw") or "").strip()
        if not raw_q:
            continue
        body, attribution = _split_quote_and_attribution(raw_q)
        words = _word_list(body)
        if not attribution:
            hygiene.append(
                {
                    "story": st["number"],
                    "issue": "Pull quote is missing attribution ('— Name, Role').",
                    "excerpt": raw_q[:120],
                }
            )
        if len(words) < 6 or len(words) > 26:
            hygiene.append(
                {
                    "story": st["number"],
                    "issue": f"Pull quote length is {len(words)} words (target 8–26 words, excluding attribution).",
                    "excerpt": body[:120],
                }
            )
        if source_pack is not None:
            norm_q = _normalize_quote_for_match(body)
            # Match either whole normalized quote or every substantive phrase around bracketed edits
            pieces = [p.strip() for p in re.split(r"\[[^\]]+\]", _normalize_text(body).lower()) if p.strip()]
            norm_pieces = [re.sub(r"[^a-z0-9\s']", " ", p) for p in pieces]
            norm_pieces = [re.sub(r"\s+", " ", p).strip() for p in norm_pieces if len(p.split()) >= 2]
            in_source = bool(norm_q and norm_q in source_norm)
            if not in_source and norm_pieces and all(p in source_norm for p in norm_pieces):
                in_source = True
            if not in_source:
                fabricated.append(
                    {
                        "story": st["number"],
                        "quote": body,
                        "attribution": attribution,
                    }
                )
    return hygiene, fabricated


def _check_promo_leakage(stories: list[dict[str, Any]], source_pack: dict[str, Any]) -> list[dict[str, Any]]:
    markers = [str(m).strip().lower() for m in (source_pack.get("promo_markers") or []) if str(m).strip()]
    if not markers:
        return []
    leaks: list[dict[str, Any]] = []
    for st in stories:
        haystack = f"{st['headline']} {st['tldr']}".lower()
        for mk in markers:
            if mk in haystack:
                leaks.append({"story": st["number"], "marker": mk, "headline": st["headline"]})
                break
    return leaks


def _check_lead_recall(stories: list[dict[str, Any]], source_pack: dict[str, Any]) -> dict[str, Any] | None:
    expected = source_pack.get("expected_lead_keywords") or []
    if not expected:
        return None
    combined = " ".join(f"{s['headline']} {s['numbers_raw']} {s['tldr']} {s['details']}" for s in stories).lower()
    matched = [kw for kw in expected if str(kw).lower() in combined]
    missing = [kw for kw in expected if str(kw).lower() not in combined]
    return {
        "matched": matched,
        "missing": missing,
        "recall": round(len(matched) / len(expected), 2),
    }


def score_digest(
    content: str | dict[str, Any],
    *,
    source_pack: str | dict[str, Any] | None = None,
    input_format: str = "markdown",
) -> dict[str, Any]:
    """Score a Markdown digest or Issue Bundle JSON with Hard-Fail Gates + Layer A (40 pts)."""
    pack = _normalize_source_pack(source_pack)
    bundle_errors: list[str] = []
    raw_text = ""

    if input_format == "json" or isinstance(content, dict):
        bundle = content if isinstance(content, dict) else json.loads(content)
        bundle_errors = validate_bundle(bundle)
        stories = _stories_from_bundle(bundle)
        raw_text = json.dumps(bundle, ensure_ascii=False)
    else:
        raw_text = content
        stories = parse_raw_stories(raw_text)
        try:
            bundle = ingest_markdown(raw_text)
            bundle_errors = validate_bundle(bundle)
        except Exception as exc:  # noqa: BLE001
            bundle_errors = [f"Markdown ingestion failed: {exc}"]

    if not stories:
        bundle_errors.append("No numbered stories found (expected '## 1. Headline').")

    # Inspect dirty URLs on raw input before normalization
    dirty_urls = find_dirty_urls(raw_text)

    # Hard-Fail Gates
    source_text = _collect_source_text(pack) if pack is not None else ""
    ungrounded = _check_ungrounded_figures(stories, source_text) if pack is not None else []
    quote_hygiene, fabricated_quotes = _check_quotes(stories, pack)
    promo_leaks = _check_promo_leakage(stories, pack) if pack is not None else []
    lead_recall = _check_lead_recall(stories, pack) if pack is not None else None

    hard_gates: dict[str, dict[str, Any]] = {
        "schema_valid": {"passed": len(bundle_errors) == 0, "errors": bundle_errors},
        "clean_urls": {"passed": len(dirty_urls) == 0, "dirty_urls": dirty_urls},
        "grounded_numbers": {
            "passed": True if pack is None else len(ungrounded) == 0,
            "active": pack is not None,
            "ungrounded": ungrounded,
        },
        "verbatim_quotes": {
            "passed": True if pack is None else len(fabricated_quotes) == 0,
            "active": pack is not None,
            "fabricated": fabricated_quotes,
        },
        "no_promo_leakage": {
            "passed": True if (pack is None or not pack.get("promo_markers")) else len(promo_leaks) == 0,
            "active": bool(pack and pack.get("promo_markers")),
            "leaks": promo_leaks,
        },
    }
    failed_gates = [name for name, g in hard_gates.items() if not g["passed"]]

    findings: list[dict[str, Any]] = []

    # 1. coherence_and_dedupe (10 pts)
    coherence = 10
    splices_found: list[dict[str, Any]] = []
    for st in stories:
        prose = f"{st['tldr']}\n\n{st['why']}\n\n{st['details']}"
        for pat in SPLICE_PATTERNS:
            for m in pat.finditer(prose):
                snippet = prose[max(0, m.start() - 25) : m.end() + 55].replace("\n", " ").strip()
                splices_found.append({"story": st["number"], "marker": m.group(0), "excerpt": snippet})
                coherence -= 5
                findings.append(
                    {
                        "dimension": "coherence_and_dedupe",
                        "story": st["number"],
                        "message": f"Topic splice '{m.group(0)}' inside one story (-5 pts).",
                        "excerpt": snippet,
                        "fix": "Move unrelated items into a separate story or an In Brief rail.",
                    }
                )

    duplicate_pairs: list[dict[str, Any]] = []
    for i in range(len(stories)):
        for j in range(i + 1, len(stories)):
            a = stories[i]
            b = stories[j]
            toks_a = _content_tokens(f"{a['headline']} {a['tldr']}")
            toks_b = _content_tokens(f"{b['headline']} {b['tldr']}")
            if not toks_a or not toks_b:
                continue
            jaccard = len(toks_a & toks_b) / len(toks_a | toks_b)
            containment = len(toks_a & toks_b) / min(len(toks_a), len(toks_b))
            if jaccard >= 0.40 or containment >= 0.55:
                duplicate_pairs.append(
                    {
                        "stories": [a["number"], b["number"]],
                        "jaccard": round(jaccard, 2),
                        "containment": round(containment, 2),
                    }
                )
                coherence -= 5
                findings.append(
                    {
                        "dimension": "coherence_and_dedupe",
                        "story": b["number"],
                        "message": f"Story #{a['number']} and Story #{b['number']} overlap heavily (-5 pts).",
                        "excerpt": f"{a['headline']} / {b['headline']}",
                        "fix": "Merge repeat coverage into a single story.",
                    }
                )
    coherence = max(0, coherence)

    # 2. sentence_rhythm (10 pts)
    prose_parts = []
    for st in stories:
        prose_parts.extend([st["tldr"], st["why"], st["details"]])
    readability = compute_readability("\n\n".join(p for p in prose_parts if p.strip()))
    rhythm = 10
    if readability["sentence_count"] > 0:
        for ls in readability["long_sentences"]:
            rhythm -= 2
            findings.append(
                {
                    "dimension": "sentence_rhythm",
                    "story": 0,
                    "message": f"Run-on sentence with {ls['words']} words (limit 32) (-2 pts).",
                    "excerpt": ls["excerpt"],
                    "fix": "Split into two short active sentences.",
                }
            )
        mean_len = readability["mean_sentence_length"]
        if not (12.0 <= mean_len <= 19.5):
            rhythm -= 2
            findings.append(
                {
                    "dimension": "sentence_rhythm",
                    "story": 0,
                    "message": f"Mean sentence length is {mean_len} words (target 12.0–19.5) (-2 pts).",
                    "excerpt": "",
                    "fix": "Tighten long sentences or combine choppy fragments.",
                }
            )
        fk = readability["fk_grade"]
        if not (6.5 <= fk <= 11.5):
            rhythm -= 2
            findings.append(
                {
                    "dimension": "sentence_rhythm",
                    "story": 0,
                    "message": f"Flesch-Kincaid Grade is {fk} (target 6.5–11.5) (-2 pts).",
                    "excerpt": "",
                    "fix": "Swap abstract nouns for plain verbs and shorter words.",
                }
            )
    else:
        rhythm = 0
    rhythm = max(0, rhythm)

    # 3. zero_overlap_and_anti_slop (10 pts)
    anti_slop = 10
    overlaps: list[dict[str, Any]] = []
    cliches_hit: list[str] = []
    duplicate_stats: list[dict[str, Any]] = []

    for st in stories:
        # Pair 1: TL;DR vs Why It Matters
        ng_tw = _ngram_overlap(st["why"], st["tldr"], 4)
        cw_tw = text_overlap_ratio(st["why"], st["tldr"])
        if ng_tw >= 0.15 or cw_tw >= 0.50:
            overlaps.append({"story": st["number"], "pair": "TL;DR vs Why It Matters", "ngram4": round(ng_tw, 2), "content_overlap": round(cw_tw, 2)})
            anti_slop -= 2
            findings.append(
                {
                    "dimension": "zero_overlap_and_anti_slop",
                    "story": st["number"],
                    "message": f"Why It Matters repeats TL;DR (4-gram {ng_tw:.2f}, word overlap {cw_tw:.2f}) (-2 pts).",
                    "excerpt": st["why"][:120],
                    "fix": "State only the trade-off or decision in Why It Matters.",
                }
            )

        # Pair 2: TL;DR vs opening sentence of More Details
        detail_sents = _prose_sentences(st["details"])
        if detail_sents:
            lead = detail_sents[0]
            ng_td = _ngram_overlap(lead, st["tldr"], 4)
            cw_td = text_overlap_ratio(lead, st["tldr"])
            if ng_td >= 0.15 or cw_td >= 0.50:
                overlaps.append({"story": st["number"], "pair": "TL;DR vs More Details lead", "ngram4": round(ng_td, 2), "content_overlap": round(cw_td, 2)})
                anti_slop -= 2
                findings.append(
                    {
                        "dimension": "zero_overlap_and_anti_slop",
                        "story": st["number"],
                        "message": f"More Details opens by echoing TL;DR (4-gram {ng_td:.2f}, word overlap {cw_td:.2f}) (-2 pts).",
                        "excerpt": lead[:120],
                        "fix": "Start More Details with a new fact, example, or counter-argument.",
                    }
                )

        # Pair 3: Pull Quote vs TL;DR / Why It Matters
        if st["pull_quote_raw"]:
            q_body, _ = _split_quote_and_attribution(st["pull_quote_raw"])
            for target_name, target_text in (("TL;DR", st["tldr"]), ("Why It Matters", st["why"])):
                ng_q = _ngram_overlap(q_body, target_text, 4)
                cw_q = text_overlap_ratio(q_body, target_text)
                if ng_q >= 0.15 or cw_q >= 0.55:
                    overlaps.append({"story": st["number"], "pair": f"Pull Quote vs {target_name}", "ngram4": round(ng_q, 2), "content_overlap": round(cw_q, 2)})
                    anti_slop -= 2
                    findings.append(
                        {
                            "dimension": "zero_overlap_and_anti_slop",
                            "story": st["number"],
                            "message": f"Pull Quote echoes {target_name} (-2 pts).",
                            "excerpt": q_body[:120],
                            "fix": "Use a fresh verbatim quote or omit Pull Quote.",
                        }
                    )

        # Duplicate numeric roots inside By the Numbers
        seen_roots: set[str] = set()
        for stat in st["numbers"]:
            val = str(stat.get("value", "")).strip()
            roots = _numeric_roots(val)
            if roots and roots.issubset(seen_roots):
                duplicate_stats.append({"story": st["number"], "value": val})
                anti_slop -= 2
                findings.append(
                    {
                        "dimension": "zero_overlap_and_anti_slop",
                        "story": st["number"],
                        "message": f"Duplicate numeric root '{val}' in By the Numbers (-2 pts).",
                        "excerpt": val,
                        "fix": "Keep each stat card focused on a distinct measure.",
                    }
                )
            seen_roots.update(roots)

    # Check banned AI-slop / consultant clichés across prose (excluding Sources URLs)
    cliche_text = "\n".join(
        f"{st['headline']}\n{st['tldr']}\n{st['why']}\n{st['pull_quote_raw']}\n{st['details']}"
        for st in stories
    ).lower()
    for phrase in BANNED_CLICHES:
        pat = r"\b" + re.escape(phrase) + r"\b"
        if re.search(pat, cliche_text):
            cliches_hit.append(phrase)
            anti_slop -= 2
            findings.append(
                {
                    "dimension": "zero_overlap_and_anti_slop",
                    "story": 0,
                    "message": f"Banned cliché '{phrase}' found (-2 pts).",
                    "excerpt": phrase,
                    "fix": "Replace with a plain, concrete word.",
                }
            )
    anti_slop = max(0, anti_slop)

    # 4. source_hygiene_and_grounding (10 pts)
    hygiene = 10
    for st in stories:
        if not st["sources"]:
            hygiene -= 2
            findings.append(
                {
                    "dimension": "source_hygiene_and_grounding",
                    "story": st["number"],
                    "message": "Story has no listed source link (-2 pts).",
                    "excerpt": st["headline"],
                    "fix": "Add at least one clean canonical link under **Sources**.",
                }
            )
        else:
            missing_roles = [s["label"] for s in st["sources"] if s.get("role") not in VALID_ROLE_TAGS]
            if missing_roles:
                hygiene -= 2
                findings.append(
                    {
                        "dimension": "source_hygiene_and_grounding",
                        "story": st["number"],
                        "message": f"Source missing valid role tag (Primary/Paper/Reporting/Analysis) (-2 pts).",
                        "excerpt": ", ".join(missing_roles[:3]),
                        "fix": "Add '— Primary', '— Paper', '— Reporting', or '— Analysis'.",
                    }
                )

    for du in dirty_urls:
        hygiene -= 3
        findings.append(
            {
                "dimension": "source_hygiene_and_grounding",
                "story": 0,
                "message": f"Dirty URL: {du['reason']} (-3 pts).",
                "excerpt": du["url"][:120],
                "fix": "Unwrap redirects and remove tracking parameters.",
            }
        )

    for qh in quote_hygiene:
        hygiene -= 2
        findings.append(
            {
                "dimension": "source_hygiene_and_grounding",
                "story": qh["story"],
                "message": f"{qh['issue']} (-2 pts).",
                "excerpt": qh["excerpt"],
                "fix": "Quote word-for-word (8–26 words) with '— Name, Title', or omit Pull Quote.",
            }
        )

    for ug in ungrounded:
        hygiene -= 4
        findings.append(
            {
                "dimension": "source_hygiene_and_grounding",
                "story": ug["story"],
                "message": f"Ungrounded figure '{ug['figure']}' in {ug['field']} (-4 pts).",
                "excerpt": ug["figure"],
                "fix": "Verify against the source pack or remove the figure.",
            }
        )

    for fq in fabricated_quotes:
        hygiene -= 4
        findings.append(
            {
                "dimension": "source_hygiene_and_grounding",
                "story": fq["story"],
                "message": "Pull quote does not match source text verbatim (-4 pts).",
                "excerpt": fq["quote"][:120],
                "fix": "Copy the exact quote from the source or omit Pull Quote.",
            }
        )

    for lk in promo_leaks:
        hygiene -= 4
        findings.append(
            {
                "dimension": "source_hygiene_and_grounding",
                "story": lk["story"],
                "message": f"Sponsored/promo item leaked into main story ('{lk['marker']}') (-4 pts).",
                "excerpt": lk["headline"],
                "fix": "Skip sponsored promos during Stage 1 gathering.",
            }
        )
    hygiene = max(0, hygiene)

    dimensions = {
        "coherence_and_dedupe": {"score": coherence, "max": 10},
        "sentence_rhythm": {"score": rhythm, "max": 10},
        "zero_overlap_and_anti_slop": {"score": anti_slop, "max": 10},
        "source_hygiene_and_grounding": {"score": hygiene, "max": 10},
    }
    layer_a_score = sum(d["score"] for d in dimensions.values())

    return {
        "status": "BLOCKED" if failed_gates else "PASS",
        "story_count": len(stories),
        "layer_a_score": layer_a_score,
        "layer_a_max": 40,
        "failed_gates": failed_gates,
        "hard_gates": hard_gates,
        "dimensions": dimensions,
        "metrics": {
            "readability": readability,
            "splices": splices_found,
            "duplicate_pairs": duplicate_pairs,
            "overlaps": overlaps,
            "cliches": cliches_hit,
            "duplicate_stats": duplicate_stats,
            "dirty_urls": dirty_urls,
            "lead_story_recall": lead_recall,
        },
        "findings": findings,
    }
