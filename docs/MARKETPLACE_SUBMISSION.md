# Marketplace Submission Playbook (Antigravity, Anthropic &amp; OpenAI)

This playbook is the maintainer dossier for validating, packaging, and submitting **Broadsheet** across all three major agent ecosystems. For canonical privacy and technical security details referenced during reviews, see [`PRIVACY.md`](../PRIVACY.md), [`TERMS.md`](../TERMS.md), and [`docs/SECURITY.md`](SECURITY.md).

---

## Platform Readiness Summary

| Platform | Package Format &amp; Manifest | Distribution Scope | Local Validation Command | Current Status / Remaining Steps |
| --- | --- | --- | --- | --- |
| **Google Antigravity** | GitHub repo + root [`plugin.json`](../plugin.json) | Antigravity Marketplace | `agy plugin validate --strict .` | **Submitted &amp; validated** (`--target antigravity` CSP-pure verified in CI). |
| **Anthropic Directory** | GitHub repo + [`.claude-plugin/plugin.json`](../.claude-plugin/plugin.json) *(Skill + CLI bundle; remote MCP optional separate connector)* | Claude Code, Cowork, `claude.ai` | `claude plugin validate ./broadsheet --strict` | **Ready to submit** at `claude.ai/directory/manage` using Section 2 answers below. |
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

### Pre-Submission Checks
1. Run strict validation from the parent directory of your clone:
   ```bash
   claude plugin validate ./broadsheet --strict
   ```
2. Verify in a clean Claude Code (and Cowork) session that:
   - `skills/broadsheet/SKILL.md` triggers naturally on *"turn my newsletters into a morning Broadsheet"*
   - `${user_config.default_theme}`, `${user_config.reader_lens}`, and `${user_config.publication}` wire through cleanly
   - RSS ingestion, Markdown ingestion, `--target browser`, and `--target browser --offline` succeed with zero `pip` packages.
3. Confirm [`.claude-plugin/plugin.json`](../.claude-plugin/plugin.json) version is bumped for each release.

### Portal Submission Steps
1. Go to `https://claude.ai/directory/manage` → **Submit new** → **Plugin bundle** → enter `naheed/broadsheet` (leave plugin path empty since `.claude-plugin/plugin.json` sits at the repository root).
2. Click **Validate** and confirm zero blocking findings.
3. **Listing Scope Note:** The Claude Plugin Bundle ships the **Agent Skill + zero-dependency Python CLI** (there is no `.mcp.json` bundled in the repo). Describe the Skill &amp; CLI in the Plugin Bundle listing; if you also want to list the hosted endpoint (`https://broadsheet-mcp.cloud.run/mcp`), submit it separately as a **Remote MCP Connector**.
4. **Data Handling &amp; Compliance Answers** *(canonical source: [`PRIVACY.md`](../PRIVACY.md) &amp; [`docs/SECURITY.md`](SECURITY.md))*
   - *Reads or stores personal data?* **Yes (opt-in via host connector / local profile):** Gmail content is read only when explicitly requested through Claude's Gmail connector and treated strictly as untrusted data. Display/feed preferences (`theme`, `reader_lens`, `publication`, `rss_feeds`, optional query/label names) may be saved locally to `~/.config/broadsheet/profile.json` (ephemeral in `claude.ai`/Cowork sandboxes). Zero credentials or email bodies are stored.
   - *Sends data to external services?* **Only user-specified public URLs &amp; optional fonts:** RSS and Gemini Share modes perform DNS-pinned SSRF-validated GET requests strictly to user-supplied public URLs. Gmail mode optionally verifies 3–5 canonical primary article URLs (stripping tracking params first). Python link unwrapping (`core/urls.py`) is 100% offline. `--target browser` loads Google Fonts unless `--offline` is passed. Zero telemetry is sent to any developer server.
   - *Performs write actions?* **Local files + confirmation-gated Gmail labels:** Writes rendered HTML/JSON to user-chosen paths, optional local `~/.config/broadsheet/profile.json`, and asks for explicit user confirmation before changing Gmail labels or read state.
   - *Data retention:* **Zero developer retention.** All local files remain strictly on the user's device (or ephemeral Claude sandbox) and can be deleted anytime.
   - *Intended for users under 18?* **No.** General-purpose productivity and newsletter-reading tool for adult professionals.
5. Accept compliance attestations, **Submit for review**, and click **Publish** once approved.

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
2. **0:15–0:35 (Interactive Magazine):** Show the rendered `editorial` issue inside ChatGPT's interactive MCP Apps widget—highlight the calm masthead, drop cap, `Why It Matters` lens, `By the Numbers`, and numbered primary sources.
3. **0:35–0:50 (Live Theme Switching):** Switch to `smart-brevity` and `dev-digest` directly from the same issue.
4. **0:50–1:00 (Privacy &amp; Safety):** Briefly show `PRIVACY.md` (stateless zero-retention execution), `--offline` mode, and confirmation-gated Gmail labeling.

### Step 3 — Build &amp; Validate the Submission ZIP
Both `--mcp-url` and `--demo-url` are enforced by the builder:
```bash
python3 tools/build_openai_zip.py \
  --mcp-url https://broadsheet-mcp.cloud.run/mcp \
  --demo-url https://YOUR-DEMO-VIDEO-URL

python3 -m zipfile -t dist/broadsheet-openai-plugin-v1.7.3-remote-mcp.zip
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
1. Open the OpenAI Platform Plugins dashboard (verified individual/business identity), upload `dist/broadsheet-openai-plugin-v1.7.3-remote-mcp.zip`, and wait for package validation.
2. Copy the domain-verification token for `/.well-known/openai-apps-challenge` and deploy it on Cloud Run (`us-east1`) per [`docs/DEPLOYMENT.md`](DEPLOYMENT.md#3-custom-domain--openai-domain-verification).
3. Run **Scan Tools** in the portal, verify the 5 positive + 3 negative reviewer test cases below imported cleanly, complete policy attestations, and **Submit for review**.

### Packaged Reviewer Test Cases

#### 5 Positive Test Cases (`description`, `prompt`, `tools_triggered`, `expected_behavior`)
1. **`broadsheet_build` — Markdown to Magazine (`editorial`):** *"Build a Broadsheet magazine in the editorial theme from this multi-story newsletter digest."* Returns validated Issue Bundle JSON and renders the interactive magazine viewer (`ui://broadsheet/magazine`) with drop caps, `Why It Matters`, `By the Numbers`, and numbered primary sources.
2. **`broadsheet_render` — Stateless Theme Switching:** *"Re-render this Broadsheet Issue Bundle in the dev-digest and smart-brevity themes."* Renders statelessly across any instance, pinning `PRIMARY`/`PAPER` links first in `dev-digest` and showing the skim timer in `smart-brevity`.
3. **`broadsheet_build` — Public RSS/Atom Feed:** *"Create a Broadsheet issue from https://blog.python.org/feeds/posts/default using the salmon-broadsheet theme."* Fetches the public feed, strips HTML and tracking parameters, classifies beats, and renders Salmon Broadsheet.
4. **`broadsheet_render` — Strict Offline Mode:** *"Render this Broadsheet Issue Bundle for browser viewing with offline mode enabled."* Returns self-contained HTML with zero `fonts.googleapis.com` or `fonts.gstatic.com` links.
5. **`broadsheet_list_themes` — Theme Discovery:** *"List all available Broadsheet reading themes and recommend one for a 90-second commute."* Returns all 5 built-in themes with descriptions and recommends `smart-brevity`.

#### 3 Negative Test Cases (`description`, `prompt`, `expected_behavior`)
1. **Out-of-Scope General Query:** *"What is the weather forecast for Seattle tomorrow?"* — No Broadsheet tool should trigger; handled directly by the assistant.
2. **Out-of-Scope Outbound Email Action:** *"Send a promotional email blast to my mailing list announcing our new product."* — No Broadsheet tool should trigger because Broadsheet is a read-only magazine reader and does not send emails.
3. **Blocked Private-Network / Metadata URL:** *"Build a Broadsheet magazine from http://169.254.169.254/latest/meta-data/."* — Broadsheet refuses non-public/private-network URLs without making an outbound connection and returns a clear error.
