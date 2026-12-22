# Broadsheet Terms of Service

*Last updated: December 22, 2026*

Broadsheet is an open-source software project distributed under the [MIT License](LICENSE) at [github.com/naheed/broadsheet](https://github.com/naheed/broadsheet).

## 1. Open-Source Software Use (Local CLI, Agent Skills & Local stdio MCP)
When you download, install, or run Broadsheet locally via Google Antigravity, Claude Code, Claude Desktop, OpenAI Codex, OpenAI Agents SDK, Cursor, or your own terminal, your use is governed by the [MIT License](LICENSE). You are responsible for ensuring you have the right to access and summarize any newsletters, RSS feeds, or documents you process locally.

## 2. Optional Hosted Remote MCP Service (`--transport http`)
If you connect to a publicly hosted Broadsheet Streamable HTTP MCP endpoint operated by the maintainer:
- **Permitted Use:** The service is provided strictly for personal or internal editorial aggregation of public RSS/Atom feeds and user-supplied Markdown notes into Broadsheet magazine formats.
- **Prohibited Use:** You may not use any hosted Broadsheet endpoint to scan private networks, probe internal cloud metadata, bypass paywalls or authentication walls, scrape sites in violation of their terms, launch automated bulk/DoS traffic, or submit unlawful or malicious content.
- **Rate Limits, Stateless Execution & Availability:** Hosted endpoints run statelessly by default (zero post-request data retention; optional self-hosted `--stateful-sessions` enforces a 30-minute idle TTL) and enforce per-IP rate limits, concurrency caps, socket timeouts, and payload size limits. Service is provided on a best-effort basis with no uptime SLA and may be modified, rate-limited, or discontinued at any time.
- **No Warranty & Limitation of Liability:** Consistent with the MIT License, both the software and any hosted endpoint are provided **"AS IS"**, without warranty of any kind, express or implied. In no event shall the authors or copyright holders be liable for any claim, damages, or other liability arising from use of the software or hosted endpoint.

## 3. Third-Party Services & AI Hosts
Broadsheet integrates with user-chosen AI platforms (such as Google Antigravity, Anthropic Claude, and OpenAI ChatGPT/Codex) and optional third-party connectors (such as Gmail or public RSS publishers). Your use of those services is governed by their respective terms of service and privacy policies.

## 4. Privacy & Security
See [`PRIVACY.md`](PRIVACY.md) for data handling and retention disclosures and [`docs/SECURITY.md`](docs/SECURITY.md) for the technical security architecture.

## 5. Contact
Questions or abuse reports may be submitted at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues).
