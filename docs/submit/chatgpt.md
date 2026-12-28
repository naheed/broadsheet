# Submit to ChatGPT

You upload one ZIP file to the [OpenAI plugins dashboard](https://platform.openai.com/plugins). It holds the listing, the server address, a skill, and the test cases. Include the server the first time, because you can't add it to a skills-only plugin later.

## Prepare

1. Verify your identity in the OpenAI dashboard. The name must match `developerName` in [`plugin.json`](../../.codex-plugin/plugin.json).
2. Create a Google account for the reviewers, with two-factor authentication off. Connect it to Broadsheet once, then fill it with sample data:

   ```bash
   python3 tools/seed_reviewer.py --uid FIREBASE_USER_ID --project YOUR_PROJECT --database broadsheet-db
   ```

3. Sign in to that account from a private window on another network. If Google asks for a code, reviewers can't get in.
4. With that account, run the eight test prompts in [`build_openai_zip.py`](../../tools/build_openai_zip.py), each in a new chat. Then fill the account with sample data again.

## Record the demo video

Record 60 seconds in ChatGPT, and upload it where reviewers can watch without signing in.

| Time | Show |
| --- | --- |
| 0:00–0:10 | Sign in with Google |
| 0:10–0:25 | Paste the notes from the first test prompt, and open the issue |
| 0:25–0:40 | Open **Keep reading**, then ask to save the story |
| 0:40–0:50 | In a new chat, ask to catch up |
| 0:50–1:00 | Find a saved story |

## Submit

1. Build the ZIP file:

   ```bash
   python3 tools/build_openai_zip.py \
     --mcp-url https://broadsheet-mcp.cloud.run/mcp/v2 \
     --demo-url https://YOUR-DEMO-VIDEO-URL
   ```

2. Select **Upload new or existing plugin**, choose your developer identity, and upload the ZIP file from `dist/`. Fix any findings, and upload it again.
3. Under **MCPs**, select **Connect**. [Add the domain token](../DEPLOYMENT.md#openai) to the server, then sign in with the review account.
4. Wait for the tool scan. It should find 17 tools.
5. Under **Review information**, enter the review account and how to sign in. Never put them in the ZIP file.
6. Select **Submit for review**, and accept the policy statements.
7. After approval, select **Publish plugin**.
