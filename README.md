<div align="center">
  <img src="assets/logo.svg" alt="Broadsheet logo" width="88" height="88" />
  <h1>Broadsheet</h1>
  <p><strong>Understand what changed without clearing your inbox.</strong></p>
  <p>
    <a href="#quickstart">Quickstart</a> &middot;
    <a href="#install-broadsheet">Install</a> &middot;
    <a href="#one-calm-layered-reader">Reader</a> &middot;
    <a href="#privacy-and-security">Privacy</a> &middot;
    <a href="#documentation">Documentation</a>
  </p>
</div>

Broadsheet turns the newsletters, blogs, and feeds you follow into one short magazine issue. It runs inside your AI assistant, or on its own in a terminal.

When you check in, your assistant gathers what arrived since your last visit and merges repeat coverage into one story. Each story links to its original sources.

![A newsletter inbox with nine unread emails, next to the same news as a calm single-column Broadsheet v2 issue with a Keep reading preview](assets/hero-before-after.png)

## Quickstart

**Using Google Antigravity, Claude Code, or Codex?** [Install the plugin](#install-the-plugin), [choose where your news comes from](#choose-where-your-news-comes-from), and [ask for an issue](#ask-for-an-issue). You don't need to clone this repository or set up an MCP server.

To try Broadsheet without an AI assistant, build a sample issue on your computer. You need Git and Python 3.10 or later, and there are no packages to install.

1. Clone the repository and build the issue:

   ```bash
   git clone https://github.com/naheed/broadsheet.git
   cd broadsheet
   python3 skills/broadsheet/scripts/cli.py build \
     --from markdown examples/sample-digest.md \
     --theme editorial --target browser -o broadsheet.html
   ```

2. Open `broadsheet.html` in your browser. You see a calm single-column issue where each story unfolds in place (**Summary** → **Keep reading** → **Go deeper**), plus an optional **In brief** rail below the main stories.

To build an issue from a live feed, replace the source:

```bash
python3 skills/broadsheet/scripts/cli.py build \
  --from rss https://blog.python.org/feeds/posts/default \
  --theme editorial --target browser -o broadsheet.html
```

## Install Broadsheet

Choose the option that matches how you read. **Hosted MCP v2** is the fastest way to get started across web and mobile AI apps with synced cross-device continuity; **Local Plugin** keeps everything 100% on your own computer with offline HTML exports.

| Where you read | What to install | Gmail | Remembers past issues |
| --- | --- | --- | --- |
| ChatGPT, Claude, or Gemini on the web / mobile | [Hosted MCP v2 server](#connect-to-the-hosted-mcp-server) *(fastest setup)* | Through your assistant's Gmail connection | Yes (synced across chats & devices via Google Sign-In) |
| Google Antigravity, Claude Code, or Codex | [Local Plugin](#install-the-plugin) *(100% local & offline HTML)* | Through your assistant's Gmail connection | Yes (`~/.config/broadsheet/memory.db`) |
| Claude Desktop, Cursor, or the OpenAI Agents SDK | [Local MCP server](#run-the-local-mcp-server) | Through your app's Gmail connection, if it has one | Yes (`~/.config/broadsheet/memory.db`) |

For step-by-step instructions for each app, see [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md).

### Install the plugin

The plugin includes everything Broadsheet needs except Python 3.10 or later, which must be on your computer. There is no MCP server to set up.

**Google Antigravity**

```bash
agy plugin install https://github.com/naheed/broadsheet
```

**Claude Code**

```bash
claude plugin marketplace add naheed/broadsheet
claude plugin install broadsheet@naheed-broadsheet
```

**OpenAI Codex**

```bash
codex plugin marketplace add naheed/broadsheet
```

Then turn on **Broadsheet** in the Codex plugin directory.

### Run the local MCP server

Skip this section if you installed the plugin.

The Model Context Protocol (MCP) server lets other AI apps call Broadsheet as a tool. Clone this repository, then copy the [configuration for your app](docs/mcp-configs/) and set the path to `skills/broadsheet/scripts/mcp_server.py`.

### Connect to the hosted MCP server

Skip this section if you installed the plugin and want everything strictly local.

Add this address to any client that supports Streamable HTTP + MCP OAuth 2.1 (ChatGPT, Claude Web, Gemini, MCP Inspector):

```text
https://broadsheet-mcp.cloud.run/mcp/v2
```

Sign in once with Google (identity only—Broadsheet never requests Gmail scopes or stores email bodies). Your catch-up window, reading lens, one-way hashed digested IDs, saved stories, and Story Arc timelines stay synced across chats and devices—matching the local plugin experience, with 1-click export or full deletion anytime. *(Both local `memory.db` and hosted `/mcp/v2` share the same portable v2.0 snapshot format so you can migrate freely between them.)*

## Choose where your news comes from

Broadsheet has no news of its own, and it can't open your inbox. Your assistant gathers the newsletters and passes them to Broadsheet, which turns them into an issue. Choose at least one source:

| Source | What to do first | Then ask |
| --- | --- | --- |
| **Gmail** | [Connect Gmail to your assistant](docs/PLATFORM_EXPERIENCE.md#connect-gmail), not to Broadsheet. | "Read the newsletters in my Gmail from the last 3 days, then use Broadsheet to turn them into one short issue." |
| **Links** | Find each newsletter's public feed. On Substack, add `/feed` to the end of the newsletter's web address. | "Use Broadsheet to make one short issue from these feeds: ..." |
| **Pasted text** | Copy the text of two or three newsletters. | "Use Broadsheet to turn the newsletters below into one short issue." |

Gmail is the only inbox that Broadsheet supports today. If your newsletters arrive in Outlook, iCloud, Yahoo, or another inbox, use links or pasted text. Claude and ChatGPT can also connect to Outlook, but we haven't tested that with Broadsheet. See [Email options beyond Gmail](skills/broadsheet/references/email-providers.md).

## Ask for an issue

After you install Broadsheet, ask your assistant for what you need:

| To do this | Ask |
| --- | --- |
| Set up Broadsheet with your Gmail newsletters | "Set up Broadsheet with my Gmail." |
| Catch up after a few days away | "Catch me up on what changed in my unread newsletters since my last Broadsheet check-in." |
| Read feeds in one calm issue | "Build a Broadsheet issue from these RSS feeds." |
| Start with stories expanded | "Re-render today's Broadsheet in in-depth mode." |
| Find a story you saved | "Find my saved Broadsheet stories and Story Arcs about open-weight inference pricing." |

A **Story Arc** links related updates over weeks, so you can see how a story developed. Story Arcs and saved stories work both in the **Hosted MCP v2** personal desk (synced across devices) and in the **Local Plugin / Local MCP server** (`~/.config/broadsheet/memory.db`).

## One calm layered reader

Broadsheet uses one calm single-column reader for every issue. Every story unpacks in place, so nothing above your eye ever rewrites itself:

| Layer | What you see |
| --- | --- |
| **Summary** *(default)* | The beat (plus `Ongoing · <Arc>` when active), headline, two-sentence lead, inline *Why it matters:*, and a one-line **Sources:** strip. |
| **Keep reading** | Key numbers (as a slim horizontal bar when present), a word-for-word quote (when real), and the full reporting from your gathered sources. |
| **Go deeper** | Primary documents, recent live web updates, and past Story Arc history. When a story has not been searched yet, the button reads **Go deeper with live search** and gives you a ready prompt noting it can take up to a minute. |

Minor one-line updates go into a quiet **In brief** rail at the bottom instead of cluttering main stories. The top bar gives you `Expand all` / `Collapse all`, `Saved`, `Search`, and `Aa` (text size and light/dark mode).

Passing `--theme brief` starts stories collapsed at the summary, and `--theme in-depth` starts stories expanded to **Keep reading**—both render through the single unified reader with zero duplicate theme folders.

![A Broadsheet v2 story expanded to Keep reading, showing the summary, Why it matters note, Sources strip, three key numbers, quote, two detail paragraphs, and the Go deeper button](assets/hero-zero-overlap.png)

## What your assistant does

Broadsheet has two parts: instructions that your assistant follows, and Python scripts that build the issue. The results depend on which parts you use.

| Task | With your assistant | Scripts only, from an RSS feed |
| --- | --- | --- |
| Remove tracking parameters from links | Yes | Yes |
| Drop repeated links | Yes | Yes |
| Merge different articles about the same event | Yes | No |
| Check numbers against a cited source | Yes, when it can browse the web | No |
| Write the "Why it matters" note | Yes | No |

AI assistants make mistakes. Before you rely on a number, open the source linked beside the story.

## Privacy and security

- **On your computer:** The scripts send no analytics and no content to the Broadsheet maintainer. Your AI provider still processes whatever you share in a conversation, under its own terms.
- **Reading history:** Broadsheet keeps your saved stories, bi-temporal Story Arcs, one-way hashes of digested email IDs, and a 180-day record of seen links and headline fingerprints in `~/.config/broadsheet/memory.db` (SQLite FTS5; auto-migrates legacy `memory.json`). It never stores raw Gmail IDs, email bodies, or passwords there. To delete the file, run `python3 skills/broadsheet/scripts/cli.py memory-clear`.
- **Hosted server (`/mcp/v2`):** Stores only your isolated personal desk (`users/{uid}` in Firestore: preferences, one-way SHA-256 digested-source hashes with 180-day TTL, saved stories, and Story Arcs), runs a zero-retention editorial pass (`gemini-helium`, `store: false`), and keeps standard Cloud Run request logs for 30 days. You can export or delete everything in one step at any time.
- **Gmail (read-only):** Broadsheet has no access to your Gmail account. Your assistant reads mail through its own connection, and Broadsheet keeps Gmail strictly read-only—it never changes labels or marks messages as read.

For details, see the [privacy policy](PRIVACY.md), [how to manage and delete your data](PRIVACY.md#manage-and-delete-your-data), the [security model](docs/SECURITY.md), and the [terms of service](TERMS.md).

## Documentation

**Use Broadsheet**

- [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md) in your app.
- [Personalize your issues](skills/broadsheet/references/personalization.md) with a title, reader lens, and default sources.
- [Email options beyond Gmail](skills/broadsheet/references/email-providers.md): what Apple, Microsoft, Yahoo, and others offer.
- [Create a theme](skills/broadsheet/references/theme-authoring.md) with HTML, CSS, and JavaScript.

**Build and host**

- [Contribute to Broadsheet](CONTRIBUTING.md): architecture, local development, and tests.
- [Issue Bundle reference](skills/broadsheet/references/schema.md): the JSON format that connects sources to themes.
- [Content gathering guide](skills/broadsheet/references/aggregation-guide.md): the rules your assistant follows when it writes an issue.
- [Deploy the MCP server](docs/DEPLOYMENT.md) on Google Cloud Run.
- [Submit to plugin directories](docs/MARKETPLACE_SUBMISSION.md) (for maintainers).

**About the product**

- [Product one-pager](docs/PRODUCT_ONE_PAGER.md): goals, principles, and what we won't build.
- [Product narrative](docs/PRODUCT_NARRATIVE.md): the launch story (draft).
- [Idea backlog](docs/PRODUCT_BACKLOG.md): reader research and experiments.
- [Writing principles](docs/WRITING_PRINCIPLES.md): how we write docs.

## License

Broadsheet is available under the [MIT License](LICENSE).
