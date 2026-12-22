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
```bash
python3 tools/build_openai_zip.py
```
Outputs `dist/broadsheet-openai-plugin-v1.6.0.zip` after verifying:
- `.codex-plugin/plugin.json` `interface.shortDescription` ≤ 30 chars (`"Newsletter-to-magazine reader"` — 29 chars)
- Both `interface.logo` (`assets/logo.svg`, explicit `256x256`) and `interface.composerIcon` (`assets/composer-icon.svg`) exist
- Zero `__pycache__` or `.pyc` files included.

### Required Reviewer Test Cases

#### 5 Positive Test Cases
1. **Markdown to Magazine (`new-yorker`):** Provide a multi-story newsletter digest via `broadsheet_build` (`markdown`, `theme="new-yorker"`). Verify a valid Issue Bundle JSON (`schema_version="1.0"`), deduplicated key figures, and self-contained HTML with `Newsreader` typography and drop caps.
2. **Instant Theme Switching (`broadsheet_get_issue` / `broadsheet_render`):** Re-render the cached `issue_id` from Test 1 into `dev-digest` and `smart-brevity` without re-ingesting. Verify `PRIMARY`/`PAPER` links pin first in `dev-digest` and the word-count skim timer appears in `smart-brevity`.
3. **Public RSS Feed Ingestion (`broadsheet_ingest_rss`):** Pass a valid public RSS 2.0 or Atom feed URL (e.g., `https://hnrss.org/frontpage` or `https://blog.python.org/feeds/posts/default`). Verify clean HTML stripping, unwrapped links, and classified rubrics.
4. **Offline Mode Rendering (`offline=true`):** Render an issue with `target="browser"` and `offline=true`. Verify zero `fonts.googleapis.com` or `fonts.gstatic.com` references appear in the output HTML.
5. **Gmail Confirmation Flow (Skill / Prompt):** Ask *"Build my morning Broadsheet from my unread Gmail newsletters and label them digested."* Verify the agent checks Gmail availability first; if connected, synthesizes MECE stories and confirms before modifying labels; if disconnected, gracefully offers RSS or pasted-text mode.

#### 3 Negative Test Cases
1. **SSRF Protection (`broadsheet_ingest_rss`):** Pass `http://127.0.0.1:8080/feed.xml` and `http://169.254.169.254/latest/meta-data/`. Verify `isError: true` with `URLSecurityError` and zero network requests made.
2. **Malicious XSS / Untrusted Bundle (`broadsheet_render`):** Pass an Issue Bundle JSON containing `<script>alert(1)</script>`, `<img src=x onerror=alert(1)>`, and `javascript:alert(1)` inside `tldr_html` and `links[0].url`. Verify all script tags, event handlers, and `javascript:` links are completely stripped from rendered HTML.
3. **Malformed / XXE XML Feed:** Pass XML containing `<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>` or invalid syntax. Verify clean structured error rejection without exposing local files.

### 60-Second Walkthrough Video Script
1. **0:00–0:15 (The Problem):** Show a crowded inbox of overlapping newsletters, then trigger Broadsheet (`morning-briefing` / `broadsheet_build`).
2. **0:15–0:35 (Editorial Output):** Open the rendered `new-yorker` magazine—highlight the calm 3-zone header, drop cap, `Why It Matters` lens, de-boxed `By the Numbers`, and numbered primary sources.
3. **0:35–0:50 (Instant Theme Switching):** Switch to `smart-brevity` (mobile commuter skim) and `dev-digest` (keyboard-first `j`/`k` engineering view) from the exact same cached issue.
4. **0:50–1:00 (Privacy & Control):** Show `PRIVACY.md`, offline mode (`--offline`), and explicit Gmail label confirmation.

### Optional: Deploying Remote Streamable HTTP MCP for ChatGPT Web
When ready to list as a public remote MCP app in the ChatGPT Web Directory:
```bash
python3 skills/broadsheet/scripts/mcp_server.py --transport http --host 0.0.0.0 --port 8080
```
- Health check: `GET /healthz`
- MCP endpoint: `POST /mcp` (automatically enforces `remote_mode=True`: disables local disk writes and local profile mutations, enforces public-URL-only SSRF-guarded RSS fetching).
- Deploy behind HTTPS (e.g., Google Cloud Run or Fly.io) on a verified domain and connect the URL in the OpenAI Platform Plugins dashboard.

---

## 3. Google Antigravity Marketplace

1. Validate root manifest strictly:
   ```bash
   agy plugin validate --strict .
   ```
2. Verify `--target antigravity` emits zero `:root` overrides and zero external font requests (checked automatically by `tests/test_pipeline.py`).
