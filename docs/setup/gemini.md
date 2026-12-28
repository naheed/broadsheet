# Set up Broadsheet in Gemini

Do this once, on the web. Broadsheet then also works in the Gemini mobile app.

[Google requires](https://support.google.com/gemini/answer/17209137) a personal Google Account, an age of 18 or over, a location in the US, Gemini in English, and history turned on.

## Connect Broadsheet

1. In [Gemini](https://gemini.google.com), open **Settings > Connected Apps**. If you don't see it, open **Personal Intelligence** first.
2. Under **Custom apps**, add a custom app with this address:

   ```text
   https://broadsheet-mcp.cloud.run/mcp/v2
   ```

3. Select **Next**, and accept the warning.
4. Select **Continue with Google**, and sign in. Broadsheet uses this only to identify you.

## Connect Gmail

In **Settings > Connected Apps**, turn on **Google Workspace**.

## Make your first issue

Type **@**, pick **Broadsheet**, and send:

> Set up Broadsheet with my Gmail.

If Gemini doesn't check your inbox, add **@Gmail** to the message. Without Gmail, try a sample:

> Give me a Broadsheet demo.

When Gemini asks to use Broadsheet, approve it. The issue opens in the chat. If you see only text, reply "Show it in Broadsheet."

Next time, ask "Catch me up in Broadsheet."
