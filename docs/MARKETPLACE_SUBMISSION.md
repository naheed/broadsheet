# Marketplace Submission Playbook (Anthropic, OpenAI & Google Antigravity)

This playbook documents everything required to validate, test, and submit **Broadsheet** to all three major agent ecosystems.

---

## 1. Anthropic Plugin Directory (`claude.ai/directory/manage`)

Covers **Claude Code**, **Cowork**, and **claude.ai**.

### Pre-Submission Checks
1. Run local strict validation from the parent directory of your clone:
   ```bash
   claude plugin validate ./broadsheet --strict
   ```
2. Verify in an empty directory in Claude Code (and Cowork) that:
   - `skills/broadsheet/SKILL.md` triggers naturally on *"turn my newsletters into a morning Broadsheet"*
   - RSS ingestion, Markdown ingestion, `--target browser`, and `--target browser --offline` all succeed with zero third-party pip packages.
3. Confirm [`.claude-plugin/plugin.json`](../.claude-plugin/plugin.json) version is bumped for each release.

### Portal Submission Steps (`https://claude.ai/directory/manage`)
1. Click **Submit new** → **Plugin bundle** → enter `naheed/broadsheet` (leave plugin path empty since `.claude-plugin/plugin.json` is at repo root).
2. Click **Validate** and verify zero blocking findings.
3. **Listing Scope Note:** The Claude Plugin Bundle ships the **Agent Skill + zero-dependency Python CLI** (there is no `.mcp.json` bundled in the plugin repo). Describe the Skill & CLI in the Plugin Bundle listing—if you also want to list the live Cloud Run server (`https://broadsheet-mcp.cloud.run/mcp`), submit it separately as an **MCP connector** in the same portal.
4. **Data Handling Answers (match [`PRIVACY.md`](../PRIVACY.md)):**
   - *Does the plugin read or store personal data?* **Yes (opt-in, via host connector / local profile):** When the user explicitly asks to process Gmail via Claude's connected Gmail integration, email text is processed inside Claude's session (treated strictly as untrusted data); non-sensitive display/feed preferences (`publication`, `theme`, `rss_feeds`, optional query/label names) can be saved locally to `~/.config/broadsheet/profile.json` in local environments (`claude.ai`/Cowork cloud sandboxes are ephemeral). No credentials or email bodies are stored.
   - *Does the plugin send data to services other than declared connectors?* **User-specified public feeds, optional article verification, & optional browser fonts:** When RSS or Gemini Share modes are used, Python scripts make DNS-pinned SSRF-validated HTTP(S) GET requests strictly to user-provided public URLs. In Gmail mode, `SKILL.md` may optionally ask Claude to verify 3–5 canonical primary article links (stripping tracking parameters first). Python link unwrapping (`core/urls.py`) is 100% offline string parsing. In `--target browser` mode, rendered HTML loads Google Fonts (`Newsreader`, `Inter`, `JetBrains Mono`) unless `--offline` is passed. Zero data or telemetry is sent to any developer-operated server.
   - *Does the plugin perform write actions?* **Local files + confirmation-gated Gmail labels:** Writes rendered HTML/JSON to user-chosen paths, optional local `~/.config/broadsheet/profile.json`, and asks for explicit user confirmation before modifying Gmail labels or read state.
   - *Data retention:* **Zero developer retention.** Local profiles and exported HTML files live strictly on the user's device (or ephemeral Claude sandbox) and can be deleted by the user anytime.
   - *Intended for users under 18?* **No.** Broadsheet is a general-purpose productivity & editorial reading tool intended for adult professionals and newsletter readers.
5. Complete Compliance acknowledgements, submit for review, and click **Publish** once approved.

---

## 2. OpenAI Plugin Directory (Codex & ChatGPT)

### Build & Validate the Submission ZIP
For a public remote MCP submission (required for ChatGPT + Codex directory distribution; note that OpenAI does not allow adding an MCP server later to a skills-only submission), build with **both** your live HTTPS MCP URL and your recorded demo URL:
```bash
python3 tools/build_openai_zip.py \
  --mcp-url https://YOUR-DOMAIN/mcp \
  --demo-url https://YOUR-DEMO-VIDEO-URL
```
Outputs `dist/broadsheet-openai-plugin-v1.7.2-remote-mcp.zip` after verifying:
- `.codex-plugin/plugin.json` `interface.shortDescription` ≤ 30 chars (`"Newsletter-to-magazine reader"` — 29 chars)
- All four required HTTPS listing URLs (`websiteURL`, `supportURL`, `privacyPolicyURL`, `termsOfServiceURL`)
- Both `interface.logo` (`assets/logo.svg`, `256x256`) and `interface.composerIcon` (`assets/composer-icon.svg`) exist
- `.mcp.json` is generated and linked via `"mcpServers": "./.mcp.json"`
- `extensions.com.openai.review` packages all 5 positive + 3 negative test cases, annotation justifications, commerce declaration, and `demo_recording_url`
- Zero `__pycache__` or `.pyc` files included.

Verify the archive and inspect the live endpoint with **MCP Inspector** (`npx @modelcontextprotocol/inspector`) before connecting it in the OpenAI submission portal:
```bash
python3 -m zipfile -t dist/broadsheet-openai-plugin-v1.7.2-remote-mcp.zip
```

### Required Reviewer Test Cases

#### 5 Positive Test Cases
1. **Markdown to Magazine (`editorial`):** Provide a multi-story newsletter digest via `broadsheet_build` (`markdown`, `theme="editorial"`). Verify a valid Issue Bundle JSON (`schema_version="1.0"`), deduplicated key figures, and interactive MCP Apps rendering (`ui://broadsheet/magazine`) with drop caps and primary sources.
2. **Stateless Theme Switching (`broadsheet_render` / MCP Apps UI):** Switch themes live inside the interactive magazine viewer OR pass the returned `bundle` into `broadsheet_render(bundle=..., theme="dev-digest")` and `theme="smart-brevity"` statelessly across any instance. Verify `PRIMARY`/`PAPER` links pin first in `dev-digest` and the word-count skim timer appears in `smart-brevity`.
3. **Public RSS Feed Ingestion (`broadsheet_ingest_rss`):** Pass a valid public RSS 2.0 or Atom feed URL (e.g., `https://blog.python.org/feeds/posts/default`). Verify clean HTML stripping, offline link unwrapping, and classified rubrics.
4. **Offline Mode Rendering (`offline=true`):** Render an issue with `target="browser"` and `offline=true`. Verify zero `fonts.googleapis.com` or `fonts.gstatic.com` references appear in the output HTML.
5. **Theme Discovery (`broadsheet_list_themes`):** Ask which themes are available and verify all 5 built-in themes (`editorial`, `smart-brevity`, `salmon-broadsheet`, `minimal-brief`, `dev-digest`) return accurate metadata.

#### 3 Negative Test Cases
1. **SSRF Protection (`broadsheet_ingest_rss`):** Pass `http://127.0.0.1:8080/feed.xml` and `http://169.254.169.254/latest/meta-data/`. Verify `isError: true` with `URLSecurityError` and zero network requests made.
2. **Malicious XSS / Untrusted Bundle (`broadsheet_render`):** Pass an Issue Bundle JSON containing `<script>alert(1)</script>`, `<img src=x onerror=alert(1)>`, crafted `story_number`, and `javascript:alert(1)`. Verify all scripts, event handlers, non-integer numbers, and `javascript:` links are stripped.
3. **Malformed / XXE XML Feed & Missing Args:** Pass XML containing `<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>` or call `broadsheet_build` with neither `markdown` nor `rss_urls`. Verify clean structured error rejection without exposing local files.

### 60-Second Walkthrough Video Script
1. **0:00–0:15 (The Problem):** Show a crowded inbox of overlapping newsletters, then trigger Broadsheet (`broadsheet_build`).
2. **0:15–0:35 (Editorial Output):** Show the rendered `editorial` magazine inside the interactive viewer—highlight the calm 3-zone header, drop cap, `Why It Matters` lens, de-boxed `By the Numbers`, and numbered primary sources.
3. **0:35–0:50 (Instant Theme Switching):** Switch to `smart-brevity` and `dev-digest` live from the exact same issue.
4. **0:50–1:00 (Privacy & Control):** Show `PRIVACY.md`, stateless zero-retention remote execution, offline mode (`--offline`), and explicit Gmail label confirmation.

### Deploying Remote Streamable HTTP MCP for ChatGPT Web
See [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) for the 10-second scale-to-zero Cloud Run deployment command (`us-east1`), `/health` check, custom domain mapping, and OpenAI `BROADSHEET_VERIFY_PATH` / `BROADSHEET_VERIFY_TOKEN` domain verification.

---

## 3. Google Antigravity Marketplace

1. Validate root manifest strictly:
   ```bash
   agy plugin validate --strict .
   ```
2. Verify `--target antigravity` emits zero `:root` overrides and zero external font requests (checked automatically by `tests/test_pipeline.py`).
