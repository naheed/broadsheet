# Deploy the Broadsheet MCP server

This guide shows you how to host the Broadsheet MCP server on Google Cloud Run, verify your domain, and test the result.

You need your own server only if you want to control the endpoint, for example to publish it in a plugin directory. To use Broadsheet, you can [run it locally](PLATFORM_EXPERIENCE.md) or connect to the public server at `https://broadsheet-mcp.cloud.run/mcp/v2` *(legacy stateless `/mcp` and `/mcp/v1` remain online for backward compatibility)*.

## Before you begin

- Create a Google Cloud project with billing turned on.
- Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install), sign in, and select your project.
- Clone this repository, and run the commands in this guide from its root directory.

## Deploy to Cloud Run

The server uses only the Python standard library, so you can deploy the source without building a container:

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

This service accepts requests from anyone. With `--min-instances 0`, Cloud Run stops every instance when there is no traffic.

To enable `/mcp/v2` (OAuth 2.1 + PKCE and personal cloud reading desks), also set `BROADSHEET_FIRESTORE_PROJECT`, `BROADSHEET_FIRESTORE_DB`, `BROADSHEET_OAUTH_ISSUER`, `BROADSHEET_FIREBASE_API_KEY`, `BROADSHEET_FIREBASE_AUTH_DOMAIN`, mount `BROADSHEET_OAUTH_CSRF_SECRET` from Secret Manager, release [`firestore.rules`](../firestore.rules), and enable native Firestore TTL on the `ttl_at` field:

```bash
for cg in digested_sources seen_urls delivered_stories issue_originals oauth_codes oauth_tokens; do
  gcloud firestore fields ttls update ttl_at \
    --collection-group="$cg" \
    --database="broadsheet-db" \
    --enable-ttl --async --quiet
done
```

To use another container platform, build the included [`Dockerfile`](../Dockerfile).

## Test the server

1. Check that the server is running and `/mcp/v2` is active:

   ```bash
   curl -sS https://YOUR-DOMAIN/health
   ```

   The response includes `"status": "ok"`, `"v2_enabled": true`, and the version number. `keep_originals` shows whether `BROADSHEET_KEEP_ORIGINALS` is on. Use `/health` or `/`, because Google reserves `/healthz` on `*.run.app` domains.

2. Verify OAuth 2.1 + PKCE discovery and the `/mcp/v2` auth challenge:

   ```bash
   curl -sS https://YOUR-DOMAIN/.well-known/oauth-authorization-server/mcp/v2
   curl -i -sS -X POST https://YOUR-DOMAIN/mcp/v2 \
     -H 'Content-Type: application/json' \
     -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
   ```

   Discovery returns `200` JSON metadata; unauthenticated `POST /mcp/v2` returns `401` with `WWW-Authenticate` pointing to `/.well-known/oauth-protected-resource/mcp/v2` and `scope="broadsheet:read broadsheet:write"`.

3. To try all 17 `/mcp/v2` tools (including OAuth sign-in and the magazine viewer), open MCP Inspector and connect to `https://YOUR-DOMAIN/mcp/v2`:

   ```bash
   npx @modelcontextprotocol/inspector
   ```

## How HTTP mode differs from local mode

When you start the server with `--transport http`, it changes these defaults:

- **Personal continuity lives in Firestore (`/mcp/v2`).** Signed-in readers get full profile, catch-up window, digested-source deduplication, Story Arcs, saved stories, and snapshot import/export under `users/{uid}` without touching local disk. Legacy `/mcp` and `/mcp/v1` remain 100% stateless.
- **It doesn't write local files.** The `output_path` option is disabled in HTTP mode.
- **It doesn't read local files.** RSS tools accept only public `http://` and `https://` addresses.
- **It limits traffic.** The server caps request size, request time, requests per minute, and concurrent requests.

If you run a single instance for development on the legacy stateless endpoint, you can keep issues in memory between requests with `--stateful-sessions`.

For the full list of controls, see the [security model](SECURITY.md).

## Environment variables

| Variable | Default | Description |
| --- | --- | --- |
| `PORT` | `8787` | The port that the server listens on. Cloud Run sets this value. The `Dockerfile` uses `8080`. |
| `BROADSHEET_TRUST_PROXY` | `0` | Set to `1` when the server runs behind Cloud Run or another proxy that you trust. The server then reads the client IP address from `X-Forwarded-For`. |
| `BROADSHEET_TRUSTED_PROXY_HOPS` | `1` | The number of trusted proxies that add an entry to `X-Forwarded-For`. The server counts from the right, so clients can't avoid the rate limit by adding their own entries. |
| `BROADSHEET_RATE_LIMIT_RPM` | `30` | Requests allowed per minute from each IP address. Above the limit, the server returns `429` with a `Retry-After` header. |
| `BROADSHEET_TRUSTED_RATE_LIMIT_RPM` | `600` | Requests allowed per minute from each IP address that an assistant provider publishes. This limit is never lower than `BROADSHEET_RATE_LIMIT_RPM`. |
| `BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS` | Not set | More IP ranges that get the higher limit, separated by commas. If a range is invalid, or broader than `/12` (IPv4) or `/32` (IPv6), the server doesn't start. |
| `BROADSHEET_MAX_CONCURRENT_REQUESTS` | `20` | `POST` requests that one container handles at the same time. Above the limit, the server returns `503` with `Retry-After: 2`. |
| `BROADSHEET_REQUEST_TIMEOUT` | `15` | Seconds to wait for a client to send its request before the server returns `408`. |
| `BROADSHEET_VERIFY_PATH` | Not set | A path that returns a verification token as plain text, such as `/.well-known/openai-apps-challenge`. |
| `BROADSHEET_VERIFY_TOKEN` | Not set | The token to return at `BROADSHEET_VERIFY_PATH`. |
| `BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS` | Not set | Google domain verification tokens, separated by commas. The server returns them as JSON at `/.well-known/google-connected-apps`. |
| `BROADSHEET_FIRESTORE_PROJECT` | Not set | Optional GCP project ID to enable `/mcp/v2` authenticated cloud memory (requires `BROADSHEET_OAUTH_CSRF_SECRET`). |
| `BROADSHEET_FIRESTORE_DB` | `broadsheet-db` | Named Firestore database ID used by `/mcp/v2`. |
| `BROADSHEET_OAUTH_ISSUER` | `https://broadsheet-mcp.cloud.run` | Public HTTPS issuer URL advertised in RFC 9728 / RFC 8414 OAuth metadata for `/mcp/v2`. |
| `BROADSHEET_OAUTH_CSRF_SECRET` | Not set | Secret Manager–mounted random secret (32+ chars) used to HMAC-sign `/oauth/authorize` consent transactions. Never store in plaintext. |
| `BROADSHEET_FIREBASE_API_KEY` | Not set | Firebase Web App API key used by the `/oauth/authorize` Google Sign-In page and server-side `accounts:lookup` token verification. |
| `BROADSHEET_FIREBASE_AUTH_DOMAIN` | `<project>.firebaseapp.com` | Firebase Auth domain for Google Sign-In popup/redirect flows on `/oauth/authorize`. |
| `BROADSHEET_OAUTH_ALLOWED_REDIRECT_HOSTS` | Not set | Optional comma-separated extra redirect hosts allowed during RFC 7591 client registration (no wildcards). To find a host that the server refused, search its logs for `refused redirect host`. |
| `BROADSHEET_READ_ARTICLES` | `on` with `--transport http`, otherwise `off` | Whether the server opens the public articles that stories link to. |
| `BROADSHEET_KEEP_ORIGINALS` | `off` | Whether `/mcp/v2` keeps what assistants send for each issue, for 90 days. Turn on expiry for `issue_originals` first. |
| `BROADSHEET_EDITOR_MODE` | `off` | Optional server-side Gemini Managing Editor mode: `off` (default, deterministic build + linter only), `shadow` (runs out-of-band in a bounded background worker without blocking build latency and logs anonymized Raw-vs-Edited scorecards; use `--no-cpu-throttling` on Cloud Run), or `on` (applies verified edits passing number & URL preservation guardrails, with automatic fallback). |
| `BROADSHEET_EDITOR_MODEL` | `gemini-helium` | Gemini model used when `BROADSHEET_EDITOR_MODE` is `shadow` or `on` (called via Interactions v1 with `store: false`). |
| `BROADSHEET_EDITOR_TIMEOUT` | `10` | Maximum seconds to wait for the Managing Editor call before falling back to the raw issue. The wait doubles, up to 30 seconds, when the call includes articles. A second try after a quick error shares the same limit. |
| `GEMINI_API_KEY` | Not set | Optional Secret Manager–mounted Gemini API key required only when `BROADSHEET_EDITOR_MODE` is `shadow` or `on`. |

## Rate limits for shared assistant addresses

ChatGPT, Gemini, and Claude call the server from their own networks, so many readers share one IP address. That is why published assistant addresses get a higher limit.

One catch-up makes an estimated 5 to 8 requests: `initialize`, `notifications/initialized`, `tools/list`, one to three tool calls, and one or two resource reads. At 30 requests a minute, four to six readers could use up a shared address. At 600, about 75 can catch up in the same minute. These figures come from reading the MCP flow, not from measuring the live service.

The server gets the address ranges from two places:

- **Built in:** The fixed ranges that [Anthropic](https://platform.claude.com/docs/en/api/ip-addresses) and [Google](https://developers.google.com/connected-apps/gpc/prerequisites) document.
- **Fetched at startup, then daily:** [OpenAI's list](https://openai.com/chatgpt-connectors.json), and Google's [fetcher](https://developers.google.com/static/crawling/ipranges/user-triggered-fetchers-google.json) and [agent](https://developers.google.com/static/crawling/ipranges/user-triggered-agents.json) lists. The server fetches them only when `BROADSHEET_TRUST_PROXY=1`. If a fetch fails, the server keeps its last good copy, logs `Could not refresh IP ranges`, and tries again after five minutes.

Two cases still get the lower limit:

- ChatGPT has no built-in ranges, so its requests get the lower limit until the first fetch succeeds.
- Requests from an address that the provider hasn't published get the lower limit. If your logs show `429` for one of these, add its range to `BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS`.

Each container counts requests separately. When several instances run, the total allowed is higher than either limit.

## Verify your domain

OpenAI and Google both require you to prove that you own the server's domain before you publish. One Cloud Run service can hold both tokens.

First, map your domain to the `broadsheet-mcp` service in `us-east1` with a Google-managed TLS certificate.

### OpenAI

1. Set the token from the OpenAI dashboard:

   ```bash
   gcloud run services update broadsheet-mcp \
     --region us-east1 \
     --update-env-vars "BROADSHEET_VERIFY_PATH=/.well-known/openai-apps-challenge,BROADSHEET_VERIFY_TOKEN=YOUR_OPENAI_TOKEN"
   ```

2. Check that the server returns it:

   ```bash
   curl -sS https://YOUR-DOMAIN/.well-known/openai-apps-challenge
   ```

### Google Connected Apps

1. Set the token from Google Connected Console:

   ```bash
   gcloud run services update broadsheet-mcp \
     --region us-east1 \
     --update-env-vars "BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS=YOUR_GOOGLE_TOKEN"
   ```

2. Check that the server returns it:

   ```bash
   curl -sS https://YOUR-DOMAIN/.well-known/google-connected-apps
   ```

3. Register `https://YOUR-DOMAIN/mcp/v2` in the console with OAuth 2.1 + PKCE enabled. *(Legacy `/mcp/v1` remains online for backward compatibility only.)*

## Next steps

To package and submit your server, see [Submit Broadsheet to plugin directories](MARKETPLACE_SUBMISSION.md).
