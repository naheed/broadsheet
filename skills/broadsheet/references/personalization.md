# Personalize your issues

You can give your issues a title, choose how stories open, and save the newsletters and feeds that you follow.

## Ask your assistant

- **Gmail:** "Set up Broadsheet with my Gmail." Your assistant looks at your labels and the last 7 days of newsletters, asks about your role and favorite publications, saves your preferences, and builds your first issue.
- **Feeds:** "Set up my Broadsheet profile for engineering blogs. Use 'Staff Engineer Lens', and add these RSS feeds: ..."
- **A Gmail label:** "Set up Broadsheet as 'The Markets Edition' with an 'Investor Lens'. Scan `label:Markets-Newsletters`."

On the hosted server, Broadsheet keeps your preferences in your account. The rest of this page is for Broadsheet on your computer.

## Use the command line

Run the commands on this page from the `skills/broadsheet` folder. To create or change a profile, run `init-profile`:

```bash
python3 scripts/cli.py init-profile \
  --publication "THE MORNING EDITION" \
  --lens "Product Leader Lens" \
  --theme editorial \
  --gmail-query "label:Newsletters -category:promotions" \
  --priority-source "Stratechery" \
  --priority-source "The Pragmatic Engineer"
```

It changes only the settings that you pass. To start again from the defaults, add `--reset`.

To see your profile, run:

```bash
python3 scripts/cli.py profile show
```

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
| `reader_lens` | Your role or focus. "Why it matters" is written for it. |
| `theme` | How the page opens. `in-depth` starts with every story open. `editorial` and `brief` start with them closed. |
| `gmail_query` | The Gmail search that finds your newsletters. Broadsheet adds `newer_than:` to match the time since your last visit, unless the search already contains `after:`. |
| `priority_sources` | Publication names that your assistant reads first. Email addresses are rejected. |
| `rss_feeds` | Feeds to use when you don't name any. |
| `gemini_share_url` | A public Gemini share link to use when you don't supply one. |
| `issue_count` | How many issues to include from a Gemini share link. |
| `story_history` | Keeps the stories from past issues so that you can search them. Set it to `false` to stop, and to delete the ones kept. |
| `last_seen_at` | The time of your last visit, in UTC. `mark-seen` updates this for you. |

Broadsheet uses the first profile that it finds:

1. The file that you pass with `--profile`
2. The file named in the `BROADSHEET_PROFILE` environment variable
3. `.broadsheet.json` in the current folder
4. `~/.config/broadsheet/profile.json`

Options such as `--title`, `--theme`, and `--lens` override the profile for a single run.

## Catch up since your last visit

| Time away | What the issue covers |
| --- | --- |
| First visit | The last 48 hours |
| Up to 14 days | Everything since your last visit, and at least the last 24 hours |
| 15 to 60 days | The whole gap, but only the stories that still matter |
| More than 60 days | Where your Story Arcs stand now, then the last 7 days |

Your assistant runs these commands for you:

| Step | Run |
| --- | --- |
| See the time since your last visit | `python3 scripts/cli.py catchup-window` |
| Skip emails that were already covered | `python3 scripts/cli.py filter-digested --source-id <ID1> --source-id <ID2> --json` |
| Record an issue as read | `python3 scripts/cli.py mark-seen issue.json --source-id <ID1> --source-id <ID2>` |
| Record emails when there is nothing new to show | `python3 scripts/cli.py mark-digested --source-id <ID1> --advance-window` |

Broadsheet stores only a one-way SHA-256 hash of each email ID, and never changes Gmail.

A scheduled issue counts as read once it's delivered. If you miss a few days, ask your assistant to combine the issues you missed into one. To schedule issues, see [your app's setup page](https://github.com/naheed/broadsheet/blob/main/docs/PLATFORM_EXPERIENCE.md).

## Save and find stories

Your history is in `~/.config/broadsheet/memory.db`. To use a different file, pass `--memory` or set `BROADSHEET_MEMORY`.

| To do this | Run |
| --- | --- |
| Save the first story in an issue | `python3 scripts/cli.py save issue.json --story 1 --tag pricing` |
| Search past stories by topic and date | `python3 scripts/cli.py recall "chip exports" --kind delivered --from 2026-12-15 --to 2026-12-21` |
| Search everything | `python3 scripts/cli.py recall "open-weight pricing"` |
| Search as of a past date | `python3 scripts/cli.py recall "open-weight pricing" --as-of 2026-12-01` |
| List your Story Arcs | `python3 scripts/cli.py arcs list --status active` |
| Find the Story Arc that a story belongs to | `python3 scripts/cli.py arcs match --headline "..." --entity "..." --json` |
| Get the history behind a Story Arc | `python3 scripts/cli.py memory-context --depth editorial --arc <arc_id>` |
| Combine daily issues into one | `python3 scripts/cli.py collate day1.json day2.json -o weekly.json` |
| Export your history | `python3 scripts/cli.py memory-export -o broadsheet-memory.json` |
| Import history | `python3 scripts/cli.py memory-import broadsheet-memory.json --merge` |
| Delete your history | `python3 scripts/cli.py memory-clear` |

If your assistant's storage doesn't last between runs, use the [hosted server](https://github.com/naheed/broadsheet/blob/main/docs/PLATFORM_EXPERIENCE.md#in-a-chat-app), which keeps your history in your account.

The **Save** button on an issue page works separately. It remembers your choice in that browser, and doesn't add the story to this file.

For what the file contains, see the [privacy policy](https://github.com/naheed/broadsheet/blob/main/PRIVACY.md#when-broadsheet-runs-on-your-computer).
