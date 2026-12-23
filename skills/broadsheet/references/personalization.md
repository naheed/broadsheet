# Personalizing Broadsheet with Your Agent

Broadsheet ships completely generic and free of personal defaults. Instead of editing plugin code or committing personal Gmail labels to Git, every user keeps a small local JSON profile on their own machine—plus an optional local-only reading memory file (`~/.config/broadsheet/memory.json`) for lean-in catch-up, saved evidence, and living Story Arcs.

## Where Profiles Live (Precedence Order)

1. Explicit CLI flag: `--profile /path/to/my-profile.json`
2. Environment variable: `BROADSHEET_PROFILE=/path/to/my-profile.json`
3. Workspace-local file: `./.broadsheet.json` *(gitignored by default)*
4. Global user profile: `~/.config/broadsheet/profile.json`

CLI flags (`--title`, `--theme`, `--lens`, etc.) always override profile values for one-off runs.

---

## Easiest Way: Ask Your Agent

You never need to hand-edit JSON. Just tell your agent what you want:

- **Product leader AI digest (Gmail)**:
  > *"Personalize Broadsheet: title it 'The AI Pulse', use the `editorial` mode, set my reader lens to 'Product Leader Lens', scan Gmail `label:Read-AI -label:_Digested`, and ask before labeling processed threads `_Digested`."*
- **Engineering RSS brief**:
  > *"Set up my Broadsheet profile for engineering blogs using the `technical` mode, reader lens 'Staff Engineer Lens', and add these RSS feeds: ..."*
- **Finance & markets catch-up**:
  > *"Configure Broadsheet as 'The Markets Dispatch' with an 'Investor Lens' scanning `label:Markets-Newsletters`."*

The agent runs `cli.py init-profile` once, and every future run automatically computes your dynamic **lean-in catch-up window** since `last_seen_at` (clamped between 24 hours and 14 days).

---

## Profile JSON Reference

```json
{
  "publication": "THE MORNING EDITION",
  "subtitle": "A Daily Chronicle of Technology, Markets & Craft",
  "reader_lens": "Product Leader Lens",
  "theme": "editorial",
  "gmail_query": "label:Newsletters -label:_Broadsheet/Read",
  "digested_label": "_Broadsheet/Read",
  "priority_sources": [
    "Stratechery",
    "SemiAnalysis",
    "The Pragmatic Engineer"
  ],
  "rss_feeds": [
    "https://example.com/feed.xml"
  ],
  "gemini_share_url": "",
  "issue_count": 5,
  "last_seen_at": ""
}
```

| Key | Purpose |
| --- | --- |
| `publication` | Masthead wordmark title (e.g., `"THE MORNING EDITION"`). |
| `subtitle` | Italic editorial tagline shown beneath the masthead. |
| `reader_lens` | Tailors the **Why It Matters** analysis voice and badge label (e.g., `"Engineering Lead Lens"`, `"Founder Lens"`, `"Investor Lens"`). |
| `theme` | Default reading mode (`"brief"`, `"editorial"`, `"technical"`, or a custom theme ID). |
| `gmail_query` | Base Gmail search query used in Mode 1. `cli.py catchup-window` automatically prepends `newer_than:Nd` based on `last_seen_at` unless you already specify `after:`. |
| `digested_label` | Optional Gmail label applied (after confirmation) to threads after synthesis so they are never duplicated. Leave empty `""` to skip labeling. |
| `priority_sources` | Newsletter names or senders the agent should prioritize when clustering. |
| `rss_feeds` | Default list of RSS 2.0 / Atom URLs for Mode 2. |
| `gemini_share_url` | Optional personal Gemini shared digest URL for Mode 3. |
| `issue_count` | Number of archived issues to include when pulling multi-issue feeds. |
| `last_seen_at` | ISO-8601 UTC timestamp updated automatically by `cli.py mark-seen` to drive lean-in catch-up windows. |

### Local Reading Memory (`~/.config/broadsheet/memory.json`)

Override the path with `--memory` or `BROADSHEET_MEMORY`. Stores only canonical URL SHA-256 hashes, `last_seen_at`, compact plain-text saved dispatch summaries, verified stat cards, canonical links, and Story Arc milestones—never email bodies or credentials. Clear it anytime with `python3 scripts/cli.py memory-clear`.

### CLI Quick Commands

```bash
python3 scripts/cli.py init-profile \
  --publication "THE MORNING EDITION" \
  --lens "Product Leader Lens" \
  --theme editorial \
  --gmail-query "label:Newsletters -label:_Broadsheet/Read" \
  --digested-label "_Broadsheet/Read"

python3 scripts/cli.py catchup-window --json
python3 scripts/cli.py mark-seen issue.json
python3 scripts/cli.py save issue.json --story 1 --tag pricing
python3 scripts/cli.py recall "open-weight pricing"
python3 scripts/cli.py arcs list
```
