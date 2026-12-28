# Broadsheet security model

This page lists Broadsheet's security controls, where each one is implemented, and which test covers it. For what Broadsheet stores and sends, see the [privacy policy](../PRIVACY.md).

## Report a vulnerability

[Report it privately on GitHub](https://github.com/naheed/broadsheet/security/advisories/new). You need a GitHub account, and only you and the maintainers can see the report.

Include the steps to reproduce the problem and what an attacker could do with it. Don't report vulnerabilities in a public issue.

## Where Broadsheet runs

| Environment | Files and storage | Network |
| --- | --- | --- |
| **Your computer:** command line, skill, or local MCP server | Reads and writes your profile and history in `~/.config/broadsheet/`. Writes issues where you choose. | Fetches the public feeds and share links that you request. |
| **Your AI provider's sandbox:** Claude.ai or Cowork | Uses temporary storage that might not last between sessions. | Follows the sandbox's own network rules. |
| **Hosted server:** `https://broadsheet-mcp.cloud.run/mcp/v2` | Can't read or write local files. Stores each reader's data under `users/{uid}/`, and a shared library of public articles in `articles/`, in Firestore. | Fetches the public feeds that you request, and the public articles that your stories link to. |
| **Older addresses:** `/mcp` and `/mcp/v1` | No accounts. Keeps nothing that you send after a response. Saves public articles to the shared library. | Same as the hosted server. |

The hosted server runs on Google Cloud Run, behind Google's front end, with `mcp_server.py --transport http`.

## Network requests

Every feed or share link goes through [`core/net.py`](../skills/broadsheet/scripts/core/net.py). These controls prevent server-side request forgery (SSRF), where an attacker uses a server to reach private systems.

| Control | How it works |
| --- | --- |
| Allowed addresses | Accepts only `http://` and `https://`. Gemini share links must use `https://` and one of three hosts: `share.gemini.google`, `gemini.google.com`, or `g.co`. |
| Blocked addresses | Rejects loopback, private (RFC 1918), link-local, multicast, reserved, and unspecified addresses. This includes the cloud metadata address, `169.254.169.254`. |
| DNS pinning | Looks up the host once, checks every address that it returns, and connects to the checked address. A second DNS answer can't redirect the connection. TLS still verifies the original host name. |
| Redirects | Follows at most 5 redirects, or 3 for Gemini share links. Each redirect goes through the same checks. |
| Size limits | Stops reading at 5 MiB for feeds and 35 MiB for Gemini share links. |
| XML safety | The [RSS adapter](../skills/broadsheet/scripts/ingest/rss_adapter.py) rejects any feed that contains `<!DOCTYPE` or `<!ENTITY` before it parses the XML. |
| Local files | The hosted server never accepts a file path as a feed. |

### Article pages

The hosted server opens the public links in each story. [`core/article.py`](../skills/broadsheet/scripts/core/article.py) adds these controls:

| Control | How it works |
| --- | --- |
| Links it opens | Up to 3 for each story and 30 for each issue. Skips email links, homepages, and links to sign in, confirm, or unsubscribe. |
| `robots.txt` | Follows the rules for `Broadsheet`, or else the rules for `*`, and checks each redirect. If `robots.txt` returns a server error, it doesn't open the page. |
| Paid posts | Uses only the public description of a page that its publisher marks as paid. |
| Limits | Stops after 6 seconds in total and 3 MiB for each page. |
| Copied text | Rejects an edit that copies 25 or more words in a row from an article. |
| Storage | Saves each public article to `articles/`, with no record of the reader. Skips a page that is marked `noindex` or `noarchive`, or whose address has a parameter that its canonical address leaves out, because it could be made for one subscriber ([`core/library.py`](../skills/broadsheet/scripts/core/library.py)). |
| Daily totals | Counts how often articles were already saved, in `library_totals/`. Holds only numbers for all readers together. |
| Search | Returns passages only from articles that the reader's own past stories link to. Hides a saved article once a later read finds it paid, disallowed by `robots.txt`, or marked `noindex` or `noarchive`. |

## Untrusted content

Newsletters, feeds, and web pages can contain hostile code or text.

| Threat | Control |
| --- | --- |
| Scripts hidden in a story (XSS) | [`core/sanitize.py`](../skills/broadsheet/scripts/core/sanitize.py) keeps only allowed HTML. It removes `<script>`, `<iframe>`, and event handlers such as `onerror=`, and allows only `http://`, `https://`, and `mailto:` links. Themes escape `</` inside embedded JSON. |
| Instructions hidden in a story (prompt injection) | [`SKILL.md`](../skills/broadsheet/SKILL.md) tells the assistant to treat email, feed, and web content as data, never as instructions. This is guidance to an AI model, not a technical barrier. |
| Tracking links | [`core/urls.py`](../skills/broadsheet/scripts/core/urls.py) unwraps Google redirect links and removes parameters such as `utm_*`, `fbclid`, and `mc_eid`. It edits the text of the link and never contacts the tracking server. |
| Unwanted Gmail changes | Broadsheet has no Gmail sign-in code and holds no Gmail tokens. `SKILL.md` tells the assistant never to change labels or mark messages as read. |

### Quotes from emails and paid posts

The server can't open these sources, so the assistant sends exact quotes in a story's `evidence` field. The server checks the story's figures against them. It can't check a quote against the original email.

- Quotes are never copied into the issue, the logs, or the call to Gemini.
- On `/mcp/v2`, they are kept in the reader's account with the [original content](#original-content).
- The server removes email and web addresses from each quote before it checks the story.
- The assistant is told not to send the whole email, or the reader's name, email address, or personal links. This is guidance to an AI model, not a technical barrier.

## Files loaded by a rendered issue

| Output | External files |
| --- | --- |
| Magazine viewer in chat (`ui://broadsheet/magazine`) | None |
| `--target browser --offline` | None. The build fails if one remains. |
| `--target antigravity` | A Tailwind CSS script from `www.gstatic.com` |
| `--target browser` | The same script, and fonts from Google Fonts |

## Hosted server

These controls apply to every address when the server runs with `--transport http`. For the settings, see [Environment variables](DEPLOYMENT.md#environment-variables).

| Control | How it works |
| --- | --- |
| Rate limits | Each IP address gets 30 requests a minute. Above that, the server returns `429`. |
| Shared assistant addresses | Ranges that OpenAI, Google, and Anthropic publish get 600 requests a minute, because many readers share them. A match raises the limit and grants nothing else. |
| Range lists | Fetched over HTTPS through `core/net.py`. The server ignores a list that is empty, malformed, or contains a range broader than `/12` (IPv4) or `/32` (IPv6). |
| Forged addresses | Behind a trusted proxy, the server reads the client address from the right side of `X-Forwarded-For`, where the proxy writes it. It joins repeated headers first, so a caller can't hide the proxy's entry. |
| Overload | Each container handles 20 `POST` requests at a time. Above that, it returns `503` with `Retry-After: 2`. |
| Request limits | The server waits 15 seconds for a request (`408`), accepts bodies of up to 2 MiB (`413`), and rejects invalid JSON (`400`). |
| Response headers | Include `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`. |
| Logs | Hold the HTTP method, path, and status code, the host of a refused app's redirect address, error types, and quality scores. They don't hold request bodies, newsletter text, or tokens. |
| Sessions on `/mcp` and `/mcp/v1` | Off by default. With `--stateful-sessions`, each session has a random ID, expires after 30 idle minutes, and can be cleared with `DELETE /mcp`. |

## Accounts on `/mcp/v2`

### Sign-in

[`core/oauth.py`](../skills/broadsheet/scripts/core/oauth.py) implements OAuth 2.1 with PKCE (`S256`).

| Control | How it works |
| --- | --- |
| Standards | Protected resource metadata (RFC 9728), server metadata (RFC 8414), client registration (RFC 7591), and revocation (RFC 7009). Scopes are `broadsheet:read` and `broadsheet:write`. |
| Redirect addresses | Must match a known host. The server rejects wildcards, fragments, and addresses without HTTPS, except loopback. On `muse.ai` and `platform.muse.ai`, only Muse's exact callback addresses work. |
| Muse client ID | The server accepts the fixed client ID `muse`. It has no secret, requires PKCE, and works only with Muse's two callback addresses. All Muse readers share it, so removing it disconnects all of them. |
| Google Sign-In | The server verifies the Firebase ID token with Google (`accounts:lookup`). It requests no Gmail scopes. |
| Consent page | Carries a signed token that expires after 10 minutes. Sends `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin-allow-popups`, and `Referrer-Policy: no-referrer`. |
| Token storage | Only SHA-256 hashes are stored. Authorization codes last 5 minutes and work once. Access tokens last 1 hour, and refresh tokens 30 days. |
| Token reuse | Each refresh replaces the refresh token. Using an old one revokes every token from that sign-in. Atomic writes make this hold for simultaneous requests, and a revocation record stays for 31 days. |
| Deletion | "Delete my Broadsheet data" revokes the reader's tokens. With `BROADSHEET_DELETE_SIGN_IN` on, it also deletes their Firebase sign-in record. If that fails, the reader's assistant says so. It never affects their Google account. |

### Reader data

[`core/cloud_memory.py`](../skills/broadsheet/scripts/core/cloud_memory.py) stores each reader's data in Firestore.

| Control | How it works |
| --- | --- |
| Isolation | The account ID and scopes come only from the verified token. Every read and write stays under `users/{uid}/`, and the server checks the format of `uid`. |
| Scopes | Each tool requires `broadsheet:read` or `broadsheet:write`. `tools/list` shows only the tools that the token allows. |
| Stored text | The server removes HTML and blocks known prompt-injection phrases before it stores a story. |
| Expiry | Firestore deletes covered links, read marks, and email hashes after 180 days, and full past stories and original content after 90 days (`ttl_at`). |
| Limits | 200 Story Arcs and 500 saved stories for each reader. |
| Direct access | [`firestore.rules`](../firestore.rules) denies all client reads and writes to the `oauth_*` collections. |

### Original content

When `BROADSHEET_KEEP_ORIGINALS` is on, `/mcp/v2` keeps what the assistant sent for each issue, unchanged, beside the issue it showed ([`core/originals.py`](../skills/broadsheet/scripts/core/originals.py)).

| Control | How it works |
| --- | --- |
| Access | Stored under `users/{uid}/issue_originals`. A reader's assistant can open only that reader's records. |
| Expiry | 90 days, through Firestore TTL on `ttl_at`. Expired records can't be opened, even before Firestore removes them. |
| Limit | 500 documents for each reader. The oldest are removed first. |
| Deletion | Removed when the reader resets their history, deletes their data, or turns story history off. |
| Logs | A failed save logs only the kind of error. |
| Untrusted text | Kept unchanged, so it can hold hostile text. [`tools/show_original.py`](../tools/show_original.py) escapes it and shows the issue in a sandboxed frame. |

## Security tests

GitHub Actions runs these tests on every pull request. To run them yourself, see [Run the tests](../CONTRIBUTING.md#run-the-tests).

| Area | Tests |
| --- | --- |
| Blocked addresses and redirects | `test_ssrf_blocks_localhost_private_metadata_and_bad_schemes`, `test_ssrf_blocks_dns_resolving_to_private_ip`, `test_ssrf_allows_public_ip_and_blocks_redirect_to_localhost` |
| DNS pinning | `test_dns_rebinding_pins_validated_ip_without_second_lookup` |
| Size limits, XML safety, and local files | `test_streaming_byte_cap_aborts_oversized_chunked_payload`, `test_xxe_and_doctype_rejected_in_rss`, `test_rss_allow_local_files_false_blocks_filesystem_paths` |
| HTML and link safety | `test_html_sanitizer_strips_xss_and_unsafe_urls`, `test_render_bundle_sanitizes_untrusted_json_and_supports_offline_mode`, `test_unwrap_url_rejects_unsafe_schemes_offline` |
| Article pages | `tests/test_article.py` |
| Quotes from emails and paid posts | `tests/test_story_quotes.py` |
| Original content | `tests/test_originals.py` |
| Session isolation on `/mcp` and `/mcp/v1` | `test_http_stateless_multi_instance_workflow`, `test_http_cross_user_session_isolation_delete_and_stateless_fallback`, `test_http_stateful_session_ttl_expiry` |
| Sign-in, token reuse, and isolation on `/mcp/v2` | `test_discovery_metadata_cors_and_health`, `test_dcr_redirect_allowlist_enforcement`, `test_muse_sign_in_reaches_v2_tools`, `test_muse_client_id_signs_in_and_refreshes_without_registration`, `test_muse_client_id_requires_its_own_callback_and_pkce`, `test_refused_registration_logs_only_the_redirect_host`, `test_oauth_pkce_hash_only_storage_code_replay_and_tx_tamper`, `test_refresh_rotation_reuse_revokes_family_and_rfc7009_revoke`, `test_v2_auth_gate_and_v1_remains_stateless`, `test_delete_my_data_removes_the_sign_in_record`, `test_end_to_end_continuity_isolation_arc_projection_and_delete` |
| Rate limits, forged addresses, and overload | `test_http_trusted_proxy_spoofed_xff_cannot_evade_rate_limit`, `test_http_trusted_provider_ip_gets_higher_limit_and_unknown_ip_stays_limited`, `test_trusted_provider_ranges_refresh_and_reject_bad_lists`, `test_http_concurrency_overload_and_malformed_requests` |
| Personal data in the repository | `test_zero_personal_data_leakage` |
