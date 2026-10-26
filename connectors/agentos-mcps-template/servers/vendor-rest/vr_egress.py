"""Egress guard of the vendor-rest adapter (spec mcp-external-gateway R-2/R-3, layer 1 of 3).

Every vendor request leaves through ``agentos_mcp_sdk.upstream.Upstream`` (the one HTTP
door: timeout, no redirects, bounded retry + jitter, latency/outcome metrics). That door
fixes the base URL but has no host allow-list of its own, so this module adds the two
checks the external zone needs, without opening a second HTTP path:

* :func:`check_base_url` — at START-UP, every profile base URL must be https (http only for
  an in-cluster ``*.svc.cluster.local`` mock), carry no credentials/query/fragment, not be
  loopback/private/link-local/metadata (IPv4-mapped IPv6 included), and its host must be in
  the allow-list rendered from ``mcp_endpoints`` (``--allowed-hosts``). Fail loud.
* :class:`GuardedTransport` — the transport ``Upstream`` is built with. It re-checks the
  host of EVERY request against the same allow-list (defence in depth: a bug that changed
  the URL can still not reach another host), forwards through the egress proxy transport
  (``--egress-proxy``, layer 3) and records the vendor response of the current call so
  the engine can read ``Retry-After`` and the vendor error code after ``Upstream`` has
  mapped the status — the response body never reaches a log or an error message.

Same rules as ``servers/jira-confluence/egress.py`` (restated: each server is its own
image; lifting both into ``agentos_mcp_sdk`` is an integration request in the T-5 handoff).
"""
from __future__ import annotations

import contextvars
import ipaddress
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx2
from agentos_mcp_sdk.contract import ToolFailure
from prometheus_client import Counter

IN_CLUSTER_SUFFIX = ".svc.cluster.local"
_BLOCKED_NAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost"})

EGRESS_REFUSED = Counter(
    "agentos_mcp_external_adapter_egress_refused_total",
    "Vendor requests refused by the adapter host allow-list", ["vendor"])


class EgressConfigError(ValueError):
    """A configured vendor URL breaks the egress rules (raised at start-up)."""


class EgressRefused(ToolFailure):
    """A request refused by the allow-list — raised before any connection is made."""


def _blocked_ip(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast
            or ip.is_reserved or ip.is_unspecified)


def parse_allowed_hosts(raw: str | None) -> frozenset[str]:
    hosts = frozenset(h.strip().lower() for h in (raw or "").split(",") if h.strip())
    if not hosts:
        raise EgressConfigError("--allowed-hosts is required (no default egress)")
    return hosts


def host_refusal(scheme: str, host: str, allowed: frozenset[str]) -> str | None:
    """Why ``scheme://host`` may not be called, or ``None`` when it may."""
    host = (host or "").lower()
    if not host:
        return "URL has no host"
    if scheme == "http" and not host.endswith(IN_CLUSTER_SUFFIX):
        return f"http is allowed only for *{IN_CLUSTER_SUFFIX}"
    if scheme not in ("https", "http"):
        return "scheme must be https"
    if host in _BLOCKED_NAMES or _blocked_ip(host):
        return f"host {host!r} is loopback/private/link-local"
    if host not in allowed:
        return f"host {host!r} is not in --allowed-hosts"
    return None


def check_base_url(url: str, allowed: frozenset[str], *, what: str) -> str:
    """Validate one profile base URL; returns it without a trailing slash."""
    try:
        parts = urlsplit(url or "")
        _ = parts.port
    except ValueError as exc:
        raise EgressConfigError(f"{what}: invalid URL") from exc
    if parts.username or parts.password or parts.query or parts.fragment:
        raise EgressConfigError(f"{what}: URL must not carry credentials, query or fragment")
    why = host_refusal(parts.scheme, parts.hostname or "", allowed)
    if why:
        raise EgressConfigError(f"{what}: {why}")
    return url.rstrip("/")


def needs_proxy(url: str) -> bool:
    """A base URL outside the cluster must go through the egress proxy."""
    return not (urlsplit(url).hostname or "").lower().endswith(IN_CLUSTER_SUFFIX)


@dataclass
class CallCapture:
    """The vendor responses of ONE tool call (the last one is what the engine inspects)."""
    responses: list[httpx2.Response] = field(default_factory=list)

    @property
    def last(self) -> httpx2.Response | None:
        return self.responses[-1] if self.responses else None


CURRENT_CALL: contextvars.ContextVar[CallCapture | None] = contextvars.ContextVar(
    "vendor_rest_current_call", default=None)


class GuardedTransport(httpx2.AsyncBaseTransport):
    """Allow-list check on every request + response capture, around the real transport."""

    def __init__(self, vendor: str, allowed: frozenset[str],
                 inner: httpx2.AsyncBaseTransport) -> None:
        self.vendor = vendor
        self._allowed = allowed
        self._inner = inner

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        why = host_refusal(request.url.scheme, request.url.host, self._allowed)
        if why:
            EGRESS_REFUSED.labels(self.vendor).inc()
            raise EgressRefused("internal", "Máy chủ công cụ từ chối gọi tới địa chỉ ngoài "
                                            "danh sách cho phép.")
        response = await self._inner.handle_async_request(request)
        capture = CURRENT_CALL.get()
        if capture is not None:
            capture.responses.append(response)
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()


def proxied_transport(proxy: str | None) -> httpx2.AsyncBaseTransport:
    """The real network transport: through the egress proxy when one is configured.

    ``trust_env=False``: the proxy comes ONLY from ``--egress-proxy`` (explicit config,
    never ``HTTPS_PROXY`` from the environment); ``retries=0``: retry policy is
    ``Upstream``'s and the engine's, never a hidden transport loop."""
    return httpx2.AsyncHTTPTransport(proxy=proxy, trust_env=False, retries=0)


__all__ = ["CURRENT_CALL", "EGRESS_REFUSED", "IN_CLUSTER_SUFFIX", "CallCapture",
           "EgressConfigError", "EgressRefused", "GuardedTransport", "check_base_url", "host_refusal",
           "needs_proxy", "parse_allowed_hosts", "proxied_transport"]
