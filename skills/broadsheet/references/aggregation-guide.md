# Content Aggregation & Editorial Synthesis Guide

Use this reference when synthesizing raw emails, feeds, or web links into a structured Broadsheet digest before passing it to `scripts/cli.py`.

## 1. Lean-In Catch-Up & Noise Filtering

1. **Dynamic Window (No Unread Guilt)**: Before scanning Gmail or RSS, compute the reader's catch-up window since their last check-in:
   ```bash
   python3 <skill_dir>/scripts/cli.py catchup-window --json
   ```
   Use the returned `gmail_query` (clamped between 24 hours and 14 days) and note any `active_arcs` so ongoing coverage threads cleanly. Never nag the user about unread counts or missed days.
2. **Quiet-Window Honesty**: If nothing material changed since `last_seen_at`, say so plainly in 1–2 sentences rather than padding a digest with low-signal filler.
3. **Signal Selection**:
   - Prioritize newsletters listed in `priority_sources` (if configured) and high-signal editorial publications.
   - Skip marketing blasts, billing receipts, social notifications, and automated alerts.
   - Non-news editorial housekeeping (e.g., subscription or schedule updates) belongs in a brief `*Housekeeping note:*` at the end rather than a full story.

## 2. Outbound Link Enrichment & Strict Provenance

1. Identify the **3–5 highest-impact primary links** across the collected newsletters (official announcements, research papers, earnings releases, legislation, or primary reporting).
2. Fetch/browse those canonical links (unwrapping tracking redirects first) to verify concrete numbers—pricing, benchmarks, dates, funding figures, or vote tallies.
3. **Strict Provenance Rule**: Every figure in `By the Numbers` or prose MUST be directly verifiable in a cited source. Drop any unverified or extrapolated number rather than guessing.

## 3. Semantic Clustering & Multi-Source Triangulation

- Merge overlapping coverage of the same event from multiple newsletters into **3–6 cohesive dispatches**.
- Order dispatches by strategic significance so **Story 1** serves as the Lead Cover Dispatch.
- **Triangulation Rule**: When multiple sources cover the same development, separate primary proof (`Primary` or `Paper`) from secondary commentary (`Reporting` or `Analysis`). Inside `More Details`, explicitly note where trusted writers **agree or diverge** instead of flattening takes into one bland voice.

## 4. Structured Editorial Markdown Contract (`v1.3`)

Emit the synthesized edition in this exact Markdown structure so `ingest/markdown_adapter.py` populates every callout, Arc badge, stat card, and source role badge with zero regex guesswork:

```markdown
> **Editor's Note:** One-sentence synthesis of what materially changed in this window.

## 1. Crisp, Specific Editorial Headline

**Beat**: TECHNOLOGY & AI

**Arc**: Optional Living Story Arc Title

**By the Numbers**
- `$4 / $20` — Opus API pricing per 1M tokens
- `1M tokens` — Context window on both models
- `2x` — Temporary paid usage boost

**What's the TL;DR**
2–3 sentence executive summary capturing what changed and the verified headline numbers.

**Why It Matters**
2–3 sentence strategic takeaway tailored to the user's `reader_lens` (e.g., product architecture, engineering tradeoffs, capital allocation, or policy impact).

**Pull Quote**
Optional sharp verbatim quote from a primary source or standalone thesis (12–22 words, no links). Omit cleanly if nothing stands out.

**More Details**
2–3 short paragraphs (2–3 sentences each) combining primary facts with writer triangulation (where sources agree or diverge) and direct canonical Markdown links like [Publisher](https://example.com/article).

**Sources**
1. [Official Announcement](https://example.com/announcement) — Primary
2. [Benchmark Paper](https://example.com/paper) — Paper
3. [Industry Coverage](https://example.com/article) — Reporting

**Housekeeping**
Optional brief editorial note or deduplication summary.
```

Allowed `**Sources**` role tags: `Primary`, `Paper`, `Reporting`, `Analysis`. Allowed `**Beat**` labels: `TECHNOLOGY & AI`, `AGENTS & WORKFLOWS`, `SECURITY & TRUST`, `POLICY & WORLD`, `MARKETS & FINANCE`, `SCIENCE & HEALTH`, `ENGINEERING & CRAFT`, `MEDIA & CULTURE`.

## 5. Zero-Overlap Editorial Discipline (Anti-Repetition Rules)

Every section has an **exclusive job**—never echo facts across adjacent blocks:
- **`What's the TL;DR` (≤ 45 words, 2 sentences max)**: Only what changed in this catch-up window. No background or commentary.
- **`Why It Matters` (≤ 50 words, 2 sentences max)**: Only the strategic implication or action for the reader's lens. Never restate facts from TL;DR.
- **`By the Numbers` (2–3 orthogonal, verified figures)**: Each stat measures a *different* dimension (e.g., Price, Benchmark/Speed, Scale/Timeline)—never two encodings of the same number, and never unverified numbers.
- **`Pull Quote` (strictly optional, 12–22 words)**: Only a verbatim quote from a primary person/source or a distinct thesis. Never copy from `TL;DR` or `Why It Matters`; omit cleanly if none earns the space.
- **`More Details` (strictly NEW facts + triangulation)**: Open directly with new benchmarks, technical mechanics, writer agreement/divergence, or timelines—never re-introduce the headline announcement already stated in `TL;DR`.
- **Ongoing Story Arc Rule**: If a topic matches an active Story Arc from `cli.py catchup-window` (or earlier in the week), include `**Arc**: <Exact Arc Title>`, lead with `Update:`, and report only what changed since the prior milestone.

## 6. Deduplication, Seen State & Living Story Arcs

1. After rendering `issue.json`, run:
   ```bash
   python3 <skill_dir>/scripts/cli.py mark-seen issue.json
   ```
   This stores canonical URL hashes (never email bodies), advances `last_seen_at` for the next lean-in window, and idempotently appends any `**Arc**:` milestones into `~/.config/broadsheet/memory.json`.
2. If the user's profile defines `digested_label` (for example, `_Broadsheet/Read`), **ask for confirmation before applying Gmail labels** unless the user already requested it in this turn, then note the labeled count in the closing housekeeping line.
