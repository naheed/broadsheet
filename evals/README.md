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
| **3. Summarization & Prose** | 20 | Mean 11.0–19.5 words, 0 over 32 words, FK Grade 4.0–11.5, zero cross-section overlap, zero clichés, `brief` / `editorial` / `in-depth` rules. | P3: Cut noise · Plain English |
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

# Run the 60-day head-to-head memory benchmark (v1.9 JSON vs v2.0 SQLite FTS5)
python3 evals/run_eval.py memory-eval --report evals/results/memory_eval_proof.md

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
python3 evals/run_eval.py hill-climb --label r3-opus --mode api --provider anthropic --model claude-opus-5-6 --prompt-version v3 --with-judge --scenarios J1,J2,J4,X1
python3 evals/run_eval.py leaderboard

# Build your local PII-scrubbed private corpus (gitignored)
python3 evals/build_private_corpus.py --labels "label:Newsletters" --days 60 --dry-run
```

## Instruction checks

Check whether a model follows the hosted server's instructions. It uses the real server code with an in-memory store and made-up news, and calls the Claude API with `ANTHROPIC_API_KEY`, or the OpenAI API with `OPENAI_API_KEY` for a GPT model.

```bash
python3 evals/run_eval.py instructions --model claude-opus-5-6 --runs 5 --out evals/results/instructions.json
```

| Scenario | What must happen |
| --- | --- |
| `first_issue` | A new reader gets an issue in the first reply, and it is recorded. |
| `separate_sources` | An app without Gmail moves only the feeds' place, and doesn't ask to connect Gmail. |
| `mark_read` | "I've read the first story" keeps that story out of a new chat, and the others stay available. |
| `clean_links` | Stories from cluttered newsletters have clean text and only links from the sources. |

Each scenario runs with the `full` instructions, a `short` version (the first 512 characters), and `none`. The `--out` file has every reply and tool call. Read it before you trust a failure.

To run it on GitHub, save the key as the repository secret `ANTHROPIC_API_KEY`, then run the **Instruction checks** workflow.

## How the Eval Rubric Evolves (After Saturation)

In December 2026 Round 3 testing, all four tested frontier models (`claude-opus-5-6`, `claude-sonnet-5-6`, `gpt-6.2-sol`, `gemini-4-neon`) reached `20/20` on all five deterministic stages across the synthetic golden scenarios (`87.5–92.5/100` with cross-family LLM judging). Those deterministic checks now serve as regression guards, not hill-climb targets.

On real 15-email, 4-day inbox packs (`Two-Stage Split`), scores dropped to `61–72/100`. Cross-family judging caught real failures that deterministic `20/20` checks missed: bundling unrelated events without using words like "Meanwhile," crediting a newsletter relay instead of the original survey, mismatching a link title and URL, and dropping a top story when URL cleanup removed its link.

Zero mistakes is still not great journalism. Going forward, the rubric evolves on **two separate tracks**:

### Track 1 — Accuracy & Trust Hygiene (Stages 1–4)

1. **Semantic single-event clustering (Stage 1):** Detect unrelated events bundled into one story even without literal splice words like `Meanwhile,` or `Separately,`.
2. **Primary vs. secondary relay attribution (Stage 4):** Check that stats credit the original survey, filing, or study rather than the newsletter that summarized it.
3. **Link-title-to-URL match (Stage 4):** Flag when a citation's Markdown title describes a different article than its URL points to.
4. **Stage 1 → Stage 2 fact retention and drop audit (Stages 1 & 2):** Flag when a top inbox story is dropped because URL cleanup or truncation lost its link, or when a checked fact in `facts.md` disappears in `digest.md`.

### Track 2 — Layer C: Holistic Editorial Taste & Depth Calibration

Calibrated against human ratings on two public synthetic packs: [`rich_4story_pack.json`](corpus/calibration/rich_4story_pack.json) (voice bake-off via [`bakeoff.py`](bakeoff.py)) and [`three_archetypes_pack.json`](corpus/calibration/three_archetypes_pack.json) (3 distinct story archetypes × 3 depths via [`depth_bakeoff.py`](depth_bakeoff.py): Business & Unit Economics, Policy & Governance without stats, and Technical Release without quotes).

Each depth has its own compression job while Stage 1 (`facts.md`) and memory hold the full vault for follow-up questions:
- **`Brief` (Layer 1 — always visible):** Restraint check (`<= 120` words/story, no `More Details`, no `Pull Quote`, no deep-dive web details).
- **`Editorial` (Layer 2 — unfolds below Layer 1):** Adds concrete example and main counter-view (`< 15%` 4-gram overlap with Layer 1, adaptive block omission, no deep-dive web dump).
- **`Go Deeper` (Layer 3 — unfolds below Layer 2):** Optional `**Go Deeper**` block carrying bounded primary-link and web-search evidence plus `How we got here:` on active arcs (`< 15%` 4-gram overlap with Layers 1 and 2, checked by `eval_additive_layers` in `stages.py`). Nothing above the reader's eye rewrites itself.

Holistic taste dimensions:
1. **The Angle (Insight over recap):** Does each story name the real tension, incentive, or shift instead of neatly restating a release note?
2. **Whole-Story Flow & Adaptive Blocks:** Do headline, stats, TL;DR, `Why It Matters`, pull quote, and `More Details` build one clear argument — and skip optional boxes when they aren't earned?
3. **Whole-Issue Cohesion:** Does Story 1 earn the lead, does `Editor's Note` connect the issue, and do the stories read like one editor curated them?
4. **Voice & Restraint:** Plain English, sharp judgment, calm tone, varied pacing, and zero filler — leaving secondary facts in the vault for `Brief` and `Editorial`.
5. **The Forward Test:** Would a busy product leader finish the issue in 4 minutes, feel smarter, and want to forward it or switch a story into `In-Depth`?

**Calibration gate:** Before using an automated Layer C judge to hill-climb prompts or models, verify it agrees with human pairwise rankings at least **85%** of the time on the calibration packs.

## Privacy rule

Only synthetic or public data belongs in `evals/corpus/` and `evals/fixtures/`. Never commit `evals/private_corpus/` or `evals/results/`.

## Time to the first story

[`delivery_eval.py`](delivery_eval.py) times the wait from the reader's message to the first story, the first 5, and the first 10. A model reads 12 made-up newsletters and calls the real server code.

```bash
OPENAI_API_KEY=... python3 evals/delivery_eval.py --stories 5 10 --runs 5
```

Medians of 5 runs with 5 stories and 4 runs with 10, using GPT-6.2 Sol on December 28, 2026:

| Stories | Page | First story | First 5 | First 10 | Checked issue |
| --- | --- | --- | --- | --- | --- |
| 5 | Waits for the result | 38 s | 38 s | n/a | 38 s |
| 5 | Shows stories as written | 13 s | 22 s | n/a | 38 s |
| 10 | Waits for the result | 48 s | 48 s | 48 s | 48 s |
| 10 | Shows stories as written | 12 s | 21 s | 32 s | 48 s |

- The checked issue includes 16 seconds for the live server to read articles and edit. That was measured once, with 6 stories, and isn't part of each run.
- Issues normally stop at 6 stories. The script lifts that limit to time 10, and leaves out a run that wrote fewer stories than asked.
- Real inboxes take longer to read than these newsletters.
- **Shows stories as written** needs an app that sends the page partial tool input.
