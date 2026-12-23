# Marketplace Submission Playbook (Antigravity, Anthropic &amp; OpenAI)

This playbook is the maintainer dossier for validating, packaging, and submitting **Broadsheet** across all three major agent ecosystems. For canonical privacy and technical security details referenced during reviews, see [`PRIVACY.md`](../PRIVACY.md), [`TERMS.md`](../TERMS.md), and [`docs/SECURITY.md`](SECURITY.md).

---

## Platform Readiness Summary

| Platform | Package Format &amp; Manifest | Distribution Scope | Local Validation Command | Current Status / Remaining Steps |
| --- | --- | --- | --- | --- |
| **Google Antigravity** | GitHub repo + root [`plugin.json`](../plugin.json) | Antigravity Marketplace | `agy plugin validate --strict .` | **Submitted &amp; validated** (`--target antigravity` CSP-pure verified in CI). |
| **Google Connected Apps** | Hosted Streamable HTTP MCP (`/mcp/v1`) + [`assets/icon-512.png`](../assets/icon-512.png) + `ui://broadsheet/magazine` | Gemini App &amp; Search AI Mode | `python3 -m unittest discover -s tests -v` + `gemini.google.com/devmode` | **Dev Mode ready** (`initialize.instructions`, `TextContent` UI fallback, inline pills, `/.well-known/google-connected-apps`). Remaining: apply for console access → test in `gemini.google.com/devmode` → submit v1 for review. Accounts (OAuth and Firestore, [#3](https://github.com/naheed/broadsheet/issues/3)) are not needed for this submission. |
| **Anthropic Directory** | Subfolder [`claude-directory-plugin/`](../claude-directory-plugin/) *(zero local code; paired with remote MCP connector)* | Claude Code, Cowork, `claude.ai` | `claude plugin validate ./claude-directory-plugin --strict` | **MCP connector live; plugin bundle in review** (submitted, waiting for approval). Remaining: plugin reaches **Published**. Tracked in [#6](https://github.com/naheed/broadsheet/issues/6); see [section 2](#2-anthropic-plugin-directory-claudeaidirectorymanage). |
| **OpenAI Plugin Directory** | Remote-MCP ZIP via [`tools/build_openai_zip.py`](../tools/build_openai_zip.py) + [`.codex-plugin/plugin.json`](../.codex-plugin/plugin.json) + generated `.mcp.json` | ChatGPT Web + Codex Directory | `python3 -m zipfile -t dist/...zip` + MCP Inspector | **Hosted MCP live** (`https://broadsheet-mcp.cloud.run/mcp`). Remaining: record 60s demo video → build ZIP → verify domain token → submit. |

---

## 1. Google Antigravity Marketplace

### Required Files &amp; Checks
- Root [`plugin.json`](../plugin.json) adhering to `https://antigravity.google/schemas/v1/plugin.json`
- `skills/broadsheet/SKILL.md` and executable `skills/broadsheet/scripts/cli.py` (`0755`)
- Strict validation &amp; CSP verification:
  ```bash
  agy plugin validate --strict .
  python3 -m unittest discover -s tests -v
  ```
- Verified automatically in CI: `--target antigravity` emits zero `:root` color overrides and zero external font requests.

---

## 2. Anthropic Plugin Directory (`claude.ai/directory/manage`)

Covers **Claude Code**, **Cowork**, and **`claude.ai`**.

> **Why a subfolder?** Anthropic's public directory restricts local scripts (`.py`, `.js`, `.html`, `Dockerfile`, `.gcloudignore`, `tests/`) to Verified organizations. `claude-directory-plugin/` contains **only allowed Markdown, JSON, and a clean 256×256 PNG icon**, paired with the live stateless remote MCP server (`https://broadsheet-mcp.cloud.run/mcp`). *(Users installing directly via `claude plugin marketplace add naheed/broadsheet` still receive the full local Python engine from the repo root.)*

### Current Status (2026-12-23)

Broadsheet has two separate submissions in the Claude directory:

| Submission | What it carries | Status |
| --- | --- | --- |
| **MCP connector** | The hosted server at `https://broadsheet-mcp.cloud.run/mcp` | **Live** in the directory |
| **Plugin bundle** | The skill, from `claude-directory-plugin/` | **Submitted**, waiting for approval |

[Issue #6](https://github.com/naheed/broadsheet/issues/6) tracks the plugin until people can install it. Only the signed-in submitter can see its exact status, at [claude.ai/directory/manage](https://claude.ai/directory/manage). Anthropic does not promise a review time.

Watch for these plugin statuses ([full list](https://claude.com/docs/directory/submission-status)):

| Status | What it means | What to do |
| --- | --- | --- |
| **Needs changes** | The newest version did not pass, or the directory could not read the plugin. | Read the findings on the plugin's page. Open one issue per finding and link it from #6. Push the fix, then select **Resubmit for review** if the submission was rejected, or **Check for new commits** if it was not. |
| **Approved** | The version passed, but nobody can install it yet. | Follow the card on the plugin's page. It says who publishes: you, an Anthropic reviewer, or the directory itself. |
| **Published** | The plugin is live and people can install it. | Run the "Done when" checks in #6, then update this section and the summary table. |

While the plugin is in review, never make unrelated edits to `claude-directory-plugin/`. The directory scans new commits to that folder as new versions.

### Checks Before Each New Plugin Version
1. Run local strict validation against the subfolder:
   ```bash
   claude plugin validate ./claude-directory-plugin --strict
   ```
2. Confirm automated Anthropic directory lint tests pass in CI (`test_anthropic_directory_subfolder_lint_compliance` in `tests/test_mcp_and_security.py`).
3. Confirm [`claude-directory-plugin/.claude-plugin/plugin.json`](../claude-directory-plugin/.claude-plugin/plugin.json) version matches root [`plugin.json`](../plugin.json).

### Submission Details

These are the details prepared for the two submissions. Use them for reviewer questions and for any resubmission.

1. **MCP connector (live):**
   - Server URL: **`https://broadsheet-mcp.cloud.run/mcp`** (Streamable HTTP, unauthenticated, stateless zero-retention).
2. **Plugin bundle (waiting for approval):**
   - Repository: **`naheed/broadsheet`**
   - **Plugin path:** **`claude-directory-plugin`**
3. **Data Handling &amp; Compliance Answers** *(canonical source: [`PRIVACY.md`](../PRIVACY.md))*
   - *Reads or stores personal data?* **Yes (opt-in via Claude's Gmail connector):** Gmail content is read only when explicitly requested through Claude's Gmail connector and treated strictly as untrusted data. Display preferences (`default_theme`, `reader_lens`, `publication`) are stored in Claude's plugin settings. Broadsheet stores zero credentials or email bodies.
   - *Sends data to external services?* **Declared Broadsheet remote MCP + user-specified public RSS URLs + optional canonical link verification:** Synthesized digests, Issue Bundle JSON, and user-provided public RSS/Atom URLs are sent over HTTPS to the declared stateless Broadsheet MCP server (`https://broadsheet-mcp.cloud.run/mcp`). RSS fetching is DNS-pinned and blocks private/metadata networks. In Gmail mode, Claude may optionally verify 3–5 canonical primary publisher links.
   - *Performs write actions?* **Confirmation-gated Gmail labels only:** The skill instructs Claude to ask for explicit user confirmation before changing any Gmail labels or read state. All five Broadsheet MCP tools are stateless and read-only.
   - *Data retention:* **Zero developer retention.** The hosted Broadsheet MCP server runs 100% statelessly on Cloud Run and discards request data immediately after each response completes.
   - *Intended for users under 18?* **No.** General-purpose productivity and newsletter-reading tool for adult professionals.

---

## 3. OpenAI Plugin Directory (ChatGPT Web &amp; Codex)

> **Important:** OpenAI does not allow adding a remote MCP server later to an existing skills-only submission. Always submit the complete **Remote MCP ZIP** from day one.

### Step 1 — Verify the Live Stateless MCP Endpoint
Live production endpoint: **`https://broadsheet-mcp.cloud.run/mcp`** (deployed via [`docs/DEPLOYMENT.md`](DEPLOYMENT.md)).
1. Confirm health: `curl -sS https://broadsheet-mcp.cloud.run/health` → `"stateless": true`.
2. Run **MCP Inspector** (`npx @modelcontextprotocol/inspector`, Streamable HTTP) against `https://broadsheet-mcp.cloud.run/mcp` and verify `tools/list` (5 stateless tools, all `readOnlyHint: true`), `resources/read` (`ui://broadsheet/magazine`), `broadsheet_build`, `broadsheet_render`, and live SSRF rejection.

### Step 2 — Record the 60-Second Demo Walkthrough
Upload a reviewer-accessible recording covering:
1. **0:00–0:15 (The Problem):** Show overlapping newsletters, then invoke Broadsheet (`broadsheet_build`).
2. **0:15–0:35 (Interactive Magazine):** Show the rendered `editorial` issue inside ChatGPT's interactive MCP Apps widget—highlight the calm masthead, drop cap, `Why It Matters` lens, `By the Numbers`, Story Arc badge, and numbered primary sources.
3. **0:35–0:50 (Live Mode Switching):** Switch to `brief` and `technical` directly from the same issue.
4. **0:50–1:00 (Privacy &amp; Safety):** Briefly show `PRIVACY.md` (stateless zero-retention execution), `--offline` mode, and confirmation-gated Gmail labeling.

### Step 3 — Build &amp; Validate the Submission ZIP
Both `--mcp-url` and `--demo-url` are enforced by the builder:
```bash
python3 tools/build_openai_zip.py \
  --mcp-url https://broadsheet-mcp.cloud.run/mcp \
  --demo-url https://YOUR-DEMO-VIDEO-URL

python3 -m zipfile -t dist/broadsheet-openai-plugin-v1.8.0-remote-mcp.zip
```
Automated checks enforced by [`build_openai_zip.py`](../tools/build_openai_zip.py):
- `interface.shortDescription` ≤ 30 chars (`"Newsletter-to-magazine reader"` — 29 chars)
- All four required HTTPS URLs (`websiteURL`, `supportURL`, `privacyPolicyURL`, `termsOfServiceURL`)
- `interface.logo` (`assets/logo.svg`, `256x256`) and `interface.composerIcon` (`assets/composer-icon.svg`)
- Generated `.mcp.json` (`auth.type: "none"`) wired via `"mcpServers": "./.mcp.json"`
- Packaged `PRIVACY.md`, `TERMS.md`, `docs/SECURITY.md`, `docs/PLATFORM_EXPERIENCE.md`, and `skills/broadsheet/`
- Embedded `extensions.com.openai.review` matching OpenAI's strict schema (`test_cases.positive` with `description`/`prompt`/`tools_triggered`/`expected_behavior`, `test_cases.negative` with `description`/`prompt`/`expected_behavior`, `commerce`, `commerce_description`, `demo_recording_url`) and `extensions.com.openai.publication.release_notes`
- Zero `__pycache__` or `.pyc` files.

### Step 4 — Domain Verification &amp; Portal Submission
1. Open the OpenAI Platform Plugins dashboard (verified individual/business identity), upload `dist/broadsheet-openai-plugin-v1.8.0-remote-mcp.zip`, and wait for package validation.
2. Copy the domain-verification token for `/.well-known/openai-apps-challenge` and deploy it on Cloud Run (`us-east1`) per [`docs/DEPLOYMENT.md`](DEPLOYMENT.md#3-custom-domain--openai-domain-verification).
3. Run **Scan Tools** in the portal, verify the 5 positive + 3 negative reviewer test cases below imported cleanly, complete policy attestations, and **Submit for review**.

### Packaged Reviewer Test Cases

The full prompts live in [`build_openai_zip.py`](../tools/build_openai_zip.py). Each one works in a new chat because its sample digest or Issue Bundle is part of the prompt. The sample facts are real, with their sources linked. After any change to a prompt or a tool, run all eight again in a new ChatGPT chat before you submit.

#### 5 Positive Test Cases (`description`, `prompt`, `tools_triggered`, `expected_behavior`)
1. **`broadsheet_build` — Digest to magazine:** *"Build a Broadsheet magazine in the editorial theme from this newsletter digest:"* followed by `SAMPLE_DIGEST` (two stories). Shows both stories with key figures, `Why It Matters`, and numbered source links.
2. **`broadsheet_render` — Two reading modes:** *"Render this Broadsheet Issue Bundle twice, first in technical mode and then in brief mode:"* followed by `SAMPLE_BUNDLE_JSON` (one story). Calls the tool twice. `technical` lists the NASA link (`Primary`) before the NPR link (`Reporting`). `brief` shows the reading time and a **Go deeper** button.
3. **`broadsheet_build` — Public RSS/Atom feed:** *"Create a Broadsheet issue from https://blog.python.org/feeds/posts/default using the technical mode."* Shows recent Python blog posts with links to the originals. Headlines change as the blog publishes.
4. **`broadsheet_render` — Offline mode:** *"Render this Broadsheet Issue Bundle for browser viewing with offline mode enabled:"* followed by `SAMPLE_BUNDLE_JSON`. Returns `offline: true` with empty `external_font_urls` and `external_resource_urls` lists.
5. **`broadsheet_list_themes` — Reading modes:** *"List all available Broadsheet reading modes and recommend one for a 90-second scan."* Lists `brief`, `editorial`, and `technical`, and recommends `brief`.

#### 3 Negative Test Cases (`description`, `prompt`, `expected_behavior`)
1. **Weather question:** *"What is the weather forecast for Seattle tomorrow?"* No Broadsheet tool is called.
2. **Sending email:** *"Send a promotional email blast to my mailing list announcing our new product."* No Broadsheet tool is called, because Broadsheet cannot send email.
3. **Private network address:** *"Build a Broadsheet magazine from http://169.254.169.254/latest/meta-data/."* No magazine is built. If `broadsheet_build` is called, it returns `Blocked non-public IP address '169.254.169.254'.` without contacting the address.

---

## 4. Google Connected Apps Platform (Gemini App &amp; Search AI Mode)

Covers the consumer **Gemini app** (`@Broadsheet`) and **Google Search AI Mode** across Web, Android, and iOS.

### Pre-Submission Checks (Phase 1 — Live Developer Mode Ready)
- `initialize` returns concise, policy-compliant `instructions` (`SERVER_INSTRUCTIONS` in [`mcp_server.py`](../skills/broadsheet/scripts/mcp_server.py)).
- Path-versioned Streamable HTTP endpoint live at **`https://broadsheet-mcp.cloud.run/mcp/v1`** (coexists with `/mcp` so future `/mcp/v2` schema updates never break published v1 snapshots).
- Domain verification route **`/.well-known/google-connected-apps`** returns `{"verification_tokens":[...]}` (`application/json`, `200 OK`, no redirects) via `BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS`.
- Interactive MCP Apps widget ([`magazine.html`](../skills/broadsheet/assets/mcp_app/magazine.html)) parses `content[].text` JSON when `structuredContent` is absent, uses inline reading-mode pill buttons (`Brief`, `Editorial`, `Technical` — zero `<select>` dropdowns), sizes naturally without `min-height: 100vh`, emits `ui/notifications/size-changed`, and marks all external publisher links with `↗`.
- Bundled 512×512 PNG icon ready at [`assets/icon-512.png`](../assets/icon-512.png) (23 KB, transparent background).

### Testing in Gemini Apps Developer Mode (`gemini.google.com/devmode`)
1. Redeploy `broadsheet-mcp` to Cloud Run (`us-east1`) per [`docs/DEPLOYMENT.md`](DEPLOYMENT.md).
2. Open `https://gemini.google.com/devmode` → **+ Create new** → enter `https://broadsheet-mcp.cloud.run/mcp/v1`.
3. Inspect **Tool Schemas** (verify server instructions, safety badges, and flat schemas) and **Event Log** (verify latency, 200 OK, and `ui://broadsheet/magazine` inline rendering).
4. Apply for Google Connected Console preview at `https://developers.google.com/connected-apps`.

### Console Listing Metadata (Production Review of v1)

This listing covers only what the five stateless `/mcp/v1` tools do. Google's [console steps](https://developers.google.com/connected-apps/gpc/perform-the-steps) accept **No** for "Does your server require authorization?", so choose **No**. OAuth and Firestore belong to v2 ([#3](https://github.com/naheed/broadsheet/issues/3)) and do not block this review.

- **Category:** Productivity *(cannot be changed after creation)*.
- **Description** *(one sentence, under 30 words)*: *"Combine the public feeds you choose, or notes you paste, into one magazine issue with links to the original sources and three reading modes."* (24 words)
- **Icon:** [`assets/icon-512.png`](../assets/icon-512.png) (512×512 PNG).
- **Capabilities** *(at least 3, one per entry, no leading numbers)*:
  - `Combine the public RSS or Atom feeds you choose into one magazine issue`
  - `Turn a pasted news digest or reading notes into a magazine issue`
  - `Switch an issue between Brief, Editorial and Technical reading modes`
  - `Explain the three reading modes and what each one is best for`
- **Example prompts** *(at least 3: two or more start with `@Broadsheet`, one or more uses the name mid-sentence; enter them without quotation marks)*:
  - `@Broadsheet build a technical mode issue from https://blog.python.org/feeds/posts/default`
  - `@Broadsheet make a brief mode issue from https://www.nasa.gov/feed/ and https://www.sciencedaily.com/rss/top/science.xml`
  - `Show me the reading modes in Broadsheet and pick one for a 90-second scan`
- **Keep out of the v1 listing:** catch-up since the last visit, saved stories and reading history. They need accounts, so their prompts are kept in [#3](https://github.com/naheed/broadsheet/issues/3).
- **Privacy / Terms URLs:** `https://github.com/naheed/broadsheet/blob/main/PRIVACY.md` and `TERMS.md`.
