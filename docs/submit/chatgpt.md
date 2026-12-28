# Submit to ChatGPT

You upload one ZIP file to the [OpenAI plugins dashboard](https://platform.openai.com/plugins). It holds the listing, the server address, a skill, and the test cases. Include the server the first time, because you can't add it to a skills-only plugin later.

Follow the steps in order. The ZIP file and the video must match the live server.

## 1. Set up the accounts

1. Verify the business that publishes Broadsheet in the OpenAI dashboard. The name must match `developerName` in [`plugin.json`](../../.codex-plugin/plugin.json).
2. Create a Google account for the reviewers, with two-factor authentication off. Connect it to Broadsheet once.
3. Sign in to that account from a private window on another network. If Google asks for a code, reviewers can't get in.

## 2. Test

1. Fill the review account with sample data:

   ```bash
   python3 tools/seed_reviewer.py --uid FIREBASE_USER_ID --project YOUR_PROJECT --database broadsheet-db
   ```

2. Run the eight test prompts in [`build_openai_zip.py`](../../tools/build_openai_zip.py), each in a new chat. They use the [sample feeds](https://naheed.github.io/broadsheet/samples/), so the answers don't change.
3. Fill the account with sample data again. To repeat only the catch-up test, send "Reset my Broadsheet reading history" first.

## 3. Freeze the server

1. Merge every fix that the tests led to, and wait for the deploy to finish.
2. Add a file named `.github/deploy-freeze` to `main`, with the reason on its first line. While it is there, merges don't deploy.
3. Check that the last deploy passed, and that `https://broadsheet-mcp.cloud.run/health` returns `"status": "ok"`.

## 4. Upload and scan

1. Build the ZIP file without the video:

   ```bash
   python3 tools/build_openai_zip.py \
     --mcp-url https://broadsheet-mcp.cloud.run/mcp/v2 --allow-missing-demo
   ```

2. Select **Upload new or existing plugin**, choose your developer identity, and upload the ZIP file from `dist/`.
3. Under **MCPs**, select **Connect**. [Add the domain token](../DEPLOYMENT.md#openai) to the server, select **Verify Domain**, then sign in with the review account.
4. Wait for the tool scan. It should find 17 tools. Fix any findings.

## 5. Record the demo video

Record 60 seconds in ChatGPT, and upload it where reviewers can watch without signing in.

| Time | Show |
| --- | --- |
| 0:00–0:10 | Sign in with Google |
| 0:10–0:30 | Build an issue from the two sample feeds |
| 0:30–0:40 | Open **Keep reading**, then ask to save the story |
| 0:40–0:50 | In a new chat, ask to catch up from the saved feeds |
| 0:50–1:00 | Find a saved story |

## 6. Submit

1. Build the ZIP file again with `--demo-url https://YOUR-DEMO-VIDEO-URL` in place of `--allow-missing-demo`, and upload it.
2. Under **Review information**, enter the review account and how to sign in. Never put them in the ZIP file.
3. Select **Submit for review**, and accept the policy statements.
4. After approval, select **Publish plugin**, then delete `.github/deploy-freeze`.
