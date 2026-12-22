---
name: broadsheet
description: >-
  Aggregate newsletters, Gmail reading buckets, RSS/Atom feeds, Gemini shared digests,
  or pasted notes into a calm, print-inspired interactive HTML magazine (New Yorker
  editorial with Focus Mode, Swiss Minimal Brief, Smart Brevity, Salmon Broadsheet, or
  Dev Digest themes). Use when the user asks to turn inbox newsletters or feeds into a
  magazine digest, refresh their morning Broadsheet, switch magazine themes, or
  personalize their Broadsheet reading profile.
license: MIT
---

# Broadsheet — Modular Inbox-to-Magazine Reader

Convert cluttered newsletters, feeds, and digests into a self-contained, print-inspired interactive HTML magazine using a clean two-layer pipeline:

1. **Content Layer** (`scripts/core/` + `scripts/ingest/`) → produces a versioned **Issue Bundle JSON v1.0** (`references/schema.md`).
2. **Visual & Layout Layer** (`scripts/render/engine.py` + `assets/themes/<theme>/`) → renders that JSON into a standalone HTML magazine.

## Step 0: Check or Create the User's Personalization Profile

Before fetching or rendering, check whether the user already has a local profile (`~/.config/broadsheet/profile.json` or `.broadsheet.json`).

- **If the user asks to personalize Broadsheet** (e.g., set their Gmail label, preferred role/lens, masthead title, RSS feeds, or theme), run `scripts/cli.py init-profile` with their choices. See [references/personalization.md](./references/personalization.md) for all supported profile keys and example agent workflows.
- `scripts/cli.py` automatically loads `~/.config/broadsheet/profile.json` (or `--profile <path>`) so personal Gmail labels, subscriptions, and share URLs stay private on the user's machine and out of any repository.

## Source Independence & Graceful Fallback Order

Broadsheet is **self-sufficient** and does not require any external aggregator service. When the user asks for their digest without naming a specific input source, resolve in this order so each service works independently yet composes smoothly when available:

1. **Direct Gmail (Self-Sufficient Primary)** — If the `gmail` plugin is connected, scan Gmail directly using `gmail_query` from `profile.json` (or default newsletter query), enrich links, cluster, apply `digested_label`, and render. *Zero reliance on Gemini.*
2. **Gemini Share Feed (Opportunistic Upstream / Archive)** — If `gmail` is not connected (or the user asks to pull from their existing Gemini scheduled archive) and `gemini_share_url` is provided or set in `profile.json`, extract directly via `gemini-share`. *Zero reliance on Gmail plugin.*
3. **RSS / Atom Feeds (Open Web)** — If `rss_feeds` are provided or configured in `profile.json`, fetch directly via `rss`. *Zero reliance on Gmail or Gemini.*
4. **Pasted Markdown / Notes (Offline)** — Format any pasted text directly via `markdown`.

## Input Modes

Pick the mode matching the user's request (see [references/aggregation-guide.md](./references/aggregation-guide.md) for full synthesis rules):

### Mode 1 — Gmail Newsletter Aggregation
Requires Antigravity's `gmail` plugin. If `gmail` is not connected, prompt the user to connect it before running Gmail commands.

1. Read `gmail_query`, `digested_label`, `priority_sources`, and `reader_lens` from the user's profile (or ask/use defaults).
2. Search Gmail using `gmail_query` (default: `newer_than:1d (newsletter OR Substack OR digest) -category:promotions`).
3. Retrieve full message text, prioritizing `priority_sources` and skipping promos/notifications.
4. Extract 3–5 primary outbound article/paper/announcement links and fetch/browse them for concrete facts, benchmarks, or numbers.
5. Cluster overlapping stories into 3–6 themes and write the 3-act Markdown digest to `<artifact_dir>/scratch/digest.md` (`## 1. Headline`, `**What's the TL;DR**`, `**Why It Matters**`, `**More Details**`, plus optional `*Housekeeping note:*`).
6. If `digested_label` is configured, apply that label to processed threads to prevent duplicates on future runs.
7. Run the decoupled pipeline:
   ```bash
   python3 scripts/cli.py ingest --from markdown <artifact_dir>/scratch/digest.md \
     --source-kind gmail -o <artifact_dir>/scratch/issue.json
   python3 scripts/cli.py render <artifact_dir>/scratch/issue.json \
     --theme new-yorker -o <artifact_dir>/scratch/broadsheet.html
   ```

### Mode 2 — RSS / Atom Feeds
Fetch one or more RSS 2.0 / Atom URLs (from the prompt or `rss_feeds` in `profile.json`):
```bash
python3 scripts/cli.py build --from rss <feed-url-1> [feed-url-2 ...] \
  --since-hours 48 --theme new-yorker -o <artifact_dir>/scratch/broadsheet.html
```
(Optionally ingest to JSON first, synthesize **Why It Matters** takeaways across clustered stories, and render.)

### Mode 3 — Gemini Shared Digest URL
Bypass slow/freezing browser loads on large Gemini shared conversations by extracting directly:
```bash
python3 scripts/cli.py build --from gemini-share <share-url> \
  --count 5 --theme new-yorker -o <artifact_dir>/scratch/broadsheet.html
```

### Mode 4 — Pasted Markdown or Notes
Save the user's pasted digest to `<artifact_dir>/scratch/digest.md`, then run:
```bash
python3 scripts/cli.py build --from markdown <artifact_dir>/scratch/digest.md \
  --theme new-yorker -o <artifact_dir>/scratch/broadsheet.html
```

## Switching or Customizing Visual Themes

List built-in themes with `python3 scripts/cli.py themes`:
- `new-yorker` *(default)* — Literary magazine spread with serif masthead, drop caps, asymmetric 8/4 Margin Rail, By-the-Numbers cards, pull quotes, synced `[N]` citations, Executive Brief (`B`), single-story **Focus Mode** (`F`), and Print Paper toggle.
- `minimal-brief` — Crisp Swiss-grid executive brief with sticky left TOC, synchronized beat filter chips, KPI pills, and expandable deep dives.
- `smart-brevity` — Axios-inspired 90-second commuter brief with live word-count skim timer, 1-tap story jump pills, bold lead-in bullets, and 1-tap Go Deeper drawers.
- `salmon-broadsheet` — Financial Times-inspired macro & markets newspaper with a front-page KPI ticker ribbon, Lead Dispatch grid, and warm `#FFF1E5` Salmon paper toggle.
- `dev-digest` — Linear / Stripe Docs / HN keyboard-first engineering reader with a Release Index table, `PRIMARY`/`PAPER` artifacts pinned first, and `j`/`k`/`Enter` navigation.
- Custom theme folder — Pass `--theme-dir /path/to/my-theme` (see [references/theme-authoring.md](./references/theme-authoring.md)).

Because ingestion and rendering are separated by `issue.json`, re-styling an existing issue only requires re-running `cli.py render`.

## Delivering the Magazine Artifact

1. Save the rendered HTML into `<artifact_dir>/broadsheet.html` using the native file-creation tool (`write_to_file`) with `ArtifactMetadata` (`UserFacing: true`, `RequestFeedback: false`).
2. Deliver as a **standalone artifact** (do not embed inline via `<agent-embed>`, as full magazine issues exceed the inline height budget).
3. In chat, link to the artifact and summarize the top headlines in 2–4 concise bullets.
