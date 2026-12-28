"""Zero-dependency MCP OAuth 2.1 authorization server (PKCE S256, DCR, Refresh Rotation, Revocation).

Implements the MCP Authorization specification:
  - RFC 9728 Protected Resource Metadata (`/.well-known/oauth-protected-resource`)
  - RFC 8414 Authorization Server Metadata (`/.well-known/oauth-authorization-server`)
  - RFC 7591 Dynamic Client Registration (`/oauth/register`)
  - OAuth 2.1 Authorization Code + mandatory PKCE `S256` (`/oauth/authorize`, `/oauth/authorize/confirm`)
  - Token issuance & single-use refresh rotation with reuse detection (`/oauth/token`)
  - RFC 7009 Token Revocation (`/oauth/revoke`)

Security invariants:
  - Zero external Python dependencies (100% Python 3.10+ stdlib; zero `sqlite3` imports).
  - Identity-only authentication via Firebase Auth Google Sign-In verified server-side
    against Google Identity Toolkit (`accounts:lookup`) — never requests Gmail scopes.
  - Authorization codes, access tokens, and refresh tokens are stored in Firestore ONLY
    as SHA-256 hashes (never plaintext).
  - Strict redirect URI allowlist with zero wildcards.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import html as html_lib
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .cloud_memory import (
    FirestoreTimestamp,
    InMemoryFirestoreClient,
    PreconditionFailedError,
    RestFirestoreClient,
    validate_uid,
)
from .originals import KEEP_DAYS as ORIGINAL_DAYS

ACCESS_TOKEN_TTL_SECONDS = 3600  # 1 hour
REFRESH_TOKEN_TTL_SECONDS = 30 * 24 * 3600  # 30 days
AUTH_CODE_TTL_SECONDS = 300  # 5 minutes
TX_TTL_SECONDS = 600  # 10 minutes
SUPPORTED_SCOPES = ("broadsheet:read", "broadsheet:write")
SUPPORTED_SCOPE_SET = frozenset(SUPPORTED_SCOPES)

DEFAULT_ALLOWED_REDIRECT_HOSTS = frozenset(
    {
        "claude.ai",
        "claude.com",
        "chatgpt.com",
        "chat.openai.com",
        "oauth-redirect.googleusercontent.com",
        "oauth-redirect-sandbox.googleusercontent.com",
        "gemini.google.com",
        "developers.google.com",
        "agent.meta.ai",
        "localhost",
        "127.0.0.1",
    }
)

# Muse signs in from either Meta host, and also registers its credential-test page. muse.ai is a consumer site,
# so allow these exact addresses instead of the whole host.
MUSE_CALLBACKS = (
    "https://agent.meta.ai/api/hatch/oauth/callback",
    "https://muse.ai/api/hatch/oauth/callback",
)
# The Antigravity app, CLI, and IDE all return here, and show a code for the reader to paste back.
ANTIGRAVITY_CALLBACK = "https://antigravity.google/oauth-callback"
ALLOWED_REDIRECT_URIS = frozenset(
    {*MUSE_CALLBACKS, "https://platform.muse.ai/oauth/credential-test/callback", ANTIGRAVITY_CALLBACK}
)

# Public clients for apps that ask the reader for a client ID instead of registering. They have no secret:
# PKCE and the exact callbacks protect sign-in. Changing an ID here disconnects everyone who used it.
BUILTIN_CLIENTS: dict[str, dict[str, Any]] = {
    "muse": {
        "client_id": "muse",
        "client_name": "Muse",
        "redirect_uris": list(MUSE_CALLBACKS),
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    },
}
MAX_STATE_CHARS = 2048

_PKCE_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")
_PKCE_VERIFIER_RE = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
_CLIENT_ID_RE = re.compile(r"^bs_client_[a-f0-9]{16,40}$")
_LOGGABLE_HOST_RE = re.compile(r"^[a-z0-9.-]{1,253}$")


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _utc_iso(when: dt.datetime | None = None) -> str:
    t = when or _utc_now()
    return t.isoformat().replace("+00:00", "Z")


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(str(raw).encode("utf-8")).hexdigest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(raw: str) -> bytes:
    pad = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode((raw + pad).encode("ascii"))


def compute_pkce_s256(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return _b64url_encode(digest)


def verify_pkce_s256(code_verifier: str, expected_challenge: str) -> bool:
    if not _PKCE_VERIFIER_RE.fullmatch(str(code_verifier or "")):
        return False
    if not _PKCE_CHALLENGE_RE.fullmatch(str(expected_challenge or "")):
        return False
    actual = compute_pkce_s256(code_verifier)
    return hmac.compare_digest(actual, expected_challenge)


def verify_firebase_id_token_via_rest(id_token: str, *, api_key: str, timeout: float = 8.0) -> dict[str, Any]:
    """Verify a Firebase Auth ID token server-side via Google Identity Toolkit `accounts:lookup`."""
    tok = str(id_token or "").strip()
    key = str(api_key or "").strip()
    if not tok or len(tok) > 8192:
        raise ValueError("Invalid Firebase ID token.")
    if not key:
        raise ValueError("Firebase API key is not configured on this server.")
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={urllib.parse.quote(key, safe='')}"
    body = json.dumps({"idToken": tok}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")[:240]
        raise ValueError(f"Google sign-in verification failed ({exc.code}): {err}") from exc
    except Exception as exc:
        raise ValueError(f"Google sign-in verification unavailable: {exc}") from exc

    users = data.get("users") if isinstance(data, dict) else None
    if not isinstance(users, list) or not users or not isinstance(users[0], dict):
        raise ValueError("Google sign-in token did not match an active user.")
    user = users[0]
    uid = str(user.get("localId") or "").strip()
    if not uid:
        raise ValueError("Verified user record missing localId.")
    if user.get("disabled"):
        raise ValueError("User account is disabled.")
    return {
        "uid": validate_uid(uid),
        "email_verified": bool(user.get("emailVerified", False)),
    }


def delete_firebase_account_via_rest(uid: str, *, project_id: str, access_token: str, timeout: float = 8.0) -> None:
    """Delete a reader's sign-in record. The server's account needs `firebaseauth.users.delete`."""
    project = urllib.parse.quote(project_id, safe="")
    req = urllib.request.Request(
        f"https://identitytoolkit.googleapis.com/v1/projects/{project}/accounts:delete",
        data=json.dumps({"localId": validate_uid(uid)}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "X-Goog-User-Project": project_id,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        # An earlier request may have deleted it already.
        if "USER_NOT_FOUND" not in exc.read().decode("utf-8", errors="replace"):
            raise


class OAuthError(Exception):
    """Structured OAuth 2.1 error response."""

    def __init__(self, error: str, description: str, *, status: int = 400, refused_host: str = "") -> None:
        super().__init__(description)
        self.error = error
        self.description = description
        self.status = status
        # Set only when a redirect host is not on the allowlist. Safe to log: anything unusual becomes "invalid".
        self.refused_host = (
            (refused_host if _LOGGABLE_HOST_RE.fullmatch(refused_host) else "invalid") if refused_host else ""
        )

    def to_dict(self) -> dict[str, str]:
        return {"error": self.error, "error_description": self.description}


class BroadsheetOAuthServer:
    """MCP OAuth 2.1 server backed by Firestore (`oauth_clients`, `oauth_codes`, `oauth_tokens`)."""

    def __init__(
        self,
        db: RestFirestoreClient | InMemoryFirestoreClient,
        *,
        issuer_url: str,
        csrf_secret: str,
        firebase_api_key: str = "",
        firebase_auth_domain: str = "",
        firebase_project_id: str = "",
        allowed_redirect_hosts: set[str] | frozenset[str] | None = None,
        id_token_verifier: Callable[[str], dict[str, Any]] | None = None,
        account_deleter: Callable[[str], None] | None = None,
    ) -> None:
        self.db = db
        self.issuer_url = issuer_url.rstrip("/")
        self.resource_url = f"{self.issuer_url}/mcp/v2"
        if not csrf_secret or len(csrf_secret) < 16:
            raise ValueError("csrf_secret must be at least 16 characters.")
        self._csrf_key = csrf_secret.encode("utf-8")
        self.firebase_api_key = firebase_api_key.strip()
        self.firebase_auth_domain = firebase_auth_domain.strip()
        self.firebase_project_id = firebase_project_id.strip()

        hosts = set(DEFAULT_ALLOWED_REDIRECT_HOSTS)
        if allowed_redirect_hosts:
            hosts.update(h.strip().lower() for h in allowed_redirect_hosts if h.strip())
        extra_env = os.environ.get("BROADSHEET_OAUTH_ALLOWED_REDIRECT_HOSTS", "")
        for part in extra_env.split(","):
            h = part.strip().lower()
            if h:
                hosts.add(h)
        self.allowed_redirect_hosts = frozenset(hosts)
        self._id_token_verifier = id_token_verifier or (
            lambda tok: verify_firebase_id_token_via_rest(tok, api_key=self.firebase_api_key)
        )
        # Off by default, because other apps in the same Firebase project would lose the account too.
        self._account_deleter = account_deleter
        if not account_deleter and os.environ.get("BROADSHEET_DELETE_SIGN_IN", "").strip().lower() in ("1", "on", "true"):
            self._account_deleter = self._delete_firebase_account

    # --- Discovery metadata (RFC 9728 & RFC 8414) ---

    def protected_resource_metadata(self) -> dict[str, Any]:
        return {
            "resource": self.resource_url,
            "authorization_servers": [self.issuer_url],
            "scopes_supported": ["broadsheet:read", "broadsheet:write"],
            "bearer_methods_supported": ["header"],
            "resource_documentation": "https://github.com/naheed/broadsheet/blob/main/PRIVACY.md",
        }

    def authorization_server_metadata(self) -> dict[str, Any]:
        return {
            "issuer": self.issuer_url,
            "authorization_endpoint": f"{self.issuer_url}/oauth/authorize",
            "token_endpoint": f"{self.issuer_url}/oauth/token",
            "registration_endpoint": f"{self.issuer_url}/oauth/register",
            "revocation_endpoint": f"{self.issuer_url}/oauth/revoke",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": ["broadsheet:read", "broadsheet:write"],
        }

    def www_authenticate_header(self, *, error: str = "", description: str = "") -> str:
        parts = [
            f'resource_metadata="{self.issuer_url}/.well-known/oauth-protected-resource"',
            f'scope="{" ".join(SUPPORTED_SCOPES)}"',
        ]
        if error:
            parts.append(f'error="{error}"')
        if description:
            safe_desc = description.replace('"', "'")[:180]
            parts.append(f'error_description="{safe_desc}"')
        return "Bearer " + ", ".join(parts)

    # --- Redirect URI validation ---

    def validate_redirect_uri(self, uri: str) -> str:
        raw = str(uri or "").strip()
        if not raw or len(raw) > 512 or "*" in raw:
            raise OAuthError("invalid_redirect_uri", "Redirect URI is missing, too long, or contains wildcards.")
        try:
            parsed = urllib.parse.urlsplit(raw)
        except ValueError as exc:
            raise OAuthError("invalid_redirect_uri", "Redirect URI is malformed.") from exc
        if parsed.fragment or parsed.username or parsed.password:
            raise OAuthError("invalid_redirect_uri", "Redirect URI must not include fragments or credentials.")
        host = (parsed.hostname or "").lower()
        scheme = parsed.scheme.lower()
        if host in ("localhost", "127.0.0.1"):
            if scheme not in ("http", "https"):
                raise OAuthError("invalid_redirect_uri", "Loopback redirect URI must use http or https.")
        else:
            if scheme != "https":
                raise OAuthError("invalid_redirect_uri", "Non-loopback redirect URI must use https.")
        if host not in self.allowed_redirect_hosts and raw not in ALLOWED_REDIRECT_URIS:
            raise OAuthError(
                "invalid_redirect_uri",
                f"Redirect host '{host}' is not on Broadsheet's allowed OAuth client list.",
                refused_host=host or "invalid",
            )
        return raw

    # --- Dynamic Client Registration (RFC 7591) ---

    def register_client(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise OAuthError("invalid_client_metadata", "Registration payload must be a JSON object.")
        raw_uris = payload.get("redirect_uris")
        if not isinstance(raw_uris, list) or not raw_uris or len(raw_uris) > 5:
            raise OAuthError("invalid_redirect_uri", "Provide 1 to 5 redirect_uris.")
        redirect_uris = [self.validate_redirect_uri(str(u)) for u in raw_uris]

        auth_method = str(payload.get("token_endpoint_auth_method") or "none").strip()
        if auth_method != "none":
            raise OAuthError("invalid_client_metadata", "Only public PKCE clients (token_endpoint_auth_method='none') are supported.")

        client_name = str(payload.get("client_name") or "MCP Client").strip()[:100] or "MCP Client"
        client_id = f"bs_client_{secrets.token_hex(12)}"
        now_iso = _utc_iso()
        doc = {
            "client_id": client_id,
            "client_name": client_name,
            "redirect_uris": redirect_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "created_at": now_iso,
        }
        self.db.create_doc(f"oauth_clients/{client_id}", doc)
        return {
            "client_id": client_id,
            "client_name": client_name,
            "redirect_uris": redirect_uris,
            "grant_types": doc["grant_types"],
            "response_types": doc["response_types"],
            "token_endpoint_auth_method": "none",
        }

    def _get_client(self, client_id: str) -> dict[str, Any]:
        cid = str(client_id or "").strip()
        if cid in BUILTIN_CLIENTS:
            return BUILTIN_CLIENTS[cid]
        if not _CLIENT_ID_RE.fullmatch(cid):
            raise OAuthError("invalid_client", "Unknown or invalid client_id.")
        doc = self.db.get_doc(f"oauth_clients/{cid}")
        if not doc:
            raise OAuthError("invalid_client", "Client is not registered.")
        return doc

    def client_name(self, client_id: str) -> str:
        """Return the name that an app registered with, or an empty string."""
        try:
            return str(self._get_client(client_id).get("client_name") or "")
        except OAuthError:
            return ""

    # --- Signed stateless consent transaction token ---

    def _sign_tx(self, data: dict[str, Any]) -> str:
        raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
        body_b64 = _b64url_encode(raw)
        sig = hmac.new(self._csrf_key, body_b64.encode("ascii"), hashlib.sha256).digest()
        return f"{body_b64}.{_b64url_encode(sig)}"

    def _verify_tx(self, token: str) -> dict[str, Any]:
        raw = str(token or "").strip()
        if "." not in raw:
            raise OAuthError("invalid_request", "Malformed authorization session token.")
        body_b64, sig_b64 = raw.split(".", 1)
        expected = _b64url_encode(hmac.new(self._csrf_key, body_b64.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig_b64, expected):
            raise OAuthError("invalid_request", "Invalid authorization session signature.")
        try:
            data = json.loads(_b64url_decode(body_b64).decode("utf-8"))
        except Exception as exc:
            raise OAuthError("invalid_request", "Corrupted authorization session.") from exc
        if not isinstance(data, dict) or int(data.get("exp") or 0) < int(_utc_now().timestamp()):
            raise OAuthError("invalid_request", "Authorization session expired. Please reconnect.")
        return data

    # --- Authorization Endpoint (`GET /oauth/authorize`) ---

    def build_authorize_page(self, query_params: dict[str, str], *, keep_originals: bool = False) -> tuple[str, str]:
        """Validate OAuth 2.1 params and return `(html_page, signed_tx)`.

        `keep_originals` says whether this server keeps what assistants send, so the page can tell the reader.
        """
        response_type = str(query_params.get("response_type") or "").strip()
        if response_type != "code":
            raise OAuthError("unsupported_response_type", "Only response_type=code is supported.")

        client = self._get_client(query_params.get("client_id", ""))
        redirect_uri = str(query_params.get("redirect_uri") or "").strip()
        if redirect_uri not in (client.get("redirect_uris") or []):
            raise OAuthError("invalid_redirect_uri", "redirect_uri does not match registered client.")

        method = str(query_params.get("code_challenge_method") or "").strip()
        challenge = str(query_params.get("code_challenge") or "").strip()
        if method != "S256" or not _PKCE_CHALLENGE_RE.fullmatch(challenge):
            raise OAuthError("invalid_request", "PKCE S256 code_challenge is required.")

        resource = str(query_params.get("resource") or "").strip()
        if resource and not resource.rstrip("/").startswith(self.issuer_url):
            raise OAuthError("invalid_target", "Requested resource does not match this Broadsheet server.")

        state = str(query_params.get("state") or "")
        if len(state) > MAX_STATE_CHARS:
            raise OAuthError("invalid_request", f"state must be at most {MAX_STATE_CHARS} characters.")
        raw_scope = str(query_params.get("scope") or "").strip()[:120]
        scope = self._normalize_scopes(raw_scope)
        tx_payload = {
            "client_id": client["client_id"],
            "client_name": str(client.get("client_name") or "MCP Client"),
            "redirect_uri": redirect_uri,
            "code_challenge": challenge,
            "state": state,
            "scope": scope,
            "nonce": secrets.token_hex(8),
            "exp": int(_utc_now().timestamp()) + TX_TTL_SECONDS,
        }
        tx = self._sign_tx(tx_payload)
        fb_cfg = json.dumps(
            {
                "apiKey": self.firebase_api_key,
                "authDomain": self.firebase_auth_domain,
                "projectId": self.firebase_project_id,
            }
        ).replace("</", "<\\/")
        client_name_esc = html_lib.escape(tx_payload["client_name"])
        tx_esc = json.dumps(tx).replace("</", "<\\/")
        originals_line = (
            "\n      <li>What your assistant sends for each issue, including passages from your emails, "
            f"is kept for {ORIGINAL_DAYS} days.</li>"
            if keep_originals
            else ""
        )

        page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Connect Broadsheet</title>
  <style>
    :root {{ color-scheme: light dark; }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      padding: 24px; background: #faf8f4; color: #181715;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", ui-sans-serif, sans-serif;
    }}
    .card {{
      width: 100%; max-width: 440px; padding: 32px 28px; background: #ffffff;
      border: 1px solid #e6e1d7; border-radius: 12px;
      box-shadow: 0 10px 30px rgba(24, 23, 21, 0.08);
    }}
    h1 {{
      margin: 0 0 6px; font-family: Georgia, "Iowan Old Style", serif; font-weight: 500;
      font-size: 1.55rem; letter-spacing: 0.06em; text-transform: uppercase;
    }}
    .sub {{ margin: 0 0 18px; font-size: 0.94rem; line-height: 1.5; }}
    .list {{ list-style: none; margin: 16px 0 22px; padding: 0; font-size: 0.86rem; }}
    .list li {{ padding: 8px 0; border-top: 1px solid #e6e1d7; }}
    .list a {{ color: inherit; }}
    .btn {{
      width: 100%; padding: 12px 16px; border: 0; border-radius: 8px; cursor: pointer;
      background: #8f2d24; color: #ffffff; font-size: 0.95rem; font-weight: 600;
    }}
    .btn:disabled {{ opacity: 0.55; cursor: default; }}
    .err {{
      display: none; margin-top: 14px; padding: 10px 12px; border-radius: 8px;
      background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; font-size: 0.84rem;
    }}
    /* Keep this last: these rules have the same specificity as the light ones above. */
    @media (prefers-color-scheme: dark) {{
      body {{ background: #111214; color: #ebe8e1; }}
      .card {{ background: #181a1e; border-color: #282a30; }}
      .list li {{ border-color: #282a30; }}
      .err {{ background: #2c1719; color: #fca5a5; border-color: #5f2526; }}
    }}
  </style>
  <script src="https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js"></script>
  <script src="https://www.gstatic.com/firebasejs/10.14.1/firebase-auth-compat.js"></script>
</head>
<body>
  <main class="card">
    <h1>Broadsheet</h1>
    <p class="sub">Sign in so that <strong>{client_name_esc}</strong> can pick up where you left off.</p>
    <ul class="list">
      <li>Signing in doesn't let Broadsheet open your Gmail.</li>
      <li>We keep the content you share with us to serve you, including your preferences, the stories in your issues and how they develop, the stories you save, and what you mark read.</li>{originals_line}
      <li>We also keep a record of which links and emails we've covered, and when your sources were last checked.</li>
      <li>To delete it all, ask your assistant to delete your Broadsheet data. <a href="https://github.com/naheed/broadsheet/blob/main/PRIVACY.md" target="_blank" rel="noopener">Read the privacy policy</a>.</li>
    </ul>
    <button id="signInBtn" class="btn" type="button">Continue with Google</button>
    <div id="errBox" class="err" role="alert"></div>
  </main>
  <script>
    (function () {{
      const cfg = {fb_cfg};
      const tx = {tx_esc};
      const btn = document.getElementById("signInBtn");
      const errBox = document.getElementById("errBox");
      function showError(msg) {{
        errBox.textContent = msg;
        errBox.style.display = "block";
        btn.disabled = false;
      }}
      if (!cfg.apiKey || !cfg.authDomain) {{
        showError("Firebase Auth is not configured on this server.");
        return;
      }}
      firebase.initializeApp(cfg);
      const auth = firebase.auth();
      const provider = new firebase.auth.GoogleAuthProvider();
      async function completeWithUser(user) {{
        btn.disabled = true;
        btn.textContent = "Connecting...";
        const idToken = await user.getIdToken(true);
        const resp = await fetch("/oauth/authorize/confirm", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ tx: tx, id_token: idToken }})
        }});
        const data = await resp.json();
        if (!resp.ok || !data.redirect_to) {{
          showError(data.error_description || data.error || "Sign-in could not be completed.");
          return;
        }}
        window.location.assign(data.redirect_to);
      }}
      auth.getRedirectResult().then(res => {{
        if (res && res.user) completeWithUser(res.user);
      }}).catch(err => showError(err.message || "Redirect sign-in failed."));
      btn.addEventListener("click", async () => {{
        errBox.style.display = "none";
        btn.disabled = true;
        try {{
          const res = await auth.signInWithPopup(provider);
          await completeWithUser(res.user);
        }} catch (err) {{
          if (err && (err.code === "auth/popup-blocked" || err.code === "auth/operation-not-supported-in-this-environment")) {{
            auth.signInWithRedirect(provider);
          }} else {{
            showError((err && err.message) || "Google sign-in was cancelled.");
          }}
        }}
      }});
    }})();
  </script>
</body>
</html>
"""
        return page, tx

    def confirm_authorization(self, payload: dict[str, Any]) -> dict[str, str]:
        if not isinstance(payload, dict):
            raise OAuthError("invalid_request", "Expected JSON object.")
        tx_data = self._verify_tx(str(payload.get("tx") or ""))
        id_token = str(payload.get("id_token") or "").strip()
        if not id_token:
            raise OAuthError("invalid_request", "Missing Firebase ID token.")
        try:
            verified = self._id_token_verifier(id_token)
        except ValueError as exc:
            raise OAuthError("access_denied", str(exc), status=401) from exc

        uid = validate_uid(str(verified["uid"]))
        auth_code = secrets.token_urlsafe(32)
        code_hash = _sha256_hex(auth_code)
        now = _utc_now()
        code_exp = _utc_iso(now + dt.timedelta(seconds=AUTH_CODE_TTL_SECONDS))
        self.db.create_doc(
            f"oauth_codes/{code_hash}",
            {
                "code_hash": code_hash,
                "uid": uid,
                "client_id": tx_data["client_id"],
                "redirect_uri": tx_data["redirect_uri"],
                "code_challenge": tx_data["code_challenge"],
                "scope": tx_data["scope"],
                "used": False,
                "created_at": _utc_iso(now),
                "expires_at": code_exp,
                "ttl_at": FirestoreTimestamp(code_exp),
            },
        )
        qs = {"code": auth_code}
        if tx_data.get("state"):
            qs["state"] = str(tx_data["state"])
        sep = "&" if "?" in tx_data["redirect_uri"] else "?"
        return {"redirect_to": f"{tx_data['redirect_uri']}{sep}{urllib.parse.urlencode(qs)}"}

    # --- Token Exchange & Refresh Rotation (`POST /oauth/token`) ---

    @staticmethod
    def _normalize_scopes(raw_scope: str, *, default_all: bool = True) -> str:
        parts = [s.strip() for s in str(raw_scope or "").split() if s.strip()]
        if not parts:
            return " ".join(SUPPORTED_SCOPES) if default_all else ""
        unknown = [s for s in parts if s not in SUPPORTED_SCOPE_SET]
        if unknown:
            raise OAuthError(
                "invalid_scope",
                f"Unsupported scope(s): {', '.join(sorted(set(unknown)))}.",
            )
        ordered = [s for s in SUPPORTED_SCOPES if s in parts]
        return " ".join(ordered)

    def _is_family_revoked(self, family_id: str) -> bool:
        if not family_id:
            return False
        sentinel = self.db.get_doc(f"oauth_tokens/fam_{family_id}")
        return bool(sentinel and sentinel.get("revoked"))

    def _issue_token_pair(
        self,
        *,
        uid: str,
        client_id: str,
        scope: str,
        family_id: str | None = None,
    ) -> dict[str, Any]:
        fam = family_id or secrets.token_hex(12)
        if self._is_family_revoked(fam):
            raise OAuthError("invalid_grant", "Token family was revoked.")
        now = _utc_now()
        access_tok = f"bs_at_{secrets.token_urlsafe(32)}"
        refresh_tok = f"bs_rt_{secrets.token_urlsafe(32)}"
        at_hash = _sha256_hex(access_tok)
        rt_hash = _sha256_hex(refresh_tok)
        at_exp = _utc_iso(now + dt.timedelta(seconds=ACCESS_TOKEN_TTL_SECONDS))
        rt_exp = _utc_iso(now + dt.timedelta(seconds=REFRESH_TOKEN_TTL_SECONDS))

        at_doc = {
            "token_hash": at_hash,
            "token_type": "access",
            "uid": uid,
            "client_id": client_id,
            "scope": scope,
            "family_id": fam,
            "revoked": False,
            "created_at": _utc_iso(now),
            "expires_at": at_exp,
            "ttl_at": FirestoreTimestamp(at_exp),
        }
        rt_doc = {
            "token_hash": rt_hash,
            "token_type": "refresh",
            "uid": uid,
            "client_id": client_id,
            "scope": scope,
            "family_id": fam,
            "revoked": False,
            "created_at": _utc_iso(now),
            "expires_at": rt_exp,
            "ttl_at": FirestoreTimestamp(rt_exp),
        }
        self.db.create_doc(f"oauth_tokens/{at_hash}", at_doc)
        self.db.create_doc(f"oauth_tokens/{rt_hash}", rt_doc)

        # Post-write check: if a concurrent reuse-detection loser flagged this family while
        # we were writing the replacement pair, immediately revoke both and fail closed.
        if self._is_family_revoked(fam):
            at_doc["revoked"] = True
            rt_doc["revoked"] = True
            self.db.set_doc(f"oauth_tokens/{at_hash}", at_doc)
            self.db.set_doc(f"oauth_tokens/{rt_hash}", rt_doc)
            raise OAuthError("invalid_grant", "Refresh token family was revoked due to concurrent reuse.")

        return {
            "access_token": access_tok,
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
            "refresh_token": refresh_tok,
            "scope": scope,
        }

    def _revoke_family(self, family_id: str) -> None:
        if not family_id:
            return
        now = _utc_now()
        sentinel_exp = _utc_iso(now + dt.timedelta(seconds=REFRESH_TOKEN_TTL_SECONDS + 86400))
        # Write the family-revocation sentinel FIRST so any concurrent winner still
        # creating replacement tokens sees it in its post-write check and self-revokes.
        self.db.set_doc(
            f"oauth_tokens/fam_{family_id}",
            {
                "token_type": "family_revocation",
                "family_id": family_id,
                "revoked": True,
                "revoked_at": _utc_iso(now),
                "ttl_at": FirestoreTimestamp(sentinel_exp),
            },
        )
        for doc_id, doc in self.db.list_docs("oauth_tokens", page_size=250):
            if doc.get("family_id") == family_id and not doc.get("revoked"):
                doc["revoked"] = True
                self.db.set_doc(f"oauth_tokens/{doc_id}", doc)

    def exchange_token(self, params: dict[str, str]) -> dict[str, Any]:
        grant_type = str(params.get("grant_type") or "").strip()
        client_id = str(params.get("client_id") or "").strip()
        if not client_id:
            raise OAuthError("invalid_client", "Missing client_id.")
        self._get_client(client_id)
        now_iso = _utc_iso()

        if grant_type == "authorization_code":
            code = str(params.get("code") or "").strip()
            verifier = str(params.get("code_verifier") or "").strip()
            redirect_uri = str(params.get("redirect_uri") or "").strip()
            if not code or not verifier or not redirect_uri:
                raise OAuthError("invalid_request", "code, code_verifier, and redirect_uri are required.")

            code_hash = _sha256_hex(code)
            doc, update_time = self.db.get_doc_with_meta(f"oauth_codes/{code_hash}")
            if not doc:
                raise OAuthError("invalid_grant", "Authorization code is invalid or expired.")
            if doc.get("used"):
                raise OAuthError("invalid_grant", "Authorization code has already been used.")
            if str(doc.get("expires_at") or "") <= now_iso:
                self.db.delete_doc(f"oauth_codes/{code_hash}")
                raise OAuthError("invalid_grant", "Authorization code has expired.")
            if doc.get("client_id") != client_id or doc.get("redirect_uri") != redirect_uri:
                raise OAuthError("invalid_grant", "Authorization code does not match client or redirect_uri.")
            if not verify_pkce_s256(verifier, str(doc.get("code_challenge") or "")):
                raise OAuthError("invalid_grant", "PKCE code_verifier verification failed.")

            # Atomically consume single-use code via server-side updateTime precondition
            # before issuing tokens (protects against concurrent Cloud Run requests).
            doc["used"] = True
            try:
                self.db.update_doc_if_unmodified(f"oauth_codes/{code_hash}", doc, update_time=update_time)
            except PreconditionFailedError as exc:
                raise OAuthError("invalid_grant", "Authorization code has already been used.") from exc

            granted_scope = self._normalize_scopes(str(doc.get("scope") or ""))
            return self._issue_token_pair(
                uid=validate_uid(str(doc["uid"])),
                client_id=client_id,
                scope=granted_scope,
            )

        if grant_type == "refresh_token":
            refresh_tok = str(params.get("refresh_token") or "").strip()
            if not refresh_tok:
                raise OAuthError("invalid_request", "refresh_token is required.")
            rt_hash = _sha256_hex(refresh_tok)
            doc, update_time = self.db.get_doc_with_meta(f"oauth_tokens/{rt_hash}")
            if not doc or doc.get("token_type") != "refresh":
                raise OAuthError("invalid_grant", "Invalid refresh token.")
            if doc.get("client_id") != client_id:
                raise OAuthError("invalid_grant", "Refresh token does not belong to this client.")
            family_id = str(doc.get("family_id") or "")
            if doc.get("revoked") or self._is_family_revoked(family_id):
                # Reuse of rotated refresh token -> revoke entire token family!
                self._revoke_family(family_id)
                raise OAuthError("invalid_grant", "Refresh token was already rotated or revoked.")
            if str(doc.get("expires_at") or "") <= now_iso:
                raise OAuthError("invalid_grant", "Refresh token has expired.")

            original_scope = self._normalize_scopes(str(doc.get("scope") or ""))
            req_scope_raw = str(params.get("scope") or "").strip()
            if req_scope_raw:
                req_scope = self._normalize_scopes(req_scope_raw, default_all=False)
                if not set(req_scope.split()).issubset(set(original_scope.split())):
                    raise OAuthError("invalid_scope", "Requested scope exceeds original grant.")
                effective_scope = req_scope
            else:
                effective_scope = original_scope

            # Atomically consume refresh token via server-side updateTime precondition
            # before issuing replacements. A lost race signals concurrent reuse -> revoke family!
            doc["revoked"] = True
            try:
                self.db.update_doc_if_unmodified(f"oauth_tokens/{rt_hash}", doc, update_time=update_time)
            except PreconditionFailedError as exc:
                self._revoke_family(family_id)
                raise OAuthError("invalid_grant", "Refresh token was already rotated or revoked.") from exc

            return self._issue_token_pair(
                uid=validate_uid(str(doc["uid"])),
                client_id=client_id,
                scope=effective_scope,
                family_id=family_id,
            )

        raise OAuthError("unsupported_grant_type", f"Unsupported grant_type '{grant_type}'.")

    # --- Revocation (`POST /oauth/revoke`, RFC 7009) ---

    def revoke_token(self, params: dict[str, str]) -> dict[str, Any]:
        tok = str(params.get("token") or "").strip()
        if not tok:
            return {"revoked": False}
        tok_hash = _sha256_hex(tok)
        doc = self.db.get_doc(f"oauth_tokens/{tok_hash}")
        if doc:
            doc["revoked"] = True
            self.db.set_doc(f"oauth_tokens/{tok_hash}", doc)
            if doc.get("token_type") == "refresh":
                self._revoke_family(str(doc.get("family_id") or ""))
        return {"revoked": True}

    def revoke_all_user_tokens(self, uid: str) -> int:
        u = validate_uid(uid)
        count = 0
        for doc_id, doc in self.db.list_docs("oauth_tokens", page_size=250):
            if doc.get("token_type") in ("access", "refresh") and doc.get("uid") == u and not doc.get("revoked"):
                doc["revoked"] = True
                self.db.set_doc(f"oauth_tokens/{doc_id}", doc)
                count += 1
        return count

    def _delete_firebase_account(self, uid: str) -> None:
        if not self.firebase_project_id or not isinstance(self.db, RestFirestoreClient):
            raise RuntimeError("Firebase is not configured on this server.")
        delete_firebase_account_via_rest(
            uid, project_id=self.firebase_project_id, access_token=self.db.token_provider.get_token()
        )

    def delete_sign_in_account(self, uid: str) -> bool:
        """Delete the reader's sign-in record. Returns False if that is off or fails."""
        if not self._account_deleter:
            return False
        try:
            self._account_deleter(validate_uid(uid))
        except Exception as exc:
            code = getattr(exc, "code", "")
            print(f"[broadsheet-oauth] sign-in record not deleted: {type(exc).__name__} {code}".rstrip(), file=sys.stderr)
            return False
        return True

    # --- Bearer Auth Verification ---

    def verify_bearer_token(self, auth_header: str | None) -> dict[str, str] | None:
        raw = str(auth_header or "").strip()
        if not raw.lower().startswith("bearer "):
            return None
        tok = raw[7:].strip()
        if not tok or len(tok) > 512:
            return None
        tok_hash = _sha256_hex(tok)
        doc = self.db.get_doc(f"oauth_tokens/{tok_hash}")
        if not doc:
            return None
        if doc.get("token_type") != "access" or doc.get("revoked"):
            return None
        if str(doc.get("expires_at") or "") <= _utc_iso():
            return None
        return {
            "uid": validate_uid(str(doc["uid"])),
            "client_id": str(doc.get("client_id") or ""),
            "scope": str(doc.get("scope") or ""),
        }
