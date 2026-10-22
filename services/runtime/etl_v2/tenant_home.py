"""Home tenant for v2 rows that carry none (TD-1202, B decision 2026-10-22).

v2 ``agents`` (→ v3 ``workers`` and ``skills``) has no tenant column, while every v3
row needs one and a blank or invented tenant is either invisible or fail-open. B's
rule, applied here once for every entity that declares ``tenant_from_usage``:

* a row takes the tenant of the v2 **workflows that use it** — a workflow (or one of
  its published versions) whose definition mentions the row's id anywhere;
* a row nobody uses goes to the head office, :data:`~services.runtime.etl_v2.spec.DEFAULT_TENANT`;
* a row used by workflows of **several** tenants also goes to the head office (the
  parent of every subsidiary — it is the leftover rule, not a guess between children)
  **and is reported by id with its tenants** (:func:`summarize`), so a reviewer sees
  every such case instead of it being decided silently.

The derivation is one SQL expression, rendered on the source side as a
``select_exprs`` entry, so the writer, the reconciliation and the verifier read the
same value (they all build their SELECT through ``engine.source_select``).
``TENANT_MERGE`` is applied inside the expression too, so two spellings of the same
tenant never count as two tenants.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from services.runtime.etl_v2 import workflow_scope
from services.runtime.etl_v2.spec import DEFAULT_TENANT, TENANT_MERGE


def _lit(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _merged(column: str) -> str:
    """``column`` after TENANT_MERGE, as SQL."""
    if not TENANT_MERGE:
        return column
    arms = " ".join(f"WHEN {_lit(k)} THEN {_lit(v)}" for k, v in sorted(TENANT_MERGE.items()))
    return f"(CASE {column} {arms} ELSE {column} END)"


def used_by_tenants_sql(id_expr: str) -> str:
    """Sorted, distinct, merged tenants of the v2 workflows that reference ``id_expr``."""
    match = "jsonb_path_exists({d}::jsonb, '$.** ? (@ == $a)', jsonb_build_object('a', {i}))"
    return (
        "(SELECT COALESCE(array_agg(DISTINCT u.t ORDER BY u.t), ARRAY[]::text[]) FROM ("
        f"SELECT {_merged('w.tenant_id')} AS t FROM workflows w "
        f"WHERE {match.format(d='w.definition_json', i=id_expr)} "
        f"UNION SELECT {_merged('w.tenant_id')} FROM workflow_versions v "
        "JOIN workflows w ON w.id = v.workflow_id "
        f"WHERE {match.format(d='v.definition_json', i=id_expr)}"
        ") u WHERE COALESCE(u.t, '') <> '')"
    )


def home_tenant_expr(id_column: str) -> str:
    """``select_exprs`` value for ``tenant_id``: the single using tenant, else head office."""
    used = used_by_tenants_sql(f's."{id_column}"')
    return (
        f"(SELECT CASE WHEN cardinality(x.u) = 1 THEN x.u[1] ELSE {_lit(DEFAULT_TENANT)} END "
        f"FROM (SELECT {used} AS u) x)"
    )


@dataclass
class TenantHomes:
    """Per entity: how many rows took a using tenant, how many went to the head office,
    and every row used by several tenants (id → tenants). Goes into the report."""

    entities: dict[str, dict[str, object]] = field(default_factory=dict)

    @property
    def ambiguous_count(self) -> int:
        return sum(len(e["ambiguous"]) for e in self.entities.values())

    def as_dict(self) -> dict[str, object]:
        return {"head_office": DEFAULT_TENANT, "entities": self.entities}


def summarize(src_conn, specs) -> TenantHomes:
    """Read-only: classify every source row of each ``tenant_from_usage`` entity."""
    out = TenantHomes()
    for spec in specs:
        if not spec.tenant_from_usage:
            continue
        where = f" WHERE {spec.where}" if spec.where else ""
        id_expr = f's."{spec.tenant_from_usage}"'
        rows = src_conn.execute(
            f'SELECT {id_expr}, {used_by_tenants_sql(id_expr)} '
            f'FROM "{spec.src_table}" s{where} ORDER BY 1', workflow_scope.params_for(spec)
        ).fetchall()
        ambiguous = {str(r[0]): list(r[1]) for r in rows if len(r[1]) > 1}
        out.entities[spec.entity] = {
            "from_usage": sum(1 for r in rows if len(r[1]) == 1),
            "head_office_unused": sum(1 for r in rows if not r[1]),
            "ambiguous": ambiguous,
        }
    src_conn.rollback()
    return out


__all__ = ["TenantHomes", "home_tenant_expr", "summarize", "used_by_tenants_sql"]
