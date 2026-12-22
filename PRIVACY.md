# Broadsheet Privacy & Data Handling Policy

*Last updated: December 22, 2026*

Broadsheet is an open-source, MIT-licensed plugin, Agent Skill, and Model Context Protocol (MCP) server maintained at [github.com/naheed/broadsheet](https://github.com/naheed/broadsheet). Broadsheet operates **zero developer-owned servers**, collects **zero telemetry or analytics**, and stores **zero user credentials or newsletter content** on any remote infrastructure operated by the maintainer.

---

## 1. Where Content Is Processed (Important Distinction)

- **AI Synthesis (Your Chosen Host Platform):** When you ask an AI assistant (Google Antigravity, Anthropic Claude, OpenAI Codex/ChatGPT, or another MCP client) to read and synthesize your newsletters, notes, or feeds, the content you choose to include in that session is processed by **your chosen AI provider** under that provider's own privacy policy and workspace terms.
- **Broadsheet Python Engine (Local Execution):** Broadsheet's Python ingestion, deduplication, sanitization, and HTML rendering scripts (`cli.py` and `mcp_server.py`) run **locally on your machine** (or inside your agent's local execution sandbox). They never phone home or transmit user data to the Broadsheet maintainer.

---

## 2. Complete Behavioral & Network Disclosure

Every network request, file write, and external connector interaction Broadsheet can perform is listed below:

| Behavior | When It Runs | What Data Is Touched | Security & Privacy Controls |
| --- | --- | --- | --- |
| **Gmail Reading** *(Optional)* | Only when you ask your agent to read Gmail newsletters **and** your host environment already has a Gmail integration connected. | Unread/matching email subjects, senders, and bodies inside the host session. | Broadsheet has **no built-in Gmail OAuth code** and never receives or stores OAuth tokens or email bodies in its profile. |
| **Gmail Label / Read-State Updates** *(Optional)* | Only if you configure `digested_label` or ask to mark threads digested. | Applies your chosen label or read status via your host's Gmail connector. | `SKILL.md` requires the agent to **ask for explicit confirmation before modifying Gmail labels or read state** unless you explicitly request it in your prompt. |
| **RSS / Atom Feed Fetching** | Only when you pass feed URLs or configure `rss_feeds`. | Fetches XML from the public `http://` or `https://` URLs you specify. | Enforced by `core/net.py`: blocks `localhost`, RFC1918 private networks, link-local / cloud metadata IPs (`169.254.169.254`), and non-HTTP(S) schemes on **initial request and every redirect hop**; caps redirects at 5 and payload size at 5 MiB; blocks XML `<!DOCTYPE`/`<!ENTITY` declarations. |
| **Gemini Shared Digest Fetching** *(Optional)* | Only when you pass a public Gemini share URL or configure `gemini_share_url`. | Fetches public HTML from `share.gemini.google` / `gemini.google.com` / `g.co`. | HTTPS-only, allowlisted public share hosts, max 3 redirects, max 10 MiB payload cap. |
| **Link Unwrapping & Tracking Stripping** | Automatically on extracted source URLs. | Removes `google.com/url?q=...` wrappers and `utm_*` / `fbclid` / `mc_eid` query parameters. | **100% offline string parsing** (`core/urls.py`). Broadsheet **never** contacts tracking servers or follows redirect links over the network. Rejects `javascript:`, `data:`, and `file:` schemes. |
| **Local Profile Storage** | Only when you run `init-profile` or `broadsheet_profile(action="set")`. | Writes display preferences (`publication`, `subtitle`, `reader_lens`, `theme`), `rss_feeds`, and optional Gmail query/label names to `~/.config/broadsheet/profile.json`. | Stored strictly on your local disk, outside any repository. **Never stores credentials, API keys, OAuth tokens, or email bodies.** |
| **Generated HTML Output & Fonts** | When rendering a magazine issue. | Generates a self-contained HTML file containing only your compiled issue text and sanitized links. | All HTML fragments and URLs pass through an allowlist sanitizer (`core/sanitize.py`). In `--target antigravity`, generated HTML makes **zero external font requests**. In `--target browser`, generated HTML loads `Newsreader`, `Inter`, and `JetBrains Mono` from Google Fonts by default; pass **`--offline`** (or `offline: true` in MCP) to omit external font links entirely and use local system fonts. |

---

## 3. Data Retention & Deletion

- **In-memory MCP session cache:** `mcp_server.py` keeps up to 32 recent rendered issues in process memory solely so you can switch themes (`broadsheet_get_issue` / `broadsheet_render`) without re-fetching. All cached issues are cleared immediately when the process exits.
- **Local files you create:** You control and can delete `~/.config/broadsheet/profile.json` and any rendered `.html` / `.json` files on your device at any time.

---

## 4. Contact & Security Reporting

For privacy questions or security vulnerability reports, open an issue or security advisory at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues).
