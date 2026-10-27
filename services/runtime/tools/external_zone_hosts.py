"""The external-zone host list ``http_gateway.fetch`` refuses (spec mcp-external-gateway R-12).

Harness: **Security** — no second path to a vendor. A worker/api process must reach a
vendor SaaS (Meta, TikTok, Zalo, …) only through ``agentos-mcp-external-gateway``, where
the egress guard, approval hash, data-class policy and token vault apply. A direct
``http_gateway.fetch`` to a vendor host would skip all of them, so it is refused.

ONE list, ONE source — the external-zone registry:

* ``mcp_endpoints.allowed_hosts`` of every ``zone='external'`` row (all environments: a
  ci worker must not reach the prod host either) — the same rows
  ``render_gateway_values()["egress_allow_list"]`` renders for the egress proxy;
* every URL host of every ``vendor_profiles`` row (any status: a retired vendor is still
  a vendor);
* floor: the same profile documents as shipped in ``workforce_seed/vendor_profiles``
  (what the platform seed loads), so a process whose DB read fails, or a fresh DB, still
  refuses every known vendor.

Degrade-to-resolvable: a failed DB read keeps the last good DB set + the floor and logs a
warning; it never empties the list. A host matches when it is listed or is a subdomain
of a listed host.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

logger = logging.getLogger("agentos.runtime.tools.external_zone_hosts")

SEED_DIR = Path(__file__).resolve().parents[1] / "workforce_seed" / "vendor_profiles"
#: How often a process re-reads the registry (an admin adding a vendor converges within it).
REFRESH_INTERVAL_S = 30.0

_lock = threading.Lock()
_state: dict = {"at": float("-inf"), "dsn": None, "hosts": frozenset()}


def _host(url: object) -> str:
    return (urlsplit(str(url or "")).hostname or "").lower().rstrip(".")


def profile_hosts(profile: dict) -> set[str]:
    """Hosts of every URL in a vendor profile (``vendor_profiles._urls``: OAuth + base/MCP)."""
    from .vendor_profiles import _urls

    return {h for _path, _env, url in _urls(profile) if (h := _host(url))}


@lru_cache(maxsize=1)
def seed_hosts() -> frozenset[str]:
    """The floor: hosts of the shipped vendor profile documents."""
    hosts: set[str] = set()
    for path in sorted(SEED_DIR.rglob("*.json")):
        hosts |= profile_hosts(json.loads(path.read_text(encoding="utf-8")))
    return frozenset(hosts)


def registry_hosts(conn) -> frozenset[str]:
    """Hosts of the external-zone registry in the DB (endpoints + vendor profiles)."""
    hosts: set[str] = set()
    with conn.cursor() as cur:
        cur.execute("SELECT allowed_hosts FROM mcp_endpoints WHERE zone = 'external'")
        for row in cur.fetchall():
            value = row["allowed_hosts"] if isinstance(row, dict) else row[0]
            hosts |= {_host(f"https://{h}") for h in value or []}
        cur.execute("SELECT profile FROM vendor_profiles")
        for row in cur.fetchall():
            hosts |= profile_hosts((row["profile"] if isinstance(row, dict) else row[0]) or {})
    hosts.discard("")
    return frozenset(hosts)


def _db_hosts() -> frozenset[str]:
    from services.api.config import get_db_url

    dsn = get_db_url()
    now = time.monotonic()
    with _lock:
        if _state["dsn"] == dsn and now - _state["at"] < REFRESH_INTERVAL_S:
            return _state["hosts"]
    if not dsn or not dsn.startswith(("postgresql://", "postgres://")):
        return frozenset()
    try:
        from ..db_pool import pooled_connection

        with pooled_connection(dsn) as conn:
            hosts = registry_hosts(conn)
    except Exception as exc:  # noqa: BLE001 - degrade: keep the last good set + the floor
        logger.warning("external-zone host registry not read (%s); last known set kept",
                       type(exc).__name__)
        with _lock:
            _state.update(at=now, dsn=dsn)
            return _state["hosts"]
    with _lock:
        _state.update(at=now, dsn=dsn, hosts=hosts)
    return hosts


def external_hosts() -> frozenset[str]:
    """The current external-zone host list (floor ∪ registry)."""
    return seed_hosts() | _db_hosts()


def matches(host: str, hosts: frozenset[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in hosts)


def is_external_host(host: str) -> bool:
    """True when ``host`` belongs to the external zone (listed, or a subdomain of one)."""
    return bool(host) and matches(host, external_hosts())


def reset_cache() -> None:
    """Forget the cached registry read (tests, or right after an admin write)."""
    with _lock:
        _state.update(at=float("-inf"), dsn=None, hosts=frozenset())


__all__ = ["REFRESH_INTERVAL_S", "SEED_DIR", "external_hosts", "is_external_host", "matches",
           "profile_hosts", "registry_hosts", "reset_cache", "seed_hosts"]
