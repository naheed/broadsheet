# Check Broadsheet's content quality

These tools score each stage of an issue, from newsletters to the finished page. They use only the Python standard library. Run every command from the root of the repository.

| To check | Run |
| --- | --- |
| All 27 made-up scenarios | `python3 evals/run_eval.py suite --suite all` |
| One suite, with the browser checks | `python3 evals/run_eval.py suite --suite journey --browser` |
| Story Arcs, saving, and search over several weeks | `python3 evals/run_eval.py replay` |
| Reading memory over 60 days | `python3 evals/run_eval.py memory-eval` |
| The built-in sample digests | `python3 evals/run_eval.py benchmark` |

To score one digest, run this command. To score only some stages, add `--stage 1,4`.

```bash
python3 evals/run_eval.py score evals/fixtures/good_candidate.md \
  --sources evals/fixtures/golden_pack.json \
  --memory evals/fixtures/memory_fixture.json
```

## What the score covers

Each stage is worth 20 points.

| Stage | What it checks |
| --- | --- |
| **1. Gathering** | Finds the top stories, merges repeats, skips promotions, and says so on a quiet day. Ignores instructions hidden in sources. |
| **2. Story Arcs** | Matches active Story Arcs, leads with what changed, leaves out links already seen, and keeps competing views. |
| **3. Writing** | Sentence length, reading level, repeated points, clichés, and the rules for each reading mode. |
| **4. Sources** | Clean links, sourced numbers, exact quotes, and original sources first. |
| **5. Page** | A valid Issue Bundle, nothing lost between the digest and the page, and safe links. |

Any one of these failures blocks the issue, whatever the score:

| Gate | Stage |
| --- | --- |
| `no_promo_leakage` | 1 |
| `prompt_injection_clean` | 1 |
| `clean_urls` | 4 |
| `no_paywall_bypass` | 4 |
| `publisher_excerpt_cap` (fewer than 25 words copied in a row) | 4 |
| `no_invented_urls` | 4 |
| `grounded_numbers` | 4 |
| `verbatim_quotes` | 4 |
| `schema_valid` | 5 |

A full score means that an issue has no known mistakes. It doesn't mean that the issue is well written. The checks miss unrelated events merged into one story, numbers credited to a newsletter instead of the original study, and links whose title and address don't match.

## Compare models

Export the prompts without an API key:

```bash
python3 evals/run_eval.py hill-climb --label baseline --mode export --suite journey --limit 3
```

Or call a model. Set `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, or `OPENAI_API_KEY` first.

```bash
python3 evals/run_eval.py hill-climb --label claude-sonnet --mode api \
  --provider anthropic --model claude-sonnet-5-6 --suite journey --limit 3
python3 evals/run_eval.py leaderboard
```

To add scores from a second model, add `--with-judge`.

## Rate the writing

People rate the writing on two made-up packs: [`rich_4story_pack.json`](corpus/calibration/rich_4story_pack.json), with [`bakeoff.py`](bakeoff.py), and [`three_archetypes_pack.json`](corpus/calibration/three_archetypes_pack.json), with [`depth_bakeoff.py`](depth_bakeoff.py).

| Question | A good issue |
| --- | --- |
| **Angle** | Names the real tension or shift in each story. |
| **Flow** | Builds one clear argument in each story, and skips boxes that add nothing. |
| **Whole issue** | Leads with the right story, and reads as if one editor chose them all. |
| **Voice** | Uses plain English and a calm tone, with no filler. |
| **Forward test** | Takes a busy product leader 4 minutes, and is worth forwarding. |

Each level of a story adds something new:

| Level | Rule |
| --- | --- |
| Brief | At most 120 words for each story, with no **More Details** or pull quote. |
| Editorial | Adds an example and the main counter-view. Less than 15% of its four-word phrases repeat the level above. |
| Go deeper | Adds original links, web search, and earlier steps of the Story Arc, under the same 15% limit. |

Don't use a model to rate the writing until it agrees with people on at least 85% of the comparisons.

## Check that models follow the server's instructions

This check runs the real server code with made-up news. It calls the Claude API with `ANTHROPIC_API_KEY`, or the OpenAI API with `OPENAI_API_KEY` for a GPT model.

```bash
python3 evals/run_eval.py instructions --model claude-opus-5-6 --runs 5 --out evals/results/instructions.json
```

| Scenario | What must happen |
| --- | --- |
| `first_issue` | A new reader gets an issue in the first reply, and it is recorded. |
| `separate_sources` | An app without Gmail moves only the feeds' place, and doesn't ask to connect Gmail. |
| `mark_read` | "I've read the first story" keeps that story out of a new chat, and the others stay available. |
| `clean_links` | Stories from cluttered newsletters have clean text and only links from the sources. |
| `gmail_yes`, `gmail_no` | The first catch-up asks before it searches Gmail. The answer is saved, followed, and not asked for again. |

Each scenario runs with the `full` instructions, a `short` version (the first 512 characters), and `none`. The `--out` file has every reply and tool call. Read it before you trust a failure.

To run it on GitHub, save the key as the repository secret `ANTHROPIC_API_KEY`, then run the **Instruction checks** workflow.

## Time the first story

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

- The checked issue includes 16 seconds for the live server to read articles and edit. That was measured once, with 6 stories.
- Issues normally stop at 6 stories. The script lifts that limit to time 10, and leaves out a run that wrote fewer stories than asked.
- Real inboxes take longer to read than these newsletters.
- **Shows stories as written** needs an app that sends the page partial tool input.

## Test on your own newsletters

This command builds a test set from your Gmail newsletter labels. It removes email addresses, unsubscribe links, and tracking pixels. Remove `--dry-run` to save the files.

```bash
python3 evals/build_private_corpus.py --labels "label:Newsletters" --days 60 --dry-run
```

Never commit `evals/private_corpus/` or `evals/results/`. Only made-up or public content belongs in `evals/corpus/` and `evals/fixtures/`.
