# Deploying Broadsheet Remote MCP Server (Google Cloud Run)

Broadsheet works **100% locally** via Agent Skills and `stdio` MCP (`python3 skills/broadsheet/scripts/mcp_server.py`) with zero hosting cost.

Use this runbook when you want to self-host a public HTTPS Streamable HTTP MCP endpoint—for example, to publish Broadsheet in the **ChatGPT Web Public Plugin Directory** or connect remote MCP clients. (A public maintainer-hosted instance is live at `https://broadsheet-mcp.cloud.run/mcp`.)

---

## 1. Production Defaults in `--transport http`

Launching `mcp_server.py --transport http` automatically enables remote-safe hardening (full threat model in [`docs/SECURITY.md`](SECURITY.md)):

- **100% stateless across instances (default):** Zero cross-instance session loss, zero scale-to-zero breakage, and zero user content retained in RAM after each HTTP response completes. Live 3-mode switching (`brief`, `editorial`, `technical`) runs client-side in `ui://broadsheet/magazine` or statelessly via `broadsheet_render(bundle=...)`. *(Optional `--stateful-sessions` remains available for single-instance dev deployments.)*
- **Filesystem writes disabled:** Local `output_path` and `broadsheet_profile` are disabled; RSS ingestion enforces `allow_local_files=False`.
- **Network &amp; abuse protection:** DNS-pinned SSRF validation, streaming payload caps, XXE rejection, socket read timeouts (`408`), concurrent request cap (`503` + `Retry-After`), and rightmost trusted-proxy hop rate limiting (`429`), with a higher limit for published ChatGPT, Gemini and Claude addresses.

---

## 2. Deploy to Google Cloud Run (Scale-to-Zero, Free-Tier Friendly)

Because Broadsheet uses Python stdlib only (zero `pip` dependencies), deploy directly with `--no-build` in ~10 seconds (no Cloud Build or Artifact Registry cost):

```bash
CLOUDSDK_CORE_INTERACTIVE_UX_STYLE=OFF gcloud alpha run deploy broadsheet-mcp \
  --source . \
  --no-build \
  --base-image=python313 \
  --run-upload \
  --region us-east1 \
  --allow-unauthenticated \
  --command=python3 \
  --args=skills/broadsheet/scripts/mcp_server.py,--transport,http,--host,0.0.0.0 \
  --memory 256Mi \
  --cpu 1 \
  --concurrency 20 \
  --min-instances 0 \
  --max-instances 5 \
  --set-env-vars "BROADSHEET_TRUST_PROXY=1,BROADSHEET_TRUSTED_PROXY_HOPS=1,BROADSHEET_RATE_LIMIT_RPM=30,BROADSHEET_TRUSTED_RATE_LIMIT_RPM=600,BROADSHEET_MAX_CONCURRENT_REQUESTS=20"
```

*(Alternatively, build and run the included [`Dockerfile`](../Dockerfile) on any container platform.)*

### Environment Variable Reference

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | `8787` | HTTP listen port (injected automatically by Cloud Run). |
| `BROADSHEET_TRUST_PROXY` | `0` | Set to `1` behind Cloud Run / GFE or a trusted reverse proxy. |
| `BROADSHEET_TRUSTED_PROXY_HOPS` | `1` | Number of trusted proxy hops appended to `X-Forwarded-For` (reads `parts[-hops]` so client-spoofed leftmost IPs cannot bypass rate limits). |
| `BROADSHEET_RATE_LIMIT_RPM` | `30` | Sliding-window requests per minute per unknown client IP (`429` + `Retry-After`). |
| `BROADSHEET_TRUSTED_RATE_LIMIT_RPM` | `600` | Requests per minute per IP for addresses the assistants publish. Never lower than `BROADSHEET_RATE_LIMIT_RPM`. |
| `BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS` | *(unset)* | Extra comma-separated IP ranges that get the higher limit. Ranges broader than `/12` (IPv4) or `/32` (IPv6), or with typos, stop the server at startup. |
| `BROADSHEET_MAX_CONCURRENT_REQUESTS` | `20` | Max in-flight POST requests per container (`503` + `Retry-After: 2`). |
| `BROADSHEET_REQUEST_TIMEOUT` | `15` | Socket read timeout in seconds (`408`). |
| `BROADSHEET_VERIFY_PATH` | *(unset)* | Optional plain-text verification route (e.g., `/.well-known/openai-apps-challenge`). |
| `BROADSHEET_VERIFY_TOKEN` | *(unset)* | Exact plain-text verification token served at `BROADSHEET_VERIFY_PATH`. |
| `BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS` | *(unset)* | Comma-separated Google Connected Apps domain verification token(s) served as JSON (`{"verification_tokens":[...]}`) at `/.well-known/google-connected-apps` (HTTP 200, no redirects). |

### Rate Limits for Shared Assistant Addresses

ChatGPT, Gemini and Claude call the server from their own networks, so many readers share one IP. One catch-up makes an estimated 5 to 8 requests: `initialize`, `notifications/initialized`, `tools/list`, one to three tool calls, and one or two resource reads. At 30 requests a minute, four to six readers could use up a shared address. At 600, about 75 can.

This count comes from reading the MCP flow. It has not been measured on the live service.

- **Built in:** the fixed ranges [Anthropic](https://platform.claude.com/docs/en/api/ip-addresses) and [Google](https://developers.google.com/connected-apps/gpc/prerequisites) document.
- **Fetched at startup, then daily:** [OpenAI's list](https://openai.com/chatgpt-connectors.json) and Google's [fetcher](https://developers.google.com/static/crawling/ipranges/user-triggered-fetchers-google.json) and [agent](https://developers.google.com/static/crawling/ipranges/user-triggered-agents.json) lists. This only happens when `BROADSHEET_TRUST_PROXY=1`. If a fetch fails, the server keeps its last good copy, logs `Could not refresh IP ranges`, and tries again after five minutes.
- **Not covered:** ChatGPT has no built-in ranges, so its calls get the 30 limit until the first fetch succeeds. Any assistant call from an unpublished address also gets 30. If the logs show `429` for one of these, add its range to `BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS`.

Each container counts separately, so with several instances running the real ceiling is higher than either number.

---

## 3. Custom Domain &amp; Marketplace Domain Verification

Both OpenAI's public remote MCP directory and Google's Connected Apps Platform require verifying ownership of your HTTPS MCP domain (they can coexist on the same Cloud Run service):

1. Map your domain to `broadsheet-mcp` in **`us-east1`** with Google-managed TLS.
2. **OpenAI (`/.well-known/openai-apps-challenge`):**
   ```bash
   gcloud run services update broadsheet-mcp \
     --region us-east1 \
     --update-env-vars "BROADSHEET_VERIFY_PATH=/.well-known/openai-apps-challenge,BROADSHEET_VERIFY_TOKEN=YOUR_OPENAI_TOKEN"
   curl -sS https://YOUR-DOMAIN/.well-known/openai-apps-challenge
   ```
3. **Google Connected Apps Platform (`/.well-known/google-connected-apps`):**
   ```bash
   gcloud run services update broadsheet-mcp \
     --region us-east1 \
     --update-env-vars "BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS=YOUR_GOOGLE_TOKEN"
   curl -sS https://YOUR-DOMAIN/.well-known/google-connected-apps
   ```
   Use the versioned endpoint **`https://YOUR-DOMAIN/mcp/v1`** when registering in Google Connected Console so future `/mcp/v2` upgrades never break published v1 snapshots.

---

## 4. Live Smoke Test &amp; MCP Inspector

Note: Google Front End reserves `/healthz` on `*.run.app`, so always probe `/health` or `/`:

```bash
# 1. Health check (confirm stateless: true and current version)
curl -sS https://YOUR-DOMAIN/health

# 2. MCP initialize & tools/list
curl -sS -X POST https://YOUR-DOMAIN/mcp \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'

# 3. Interactive end-to-end tool & MCP Apps UI inspection
npx @modelcontextprotocol/inspector
```

For packaging and submitting your verified endpoint to the OpenAI Plugin Directory, continue to [`docs/MARKETPLACE_SUBMISSION.md`](MARKETPLACE_SUBMISSION.md).
