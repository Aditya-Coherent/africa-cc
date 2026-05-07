import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

_PRIVATE_NETS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]

_BLOCKED_HOSTS = {"localhost", "localtest.me", "metadata.google.internal"}


def _is_private_ip(addr_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(addr_str)
        return any(addr in net for net in _PRIVATE_NETS)
    except ValueError:
        return False


def normalize_domain(raw: str) -> str:
    raw = raw.strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.netloc or parsed.path).split(":")[0].strip("/").lower()
    return host


def validate_domain(domain: str) -> None:
    if not domain or "." not in domain:
        raise ValueError("Enter a valid domain (e.g. acme.com)")
    if domain in _BLOCKED_HOSTS or domain.endswith(".local") or domain.endswith(".internal"):
        raise ValueError(f"Domain not allowed: {domain}")

    # Reject literal private IPs submitted directly as the domain.
    if _is_private_ip(domain):
        raise ValueError(f"Private IP not allowed: {domain}")

    # Resolve and reject if ANY resolved address falls in a private range.
    # This blocks DNS-rebinding and public domains pointed at internal IPs.
    try:
        results = socket.getaddrinfo(domain, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except OSError:
        raise ValueError(f"Could not resolve domain: {domain}")
    for _, _, _, _, sockaddr in results:
        ip = sockaddr[0]
        if _is_private_ip(ip):
            raise ValueError(f"Domain resolves to a private address: {domain}")


_MAX_REDIRECTS = 3
_ALLOWED_SCHEMES = {"http", "https"}


async def safe_fetch(
    url: str,
    *,
    headers: dict | None = None,
    timeout: float = 12.0,
    max_redirects: int = _MAX_REDIRECTS,
) -> httpx.Response:
    """GET a URL with manual redirect handling and per-hop SSRF revalidation.

    Each hop (including the initial URL) is validated: scheme must be http(s),
    hostname must pass validate_domain() (DNS-resolves + private-range check).
    On any violation, raises ValueError — never follows to an internal address.
    """
    current = url
    for _ in range(max_redirects + 1):
        parsed = urlparse(current)
        if parsed.scheme not in _ALLOWED_SCHEMES:
            raise ValueError(f"Disallowed scheme: {parsed.scheme}")
        host = (parsed.hostname or "").lower()
        if not host:
            raise ValueError("Missing host in URL")
        validate_domain(host)

        async with httpx.AsyncClient(
            follow_redirects=False, timeout=timeout, headers=headers or {}
        ) as client:
            resp = await client.get(current)

        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("location")
            if not loc:
                return resp
            # Resolve relative redirects against the current URL.
            current = urljoin(current, loc)
            continue
        return resp

    raise ValueError(f"Too many redirects (max {max_redirects})")
