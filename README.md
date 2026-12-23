<div align="center">
  <img src="assets/logo.svg" alt="Broadsheet (BS.) Logo" width="88" height="88" />
  <h1>Broadsheet</h1>
  <p><strong>Understand what actually changed—without clearing your inbox.</strong></p>
  <p>
    Broadsheet turns the newsletters, blogs, and feeds you already follow into one calm catch-up whenever you check in—with original sources beside every claim, three reading modes, saved stories you can find later, and Story Arcs that remember what you read.
  </p>
  <p>
    Works with <a href="https://antigravity.google">Google Antigravity</a>, <strong>Claude Code / Desktop / Claude.ai</strong>, <strong>OpenAI Codex / ChatGPT / Agents SDK</strong>, <strong>Cursor</strong>, and any standalone terminal.
  </p>
  <p>
    <a href="#get-started-in-30-seconds"><strong>Install</strong></a> &middot;
    <a href="#five-product-principles"><strong>Principles</strong></a> &middot;
    <a href="#three-reading-modes"><strong>3 Modes</strong></a> &middot;
    <a href="docs/PRODUCT_ONE_PAGER.md"><strong>Product One-Pager</strong></a> &middot;
    <a href="docs/PRODUCT_NARRATIVE.md"><strong>Product Narrative</strong></a> &middot;
    <a href="PRIVACY.md"><strong>Privacy</strong></a>
  </p>
</div>

---

![From a cluttered newsletter inbox to a calm catch-up Broadsheet in Editorial mode](assets/hero-before-after.png)

## Why Broadsheet

Most heavy readers follow 20 to 50 newsletters, blogs, and research feeds. Most days, those sources repeat the same five to eight stories wrapped in filler and tracking links.

- **Inboxes and feed readers** pile up every message with growing unread guilt. Miss four days on a trip and the backlog feels impossible, so people give up.
- **Basic chat summaries** start from zero every morning, repeat what you saw yesterday, mix original facts with opinions, and forget everything by next week.

**Goal:** Understand what actually changed in the topics you care about—fast enough to use it.

---

## Five Product Principles

Every feature in Broadsheet follows one of five clear choices:

| # | Principle | What We Do |
| :- | :--- | :--- |
| **1** | **Catch up on your own schedule** over **Unread-count guilt** | No unread badges or streak nagging. Cover whatever 1–14 day gap passed since your last visit—and say plainly if little changed. |
| **2** | **Work where you already read** over **Making you switch apps** | Run inside the assistants and reading sources you already open. No moving subscriptions before your first useful issue. |
| **3** | **Cut the noise** over **Show everything** | Merge repeat stories into one. Hide extra details until you click. Judge quality by what we safely leave out. |
| **4** | **Show the source** over **Black-box summaries** | Put original links (`Primary`, `Paper`) above commentary (`Reporting`, `Analysis`), remove tracking links, and drop any number not backed by a cited source. |
| **5** | **Remember the whole story** over **Starting from zero every day** | Remember what you already saw and connect follow-up news into **Story Arcs** so your understanding builds week by week. |

---

## Four Ways People Use Broadsheet

| Job | Time &amp; Depth | With Broadsheet |
| :--- | :--- | :--- |
| **Catch up after missing a few days** | *Broad scan* (1–14 days) | One short issue showing only what changed since your last visit. |
| **Check what really happened** | *Deep look* (One big story) | Original source pinned on top, plus where trusted writers agree or disagree. |
| **Follow a big story over weeks** | *Over time* (Weeks or months) | Updates connect into a simple timeline showing shifts and reversals without repeating old background. |
| **Find something you read weeks ago** | *Looking back* (When writing) | Ask in plain English and get the saved story, exact number, and clean original link. |

![Macro view of a Broadsheet story showing role-tailored Why It Matters, By the Numbers figures, and numbered primary sources](assets/hero-zero-overlap.png)

---

## Three Reading Modes

Each mode fits one clear way people read—switch anytime from the same issue without fetching again:

| Mode | Best For | What You Get |
| :--- | :--- | :--- |
| **`brief`** | **90-second scan** | Core fact, why it matters to you, checked numbers, and extra details hidden until you click. |
| **`editorial`** *(default)* | **Full read** | Serif masthead, calm reading column + side Margin Rail, numbered citations, Focus Mode (`F`), Compact view (`B`), and light/warm paper toggle. |
| **`technical`** | **Original sources first** | Numbered story index, **`PRIMARY` and `PAPER` links pinned first**, and keyboard (`j`/`k`/`Enter`) navigation. |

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

### Example Prompts

- **Catch up after a few days away (Gmail):**
  > *"Catch me up on what changed in my unread newsletters since my last Broadsheet check-in."*
- **Check original sources from RSS feeds:**
  > *"Build a Broadsheet issue from these RSS feeds in `technical` mode."*
- **Switch modes without fetching again:**
  > *"Re-render today's Broadsheet in `brief` mode."*
- **Find something you saved earlier:**
  > *"Find my saved Broadsheet stories and Story Arcs about open-weight inference pricing."*

---

## Trust, Privacy &amp; Security

- **Local by default, zero tracking:** The CLI, Agent Skills, and `stdio` MCP run locally and send no data to the Broadsheet maintainer.
- **Minimal local reading memory:** `~/.config/broadsheet/memory.json` stores only URL hashes, short plain-text story summaries, checked stats, clean original links, and Story Arc notes—never email bodies, sender lists, or passwords. Clear it anytime with `cli.py memory-clear`.
- **Stateless zero-retention hosted MCP:** Our public endpoint (`https://broadsheet-mcp.cloud.run/mcp`) handles requests in memory and throws away all content as soon as the response finishes.
- **Hardened end-to-end:** Confirmation before Gmail edits, offline link cleanup, DNS-pinned SSRF protection, XXE rejection, prompt-injection boundaries, and allowlist HTML sanitization.

Read full details in **[`PRIVACY.md`](PRIVACY.md)**, **[`TERMS.md`](TERMS.md)**, and **[`docs/SECURITY.md`](docs/SECURITY.md)**.

---

## Documentation Map

| Product &amp; Readers | Architecture &amp; Developers | Trust &amp; Distribution |
| --- | --- | --- |
| [Product One-Pager (Strategy)](docs/PRODUCT_ONE_PAGER.md) | [Architecture &amp; Contributor Guide](CONTRIBUTING.md) | [Privacy Policy](PRIVACY.md) |
| [External Product Narrative](docs/PRODUCT_NARRATIVE.md) | [Issue Bundle JSON v1.0 Schema](skills/broadsheet/references/schema.md) | [Terms of Service](TERMS.md) |
| [Writing Principles](docs/WRITING_PRINCIPLES.md) | [Theme Authoring Guide (No Python)](skills/broadsheet/references/theme-authoring.md) | [Security &amp; Threat Model](docs/SECURITY.md) |
| [Platform Onboarding Guide](docs/PLATFORM_EXPERIENCE.md) | [Personalization &amp; Catch-Up Guide](skills/broadsheet/references/personalization.md) | [Self-Hosting on Cloud Run](docs/DEPLOYMENT.md) |
| [Ready-to-Copy MCP Configs](docs/mcp-configs/) | [Writing &amp; Source-Checking Guide](skills/broadsheet/references/aggregation-guide.md) | [Marketplace Submission Playbook](docs/MARKETPLACE_SUBMISSION.md) |

## License

MIT — see [LICENSE](LICENSE).
