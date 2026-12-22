"""URL hygiene: unwrap Gmail/Google redirect wrappers and strip tracking parameters."""

from __future__ import annotations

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
}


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
            kept = [
                (k, v)
                for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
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
