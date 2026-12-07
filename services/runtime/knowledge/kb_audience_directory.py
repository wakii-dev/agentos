"""The groups and roles a KB document's audience may name (spec kb-audience-directory-picker).

ONE place builds the directory set for a tenant. Everything that needs it reads it here:
``GET /kb/audience-options`` (R-1), the write doors' ``assert_audience_known`` (R-4/R-5)
and the ``audience_unmatched`` warning (R-7). It lives in the runtime because
``kb_warnings`` (runtime) needs it too; the API only imports it.

* **groups** — every group of the realm (``KeycloakAdminGroups.list_groups``), by full
  ``path``: the exact string the token's ``groups`` claim carries
  (``oidc-group-membership-mapper``, ``full.path=true``) and ``kb_acl_predicates`` matches
  on. Groups of ANOTHER tenant (``/chains/<t>`` with ``t`` ≠ the caller's tenant) are left
  out (OQ-1).
* **roles** — (realm roles ∪ client roles of the audience client ``KEYCLOAK_AUDIENCE``)
  ∩ ``auth.VALID_ROLES`` minus the implicit roles: the same reading as
  ``_admin_users_roles``, except that a failed read is an ERROR here, not a fallback to
  realm-only (a short list would turn a valid role into "not in the directory").

A directory that cannot answer raises :class:`DirectoryUnavailableError` — never an empty
set. The result is cached in-process per tenant for :data:`CACHE_TTL_SECONDS`; a failure is
remembered for :data:`OUTAGE_BACKOFF_SECONDS` (callers get the error at once, never a set).
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from ..keycloak_client import DirectoryUnavailableError

#: How long a tenant's directory set is served from memory. The warnings tab reads the set
#: on every open; without this each open is a Keycloak walk. Consequence: a group created
#: in Keycloak can take up to this long to become selectable / stop being reported.
CACHE_TTL_SECONDS = 300.0

GROUP, ROLE = "group", "role"


@dataclass(frozen=True)
class AudienceOptions:
    """``groups`` / ``roles``: tuples of ``{"value", "label"}``, sorted by value."""

    groups: tuple[dict[str, str], ...]
    roles: tuple[dict[str, str], ...]

    def as_dict(self) -> dict[str, list[dict[str, str]]]:
        return {"groups": [dict(g) for g in self.groups],
                "roles": [dict(r) for r in self.roles]}

    def known_pairs(self) -> frozenset[tuple[str, str]]:
        """``("group", path)`` / ``("role", name)`` — the pairs ``normalize_audience`` yields."""
        return frozenset({(GROUP, g["value"]) for g in self.groups}
                         | {(ROLE, r["value"]) for r in self.roles})


def _entries(values: Iterable[str]) -> tuple[dict[str, str], ...]:
    return tuple({"value": v, "label": v} for v in sorted(set(values)))


def _build(client: Any, tenant_id: str) -> AudienceOptions:
    from services.api.auth import IMPLICIT_ROLES, VALID_ROLES
    from services.api.auth_claims import tenant_of_group_path
    from services.api.config import KEYCLOAK_AUDIENCE

    paths = [g["path"] for g in client.list_groups()]
    groups = [p for p in paths if tenant_of_group_path(p) in ("", tenant_id)]
    names = {r.get("name", "") for r in client.list_realm_roles()}
    client_uuid = client.get_client_uuid(KEYCLOAK_AUDIENCE)  # None: dedicated realm
    if client_uuid:
        names |= {r.get("name", "") for r in client.list_client_roles(client_uuid)}
    return AudienceOptions(_entries(groups), _entries(names & (VALID_ROLES - IMPLICIT_ROLES)))


#: After the directory failed for a tenant, every caller (picker, write doors, warnings)
#: gets :class:`DirectoryUnavailableError` at once for this long instead of queueing for
#: another walk through the admin client's bounded retry (review !1091 lượt 2). Only the
#: FAILURE is remembered — never an empty or partial set — so it still fails loud.
OUTAGE_BACKOFF_SECONDS = 30.0

_cache: dict[str, tuple[float, AudienceOptions]] = {}
_down: dict[str, tuple[float, str]] = {}   # tenant → (until, reason)
_lock = threading.Lock()
_tenant_locks: dict[str, threading.Lock] = {}
_clock = time.monotonic  # test seam (never patch the time module itself)


def _fetch_lock(tenant_id: str) -> threading.Lock:
    """One realm walk at a time PER TENANT: tenants never wait on each other."""
    with _lock:
        return _tenant_locks.setdefault(tenant_id, threading.Lock())


def clear_cache() -> None:
    """Forget every cached set and remembered outage (tests)."""
    with _lock:
        _cache.clear()
        _down.clear()


def options(tenant_id: str, *, client: Any = None,
            now: Callable[[], float] | None = None) -> AudienceOptions:
    """The directory set for ``tenant_id`` (cached, see :data:`CACHE_TTL_SECONDS`).

    SYNC I/O on a cache miss — async callers go through ``run_in_threadpool``.
    ``client`` / ``now`` are test seams (default: the realm-admin client, the monotonic
    clock); an injected client still goes through the cache, so tests ``clear_cache()``.
    Raises :class:`DirectoryUnavailableError` when the directory cannot answer."""
    clock = now or _clock

    def cached() -> AudienceOptions | None:
        with _lock:
            down = _down.get(tenant_id)
            if down is not None and down[0] > clock():
                raise DirectoryUnavailableError(
                    f"directory unavailable (outage remembered for "
                    f"{OUTAGE_BACKOFF_SECONDS:.0f}s): {down[1]}")
            hit = _cache.get(tenant_id)
            return hit[1] if hit is not None and hit[0] > clock() else None

    found = cached()
    if found is not None:
        return found
    from .. import keycloak_client

    # Concurrent misses of ONE tenant wait for the walk in progress, then reuse its
    # result — the fresh set, or the remembered outage.
    with _fetch_lock(tenant_id):
        found = cached()
        if found is not None:
            return found
        try:
            with keycloak_client.directory_errors():
                found = _build(client or keycloak_client.get_keycloak_admin_client(),
                               tenant_id)
        except DirectoryUnavailableError as exc:
            with _lock:
                _down[tenant_id] = (clock() + OUTAGE_BACKOFF_SECONDS, exc.reason)
            raise
        with _lock:
            _cache[tenant_id] = (clock() + CACHE_TTL_SECONDS, found)
            _down.pop(tenant_id, None)
    return found


def unmatched(pairs: Iterable[tuple[str, str]],
              known: frozenset[tuple[str, str]]) -> list[dict[str, str]]:
    """The group / role ``pairs`` that are not in ``known`` as ``[{"kind", "value"}]``
    (``all`` is never unmatched)."""
    return [{"kind": k, "value": v} for k, v in pairs
            if k in (GROUP, ROLE) and (k, v) not in known]


__all__ = ["CACHE_TTL_SECONDS", "OUTAGE_BACKOFF_SECONDS", "AudienceOptions",
           "DirectoryUnavailableError",
           "clear_cache", "options", "unmatched"]
