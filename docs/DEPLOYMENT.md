# Deploy the Broadsheet MCP server

This guide shows you how to host your own Broadsheet server on Google Cloud Run. To use Broadsheet without hosting it, see [Set up Broadsheet](PLATFORM_EXPERIENCE.md).

## Before you begin

- Create a Google Cloud project with billing turned on.
- Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install), sign in, and select your project.
- Clone this repository, and run the commands in this guide from its root directory.

## Deploy to Cloud Run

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

This service accepts requests from anyone. To use another container platform, build the included [`Dockerfile`](../Dockerfile).

## Turn on accounts

Readers sign in and keep their history on `/mcp/v2`. To turn it on:

1. Create a Firestore database named `broadsheet-db`, and publish [`firestore.rules`](../firestore.rules) to it.
2. Turn on expiry for old records:

   ```bash
   for cg in digested_sources seen_urls delivered_stories issue_originals oauth_codes oauth_tokens; do
     gcloud firestore fields ttls update ttl_at \
       --collection-group="$cg" \
       --database="broadsheet-db" \
       --enable-ttl --async --quiet
   done
   ```

3. Set `BROADSHEET_FIRESTORE_PROJECT`, `BROADSHEET_FIRESTORE_DB`, `BROADSHEET_OAUTH_ISSUER`, `BROADSHEET_FIREBASE_API_KEY`, and `BROADSHEET_FIREBASE_AUTH_DOMAIN` on the service.
4. Mount `BROADSHEET_OAUTH_CSRF_SECRET` from Secret Manager.
5. If no other app uses this Firebase project's sign-in records, let readers delete theirs:

   ```bash
   gcloud iam roles create broadsheetSignInDeleter \
     --project=YOUR_PROJECT \
     --permissions=firebaseauth.users.delete
   gcloud projects add-iam-policy-binding YOUR_PROJECT \
     --member="serviceAccount:YOUR_SERVICE_ACCOUNT" \
     --role="projects/YOUR_PROJECT/roles/broadsheetSignInDeleter" \
     --condition=None
   gcloud run services update broadsheet-mcp \
     --region us-east1 \
     --update-env-vars "BROADSHEET_DELETE_SIGN_IN=on"
   ```

   `YOUR_SERVICE_ACCOUNT` is the account that the Cloud Run service runs as.

## Test the server

1. Check that the server is running:

   ```bash
   curl -sS https://YOUR-DOMAIN/health
   ```

   The response includes `"status": "ok"`, the version number, and `"v2_enabled": true` if accounts are on. `keep_originals` shows whether `BROADSHEET_KEEP_ORIGINALS` is on. Don't use `/healthz`, which Google reserves on `*.run.app` domains.

2. Check sign-in:

   ```bash
   curl -sS https://YOUR-DOMAIN/.well-known/oauth-authorization-server/mcp/v2
   curl -i -sS -X POST https://YOUR-DOMAIN/mcp/v2 \
     -H 'Content-Type: application/json' \
     -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
   ```

   The first command returns JSON. The second returns `401` with a `WWW-Authenticate` header.

3. To sign in and try all 17 tools, open MCP Inspector, and connect to `https://YOUR-DOMAIN/mcp/v2`:

   ```bash
   npx @modelcontextprotocol/inspector
   ```

## How HTTP mode differs from local mode

With `--transport http`, the server:

- Keeps each reader's history in Firestore on `/mcp/v2`, and keeps no reader history on `/mcp` and `/mcp/v1`.
- Doesn't read or write local files. The `output_path` option is off, and feeds must be public `http://` or `https://` addresses.
- Limits request size, request time, requests per minute, and concurrent requests.

For development on a single instance, `--stateful-sessions` keeps issues in memory between requests on `/mcp` and `/mcp/v1`.

For every control, see the [security model](SECURITY.md).

## Environment variables

### Server

| Variable | Default | Description |
| --- | --- | --- |
| `PORT` | `8787` | The port that the server listens on. Cloud Run sets this value. The `Dockerfile` uses `8080`. |
| `BROADSHEET_TRUST_PROXY` | `0` | Set to `1` behind Cloud Run or another proxy that you trust. The server then reads the client IP address from `X-Forwarded-For`. |
| `BROADSHEET_TRUSTED_PROXY_HOPS` | `1` | The number of trusted proxies that add an entry to `X-Forwarded-For`. |
| `BROADSHEET_RATE_LIMIT_RPM` | `30` | Requests allowed per minute from each IP address. Above the limit, the server returns `429` with a `Retry-After` header. |
| `BROADSHEET_TRUSTED_RATE_LIMIT_RPM` | `600` | Requests allowed per minute from each IP address that an assistant provider publishes. Never lower than `BROADSHEET_RATE_LIMIT_RPM`. |
| `BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS` | Not set | More IP ranges that get the higher limit, separated by commas. If a range is invalid, or broader than `/12` (IPv4) or `/32` (IPv6), the server doesn't start. |
| `BROADSHEET_MAX_CONCURRENT_REQUESTS` | `20` | `POST` requests that one container handles at the same time. Above the limit, the server returns `503` with `Retry-After: 2`. |
| `BROADSHEET_REQUEST_TIMEOUT` | `15` | Seconds to wait for a client to send its request before the server returns `408`. |
| `BROADSHEET_READ_ARTICLES` | `on` with `--transport http`, otherwise `off` | Whether the server opens the public articles that stories link to. |

### Accounts

| Variable | Default | Description |
| --- | --- | --- |
| `BROADSHEET_FIRESTORE_PROJECT` | Not set | The Google Cloud project ID. Turns on `/mcp/v2`, together with `BROADSHEET_OAUTH_CSRF_SECRET`. |
| `BROADSHEET_FIRESTORE_DB` | `broadsheet-db` | The Firestore database ID. |
| `BROADSHEET_OAUTH_ISSUER` | `https://broadsheet-mcp.cloud.run` | Your server's public HTTPS address, used in the sign-in metadata. |
| `BROADSHEET_OAUTH_CSRF_SECRET` | Not set | A random secret of 32 or more characters that signs the consent page. Mount it from Secret Manager. |
| `BROADSHEET_FIREBASE_API_KEY` | Not set | The Firebase web API key for Google Sign-In. |
| `BROADSHEET_FIREBASE_AUTH_DOMAIN` | `<project>.firebaseapp.com` | The Firebase Auth domain for Google Sign-In. |
| `BROADSHEET_OAUTH_ALLOWED_REDIRECT_HOSTS` | Not set | More redirect hosts that apps can register, separated by commas. No wildcards. To find a host that the server refused, search its logs for `refused redirect host`. |
| `BROADSHEET_DELETE_SIGN_IN` | `off` | Whether "Delete my Broadsheet data" also deletes the reader's Firebase sign-in record, never their Google account. The service account needs `firebaseauth.users.delete`. Leave it off if another app uses the same Firebase project. |
| `BROADSHEET_KEEP_ORIGINALS` | `off` | Whether `/mcp/v2` keeps what assistants send for each issue, for 90 days. Turn on expiry for `issue_originals` first. |

### Editing with Gemini

| Variable | Default | Description |
| --- | --- | --- |
| `GEMINI_API_KEY` | Not set | Needed for editing, and for Google searches in **Go deeper**. Mount it from Secret Manager. |
| `BROADSHEET_EDITOR_MODE` | `off` | `on` edits each issue, and keeps the draft of any story that fails the number and link checks. `shadow` only logs quality scores, in the background. Use `--no-cpu-throttling` with it. |
| `BROADSHEET_EDITOR_MODEL` | `gemini-helium` | The Gemini model that edits issues. |
| `BROADSHEET_EDITOR_TIMEOUT` | `10` | Seconds to wait for the edit before the server uses the draft. The wait doubles, up to 30 seconds, when the call includes articles. |
| `BROADSHEET_DEEPER_MODEL` | `gemini-2.5-flash` | The Gemini model for **Go deeper**. |

### Domain verification

| Variable | Default | Description |
| --- | --- | --- |
| `BROADSHEET_VERIFY_PATH` | Not set | A path that returns a verification token as plain text, such as `/.well-known/openai-apps-challenge`. |
| `BROADSHEET_VERIFY_TOKEN` | Not set | The token to return at `BROADSHEET_VERIFY_PATH`. |
| `BROADSHEET_GOOGLE_CONNECTED_APPS_TOKENS` | Not set | Google verification tokens, separated by commas. The server returns them as JSON at `/.well-known/google-connected-apps`. |

## Rate limits for shared assistant addresses

Many readers share an assistant provider's IP addresses, so those addresses get the higher limit. At 600 requests a minute, about 75 readers can catch up in the same minute. This is an estimate, based on 5 to 8 requests for each catch-up.

| Ranges | Source |
| --- | --- |
| [Anthropic](https://platform.claude.com/docs/en/api/ip-addresses) and [Google](https://developers.google.com/connected-apps/gpc/prerequisites) | Built in |
| [OpenAI](https://openai.com/chatgpt-connectors.json), and Google's [fetchers](https://developers.google.com/static/crawling/ipranges/user-triggered-fetchers-google.json) and [agents](https://developers.google.com/static/crawling/ipranges/user-triggered-agents.json) | Fetched at startup, then daily, when `BROADSHEET_TRUST_PROXY=1` |

If a fetch fails, the server keeps its last good copy, logs `Could not refresh IP ranges`, and tries again after five minutes. ChatGPT gets the lower limit until the first fetch succeeds.

If your logs show `429` for an address that a provider hasn't published, add its range to `BROADSHEET_TRUSTED_RATE_LIMIT_CIDRS`.

Each container counts requests separately, so several instances together allow more than either limit.

## Verify your domain

First, map your domain to the `broadsheet-mcp` service with a Google-managed TLS certificate. One service can hold both tokens.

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

3. In the console, register `https://YOUR-DOMAIN/mcp/v2` with OAuth.

To submit your server to each platform, see [Submit Broadsheet](MARKETPLACE_SUBMISSION.md).
