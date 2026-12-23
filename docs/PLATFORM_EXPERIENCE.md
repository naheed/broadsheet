# Broadsheet Platform Onboarding & Experience Guide

Broadsheet shares **one zero-dependency Python core** across Google Antigravity, Anthropic Claude, OpenAI Codex/ChatGPT, Cursor, and standalone terminals. Use this guide to pick the best mode for your workflow and get running in under a minute.

---

## Which Mode Should You Pick?

| Mode | Best For | Privacy &amp; Features |
| --- | --- | --- |
| **1. Local Plugin / CLI** *(Recommended)* | Daily Gmail newsletters, reading memory, Story Arcs, offline reading (`Antigravity`, `Claude Code`, `Codex CLI`, `Terminal`) | Runs 100% locally. Persists `~/.config/broadsheet/profile.json` and `memory.json`, integrates with your host's Gmail connector, works offline (`--offline`), zero external servers. |
| **2. Local `stdio` MCP Server** | Desktop &amp; IDE MCP hosts (`Claude Desktop`, `Cursor`, `OpenAI Agents SDK`) | Runs `mcp_server.py` locally over `stdin`/`stdout` with typed tool schemas plus local profile and reading-memory support. |
| **3. Hosted Remote MCP** | Web-only chat clients with zero local setup (`ChatGPT Web`, remote `Claude.ai` connectors) | Connects over HTTPS to **`https://broadsheet-mcp.cloud.run/mcp`**. 100% stateless (zero post-request retention) and renders an interactive 3-mode magazine right inside chat via MCP Apps. |

---

## Side-by-Side Platform Comparison

| Ecosystem &amp; Product | Install / Connect | Runtime Mode | Where You Read | Gmail Integration |
| --- | --- | --- | --- | --- |
| **Google Antigravity** | `agy plugin install https://github.com/naheed/broadsheet` | Local Agent Skill + CLI (`--target antigravity`) | Native **Artifact Pane** (zero external fonts, native Light/Dark tokens) | Antigravity `gmail` plugin |
| **Claude Code / CLI** | `claude plugin marketplace add naheed/broadsheet` → `claude plugin install broadsheet@naheed-broadsheet` | Local Agent Skill + CLI (`--target browser`) + native `userConfig` | Local browser (`open` / `xdg-open` HTML) | Claude Gmail MCP connector |
| **Claude Desktop** | Copy [`docs/mcp-configs/claude-desktop.json`](mcp-configs/claude-desktop.json) into `claude_desktop_config.json` | Local `stdio` MCP (`scripts/mcp_server.py`) | Local browser HTML or preview | Claude Desktop Gmail connector |
| **Claude.ai / Cowork** | Install from Anthropic Directory *(or connect remote MCP)* | Host-sandbox Skill (`SKILL.md`) or remote MCP | Downloadable HTML, Markdown, or MCP Apps preview | Claude.ai Gmail connector |
| **OpenAI Codex CLI / Desktop** | `codex plugin marketplace add naheed/broadsheet` *(or [`docs/mcp-configs/codex.toml`](mcp-configs/codex.toml))* | Local Agent Skill + CLI (`--target browser`) or `stdio` MCP | Local browser HTML | Codex / ChatGPT Gmail app |
| **OpenAI Agents SDK** | Wire `MCPServerStdio` via [`docs/mcp-configs/openai-agents-sdk.py`](mcp-configs/openai-agents-sdk.py) | Local `stdio` MCP (typed JSON schemas) | Programmatic HTML / Issue Bundle JSON | Host-supplied Gmail tool |
| **ChatGPT Web** | Connect **`https://broadsheet-mcp.cloud.run/mcp`** *(or install from OpenAI Directory once listed)* | **Stateless Remote HTTP MCP** + **MCP Apps UI** (`ui://broadsheet/magazine`) | Interactive 3-mode magazine inside the ChatGPT thread | ChatGPT connected Gmail app |
| **Cursor / Windsurf / Terminal** | [`docs/mcp-configs/cursor.json`](mcp-configs/cursor.json) or `cli.py build` | Local `stdio` MCP or standalone CLI (`--target browser [--offline]`) | Local browser HTML | Optional (RSS &amp; Markdown work directly) |

---

## Step-by-Step Setup by Ecosystem

### 1. Google Antigravity
1. **Install:**
   ```bash
   agy plugin install https://github.com/naheed/broadsheet
   ```
2. **Optional Gmail:** Connect the **Gmail** plugin on Antigravity's Plugins page if you want inbox aggregation.
3. **First prompt:**
   > *"Catch me up on what changed in my unread newsletters since my last Broadsheet check-in."*
4. **Experience:** Broadsheet renders with `--target antigravity` (strictly CSP-pure, zero external font calls, native Light/Dark semantic tokens) directly into the Artifact Pane.
5. **Personalize anytime:** Ask your agent to set your masthead title, default mode, reader lens, Gmail query, or RSS feeds—saved locally to `~/.config/broadsheet/profile.json`.

### 2. Anthropic (Claude Code, Claude Desktop &amp; Claude.ai / Cowork)
- **Claude Code / CLI:**
  ```bash
  claude plugin marketplace add naheed/broadsheet
  claude plugin install broadsheet@naheed-broadsheet
  ```
  Configure your preferred reading mode, reader lens, and publication title via Claude's native plugin settings (`userConfig`) or ask Claude to save a local profile. Rendered issues open cleanly in your default browser (`--target browser`; pass `--offline` for zero external font links).
- **Claude Desktop (Local `stdio` MCP):**
  1. Clone the repo locally: `git clone https://github.com/naheed/broadsheet.git`
  2. Copy [`docs/mcp-configs/claude-desktop.json`](mcp-configs/claude-desktop.json) into your `claude_desktop_config.json`, update the path to `scripts/mcp_server.py`, and restart Claude Desktop.
- **Claude.ai / Cowork:**
  - Runs Broadsheet inside Anthropic's cloud sandbox (where `~/.config/broadsheet/profile.json` and `memory.json` are ephemeral and outbound RSS fetches may be restricted by sandbox policy; Gmail via Claude's Gmail connector and pasted digests work directly).
  - Alternatively, connect the hosted stateless remote MCP at `https://broadsheet-mcp.cloud.run/mcp` for live SSRF-hardened RSS fetching and instant rendering.

### 3. OpenAI (Codex CLI, Agents SDK &amp; ChatGPT Web)
- **Codex CLI / Desktop:**
  ```bash
  codex plugin marketplace add naheed/broadsheet
  ```
  Enable **Broadsheet** in the Plugins Directory, or register the local `stdio` MCP server using [`docs/mcp-configs/codex.toml`](mcp-configs/codex.toml).
- **OpenAI Agents SDK:**
  Follow [`docs/mcp-configs/openai-agents-sdk.py`](mcp-configs/openai-agents-sdk.py) to attach `scripts/mcp_server.py` over `MCPServerStdio` with typed inputs/outputs.
- **ChatGPT Web (Remote MCP + Interactive Magazine Widget):**
  1. Connect the live stateless Streamable HTTP endpoint: **`https://broadsheet-mcp.cloud.run/mcp`** (no authentication required; zero post-request data retention).
  2. Ask ChatGPT to synthesize your newsletters, pasted notes, or public RSS feeds with `broadsheet_build`.
  3. Read the **interactive 3-mode magazine widget** (`ui://broadsheet/magazine`) right inside your ChatGPT conversation—switch modes (`brief`, `editorial`, `technical`), toggle Focus Mode, or inspect primary sources with one click.

### 4. Cursor, Windsurf &amp; Standalone Terminal
- **Cursor / Windsurf:** Copy [`docs/mcp-configs/cursor.json`](mcp-configs/cursor.json) into your MCP settings.
- **Standalone Terminal (Zero AI Required for RSS / Markdown):**
  ```bash
  git clone https://github.com/naheed/broadsheet.git
  python3 broadsheet/skills/broadsheet/scripts/cli.py build \
    --from markdown broadsheet/examples/sample-digest.md \
    --theme editorial --target browser --offline -o ./broadsheet.html
  ```

---

## Next Steps

- **Customize your edition:** See [`skills/broadsheet/references/personalization.md`](../skills/broadsheet/references/personalization.md) for all profile fields (`theme`, `reader_lens`, `priority_sources`, `rss_feeds`, `gmail_query`, `digested_label`).
- **Privacy &amp; Security details:** See [`PRIVACY.md`](../PRIVACY.md) and [`docs/SECURITY.md`](SECURITY.md).
- **Self-hosting or marketplace publishing:** See [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) and [`docs/MARKETPLACE_SUBMISSION.md`](MARKETPLACE_SUBMISSION.md).
