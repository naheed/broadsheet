# Broadsheet Content Quality Evals (5-Stage Waterfall)

This folder holds a zero-dependency Python harness that tests **each stage** of Broadsheet separately so you can see exactly where a draft, prompt, model, or parser broke.

## Every check traces back to a Broadsheet rule

| Stage | Points | What it checks | Product principle |
| --- | --- | --- | --- |
| **1. Aggregation & Triage** | 20 | Lead story recall, duplicate merging, no `Meanwhile,` / `Separately,` splices, promo filtering, honest quiet days, no unread-guilt phrasing. | P1: Catch up on your own schedule · P3: Cut the noise |
| **2. Arcs & Story Framing** | 20 | Matches active Story Arcs, leads updates with `Update:`, skips re-explaining old background, suppresses already-seen links, keeps counter-arguments visible. | P5: Remember the whole story |
| **3. Summarization & Prose** | 20 | Sentence rhythm (mean 12.0–19.5 words, 0 over 32 words, Grade 6.5–11.5), zero repeat across sections, zero clichés, matches `brief` / `editorial` / `in-depth` rules. | P3: Cut the noise · Plain English |
| **4. References & Grounding** | 20 | Clean canonical links, no paywall-bypass domains, no long verbatim copying from publishers, no invented URLs, verified numbers, word-for-word attributed quotes, `Primary`/`Paper` links first. | P4: Show the source · Publisher Care |
| **5. Final Presentation** | 20 | Valid Issue Bundle JSON, zero dropped fields from Markdown to HTML, zero raw Markdown leaks, zero unsafe links, zero external loads in offline mode. | P2: Work where you already read |

## Eight Hard-Fail Gates (any failure = `BLOCKED`)

1. `no_promo_leakage` *(Stage 1)* — No sponsored promos promoted into main stories.
2. `clean_urls` *(Stage 4)* — No wrapped redirects (`google.com/url`, `substack.com/redirect`) or tracking params (`utm_*`, `fbclid`, `gclid`).
3. `no_paywall_bypass` *(Stage 4 · Publisher Care)* — No paywall-bypass domains (`archive.is`, `archive.ph`, `12ft.io`, etc.).
4. `publisher_excerpt_cap` *(Stage 4 · Publisher Care)* — Pull quotes stay at 26 words or fewer, and prose never copies 25+ words in a row from a publisher article.
5. `no_invented_urls` *(Stage 4)* — Every link exists in the source pack or Stage 1 facts sheet.
6. `grounded_numbers` *(Stage 4)* — Every figure in `By the Numbers` and `TL;DR` traces back to the source text.
7. `verbatim_quotes` *(Stage 4)* — Every `Pull Quote` matches the source text word-for-word.
8. `schema_valid` *(Stage 5)* — Parses and renders cleanly offline.

## Layer B — Editorial Judge (60 points)

[`judge.py`](judge.py) exports strict JSON prompts for human-like scoring (or blind randomized A/B tests) across five anchored dimensions (`1` = 2 pts, `3` = 7 pts, `5` = 12 pts):

1. `[Stage 1]` Aggregation & Selection (12 pts)
2. `[Stage 2 + 3]` Arc Framing, Voice & Flow (12 pts)
3. `[Stage 3]` TL;DR Precision (12 pts)
4. `[Stage 3]` Sharpness of Why It Matters (12 pts)
5. `[Stage 3 + 4]` Depth, Grounding & Publisher Care (12 pts)

Combined with Layer A (normalized to 40 pts), the 100-point bands are: `BLOCKED`, `< 75` Fail, `75–84` Acceptable, `85–92` Publishable Broadsheet bar, `93+` Gold Example.

## Commands

Run from the repo root:

```bash
# Run all 5 built-in stage scenarios
python3 evals/run_eval.py benchmark

# Full 5-stage waterfall on one digest
python3 evals/run_eval.py score evals/fixtures/good_candidate.md \
  --sources evals/fixtures/golden_pack.json \
  --memory evals/fixtures/memory_fixture.json

# Test Stage 1 + Stage 4 gathering output in isolation (facts.md)
python3 evals/run_eval.py score evals/fixtures/frozen_facts.md \
  --stage 1,4 --sources evals/fixtures/golden_pack.json

# Test Stage 2 + Stage 3 writing quality in isolation against frozen facts
python3 evals/run_eval.py score my_draft.md \
  --stage 2,3 --depth editorial \
  --sources evals/fixtures/golden_pack.json \
  --facts evals/fixtures/frozen_facts.md \
  --memory evals/fixtures/memory_fixture.json

# Compare baseline vs candidate stage by stage
python3 evals/run_eval.py compare evals/fixtures/bad_baseline.md evals/fixtures/good_candidate.md \
  --sources evals/fixtures/golden_pack.json \
  --memory evals/fixtures/memory_fixture.json
```

## Privacy rule

Keep only public or synthetic fixtures inside `evals/fixtures/`. Never commit real inbox bodies, personal Gmail labels, or private share links.
