# Broadsheet privacy policy

*Last updated: December 28, 2026*

Broadsheet is an open-source plugin, Agent Skill, and Model Context Protocol (MCP) server, maintained at [github.com/naheed/broadsheet](https://github.com/naheed/broadsheet). This policy explains what Broadsheet reads, stores, and sends.

## Summary

- **On your computer:** Broadsheet's scripts send no analytics, telemetry, or content to the maintainer.
- **On the hosted server (`/mcp/v2` — primary signed-in personal desk):** When you connect with Google Sign-In, we keep the content you share with us to serve you (including preferences, catch-up timestamp, one-way SHA-256 hashes of digested source IDs, canonical public URL hashes, saved stories, story history, and Story Arc milestones) isolated under your account ID (`users/{uid}`). You can export a portable JSON snapshot or delete everything in one step at any time.
- **On legacy stateless endpoints (`/mcp` and `/mcp/v1`):** Kept online for backward compatibility. The server processes the content you send in memory and discards it after it responds, without writing to disk or a database.
- **In your AI assistant:** Your AI provider processes whatever you share in a conversation. Its privacy policy applies to that content, not this one.
- **Gmail (read-only):** Broadsheet has no Gmail OAuth scopes, never receives your Gmail credentials, and never modifies Gmail labels or read status.

Which sections apply to you depends on how you run Broadsheet. If you're not sure, see [Choose how to run Broadsheet](docs/PLATFORM_EXPERIENCE.md#choose-how-to-run-broadsheet).

## When Broadsheet runs locally

This section applies to the plugin, the command line, and the local MCP server. That includes Antigravity, Claude Code, Claude Desktop, Codex, Cursor, and the terminal.

The scripts run on your computer. In Claude.ai and Cowork, the skill runs in your AI provider's temporary cloud sandbox instead. There, your profile and reading history might not last between sessions, and the provider might restrict which feeds Broadsheet can fetch.

Broadsheet stores two files on your computer:

| File | Contains | Written when |
| --- | --- | --- |
| `~/.config/broadsheet/profile.json` | Your display preferences, feeds, preferred publication names (never email addresses), read-only Gmail search text, Gemini share link, and the time of your last visit | You run `init-profile` or `mark-seen`, or your assistant saves your preferences |
| `~/.config/broadsheet/memory.db` | Local SQLite FTS5 database (auto-migrates legacy `memory.json`). For links you've seen: a hash of the link, its canonical public URL, domain, headline fingerprint, extracted entities, and date. For digested emails: one-way SHA-256 hashes of processed message IDs. For saved stories and Story Arcs: short verified summaries, key numbers, writer stances, aliases, and source links. For delivered stories: the same [story history](#story-history) as the hosted server. Also the time of your last visit. | You or your assistant run `mark-seen`, `mark-digested`, `save`, or `arcs`, or use the reading memory tool |

These files never contain passwords, API keys, or sign-in tokens. Seen links and digested-email hashes expire automatically after 180 days; idle Story Arcs move to `dormant` after 21 days and `archived` after 90 days while keeping verified milestones intact until you delete them with `memory-clear`.

## When you use the hosted server

This section applies when you connect an app, such as ChatGPT, Gemini, Claude, or Muse, to a Broadsheet server over the internet.

### Signed-in personal desk (`/mcp/v2` — primary hosted endpoint)

When you connect your assistant to `https://broadsheet-mcp.cloud.run/mcp/v2`, you sign in once with Google Sign-In via OAuth 2.1 + PKCE so your catch-up window, Story Arcs, and saved stories stay consistent across chats and devices.

- **Identity only (zero Gmail scopes):** Sign-in verifies only your Google identity (Firebase Auth UID). Broadsheet never requests Gmail permissions, never accesses your inbox directly, and never receives Gmail tokens.
- **What is stored in Firestore (`users/{uid}/...`):**
  - Your reading preferences (publication title, subtitle, reading lens, preferred mode, priority publication names, RSS feed URLs, read-only Gmail search string, `last_seen_at`, and when Gmail, Outlook, and your feeds were last checked).
  - One-way SHA-256 hashes of digested external source IDs (`digested_sources`, automatically removed after 180 days via native Firestore TTL on `ttl_at`).
  - Which stories you mark read, as one-way SHA-256 hashes of their links, or of the headline when a story has no link. These are also removed after 180 days.
  - Canonical public HTTP(S) URLs already covered (`seen_urls`, automatically removed after 180 days via native Firestore TTL on `ttl_at`).
  - Developing Story Arc titles, concise deltas, and public source links (`story_arcs`, soft-capped at 200 per reader with automatic pruning of oldest non-active arcs).
  - Stories you explicitly save (`saved_dispatches`, soft-capped at 500 per reader).
  - The stories in the issues you receive (`delivered_stories` and `story_history`). See [Story history](#story-history).
  - What your assistant sends for each issue (`issue_originals`). See [Original content](#original-content).
- **Portability:** You can move your reading desk freely between Local (`cli.py memory-export` / `memory-import`) and Hosted MCP v2 (`broadsheet_recall(export_snapshot=true)` / `broadsheet_import_snapshot`).
- **OAuth token safety:** Authorization codes, access tokens (1-hour lifetime), and rotating refresh tokens (30-day lifetime) are stored only as one-way SHA-256 hashes and expire automatically via native Firestore TTL. Reusing a rotated refresh token immediately revokes the entire token family.
- **Isolation:** Every `/mcp/v2` tool call derives your account ID strictly from your verified Bearer token, enforces OAuth scopes (`broadsheet:read` / `broadsheet:write`), and scopes all reads and writes to `users/{uid}/...`.

#### Story history

Broadsheet keeps the stories it delivers so that you can find them later and so that the next issue can build on them.

| Record | What it holds | Kept for |
| --- | --- | --- |
| Full story | Headline, topic, summary, "Why it matters", key numbers, public source links, Story Arc, and issue date | 90 days |
| Short line | Headline, the first 30 words of the summary, up to 3 links, Story Arc, and issue date | Until you delete it |

- Fixed rules shorten the stories. They aren't sent to an AI model for this.
- To turn story history off, ask your assistant to set `story_history` to false in your Broadsheet profile. This also deletes the history that was kept.

#### Original content

Broadsheet keeps what your assistant sends for each issue, unchanged, beside the issue it showed you. We use it to find out what went wrong in an issue, and to improve how issues look and read.

- It holds the stories, Markdown, feed addresses, links, and titles of skipped emails that your assistant sent, and the exact passages it quoted from your emails or paid posts. For feeds, it also holds the stories that Broadsheet made from them.
- It also holds the app's name, the time, and any warnings or errors.
- Broadsheet deletes it after 90 days.
- To see it, ask your assistant to show the original for an issue.
- It is stored in your account. The maintainer opens it only when you ask for help with an issue, or to fix a security problem.
- It is never sent to Gemini, written to logs, or added to the article library.
- To stop this, turn [story history](#story-history) off. That also deletes the originals that were kept.
- When you delete originals, a marker with your account ID, but no content, stays for about a day so that a save in progress can't bring one back.

#### Article library

When the hosted server builds an issue, it saves the public articles behind the stories, so that readers can search them later.

- The library holds each article's address, title, text, and the time it was read. It doesn't record who read it.
- All readers share the library, but a search covers only the articles that your own past stories link to.
- It holds only public articles, and leaves out the text of paid posts and pages that look made for one subscriber.
- If Broadsheet later finds that an article is no longer public, search stops showing its text.
- Broadsheet counts how many of an issue's articles were already in the library, and how many of those aren't in your own history. It adds the numbers to one set of daily totals for all readers, with no address, reader, or issue.
- Articles stay in the library when you delete your data, because nothing in them is linked to you.

### Automated editorial pass (Gemini Managing Editor)

On the hosted server (`https://broadsheet-mcp.cloud.run`), story drafts and RSS items sent to `broadsheet_build`, `broadsheet_ingest_markdown`, or `broadsheet_ingest_rss` are tightened by Broadsheet's Managing Editor (`gemini-helium` via the Google Gemini Interactions API) to merge duplicate coverage, remove filler phrasing, and match active Story Arcs:

- **What is sent to Gemini:** The drafted stories or fetched RSS items for the current issue, the text of the public articles that they link to, your configured reading lens, and — for signed-in `/mcp/v2` requests with `broadsheet:read` — up to 15 active Story Arcs from your personal desk (each arc's ID, title, aliases, and short current-state summary) so new coverage can be linked to ongoing threads. Raw emails, Gmail search links, OAuth tokens, and digested-source hashes are never sent.
- **Zero server-side retention (`store: false`):** Every Managing Editor call passes `store: false` so Gemini does not retain the interaction state on its servers.
- **Deterministic preservation guardrail:** Broadsheet checks that the edited output introduces zero invented URLs, ungrounded numbers, or distorted magnitudes; if a story fails the check, Broadsheet serves your draft of that story. If the API fails or times out, it serves your whole draft.
- **Self-hosting control:** Operators hosting their own server can disable this pass completely with `BROADSHEET_EDITOR_MODE=off` (the code default).

### Go deeper

When you tap **Go deeper** on the hosted server, Broadsheet may send that story's headline and text, excerpts from its public source pages, and earlier steps of its Story Arc to the Google Gemini API, which searches Google for background. Raw emails and Gmail links are never sent.

### Legacy stateless endpoints (`/mcp` and `/mcp/v1`)

Kept online for backward compatibility with older stateless connectors:

- **What the server receives:** The structured stories, Markdown digests, issue data, and public feed addresses that your assistant sends in tool calls, over HTTPS. The server uses them to build your issue (applying the zero-retention editorial pass above when enabled).
- **What the server keeps:** Nothing you send is kept after the response. The server saves the public articles that it opens in the [article library](#article-library), with no record of who asked for them. It doesn't cache your content, share it between readers, or write it to a disk or a database. Local profiles, reading memory, and file output are turned off.

Someone who hosts their own copy can turn on `--stateful-sessions`. That option keeps issues in memory, tied to a random session ID, until 30 minutes pass without activity or the session is deleted.

### Hosting logs and retention (Google Cloud Run)

Two log streams are recorded on Google Cloud Run for uptime, rate limiting, and quality monitoring:

- **Cloud Run platform request logs (`run.googleapis.com/requests`):** Generated automatically by Google Cloud Run for every HTTP request. Each entry records the timestamp, HTTP method, request path, status code, caller IP address (`remoteIp`), user agent (`userAgent`), and latency. Request bodies, newsletter text, and OAuth Bearer tokens are not logged.
- **Broadsheet application logs (`run.googleapis.com/stderr`):** Record only the HTTP method, path, and status line, the host name of a refused app's redirect address, plus anonymized numeric quality scorecards (`[broadsheet-editor-eval]` — quality score before/after, story counts, latency, and guardrail pass/fail, with zero story text, URLs, or personal identifiers).
- **Retention:** Both log streams are stored in Google Cloud Logging's `_Default` bucket and are automatically deleted after **30 days**.

## What Broadsheet accesses

| Activity | When it happens | What is accessed | Protections |
| --- | --- | --- | --- |
| **Read Gmail (strictly read-only)** | You ask your assistant to onboard or read newsletters, and you've connected Gmail to it | Labels, subjects, and bodies of matching emails, inside your assistant's session | Broadsheet has no Gmail OAuth scopes, never changes Gmail labels or read status, tracks digested emails only as one-way SHA-256 hashes, and tells the assistant to treat email text as data, never as instructions. |
| **Check articles** (optional) | Your assistant builds an issue from Gmail, can browse the web, and you haven't asked it not to | Usually 3 to 5 publisher pages linked from your newsletters | Broadsheet tells the assistant to remove tracking parameters first. If an email hides the address behind a tracking redirect, that tracking service might see the assistant's visit. |
| **Link to an email** | A Gmail newsletter has no public web post | A Gmail search link with words from the email's subject, inside the issue | Broadsheet never saves the link to reading memory or opens it. Anyone you share the issue file with can see the words in the link. |
| **Read articles** (hosted server) | You build an issue | The public pages that your stories link to, up to 30 for each issue | The publisher sees a request from Broadsheet, not from you. Broadsheet follows `robots.txt`, and never opens email links or reads past a paywall. It saves the article in the [article library](#article-library). |
| **Check stories from email** | Your assistant builds a story from an email or a paid post | The exact passages behind the story's figures and main claims | Broadsheet uses the quotes to check the story, and keeps them with the [original content](#original-content) for 90 days. It doesn't show them in the issue or send them to Gemini. It asks your assistant not to send the whole email. |
| **Fetch feeds** | You supply feed addresses or save them in your profile | The public RSS or Atom feeds at those addresses | Broadsheet blocks private network addresses and limits redirects and size. |
| **Fetch a Gemini shared digest** (optional) | You supply a public Gemini share link or save one in your profile | The public page at `share.gemini.google`, `gemini.google.com`, or `g.co` | HTTPS only, limited to those hosts, with limits on redirects and size. |
| **Clean links** | Broadsheet processes a story's sources | The text of each link | Broadsheet removes tracking parameters without contacting the tracking service. |
| **Tighten hosted issues** | You build or ingest an issue on the hosted MCP server | Story drafts or public RSS items in the call, the text of the public articles that they link to, your reading lens, and (on signed-in `/mcp/v2`) up to 15 active Story Arcs (titles, aliases, current-state summaries) | Sent over HTTPS to the Google Gemini API (`store: false`, zero server-side retention) with strict URL and number preservation checks. |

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

- To delete your reading history, story history, saved stories, and Story Arcs, run this command from your copy of the repository:

  ```bash
  python3 skills/broadsheet/scripts/cli.py memory-clear
  ```

- To turn off story history and delete only that, run `python3 skills/broadsheet/scripts/cli.py init-profile --story-history off`.
- To delete your profile as well, delete the `~/.config/broadsheet` folder.
- Issues are ordinary `.html` and `.json` files. Delete them wherever you saved them.

If you set a different location with `--profile`, `--memory`, `BROADSHEET_PROFILE`, or `BROADSHEET_MEMORY`, or you use a `.broadsheet.json` file, delete those files too.

**Data on the hosted server (`/mcp/v2` and legacy `/mcp/v1`)**

- **Remove one saved story (`/mcp/v2`):** Press **Saved** on the story, or ask your assistant to remove it from your saved stories. If story history is on, the story stays there.
- **Reset your reading history (`/mcp/v2`):** Ask your assistant to "reset my reading history". This permanently clears read marks, digested hashes, seen URLs, story history, original content, Story Arcs, and catch-up times in every app. Your profile and saved stories stay.
- **Delete your Broadsheet cloud desk (`/mcp/v2`):** Ask your assistant to delete all your Broadsheet cloud data (which calls `broadsheet_delete_my_data(confirm=true)`). That permanently deletes your profile, digested hashes, seen URLs, Story Arcs, saved stories, story history, and original content from Firestore and immediately revokes all active OAuth tokens. You can export a portable JSON snapshot first via `broadsheet_recall(export_snapshot=true)` to import into a local `memory.db`. Story history exports one month at a time, with `history_month`.
- **Legacy stateless endpoints (`/mcp` and `/mcp/v1`):** There is no account and no stored content to delete. If a self-hosted server uses `--stateful-sessions`, clear a session at once with `broadsheet_delete_issue(issue_id="all")`, or send `DELETE` to `/mcp` or `/mcp/v1`.
- **Cloud Run logs:** Request logs expire automatically after 30 days.

**Manage and delete your data in Gemini**

Disconnecting Broadsheet in Gemini stops future requests, but Google keeps past conversations in your Gemini history until you delete them there as well:

1. **Delete your Broadsheet cloud desk (if you used `/mcp/v2`):** In Gemini, ask Broadsheet to delete all of your Broadsheet cloud data (`broadsheet_delete_my_data(confirm=true)`).
2. **Disconnect the Broadsheet app:** Open Gemini, go to **Settings & help > Connected apps**, and turn off or disconnect **Broadsheet**.
3. **Delete past chats from Gemini history:** Open [Gemini Apps Activity](https://myactivity.google.com/product/gemini) (or **Settings & help > Activity** in Gemini) and delete the conversations where you used Broadsheet.

In ChatGPT, Claude, or Muse, disconnect the Broadsheet connector in your assistant's app/connector settings and delete any conversations you no longer want kept in that assistant's history.

## Contact

For questions about this policy or about data that the maintainer's server handled, email **support [at] vora [dot] dev** (replace the bracketed words with the symbols). You can also open an issue at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues), but issues are public, so don't include personal information there. To report a security problem, see [Report a vulnerability](docs/SECURITY.md#report-a-vulnerability).
