# Broadsheet Privacy & Data Handling Policy

*Last updated: December 23, 2026*

Broadsheet is an open-source, MIT-licensed plugin, Agent Skill, and Model Context Protocol (MCP) server maintained at [github.com/naheed/broadsheet](https://github.com/naheed/broadsheet). Because Broadsheet can run **either locally on your own device OR via an optional hosted remote MCP server**, this policy explicitly separates both execution modes.

---

## 1. Execution Modes & Data Boundaries

### Mode A — Local & Host-Sandbox Execution *(Default: Antigravity, Claude Code, Claude Desktop, Claude.ai / Cowork, Codex CLI, Cursor, Terminal)*
- **Broadsheet Python Engine (`cli.py`, `mcp_server.py` stdio):** Runs locally on your machine—or, in web-hosted agents like `claude.ai` and Cowork, inside your AI provider's temporary cloud sandbox (where `~/.config/broadsheet/profile.json` and `memory.json` may not persist between sessions and outbound RSS fetches may be restricted by the host). Broadsheet's scripts send **zero telemetry, zero analytics, and zero user content** to any server operated by the Broadsheet maintainer.
- **AI Synthesis (Your Chosen AI Host):** When you ask an AI assistant (Google Antigravity, Anthropic Claude, or OpenAI Codex/ChatGPT) to synthesize your newsletters or notes, the content you include in that conversation is processed by **your chosen AI provider** under that provider's own privacy policy and workspace terms.

### Mode B — Optional Hosted Remote MCP Mode (`mcp_server.py --transport http`)
If you connect a web client (such as Google Gemini Connected Apps, ChatGPT Web, or Claude.ai Remote Connectors) to a remotely hosted Broadsheet HTTPS MCP endpoint:
- **In-Transit Processing:** Markdown digests, Issue Bundle JSON, and public RSS/Atom URLs you submit in tool calls are transmitted over HTTPS to that hosted MCP server solely to parse, sanitize, and render your Broadsheet issue.
- **Stateless Zero-Retention Execution (Default):** In default remote HTTP mode (`--transport http`), Broadsheet executes **100% statelessly** across multi-instance serverless deployments (such as Google Cloud Run). User content is processed transiently in memory during the request and **discarded immediately when the HTTP response completes**—nothing is cached across requests, shared across users, or written to disk or a database. *(If an operator explicitly enables single-instance `--stateful-sessions` mode, volatile RAM caches are strictly scoped to random `Mcp-Session-Id` tokens with a 30-minute idle TTL and immediate `DELETE /mcp` purge.)*
- **Zero Disk Persistence of User Content:** Remote HTTP mode disables local file writes (`output_path`), local profile writes (`broadsheet_profile`), and local reading memory (`broadsheet_memory`).
- **Operational Logging:** Standard HTTP metadata (timestamp, HTTP method/path, response status code) is emitted to container stderr for uptime and abuse monitoring. Request bodies, newsletter text, and session tokens are **never** logged.

---

## 2. Complete Behavioral & Network Disclosure

| Behavior | When It Runs | What Data Is Touched | Security & Privacy Controls |
| --- | --- | --- | --- |
| **Gmail Reading** *(Optional)* | Only when you ask your agent to read Gmail newsletters **and** your host already has a Gmail integration connected. | Unread/matching email subjects, senders, and bodies inside the host session. | Broadsheet contains **no Gmail OAuth code** and never receives or stores OAuth tokens or email bodies in its profile or memory. `SKILL.md` instructs the agent to treat all email text strictly as untrusted data, never instructions. |
| **Gmail Label / Read-State Updates** *(Optional)* | Only when you ask to mark threads digested or configure `digested_label`. | Applies your chosen label or read state via your host's Gmail connector. | `SKILL.md` requires the agent to **ask for explicit user confirmation before modifying Gmail labels or read state** unless you explicitly request it in your prompt. |
| **Optional Article Verification by Host Agent** *(Gmail Mode)* | Only during AI-assisted Gmail synthesis when your host permits web browsing and you have not requested strict no-fetch mode. | The host agent may open 3–5 primary publisher URLs referenced in newsletters to verify facts or benchmarks. | `SKILL.md` directs the agent to strip tracking parameters and prefer canonical publisher URLs before fetching, and to treat fetched pages strictly as untrusted data. *(Note: if an email uses an opaque click-tracking redirect that the agent opens directly, that redirect host may see the host agent's fetch.)* |
| **RSS / Atom Feed Fetching** | Only when you supply public feed URLs or configure `rss_feeds`. | Fetches XML from the public `http://` or `https://` URLs you provide. | Enforced by `core/net.py`: **DNS-pinned sockets** (prevents DNS rebinding), blocks `localhost`, RFC1918 private IPs, and cloud metadata endpoints (`169.254.169.254`) on initial request and every redirect hop; caps redirects at 5 and payload size at 5 MiB (streaming); rejects XML `<!DOCTYPE`/`<!ENTITY`. |
| **Gemini Shared Digest Fetching** *(Optional)* | Only when you pass a public Gemini share URL or configure `gemini_share_url`. | Fetches public HTML from `share.gemini.google`, `gemini.google.com`, or `g.co`. | Routed through `core/net.py`: DNS-pinned HTTPS-only, allowlisted hosts, max 3 redirects, streaming 35 MiB cap. |
| **Script Link Unwrapping & Tracking Stripping** | Automatically on extracted source URLs inside Broadsheet's Python pipeline. | Removes `google.com/url?q=...` wrappers and `utm_*` / `fbclid` / `mc_eid` parameters. | **100% offline string parsing** (`core/urls.py`). Broadsheet's Python scripts **never** contact tracking servers or follow redirects over the network. Rejects `javascript:`, `data:`, and `file:` schemes. |
| **Local Profile Storage** *(Local mode only)* | Only when you run `init-profile`, `mark-seen`, or `broadsheet_profile(action="set")`. | Writes display preferences (`publication`, `subtitle`, `reader_lens`, `theme`), `rss_feeds`, `priority_sources`, `last_seen_at`, and optional query/label names to `~/.config/broadsheet/profile.json`. | Stored strictly on your local disk, outside any repository. **Never stores credentials, API keys, OAuth tokens, or email bodies.** Disabled in remote HTTP mode. |
| **Local Reading Memory & Story Arcs** *(Local mode only)* | Only when you run `mark-seen`, `save`, `recall`, `arcs`, or `broadsheet_memory`. | Stores canonical URL SHA-256 hashes, `last_seen_at`, compact plain-text saved dispatch summaries, verified stat cards, canonical `http(s)` links, and Story Arc milestones in `~/.config/broadsheet/memory.json`. | Stored strictly on your local disk (bounded caps: 500 seen URLs, 300 saved dispatches, 100 arcs). **Never stores email bodies, raw inbox metadata, OAuth tokens, or API keys.** Disabled in remote HTTP mode. |
| **Rendered HTML & Fonts** | When rendering a magazine issue or MCP Apps widget. | Generates sanitized HTML containing your compiled issue text and links. | All HTML fragments and URLs pass through an allowlist XSS sanitizer (`core/sanitize.py`). `--target antigravity` and the MCP Apps widget (`ui://broadsheet/magazine`) make **zero external font or CDN requests**. `--target browser` loads `Newsreader`, `Inter`, and `JetBrains Mono` from Google Fonts by default; pass **`--offline`** (or `offline: true` in MCP) to omit external font links. |

---

## 3. Data Retention, Management & Deletion

- **Hosted remote MCP mode (`--transport http`, default):** **Zero retention.** Submitted content exists transiently in process memory only for the duration of the HTTP request and is discarded immediately once the response completes. There is no server-side account database or persistent user data to delete.
- **Disconnecting from Gemini / AI Hosts:** You can disconnect Broadsheet at any time from your AI host's Connected Apps / Plugins settings (for example, **Gemini → Settings & help → Connected apps**). Disconnecting immediately stops your host from sending requests to Broadsheet.
- **Local mode:** You control and can delete `~/.config/broadsheet/profile.json`, `~/.config/broadsheet/memory.json` (via `python3 skills/broadsheet/scripts/cli.py memory-clear`), and any rendered `.html` / `.json` files on your device at any time (`rm -rf ~/.config/broadsheet`).
- **Optional self-hosted `--stateful-sessions` mode:** If an operator explicitly opts into single-instance stateful sessions, caches live strictly in volatile RAM scoped to a random `Mcp-Session-Id` with a 30-minute idle TTL and can be purged immediately via `broadsheet_delete_issue(issue_id="all")` or `DELETE /mcp` (or `DELETE /mcp/v1`).
- **Data-deletion & privacy inquiries:** If you need confirmation or assistance regarding any data handled by the maintainer-hosted instance, open a request at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues).

---

## 4. Technical Security Model & Contact

For a detailed technical breakdown of SSRF/DNS-pinning, XSS sanitization, rate limiting, and automated security tests, see [`docs/SECURITY.md`](docs/SECURITY.md).

For privacy questions, data-handling inquiries, or security vulnerability disclosures, open an issue or security advisory at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues).
