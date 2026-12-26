# Email connections

| Inbox | Connect it in | Status |
| --- | --- | --- |
| **Gmail** | Claude, ChatGPT, Codex, Gemini, or Antigravity | Supported. Follow the [Gmail guide](./gmail-onboarding.md). |
| **Outlook** | Claude (**Microsoft 365** connector), ChatGPT, or Codex (**Outlook Email**) | Not tested with Broadsheet yet. Follow the steps below. |

For any other inbox, offer RSS feeds or pasted text.

## Use Outlook

1. If no Outlook tool is available in your session, offer RSS feeds or pasted text.
2. Tell the reader once that Outlook hasn't been tested with Broadsheet yet.
3. Only search and read. Never send, move, delete, label, or mark mail as read, even if the tool can.
4. Run `python3 <skill_dir>/scripts/cli.py catchup-window --json`. Search for newsletters received in the last `since_hours` hours, starting with `priority_sources`. Don't use `gmail_query`, which only works in Gmail.
5. Follow Mode 1 in [SKILL.md](../SKILL.md) from step 3. Add `--source-kind outlook` to `filter-digested`, `mark-digested`, `ingest`, and `mark-seen`.
6. If the search fails, say so. Never describe a failed search as a quiet period.
