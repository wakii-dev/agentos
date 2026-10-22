"""Pre-flight tenant gate (R-29): KB rows only land in tenants v3 actually serves.

A v3 tenant is two things at once: a ``tenants.slug`` row (data, RLS) and a
``/chains/<tenant>`` Keycloak group (the ONLY source of a human token's tenant —
``api/_admin_users_chain``). A KB row for a tenant that lacks either is unreachable
at best and, at worst, readable by whoever later gets a group of that name. So before
anything is written, every distinct source ``tenant_id`` of a gated entity — AFTER
``TENANT_MERGE``, i.e. the value that would be written — must be in both. Otherwise
the run aborts naming the tenants. Never mapped to a default (rules §0).

``tenants.slug`` includes the tenants this same pass writes when the ``tenants``
entity is selected (identity group first, ADR-0069 order): they exist in v3 before
any gated row does. The Keycloak side has no such exception.

The chain lookup is injectable; the default asks Keycloak through the canonical
``_admin_users_chain.resolve_chain_group`` with the realm-admin client, and any
failure to ask is a failure of the gate (fail closed).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.plan_knowledge_v2 import TENANT_GATED_GROUPS

ChainExists = Callable[[str], bool]


class TenantGateError(EtlError):
    """A source tenant is not a v3 tenant (tenants.slug ∩ /chains/<tenant>)."""


@dataclass
class TenantGate:
    """Outcome, for the report."""

    checked: bool = False
    tenants: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {"checked": self.checked, "tenants": list(self.tenants)}


def keycloak_chain_exists(tenant: str) -> bool:
    """Default lookup: does the realm have ``/chains/<tenant>``? Raises if unreachable."""
    from services.api._admin_users_chain import ChainGroupMissingError, resolve_chain_group
    from services.runtime.keycloak_client import get_keycloak_admin_client

    try:
        resolve_chain_group(get_keycloak_admin_client(), tenant)
    except ChainGroupMissingError:
        return False
    return True


def _tenant_source(spec) -> str | None:
    """The source column feeding destination ``tenant_id``, if any."""
    for src, dst in {**spec.column_map, **spec.optional_column_map}.items():
        if dst == "tenant_id":
            return src
    return None


def source_tenants(src_conn, specs) -> set[str]:
    """Distinct translated tenants over every gated entity (whole table, no window)."""
    out: set[str] = set()
    for spec in specs:
        column = _tenant_source(spec)
        if spec.group not in TENANT_GATED_GROUPS or column is None:
            continue
        present = {
            r[0] for r in src_conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = %s", (spec.src_table,)
            ).fetchall()
        }
        if column not in present:
            continue
        rows = src_conn.execute(
            f'SELECT DISTINCT "{column}" FROM "{spec.src_table}" WHERE "{column}" IS NOT NULL'
        ).fetchall()
        mapping = spec.value_maps.get("tenant_id", {})
        out.update(mapping.get(r[0], r[0]) for r in rows)
    src_conn.rollback()
    return out


def check(src_conn, dst_conn, specs, *, chain_exists: ChainExists | None = None) -> TenantGate:
    """Raise :class:`TenantGateError` unless every gated tenant is a full v3 tenant."""
    gate = TenantGate()
    if not any(s.group in TENANT_GATED_GROUPS for s in specs):
        return gate
    wanted = source_tenants(src_conn, specs)
    known = {r[0] for r in dst_conn.execute("SELECT slug FROM tenants").fetchall()}
    tenants_spec = next((s for s in specs if s.dst_table == "tenants"), None)
    if tenants_spec is not None:
        merge = tenants_spec.value_maps.get("slug", {})
        known |= {
            merge.get(r[0], r[0])
            for r in src_conn.execute(f'SELECT slug FROM "{tenants_spec.src_table}"').fetchall()
        }
        src_conn.rollback()
    dst_conn.rollback()
    lookup = chain_exists or keycloak_chain_exists
    problems = []
    for tenant in sorted(wanted):
        missing = []
        if tenant not in known:
            missing.append("tenants.slug")
        try:
            has_chain = lookup(tenant)
        except Exception as exc:  # noqa: BLE001 — cannot ask ⇒ the gate fails closed
            raise TenantGateError(
                f"cannot verify /chains/{tenant} in Keycloak ({type(exc).__name__}); the "
                f"tenant gate fails closed. Configure the realm-admin client and re-run."
            ) from exc
        if not has_chain:
            missing.append(f"Keycloak group /chains/{tenant}")
        if missing:
            problems.append(f"{tenant!r} is missing {' and '.join(missing)}")
    if problems:
        raise TenantGateError(
            "source KB data belongs to tenant(s) v3 does not serve — refusing to write "
            "(R-29):\n  - " + "\n  - ".join(problems)
            + "\nCreate the tenant (Admin → Tenants) and its /chains/<tenant> group, or "
            "add the mapping to TENANT_MERGE; the ETL never re-homes data on its own."
        )
    gate.checked = True
    gate.tenants = sorted(wanted)
    return gate


__all__ = ["TenantGate", "TenantGateError", "check", "keycloak_chain_exists", "source_tenants"]
