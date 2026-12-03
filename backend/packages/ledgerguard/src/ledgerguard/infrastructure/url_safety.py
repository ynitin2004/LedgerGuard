"""SSRF guard for webhook URLs (SECURITY.md).

A merchant chooses the URL, and our server makes the request, so a malicious URL could
reach internal services (metadata endpoints, databases, admin panels). Rules:
- ``https`` only (``http`` only with ``allow_insecure``, for the local receiver stub);
- no credentials in the URL; a host is required;
- every address the host resolves to must be public: no loopback, private, link-local,
  multicast, reserved or unspecified ranges (IPv4 and IPv6), unless ``allow_private``;
- checked at registration **and again before every send** (DNS can change), and the
  sender never follows redirects. Residual risk: DNS rebinding between the check and
  the connect; M10 adds an egress proxy.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeUrlError(ValueError):
    """The URL must not be called by the webhook sender."""


def check_webhook_url(
    url: str, *, allow_insecure: bool = False, allow_private: bool = False
) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ({"https", "http"} if allow_insecure else {"https"}):
        raise UnsafeUrlError("webhook URL must use https")
    if not parts.hostname:
        raise UnsafeUrlError("webhook URL needs a host")
    if parts.username or parts.password:
        raise UnsafeUrlError("webhook URL must not contain credentials")
    if len(url) > 2048:
        raise UnsafeUrlError("webhook URL is too long")
    if allow_private:
        return url
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeUrlError("webhook host does not resolve") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
        ):
            raise UnsafeUrlError(f"webhook host resolves to a non-public address ({address})")
    return url
