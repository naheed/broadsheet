"""SSRF-safe HTTP(S) fetching with DNS-rebinding IP pinning, redirect validation, and streaming byte caps (stdlib only)."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Callable, Iterable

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
    """Raised when a URL fails SSRF, scheme, DNS-rebinding, redirect, or payload-size checks."""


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


def resolve_and_validate_public_url(
    url: str,
    *,
    allow_hosts: Iterable[str] | None = None,
    require_https: bool = False,
) -> tuple[str, str, str]:
    """Validate that `url` targets a public HTTP(S) host and return `(clean_url, hostname, pinned_ip)`.

    Resolves DNS once and rejects the URL if ANY returned IP address is loopback, private,
    link-local, multicast, reserved, or unspecified. Callers should connect directly to
    `pinned_ip` (preserving Host header and TLS SNI for `hostname`) to prevent DNS rebinding.
    """
    raw = (url or "").strip()
    if not raw:
        raise URLSecurityError("URL must not be empty.")

    parsed = urllib.parse.urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    allowed_schemes = ("https",) if require_https else ("http", "https")
    if scheme not in allowed_schemes:
        raise URLSecurityError(
            f"Blocked URL scheme '{scheme or '(none)'}': only {', '.join(allowed_schemes)} allowed."
        )

    if parsed.username or parsed.password:
        raise URLSecurityError("URLs containing embedded credentials are not allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise URLSecurityError("URL is missing a valid hostname.")

    if hostname in BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in BLOCKED_SUFFIXES):
        raise URLSecurityError(f"Blocked internal/local hostname '{hostname}'.")

    if allow_hosts is not None and not _host_matches_allowlist(hostname, allow_hosts):
        raise URLSecurityError(f"Hostname '{hostname}' is outside the allowed host list.")

    # Check literal IP first (handles IPv4/IPv6 literals parsed by urllib)
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_forbidden_ip(literal_ip):
            raise URLSecurityError(f"Blocked non-public IP address '{literal_ip}'.")
        return raw, hostname, str(literal_ip)

    # Resolve DNS once and verify EVERY returned address is globally routable
    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        addr_infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise URLSecurityError(f"Could not resolve hostname '{hostname}': {exc}") from exc

    if not addr_infos:
        raise URLSecurityError(f"No DNS addresses returned for hostname '{hostname}'.")

    pinned_ip = ""
    for info in addr_infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError as exc:
            raise URLSecurityError(f"Invalid resolved IP '{ip_str}' for '{hostname}'.") from exc
        if _is_forbidden_ip(ip_obj):
            raise URLSecurityError(f"Blocked non-public destination IP '{ip_obj}' for hostname '{hostname}'.")
        if not pinned_ip:
            pinned_ip = str(ip_obj)

    return raw, hostname, pinned_ip


def validate_public_url(
    url: str,
    *,
    allow_hosts: Iterable[str] | None = None,
    require_https: bool = False,
) -> str:
    """Validate that `url` targets a public HTTP(S) host; returns normalized URL or raises URLSecurityError."""
    clean_url, _, _ = resolve_and_validate_public_url(
        url,
        allow_hosts=allow_hosts,
        require_https=require_https,
    )
    return clean_url


def _make_pinned_http_connection(pinned_ips: dict[str, str]):
    class _PinnedHTTPConnection(http.client.HTTPConnection):
        def connect(self) -> None:
            host_key = (self.host or "").strip().lower().rstrip(".")
            pinned = pinned_ips.get(host_key)
            if not pinned:
                raise URLSecurityError(f"Refusing unpinned HTTP connection to '{self.host}'.")
            self.sock = socket.create_connection((pinned, self.port), self.timeout, self.source_address)
            if self._tunnel_host:
                self._tunnel()

    return _PinnedHTTPConnection


def _make_pinned_https_connection(pinned_ips: dict[str, str], ssl_context: ssl.SSLContext):
    class _PinnedHTTPSConnection(http.client.HTTPSConnection):
        def __init__(self, host, port=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **kwargs):
            kwargs.pop("context", None)
            super().__init__(host, port=port, timeout=timeout, source_address=source_address, context=ssl_context, **kwargs)

        def connect(self) -> None:
            host_key = (self.host or "").strip().lower().rstrip(".")
            pinned = pinned_ips.get(host_key)
            if not pinned:
                raise URLSecurityError(f"Refusing unpinned HTTPS connection to '{self.host}'.")
            raw_sock = socket.create_connection((pinned, self.port), self.timeout, self.source_address)
            if self._tunnel_host:
                self.sock = raw_sock
                self._tunnel()
                server_hostname = self._tunnel_host
            else:
                server_hostname = self.host
            # Preserve exact TLS SNI & hostname certificate verification against original hostname
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=server_hostname)

    return _PinnedHTTPSConnection


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, pinned_ips: dict[str, str]) -> None:
        super().__init__()
        self._conn_cls = _make_pinned_http_connection(pinned_ips)

    def http_open(self, req):
        return self.do_open(self._conn_cls, req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, pinned_ips: dict[str, str], ssl_context: ssl.SSLContext | None = None) -> None:
        ctx = ssl_context or ssl.create_default_context()
        super().__init__(context=ctx)
        self._conn_cls = _make_pinned_https_connection(pinned_ips, ctx)

    def https_open(self, req):
        return self.do_open(self._conn_cls, req)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """HTTP redirect handler that caps hop count, re-validates every hop, and pins resolved IPs."""

    def __init__(
        self,
        *,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        allow_hosts: Iterable[str] | None = None,
        require_https: bool = False,
        pinned_ips: dict[str, str] | None = None,
        on_redirect: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._on_redirect = on_redirect
        self._max_redirects = max_redirects
        self._allow_hosts = list(allow_hosts) if allow_hosts is not None else None
        self._require_https = require_https
        self._pinned_ips = pinned_ips if pinned_ips is not None else {}
        self._redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._redirect_count += 1
        if self._redirect_count > self._max_redirects:
            raise URLSecurityError(f"Exceeded maximum redirect limit ({self._max_redirects}).")
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        clean_url, hostname, pinned_ip = resolve_and_validate_public_url(
            resolved,
            allow_hosts=self._allow_hosts,
            require_https=self._require_https,
        )
        if self._on_redirect is not None:
            self._on_redirect(clean_url)
        self._pinned_ips[hostname] = pinned_ip
        return super().redirect_request(req, fp, code, msg, headers, clean_url)


def safe_fetch_bytes(
    url: str,
    *,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    headers: dict[str, str] | None = None,
    allow_hosts: Iterable[str] | None = None,
    require_https: bool = False,
    deadline: float | None = None,
    on_redirect: Callable[[str], None] | None = None,
) -> bytes:
    """Fetch a public HTTP(S) resource with DNS-rebinding IP pinning, redirect caps, and streaming byte limits.

    `timeout` limits each wait on the network. `deadline`, a `time.monotonic()` value, limits the whole download.
    `on_redirect` gets each new address before it is opened, and can raise an error to stop there.
    """
    clean_url, hostname, pinned_ip = resolve_and_validate_public_url(
        url,
        allow_hosts=allow_hosts,
        require_https=require_https,
    )
    pinned_ips: dict[str, str] = {hostname: pinned_ip}
    redirect_handler = _SafeRedirectHandler(
        max_redirects=max_redirects,
        allow_hosts=allow_hosts,
        require_https=require_https,
        pinned_ips=pinned_ips,
        on_redirect=on_redirect,
    )
    opener = urllib.request.build_opener(
        _PinnedHTTPHandler(pinned_ips),
        _PinnedHTTPSHandler(pinned_ips),
        redirect_handler,
    )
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

        is_gzip = (resp.headers.get("Content-Encoding") or "").strip().lower() == "gzip"
        decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS) if is_gzip else None
        chunks: list[bytes] = []
        wire_total = 0
        out_total = 0
        chunk_size = 65536
        while True:
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("The download took too long.")
            # read1 returns what has arrived, so a site that sends a few bytes at a time can't outlast the deadline.
            chunk = resp.read(chunk_size) if deadline is None else resp.read1(chunk_size)
            if not chunk:
                break
            wire_total += len(chunk)
            if wire_total > max_bytes:
                raise URLSecurityError(f"Remote response exceeded maximum allowed size ({max_bytes} bytes).")
            if decompressor is not None:
                data_in = chunk
                while data_in:
                    remaining = max_bytes - out_total
                    out = decompressor.decompress(data_in, remaining + 1)
                    out_total += len(out)
                    if out_total > max_bytes or decompressor.unconsumed_tail:
                        raise URLSecurityError(
                            f"Remote gzip response exceeded maximum allowed decompressed size ({max_bytes} bytes)."
                        )
                    if out:
                        chunks.append(out)
                    if decompressor.eof:
                        # Support concatenated multi-member gzip streams (e.g. SSR HTML streaming)
                        data_in = decompressor.unused_data
                        decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    else:
                        data_in = b""
            else:
                out_total += len(chunk)
                chunks.append(chunk)
        if decompressor is not None:
            tail = decompressor.flush(max_bytes - out_total + 1)
            out_total += len(tail)
            if out_total > max_bytes:
                raise URLSecurityError(
                    f"Remote gzip response exceeded maximum allowed decompressed size ({max_bytes} bytes)."
                )
            if tail:
                chunks.append(tail)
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
    deadline: float | None = None,
    on_redirect: Callable[[str], None] | None = None,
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
        deadline=deadline,
        on_redirect=on_redirect,
    )
    return raw.decode("utf-8", errors="replace")
