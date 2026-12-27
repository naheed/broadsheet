"""URL hygiene: unwrap Gmail/Google redirect wrappers and strip tracking parameters."""

from __future__ import annotations

import hashlib
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlparse, urlunparse

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "dclid",
    "mc_cid",
    "mc_eid",
    "igsh",
    "igshid",
    "ref_src",
    "ref_url",
    "si",
    "cio_link_id",
    "hashed_user",
    "mkt_tok",
    "oly_enc_id",
    "oly_anon_id",
    "_hsenc",
    "_hsmi",
    "vero_id",
    "vero_conv",
    "s_cid",
}

PRIVATE_WEBMAIL_HOSTS = frozenset(
    {
        "mail.google.com",
        "outlook.live.com",
        "outlook.office.com",
        "outlook.office365.com",
        "outlook.cloud.microsoft",
        "mail.yahoo.com",
        "mail.proton.me",
        "mail.icloud.com",
    }
)

# Google Search grounding returns these instead of the publisher's address.
SEARCH_REDIRECT_HOSTS = frozenset({"vertexaisearch.cloud.google.com"})

# Mailchimp archive pages put the subscriber's ID in `e`. Other sites use `e` for real content.
_MAILCHIMP_ARCHIVE_HOSTS = ("mailchi.mp", "campaign-archive.com")


def _is_subscriber_param(host: str, key: str, value: str) -> bool:
    """Return True for "View in browser" params that identify or sign in one subscriber."""
    if key == "token" and value.startswith("eyJ"):  # A signed JWT, such as Substack's
        return True
    return key == "e" and any(host == h or host.endswith("." + h) for h in _MAILCHIMP_ARCHIVE_HOSTS)


def unwrap_url(url: str) -> str:
    """Unwrap Gmail/Google redirect links and strip tracking query params purely offline.

    This performs string/query parsing only — it never contacts remote tracking or redirect
    servers over the network. Rejects non-HTTP(S) schemes (e.g., javascript:, data:, file:).
    """
    u = (url or "").strip()
    if not u:
        return ""
    if "google.com/url?" in u:
        try:
            parsed = urlparse(u)
            qs = parse_qs(parsed.query)
            if qs.get("q"):
                u = unquote(qs["q"][0]).strip()
        except Exception:
            pass

    try:
        parsed = urlparse(u)
        if parsed.scheme and parsed.scheme.lower() not in ("http", "https"):
            return ""
        if parsed.query:
            host = (parsed.hostname or "").lower()
            kept = [
                (k, v)
                for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
                and not _is_subscriber_param(host, k.lower(), v)
            ]
            u = urlunparse(parsed._replace(query=urlencode(kept, doseq=True)))
    except Exception:
        pass

    return u


def publisher_from_url(url: str) -> str:
    """Extract a clean human-readable publisher domain (without leading www.)."""
    try:
        host = urlparse(url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host or "source"
    except Exception:
        return "source"


def is_private_webmail_url(url: str) -> bool:
    """Return True for webmail client URLs (kept ephemeral in rendered issues, never persisted)."""
    try:
        parsed = urlparse((url or "").strip())
        host = (parsed.hostname or "").lower()
        return host in PRIVATE_WEBMAIL_HOSTS
    except Exception:
        return False


def is_search_redirect_url(url: str) -> bool:
    """Return True for a search redirect, which hides the publisher's own address."""
    try:
        return (urlparse((url or "").strip()).hostname or "").lower() in SEARCH_REDIRECT_HOSTS
    except Exception:
        return False


def is_unstorable_url(url: str) -> bool:
    """Return True for links that are never stored or counted as seen."""
    return is_private_webmail_url(url) or is_search_redirect_url(url)


def article_key(url: str) -> str:
    """Return one address for an article, whether or not a link has `www.`, a final slash, or a #section."""
    cleaned = unwrap_url(url)
    try:
        parsed = urlparse(cleaned)
        host = parsed.netloc.lower()
    except Exception:
        return cleaned
    if parsed.scheme.lower() not in ("http", "https") or not host:
        return cleaned
    # Some sites put the page itself after "#/" or "#!".
    fragment = parsed.fragment if parsed.fragment.startswith(("/", "!")) else ""
    return urlunparse(
        parsed._replace(scheme="https", netloc=host.removeprefix("www."), path=parsed.path.rstrip("/"), fragment=fragment)
    )


def _hash16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def article_hash(url: str) -> str:
    """Return the hash that identifies an article link."""
    return _hash16(article_key(url))


def article_hashes(url: str) -> list[str]:
    """Return every hash an article may be stored under. Older records kept `www.`, slashes, and `http`."""
    key = article_key(url)
    found = [key]
    parsed = urlparse(key)
    if parsed.netloc:
        for scheme in ("https", "http"):
            for www in ("", "www."):
                for slash in ("", "/"):
                    found.append(
                        urlunparse(parsed._replace(scheme=scheme, netloc=www + parsed.netloc, path=parsed.path + slash))
                    )
    found.append(unwrap_url(url))
    return list(dict.fromkeys(_hash16(x) for x in found))


def is_homepage_url(url: str) -> bool:
    """Return True when an HTTP(S) URL points only to a bare domain root with no article path."""
    try:
        parsed = urlparse((url or "").strip())
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return False
        path = (parsed.path or "").strip()
        return path in ("", "/") and not parsed.query and not parsed.fragment
    except Exception:
        return False
