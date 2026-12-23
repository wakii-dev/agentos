"""Guard policy store (spec ``llm-guardrails`` T-1, R-2).

``guard_policy`` is DATA, not code: per-category action + describe, allow examples,
``fail_closed`` and the ``support_contact`` (OQ-2 = ``AIX``), scoped by **surface**
and **tenant**. This module is the single read/write door.

RESOLUTION (``get_guard_policy``) — most specific wins:

  1. ``(tenant_id = <t>, surface = <s>)``       — a tenant+surface override
  2. ``(tenant_id IS NULL, surface = <s>)``     — a per-surface platform default
  3. ``(tenant_id IS NULL, surface = '*')``     — the platform default (the seed)
  4. the tracked fixture ``default_policy.json`` — DB unavailable / not seeded yet —
     with that surface's layer from ``surface_policies.json`` applied (a surface that
     declares stricter categories never falls back to a laxer policy)

Reads go through the unified :mod:`services.runtime.sot_cache` under the
``guard_policy`` namespace keyed by ``(tenant_id, surface)`` with a short TTL, and
:func:`update_guard_policy` invalidates the whole namespace AFTER its commit so an
admin edit is live on every replica immediately (no TTL wait) — mirroring
``rbac_permissions_store``.

FAIL-SAFE: any DB/cache fault degrades to the fixture default, which is itself a
complete, strict policy (``fail_closed = true``) — so the guard always has a policy
to enforce and never silently loosens.

The ``conn`` passed in MUST use ``row_factory=dict_row`` (the runtime stores do).
All SQL is parameterised.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger("agentos.runtime.ai.guard.policy_store")

#: sot_cache namespace. A short TTL backstop keeps a stale/pre-seed value from
#: lingering; correctness on an admin edit comes from the explicit invalidate.
_CACHE_NAMESPACE = "guard_policy"
_CACHE_TTL_SECONDS = 30

#: The wildcard surface — the platform default row applies to every surface.
_DEFAULT_SURFACE = "*"

_FIXTURE_PATH = Path(__file__).with_name("default_policy.json")
#: Per-surface platform defaults layered on the default fixture (mcp-external-gateway
#: R-6: ``external_publish`` adds egress categories). Seeded as ``(NULL, surface)`` rows.
_SURFACE_FIXTURE_PATH = Path(__file__).with_name("surface_policies.json")


@lru_cache(maxsize=1)
def _fixture_text() -> str:
    """The tracked fixture bytes, read once (the file never changes at runtime)."""
    return _FIXTURE_PATH.read_text(encoding="utf-8")


def load_default_policy_fixture() -> dict[str, Any]:
    """The default policy as declared in ``default_policy.json`` (a FRESH dict each
    call — ``json.loads`` of the cached text, so callers may mutate it safely).

    This is the SINGLE source the migration seeds from and the fail-safe fallback
    the resolver returns, so DB seed and code fallback can never drift."""
    return json.loads(_fixture_text())


@lru_cache(maxsize=1)
def _surface_fixture_text() -> str:
    return _SURFACE_FIXTURE_PATH.read_text(encoding="utf-8")


def surface_policy_layers() -> dict[str, dict[str, Any]]:
    """``surface → layer`` from ``surface_policies.json`` (a FRESH dict; keys starting
    with ``_`` are comments)."""
    raw = json.loads(_surface_fixture_text())
    return {k: v for k, v in raw.items() if not k.startswith("_") and isinstance(v, dict)}


def apply_surface_layer(policy: dict[str, Any], surface: str) -> dict[str, Any]:
    """``policy`` with ``surface``'s layer applied: categories merged (the layer wins on
    a clash), allow examples appended, any other key replaced. A surface with no layer
    returns ``policy`` unchanged — the ONE merge rule, shared by the seed, the fixture
    fallback and a wildcard row resolved for a layered surface."""
    layer = surface_policy_layers().get(surface)
    if not layer:
        return policy
    pol = dict(policy)
    for key, value in layer.items():
        if key == "categories":
            pol["categories"] = {**(pol.get("categories") or {}), **value}
        elif key == "allow_examples":
            base = list(pol.get("allow_examples") or [])
            pol["allow_examples"] = base + [v for v in value if v not in base]
        else:
            pol[key] = value
    return pol


def layered_policy_fixture(surface: str) -> dict[str, Any]:
    """The default fixture with ``surface``'s layer applied (what the seed writes)."""
    return apply_surface_layer(load_default_policy_fixture(), surface)


def default_policy(surface: str = _DEFAULT_SURFACE) -> dict[str, Any]:
    """The fixture default for ``surface``, shaped like a resolved policy (adds
    scope/version so a caller sees the same keys as a DB-sourced policy). ``version =
    0`` marks it as the fixture fallback (a seeded DB default is version ≥ 1)."""
    pol = layered_policy_fixture(surface)
    pol.setdefault("tenant_id", None)
    pol["surface"] = surface if surface in surface_policy_layers() else _DEFAULT_SURFACE
    pol.setdefault("version", 0)
    pol.setdefault("fail_closed", True)
    pol.setdefault("support_contact", "AIX")
    pol.setdefault("categories", {})
    pol.setdefault("allow_examples", [])
    return pol


def _row_to_policy(row: dict[str, Any]) -> dict[str, Any]:
    """Shape a ``guard_policy`` DB row (dict_row) into the resolved policy dict.

    psycopg3 decodes JSONB to Python ``dict``/``list`` already; coalesce defensively
    so a NULL column never yields ``None`` where a dict/list is expected."""
    return {
        "tenant_id": row.get("tenant_id"),
        "surface": row.get("surface") or _DEFAULT_SURFACE,
        "version": int(row.get("version") or 0),
        "categories": row.get("categories") or {},
        "allow_examples": row.get("allow_examples") or [],
        "fail_closed": bool(row.get("fail_closed", True)),
        "support_contact": row.get("support_contact") or "AIX",
    }


def _query_policy_row(conn, tenant_id: str | None, surface: str) -> dict[str, Any] | None:
    """The most-specific active policy row for ``(tenant_id, surface)`` or ``None``.

    One query ranks the candidates (tenant-specific before platform-default, exact
    surface before the ``'*'`` wildcard, newest version first) and takes the top."""
    sql = (
        "SELECT tenant_id, surface, version, categories, allow_examples, "
        "fail_closed, support_contact "
        "FROM guard_policy "
        "WHERE status = 'active' "
        "  AND surface IN (%(surface)s, %(wild)s) "
        "  AND (tenant_id = %(tenant)s OR tenant_id IS NULL) "
        "ORDER BY (tenant_id = %(tenant)s) DESC NULLS LAST, "
        "         (surface = %(surface)s) DESC, "
        "         version DESC "
        "LIMIT 1"
    )
    with conn.cursor() as cur:
        cur.execute(sql, {"surface": surface, "wild": _DEFAULT_SURFACE, "tenant": tenant_id})
        return cur.fetchone()


def _resolve_policy(conn, tenant_id: str | None, surface: str) -> dict[str, Any]:
    """Resolve the policy for ``(tenant_id, surface)``: DB row → fixture default.

    "No matching row" (fresh/unseeded DB) returns the fixture default (cacheable). A
    genuine DB error PROPAGATES so :func:`get_guard_policy` can degrade without
    caching a value born of a transient fault."""
    row = _query_policy_row(conn, tenant_id, surface)
    if row is None:
        return default_policy(surface)
    policy = _row_to_policy(row)
    if policy["surface"] == _DEFAULT_SURFACE:
        # A wildcard row won (a tenant's '*' override, or the surface row is not seeded
        # yet): layer the surface's stricter categories on top so they never drop out.
        policy = apply_surface_layer(policy, surface)
    return policy


def get_guard_policy(conn, tenant_id: str | None, surface: str) -> dict[str, Any]:
    """Resolve the guard policy for ``(tenant_id, surface)`` — tenant override >
    platform default > fixture. Cached via ``sot_cache`` (short TTL + invalidate on
    write). FAIL-SAFE: any DB/cache fault returns the strict fixture default."""
    key = f"{tenant_id or ''}\x1f{surface}"

    def _load() -> dict[str, Any]:
        return _resolve_policy(conn, tenant_id, surface)

    try:
        from services.runtime.sot_cache import cached_get

        return cached_get(_CACHE_NAMESPACE, key, _load, ttl=_CACHE_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001 - fail-safe: strict fixture default on any fault
        logger.warning(
            "guard_policy: resolve failed for (tenant=%s, surface=%s) — using fixture "
            "default: %s", tenant_id, surface, exc)
        return default_policy(surface)


def update_guard_policy(
    conn,
    *,
    tenant_id: str | None,
    surface: str,
    categories: dict[str, Any],
    allow_examples: list[Any],
    fail_closed: bool = True,
    support_contact: str = "AIX",
    updated_by: str,
) -> dict[str, Any]:
    """Upsert the policy for ``(tenant_id, surface)``, bumping ``version`` (insert ⇒
    1, update ⇒ prior + 1), and invalidate the cache AFTER commit so the change is
    live on every replica immediately. Returns the resolved new policy.

    ``categories`` / ``allow_examples`` are stored as JSONB via psycopg ``Json`` (no
    f-string interpolation). The caller owns auth (``platform.admin`` at the route)."""
    from psycopg.types.json import Json

    scope = {"tenant": tenant_id, "surface": surface}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT version FROM guard_policy "
            "WHERE coalesce(tenant_id, '') = coalesce(%(tenant)s, '') "
            "  AND surface = %(surface)s FOR UPDATE",
            scope,
        )
        existing = cur.fetchone()
        if existing is not None:
            new_version = int(existing["version"]) + 1
            cur.execute(
                "UPDATE guard_policy SET categories = %s, allow_examples = %s, "
                "fail_closed = %s, support_contact = %s, version = %s, status = 'active', "
                "updated_by = %s, updated_at = NOW() "
                "WHERE coalesce(tenant_id, '') = coalesce(%s, '') AND surface = %s "
                "RETURNING tenant_id, surface, version, categories, allow_examples, "
                "fail_closed, support_contact",
                (Json(categories), Json(allow_examples), bool(fail_closed),
                 str(support_contact), new_version, updated_by, tenant_id, surface),
            )
        else:
            cur.execute(
                "INSERT INTO guard_policy "
                "(tenant_id, surface, version, categories, allow_examples, fail_closed, "
                " support_contact, updated_by) "
                "VALUES (%s, %s, 1, %s, %s, %s, %s, %s) "
                "RETURNING tenant_id, surface, version, categories, allow_examples, "
                "fail_closed, support_contact",
                (tenant_id, surface, Json(categories), Json(allow_examples),
                 bool(fail_closed), str(support_contact), updated_by),
            )
        row = cur.fetchone()
    conn.commit()
    _invalidate()
    return _row_to_policy(row)


def _invalidate() -> None:
    """Bust the whole ``guard_policy`` namespace (best-effort). Whole-namespace (not
    per-key) so EVERY replica's L1 self-invalidates on its next read — a policy
    change must take effect everywhere at once; admin edits are rare."""
    try:
        from services.runtime.sot_cache import invalidate

        invalidate(_CACHE_NAMESPACE)
    except Exception:  # noqa: BLE001 - invalidation is best-effort; the write already committed
        logger.debug("guard_policy: cache invalidate best-effort failed", exc_info=True)


__all__ = [
    "apply_surface_layer",
    "default_policy",
    "get_guard_policy",
    "layered_policy_fixture",
    "load_default_policy_fixture",
    "surface_policy_layers",
    "update_guard_policy",
]
