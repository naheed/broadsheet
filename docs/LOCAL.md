# Run Broadsheet locally

This page is for developers. To use Broadsheet, [connect your app to the hosted server](PLATFORM_EXPERIENCE.md).

You need Git and Python 3.10 or later. Your history stays in `~/.config/broadsheet/`, separate from your Broadsheet account.

## In a terminal

```bash
git clone https://github.com/naheed/broadsheet.git
cd broadsheet
python3 skills/broadsheet/scripts/cli.py build \
  --from markdown examples/sample-digest.md \
  --theme editorial --target browser --offline -o broadsheet.html
```

Open `broadsheet.html` in your browser. To use a feed, replace the `--from` line with `--from rss` and the feed's address.

With `--offline`, the page loads nothing from the internet. For the other commands, see the [contributor guide](../CONTRIBUTING.md#cli-commands).

## As a plugin

If your app is connected to the hosted server, disconnect it first, so that your assistant doesn't see two copies of Broadsheet.

| App | Commands |
| --- | --- |
| Google Antigravity | `agy plugin install https://github.com/naheed/broadsheet` |
| Claude Code | `claude plugin marketplace add naheed/broadsheet`<br>`claude plugin install broadsheet@naheed-broadsheet` |
| OpenAI Codex | `codex plugin marketplace add naheed/broadsheet`<br>`codex plugin add broadsheet@naheed-broadsheet` |

## As an MCP server

Copy the example for your app, and replace `/ABSOLUTE/PATH/TO/` with the path to your clone.

| App | Example |
| --- | --- |
| Claude Desktop | [`claude-desktop.json`](mcp-configs/claude-desktop.json) |
| Cursor | [`cursor.json`](mcp-configs/cursor.json) |
| OpenAI Codex | [`codex.toml`](mcp-configs/codex.toml) |
| OpenAI Agents SDK | [`openai-agents-sdk.py`](mcp-configs/openai-agents-sdk.py) |
