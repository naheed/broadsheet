# Broadsheet security model

This document describes the security controls in Broadsheet, where each one is implemented, and which test covers it. For what Broadsheet stores and sends, see the [privacy policy](../PRIVACY.md).

## Report a vulnerability

[Report it privately on GitHub](https://github.com/naheed/broadsheet/security/advisories/new). You need a GitHub account, and only you and the maintainers can see the report.

Include the steps to reproduce the problem and what an attacker could do with it. Don't report vulnerabilities in a public issue.

## Where Broadsheet runs

What Broadsheet can reach depends on where it runs.

| Environment | Files | Network |
| --- | --- | --- |
| **Your computer:** command line, skill, or local MCP server | Reads and writes your profile and reading memory in `~/.config/broadsheet/`. Writes issues where you choose. | Fetches the public feeds and share links that you request. |
| **Your AI provider's sandbox:** Claude.ai or Cowork | Uses temporary storage that might not last between sessions. | Follows the sandbox's own network rules. |
| **Hosted HTTP server (primary):** `https://broadsheet-mcp.cloud.run/mcp/v2` | Can't read or write local files. Stores the signed-in reader's partitioned reading desk (`users/{uid}/...`) and a shared library of public articles (`articles/`) in Firestore. | Fetches the public feeds that you request, and the public articles that your stories link to. |
| **Legacy stateless endpoints:** `/mcp` and `/mcp/v1` | Can't read or write local files. Keeps no content that you send after a response. Saves public articles to the shared library. | Fetches the public feeds that you request, and the public articles that your stories link to. |

The hosted server runs on Google Cloud Run, behind Google's front end, with `mcp_server.py --transport http`.

## Network requests

Every feed or share link that the scripts fetch goes through [`core/net.py`](../skills/broadsheet/scripts/core/net.py). These controls prevent server-side request forgery (SSRF), where an attacker uses a server to reach private systems.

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

When it builds an issue, the hosted server opens the public links in each story. [`core/article.py`](../skills/broadsheet/scripts/core/article.py) adds these controls:

| Control | How it works |
| --- | --- |
| Links it opens | Up to 3 for each story and 30 for each issue. It skips email links, homepages, and links to sign in, confirm, or unsubscribe. |
| `robots.txt` | Follows the rules for `Broadsheet`, or else the rules for `*`. It checks each redirect too. If `robots.txt` returns a server error, it doesn't open the page. |
| Paid posts | When a publisher marks a page as paid, uses only its public description. |
| Limits | Stops after 6 seconds in total and 3 MiB for each page. |
| Copied text | Rejects an edit that copies 25 or more words in a row from an article. |
| Storage | Saves each public article to `articles/` in Firestore, with no record of the reader. Skips a page that is marked `noindex` or `noarchive`, or whose address has a parameter that its canonical address leaves out, because it could be made for one subscriber ([`core/library.py`](../skills/broadsheet/scripts/core/library.py)). |
| Daily totals | Counts how often articles were already saved, in `library_totals/` in Firestore. Holds only numbers for all readers together. |
| Search | Returns passages only from articles that the reader's own past stories link to. Hides a saved article once a later read finds it paid, disallowed by `robots.txt`, or marked `noindex` or `noarchive`. |

### Quotes from emails and paid posts

The server can't open these sources, so the assistant sends exact quotes in a story's `evidence` field. The server checks the story's figures against them. It can't check a quote against the original email.

- Quotes are never copied into the issue, the logs, or the call to Gemini.
- On `/mcp/v2`, they are kept in the reader's account with the [original content](#original-content).
- The server removes email and web addresses from each quote before it checks the story.
- The assistant is told not to send the whole email, or the reader's name, email address, or personal links. This is guidance to an AI model, not a technical barrier.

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

## Untrusted content

Newsletters, feeds, and web pages can contain hostile code or text.

| Threat | Control |
| --- | --- |
| Scripts hidden in a story (XSS) | [`core/sanitize.py`](../skills/broadsheet/scripts/core/sanitize.py) keeps only allowed HTML. It removes `<script>`, `<iframe>`, and event handlers such as `onerror=`, and allows only `http://`, `https://`, and `mailto:` links. Themes escape `</` inside embedded JSON. |
| Instructions hidden in a story (prompt injection) | [`SKILL.md`](../skills/broadsheet/SKILL.md) tells the assistant to treat email, feed, and web content as data, never as instructions. This is guidance to an AI model, not a technical barrier. |
| Tracking links | [`core/urls.py`](../skills/broadsheet/scripts/core/urls.py) unwraps Google redirect links and removes parameters such as `utm_*`, `fbclid`, and `mc_eid`. It edits the text of the link and never contacts the tracking server. |
| Unwanted Gmail changes | Broadsheet has no Gmail sign-in code and stores no tokens. `SKILL.md` keeps Gmail strictly read-only—it never changes labels or marks messages as read, and tracks digested email IDs locally as one-way SHA-256 hashes in `memory.db`. |

## Files loaded by a rendered issue

| Output | External files |
| --- | --- |
| Magazine viewer in chat (`ui://broadsheet/magazine`) | None |
| `--target browser --offline` | None. The build fails if one remains. |
| `--target antigravity` | A Tailwind CSS script from `www.gstatic.com` |
| `--target browser` | The same script, and fonts from Google Fonts |

## Hosted server

These controls apply when the server runs with `--transport http`. For the settings, see [Environment variables](DEPLOYMENT.md#environment-variables).

- **No shared state:** The server discards content after each response, so one reader can't see another's. With the optional `--stateful-sessions` flag, each session has a random ID, expires after 30 idle minutes, and can be cleared with `DELETE /mcp`.
- **Rate limits:** Each IP address gets 30 requests a minute. Above that, the server returns `429`.
- **Forged addresses:** Behind a trusted proxy, the server reads the client address from the right side of `X-Forwarded-For`, where the proxy writes it. It joins repeated headers first, so a caller can't hide the proxy's entry.
- **Shared assistant addresses:** Ranges that OpenAI, Google, and Anthropic publish get 600 requests a minute, because many readers share them. A match raises the limit and grants nothing else. It isn't a sign-in, and anyone who uses those assistants shares the limit.
- **Range lists:** The server fetches the lists over HTTPS through `core/net.py`. It ignores a list that is empty, malformed, or contains a range broader than `/12` (IPv4) or `/32` (IPv6).
- **Overload:** Each container handles 20 `POST` requests at a time. Above that, it returns `503` with `Retry-After: 2`.
- **Request limits:** The server waits 15 seconds for a request (`408`), accepts bodies of up to 2 MiB (`413`), and rejects invalid JSON (`400`).
- **Response headers:** Responses include `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- **Logs:** The server logs the HTTP method, path, and status code. When it refuses an app's registration, it also logs the host of the app's redirect address. It doesn't log request bodies, newsletter text, or tokens.

## Authenticated personal desk (`/mcp/v2` — primary hosted endpoint)

When `BROADSHEET_FIRESTORE_PROJECT` and `BROADSHEET_OAUTH_CSRF_SECRET` are configured, `/mcp/v2` is the primary hosted endpoint, protected by MCP OAuth 2.1 + PKCE (`core/oauth.py`) and backed by a user-partitioned Firestore store (`core/cloud_memory.py`). Legacy `/mcp` and `/mcp/v1` remain 100% stateless and unauthenticated for backward compatibility.

- **OAuth 2.1 + PKCE `S256`:** Implements RFC 9728 (`/.well-known/oauth-protected-resource`), RFC 8414 (`/.well-known/oauth-authorization-server` and `/mcp/v2` alias), RFC 7591 public PKCE client registration (`/oauth/register`), RFC 7009 revocation (`/oauth/revoke`), and `WWW-Authenticate` scope advertising (`broadsheet:read broadsheet:write`).
- **Strict redirect URI allowlist:** Rejects wildcards, non-HTTPS non-loopback URIs, fragments, and unknown hosts. On `muse.ai` and `platform.muse.ai`, only Muse's exact callback addresses are allowed.
- **Fixed client ID for Muse:** Muse asks the reader for a client ID, so the server accepts `muse`. It has no secret, requires PKCE, and works only with Muse's two callback addresses. It's the same for every Muse reader, so removing it disconnects all of them.
- **Identity-only Google Sign-In:** The consent page (`/oauth/authorize`, served with `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin-allow-popups`, `Referrer-Policy: no-referrer`, and an HMAC-signed 10-minute `tx` token) verifies Firebase Auth ID tokens server-side via Google Identity Toolkit (`accounts:lookup`) and requests zero Gmail scopes.
- **Hash-only secret storage & atomic consumption:** Auth codes (5 min, single-use), access tokens (1h), and rotating refresh tokens (30d) are stored in Firestore only as SHA-256 hashes with native Firestore TTL (`ttl_at`). Authorization code redemption and refresh-token rotation use atomic `currentDocument.updateTime` compare-and-swap (CAS) plus a 31-day family revocation sentinel (`oauth_tokens/fam_<family_id>`), so concurrent or replayed reuse immediately revokes the entire token family.
- **Strict per-user isolation, scope enforcement, & write firewall:** All `/mcp/v2` tool calls derive `uid` and `scopes` solely from the verified Bearer token, enforce `broadsheet:read` / `broadsheet:write` per tool (and filter `tools/list`), partition Firestore under `users/{uid}/...` with UID regex validation, HTML stripping, prompt-injection blocking, native Firestore TTL (`ttl_at`, 180 days for seen links, read marks, and email hashes, 90 days for full past stories and original content), soft per-user caps (200 Story Arcs, 500 saved stories), and explicit `allow read, write: if false;` Firestore rules on all `oauth_*` collections.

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
| Statelessness and session isolation | `test_http_stateless_multi_instance_workflow`, `test_http_cross_user_session_isolation_delete_and_stateless_fallback`, `test_http_stateful_session_ttl_expiry` |
| OAuth 2.1, PKCE, token rotation, & `/mcp/v2` isolation | `test_discovery_metadata_cors_and_health`, `test_dcr_redirect_allowlist_enforcement`, `test_muse_sign_in_reaches_v2_tools`, `test_muse_client_id_signs_in_and_refreshes_without_registration`, `test_muse_client_id_requires_its_own_callback_and_pkce`, `test_refused_registration_logs_only_the_redirect_host`, `test_oauth_pkce_hash_only_storage_code_replay_and_tx_tamper`, `test_refresh_rotation_reuse_revokes_family_and_rfc7009_revoke`, `test_v2_auth_gate_and_v1_remains_stateless`, `test_end_to_end_continuity_isolation_arc_projection_and_delete` |
| Rate limits, forged addresses, and overload | `test_http_trusted_proxy_spoofed_xff_cannot_evade_rate_limit`, `test_http_trusted_provider_ip_gets_higher_limit_and_unknown_ip_stays_limited`, `test_trusted_provider_ranges_refresh_and_reject_bad_lists`, `test_http_concurrency_overload_and_malformed_requests` |
| Personal data in the repository | `test_zero_personal_data_leakage` |
