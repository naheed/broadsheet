"""Objective Readability & Reader-Recall analyzer for Broadsheet editorial comparisons.

Splits measurement into two distinct, transparent dimensions:
1. Reading Ease (`ease_score`, 0–100): sentence length, rhythm variance, Flesch-Kincaid Grade,
   Flesch Reading Ease, passive voice ratio, and upfront TL;DR length.
2. Recall Architecture (`recall_structure_score`, 0–100): bold labeled retrieval signposts,
   short chunk ratio (<=60w), concrete numeric/date anchors per 100w, and causal/contrast
   connectors per 100w that glue facts into a lasting mental model.

Also provides `run_blind_recall_proxy` using a neutral third-family model (e.g. `gpt-6.2-sol`)
to answer targeted factual & decision questions from ONLY a finished draft.
"""

from __future__ import annotations

import json
import re
from typing import Any

from evals.hill_climb import _call_generation_api
from evals.scorer import compute_readability, parse_raw_stories

CAUSAL_RE = re.compile(
    r"\b(?:because|so|yet|still|but|instead|therefore|however|while|though|if|unless|since|means?|forces?)\b",
    re.I,
)
PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being)\s+[a-z]+(?:ed|en|wn|pt|lt|nt)\b",
    re.I,
)
ANCHOR_RE = re.compile(
    r"(?:\$\d[\d.,]*[BMKT]?|\b\d+(?:\.\d+)?%|\b\d+:\d+|\b\d+(?:\.\d+)?\s*(?:bps|MW|GB|pts?|points?|x|¢)\b|"
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b|\b20\d{2}\b)",
    re.I,
)
SIGNPOST_RE = re.compile(r"(?m)^\s*(?:[-*•]\s+)?\*\*[^*]{2,40}:\*\*")


def _syllables(word: str) -> int:
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", word.lower())
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def analyze_readability_and_recall(markdown_text: str) -> dict[str, Any]:
    """Compute transparent Reading Ease and Recall Architecture scores for a Markdown digest."""
    stories = parse_raw_stories(markdown_text)
    if not stories:
        return {
            "word_count": 0,
            "sentence_count": 0,
            "ease_score": 0,
            "recall_structure_score": 0,
            "combined_score": 0,
        }

    prose_blocks = [
        "\n\n".join(p for p in (s.get("tldr", ""), s.get("why", ""), s.get("details", "")) if p.strip())
        for s in stories
    ]
    full_prose = "\n\n".join(prose_blocks)
    # Clean bold lead-in labels for sentence stats so "**The caveat:**" doesn't distort rhythm
    cleaned = re.sub(r"(?m)^\s*[-*•]\s+", "", full_prose)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    r = compute_readability(cleaned)

    alpha_words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", cleaned)
    total_words = len(cleaned.split())
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", cleaned.strip()) if len(x.split()) >= 3]
    sent_lens = [len(x.split()) for x in sents] or [0]
    mean_len = sum(sent_lens) / max(1, len(sent_lens))
    variance = sum((n - mean_len) ** 2 for n in sent_lens) / max(1, len(sent_lens))
    stdev = variance ** 0.5

    tot_syl = sum(_syllables(w) for w in alpha_words)
    fre = 206.835 - 1.015 * (len(alpha_words) / max(1, len(sents))) - 84.6 * (tot_syl / max(1, len(alpha_words)))

    passive_hits = len(PASSIVE_RE.findall(cleaned))
    passive_pct = (passive_hits / max(1, len(sents))) * 100.0

    # Recall hooks & structure
    signposts = sum(len(SIGNPOST_RE.findall(s.get("details", ""))) for s in stories)
    chunks: list[str] = []
    for s in stories:
        det = s.get("details", "").strip()
        if not det:
            continue
        for line_or_para in re.split(r"\n\s*\n|(?=^\s*[-*•]\s+)", det, flags=re.M):
            blk = line_or_para.strip()
            if blk:
                chunks.append(blk)
    short_chunks = sum(1 for c in chunks if len(c.split()) <= 60)
    short_chunk_ratio = (short_chunks / len(chunks)) if chunks else 1.0

    anchors = len(ANCHOR_RE.findall(full_prose))
    anchors_per_100w = (anchors / max(1, total_words)) * 100.0

    causal = len(CAUSAL_RE.findall(cleaned))
    causal_per_100w = (causal / max(1, total_words)) * 100.0

    tldr_avg = sum(len(s.get("tldr", "").split()) for s in stories) / len(stories)
    why_avg = sum(len(s.get("why", "").split()) for s in stories) / len(stories)

    # Transparent 0–100 Ease Score (rewards plain words, short crisp sentences, active voice, low TL;DR load)
    ease = (
        0.35 * _clamp((fre - 30.0) / 45.0 * 100.0)  # FRE 30->0, 75->100
        + 0.25 * _clamp(100.0 - max(0.0, mean_len - 13.0) * 8.0)  # 13w or lower = 100
        + 0.20 * _clamp(100.0 - max(0.0, tldr_avg - 38.0) * 2.2)  # crisp <=38w TL;DR = 100
        + 0.20 * _clamp(100.0 - passive_pct * 3.0)  # active voice
    )

    # Transparent 0–100 Recall Architecture Score (rewards signposts, bite-sized chunks, concrete anchors, causal glue)
    signpost_target = max(1, len(stories) * 2)  # ~2 labeled cues per story
    recall_struct = (
        0.30 * _clamp((signposts / signpost_target) * 100.0)
        + 0.25 * (short_chunk_ratio * 100.0)
        + 0.25 * _clamp((anchors_per_100w / 5.0) * 100.0)  # >=5 concrete anchors per 100w = 100
        + 0.20 * _clamp((causal_per_100w / 3.0) * 100.0)  # >=3 causal links per 100w = 100
    )

    return {
        "stories": len(stories),
        "word_count": total_words,
        "est_read_seconds": round((total_words / 238.0) * 60.0),
        "sentence_count": len(sents),
        "mean_sentence_length": round(mean_len, 2),
        "sentence_length_stdev": round(stdev, 2),
        "max_sentence_length": max(sent_lens),
        "fk_grade": round(r["fk_grade"], 2),
        "flesch_reading_ease": round(fre, 1),
        "passive_voice_pct": round(passive_pct, 1),
        "tldr_avg_words": round(tldr_avg, 1),
        "why_avg_words": round(why_avg, 1),
        "labeled_signposts": signposts,
        "chunk_count": len(chunks),
        "short_chunk_ratio": round(short_chunk_ratio, 2),
        "concrete_anchor_per_100w": round(anchors_per_100w, 2),
        "causal_connector_per_100w": round(causal_per_100w, 2),
        "ease_score": round(ease, 1),
        "recall_structure_score": round(recall_struct, 1),
        "combined_score": round((ease + recall_struct) / 2.0, 1),
    }


def run_blind_recall_proxy(
    digest_md: str,
    quiz_questions: list[dict[str, str]],
    *,
    provider: str = "openai",
    model: str = "gpt-6.2-sol",
) -> dict[str, Any]:
    """Ask a neutral third-family model to answer recall questions using ONLY `digest_md`."""
    q_lines = "\n".join(f"{i+1}. {q['question']}" for i, q in enumerate(quiz_questions))
    answer_prompt = (
        "You are a busy reader who just skimmed the newsletter issue below once.\n"
        "Answer each question concisely in 1–2 short sentences using ONLY facts explicitly stated in the issue.\n"
        "If a fact is missing from the issue, write exactly: NOT COVERED\n\n"
        f"## Issue\n{digest_md.strip()}\n\n"
        f"## Questions\n{q_lines}\n\n"
        'Return ONLY valid JSON: {"answers": ["answer 1", "answer 2", ...]}'
    )
    raw_ans, _, _ = _call_generation_api(answer_prompt, provider=provider, model=model, max_out=2048)
    raw_ans = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_ans.strip())
    parsed = json.loads(raw_ans)
    answers = parsed.get("answers") or []

    key_lines = "\n".join(
        f"{i+1}. Q: {q['question']}\n   Expected key fact: {q['expected']}\n   Reader answer: {answers[i] if i < len(answers) else 'NOT COVERED'}"
        for i, q in enumerate(quiz_questions)
    )
    grade_prompt = (
        "Grade each reader answer strictly as:\n"
        "- 2 = complete (captures the core answer AND key qualifiers/numbers)\n"
        "- 1 = partial (core answer right, minor number or secondary clause omitted)\n"
        "- 0 = missed, wrong, vague, or NOT COVERED\n\n"
        f"{key_lines}\n\n"
        'Return ONLY valid JSON: {"grades": [2, 1, 0, ...], "notes": ["short reason", ...]}'
    )
    raw_grade, _, _ = _call_generation_api(grade_prompt, provider=provider, model=model, max_out=1024)
    raw_grade = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_grade.strip())
    g_parsed = json.loads(raw_grade)
    grades = [max(0, min(2, int(x))) for x in (g_parsed.get("grades") or [])]
    max_pts = len(quiz_questions) * 2
    return {
        "model": f"{provider}/{model}",
        "points": sum(grades),
        "max_points": max_pts,
        "accuracy_pct": round((sum(grades) / max(1, max_pts)) * 100.0, 1),
        "details": [
            {
                "question": q["question"],
                "expected": q["expected"],
                "reader_answer": answers[i] if i < len(answers) else "",
                "grade": grades[i] if i < len(grades) else 0,
                "note": (g_parsed.get("notes") or [""])[i] if i < len(g_parsed.get("notes") or []) else "",
            }
            for i, q in enumerate(quiz_questions)
        ],
    }
