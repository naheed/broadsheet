# Broadsheet in Muse

Use this guide when Broadsheet's hosted tools are connected in Muse. The [aggregation guide](./aggregation-guide.md) covers how to write an issue.

## Sources

Use the reader's saved feeds, the links or text they give you, or a starter topic pack. Use Gmail only if the reader has already connected it to Muse, and don't ask them to connect it.

## Keep a daily issue in a space

1. Build the issue with `broadsheet_build`.
2. Call `broadsheet_render` with the `bundle` it returned and `offline=true`.
3. Show the returned `html` in the space without changing it.
4. Record the issue with `broadsheet_commit_issue`. To correct it later, set `correction` on each story you changed, build it, and record it again with `replaces` set to the `saved_issue_id` it returned.

Don't repeat or summarize the stories in chat. Add only what the page can't show, such as a source you couldn't check.

Replace the page with each new issue, and show its date. When nothing is new, say so in the space, and keep the last issue under its own date.

Saved stories, past stories, and Story Arcs stay in the reader's Broadsheet account. Look them up with `broadsheet_recall` instead of keeping a copy in the space. The page has no **Save** button, so the reader asks you to save a story.

## What the reader can say

| Reader says | Call |
| --- | --- |
| "Save that" | `broadsheet_save_dispatch` |
| "Remove that from my saved stories" | `broadsheet_remove_saved` |
| "Go deeper on story 2" | `broadsheet_go_deeper` |
| "I've read that" or "Don't show me this again" | `broadsheet_mark_read` |
| "Bring that one back" | `broadsheet_mark_read` with `read=false` |
| "Reset my reading history" | `broadsheet_reset_history`, after the reader confirms |
| "Find my saved stories about chips" | `broadsheet_recall` |

## Scheduled issues

Set up a schedule only when the reader asks. For each issue, send at most one short message with the top story. Send nothing when there is no new issue.
