"""R-12 (spec mcp-enabler): refuse an MCP ``base_url`` that could aim a credential inward.

Harness component (rules.md §0): **Security**. An MCP server row's ``base_url`` decides
where a bound owner PAT (``skill_owner_secret``) or a person's bearer is sent, so the
operator door that writes it (``mcp_server_admin``) must refuse an address that points
at this pod, the node, the cloud metadata service or a private network.

Static check, no DNS lookup on purpose: the admin form must not become a network probe,
and the dial-time door (``http_gateway.fetch`` + ``api_fetch._ip_is_blocked``) already
resolves once, pins the IP, refuses redirects and re-checks loopback/link-local/metadata
on every call. This module closes what a literal URL alone can express:

* scheme ``https`` only — except an in-cluster service name (``*.svc.cluster.local``),
  which is how the gateway and the kind mocks are addressed and which may be ``http``,
  and a host under an operator-configured internal suffix
  (``AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES``, e.g. ``.frt.local`` on CI — ADR-0097);
* no ``user:pass@`` in the URL (a credential in the URL leaks into every log line);
* a literal IP host (v4, v6, IPv4-mapped v6) must not be loopback, private,
  link-local (incl. ``169.254.169.254``), reserved, multicast or unspecified —
  classified by the ONE shared predicate ``api_fetch._ip_is_blocked``;
* an all-numeric / hex host (``2130706433``, ``0x7f.1``, ``127.1``) is refused: HTTP
  clients turn those into loopback, so "not a dotted quad" is not "not an IP";
* the loopback / metadata names (``localhost``, ``*.localhost``,
  ``metadata.google.internal`` …) are refused by name.
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

#: Suffix of an in-cluster Service DNS name: the only host that may use plain ``http``
#: and resolve to a private address (it is never reachable from user input — the
#: operator writes the row).
CLUSTER_LOCAL_SUFFIX = ".svc.cluster.local"

_BLOCKED_NAMES = frozenset({
    "localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback",
    "metadata", "metadata.google.internal", "metadata.azure.com", "instance-data",
})

#: Hosts an HTTP client may read as an integer / hex / short-form IPv4.
_NUMERIC_HOST = re.compile(r"^(0x[0-9a-f]+|[0-9]+)(\.(0x[0-9a-f]+|[0-9]+))*\.?$", re.I)

_MAX_URL = 500


class UnsafeMcpUrl(ValueError):
    """The URL must not be stored. ``code`` is a stable, bounded reason."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _literal_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return None


def _http_allowed(host: str) -> bool:
    """``http`` is allowed for an in-cluster Service name, or a host under a configured
    internal suffix (ADR-0097). A host equal to the bare suffix never matches."""
    from services.api.config_integrations import get_mcp_http_internal_suffixes

    return any(host.endswith(s) for s in (CLUSTER_LOCAL_SUFFIX,
                                          *get_mcp_http_internal_suffixes()))


def assert_safe_mcp_base_url(url: str) -> str:
    """Return the stripped URL, or raise :class:`UnsafeMcpUrl`."""
    from ..activities.api_fetch import _ip_is_blocked

    text = (url or "").strip()
    if not text or len(text) > _MAX_URL:
        raise UnsafeMcpUrl("invalid_base_url", "Địa chỉ máy chủ trống hoặc quá dài.")
    parts = urlsplit(text)
    host = (parts.hostname or "").rstrip(".").lower()
    if not host or parts.scheme not in ("http", "https"):
        raise UnsafeMcpUrl("invalid_base_url", "Địa chỉ phải là URL http(s) đầy đủ.")
    if parts.username or parts.password:
        raise UnsafeMcpUrl("invalid_base_url",
                           "Địa chỉ không được kèm tài khoản/mật khẩu.")
    if parts.scheme != "https" and not _http_allowed(host):
        raise UnsafeMcpUrl("insecure_scheme",
                           "Máy chủ ngoài cụm phải dùng https.")
    if host in _BLOCKED_NAMES or host.endswith(".localhost"):
        raise UnsafeMcpUrl("blocked_host", f"Không được trỏ tới {host!r}.")
    ip = _literal_ip(host)
    if ip is not None:
        if _ip_is_blocked(str(ip), host, allow_private=False):
            raise UnsafeMcpUrl(
                "blocked_host",
                "Không được trỏ tới địa chỉ nội bộ/loopback/link-local/metadata.")
    elif _NUMERIC_HOST.match(host):
        raise UnsafeMcpUrl("blocked_host",
                           f"Tên máy {host!r} có dạng số — không được dùng làm địa chỉ.")
    return text


__all__ = ["CLUSTER_LOCAL_SUFFIX", "UnsafeMcpUrl", "assert_safe_mcp_base_url"]
