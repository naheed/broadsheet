# Deploying Broadsheet Remote MCP Server (Google Cloud Run)

Broadsheet works **100% locally** via Agent Skills and `stdio` MCP (`python3 skills/broadsheet/scripts/mcp_server.py`) with zero hosting cost.

Use this guide **only** when you want to host a public HTTPS Streamable HTTP MCP endpoint—for example, to publish Broadsheet in the **ChatGPT Web Public Plugin Directory** or as a **remote Claude.ai MCP connector**.

---

## 1. Security Built Into `--transport http`

When launched with `--transport http`, `mcp_server.py` automatically enforces production remote-safe mode:
- **Per-session cache isolation:** Each client receives a random `Mcp-Session-Id` on `initialize`. Issues are strictly scoped to that session (30-min idle TTL, max 8 issues/session) and never shared across users.
- **Stateless fallback:** Requests without a valid `Mcp-Session-Id` run completely statelessly without reading or writing any cache.
- **Explicit purge:** Clients can delete session state immediately via `DELETE /mcp` or `broadsheet_delete_issue`.
- **No disk writes:** Local `output_path` and `broadsheet_profile` are disabled in remote mode.
- **DNS-pinned SSRF protection & rate limiting:** All RSS/share fetches pin validated public IPs at socket connect time, cap redirects and streaming bytes, and enforce per-IP rate limiting (`BROADSHEET_RATE_LIMIT_RPM`, default `30`).

---

## 2. Deploy to Google Cloud Run (Scale-to-Zero, Free Tier Friendly)

```bash
gcloud run deploy broadsheet-mcp \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --memory 256Mi \
  --cpu 1 \
  --concurrency 20 \
  --min-instances 0 \
  --max-instances 5 \
  --set-env-vars "BROADSHEET_TRUST_PROXY=1,BROADSHEET_RATE_LIMIT_RPM=30"
```

Verify the live deployment:
```bash
curl -sS https://YOUR-CLOUD-RUN-URL/healthz
```

---

## 3. Custom Domain & OpenAI Domain Verification

OpenAI's public remote MCP directory requires a custom domain you control:
1. Map your custom domain (e.g., `mcp.yourdomain.com`) to the `broadsheet-mcp` Cloud Run service with Google-managed TLS.
2. In the OpenAI Platform Plugins dashboard, copy the verification path and plain-text token, then set them as Cloud Run env vars:
   ```bash
   gcloud run services update broadsheet-mcp \
     --region us-central1 \
     --update-env-vars "BROADSHEET_VERIFY_PATH=/.well-known/openai-apps-challenge,BROADSHEET_VERIFY_TOKEN=YOUR_TOKEN"
   ```
3. Verify the token returns exact plain text with no trailing newline:
   ```bash
   curl -sS https://mcp.yourdomain.com/.well-known/openai-apps-challenge
   ```
4. Build the complete remote-MCP OpenAI submission ZIP:
   ```bash
   python3 tools/build_openai_zip.py \
     --mcp-url https://mcp.yourdomain.com/mcp \
     --demo-url https://YOUR-DEMO-VIDEO-URL
   ```
