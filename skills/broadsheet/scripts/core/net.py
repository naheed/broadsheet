"""SSRF-safe HTTP(S) fetching with redirect re-validation and byte caps (stdlib only)."""

from __future__ import annotations

import ipaddress
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterable

DEFAULT_TIMEOUT_SECONDS = 20
DEFAULT_MAX_BYTES = 5 * 1024 * 1024  # 5 MiB
DEFAULT_MAX_REDIRECTS = 5

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "instance-data",
}

BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".localdomain",
)


class URLSecurityError(ValueError):
    """Raised when a URL fails SSRF, scheme, redirect, or payload-size checks."""


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return _is_forbidden_ip(ip_obj.ipv4_mapped)
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _host_matches_allowlist(hostname: str, allow_hosts: Iterable[str]) -> bool:
    host = hostname.lower().rstrip(".")
    for allowed in allow_hosts:
        a = allowed.lower().rstrip(".")
        if host == a or host.endswith(f".{a}"):
            return True
    return False


def validate_public_url(
    url: str,
    *,
    allow_hosts: Iterable[str] | None = None,
    require_https: bool = False,
) -> str:
    """Validate that `url` targets a public HTTP(S) host (no localhost, private, or metadata IPs).

    Returns the normalized URL string if safe; raises `URLSecurityError` otherwise.
    """
    raw = (url or "").strip()
    if not raw:
        raise URLSecurityError("URL must not be empty.")

    parsed = urllib.parse.urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    allowed_schemes = ("https",) if require_https else ("http", "https")
    if scheme not in allowed_schemes:
        raise URLSecurityError(f"Blocked URL scheme '{scheme or '(none)'}': only {', '.join(allowed_schemes)} allowed.")

    if parsed.username or parsed.password:
        raise URLSecurityError("URLs containing embedded credentials are not allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise URLSecurityError("URL is missing a valid hostname.")

    if hostname in BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in BLOCKED_SUFFIXES):
        raise URLSecurityError(f"Blocked internal/local hostname '{hostname}'.")

    if allow_hosts is not None and not _host_matches_allowlist(hostname, allow_hosts):
        raise URLSecurityError(f"Hostname '{hostname}' is outside the allowed host list.")

    # Check literal IP first (handles decimal/hex/IPv6 forms parsed by urllib)
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_forbidden_ip(literal_ip):
            raise URLSecurityError(f"Blocked non-public IP address '{literal_ip}'.")
        return raw

    # Resolve DNS and ensure EVERY returned address is globally routable
    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        addr_infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise URLSecurityError(f"Could not resolve hostname '{hostname}': {exc}") from exc

    if not addr_infos:
        raise URLSecurityError(f"No DNS addresses returned for hostname '{hostname}'.")

    for info in addr_infos:
        sockaddr = info[4]
        ip_str = sockaddr[0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError as exc:
            raise URLSecurityError(f"Invalid resolved IP '{ip_str}' for '{hostname}'.") from exc
        if _is_forbidden_ip(ip_obj):
            raise URLSecurityError(f"Blocked non-public destination IP '{ip_obj}' for hostname '{hostname}'.")

    return raw


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """HTTP redirect handler that caps hop count and re-validates every redirect target."""

    def __init__(
        self,
        *,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        allow_hosts: Iterable[str] | None = None,
        require_https: bool = False,
    ) -> None:
        super().__init__()
        self._max_redirects = max_redirects
        self._allow_hosts = list(allow_hosts) if allow_hosts is not None else None
        self._require_https = require_https
        self._redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._redirect_count += 1
        if self._redirect_count > self._max_redirects:
            raise URLSecurityError(f"Exceeded maximum redirect limit ({self._max_redirects}).")
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validate_public_url(
            resolved,
            allow_hosts=self._allow_hosts,
            require_https=self._require_https,
        )
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def safe_fetch_bytes(
    url: str,
    *,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    headers: dict[str, str] | None = None,
    allow_hosts: Iterable[str] | None = None,
    require_https: bool = False,
) -> bytes:
    """Fetch a public HTTP(S) resource with SSRF validation, redirect caps, and response byte limits."""
    clean_url = validate_public_url(url, allow_hosts=allow_hosts, require_https=require_https)
    redirect_handler = _SafeRedirectHandler(
        max_redirects=max_redirects,
        allow_hosts=allow_hosts,
        require_https=require_https,
    )
    opener = urllib.request.build_opener(redirect_handler)
    req = urllib.request.Request(clean_url, headers=headers or {})

    with opener.open(req, timeout=timeout) as resp:
        content_length = resp.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    raise URLSecurityError(
                        f"Remote response Content-Length ({content_length} bytes) exceeds limit ({max_bytes} bytes)."
                    )
            except ValueError:
                pass

        chunks: list[bytes] = []
        total = 0
        chunk_size = 65536
        while True:
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise URLSecurityError(f"Remote response exceeded maximum allowed size ({max_bytes} bytes).")
            chunks.append(chunk)
        return b"".join(chunks)


def safe_fetch_text(
    url: str,
    *,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    headers: dict[str, str] | None = None,
    allow_hosts: Iterable[str] | None = None,
    require_https: bool = False,
) -> str:
    """Fetch a public HTTP(S) text resource safely and decode as UTF-8."""
    raw = safe_fetch_bytes(
        url,
        timeout=timeout,
        max_bytes=max_bytes,
        max_redirects=max_redirects,
        headers=headers,
        allow_hosts=allow_hosts,
        require_https=require_https,
    )
    return raw.decode("utf-8", errors="replace")
