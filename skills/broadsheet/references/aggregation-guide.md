# Content Aggregation & Editorial Synthesis Guide

Use this reference when synthesizing raw emails, feeds, or web links into a structured Broadsheet digest before passing it to `scripts/cli.py`.

## 1. Gmail Intake & Noise Filtering

1. **Query**: Use `gmail_query` from the user's profile (`~/.config/broadsheet/profile.json`), or fall back to:
   ```text
   newer_than:1d (newsletter OR Substack OR digest) -category:promotions
   ```
2. **Signal Selection**:
   - Prioritize newsletters listed in `priority_sources` (if configured) and high-signal editorial publications.
   - Skip marketing blasts, billing receipts, social notifications, and automated alerts.
   - Non-news editorial housekeeping (e.g., subscription or schedule updates) belongs in a brief `*Housekeeping note:*` at the end rather than a full story.

## 2. Outbound Link Enrichment

1. Identify the **3–5 highest-impact primary links** across the collected newsletters (official announcements, research papers, earnings releases, legislation, or primary reporting).
2. Fetch/browse those links to pull concrete numbers—pricing, benchmarks, dates, funding figures, or vote tallies—so the digest adds depth beyond headline summaries.

## 3. Semantic Clustering (Affinity Grouping)

- Merge overlapping coverage of the same event from multiple newsletters into **3–6 cohesive dispatches**.
- Order dispatches by strategic significance so **Story 1** serves as the magazine's Lead Cover Dispatch.

## 4. Three-Act Markdown Contract

Emit the synthesized edition in this exact Markdown structure so `ingest/markdown_adapter.py` parses every field cleanly:

```markdown
## 1. Crisp, Specific Editorial Headline

**What's the TL;DR**
2–3 sentence executive summary capturing what happened and the headline numbers.

**Why It Matters**
2–3 sentence strategic takeaway tailored to the user's `reader_lens` (e.g., product architecture, engineering tradeoffs, capital allocation, or policy impact).

**More Details**
Deep-dive narrative combining newsletter synthesis with crawled primary facts, concrete figures, and inline Markdown source links like [Publisher](https://example.com/article).

*Housekeeping note:* Optional brief editorial note or deduplication summary.
```

## 5. Deduplication

If the user's profile defines `digested_label` (for example, `_Broadsheet/Read`), apply that label to every processed Gmail thread after synthesis and note the labeled count in the closing housekeeping line.
