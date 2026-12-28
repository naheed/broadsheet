# Submit Broadsheet

Each platform has its own page, with the steps and the text to paste.

| Platform | Status | Next step |
| --- | --- | --- |
| [Claude](submit/claude-directory.md) | Live, on the older `/mcp` server | Move the connector to `/mcp/v2` |
| [ChatGPT](submit/chatgpt.md) | Not submitted | Record the demo video |
| [Gemini](submit/gemini-app.md) | Not submitted | Apply for console access |
| [Antigravity](submit/antigravity.md) | Submitted and validated | None |

## Before you submit

1. Run the tests:

   ```bash
   python3 -m unittest discover -s tests -v
   ```

2. Check that `version` matches in `plugin.json`, `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, and `claude-directory-plugin/.claude-plugin/plugin.json`.
3. Check that the hosted server shows the same version and `"v2_enabled": true`:

   ```bash
   curl -sS https://broadsheet-mcp.cloud.run/health
   ```
