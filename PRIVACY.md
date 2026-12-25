# Broadsheet privacy policy

*Last updated: December 24, 2026*

Broadsheet is an open-source plugin, Agent Skill, and Model Context Protocol (MCP) server, maintained at [github.com/naheed/broadsheet](https://github.com/naheed/broadsheet). This policy explains what Broadsheet reads, stores, and sends.

## Summary

- **On your computer:** Broadsheet's scripts send no analytics, telemetry, or content to the maintainer.
- **On the hosted server:** The server processes the content you send in memory and discards it after it responds. It doesn't write your content to a disk or a database.
- **In your AI assistant:** Your AI provider processes whatever you share in a conversation. Its privacy policy applies to that content, not this one.
- **Gmail (read-only):** Broadsheet has no Gmail sign-in, never receives your Gmail credentials, and never modifies Gmail labels or read status.

Which sections apply to you depends on how you run Broadsheet. If you're not sure, see [Choose how to run Broadsheet](docs/PLATFORM_EXPERIENCE.md#choose-how-to-run-broadsheet).

## When Broadsheet runs locally

This section applies to the plugin, the command line, and the local MCP server. That includes Antigravity, Claude Code, Claude Desktop, Codex, Cursor, and the terminal.

The scripts run on your computer. In Claude.ai and Cowork, the skill runs in your AI provider's temporary cloud sandbox instead. There, your profile and reading history might not last between sessions, and the provider might restrict which feeds Broadsheet can fetch.

Broadsheet stores two files on your computer:

| File | Contains | Written when |
| --- | --- | --- |
| `~/.config/broadsheet/profile.json` | Your display preferences, feeds, preferred publication names (never email addresses), read-only Gmail search text, Gemini share link, and the time of your last visit | You run `init-profile` or `mark-seen`, or your assistant saves your preferences |
| `~/.config/broadsheet/memory.db` | Local SQLite FTS5 database (auto-migrates legacy `memory.json`). For links you've seen: a hash of the link, its canonical public URL, domain, headline fingerprint, extracted entities, and date. For digested emails: one-way SHA-256 hashes of processed message IDs (never raw IDs, subjects, bodies, or addresses). For saved stories and Story Arcs: short verified summaries, key numbers, writer stances, aliases, and source links. Also the time of your last visit, and when your latest issue was built and where its file is. | You or your assistant run `mark-built`, `mark-seen`, `mark-digested`, `save`, or `arcs`, or use the reading memory tool |

These files never contain email bodies, raw Gmail message IDs, personal email addresses, passwords, API keys, or sign-in tokens. Seen links and digested-email hashes expire automatically after 180 days; idle Story Arcs move to `dormant` after 21 days and `archived` after 90 days while keeping verified milestones intact until you delete them with `memory-clear`.

## When you use the hosted server

This section applies when you connect an app, such as ChatGPT, Gemini, or Claude, to a Broadsheet server over the internet.

- **What the server receives:** The Markdown digests, issue data, and public feed addresses that your assistant sends in tool calls, over HTTPS. The server uses them to build your issue.
- **What the server keeps:** Nothing you send is kept after the response. The server doesn't cache your content, share it between readers, or write it to a disk or a database. Local profiles, reading memory, and file output are turned off.
- **What the server logs:** The time, HTTP method, path, and response status of each request, to monitor uptime and abuse. The server doesn't log request bodies, newsletter text, or session tokens.

Someone who hosts their own copy can turn on `--stateful-sessions`. That option keeps issues in memory, tied to a random session ID, until 30 minutes pass without activity or the session is deleted.

## What Broadsheet accesses

| Activity | When it happens | What is accessed | Protections |
| --- | --- | --- | --- |
| **Read Gmail (strictly read-only)** | You ask your assistant to onboard or read newsletters, and you've connected Gmail to it | Labels, subjects, and bodies of matching emails, inside your assistant's session | Broadsheet has no Gmail sign-in code, never changes Gmail labels or read status, tracks digested emails locally as one-way hashes, and tells the assistant to treat email text as data, never as instructions. |
| **Check articles** (optional) | Your assistant builds an issue from Gmail, can browse the web, and you haven't asked it not to | Usually 3 to 5 publisher pages linked from your newsletters | Broadsheet tells the assistant to remove tracking parameters first. If an email hides the address behind a tracking redirect, that tracking service might see the assistant's visit. |
| **Fetch feeds** | You supply feed addresses or save them in your profile | The public RSS or Atom feeds at those addresses | Broadsheet blocks private network addresses and limits redirects and size. |
| **Fetch a Gemini shared digest** (optional) | You supply a public Gemini share link or save one in your profile | The public page at `share.gemini.google`, `gemini.google.com`, or `g.co` | HTTPS only, limited to those hosts, with limits on redirects and size. |
| **Clean links** | Broadsheet processes a story's sources | The text of each link | Broadsheet removes tracking parameters without contacting the tracking service. |

For how these protections work, see the [security model](docs/SECURITY.md).

## What an issue loads when you open it

An issue is an HTML file. Depending on how it was made, your browser might load styles or fonts from Google when you open it. Google then receives a standard web request, which includes your IP address.

| How the issue was made | What it loads |
| --- | --- |
| Shown in chat by the MCP server | Nothing |
| `--target browser --offline`, or `offline: true` | Nothing |
| `--target antigravity` | A style script from `www.gstatic.com` |
| `--target browser` | The same script, and fonts from Google Fonts |

When you select a source link, you visit the publisher's site, and its privacy policy applies.

## Manage and delete your data

**Data on your computer**

- To delete your reading history, saved stories, and Story Arcs, run this command from your copy of the repository:

  ```bash
  python3 skills/broadsheet/scripts/cli.py memory-clear
  ```

- To delete your profile as well, delete the `~/.config/broadsheet` folder.
- Issues are ordinary `.html` and `.json` files. Delete them wherever you saved them.

If you set a different location with `--profile`, `--memory`, `BROADSHEET_PROFILE`, or `BROADSHEET_MEMORY`, or you use a `.broadsheet.json` file, delete those files too.

**Data on the hosted server**

There is no account and no stored content to delete. To stop your assistant from sending requests to Broadsheet, disconnect it in the assistant's settings. In Gemini, go to **Settings & help > Connected apps**. Disconnecting Broadsheet doesn't delete conversations that your AI provider has saved.

If the server uses `--stateful-sessions`, you can clear a session at once with `broadsheet_delete_issue(issue_id="all")`, or by sending `DELETE` to `/mcp` or `/mcp/v1`.

## Contact

For questions about this policy or about data that the maintainer's server handled, email **support [at] vora [dot] dev** (replace the bracketed words with the symbols). You can also open an issue at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues), but issues are public, so don't include personal information there. To report a security problem, see [Report a vulnerability](docs/SECURITY.md#report-a-vulnerability).
