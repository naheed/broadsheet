# Personalize your issues

You can give your issues a title, choose a default reading mode, and save the newsletters and feeds that you follow. Broadsheet keeps these preferences in a profile on your computer.

## Ask your assistant

The quickest way to set up a profile is to describe what you want. For example:

- **AI news from Gmail:** "Personalize Broadsheet. Title it 'The AI Pulse', use editorial mode, and set my reader lens to 'Product Leader Lens'. Scan Gmail for `label:Read-AI -label:_Digested`, and ask before you label threads `_Digested`."
- **Engineering blogs:** "Set up my Broadsheet profile for engineering blogs. Use in-depth mode and 'Staff Engineer Lens', and add these RSS feeds: ..."
- **Markets:** "Set up Broadsheet as 'The Markets Edition' with an 'Investor Lens'. Scan `label:Markets-Newsletters`."

## Use the command line

To create a profile yourself, run `init-profile`:

```bash
python3 scripts/cli.py init-profile \
  --publication "THE MORNING EDITION" \
  --lens "Product Leader Lens" \
  --theme editorial \
  --gmail-query "label:Newsletters -label:_Broadsheet/Read" \
  --digested-label "_Broadsheet/Read"
```

The command writes `~/.config/broadsheet/profile.json`. If a profile already exists there, the command changes only the options you pass. To start again, delete the file first.

Commands in this guide run from the `skills/broadsheet` folder.

## Profile settings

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

| Setting | Description |
| --- | --- |
| `publication` | The title at the top of each issue. |
| `subtitle` | The short line under the title. |
| `reader_lens` | Your role or focus — who "Why it matters" is written for (for example, `Product Leader Lens`, `Staff Engineer Lens`, or `Investor Lens`). Shown once in the masthead when customized. |
| `theme` | The default reading mode: `brief`, `editorial`, or `in-depth`. |
| `gmail_query` | The Gmail search that finds your newsletters. After your first issue, your assistant can fill this in with the newsletters you approve. Broadsheet adds `newer_than:` to match the time since your last visit, unless the search already contains `after:`. |
| `digested_label` | A Gmail label for threads that Broadsheet has covered, so that you don't see them again. Your assistant asks before it applies the label. To turn this off, leave it empty. |
| `priority_sources` | Newsletters or senders that your assistant should read first. |
| `rss_feeds` | Feeds to use when you don't name any. |
| `gemini_share_url` | A public Gemini share link to use when you don't supply one. |
| `issue_count` | How many issues to include from a Gemini share link. |
| `last_seen_at` | The time of your last visit, in UTC. `mark-seen` updates this for you. |

## Where Broadsheet looks for a profile

Broadsheet uses the first profile that it finds:

1. The file that you pass with `--profile`
2. The file named in the `BROADSHEET_PROFILE` environment variable
3. `.broadsheet.json` in the current folder
4. `~/.config/broadsheet/profile.json`

Options such as `--title`, `--theme`, and `--lens` override the profile for a single run.

In Claude Code, you can also set the default mode, reader lens, and title in the plugin's settings.

## Catch up since your last visit

Broadsheet works out how long you've been away from `last_seen_at`. To see the window, run:

```bash
python3 scripts/cli.py catchup-window
```

| Time away | What the issue covers |
| --- | --- |
| First visit | The last 7 days |
| Up to 14 days | Everything since your last visit, and at least the last 24 hours |
| 15 to 60 days | The whole gap, but only the stories that still matter |
| More than 60 days | Where your Story Arcs stand now, then the last 7 days |

After you read an issue, your assistant runs `mark-seen`, which starts the next window:

```bash
python3 scripts/cli.py mark-seen issue.json
```

If a schedule builds the issue while you're away, it should run `mark-built` instead. The issue then waits for you as unread, and your window doesn't move.

## Save and find stories

Broadsheet keeps your reading history in `~/.config/broadsheet/memory.db` (SQLite FTS5; auto-migrates legacy `memory.json`). To use a different file, pass `--memory` or set `BROADSHEET_MEMORY`.

| To do this | Run |
| --- | --- |
| Save the first story in an issue | `python3 scripts/cli.py save issue.json --story 1 --tag pricing` |
| Search saved stories and Story Arcs | `python3 scripts/cli.py recall "open-weight pricing"` *(add `--as-of YYYY-MM-DD` or `--mode reversal`)* |
| Match a story against active/dormant arcs | `python3 scripts/cli.py arcs match --headline "..." --entity "..." --json` |
| Fetch depth-adaptive memory context | `python3 scripts/cli.py memory-context --depth <brief\|editorial\|go-deeper> --arc <arc_id>` |
| List your Story Arcs | `python3 scripts/cli.py arcs list --status active` *(or `dormant`, `resolved`, `archived`, `all`)* |
| Export reading memory as JSON | `python3 scripts/cli.py memory-export -o backup.json` |
| Delete your reading history | `python3 scripts/cli.py memory-clear` |

The **Save** button on an issue page works separately. It remembers your choice in that browser and doesn't add the story to this file.

For what the file contains, see the [privacy policy](https://github.com/naheed/broadsheet/blob/main/PRIVACY.md#when-broadsheet-runs-locally).
