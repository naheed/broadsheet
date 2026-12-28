# Set up Broadsheet in Claude Code

You need Python 3.10 or later.

## Install Broadsheet

```bash
claude plugin marketplace add naheed/broadsheet
claude plugin install broadsheet@naheed-broadsheet
```

Then start a new session. In the plugin's settings, you can choose a reading mode, a reader lens, and a title.

## Connect Gmail

Connect **Gmail** in [Connectors](https://claude.ai/customize/connectors), and sign in to Claude Code with the same account. To check, type `/mcp`.

## Make your first issue

> Set up Broadsheet with my Gmail.

Without Gmail, use feeds:

> Build a Broadsheet issue from these RSS feeds: ...

Claude saves the issue as an HTML file, and offers to open it in your browser.

Next time, ask "Catch me up in Broadsheet."

## Get an issue every morning

Run this command from a `cron` or `launchd` job:

```bash
claude -p "Catch me up on my Gmail newsletters with Broadsheet since my last visit, and keep Gmail read-only."
```
