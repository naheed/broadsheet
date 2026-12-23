# Broadsheet Content Quality Evals

This folder holds a zero-dependency Python harness to score and improve how Broadsheet gathers, groups, and writes stories.

## How the 100-point rubric works

Every digest is checked in two layers plus five Hard-Fail Gates.

### Hard-Fail Gates (pass or `BLOCKED`)

Any failure marks the run `BLOCKED`, no matter how high the score is:

- **`schema_valid`**: Parses cleanly with Broadsheet's own `ingest_markdown` and passes `validate_bundle`.
- **`clean_urls`**: No wrapped redirect URLs (such as `google.com/url` or `substack.com/redirect`) and no tracking parameters (`utm_*`, `fbclid`, `gclid`).
- **`grounded_numbers`** *(when `--sources` is passed)*: Every figure in `By the Numbers` and `TL;DR` traces back to the source pack.
- **`verbatim_quotes`** *(when `--sources` is passed)*: Any `Pull Quote` matches the source text word-for-word.
- **`no_promo_leakage`** *(when `promo_markers` exist)*: Sponsored promos stay out of main stories.

### Layer A — Automatic Checks (40 points)

Coded in [`scorer.py`](scorer.py) and run locally in milliseconds:

| Check | Points | What passes |
| --- | --- | --- |
| **Single-story coherence & dedupe** | 10 | Zero `Meanwhile,` / `Separately,` splices inside a story; no duplicate stories in the same issue. |
| **Sentence rhythm** | 10 | Mean sentence length 12.0–19.5 words, 0 sentences over 32 words, Flesch-Kincaid Grade 6.5–11.5. |
| **Zero overlap & anti-slop** | 10 | Under 15% 4-gram overlap across sections; distinct numbers in `By the Numbers`; zero banned clichés. |
| **Source hygiene & grounding** | 10 | Valid source role tags (`Primary`, `Paper`, `Reporting`, `Analysis`), clean links, attributed quotes, grounded facts. |

### Layer B — Editorial Judge (60 points)

Coded in [`judge.py`](judge.py). Each of five checks is scored `1` (`2 pts`), `3` (`7 pts`), or `5` (`12 pts`):

1. **Aggregation & Selection** (12 pts)
2. **Narrative Voice & Flow** (12 pts)
3. **TL;DR Precision** (12 pts)
4. **Sharpness of Why It Matters** (12 pts)
5. **Depth & Grounding** (12 pts)

### Score bands

- **`BLOCKED`**: Failed at least one Hard-Fail Gate.
- **`< 75`**: Fail — tighten the lowest-scoring rule or prompt.
- **`75–84`**: Acceptable draft.
- **`85–92`**: Publishable Broadsheet bar.
- **`93+`**: Gold example — save it as a reference example.

## Commands

Run from the repo root:

```bash
# Built-in benchmark across bad baseline, clean rewrite, and sample-digest.md
python3 evals/run_eval.py benchmark

# Score one digest (raw Markdown or Issue Bundle JSON)
python3 evals/run_eval.py score evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json

# Compare baseline vs candidate side by side
python3 evals/run_eval.py compare evals/fixtures/bad_baseline.md evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json

# Export the Layer B judge prompt (run in any chat model, then merge with --judge-json)
python3 evals/run_eval.py judge-prompt evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json --out prompt.txt

# Export a blind randomized A/B comparison prompt (avoids order bias)
python3 evals/run_eval.py judge-pairwise evals/fixtures/bad_baseline.md evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json --out pairwise.txt

# Log an experiment run to evals/results/history.jsonl (gitignored)
python3 evals/run_eval.py log-run --label rewrite-v1 --model gemini-4-neon --digest evals/fixtures/good_candidate.md --sources evals/fixtures/golden_pack.json
```

If you set `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, or `OPENAI_API_KEY`, pass `--run-judge` to `score` to call Layer B directly with Python's standard library.

## Privacy rule

Keep only public or synthetic fixtures inside `evals/fixtures/`. Never commit real inbox bodies, personal Gmail labels, or private share links.
