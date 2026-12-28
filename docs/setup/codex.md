# Set up Broadsheet in OpenAI Codex

You need Python 3.10 or later.

## Install Broadsheet

```bash
codex plugin marketplace add naheed/broadsheet
codex plugin add broadsheet@naheed-broadsheet
```

Then start a new session.

## Connect Gmail

Type `/plugins`, find **Gmail**, and install it. Then start a new session.

## Make your first issue

> Set up Broadsheet with my Gmail.

Without Gmail, use feeds:

> Build a Broadsheet issue from these RSS feeds: ...

Codex saves the issue as an HTML file that you open in your browser.

Next time, ask "Catch me up in Broadsheet."

## Get an issue every morning

Run this command from a `cron` or `launchd` job:

```bash
codex exec "Catch me up on my Gmail newsletters with Broadsheet since my last visit, and keep Gmail read-only."
```

## Use the MCP server instead of the plugin

1. Clone the repository:

   ```bash
   git clone https://github.com/naheed/broadsheet.git
   ```

2. Add the contents of [`codex.toml`](../mcp-configs/codex.toml) to `~/.codex/config.toml`.
3. Replace `/ABSOLUTE/PATH/TO/` with the path to your clone.
