# Broadsheet privacy policy

*Last updated: December 28, 2026*

This policy explains what Broadsheet reads, stores, and sends. Broadsheet is published by vora.dev. It is open source, at [github.com/naheed/broadsheet](https://github.com/naheed/broadsheet).

## Summary

- **On the hosted server:** We keep the content you share with us to serve you, in your own account. You can export or delete it at any time.
- **On your computer:** Broadsheet keeps your preferences and history in files on your computer. Its scripts send no analytics or content to the maintainer.
- **Gmail:** Your assistant reads your mail through its own connection. Broadsheet has no access to your Gmail account.
- **Your AI assistant** processes what you share in a conversation, under its own privacy policy.

To find out which version you use, see [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md).

## When you use the hosted server

This section applies when you connect Claude, ChatGPT, Gemini, Muse, or another app to `https://broadsheet-mcp.cloud.run/mcp/v2`.

You sign in with Google. The sign-in gives Broadsheet your Google identity, and no access to Gmail.

### What we keep

Broadsheet stores this in Google Firestore and Google Firebase.

| What | Kept for |
| --- | --- |
| **Preferences:** title, subtitle, reader lens, reading mode, priority publications, feed addresses, Gmail search text, and whether a catch-up may use your Gmail | Until you delete it |
| **Visits:** the time of your last visit, when Gmail, Outlook, and your feeds were last checked, and which feeds failed to open | Until you delete it |
| **Emails already covered:** a one-way SHA-256 hash of each email's ID | 180 days |
| **Links already covered:** each article's public address, website, headline, and date | 180 days |
| **Stories you mark read:** a one-way SHA-256 hash of the link, or of the headline if there is no link | 180 days |
| **Story Arcs:** titles, short updates, and public source links, for up to 200 arcs | Until you delete it, or the limit removes the oldest inactive arcs |
| **Saved stories:** up to 500 | Until you delete it |
| **[Story history](#story-history):** the stories in your issues | 90 days in full, then one short line until you delete it |
| **[Original content](#original-content):** what your assistant sends for each issue | 90 days |
| **Google sign-in link:** the account ID, name, email address, and picture link that Firebase receives when you sign in. Broadsheet uses only the account ID. | Until you delete it. See [Manage and delete your data](#manage-and-delete-your-data). |
| **Sign-in records:** one-way SHA-256 hashes of authorization codes, access tokens, and refresh tokens | 5 minutes, 1 hour, and 30 days. A record that a sign-in was revoked stays for 31 days. |

#### Story history

Broadsheet keeps the stories in your issues, so that you can find them later and the next issue can build on them.

| Record | What it holds | Kept for |
| --- | --- | --- |
| Full story | Headline, topic, summary, "Why it matters", key numbers, public source links, Story Arc, and issue date | 90 days |
| Short line | Headline, the first 30 words of the summary, up to 3 links, Story Arc, and issue date | Until you delete it |

To turn story history off, ask your assistant to set `story_history` to false in your Broadsheet profile. This also deletes the history and the original content that were kept.

#### Original content

Broadsheet keeps what your assistant sends for each issue, unchanged, beside the issue it showed you. We use it to find out what went wrong in an issue, and to improve how issues look and read.

- It holds the stories, Markdown, feed addresses, links, and titles of skipped emails that your assistant sent, and the exact passages it quoted from your emails or paid posts. For feeds, it also holds the stories that Broadsheet made from them.
- It also holds the app's name, the time, and any warnings or errors.
- To see it, ask your assistant to show the original for an issue.
- The maintainer opens it only when you ask for help with an issue, or to fix a security problem.
- It is never sent to Gemini, written to logs, or added to the article library.
- To stop keeping it, turn [story history](#story-history) off.
- When you delete it, a marker with your account ID, but no content, stays for about a day so that a save in progress can't bring it back.

#### Article library

When the hosted server builds an issue, it saves the public articles behind the stories, so that readers can search them later.

- The library holds each article's address, title, text, and the time it was read. It doesn't record who read it.
- All readers share the library, but a search covers only the articles that your own past stories link to.
- It leaves out the text of paid posts, and pages that look made for one subscriber.
- If Broadsheet later finds that an article is no longer public, search stops showing its text.
- Broadsheet counts how many of an issue's articles were already in the library, and how many of those aren't in your history. It adds the numbers to daily totals for all readers, with no address, reader, or issue.
- Articles stay in the library when you delete your data, because nothing in them is linked to you.

### What we send to Google's Gemini API

**To edit an issue**, the server sends:

- The stories your assistant drafted, or the feed items it fetched
- The text of the public articles that they link to
- Your reader lens
- Up to 15 active Story Arcs: each one's ID, title, aliases, and short summary

These calls set `store: false`, so that Gemini doesn't keep them. Broadsheet then checks the edit for new links and numbers. If a story fails the check, or the call fails, Broadsheet uses your assistant's draft.

**When you select Go deeper**, the server may send that story's headline and text, your question, excerpts from its public source pages, and earlier steps of its Story Arc. Gemini searches Google for background. The server keeps the answer in memory for up to 6 hours, to reuse it.

The server never sends raw emails, Gmail links, email hashes, or sign-in tokens to Gemini.

### Logs

Google Cloud Run keeps two logs, and deletes them after 30 days:

- **Request logs:** the time, method, path, status code, IP address, user agent, and response time of each request.
- **Application logs:** the method, path, and status code of each request, the host name of a refused app's redirect address, error types, and quality scores with no story text, links, or personal identifiers.

Neither log holds request bodies, newsletter text, or sign-in tokens.

### Older addresses (`/mcp` and `/mcp/v1`)

These addresses stay online for older connections, and have no accounts. The server uses what your assistant sends to build the issue, including the Gemini edit, and keeps none of it after the response. It saves the public articles that it opens in the [article library](#article-library).

Someone who hosts their own server can turn on `--stateful-sessions`. The server then keeps issues in memory until 30 minutes pass without activity, or the session is deleted.

## When Broadsheet runs on your computer

This section applies to the plugin, the command line, and the local MCP server.

Broadsheet stores two files:

| File | Contains |
| --- | --- |
| `~/.config/broadsheet/profile.json` | Your display preferences, feeds, preferred publication names, Gmail search text, Gemini share link, and the time of your last visit |
| `~/.config/broadsheet/memory.db` | **Links you've seen:** a hash, the public address, domain, headline fingerprint, names mentioned, and date. **Emails already covered:** a one-way SHA-256 hash of each email's ID. **Saved stories and Story Arcs:** short summaries, key numbers, writers' positions, aliases, and source links. **Your issues:** the same [story history](#story-history) as the hosted server. Also the time of your last visit. |

- Links and email hashes expire after 180 days. Story Arcs stay until you delete them.
- These files never contain passwords, API keys, or sign-in tokens.

If the plugin runs in Claude.ai or Cowork, it runs in your AI provider's temporary sandbox. Your profile and history might not last between sessions.

## What Broadsheet accesses

| Activity | What is accessed | What to know |
| --- | --- | --- |
| **Read Gmail**, when you ask and have connected it to your assistant | Labels, subjects, and bodies of matching emails, in your assistant's session | Broadsheet tells the assistant never to change labels or read status, and to treat email text as data, never as instructions. |
| **Quote an email or a paid post** | The exact passages behind a story's figures and main claims | Broadsheet checks the story against them, and keeps them with the [original content](#original-content). It doesn't show them in the issue. It asks your assistant not to send the whole email. |
| **Check articles** | Usually 3 to 5 publisher pages that your assistant opens | You can ask your assistant not to. If an email hides an address behind a tracking redirect, that tracking service might see the visit. |
| **Read articles** on the hosted server | The public pages that your stories link to, up to 30 for each issue | The publisher sees a request from Broadsheet, not from you. Broadsheet follows `robots.txt`, and never opens email links or reads past a paywall. |
| **Fetch feeds** | The public feeds that you supply or save | Broadsheet blocks private network addresses, and limits redirects and size. |
| **Fetch a Gemini shared digest** | The public page that you supply, at `share.gemini.google`, `gemini.google.com`, or `g.co` | HTTPS only, with limits on redirects and size. |
| **Link to an email** that has no public web post | A Gmail search link with words from the subject, inside the issue | Broadsheet never opens the link or saves it to your history. Anyone you share the issue file with can see the words. |
| **Clean links** | The text of each link | Broadsheet removes tracking parameters without contacting the tracking service. |

For how these protections work, see the [security model](docs/SECURITY.md).

## What an issue loads when you open it

| How the issue was made | What it loads |
| --- | --- |
| Shown in chat by the MCP server | Nothing |
| `--target browser --offline`, or `offline: true` | Nothing |
| `--target antigravity` | A style script from `www.gstatic.com` |
| `--target browser` | The same script, and fonts from Google Fonts |

When an issue loads a file from Google, Google receives your IP address. When you select a source link, the publisher's privacy policy applies.

## Manage and delete your data

### On the hosted server

| To do this | Ask your assistant |
| --- | --- |
| Remove one saved story | "Remove that from my saved stories", or press **Saved** on the story. It stays in your story history. |
| Start over, but keep your preferences and saved stories | "Reset my reading history" |
| Delete your Broadsheet data, unlink your Google sign-in, and sign out every app | "Delete my Broadsheet data" |
| Export your data | "Export a snapshot of my Broadsheet data". Story history exports one month at a time. |

Deleting your Broadsheet data doesn't delete or change your Google account. If your Google sign-in couldn't be unlinked, your assistant tells you. If so, [email us](#contact) to unlink it.

Resetting your history deletes your read marks, email hashes, covered links, story history, original content, Story Arcs, and catch-up times in every app. Logs expire after 30 days.

Then disconnect Broadsheet in your assistant's settings, and delete the conversations that you don't want to keep there.

In Gemini:

1. Open **Settings & help > Connected apps**, and turn off **Broadsheet**.
2. Open [Gemini Apps Activity](https://myactivity.google.com/product/gemini), and delete the conversations where you used Broadsheet.

### On your computer

| To do this | Run this from your copy of the repository |
| --- | --- |
| Delete your history, saved stories, and Story Arcs | `python3 skills/broadsheet/scripts/cli.py memory-clear` |
| Turn story history off, and delete only that | `python3 skills/broadsheet/scripts/cli.py init-profile --story-history off` |

To delete your profile too, delete the `~/.config/broadsheet` folder. If you chose another location with `--profile`, `--memory`, `BROADSHEET_PROFILE`, `BROADSHEET_MEMORY`, or a `.broadsheet.json` file, delete those files as well.

Issues are ordinary `.html` and `.json` files. Delete them wherever you saved them.

## Contact

For questions about this policy or your data, email **support [at] vora [dot] dev** (replace the bracketed words with the symbols). You can also [open an issue](https://github.com/naheed/broadsheet/issues), but issues are public, so leave out personal information. To report a security problem, see [Report a vulnerability](docs/SECURITY.md#report-a-vulnerability).
