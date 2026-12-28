# Content Gathering & Writing Guide

Use this reference when turning raw emails, feeds, or web links into a structured Broadsheet digest before passing it to `scripts/cli.py`.

## 1. Catch-Up Window & Skipping Noise

1. **Dynamic Window (No Unread Guilt)**: Before scanning Gmail or RSS, compute how long it has been since the reader last checked in:
   ```bash
   python3 <skill_dir>/scripts/cli.py catchup-window --json
   ```
   Use the returned `gmail_query` and note any `active_arcs` so ongoing stories connect cleanly. `recent_headlines` lists what the last issues covered, so say what changed instead of repeating it. Never nag the user about unread counts or missed days.
2. **Quiet-Window Honesty**: If the window only has repeats, promos, or minor chatter with no real news, say so plainly in 1–2 sentences instead of padding an issue.
3. **Pick What Matters**:
   - Prioritize newsletters listed in `priority_sources` (if configured) and trusted publications.
   - Skip marketing blasts, billing receipts, social notifications, and automated alerts.
   - Use `**Housekeeping**` only for what the reader needs to know, such as a source that failed. Don't report what you scanned, skipped, or left unchanged.

### Issue styles

`catchup-window` returns an `issue_style` that fits how long the reader has been away. Every style is one issue. Never show a backlog or a list of missed days.

| `issue_style` | When | What to write |
| --- | --- | --- |
| `first-issue` | First visit | Everything that matters from the last 48 hours. |
| `catch-up` | Up to 14 days away | Everything that matters from the whole gap. |
| `what-still-matters` | 15–60 days away | The stories that lasted, each written as where it stands now. Scan subject lines across the whole gap first, then open only the messages you need. Leave out launches and claims that nobody followed up. In the Editor's Note, say how long the gap was and roughly how many stories you left out. |
| `where-things-stand` | More than 60 days away | One short update for each active Story Arc in `hot_roster`, checked against new sources, then the main stories from the last 7 days. Say in the Editor's Note that the issue doesn't cover the whole gap. Offer to trim the newsletter list. |

A story the reader has read comes back only when something important changed. Start it with `Update:`, say what changed, and cite the new source.

## 2. Check Original Sources & Numbers

1. Find the **original link for each story** (official posts, research papers, earnings releases, laws, or first-hand reporting).
2. Open the publisher's direct URL after following redirects and removing tracking parameters like `utm_*` to double-check concrete numbers—prices, test scores, dates, funding amounts, or vote counts.
3. **Strict Source Rule**: Every number in `By the Numbers` or body text MUST be directly verifiable in a cited source. Drop any unchecked or guessed number instead of making it up.
4. **URL Pass-Through & Deep-Link Rule**: Copy every cited URL character-for-character from the gathered sources after removing tracking parameters. Never invent, guess, shorten, or alter a URL. Link to the exact article, paper, or newsletter web post (*"View in browser"*), never a bare homepage. Never use a link that signs the reader in or unsubscribes them.
5. **Gmail Search Link**: Only if a Gmail newsletter has no public web post, link a search for its subject keywords, such as `[Open in Gmail](https://mail.google.com/mail/u/0/#search/Subject+Keywords)`. Never put a raw message ID in the link. For Outlook, name the newsletter without a link. Broadsheet keeps these links in the issue but never saves them to reading memory.
6. **Primary vs. Relay Rule**: When a newsletter cites someone else's survey, filing, or study, name the original data source rather than crediting the newsletter that relayed it.
7. **Publisher Care Paraphrase Rule**: Write in your own words. Never copy 12 or more consecutive words from a source outside an explicit, attributed `Pull Quote` (and never lift 25 or more consecutive words or link paywall-bypass sites).

## 3. Merge Repeat Stories & Compare Writers

- Merge repeat coverage of the same event from multiple newsletters into **distinct stories**, one for everything that matters to the reader, most important first. An issue has no target length. On a quiet day, two new stories are better than five padded ones.
- **Single-Event Rule**: Keep one distinct event per numbered story. Never bundle two unrelated events into one story (even without words like "Meanwhile" or "Separately"). Move minor side items into `**In Brief**`.
- **Headline Rule**: Write each headline as one claim, in 12 words or fewer.
- Put the most important story first as **Story 1**.
- **Compare Writers Rule**: When multiple sources cover the same event, separate original proof (`Primary` or `Paper`) from outside opinions (`Reporting` or `Analysis`). Inside `More Details`, clearly note where trusted writers **agree or disagree** instead of blending everything into one flat voice.
- **Counter-Argument Rule**: When any source notes a drawback, cost, delay, or opposing view, give it its own clear sentence inside `**More Details**`.

## 4. Structured Editorial Markdown Contract (`v2.0`)

Write the issue in this exact Markdown format so `ingest/markdown_adapter.py` fills every section, Arc tag, stat bar, and source strip cleanly:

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
One sentence on what changed, in 25 words or fewer.

**Why It Matters**
One or two sentences, in 25 words or fewer, tailored to the user's `reader_lens` (e.g., product choices, engineering tradeoffs, budget impact, or policy changes).

**Pull Quote**
Leave this out unless there is a real, word-for-word quote from a source (12–22 words, no links). Never make one up.

**More Details**
As many short paragraphs as the story needs, sharing new facts, where writers agree or disagree, and clean original Markdown links like [Publisher](https://example.com/article).

**Go Deeper**
**Background.** What came before, who is involved, and any term the reader needs, with links.

**What the original shows.** The main finding, with its numbers and limits, linked to the original.

**What's disputed or new.** Other views, and updates since it was published, with links.

**Read the original.** [Original title](https://example.com/paper), and one line on what is worth reading there.

**Sources**
1. [Official Announcement](https://example.com/announcement) — Primary
2. [Benchmark Paper](https://example.com/paper) — Paper
3. [Industry Coverage](https://example.com/article) — Reporting
4. [Pricing FAQ](https://example.com/faq) — Primary (Go Deeper)

**In Brief**
- Short one-line update that does not need a full story ([Publisher](https://example.com/note)).

**Housekeeping**
Optional short note, such as a source that failed.
```

Allowed `**Sources**` role tags: `Primary`, `Paper`, `Reporting`, `Analysis`. Both `— Primary` and `(Primary)` are accepted by the parser, with `— Primary` preferred. Adding `(Go Deeper)` places a source under `More sources` inside the expanded `Go deeper` section (links that only appear inside `**Go Deeper**` are also tagged automatically). Put minor side news in `**In Brief**`. Allowed `**Beat**` labels: `TECHNOLOGY & AI`, `AGENTS & WORKFLOWS`, `SECURITY & TRUST`, `POLICY & WORLD`, `MARKETS & FINANCE`, `SCIENCE & HEALTH`, `ENGINEERING & CRAFT`, `MEDIA & CULTURE`.

## 5. Do Not Repeat the Same Point Twice & Adaptive Blocks

Every section has **one job**—never echo facts across layers right next to each other, and omit optional blocks when a story has not earned them:
- **`What's the TL;DR` (one sentence, ≤ 25 words)**: Only what changed during this catch-up window. Move other facts to `More Details`. No background or opinions.
- **`Why It Matters` (≤ 25 words, 2 sentences max)**: Name one concrete product, pricing, build-vs-buy, engineering, or risk decision—what to change, avoid, cap, or test now. Never repeat facts from `TL;DR`, and avoid hollow advice ("leaders should watch", "this is important", "saves time").
- **`By the Numbers` (optional, 2–3 distinct checked figures)**: Leave this out completely on qualitative stories (such as policy disputes or standards debates). Each number measures something *different* (for example, Price, Speed, or Timeline)—never the same stat written two ways, and never unchecked numbers.
- **`Pull Quote` (optional, 12–22 words)**: Leave this out unless there is a real, word-for-word quote from a source (12–22 words, no links). Never make one up, and never copy from `TL;DR` or `Why It Matters`.
- **`More Details` (no length limit)**: Let the source set the length. A brief announcement may need one paragraph, and a study, court case, or long analysis may need six or more. Cover how it works, the strongest evidence with its figures, a concrete example, and the limits or objections. Stop when the substance runs out, and never pad. Sentence 1 must open directly with a new mechanic, named example, number, or counter-argument—never restate the headline or `What's the TL;DR`. Use short bold micro-paragraph lead-ins (for example, `**Follow one refund.**`) so readers can scan easily.
- **`Go Deeper` (no length limit)**: Write it for every story whose sources hold more than `More Details` can carry. Leave it out of a story that `More Details` already covers. Give the reader the context they need before they open the original, in the order shown above, with several paragraphs for a part that needs them. Use past Story Arc steps as background when they exist. Leave out any part you can't source. Every claim must trace to primary docs, recent web updates, or past Story Arc history, and must not repeat an earlier layer. When a reader asks to go deeper on another story, tell them that it starts a new web search and can take up to a minute.
- **Sentence Rhythm & Plain English**: Aim for 12–17 words per sentence on average, zero sentences over 32 words, active verbs, and no cliché filler (avoid words like `underscores`, `navigating`, `bifurcating`, `landscape`, `double down`, `delve`, `seamless`, `leverage`, and `robust`).
- **Ongoing Story Arc Rule**: If a topic matches an active Story Arc from `cli.py catchup-window` (or earlier in the week), include `**Arc**: <Exact Arc Title>`, start with `Update:`, and report only what changed since the last step. An arc follows one continuing event, such as one court case or one product launch, not a theme. If the arc's past updates wouldn't help explain the story, leave the arc out or start a narrower one.

## 6. Seen State, Digested Emails & Story Arcs

1. Before reading full Gmail message bodies in Stage 1, filter out any already-digested email IDs locally:
   ```bash
   python3 <skill_dir>/scripts/cli.py filter-digested --source-id <ID1> --source-id <ID2> --json
   ```
2. After the reader has the issue, record URL hashes, one-way SHA-256 hashes of the processed Gmail IDs, `last_seen_at`, and `**Arc**:` milestones in one call:
   ```bash
   python3 <skill_dir>/scripts/cli.py mark-seen issue.json --source-id <ID1> --source-id <ID2>
   ```
   This saves only hashes and verified public milestones into `~/.config/broadsheet/memory.db` and runs lifecycle/non-destructive compaction automatically (safe to run more than once—it will not create duplicates). Scheduled runs do the same once the issue is delivered.
3. **Never modify Gmail.** Do not apply Gmail labels, archive threads, or mark messages as read—digested tracking stays strictly local.
