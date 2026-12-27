# Personalize your issues

You can give your issues a title, choose a default reading mode, and save the newsletters and feeds that you follow. Broadsheet keeps these preferences in a profile on your computer.

## Ask your assistant

The quickest way to set up Broadsheet with Gmail is to run guided onboarding:

- **Guided Gmail onboarding (read-only):** "Set up Broadsheet with my Gmail." Your assistant inspects your labels and the last 7 days of newsletters without changing anything in Gmail, confirms your reading bucket, favorite publications, and role, saves `~/.config/broadsheet/profile.json`, and builds your first issue.
- **Engineering blogs:** "Set up my Broadsheet profile for engineering blogs. Use in-depth mode and 'Staff Engineer Lens', and add these RSS feeds: ..."
- **Markets:** "Set up Broadsheet as 'The Markets Edition' with an 'Investor Lens'. Scan `label:Markets-Newsletters`."

## Use the command line

To create or update a profile yourself, run `init-profile`:

```bash
python3 scripts/cli.py init-profile \
  --publication "THE MORNING EDITION" \
  --lens "Product Leader Lens" \
  --theme editorial \
  --gmail-query "label:Newsletters -category:promotions" \
  --priority-source "Stratechery" \
  --priority-source "The Pragmatic Engineer"
```

`init-profile` writes `~/.config/broadsheet/profile.json` and **merges** into an existing profile by default, so updating `--lens` or `--gmail-query` keeps your `last_seen_at`, `rss_feeds`, and other settings intact. Pass `--reset` to overwrite the profile from clean defaults. `--priority-source` accepts publication names only and rejects email addresses.

To inspect your active profile:

```bash
python3 scripts/cli.py profile show
```

Commands in this guide run from the `skills/broadsheet` folder.

## Profile settings

```json
{
  "publication": "THE MORNING EDITION",
  "subtitle": "A Daily Chronicle of Technology, Markets & Craft",
  "reader_lens": "Product Leader Lens",
  "theme": "editorial",
  "gmail_query": "label:Newsletters -category:promotions",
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
  "story_history": true,
  "last_seen_at": ""
}
```

| Setting | Description |
| --- | --- |
| `publication` | The title at the top of each issue. |
| `subtitle` | The short line under the title. |
| `reader_lens` | Your role or focus — who "Why it matters" is written for (for example, `Product Leader Lens`, `Staff Engineer Lens`, or `Investor Lens`). Shown once in the masthead when customized. |
| `theme` | The default reading mode: `brief`, `editorial`, or `in-depth`. |
| `gmail_query` | The read-only Gmail search that finds your newsletters. Broadsheet adds `newer_than:` to match the time since your last visit, unless the search already contains `after:`. |
| `priority_sources` | Publication names that your assistant should read first (never email addresses). |
| `rss_feeds` | Feeds to use when you don't name any. |
| `gemini_share_url` | A public Gemini share link to use when you don't supply one. |
| `issue_count` | How many issues to include from a Gemini share link. |
| `story_history` | Keeps the stories from past issues so that you can search them. Set it to `false` to stop, and to delete the ones kept. |
| `last_seen_at` | The time of your last visit, in UTC. `mark-seen` updates this for you. |

Broadsheet keeps Gmail **strictly read-only**—it never changes Gmail labels or marks messages as read. Digested email tracking lives locally in `~/.config/broadsheet/memory.db`.

## Where Broadsheet looks for a profile

Broadsheet uses the first profile that it finds:

1. The file that you pass with `--profile`
2. The file named in the `BROADSHEET_PROFILE` environment variable
3. `.broadsheet.json` in the current folder
4. `~/.config/broadsheet/profile.json`

Options such as `--title`, `--theme`, and `--lens` override the profile for a single run.

In Claude Code, you can also set the default mode, reader lens, and title in the plugin's settings.

## Catch up since your last visit (read-only Gmail)

Broadsheet works out how long you've been away from `last_seen_at`. To see the window, run:

```bash
python3 scripts/cli.py catchup-window
```

| Time away | What the issue covers |
| --- | --- |
| First visit | The last 48 hours |
| Up to 14 days | Everything since your last visit, and at least the last 24 hours |
| 15 to 60 days | The whole gap, but only the stories that still matter |
| More than 60 days | Where your Story Arcs stand now, then the last 7 days |

To skip emails that Broadsheet already digested without modifying Gmail labels, filter candidate Gmail IDs locally before reading message bodies:

```bash
python3 scripts/cli.py filter-digested --source-id <MSG_ID_1> --source-id <MSG_ID_2> --json
```

After you read an issue, run `mark-seen` with the processed Gmail IDs. Broadsheet stores only one-way SHA-256 hashes of those IDs locally, updates `last_seen_at`, and records Story Arc milestones:

```bash
python3 scripts/cli.py mark-seen issue.json --source-id <MSG_ID_1> --source-id <MSG_ID_2>
```

A scheduled issue counts as read once it's delivered, so the next one doesn't repeat it. If you miss a few days, ask your assistant to combine the issues you missed into one.

On a quiet window with only promos or repeats and no issue to render, mark the scanned IDs digested and advance the window:

```bash
python3 scripts/cli.py mark-digested --source-id <MSG_ID_1> --advance-window
```

## Run Broadsheet every morning

Once your profile is saved, you can schedule a daily morning issue:

- **Google Antigravity (Desktop App):** Run `/automation` in chat:
  ```text
  /automation every morning at 7am, use Broadsheet to catch me up on my Gmail newsletters from my saved profile, keep Gmail read-only, check Story Arc continuity, pre-run Go Deeper on the top 2 stories, and save my morning issue as an artifact
  ```
  Approve the one-time test run so Antigravity records read-only Gmail and local script permissions, then enable the schedule in the **Automations** tab.
- **Claude Code / OpenAI Codex CLI:** Run your CLI on a local `cron` or `launchd` schedule using the same catch-up prompt.
- **Cloud AI Agents with Drive / Cloud Folder (e.g., Gemini scheduled tasks):** Save `broadsheet-memory.json` in your archive folder using `cli.py memory-import` at the start of each run and `cli.py memory-export` at the end so Story Arcs and digested-email tracking persist across ephemeral sandboxes.
- **ChatGPT / Claude Web (hosted MCP server):** Pair the hosted MCP server with scheduled Tasks (note that the hosted server is stateless and has no local `memory.db`).

## Save and find stories

Broadsheet keeps your reading history in `~/.config/broadsheet/memory.db` (SQLite FTS5; auto-migrates legacy `memory.json`). To use a different file, pass `--memory` or set `BROADSHEET_MEMORY`.

| To do this | Run |
| --- | --- |
| Inspect your active profile | `python3 scripts/cli.py profile show` |
| Filter already-digested Gmail IDs locally | `python3 scripts/cli.py filter-digested --source-id <ID1> --json` |
| Save the first story in an issue | `python3 scripts/cli.py save issue.json --story 1 --tag pricing` |
| Search past stories by topic and date | `python3 scripts/cli.py recall "chip exports" --kind delivered --from 2026-12-15 --to 2026-12-21` |
| Search saved stories and Story Arcs | `python3 scripts/cli.py recall "open-weight pricing"` *(add `--as-of YYYY-MM-DD` or `--mode reversal`)* |
| Match a story against active/dormant arcs | `python3 scripts/cli.py arcs match --headline "..." --entity "..." --json` |
| Fetch depth-adaptive memory context | `python3 scripts/cli.py memory-context --depth <brief\|editorial\|go-deeper> --arc <arc_id>` |
| List your Story Arcs | `python3 scripts/cli.py arcs list --status active` *(or `dormant`, `resolved`, `archived`, `all`)* |
| Collate daily issues into a multi-day rollup | `python3 scripts/cli.py collate day1.json day2.json -o weekly.json` |
| Export reading memory as JSON | `python3 scripts/cli.py memory-export -o broadsheet-memory.json` |
| Import a JSON memory snapshot | `python3 scripts/cli.py memory-import broadsheet-memory.json --merge` *(or `--replace`)* |
| Delete your reading history | `python3 scripts/cli.py memory-clear` |

The **Save** button on an issue page works separately. It remembers your choice in that browser and doesn't add the story to this file.

For what the file contains, see the [privacy policy](https://github.com/naheed/broadsheet/blob/main/PRIVACY.md#when-broadsheet-runs-locally).
