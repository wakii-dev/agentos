"""Tenant stamping for tenant-scoped rows — ``tenant_id = ''`` is never a tenant (TD-1207).

The workforce / lifecycle tables (``workers``, ``org_units``, ``worker_capabilities``,
``workflow_versions``, ``workflow_schedules``, ``run_steps``, ``audit_events``) used to
declare ``tenant_id TEXT NOT NULL DEFAULT ''``. Every writer that left the column out
therefore produced an "untagged" row, and readers such as the roster treated '' as
"visible to every tenant" — a fail-OPEN tenancy hole. Migration
``tenant_id_not_blank`` backfills those rows, drops the default and adds
``CHECK (tenant_id <> '')``; this module is the ONE place writers get a tenant from
when the caller has none.

Decision (TD-1207, B 2026-10-22: ``frt`` and ``ho`` are one head office, canonical
``frt``): a row that no business tenant owns — the bootstrap roster, the sentinel
workers, the platform department catalog, a system audit event — belongs to the head
office, :data:`~services.runtime.workers.ho_access.HO_TENANT`. Not a ``__platform__``
marker: that sentinel exists only for key/value settings (``tenant_config``), it is
not a row in ``tenants``, and the v2→v3 ETL already homes unattributable rows to the
head office — two homes for "nobody's" rows would split the same data in two.

Two primitives, nothing else:

* :func:`require_tenant` — writers that act FOR a caller must have that caller's
  tenant; an empty one fails loud instead of being guessed.
* :func:`inherited_tenant_sql` / :func:`inherited_tenant_params` — a child row (a
  workflow version, a schedule, a run step, an audit event, a capability link) takes
  the explicit tenant if given, else its PARENT row's tenant, else the head office.
  One SQL expression, so the derivation cannot drift between writers.
"""
from __future__ import annotations

import re

# Head-office tenant (workers/ho_access removed with the workflow engine;
# TD-1207 keeps the constant here — ``frt`` is the canonical head office).
HO_TENANT = "frt"

#: Parent table / key names are code constants, never user input — validated anyway
#: because they are interpolated into SQL.
_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


class TenantRequiredError(ValueError):
    """A tenant-scoped write was attempted without a tenant (programmer error)."""


def require_tenant(tenant_id: str | None, *, what: str) -> str:
    """Return ``tenant_id`` stripped, or raise :class:`TenantRequiredError`.

    For writers that act on behalf of a caller: guessing a tenant there would
    silently move the caller's row into somebody else's scope.
    """
    tenant = (tenant_id or "").strip()
    if not tenant:
        raise TenantRequiredError(
            f"{what}: tenant_id is required — '' is not a tenant (TD-1207)")
    return tenant


def inherited_tenant_sql(parent_table: str, parent_key: str) -> str:
    """SQL expression: explicit tenant → parent row's tenant → head office.

    Takes THREE ``%s`` parameters, in order — produce them with
    :func:`inherited_tenant_params`. A blank explicit/parent tenant is skipped, so
    the expression can never yield ''.
    """
    if not (_IDENT_RE.fullmatch(parent_table) and _IDENT_RE.fullmatch(parent_key)):
        raise ValueError(f"bad parent reference {parent_table!r}.{parent_key!r}")
    return (
        "COALESCE(NULLIF(%s, ''), "
        f"(SELECT NULLIF(p.tenant_id, '') FROM {parent_table} p "
        f"WHERE p.{parent_key} = %s), %s)"
    )


def inherited_tenant_params(explicit: str | None, parent_id: object) -> tuple:
    """The three parameters :func:`inherited_tenant_sql` consumes."""
    return ((explicit or "").strip(), parent_id, HO_TENANT)


__all__ = [
    "HO_TENANT",
    "TenantRequiredError",
    "inherited_tenant_params",
    "inherited_tenant_sql",
    "require_tenant",
]
