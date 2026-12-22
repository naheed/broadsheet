# Deploying Broadsheet Remote MCP Server (Google Cloud Run)

Broadsheet works **100% locally** via Agent Skills and `stdio` MCP (`python3 skills/broadsheet/scripts/mcp_server.py`) with zero hosting cost.

Use this guide **only** when you want to host a public HTTPS Streamable HTTP MCP endpoint—for example, to publish Broadsheet in the **ChatGPT Web Public Plugin Directory** or as a **remote Claude.ai MCP connector**.

---

## 1. Security & Multi-Instance Reliability Built Into `--transport http`

When launched with `--transport http`, `mcp_server.py` automatically enforces production remote-safe mode:
- **100% stateless across instances (default):** Every tool call (`broadsheet_build`, `broadsheet_render`, `broadsheet_ingest_rss`, `broadsheet_ingest_markdown`, `broadsheet_list_themes`) executes statelessly with **zero cross-instance session loss**, **zero scale-to-zero breakage**, and **zero user content retained in RAM after the HTTP response finishes**. Live 5-theme switching runs client-side in the MCP Apps widget (`ui://broadsheet/magazine`) or statelessly via `broadsheet_render(bundle=...)`. *(Single-instance stateful sessions with `Mcp-Session-Id` + 30-min TTL remain available via `--stateful-sessions` for local/dev use.)*
- **No disk writes:** Local `output_path` and `broadsheet_profile` are disabled in remote mode.
- **DNS-pinned SSRF protection & HTTP hardening:** All RSS/share fetches pin validated public IPs at socket connect time, cap redirects and streaming bytes, enforce socket read timeouts (`15s`), cap concurrent requests (`BROADSHEET_MAX_CONCURRENT_REQUESTS`, default `20` → `503 Service Unavailable`), and enforce proxy-safe per-IP rate limiting (`BROADSHEET_TRUST_PROXY=1`, `BROADSHEET_TRUSTED_PROXY_HOPS=1` reading the rightmost proxy-appended IP so client-spoofed `X-Forwarded-For` entries cannot evade limits).

---

## 2. Deploy to Google Cloud Run (Scale-to-Zero, Free Tier Friendly)

Because Broadsheet uses Python stdlib only (zero pip dependencies), you can deploy directly with `--no-build` in ~10 seconds (no Cloud Build or Artifact Registry needed):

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
  --set-env-vars "BROADSHEET_TRUST_PROXY=1,BROADSHEET_TRUSTED_PROXY_HOPS=1,BROADSHEET_RATE_LIMIT_RPM=30,BROADSHEET_MAX_CONCURRENT_REQUESTS=20"
```

Verify the live deployment (note: Google Front End reserves `/healthz` on `*.run.app`, so use `/health` or `/`):
```bash
curl -sS https://YOUR-CLOUD-RUN-URL/health
```

---

## 3. Custom Domain & OpenAI Domain Verification

OpenAI's public remote MCP directory requires a custom domain you control (or verified `.cloud.run` mapping):
1. Map your domain to the `broadsheet-mcp` Cloud Run service in `us-east1` with Google-managed TLS.
2. In the OpenAI Platform Plugins dashboard, copy the verification path and plain-text token, then update the Cloud Run service in the **same region (`us-east1`)**:
   ```bash
   gcloud run services update broadsheet-mcp \
     --region us-east1 \
     --update-env-vars "BROADSHEET_VERIFY_PATH=/.well-known/openai-apps-challenge,BROADSHEET_VERIFY_TOKEN=YOUR_TOKEN"
   ```
3. Verify the token returns exact plain text with no trailing newline:
   ```bash
   curl -sS https://YOUR-DOMAIN/.well-known/openai-apps-challenge
   ```
4. Build the complete remote-MCP OpenAI submission ZIP (both `--mcp-url` and `--demo-url` are enforced):
   ```bash
   python3 tools/build_openai_zip.py \
     --mcp-url https://YOUR-DOMAIN/mcp \
     --demo-url https://YOUR-DEMO-VIDEO-URL
   ```
