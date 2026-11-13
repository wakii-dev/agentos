"""Egress guard for jira-confluence (spec mcp-enabler R-12): which hosts this server may call.

Pattern taken from AI Context Engine ``app/security/egress_guard.py`` (AIN @5b8f1c86,
read-only port source) and narrowed: there is no runtime allow-list service and no
opt-in flag — the guard is always on and runs once, at start-up, on every configured
base URL. A URL that fails it stops the server (fail loud), it is never "fixed up".

Rules for a base URL (Jira, Confluence, artifact store):

* scheme ``https``; ``http`` only for an in-cluster Service (``*.svc.cluster.local``);
* no userinfo, query or fragment (credentials never ride in a URL);
* the host is listed in ``--allowed-hosts`` (exact, case-insensitive match);
* an IP-literal host is refused when it is loopback, private, link-local (incl. the
  cloud metadata address), multicast, reserved or unspecified — IPv4-mapped IPv6
  included — and ``localhost`` is refused by name.

Redirects are never followed (``agentos_mcp_sdk.upstream`` sets
``follow_redirects=False``), and every request path is built from schema-validated
arguments (``catalog.json`` patterns), so the host cannot change after start-up.
A URL the upstream hands back (an attachment ``content`` link) is reduced to a path
on the configured base by :func:`same_origin_path` or refused.
"""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

_IN_CLUSTER_SUFFIX = ".svc.cluster.local"
_BLOCKED_NAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost"})


class EgressConfigError(ValueError):
    """A configured upstream URL breaks the egress rules (raised at start-up)."""


@dataclass(frozen=True)
class Origin:
    scheme: str
    host: str
    port: int | None
    base_path: str

    @property
    def url(self) -> str:
        port = f":{self.port}" if self.port else ""
        return f"{self.scheme}://{self.host}{port}{self.base_path}"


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


def check_base_url(url: str, allowed_hosts: frozenset[str], *, what: str) -> Origin:
    """Validate one base URL against the rules above; returns its normalised origin."""
    try:
        parts = urlsplit(url or "")
        port = parts.port
    except ValueError as exc:
        raise EgressConfigError(f"{what}: invalid URL") from exc
    host = (parts.hostname or "").lower()
    if not host:
        raise EgressConfigError(f"{what}: URL has no host")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise EgressConfigError(f"{what}: URL must not carry credentials, query or fragment")
    if parts.scheme == "http" and not host.endswith(_IN_CLUSTER_SUFFIX):
        raise EgressConfigError(f"{what}: http is allowed only for *{_IN_CLUSTER_SUFFIX}")
    if parts.scheme not in ("https", "http"):
        raise EgressConfigError(f"{what}: scheme must be https")
    if host in _BLOCKED_NAMES or _blocked_ip(host):
        raise EgressConfigError(f"{what}: host {host!r} is loopback/private/link-local")
    if host not in allowed_hosts:
        raise EgressConfigError(f"{what}: host {host!r} is not in --allowed-hosts")
    return Origin(parts.scheme, host, port, parts.path.rstrip("/"))


def same_origin_path(url: str, origin: Origin, *, prefix: str = "/",
                     allow_query: bool = False) -> str | None:
    """``url`` as a path relative to ``origin`` when it is on the SAME origin and under
    ``origin.base_path + prefix``; otherwise ``None`` (the caller refuses it).
    ``allow_query`` keeps the query (a presigned object-store GET carries its grant
    there)."""
    try:
        parts = urlsplit(url or "")
        port = parts.port
    except ValueError:
        return None
    if (parts.scheme, (parts.hostname or "").lower(), port) != (
            origin.scheme, origin.host, origin.port):
        return None
    if parts.username or parts.password or parts.fragment:
        return None
    if (parts.query and not allow_query) or ".." in unquote(parts.path).split("/"):
        return None
    full = origin.base_path + prefix
    if not parts.path.startswith(full):
        return None
    rel = parts.path[len(origin.base_path):]
    return f"{rel}?{parts.query}" if parts.query else rel


__all__ = ["EgressConfigError", "Origin", "check_base_url", "parse_allowed_hosts",
           "same_origin_path"]
