# Broadsheet Cross-Platform Product Experience Guide

Broadsheet shares **one zero-dependency Python core** across Google Antigravity, Anthropic Claude, OpenAI Codex/ChatGPT, Cursor, and standalone terminals. Here is how installation, execution, and reading work on each platform.

---

## Side-by-Side Comparison

| Ecosystem & Product | Install Method | Runtime Mode | Where You Read | Gmail Integration |
| --- | --- | --- | --- | --- |
| **Google Antigravity** | `agy plugin install https://github.com/naheed/broadsheet` | Agent Skill + CLI (`--target antigravity`) | Native **Artifact Pane** (zero external fonts, native Light/Dark tokens) | Antigravity `gmail` plugin |
| **Claude Code / CLI** | `claude plugin marketplace add naheed/broadsheet` → `claude plugin install broadsheet@naheed-broadsheet` | Agent Skill + CLI (`--target browser`) or stdio MCP | Local browser (`open` / `xdg-open` HTML) | Claude Gmail MCP connector |
| **Claude Desktop** | Add `docs/mcp-configs/claude-desktop.json` to `claude_desktop_config.json` | **Local stdio MCP server** (`scripts/mcp_server.py`) | Local browser HTML or preview | Claude Desktop Gmail connector |
| **Claude.ai / Cowork** | Install from Anthropic Directory (`claude.ai/directory/manage`) | Agent Skill (`SKILL.md`) | Downloadable standalone HTML or 3-act Markdown | Claude.ai Gmail connector |
| **OpenAI Codex CLI / Desktop** | `codex plugin marketplace add naheed/broadsheet` (or `docs/mcp-configs/codex.toml`) | Agent Skill + CLI (`--target browser`) or stdio MCP | Local browser HTML | Codex / ChatGPT Gmail app |
| **OpenAI Agents SDK** | Wire `MCPServerStdio` to `scripts/mcp_server.py` (`docs/mcp-configs/openai-agents-sdk.py`) | **Local stdio MCP server** (typed JSON schemas) | Programmatic HTML / Issue Bundle JSON | Host-supplied Gmail tool |
| **ChatGPT Web *(Deploy-Ready)*** | Deploy `Dockerfile` (`docs/DEPLOYMENT.md`) behind a custom HTTPS domain, then package with `--mcp-url` | **Remote Streamable HTTP MCP** (session-isolated) + **MCP Apps UI** (`ui://broadsheet/magazine`) | Interactive 5-theme magazine inside ChatGPT's iframe | ChatGPT connected Gmail app |
| **Cursor / Windsurf / Terminal** | `docs/mcp-configs/cursor.json` or `cli.py build` | Local stdio MCP or standalone CLI (`--target browser [--offline]`) | Local browser HTML or MCP Apps iframe | Optional (RSS & Markdown work directly) |

---

## Quick Start per Platform

### Google Antigravity
- Install: `agy plugin install https://github.com/naheed/broadsheet`
- Prompt: *"Build my morning Broadsheet from unread Gmail newsletters"* or *"Build a Broadsheet issue from these RSS feeds in `dev-digest`."*
- Output renders with `--target antigravity` (strictly CSP-pure, zero external font requests) directly in the Artifact Pane.

### Anthropic (Claude Code, Claude Desktop & Claude.ai)
- **Claude Code:**
  ```bash
  claude plugin marketplace add naheed/broadsheet
  claude plugin install broadsheet@naheed-broadsheet
  ```
- **Claude Desktop (stdio MCP):** Copy [`docs/mcp-configs/claude-desktop.json`](mcp-configs/claude-desktop.json) into your Claude Desktop config and restart.
- **Claude.ai / Cowork:** Submit via `https://claude.ai/directory/manage` using [`docs/MARKETPLACE_SUBMISSION.md`](MARKETPLACE_SUBMISSION.md).

### OpenAI (Codex, Agents SDK & ChatGPT Web)
- **Codex CLI / Desktop:**
  ```bash
  codex plugin marketplace add naheed/broadsheet
  ```
  Or register the local MCP server via [`docs/mcp-configs/codex.toml`](mcp-configs/codex.toml).
- **OpenAI Agents SDK:** See [`docs/mcp-configs/openai-agents-sdk.py`](mcp-configs/openai-agents-sdk.py).
- **ChatGPT Web Directory:** Run `python3 tools/build_openai_zip.py` to build the submission ZIP, and optionally deploy `python3 skills/broadsheet/scripts/mcp_server.py --transport http --host 0.0.0.0 --port 8080` behind HTTPS when targeting public web distribution.
