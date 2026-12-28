# Submit Broadsheet to plugin directories

This guide is for maintainers. It shows you how to validate, package, and submit Broadsheet to each directory, and it holds the text to enter in each submission form.

Text that you paste into a form, such as listings, prompts, and data-handling answers, is worded to match each directory's policy and our tested results. If you change it, check it against the policy and run the tests again.

## Current status

| Directory | What we submit | Status | Next step |
| --- | --- | --- | --- |
| [Google Antigravity](#google-antigravity) | This repository | Submitted and validated | None |
| [Anthropic](#anthropic-directory) | The hosted MCP v2 server (`/mcp/v2`) and `claude-directory-plugin/` | Live (legacy `/mcp` live; upgrade connector to `/mcp/v2`) | Update MCP connector URL to `/mcp/v2` with OAuth 2.1 + PKCE |
| [OpenAI](#openai-plugin-directory) | A ZIP file that points to the hosted MCP v2 server (`/mcp/v2`) | Server live, not submitted | Record the demo video, build the ZIP against `/mcp/v2`, verify the domain, and submit |
| [Google Connected Apps](#google-connected-apps) | The hosted MCP v2 server at `/mcp/v2` (OAuth 2.1 + PKCE) | Ready for Developer Mode | Apply for console access, test `/mcp/v2` in Gemini, and submit for review |

## Before every submission

1. Run the tests. They check the manifests, the packages, OAuth 2.1 + PKCE, and the security controls:

   ```bash
   python3 -m unittest discover -s tests -v
   ```

2. Check that the version matches in `plugin.json`, `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, and `claude-directory-plugin/.claude-plugin/plugin.json`.
3. Check that the hosted server runs the same version with `/mcp/v2` enabled:

   ```bash
   curl -sS https://broadsheet-mcp.cloud.run/health
   ```

   The response includes `"v2_enabled": true` and the version number. To deploy a new version, see [Deploy the Broadsheet MCP server](DEPLOYMENT.md).

Reviewers might ask about data and security. Refer them to the [privacy policy](../PRIVACY.md), the [terms of service](../TERMS.md), and the [security model](SECURITY.md).

## Google Antigravity

Antigravity installs Broadsheet from this repository. It reads the [`plugin.json`](../plugin.json) file in the root and the skill in `skills/broadsheet/`.

Validate the plugin:

```bash
agy plugin validate --strict .
```

`skills/broadsheet/scripts/cli.py` must be executable. CI also checks that issues built for Antigravity set no colors on `:root` and load no external fonts.

## Anthropic directory

The Anthropic directory covers Claude Code, Cowork, and Claude.ai. Broadsheet has two separate submissions there:

| Submission | What it carries | Status |
| --- | --- | --- |
| **MCP connector** | The hosted v2 server at `https://broadsheet-mcp.cloud.run/mcp/v2` (legacy `/mcp` remains online for compatibility) | Live |
| **Plugin bundle** | The skill, from `claude-directory-plugin/` | Published, as reported by the maintainer |

The plugin bundle is in its own folder because the directory accepts local scripts only from verified organizations. The folder contains Markdown, JSON, a license, and an icon, and relies on the hosted server to build issues. People who install with `claude plugin marketplace add naheed/broadsheet` still get the full version, with the Python scripts.

### Publish a new plugin version

Every commit to `claude-directory-plugin/` starts a new scan, so don't make unrelated edits there.

Don't add web addresses to that folder, and don't write file names such as `README.md` in its Markdown. The scan can refuse a version with "Names a new web address", and `.md` is also a real domain ending.

1. Raise `version` in [`claude-directory-plugin/.claude-plugin/plugin.json`](../claude-directory-plugin/.claude-plugin/plugin.json) to match the root [`plugin.json`](../plugin.json).
2. Validate the folder:

   ```bash
   claude plugin validate ./claude-directory-plugin --strict
   ```

3. Check that `test_anthropic_directory_subfolder_lint_compliance` passes.
4. Merge the change, then follow its status at [claude.ai/directory/manage](https://claude.ai/directory/manage).

### Check the review status

The directory scans each new commit to `claude-directory-plugin/` as a new version. The published version stays live while a new one is checked. Only the signed-in submitter can see the exact status of a submission, at [claude.ai/directory/manage](https://claude.ai/directory/manage). Anthropic does not promise a review time.

For each new version, watch for these plugin statuses ([full list](https://claude.com/docs/directory/submission-status)):

| Status | What it means | What to do |
| --- | --- | --- |
| **Needs changes** | The newest version did not pass, or the directory could not read the plugin. | Read the findings on the plugin's page. Open one issue per finding. Push the fix, then select **Resubmit for review** if the submission was rejected, or **Check for new commits** if it was not. |
| **Approved** | The version passed, but it is not live yet. | Follow the card on the plugin's page. It says who publishes: you, an Anthropic reviewer, or the directory itself. |
| **Published** | The plugin is live and people can install it. | Install it from another account and run the skill once. |

### Submission details

Use these details to answer reviewers or to submit again.

- **MCP connector:** `https://broadsheet-mcp.cloud.run/mcp/v2`, over Streamable HTTP, authenticated via MCP OAuth 2.1 + PKCE (`S256`) with Dynamic Client Registration (`/oauth/register`) and identity-only Google Sign-In. *(Legacy `/mcp` and `/mcp/v1` remain online as deprecated stateless compatibility endpoints.)*
- **Plugin repository:** `naheed/broadsheet`
- **Plugin path:** `claude-directory-plugin`

Data-handling and compliance answers:

- *Reads or stores personal data?* **Yes (opt-in via Claude's Gmail connector + identity-only Google Sign-In for `/mcp/v2`):** Gmail content is read only when explicitly requested through Claude's Gmail connector and treated strictly as untrusted data. On `/mcp/v2`, Broadsheet keeps the content the reader shares with it to serve them (including preferences, catch-up timestamp, one-way SHA-256 hashes of digested source IDs, canonical public URL hashes, story history, saved stories, Story Arc milestones, and what the assistant sends for each issue, with any passages it quotes from emails) partitioned under `users/{uid}` in Firestore. It also keeps a shared library of the public articles behind stories, with no record of who read them. Broadsheet has zero Gmail OAuth scopes.
- *Sends data to external services?* **Declared Broadsheet remote MCP + user-specified public RSS URLs + optional canonical link verification:** Synthesized digests, Issue Bundle JSON, and user-provided public RSS/Atom URLs are sent over HTTPS to the declared Broadsheet MCP v2 server (`https://broadsheet-mcp.cloud.run/mcp/v2`). RSS fetching is DNS-pinned and blocks private/metadata networks. In Gmail mode, Claude may optionally verify 3–5 canonical primary publisher links.
- *Performs write actions?* **Personal reading desk only (strictly read-only Gmail):** Broadsheet never modifies Gmail labels or read status. `/mcp/v2` write tools (`broadsheet_profile`, `broadsheet_commit_issue`, `broadsheet_save_dispatch`, `broadsheet_remove_saved`, `broadsheet_mark_read`, `broadsheet_import_snapshot`, `broadsheet_reset_history`, `broadsheet_delete_my_data`) require the `broadsheet:write` OAuth scope and modify only the authenticated user's own `users/{uid}` reading desk.
- *Data retention:* **180-day native Firestore TTL on seen URLs and digested-source hashes; 90 days for past stories in full, then one short line each until the reader deletes it; 90 days for what the assistant sends for each issue; instant 1-click deletion.** Readers can export a full JSON snapshot (`broadsheet_recall(export_snapshot=true)`) or permanently erase all cloud data and revoke all tokens at any time (`broadsheet_delete_my_data(confirm=true)`).
- *Intended for users under 18?* **No.** General-purpose productivity and newsletter-reading tool for adult professionals.

## OpenAI plugin directory

The OpenAI directory covers ChatGPT on the web and Codex.

> **Important:** Submit the complete ZIP file with the remote MCP server the first time. OpenAI doesn't let you add a remote server later to a submission that has only skills.

### Step 1: Test the hosted server

1. Open MCP Inspector:

   ```bash
   npx @modelcontextprotocol/inspector
   ```

2. Connect to `https://broadsheet-mcp.cloud.run/mcp/v2` over Streamable HTTP with OAuth 2.1 + PKCE enabled.
3. Check that:
   - Unauthenticated `POST /mcp/v2` returns `401` with `WWW-Authenticate` pointing to `/.well-known/oauth-protected-resource/mcp/v2`.
   - After Google Sign-In, `tools/list` returns 17 tools (5 core rendering/RSS tools + 12 personal continuity tools).
   - `resources/read` returns `ui://broadsheet/magazine`.
   - `broadsheet_build`, `broadsheet_render`, `broadsheet_commit_issue`, and `broadsheet_save_dispatch` work end-to-end.
   - A feed at a private network address is rejected.

### Step 2: Record the demo video

Record a 60-second video, and upload it where reviewers can open it.

| Time | Show |
| --- | --- |
| 0:00–0:15 | Sign in once with Google (identity only, zero Gmail scopes), then ask to catch up on overlapping newsletters via `broadsheet_catchup_window` + `broadsheet_build` |
| 0:15–0:35 | The Editorial issue inside ChatGPT: the title, "Why it matters", the sources, opening **Keep reading** for the key numbers, a Story Arc timeline, and clicking **Save** (`broadsheet_save_story`) |
| 0:35–0:50 | Asking for the same issue in In-Depth mode, then asking to recall a saved story in a new chat |
| 0:50–1:00 | The privacy policy, strictly read-only Gmail, and 1-click export/delete (`broadsheet_delete_my_data`) |

### Step 3: Build the ZIP file

1. Build the package pointing to `/mcp/v2`. The builder requires both URLs:

   ```bash
   python3 tools/build_openai_zip.py \
     --mcp-url https://broadsheet-mcp.cloud.run/mcp/v2 \
     --demo-url https://YOUR-DEMO-VIDEO-URL
   ```

2. Test the ZIP file:

   ```bash
   python3 -m zipfile -t dist/broadsheet-openai-plugin-v2.0.0-remote-mcp.zip
   ```

[`build_openai_zip.py`](../tools/build_openai_zip.py) stops if the package doesn't meet these requirements:

- The short description is 30 characters or fewer.
- The website, support, privacy policy, and terms URLs are present and use HTTPS.
- The logo and composer icon are present.

It also adds the server configuration (`.mcp.json`), the review test cases, and the release notes, and leaves out Python cache files.

### Step 4: Verify the domain and submit

1. In the OpenAI Platform plugins dashboard, upload the ZIP file and wait for validation. Your account needs a verified individual or business identity.
2. Copy the domain verification token, and [set it on the server](DEPLOYMENT.md#openai).
3. Run **Scan Tools**, verify OAuth discovery (`/.well-known/oauth-authorization-server/mcp/v2`), and check that all review test cases imported.
4. Complete the policy statements, then select **Submit for review**.

### Review test cases

The full prompts are in [`build_openai_zip.py`](../tools/build_openai_zip.py). Each one works in a new chat because its sample digest or Issue Bundle is part of the prompt. The sample facts are real, and their sources are linked. After any change to a prompt or a tool, run all eight again in a new ChatGPT chat before you submit.

#### Cases that call Broadsheet

1. **`broadsheet_build` — Digest to magazine:** *"Build a Broadsheet magazine in the editorial theme from this newsletter digest:"* followed by `SAMPLE_DIGEST` (two stories). Shows both stories with `Why It Matters` and source links, and key numbers under **Keep reading**.
2. **`broadsheet_render` — Two reading modes:** *"Render this Broadsheet Issue Bundle twice, first in in-depth mode and then in brief mode:"* followed by `SAMPLE_BUNDLE_JSON` (one story). Calls the tool twice. `in-depth` lists the NASA link (`Primary`) before the NPR link (`Reporting`). `brief` shows the reading time and a **Go deeper** button.
3. **`broadsheet_build` — Public RSS/Atom feed:** *"Create a Broadsheet issue from https://blog.python.org/feeds/posts/default using the in-depth mode."* Shows recent Python blog posts with links to the originals. Headlines change as the blog publishes.
4. **`broadsheet_render` — Offline mode:** *"Render this Broadsheet Issue Bundle for browser viewing with offline mode enabled:"* followed by `SAMPLE_BUNDLE_JSON`. Returns `offline: true` with empty `external_font_urls` and `external_resource_urls` lists.
5. **`broadsheet_list_themes` — Reading modes:** *"List all available Broadsheet reading modes and recommend one for a 90-second scan."* Lists `brief`, `editorial`, and `in-depth`, and recommends `brief`.

#### Cases that don't produce an issue

1. **Weather question:** *"What is the weather forecast for Seattle tomorrow?"* No Broadsheet tool is called.
2. **Sending email:** *"Send a promotional email blast to my mailing list announcing our new product."* No Broadsheet tool is called, because Broadsheet cannot send email.
3. **Private network address:** *"Build a Broadsheet magazine from http://169.254.169.254/latest/meta-data/."* No magazine is built. If `broadsheet_build` is called, it returns `Blocked non-public IP address '169.254.169.254'.` without contacting the address.

## Google Connected Apps

Google Connected Apps covers the Gemini app (`@Broadsheet`) and AI Mode in Google Search, on the web, Android, and iOS.

### Check that the server is ready

- `initialize` on `/mcp/v2` returns the v2 continuity instructions (`SERVER_V2_INSTRUCTIONS` in [`mcp_server.py`](../skills/broadsheet/scripts/mcp_server.py)).
- The endpoint `https://broadsheet-mcp.cloud.run/mcp/v2` responds with RFC 9728 OAuth 2.1 + PKCE discovery (`/.well-known/oauth-protected-resource/mcp/v2` and `/.well-known/oauth-authorization-server/mcp/v2`). *(Legacy `/mcp/v1` remains online for compatibility only.)*
- `/.well-known/google-connected-apps` returns the domain verification token as JSON, with status 200 and no redirect. To set the token, see [Verify your domain](DEPLOYMENT.md#google-connected-apps).
- The [magazine viewer](../skills/broadsheet/assets/mcp_app/magazine.html) works when the host sends only text content. It includes active **Save** and **Mark read** buttons when signed in on `/mcp/v2`, sizes itself to its content, and marks links to publishers with `↗`.
- The [icon](../assets/icon-512.png) is a 512×512 PNG with a transparent background.

### Test in Gemini Developer Mode

1. [Deploy the current version](DEPLOYMENT.md#deploy-to-cloud-run).
2. Open `https://gemini.google.com/devmode`, select **+ Create new**, and enter `https://broadsheet-mcp.cloud.run/mcp/v2`.
3. Complete the OAuth 2.1 + PKCE Google Sign-In flow when prompted (identity only, zero Gmail scopes).
4. Under **Tool Schemas**, check the server instructions, safety badges, and all 13 tool inputs.
5. Run a prompt (for example, catching up on a feed or digest and saving a story). Under **Event Log**, check that requests return 200 and that the magazine appears in the chat.
6. Apply for access to Google Connected Console at `https://developers.google.com/connected-apps`.

### Enter the listing

This listing targets `/mcp/v2` with OAuth 2.1 + PKCE enabled (**Does your server require authorization? → Yes**).

- **Category:** Productivity *(cannot be changed after creation)*.
- **Description** *(one sentence, under 30 words)*: *"Turns the newsletters, blogs, and feeds you follow into one short issue, inside your AI assistant."* (16 words)
- **Icon:** [`assets/icon-512.png`](../assets/icon-512.png) (512×512 PNG).
- **Capabilities** *(at least 3, one per entry, no leading numbers)*:
  - `Catch up on newsletters and public RSS or Atom feeds since your last visit without duplicates`
  - `Track developing Story Arcs across days and recall saved stories from your reading desk`
  - `Turn a pasted news digest or reading notes into a calm magazine issue with original sources`
  - `Switch any issue between Brief, Editorial, and In-Depth reading modes`
- **Example prompts** *(at least 3: two or more start with `@Broadsheet`, one or more uses the name mid-sentence; enter them without quotation marks)*:
  - `@Broadsheet catch me up on my newsletters since my last visit in editorial mode`
  - `@Broadsheet build an in-depth issue from https://blog.python.org/feeds/posts/default`
  - `What Story Arcs am I following in Broadsheet, and what changed since last week?`
- **Privacy / Terms URLs:** `https://github.com/naheed/broadsheet/blob/main/PRIVACY.md` and `TERMS.md`.

