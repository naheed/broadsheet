# Personalizing Broadsheet with Your Agent

Broadsheet ships completely generic and free of personal defaults. Instead of editing plugin code or committing personal Gmail labels to Git, every user keeps a small local JSON profile on their own machine.

## Where Profiles Live (Precedence Order)

1. Explicit CLI flag: `--profile /path/to/my-profile.json`
2. Environment variable: `BROADSHEET_PROFILE=/path/to/my-profile.json`
3. Workspace-local file: `./.broadsheet.json` *(gitignored by default)*
4. Global user profile: `~/.config/broadsheet/profile.json`

CLI flags (`--title`, `--theme`, `--lens`, etc.) always override profile values for one-off runs.

---

## Easiest Way: Ask Your Agent

You never need to hand-edit JSON. Just tell your Antigravity agent what you want:

- **Product leader AI digest (Gmail)**:
  > *"Personalize Broadsheet: title it 'The AI Pulse', use the `new-yorker` theme, set my reader lens to 'Product Leader Lens', scan Gmail `label:Read-AI -label:_Digested newer_than:2d`, and label processed threads `_Digested`."*
- **Engineering RSS morning brief**:
  > *"Set up my Broadsheet profile for engineering blogs using the `minimal-brief` theme, reader lens 'Staff Engineer Lens', and add these RSS feeds: ..."*
- **Finance & markets briefing**:
  > *"Configure Broadsheet as 'The Markets Dispatch' with an 'Investor Lens' scanning `label:Markets-Newsletters newer_than:1d`."*

The agent runs `cli.py init-profile` (or edits `~/.config/broadsheet/profile.json`) once, and every future `/broadsheet` run automatically applies your setup.

---

## Profile JSON Reference

```json
{
  "publication": "THE MORNING EDITION",
  "subtitle": "A Daily Chronicle of Technology, Markets & Craft",
  "reader_lens": "Product Leader Lens",
  "theme": "new-yorker",
  "gmail_query": "label:Newsletters -label:_Broadsheet/Read newer_than:2d",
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
  "issue_count": 5
}
```

| Key | Purpose |
| --- | --- |
| `publication` | Masthead wordmark title (e.g., `"THE MORNING EDITION"`). |
| `subtitle` | Italic editorial tagline shown beneath the masthead. |
| `reader_lens` | Tailors the **Why It Matters** analysis voice and badge label (e.g., `"Engineering Lead Lens"`, `"Founder Lens"`, `"Investor Lens"`). |
| `theme` | Default layout theme (`"new-yorker"`, `"minimal-brief"`, or a custom theme ID). |
| `gmail_query` | Gmail search query used in Mode 1. |
| `digested_label` | Optional Gmail label applied to threads after synthesis so they are never duplicated. Leave empty `""` to skip labeling. |
| `priority_sources` | Newsletter names or senders the agent should prioritize when clustering. |
| `rss_feeds` | Default list of RSS 2.0 / Atom URLs for Mode 2. |
| `gemini_share_url` | Optional personal Gemini shared digest URL for Mode 3. |
| `issue_count` | Number of archived issues to include when pulling multi-issue feeds. |

### CLI Quick Command

```bash
python3 scripts/cli.py init-profile \
  --publication "THE MORNING EDITION" \
  --lens "Product Leader Lens" \
  --theme new-yorker \
  --gmail-query "label:Newsletters -label:_Broadsheet/Read newer_than:2d" \
  --digested-label "_Broadsheet/Read"
```

### Personal Rules Overlay (Optional)

If you also want your agent to apply deeper editorial preferences automatically across sessions (for example, always excluding crypto newsletters or always focusing on enterprise SaaS metrics), add a personal rule in `~/.gemini/config/rules/broadsheet-personal.md` — keeping your preferences local and decoupled from upstream plugin updates.
