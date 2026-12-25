# Set up Broadsheet

This guide helps you choose how to run Broadsheet, install it in your app, and build your first issue.

## Choose how to run Broadsheet

| Option | Choose it if | What you get |
| --- | --- | --- |
| **Plugin or command line** (recommended) | You use Antigravity, Claude Code, Codex, or a terminal | Catch-up history, saved stories, Story Arcs, and issues that you can read offline. The scripts run on your computer. |
| **Local MCP server** | You use Claude Desktop, Cursor, Windsurf, or the OpenAI Agents SDK | The same history and saved stories, offered to your app as tools. The server runs on your computer. |
| **Hosted MCP server** | You use ChatGPT or Claude on the web | An interactive magazine inside the chat, with nothing to install. The server doesn't remember past issues. |

Choose one option. If you install the plugin, you don't need to set up an MCP server.

The local options need Python 3.10 or later. They have no other dependencies.

## Compare apps

| App | How to connect | Where you read | Gmail |
| --- | --- | --- | --- |
| [Google Antigravity](#google-antigravity) | Plugin | Artifact pane | Antigravity Gmail plugin |
| [Claude Code](#claude-code) | Plugin | Your browser | Claude Gmail connector |
| [Claude Desktop](#claude-desktop) | Local MCP server | Your browser or a preview | Claude Gmail connector |
| [Claude.ai and Cowork](#claudeai-and-cowork) | Directory plugin or hosted MCP server | A download, or inside the chat | Claude Gmail connector |
| [OpenAI Codex](#openai-codex) | Plugin or local MCP server | Your browser | Codex or ChatGPT Gmail app |
| [OpenAI Agents SDK](#openai-agents-sdk) | Local MCP server | HTML or JSON that your code receives | A Gmail tool that you supply |
| [ChatGPT on the web](#chatgpt-on-the-web) | Hosted MCP server | Inside the chat | ChatGPT Gmail app |
| [Cursor and Windsurf](#cursor-and-windsurf) | Local MCP server | Your browser | Not required |
| [Terminal](#terminal) | Command line | Your browser | Not available |

Broadsheet never connects to Gmail itself. If you connect Gmail to your assistant, the assistant reads your mail and passes a digest to Broadsheet. Without Gmail, you can use RSS feeds or paste text.

Gmail is the only inbox that Broadsheet supports today. For Outlook, iCloud, Yahoo, and others, see [Use another inbox](#use-another-inbox).

## Connect Gmail

Connect Gmail to your assistant, not to Broadsheet. Your assistant reads the newsletters and passes what it finds to Broadsheet. Broadsheet keeps Gmail **strictly read-only**—it never changes labels or marks messages as read, and tracks digested emails locally in `~/.config/broadsheet/memory.db` as one-way hashes. If you'd rather not connect Gmail, use public feeds or pasted text.

| App | How to connect Gmail |
| --- | --- |
| Claude.ai and Cowork | Open [Connectors](https://claude.ai/customize/connectors), find **Gmail**, and select **Connect**. |
| Claude Code | Connect Gmail on claude.ai, and sign in to Claude Code with the same account. To check, type `/mcp`. |
| ChatGPT | Open [Plugins](https://chatgpt.com/plugins), search for **Gmail**, and add it. |
| Gemini | Open **Settings > Connected Apps** and turn on **Google Workspace**. |
| OpenAI Codex | Type `/plugins`, find **Gmail**, and install it. Then start a new session. |
| Google Antigravity | In the desktop app, open **Plugins > Marketplace** and add **Gmail**. Then open it under **Installed** and connect your account (**read-only** access is enough). |

After connecting Gmail, start with guided onboarding:

> Set up Broadsheet with my Gmail.

Broadsheet inspects your labels and the last 7 days of newsletters (read-only), confirms your reading bucket, favorite publications, and role, saves your local profile, and builds your first issue.

Gmail sign-in from the Antigravity command line has open problem reports: [redirect error on Linux](https://github.com/google-antigravity/antigravity-cli/issues/1820) and [missing credentials on Windows](https://github.com/google-antigravity/antigravity-cli/issues/1569). If it fails for you, use feeds or pasted text.

## Use another inbox

RSS feeds and pasted text work whatever email you use. If you read Gmail in Apple Mail, Outlook, or another app, [connect Gmail](#connect-gmail) as usual, because your assistant connects to the mailbox and not to the app.

We found no connection for AI assistants made by Apple or Yahoo. Microsoft Outlook has one in some apps, but we haven't tested it with Broadsheet:

| App | How to connect Outlook |
| --- | --- |
| Claude.ai and Cowork | Open [Connectors](https://claude.ai/customize/connectors), find **Microsoft 365**, and select **Connect**. For Outlook.com or Hotmail, choose **Personal account**. |
| Claude Code | Connect Microsoft 365 on claude.ai, and sign in to Claude Code with the same account. |
| ChatGPT | Open [Plugins](https://chatgpt.com/plugins) and search for **Outlook Email**. People report that it refuses personal accounts. |
| OpenAI Codex | Type `/plugins` and look for **Outlook Email**. |
| Gemini and Google Antigravity | We found no Outlook connection. |

A work or school account might need your administrator's approval. The Outlook connections can also send or change mail. Broadsheet tells your assistant to only search and read, and you can turn off the other tools in the connection's settings.

For the full comparison and the steps that your assistant follows, see [Email options beyond Gmail](../skills/broadsheet/references/email-providers.md).

## Which AI model works best

Don't switch models for **Brief**, **Editorial**, or **In-Depth**. Every issue needs accurate gathering and clear writing, so split by **stage of work** instead:

| Stage | What the model does | Best picks |
| --- | --- | --- |
| **1. Gather and check facts** | Reads 20 to 40 emails or feeds, skips promos, groups repeat stories, opens original links, and saves checked facts and quotes into `facts.md`. | **Gemini Helium** (`medium` or `high` effort) or **Claude Sonnet 5.6**. On heavy 15+ email batches, split into `facts.md` then `digest.md` and give Gemini a generous output budget so thinking tokens don't cut off the output. |
| **2. Synthesize and write** | Reads the short `facts.md` file and writes plain-English stories at the depth you asked for into `digest.md`. | **Claude Opus 5.6** or **Claude Sonnet 5.6** (sharpest editorial voice and `Why It Matters`), **GPT 6.2 Sol** (fastest and lowest cost while passing all checks), or **Gemini 4 Neon**. |

Quick picks:

- **Google Antigravity (automatic split):** Pick **Orchestrator**. It gathers fast with **Gemini Helium** and writes with **Gemini 4 Neon**.
- **Best single-model balance:** Pick **Claude Sonnet 5.6** for prose quality, **GPT 6.2 Sol** for speed and low cost, or **Claude Opus 5.6** / **Gemini 4 Neon** for top editorial depth.
- **Heavy catch-ups (15+ emails):** Two-stage pairs performed best in our December 2026 tests: **Gemini Helium → GPT 6.2 Sol** for speed, low cost, and publisher-safe paraphrasing, or **Claude Sonnet 5.6 → Claude Opus 5.6** for the highest editorial scores.

## Google Antigravity

1. Install the plugin (syncs automatically to the desktop app under **Plugins > Installed**):

   ```bash
   agy plugin install https://github.com/naheed/broadsheet
   ```

2. Optional: To include newsletters from your inbox, [connect Gmail](#connect-gmail) in the desktop app (**read-only** access is enough).
3. Run guided setup to build your first personalized issue:

   > Set up Broadsheet with my Gmail.

   The issue opens in the artifact pane and follows your light or dark theme.

4. Optional: Schedule a daily morning issue in the desktop app with `/automation`:

   ```text
   /automation every morning at 7am, use Broadsheet to catch me up on my Gmail newsletters from my saved profile, keep Gmail read-only, check Story Arc continuity, pre-run Go Deeper on the top 2 stories, and save my morning issue as an artifact
   ```

   Approve the one-time test run so Antigravity records read-only Gmail and local Python permissions, then toggle the automation on in the **Automations** tab.

In the Antigravity command line, the first feed request can fail with `Could not resolve hostname`, because commands run in a sandbox without internet access. If Antigravity asks to run the command outside the sandbox, allow it. When the issue is ready, reply "Open the issue in my browser."

## Claude Code

1. Add the marketplace and install the plugin:

   ```bash
   claude plugin marketplace add naheed/broadsheet
   claude plugin install broadsheet@naheed-broadsheet
   ```

2. Optional: In the plugin's settings, choose a default depth level, a reader lens, and a masthead title.
3. Ask Claude to catch you up, or to build an issue from a feed.

Claude saves the issue as an HTML file and offers to open it in your browser.

## Claude Desktop

1. Clone the repository:

   ```bash
   git clone https://github.com/naheed/broadsheet.git
   ```

2. Copy the contents of [`claude-desktop.json`](mcp-configs/claude-desktop.json) into your `claude_desktop_config.json` file.
3. Replace `/ABSOLUTE/PATH/TO/` with the path to your clone.
4. Restart Claude Desktop.

## Claude.ai and Cowork

Install **Broadsheet** from the Claude directory, or add the hosted MCP server as a connector:

```text
https://broadsheet-mcp.cloud.run/mcp
```

Skills on Claude.ai and Cowork run in a temporary cloud sandbox, which has two limits:

- Your profile and reading history might not be there the next time you visit.
- The sandbox might block RSS feeds. If it does, use the hosted MCP server, Gmail, or pasted text.

## OpenAI Codex

1. Add the marketplace:

   ```bash
   codex plugin marketplace add naheed/broadsheet
   ```

2. In the plugin directory, turn on **Broadsheet**.

To use the local MCP server instead, add the contents of [`codex.toml`](mcp-configs/codex.toml) to `~/.codex/config.toml`, and set the path to your clone.

## OpenAI Agents SDK

Start from the example in [`openai-agents-sdk.py`](mcp-configs/openai-agents-sdk.py). It connects an agent to the local server with `MCPServerStdio`. Before you run it, set `BROADSHEET_MCP` to the path of `mcp_server.py` in your clone.

## ChatGPT on the web

1. Add the hosted MCP server as a connector. It doesn't need authentication.

   ```text
   https://broadsheet-mcp.cloud.run/mcp
   ```

2. Ask ChatGPT to build an issue from pasted notes, public RSS feeds, or your connected Gmail app.

The issue opens as a magazine inside the chat. You can switch depth levels, turn on Focus Mode, and open the original sources there.

## Cursor and Windsurf

1. Clone the repository.
2. Copy the contents of [`cursor.json`](mcp-configs/cursor.json) into your MCP settings.
3. Replace `/ABSOLUTE/PATH/TO/` with the path to your clone.

## Terminal

You can build an issue from a feed or a Markdown file without an AI assistant:

```bash
git clone https://github.com/naheed/broadsheet.git
cd broadsheet
python3 skills/broadsheet/scripts/cli.py build \
  --from markdown examples/sample-digest.md \
  --theme editorial --target browser --offline -o broadsheet.html
```

Open `broadsheet.html` in your browser. The `--offline` flag builds a file that loads nothing from the internet. Without it, the page loads fonts from Google Fonts and a style script from `gstatic.com`.

## Next steps

- [Personalize your issues](../skills/broadsheet/references/personalization.md) with a title, a reader lens, and default sources.
- [Read the privacy policy](../PRIVACY.md) to see what each option stores and sends.
- [Deploy your own MCP server](DEPLOYMENT.md) on Google Cloud Run.
