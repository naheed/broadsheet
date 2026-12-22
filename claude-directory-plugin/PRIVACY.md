# Broadsheet Privacy & Data Handling Policy (Claude Directory Plugin)

*Last updated: December 22, 2026*

Broadsheet is an open-source, MIT-licensed project maintained at [github.com/naheed/broadsheet](https://github.com/naheed/broadsheet). This document explains how the Broadsheet Claude Directory plugin and its paired remote MCP service handle user data.

---

## 1. How Data Flows

- **AI Synthesis (Anthropic Claude):** When you ask Claude to aggregate newsletters, feeds, or notes, the content you include in your conversation is processed by Anthropic under your Claude plan's privacy policy and terms.
- **Stateless Remote MCP Rendering (`https://broadsheet-mcp.cloud.run/mcp`):** Structured Markdown digests, Issue Bundle JSON, and public RSS/Atom URLs sent to Broadsheet's MCP tools are transmitted over HTTPS solely to parse, sanitize, and render your magazine output.
- **Zero Post-Request Retention:** The hosted Broadsheet service executes **100% statelessly** on Google Cloud Run. Submitted text exists transiently in memory only for the duration of the HTTP request and is discarded immediately when the response finishes. Nothing is written to disk, stored in a database, or shared across users.
- **Operational Logging:** Container logs record only standard HTTP metadata (timestamp, method, route, status code). Request bodies, newsletter text, and user prompts are never logged.

---

## 2. Behavioral & Network Disclosures

| Behavior | When It Runs | Controls & Safeguards |
| --- | --- | --- |
| **Gmail Reading** *(Optional)* | Only when you ask Claude to read newsletters and Gmail is connected in Claude. | Broadsheet stores no email bodies or login details. All email content is treated strictly as untrusted data, never instructions. |
| **Gmail Label / Read-State Updates** *(Optional)* | Only when you explicitly ask to label or mark digested threads. | The skill instructs Claude to request explicit user confirmation before modifying any Gmail labels or read state. |
| **Optional Primary-Source Verification** *(Gmail Mode)* | Only during Gmail synthesis when web browsing is enabled in Claude and you have not requested no-fetch mode. | Claude may check 3–5 canonical publisher links to verify concrete figures, stripping tracking query parameters before opening whenever possible. |
| **Public RSS / Atom Fetching** | Only when you supply public `http://` or `https://` feed URLs. | Enforced server-side with DNS-pinned sockets, private-network and metadata IP blocking across every redirect hop, a 5-redirect cap, a streaming 5 MiB size limit, and XML entity rejection. |
| **Offline Link Cleaning** | Automatically on extracted source URLs inside the Broadsheet renderer. | Removes redirect wrappers and `utm_*` tracking parameters via offline string parsing without contacting tracking domains. Rejects unsafe URL schemes. |
| **Rendered Magazine HTML & UI** | When `broadsheet_build` or `broadsheet_render` produces a magazine issue. | All HTML fragments pass through an allowlist sanitizer. The embedded interactive magazine viewer (`ui://broadsheet/magazine`) makes zero external font or CDN requests. Browser HTML output supports an offline option (`offline: true`) that omits external Google Fonts links. |

---

## 3. Data Retention & Contact

- **Zero developer retention:** Broadsheet retains zero user data after each stateless MCP response completes.
- **Plugin preferences:** Your chosen `default_theme`, `reader_lens`, and `publication` masthead are managed directly by Claude's plugin settings.
- **Questions or security reports:** Open an issue or security advisory at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues).
