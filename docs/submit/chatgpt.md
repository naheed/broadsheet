# Submit to ChatGPT

You upload one ZIP file to the OpenAI plugins dashboard. Include the server the first time, because you can't add it to a skills-only submission later.

You need a verified developer identity, and a test account that signs in without two-factor authentication. To fill the account with sample data, run [`tools/seed_reviewer.py`](../../tools/seed_reviewer.py).

## Record the demo video

Record 60 seconds in ChatGPT, and upload it where reviewers can watch without signing in.

| Time | Show |
| --- | --- |
| 0:00–0:15 | Sign in with Google, then ask to catch up |
| 0:15–0:35 | Read the issue, open **Keep reading**, and save a story |
| 0:35–0:50 | Switch to In-Depth, then find the saved story in a new chat |
| 0:50–1:00 | Show the privacy policy, and ask to export or delete your data |

## Submit

1. Build the ZIP file:

   ```bash
   python3 tools/build_openai_zip.py \
     --mcp-url https://broadsheet-mcp.cloud.run/mcp/v2 \
     --demo-url https://YOUR-DEMO-VIDEO-URL
   ```

2. Run the eight test prompts in [`build_openai_zip.py`](../../tools/build_openai_zip.py), each in a new chat. The ZIP file includes them.
3. Upload the ZIP file from `dist/`, and fix any errors.
4. Connect the server, and [verify the domain](../DEPLOYMENT.md#openai).
5. Run the tool scan. It should find 17 tools.
6. Add the test account, accept the policy statements, and select **Submit for review**.
7. After approval, publish the plugin.
