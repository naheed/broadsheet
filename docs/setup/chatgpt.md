# Set up Broadsheet in ChatGPT

Do this once, on the web.

## Connect Broadsheet

1. In [ChatGPT](https://chatgpt.com), open **Settings > Security and login**, and turn on **Developer mode**.
2. Open [Plugins](https://chatgpt.com/plugins), select **+**, then **Add custom MCP server**. Some accounts call it **Create MCP App**.
3. Name it **Broadsheet**, choose **OAuth**, and enter this server URL:

   ```text
   https://broadsheet-mcp.cloud.run/mcp/v2
   ```

4. Accept the warning, create the plugin, and install it.
5. Select **Continue with Google**, and sign in. Broadsheet uses this only to identify you.

## Connect Gmail

Open [Plugins](https://chatgpt.com/plugins), search for **Gmail**, and add it.

## Make your first issue

Type **@**, pick **Broadsheet**, and send:

> Set up Broadsheet with my Gmail.

Without Gmail, try a sample:

> Give me a Broadsheet demo.

The issue opens in the chat. If you see only text, reply "Show it in Broadsheet."

Next time, ask "Catch me up in Broadsheet."
