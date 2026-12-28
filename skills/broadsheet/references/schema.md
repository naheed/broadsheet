# Issue Bundle reference

An Issue Bundle is a JSON file that holds everything in a Broadsheet issue except its design. Any Broadsheet theme can render a valid bundle.

This page describes schema version 1.1. Version 1.0 bundles still work.

## Example

This is the smallest bundle that passes validation:

```json
{
  "schema_version": "1.1",
  "publication": "BROADSHEET",
  "editions": [
    {
      "issue_number": 1,
      "date_iso": "2026-12-22",
      "date_display": "TUESDAY, DECEMBER 22, 2026",
      "date_short": "Dec 22, 2026",
      "stories": [
        {
          "number": 1,
          "headline": "A specific headline",
          "rubric": "TECHNOLOGY & AI",
          "motif": "monocle",
          "tldr_html": "What changed, in one or two sentences."
        }
      ]
    }
  ]
}
```

To check a bundle, run this command from the `skills/broadsheet` folder:

```bash
python3 scripts/cli.py validate path/to/issue.json
```

If the bundle is valid, the command prints `Valid Issue Bundle v1.1` (or `v1.0`). Otherwise, it lists each error and exits with status 1.

## Bundle

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `schema_version` | string | Yes | `"1.1"` or `"1.0"`. |
| `publication` | string | Yes | The title at the top of the issue. |
| `editions` | [Edition](#edition)[] | Yes | One or more editions, newest first. With more than one edition, stories that share an `arc_id` are grouped under `Developing this week`, and the rest under `Also this week`. |
| `arcs` | object | No | Story Arc timelines, keyed by `arc_id`. See [Story Arcs](#story-arcs). |
| `subtitle` | string | No | The line under the title. |
| `reader_lens` | string | No | The role that "Why it matters" is written for. |
| `source_kind` | string | No | Where the content came from, such as `gmail`, `rss`, `gemini-share`, or `markdown`. |
| `source_title` | string | No | The name of the source. |
| `source_url` | string | No | The address of the source. |
| `total_turns_in_archive` | integer | No | How many editions the source contains. Defaults to the number of editions in the bundle. |

## Edition

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_number` | integer | Yes | The issue number. |
| `date_iso` | string | Yes | The date, as `YYYY-MM-DD`. |
| `date_display` | string | Yes | The date shown at the top of the issue, such as `TUESDAY, DECEMBER 22, 2026`. |
| `date_short` | string | Yes | The date shown in the top bar, such as `Dec 22, 2026`. |
| `stories` | [Story](#story)[] | Yes | One or more stories. |
| `intro_html` | string | No | An opening note, as HTML. The page shows it only when `since` is over 14 days ago. |
| `since` | string | No | The start of the period the issue covers, in UTC, such as `2026-12-22T15:00:00Z`. |
| `skipped` | object[] | No | What the issue left out. Each has a `title` and a `reason`: `repeat`, `promotion` or `minor`. |
| `coverage` | object | No | What went in from feeds, as counts: `feeds` that opened, `failed` feeds, `articles` found, and `unchecked` articles that didn't fit. The page shows them at the end. |
| `sources` | [Source link](#source-link)[] | No | Every source in the edition, without repeats. |
| `in_brief` | object[] | No | One-line items shown under `In brief`, below the main stories. Each has `text_html` and `links`. |
| `housekeeping_html` | string | No | A closing note, as HTML. |
| `story_count` | integer | No | The number of stories. |
| `source_count` | integer | No | The number of sources. |
| `total_read_minutes` | integer | No | The estimated reading time for the edition. |

## Story

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `number` | integer | Yes | The story's position, starting at 1. |
| `headline` | string | Yes | The headline, as plain text. |
| `rubric` | string | Yes | The section label, in capitals, such as `MARKETS & FINANCE`. |
| `motif` | string | Yes | The name of an illustration in the theme's `spots.json`. The adapters use `monocle`, `shield`, `capitol`, `orbit`, `compass`, `ledger`, and `quill`. If a theme doesn't have the illustration, it shows a default. |
| `tldr_html` | string | Yes | What changed, as inline HTML. |
| `why_html` | string | No | Why it matters to the reader, as inline HTML. |
| `details_html` | string | No | More details, as HTML paragraphs. |
| `deeper_html` | string | No | Background from the web and past issues, shown under `Go deeper`, as HTML paragraphs. |
| `go_deeper_hint` | string | No | A short question that the `Go deeper` search uses in a chat app. |
| `arc` | string | No | The title of the Story Arc that this story belongs to. |
| `arc_id` | string | No | The Story Arc's ID, such as `agent-containment`. It matches a key in the bundle's `arcs`. |
| `stats` | object[] | No | Up to 3 key numbers. Each has a `value` and a `label`. |
| `key_figures` | string[] | No | Up to 4 numbers without labels. Themes use them when `stats` is empty. |
| `pull_quote` | string | No | A short quote to display. If the Markdown digest has none, the adapter might choose a quoted passage or a sentence from the story. |
| `links` | [Source link](#source-link)[] | No | The sources for this story. |
| `correction` | string | No | One sentence on what an earlier version got wrong. The page shows it on the story. |
| `delta` | string | No | What changed since the Story Arc's last update. The page shows it above the summary. |
| `differences` | object[] | No | What 2 to 4 sources say where they disagree. Each has a `source` and a `claim`. |
| `published` | string | No | The date the original was published, as `YYYY-MM-DD`. The page shows it when the story is older than the issue. |
| `read_minutes` | integer | No | The estimated reading time in minutes. |

## Story Arcs

Broadsheet fills in the bundle's `arcs` when it renders an issue. It uses the reader's history, or the bundle's own editions if there is no history. Each entry looks like this:

```json
{
  "agent-containment": {
    "arc_id": "agent-containment",
    "title": "Agent Containment",
    "status": "active",
    "label": "4 updates · Dec 22–25",
    "milestones": [
      { "date": "Dec 22", "event_date": "2026-12-22", "text": "What changed, in one sentence." }
    ],
    "question": "The main open question, if there is one"
  }
}
```

## Source link

| Field | Type | Description |
| --- | --- | --- |
| `index` | integer | The source's number, starting at 1. It matches citations such as `[1]` in the text. |
| `label` | string | The title of the source. |
| `short_name` | string | The publisher's short name. |
| `url` | string | The address, without tracking parameters. |
| `domain` | string | The publisher's domain, such as `example.org`. |
| `role` | string | `Primary`, `Paper`, `Reporting`, or `Analysis`. In-Depth mode shows `Primary` and `Paper` links first. RSS stories don't have a role. |
| `access` | string | `free`, `paid`, or `preview` when only part is public. The page labels the last two. |
| `is_deeper` | boolean | When `true`, the link was added for `Go deeper`, and appears in `More sources` when the reader opens it. |

Broadsheet sanitizes every HTML field before it renders an issue. For what it allows, see the [security model](https://github.com/naheed/broadsheet/blob/main/docs/SECURITY.md#untrusted-content).
