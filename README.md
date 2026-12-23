<div align="center">
  <img src="assets/logo.svg" alt="Broadsheet (BS.) Logo" width="88" height="88" />
  <h1>Broadsheet</h1>
  <p><strong>Understand what actually changed—without clearing your inbox.</strong></p>
  <p>
    Broadsheet turns the newsletters, blogs, and feeds you already follow into one calm catch-up edition when you lean in—with original proof beside every claim, three reading modes, saved-evidence recall, and living Story Arcs.
  </p>
  <p>
    Works with <a href="https://antigravity.google">Google Antigravity</a>, <strong>Claude Code / Desktop / Claude.ai</strong>, <strong>OpenAI Codex / ChatGPT / Agents SDK</strong>, <strong>Cursor</strong>, and any standalone terminal.
  </p>
  <p>
    <a href="#get-started-in-30-seconds"><strong>Install</strong></a> &middot;
    <a href="#five-product-principles"><strong>Principles</strong></a> &middot;
    <a href="#three-reading-modes"><strong>3 Modes</strong></a> &middot;
    <a href="docs/PRODUCT_ONE_PAGER.md"><strong>Strategy One-Pager</strong></a> &middot;
    <a href="docs/PRODUCT_NARRATIVE.md"><strong>Product Narrative</strong></a> &middot;
    <a href="PRIVACY.md"><strong>Privacy</strong></a>
  </p>
</div>

---

![From a cluttered newsletter inbox to a calm catch-up Broadsheet in Editorial mode](assets/hero-before-after.png)

## Why Broadsheet

Most heavy readers follow 20 to 50 newsletters, blogs, and research feeds. Most days, those sources repeat the same five to eight developments wrapped in filler and tracking links.

- **Inboxes and feed readers** push chronological volume with rising unread guilt. Miss four days on a trip and the backlog becomes impossible, so readers quit.
- **Generic chat summaries** treat every morning like Day 1, repeat what you saw yesterday, flatten primary facts into commentary, and leave no durable memory across weeks.

**User outcome:** Understand what actually changed in the domains you care about—fast enough to act on it.

---

## Five Product Principles

Every feature in Broadsheet traces back to one of five tie-breakers:

| # | Principle | Decision It Forces |
| :- | :--- | :--- |
| **1** | **Lean-In Catch-Up over Inbox-Zero Guilt** | No unread badges or streak nagging. Compress whatever 1–14 day window passed since your last check-in—and say plainly if nothing material moved. |
| **2** | **Existing Habits over New Destinations** | Run inside the assistants and reading sources you already open. Zero subscription migration before your first useful brief. |
| **3** | **Subtraction over Completeness** | Merge overlapping mentions into one dispatch. Hide depth behind progressive disclosure. Judge quality by what gets cut. |
| **4** | **Proof Beside Every Claim over Opaque Synthesis** | Separate primary artifacts (`Primary`, `Paper`) from commentary (`Reporting`, `Analysis`), strip tracking redirects, and drop any number not tied to a cited source. |
| **5** | **Continuity Over Time over Amnesiac Snapshots** | Track what you already saw and thread follow-up news into living **Story Arcs** so context compounds across weeks instead of resetting every morning. |

---

## Four Core Jobs

| Job | Horizon &amp; Depth | With Broadsheet |
| :--- | :--- | :--- |
| **Catch Up on Lean-In** | *Breadth × Now* (1–14 days) | One brief of only what materially changed since your last check-in. |
| **Triangulate &amp; Verify a Claim** | *Depth × Single Story* | Primary proof pinned apart from where trusted writers agree or diverge. |
| **Follow a Living Story Arc** | *Continuity × Weeks/Months* | Dispatches attach to an evolving timeline showing shifts and reversals without re-explaining basics. |
| **Pull Evidence Into Work** | *Retrieval × Output* | Conversational recall of saved dispatches and past arcs with exact numbers and clean primary links. |

![Macro view of a Broadsheet dispatch showing role-tailored Why It Matters, By the Numbers figures, and numbered primary sources](assets/hero-zero-overlap.png)

---

## Three Reading Modes

Each mode maps to a distinct reading job—switch between them anytime from the same compiled edition without re-fetching:

| Mode | Cognitive Job | What You Get |
| :--- | :--- | :--- |
| **`brief`** | **Scan** *(90-second pass)* | Core fact, why it matters to your role, verified numbers, and collapsed Go Deeper drawers. |
| **`editorial`** *(default)* | **Understand** *(full context)* | Serif masthead, asymmetric reading column + Margin Rail, synced numbered citations, Focus Mode (`F`), Compact view (`B`), and paper palette toggle. |
| **`technical`** | **Verify** *(primary sources first)* | Numbered release/dispatch index, **`PRIMARY` and `PAPER` links pinned first**, and keyboard (`j`/`k`/`Enter`) navigation. |

<details>
<summary>View screenshots of all 3 reading modes</summary>

#### Brief (`brief`)
![Broadsheet Brief Mode](assets/preview-brief.png)

#### Editorial (`editorial`)
![Broadsheet Editorial Mode](assets/preview-editorial.png)

#### Technical (`technical`)
![Broadsheet Technical Mode](assets/preview-technical.png)

</details>

---

## Get Started in 30 Seconds

### Track A — Local-First Agent Plugins *(Recommended for Gmail, memory &amp; Story Arcs)*

Runs locally with **zero external Python dependencies** (Python 3.10+ stdlib only):

| Platform | Install Command |
| --- | --- |
| **Google Antigravity** | `agy plugin install https://github.com/naheed/broadsheet` |
| **Claude Code / CLI** | `claude plugin marketplace add naheed/broadsheet` then `claude plugin install broadsheet@naheed-broadsheet` |
| **OpenAI Codex CLI** | `codex plugin marketplace add naheed/broadsheet` |
| **Standalone Terminal** | `git clone https://github.com/naheed/broadsheet.git && python3 broadsheet/skills/broadsheet/scripts/cli.py build --from markdown broadsheet/examples/sample-digest.md --theme editorial --target browser -o ./broadsheet.html` |

### Track B — MCP Clients &amp; Web Chats *(ChatGPT Web, Claude Desktop, Cursor, Agents SDK)*

- **Hosted Remote MCP (no local install):** Connect any Streamable HTTP MCP client to **`https://broadsheet-mcp.cloud.run/mcp`** (or **`/mcp/v1`** for versioned clients) — stateless, zero data retention, with the interactive 3-mode magazine viewer built in.
- **Local `stdio` MCP:** Run `python3 broadsheet/skills/broadsheet/scripts/mcp_server.py` locally with ready-to-copy configs in [`docs/mcp-configs/`](docs/mcp-configs/).

Need step-by-step setup for your app? See **[`docs/PLATFORM_EXPERIENCE.md`](docs/PLATFORM_EXPERIENCE.md)**.

### Plain-English Prompts

- **Lean-in catch-up (Gmail):**
  > *"Catch me up on what changed in my unread newsletters since my last Broadsheet check-in."*
- **Primary-source feed review:**
  > *"Build a Broadsheet issue from these RSS feeds in `technical` mode."*
- **Switch modes without re-fetching:**
  > *"Re-render today's Broadsheet in `brief` mode."*
- **Pull evidence back into work:**
  > *"Recall my saved Broadsheet dispatches and active Story Arcs about open-weight inference pricing."*

---

## Trust, Privacy &amp; Security

- **Local by default, zero telemetry:** The CLI, Agent Skills, and `stdio` MCP run locally and send zero data to the Broadsheet maintainer.
- **Minimal local reading memory:** `~/.config/broadsheet/memory.json` stores only canonical URL hashes, compact plain-text dispatch summaries, verified stats, canonical links, and Story Arc milestones—never email bodies, sender lists, or OAuth credentials. Wipe it anytime with `cli.py memory-clear`.
- **Stateless zero-retention hosted MCP:** Our public endpoint (`https://broadsheet-mcp.cloud.run/mcp`) processes requests transiently in memory and discards all content as soon as the response finishes.
- **Hardened end-to-end:** Confirmation-gated Gmail writes, offline URL unwrapping, DNS-pinned SSRF protection, XXE rejection, prompt-injection boundaries, and allowlist HTML sanitization.

Read full disclosures in **[`PRIVACY.md`](PRIVACY.md)**, **[`TERMS.md`](TERMS.md)**, and **[`docs/SECURITY.md`](docs/SECURITY.md)**.

---

## Documentation Map

| Product &amp; Readers | Architecture &amp; Developers | Trust &amp; Distribution |
| --- | --- | --- |
| [Product One-Pager (Strategy)](docs/PRODUCT_ONE_PAGER.md) | [Architecture &amp; Contributor Guide](CONTRIBUTING.md) | [Privacy Policy](PRIVACY.md) |
| [External Product Narrative (PR)](docs/PRODUCT_NARRATIVE.md) | [Issue Bundle JSON v1.0 Schema](skills/broadsheet/references/schema.md) | [Terms of Service](TERMS.md) |
| [Writing Principles](docs/WRITING_PRINCIPLES.md) | [Theme Authoring Guide (No Python)](skills/broadsheet/references/theme-authoring.md) | [Security &amp; Threat Model](docs/SECURITY.md) |
| [Platform Onboarding Guide](docs/PLATFORM_EXPERIENCE.md) | [Personalization &amp; Catch-Up Reference](skills/broadsheet/references/personalization.md) | [Self-Hosting on Cloud Run](docs/DEPLOYMENT.md) |
| [Ready-to-Copy MCP Configs](docs/mcp-configs/) | [Editorial &amp; Triangulation Spec](skills/broadsheet/references/aggregation-guide.md) | [Marketplace Submission Playbook](docs/MARKETPLACE_SUBMISSION.md) |

## License

MIT — see [LICENSE](LICENSE).
