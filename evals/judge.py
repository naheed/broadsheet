"""Layer B Editorial Judge rubric (60 points), blind A/B pairwise prompt builder, and score merger.

Designed to work with zero external dependencies:
- Export strict JSON prompts to run in any chat assistant or model (`build_single_judge_prompt`,
  `build_pairwise_judge_prompt`).
- Merge returned JSON back with Layer A scores into the 100-point composite score (`merge_judge_result`).
- Optionally call Gemini, Anthropic, or OpenAI REST APIs via stdlib `urllib` if an API key is set.
"""

from __future__ import annotations

import json
import os
import random
import re
import urllib.error
import urllib.request
from typing import Any

# Each dimension is judged on an anchored 1 / 3 / 5 scale, mapped cleanly to 2 / 7 / 12 (max 60 pts).
SCORE_MAP = {1: 2, 3: 7, 5: 12}

JUDGE_DIMENSIONS: list[dict[str, Any]] = [
    {
        "key": "aggregation_and_selection",
        "label": "Aggregation & Selection",
        "max_points": 12,
        "anchors": {
            "5": "Picks the right lead stories, merges repeat coverage cleanly, skips promos, and keeps one story per dispatch with zero topic splicing.",
            "3": "Mostly picks the right stories, but includes one minor distraction or leaves a loose edge between related notes.",
            "1": "Splices unrelated stories together, buries the lead, duplicates coverage, or promotes sponsor noise.",
        },
    },
    {
        "key": "narrative_voice_and_flow",
        "label": "Narrative Voice & Flow",
        "max_points": 12,
        "anchors": {
            "5": "Reads like a calm, sharp human editor. Plain middle-school English, active verbs, varied rhythm, and smooth paragraph transitions.",
            "3": "Clear and grammatical, but slightly stiff, formulaic, or rushed.",
            "1": "Dense, robotic, choppy, or packed with abstract business jargon.",
        },
    },
    {
        "key": "tldr_precision",
        "label": "TL;DR Precision",
        "max_points": 12,
        "anchors": {
            "5": "Crisp 2-sentence news peg that states exactly what changed with zero secondary stories or filler.",
            "3": "Accurate, but wordy, slightly vague, or sneaks in background.",
            "1": "Wall of clauses, misses the main event, or mixes in unrelated news.",
        },
    },
    {
        "key": "why_it_matters_sharpness",
        "label": "Sharpness of Why It Matters",
        "max_points": 12,
        "anchors": {
            "5": "Names one concrete trade-off, decision, or second-order effect tailored to the reader's lens, with zero repeat of the TL;DR.",
            "3": "Reasonable point, but broad enough to fit almost any tech story.",
            "1": "Repeats the TL;DR or gives empty advice.",
        },
    },
    {
        "key": "depth_and_grounding",
        "label": "Depth & Grounding",
        "max_points": 12,
        "anchors": {
            "5": "Every More Details paragraph adds new mechanics, named examples, or a real counter-argument. Numbers and quotes trace directly to the source.",
            "3": "Adds some detail, but reads like loose notes or has one minor imprecise claim.",
            "1": "Repeats the TL;DR, invents a quote or number, or leans on bad/wrapped links.",
        },
    },
]


def _score_band(total_score: int, failed_gates: list[str]) -> str:
    if failed_gates:
        return "BLOCKED"
    if total_score >= 93:
        return "Gold Example"
    if total_score >= 85:
        return "Publishable Broadsheet Bar"
    if total_score >= 75:
        return "Acceptable"
    return "Fail"


def _format_source_block(source_pack: str | dict[str, Any] | None) -> str:
    if not source_pack:
        return "(No source pack provided. Score grounding based only on internal clarity, source roles, and link cleanliness.)"
    if isinstance(source_pack, str):
        return source_pack.strip()
    return json.dumps(source_pack, indent=2, ensure_ascii=False)


def _format_rubric_text() -> str:
    lines: list[str] = []
    for dim in JUDGE_DIMENSIONS:
        lines.append(f"### {dim['label']} (`{dim['key']}`, max {dim['max_points']} pts)")
        for grade in ("5", "3", "1"):
            lines.append(f"- **{grade}**: {dim['anchors'][grade]}")
    return "\n".join(lines)


def build_single_judge_prompt(
    digest_text: str,
    *,
    source_pack: str | dict[str, Any] | None = None,
    reader_lens: str = "Product Leader Lens",
) -> str:
    """Build a strict JSON-output prompt for Layer B editorial scoring."""
    return (
        "You are a tough, fair human magazine editor grading a Broadsheet digest.\n"
        f"Reader lens: {reader_lens}\n\n"
        "Grade each of the 5 dimensions below using ONLY the integers 1, 3, or 5.\n"
        "Do not reward wordiness or fancy words. Reward plain English, single-story focus, "
        "sharp judgment, concrete examples, real counter-arguments, and verified facts.\n\n"
        "## Rubric\n"
        f"{_format_rubric_text()}\n\n"
        "## Source Material (Ground Truth)\n"
        f"{_format_source_block(source_pack)}\n\n"
        "## Candidate Digest\n"
        f"{digest_text.strip()}\n\n"
        "## Required Output\n"
        "Return ONLY valid JSON with this exact shape (no Markdown fences, no extra prose):\n"
        "{\n"
        '  "scores": {\n'
        '    "aggregation_and_selection": 1 | 3 | 5,\n'
        '    "narrative_voice_and_flow": 1 | 3 | 5,\n'
        '    "tldr_precision": 1 | 3 | 5,\n'
        '    "why_it_matters_sharpness": 1 | 3 | 5,\n'
        '    "depth_and_grounding": 1 | 3 | 5\n'
        "  },\n"
        '  "reasons": {\n'
        '    "aggregation_and_selection": "one short sentence",\n'
        '    "narrative_voice_and_flow": "one short sentence",\n'
        '    "tldr_precision": "one short sentence",\n'
        '    "why_it_matters_sharpness": "one short sentence",\n'
        '    "depth_and_grounding": "one short sentence"\n'
        "  },\n"
        '  "top_fix": "the single highest-value change that would lift this draft most"\n'
        "}\n"
    )


def build_pairwise_judge_prompt(
    digest_a: str,
    digest_b: str,
    *,
    source_pack: str | dict[str, Any] | None = None,
    reader_lens: str = "Product Leader Lens",
    seed: int | None = None,
) -> tuple[str, dict[str, str]]:
    """Build a blind, randomized A/B comparison prompt to prevent position bias.

    Returns `(prompt_text, mapping)` where `mapping` maps `"candidate_1"` and `"candidate_2"`
    back to `"A"` and `"B"`.
    """
    rng = random.Random(seed)
    swap = rng.random() >= 0.5
    if swap:
        c1, c2 = digest_b, digest_a
        mapping = {"candidate_1": "B", "candidate_2": "A"}
    else:
        c1, c2 = digest_a, digest_b
        mapping = {"candidate_1": "A", "candidate_2": "B"}

    prompt = (
        "You are a tough, fair human magazine editor comparing two Broadsheet drafts of the same news.\n"
        f"Reader lens: {reader_lens}\n\n"
        "Judge which draft is better overall using the 5 dimensions below. Do not reward length or jargon.\n\n"
        "## Rubric\n"
        f"{_format_rubric_text()}\n\n"
        "## Source Material (Ground Truth)\n"
        f"{_format_source_block(source_pack)}\n\n"
        "## Candidate 1\n"
        f"{c1.strip()}\n\n"
        "## Candidate 2\n"
        f"{c2.strip()}\n\n"
        "## Required Output\n"
        "Return ONLY valid JSON with this exact shape:\n"
        "{\n"
        '  "winner": "candidate_1" | "candidate_2" | "tie",\n'
        '  "confidence": "high" | "medium" | "low",\n'
        '  "dimension_winners": {\n'
        '    "aggregation_and_selection": "candidate_1" | "candidate_2" | "tie",\n'
        '    "narrative_voice_and_flow": "candidate_1" | "candidate_2" | "tie",\n'
        '    "tldr_precision": "candidate_1" | "candidate_2" | "tie",\n'
        '    "why_it_matters_sharpness": "candidate_1" | "candidate_2" | "tie",\n'
        '    "depth_and_grounding": "candidate_1" | "candidate_2" | "tie"\n'
        "  },\n"
        '  "summary": "2 crisp sentences explaining why the winner beats the other draft"\n'
        "}\n"
    )
    return prompt, mapping


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def merge_judge_result(layer_a_report: dict[str, Any], judge_payload: dict[str, Any] | str) -> dict[str, Any]:
    """Validate Layer B judge JSON and combine with Layer A (40 pts) into a 100-point result."""
    data = _extract_json_object(judge_payload) if isinstance(judge_payload, str) else judge_payload
    raw_scores = data.get("scores") or {}
    reasons = data.get("reasons") or {}

    dim_results: dict[str, dict[str, Any]] = {}
    layer_b_score = 0
    for dim in JUDGE_DIMENSIONS:
        key = dim["key"]
        if key not in raw_scores:
            raise ValueError(f"Judge JSON missing required dimension '{key}'.")
        grade = raw_scores[key]
        if isinstance(grade, bool) or grade not in SCORE_MAP:
            raise ValueError(f"Judge score for '{key}' must be 1, 3, or 5 (got {grade!r}).")
        pts = SCORE_MAP[grade]
        layer_b_score += pts
        dim_results[key] = {
            "grade": grade,
            "points": pts,
            "max": dim["max_points"],
            "reason": str(reasons.get(key, "")),
        }

    layer_a_score = int(layer_a_report["layer_a_score"])
    total_score = layer_a_score + layer_b_score
    failed_gates = list(layer_a_report.get("failed_gates") or [])
    band = _score_band(total_score, failed_gates)

    return {
        "total_score": total_score,
        "total_max": 100,
        "band": band,
        "layer_a_score": layer_a_score,
        "layer_a_max": 40,
        "layer_b_score": layer_b_score,
        "layer_b_max": 60,
        "failed_gates": failed_gates,
        "layer_b_dimensions": dim_results,
        "top_fix": str(data.get("top_fix", "")),
        "layer_a": layer_a_report,
    }


def _http_post_json(url: str, headers: dict[str, str], body: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def call_judge_api(prompt: str, *, provider: str = "auto", model: str | None = None) -> dict[str, Any]:
    """Optionally call an LLM judge API using stdlib urllib. Raises RuntimeError if no key is configured."""
    if provider == "auto":
        if os.environ.get("GEMINI_API_KEY"):
            provider = "gemini"
        elif os.environ.get("ANTHROPIC_API_KEY"):
            provider = "anthropic"
        elif os.environ.get("OPENAI_API_KEY"):
            provider = "openai"
        else:
            raise RuntimeError(
                "No judge API key found (set GEMINI_API_KEY, ANTHROPIC_API_KEY, or OPENAI_API_KEY), "
                "or use `python3 evals/run_eval.py judge-prompt` to run the prompt in your assistant."
            )

    try:
        if provider == "gemini":
            key = os.environ["GEMINI_API_KEY"]
            mdl = model or "gemini-2.5-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={key}"
            resp = _http_post_json(
                url,
                {},
                {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                },
            )
            text = resp["candidates"][0]["content"]["parts"][0]["text"]
            return _extract_json_object(text)

        if provider == "anthropic":
            key = os.environ["ANTHROPIC_API_KEY"]
            mdl = model or "claude-sonnet-4-5"
            resp = _http_post_json(
                "https://api.anthropic.com/v1/messages",
                {"x-api-key": key, "anthropic-version": "2023-06-01"},
                {
                    "model": mdl,
                    "max_tokens": 800,
                    "temperature": 0.0,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            text = resp["content"][0]["text"]
            return _extract_json_object(text)

        if provider == "openai":
            key = os.environ["OPENAI_API_KEY"]
            mdl = model or "gpt-4.1-mini"
            resp = _http_post_json(
                "https://api.openai.com/v1/chat/completions",
                {"Authorization": f"Bearer {key}"},
                {
                    "model": mdl,
                    "temperature": 0.0,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            text = resp["choices"][0]["message"]["content"]
            return _extract_json_object(text)
    except (KeyError, IndexError, urllib.error.URLError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Judge API call failed ({provider}): {exc}") from exc

    raise ValueError(f"Unsupported judge provider: {provider!r}")
