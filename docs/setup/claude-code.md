# Set up Broadsheet in Claude Code

## Connect Broadsheet

1. In your terminal, run:

   ```bash
   claude mcp add --transport http --scope user broadsheet https://broadsheet-mcp.cloud.run/mcp/v2
   claude mcp login broadsheet
   ```

2. In the browser window that opens, select **Continue with Google**, and sign in. Broadsheet uses this only to identify you.
3. Start a new session.

If you already use Broadsheet in Claude and sign in to Claude Code with the same account, it's already connected. To check, type `/mcp`.

## Connect Gmail

Connect **Gmail** in [Connectors](https://claude.ai/customize/connectors), and sign in to Claude Code with the same account. To check, type `/mcp`.

## Make your first issue

> Set up Broadsheet with my Gmail.

Without Gmail, try a sample:

> Give me a Broadsheet demo.

The issue appears as text. To save a story, reply "Save the second story."

Next time, ask "Catch me up in Broadsheet."
