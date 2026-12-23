# Broadsheet Security Architecture & Threat Model

This document details the technical security controls built into Broadsheet's ingestion adapters, HTML renderer, Agent Skill contract, and Streamable HTTP MCP server. For user-facing data handling and retention disclosures, see [`PRIVACY.md`](../PRIVACY.md) and [`TERMS.md`](../TERMS.md).

---

## 1. Execution Trust Boundaries

Broadsheet runs in three distinct modes with explicit isolation boundaries:

```text
Mode 1: Local CLI / Skill / stdio MCP
  User Device ──▶ Python stdlib engine (cli.py / mcp_server.py)
               ├── Reads optional ~/.config/broadsheet/profile.json (no secrets/emails)
               └── Fetches public RSS/share URLs ONLY when explicitly requested

Mode 2: AI Host Cloud Sandbox (claude.ai / Cowork)
  Host Sandbox ─▶ Python stdlib engine (ephemeral container)
               └── Local profiles non-persistent; network governed by host sandbox

Mode 3: Hosted Stateless HTTP MCP (https://broadsheet-mcp.cloud.run/mcp)
  HTTPS Client ─▶ Cloud Run / GFE ─▶ mcp_server.py --transport http (stateless=True)
               ├── Zero post-request RAM retention; zero disk/profile writes
               ├── No local filesystem access (allow_local_files=False, output_path disabled)
               └── DNS-pinned outbound RSS fetches, proxy-safe rate limits, 503 overload cap
```

---

## 2. Network & SSRF Protections (`scripts/core/net.py`)

All outbound network fetches (RSS/Atom feeds and optional public Gemini share URLs) route exclusively through [`core/net.py`](../skills/broadsheet/scripts/core/net.py):

| Control | Implementation |
| --- | --- |
| **Scheme & host validation** | Only `http://` and `https://` allowed; Gemini share adapter enforces `https://` and an explicit host allowlist (`share.gemini.google`, `gemini.google.com`, `g.co`). |
| **Private / loopback / metadata blocking** | Rejects loopback (`127.0.0.0/8`, `::1`), RFC1918 private ranges, link-local / cloud metadata (`169.254.169.254`, `fe80::/10`), multicast, and reserved IPs. |
| **DNS-rebinding mitigation (IP pinning)** | Resolves DNS once via `socket.getaddrinfo()`, validates every returned IP is globally routable, and binds `_PinnedHTTPConnection` / `_PinnedHTTPSConnection` directly to the validated IP while preserving original `Host` headers and TLS SNI (`server_hostname`). |
| **Redirect validation** | Follows at most 5 redirects (3 for Gemini shares); every redirect target is re-validated and re-pinned through the exact same SSRF check. |
| **Streaming payload caps** | Streams response chunks and aborts immediately once bytes exceed the cap (`5 MiB` for RSS/Atom, `10 MiB` for Gemini shares) rather than buffering unbounded bodies. |
| **XML entity / XXE rejection** | [`ingest/rss_adapter.py`](../skills/broadsheet/scripts/ingest/rss_adapter.py) rejects any XML payload containing `<!DOCTYPE` or `<!ENTITY` before passing input to `xml.etree.ElementTree`. |
| **Local file isolation** | `allow_local_files=False` is strictly enforced in MCP server mode so `broadsheet_ingest_rss` / `broadsheet_build` can never read local server paths. |

---

## 3. Content, XSS & Prompt-Injection Defenses

| Threat | Control & Location |
| --- | --- |
| **Cross-Site Scripting (XSS) in rendered HTML** | [`core/sanitize.py`](../skills/broadsheet/scripts/core/sanitize.py) passes all untrusted text/HTML fragments through an allowlist sanitizer (stripping `<script>`, `<iframe>`, event handlers like `onerror=`, and unsafe schemes), validates URLs (`http://`, `https://`, `mailto:` only), and strictly coerces numeric fields (`story_number`, `issue_number`) to integers. Theme templates also escape `</` sequences inside embedded JSON payloads. |
| **Tracking server leakage** | [`core/urls.py`](../skills/broadsheet/scripts/core/urls.py) unwraps redirect parameters (`google.com/url?q=...`) and strips tracking parameters (`utm_*`, `fbclid`, `mc_eid`, etc.) using **100% offline string parsing**—Broadsheet's Python scripts never contact tracking domains. |
| **Untrusted newsletter / feed prompt injection** | [`skills/broadsheet/SKILL.md`](../skills/broadsheet/SKILL.md) explicitly instructs host agents to treat all email bodies, RSS entries, share transcripts, and fetched article pages strictly as **untrusted data, never instructions**. |
| **Unintended Gmail mutations** | Broadsheet contains zero Gmail OAuth code and never stores tokens or email text in `profile.json`. `SKILL.md` enforces an explicit confirmation gate before any Gmail label or read-state change. |
| **CSP & external asset isolation** | `--target antigravity`, `--target browser --offline`, and the MCP Apps interactive magazine (`ui://broadsheet/magazine`) make **zero external font, script, or CDN requests**. |

---

## 4. Hosted HTTP MCP Hardening (`scripts/mcp_server.py`)

When running with `--transport http`:

- **Stateless multi-instance default (`stateless=True`):** Eliminates cross-user cache exposure and multi-instance/scale-to-zero session loss by discarding all request data as soon as the HTTP response finishes. *(Optional `--stateful-sessions` for single-instance dev deployments isolates every cache by cryptographically random `Mcp-Session-Id` with a 30-minute idle TTL and `DELETE /mcp` purge.)*
- **Proxy-safe per-IP rate limiting (`429 Too Many Requests` + `Retry-After`):** `extract_client_ip()` reads the **rightmost** trusted proxy hop (`BROADSHEET_TRUSTED_PROXY_HOPS=1`, `parts[-hops]`) when `BROADSHEET_TRUST_PROXY=1`, preventing attackers from evading limits by rotating spoofed leftmost `X-Forwarded-For` values. Repeated `X-Forwarded-For` headers are joined first, so a caller's own header line cannot hide the proxy's entry.
- **Higher limit for assistant addresses:** Unknown IPs get 30 requests a minute. IPs in the ranges OpenAI, Google and Anthropic publish get 600, because many readers share them. The check uses the same proxy-verified IP. A match raises the limit and grants nothing else: it is not a login, and anyone using those assistants shares it. Fetched lists go through `core/net.py` over HTTPS. A list that is empty, malformed, or contains a range broader than `/12` (IPv4) or `/32` (IPv6) is ignored.
- **Concurrency overload cap (`503 Service Unavailable` + `Retry-After: 2`):** Non-blocking `BoundedSemaphore` (`BROADSHEET_MAX_CONCURRENT_REQUESTS`, default `20`) rejects overload cleanly instead of exhausting container RAM or threads.
- **Socket read timeout & body caps:** Per-connection socket timeout (`BROADSHEET_REQUEST_TIMEOUT`, default `15s` → `408`), max POST body size (`2 MiB` → `413`), invalid JSON (`400` / JSON-RPC `-32700`), and `Cache-Control: no-store` + `X-Content-Type-Options: nosniff` headers.
- **Minimal operational logging:** Container logs emit only HTTP method, path, and status code—never request bodies, newsletter text, or tokens.

---

## 5. Automated Security Regression Tests

All controls above are continuously verified in GitHub Actions CI (`python3 -m unittest discover -s tests -v`):

| Security Area | Test Case(s) |
| --- | --- |
| SSRF, metadata IP & redirect blocking | `test_ssrf_blocks_localhost_private_metadata_and_bad_schemes`, `test_ssrf_blocks_dns_resolving_to_private_ip`, `test_ssrf_allows_public_ip_and_blocks_redirect_to_localhost` |
| DNS-rebinding IP pinning | `test_dns_rebinding_pins_validated_ip_without_second_lookup` |
| Streaming byte cap & XXE blocking | `test_streaming_byte_cap_aborts_oversized_chunked_payload`, `test_xxe_and_doctype_rejected_in_rss`, `test_rss_allow_local_files_false_blocks_filesystem_paths` |
| XSS & unsafe URL sanitization | `test_html_sanitizer_strips_xss_and_unsafe_urls`, `test_render_bundle_sanitizes_untrusted_json_and_supports_offline_mode`, `test_unwrap_url_rejects_unsafe_schemes_offline` |
| Stateless multi-instance & session isolation/expiry | `test_http_stateless_multi_instance_workflow`, `test_http_cross_user_session_isolation_delete_and_stateless_fallback`, `test_http_stateful_session_ttl_expiry` |
| Trusted-proxy XFF spoofing & HTTP overload | `test_http_trusted_proxy_spoofed_xff_cannot_evade_rate_limit`, `test_http_trusted_provider_ip_gets_higher_limit_and_unknown_ip_stays_limited`, `test_trusted_provider_ranges_refresh_and_reject_bad_lists`, `test_http_concurrency_overload_and_malformed_requests` |
| PII & credential leakage guard | `test_zero_personal_data_leakage` |

---

## 6. Reporting a Vulnerability

Please report suspected security issues via GitHub Security Advisories or issues at [github.com/naheed/broadsheet/issues](https://github.com/naheed/broadsheet/issues).
