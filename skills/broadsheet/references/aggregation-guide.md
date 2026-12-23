# Content Gathering & Writing Guide

Use this reference when turning raw emails, feeds, or web links into a structured Broadsheet digest before passing it to `scripts/cli.py`.

## 1. Catch-Up Window & Skipping Noise

1. **Dynamic Window (No Unread Guilt)**: Before scanning Gmail or RSS, compute how long it has been since the reader last checked in:
   ```bash
   python3 <skill_dir>/scripts/cli.py catchup-window --json
   ```
   Use the returned `gmail_query` (clamped between 24 hours and 14 days) and note any `active_arcs` so ongoing stories connect cleanly. Never nag the user about unread counts or missed days.
2. **Quiet-Window Honesty**: If the window only has repeats, promos, or minor chatter with no real news, say so plainly in 1–2 sentences instead of padding an issue.
3. **Pick What Matters**:
   - Prioritize newsletters listed in `priority_sources` (if configured) and trusted publications.
   - Skip marketing blasts, billing receipts, social notifications, and automated alerts.
   - Non-news housekeeping (e.g., subscription or schedule updates) belongs in a short `*Housekeeping note:*` at the end rather than a full story.

## 2. Check Original Sources & Numbers

1. Pick the **3–5 most important original links** across the collected newsletters (official posts, research papers, earnings releases, laws, or first-hand reporting).
2. Open the publisher's direct URL after following redirects and removing tracking parameters like `utm_*` to double-check concrete numbers—prices, test scores, dates, funding amounts, or vote counts.
3. **Strict Source Rule**: Every number in `By the Numbers` or body text MUST be directly verifiable in a cited source. Drop any unchecked or guessed number instead of making it up.
4. **URL Pass-Through Rule**: Copy every cited URL character-for-character from the gathered sources after removing tracking parameters. Never invent, guess, shorten, or alter a URL.
5. **Primary vs. Relay Rule**: When a newsletter cites someone else's survey, filing, or study, name the original data source rather than crediting the newsletter that relayed it.
6. **Publisher Care Paraphrase Rule**: Write in your own words. Never copy 12 or more consecutive words from a source outside an explicit, attributed `Pull Quote` (and never lift 25 or more consecutive words or link paywall-bypass sites).

## 3. Merge Repeat Stories & Compare Writers

- Merge repeat coverage of the same event from multiple newsletters into **3–6 distinct stories**.
- **Single-Event Rule**: Keep one distinct event per numbered story. Never bundle two unrelated events into one story (even without words like "Meanwhile" or "Separately"). Move minor side items into `**Housekeeping**`.
- Put the most important story first as **Story 1**.
- **Compare Writers Rule**: When multiple sources cover the same event, separate original proof (`Primary` or `Paper`) from outside opinions (`Reporting` or `Analysis`). Inside `More Details`, clearly note where trusted writers **agree or disagree** instead of blending everything into one flat voice.
- **Counter-Argument Rule**: When any source notes a drawback, cost, delay, or opposing view, give it its own clear sentence inside `**More Details**`.

## 4. Structured Editorial Markdown Contract (`v1.3`)

Write the issue in this exact Markdown format so `ingest/markdown_adapter.py` fills every box, Arc badge, stat card, and source label cleanly:

```markdown
> **Editor's Note:** One-sentence summary of what actually changed in this window.

## 1. Short, Specific Headline

**Beat**: TECHNOLOGY & AI

**Arc**: Optional Ongoing Story Arc Title

**By the Numbers**
- `$4 / $20` — Opus API pricing per 1M tokens
- `1M tokens` — Context window on both models
- `2x` — Temporary paid usage boost

**What's the TL;DR**
2–3 sentence summary of what changed and the checked headline numbers.

**Why It Matters**
2–3 sentence takeaway tailored to the user's `reader_lens` (e.g., product choices, engineering tradeoffs, budget impact, or policy changes).

**Pull Quote**
Leave this out unless there is a real, word-for-word quote from a source (12–22 words, no links). Never make one up.

**More Details**
2–3 short paragraphs (2–3 sentences each) sharing new facts, where writers agree or disagree, and clean original Markdown links like [Publisher](https://example.com/article).

**Sources**
1. [Official Announcement](https://example.com/announcement) — Primary
2. [Benchmark Paper](https://example.com/paper) — Paper
3. [Industry Coverage](https://example.com/article) — Reporting

**Housekeeping**
Optional short note or count of merged repeat emails.
```

Allowed `**Sources**` role tags: `Primary`, `Paper`, `Reporting`, `Analysis`. Both `— Primary` and `(Primary)` are accepted by the parser, with `— Primary` preferred. Allowed `**Beat**` labels: `TECHNOLOGY & AI`, `AGENTS & WORKFLOWS`, `SECURITY & TRUST`, `POLICY & WORLD`, `MARKETS & FINANCE`, `SCIENCE & HEALTH`, `ENGINEERING & CRAFT`, `MEDIA & CULTURE`.

## 5. Do Not Repeat the Same Point Twice

Every section has **one job**—never echo facts across boxes right next to each other:
- **`What's the TL;DR` (≤ 45 words, 2 sentences max)**: Only what changed during this catch-up window. No background or opinions.
- **`Why It Matters` (≤ 50 words, 2 sentences max)**: Name one concrete product, pricing, build-vs-buy, engineering, or risk decision—what to change, avoid, cap, or test now. Never repeat facts from `TL;DR`, and avoid hollow advice ("leaders should watch", "this is important", "saves time").
- **`By the Numbers` (2–3 distinct, checked figures)**: Each number measures something *different* (for example, Price, Speed, or Timeline)—never the same stat written two ways, and never unchecked numbers.
- **`Pull Quote` (strictly optional, 12–22 words)**: Leave this out unless there is a real, word-for-word quote from a source (12–22 words, no links). Never make one up, and never copy from `TL;DR` or `Why It Matters`.
- **`More Details` (strictly NEW facts + writer views)**: Sentence 1 must open directly with a new mechanic, named example, number, or counter-argument—never restate the headline or `What's the TL;DR`.
- **Sentence Rhythm & Plain English**: Aim for 12–17 words per sentence on average, zero sentences over 32 words, active verbs, and no cliché filler (avoid words like `underscores`, `navigating`, `bifurcating`, `landscape`, `double down`, `delve`, `seamless`, `leverage`, and `robust`).
- **Ongoing Story Arc Rule**: If a topic matches an active Story Arc from `cli.py catchup-window` (or earlier in the week), include `**Arc**: <Exact Arc Title>`, start with `Update:`, and report only what changed since the last step.

## 6. Seen State & Story Arcs

1. After rendering `issue.json`, run:
   ```bash
   python3 <skill_dir>/scripts/cli.py mark-seen issue.json
   ```
   This saves URL hashes and headline fingerprints (never email bodies), updates `last_seen_at` for the next catch-up window, records `**Arc**:` milestones into `~/.config/broadsheet/memory.db` (auto-migrated from `memory.json`), and runs lifecycle/non-destructive compaction automatically (safe to run more than once—it will not create duplicates).
2. If the user's profile defines `digested_label` (for example, `_Broadsheet/Read`), **ask for confirmation before applying Gmail labels** unless the user already requested it in this turn, then note the labeled count in the closing housekeeping line.
