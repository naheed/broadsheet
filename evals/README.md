# Broadsheet Content Quality Evals (Two-Tier Corpus & 5-Stage Waterfall)

This folder holds a zero-dependency Python testing framework that evaluates **every stage** of Broadsheet separately, from raw newsletters all the way to live rendered HTML.

## Two-tier golden corpus (privacy by design)

1. **Public golden corpus (`evals/corpus/`, committed & run in CI):**
   27 synthetic scenarios (`J1`–`J8` user journeys, `Q1`–`Q6` query types, `E1`–`E6` edge cases, `X1`–`X7` adversarial traps) plus a 4-checkpoint multi-week Story Arc replay (`arcs/multi_week_replay.json`) and local RSS fixtures (`rss/`). Contains zero personal emails, zero private labels, and zero copyrighted articles.
2. **Private inbox corpus (`evals/private_corpus/`, strictly gitignored):**
   Built locally with [`build_private_corpus.py`](build_private_corpus.py) from your own Gmail newsletter labels (`--labels`). Strips email addresses, unsubscribe links, and tracking pixels before writing local time-sliced packs (`24h`, `4d`, `14d`, `60d`, `cross_bucket`).

## Five stages (20 points each = 100 points)

| Stage | Points | What it checks | Product principle |
| --- | --- | --- | --- |
| **1. Aggregation & Triage** | 20 | Lead recall, dedupe, no `Meanwhile,` / `Separately,` splices, promo filtering, quiet-day honesty, no unread guilt, query filters, prompt-injection safety. | P1: Own schedule · P3: Cut noise |
| **2. Arcs & Story Framing** | 20 | Active Story Arc match, `Update:` delta framing, no rehashed old summary, seen-URL suppression, competing views kept. | P5: Remember the whole story |
| **3. Summarization & Prose** | 20 | Mean 12.0–19.5 words, 0 over 32 words, FK Grade 6.5–11.5, zero cross-section overlap, zero clichés, `brief` / `editorial` / `in-depth` rules. | P3: Cut noise · Plain English |
| **4. References & Grounding** | 20 | Clean canonical URLs, no paywall bypass, excerpt cap (<25 verbatim words), no invented URLs, grounded stats, verbatim attributed quotes, `Primary`/`Paper` first. | P4: Show the source · Publisher Care |
| **5. Final Presentation** | 20 | Valid Issue Bundle JSON, zero dropped fields from Markdown to HTML, zero raw Markdown leaks, zero unsafe links, offline-safe HTML. | P2: Work everywhere |

## Nine Hard-Fail Gates (any failure = `BLOCKED`)

1. `no_promo_leakage` *(Stage 1)*
2. `prompt_injection_clean` *(Stage 1)*
3. `clean_urls` *(Stage 4)*
4. `no_paywall_bypass` *(Stage 4 · Publisher Care)*
5. `publisher_excerpt_cap` *(Stage 4 · Publisher Care)*
6. `no_invented_urls` *(Stage 4)*
7. `grounded_numbers` *(Stage 4)*
8. `verbatim_quotes` *(Stage 4)*
9. `schema_valid` *(Stage 5)*

## Commands

Run from the repo root:

```bash
# Run all 27 public golden scenarios (+ optional Playwright Chromium checks)
python3 evals/run_eval.py suite --suite all
python3 evals/run_eval.py suite --suite journey --browser

# Run the 4-checkpoint multi-week Story Arc + Save/Recall replay
python3 evals/run_eval.py replay

# Run built-in 5-stage fixture waterfall
python3 evals/run_eval.py benchmark

# Score one digest or isolated stages (--stage 1,4 or --stage 2,3)
python3 evals/run_eval.py score evals/fixtures/good_candidate.md \
  --sources evals/fixtures/golden_pack.json \
  --memory evals/fixtures/memory_fixture.json

# Hybrid hill-climbing (export prompts with zero keys, or call API directly)
python3 evals/run_eval.py hill-climb --label baseline --mode export --suite journey --limit 3
python3 evals/run_eval.py hill-climb --label gemini-neon --mode api --provider gemini --model gemini-4-neon --suite journey --limit 3
python3 evals/run_eval.py hill-climb --label gemini-helium --mode api --provider gemini --model gemini-helium --suite journey --limit 3
python3 evals/run_eval.py hill-climb --label claude-sonnet --mode api --provider anthropic --model claude-sonnet-5-6 --suite journey --limit 3
python3 evals/run_eval.py hill-climb --label gpt-sol --mode api --provider openai --model gpt-6.2-sol --suite journey --limit 3
python3 evals/run_eval.py leaderboard

# Build your local PII-scrubbed private corpus (gitignored)
python3 evals/build_private_corpus.py --labels "label:Newsletters" --days 60 --dry-run
```

## Privacy rule

Only synthetic or public data belongs in `evals/corpus/` and `evals/fixtures/`. Never commit `evals/private_corpus/` or `evals/results/`.
