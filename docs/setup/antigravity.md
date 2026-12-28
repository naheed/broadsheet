# Set up Broadsheet in Google Antigravity

## Connect Broadsheet

1. In the desktop app, open **Plugins > Installed**. Select **+** (Add MCP Server), then **+ Custom**.
2. Enter this address as the **Server URL**, and select **Continue**:

   ```text
   https://broadsheet-mcp.cloud.run/mcp/v2
   ```

3. Name it **broadsheet**, and select **Add**.
4. Select **Authenticate**, then **Continue with Google**, and sign in. Broadsheet uses this only to identify you.
5. Copy the code that your browser shows, paste it into Antigravity, and select **Submit**.

## Connect Gmail

Open **Plugins > Marketplace**, and add **Gmail**. Then open it under **Installed**, and connect your account with read-only access.

## Make your first issue

> Set up Broadsheet with my Gmail.

Without Gmail, try a sample:

> Give me a Broadsheet demo.

The issue opens in the chat. If you see only text, reply "Show it in Broadsheet."

Next time, ask "Catch me up in Broadsheet."

## Get an issue every morning

1. In the desktop app, send:

   ```text
   /automation every morning at 7am, catch me up on my Gmail newsletters in Broadsheet, and keep Gmail read-only
   ```

2. Approve the test run, so that Antigravity saves the permissions.
3. Turn on the schedule in the **Automations** tab.
