"""Real organisation tree + job-role seed (T-1, spec v3-digital-workforce R-1/R-2).

v2 had a FLAT, GLOBAL ``departments`` catalog (7 functional groupings keyed by a
global ``slug``) and a worker roster with no organisational home. v3 keys the tree
on an opaque id, scopes the slug per tenant and carries a parent link
(``org_units``, see ``migrations/_core_ddl_workforce.ORG``) — so this module can
seed the REAL organisation: ``pháp nhân → khối → phòng → bộ phận``.

What this module owns
---------------------
1. **The tree data** (``ORG_TREE``) — three tenants: ``fptshop``, ``long_chau`` and
   the head office ``frt`` (:data:`HO_TENANT`, TD-1208). Each node is ``(slug, name, kind, children)`` where
   ``kind ∈ {division, department, unit}`` (the DDL's named CHECK set).
2. **The job-role data** (``JOB_ROLES``) — chức danh per org unit, each with
   ``default_skill_types`` (the replacement for the dropped per-worker v2 column  naming-ignore: names the dropped v2 column
   — OQ-22 / ADR-0058 §6) and a default delegation level.
3. **``seed_organisation(store)``** — idempotent seeding of both, via
   ``ON CONFLICT (tenant_id, slug) DO NOTHING`` / ``ON CONFLICT (tenant_id, name)``.
   Running it twice leaves the same rows; it NEVER clobbers an admin edit.
4. **``assign_bootstrap_personas(store)``** — gives the hardcoded bootstrap
   personas (``bootstrap_finance`` & friends) a real organisational home
   (``tenant_id`` / ``org_unit_id`` / ``job_role_id``), so ``/workers`` and the
   org chart show a sample employee that actually sits in a department instead of
   a tenant-less, unit-less ghost row.
5. **``platform_catalog_rows()`` + its seeding** — the functional catalog the
   FE dropdown reads through ``departments_store``, owned by the head office
   (``HO_TENANT``; never the blank tenant — TD-1207). It used to be materialised lazily by a WRITE INSIDE A READ PATH
   (``_PgDepartmentStore._ensure_seeded``, TD-0374). Seeding is now an explicit
   boot step owned HERE — one owner for every organisation row.

Why it lives under ``runtime/workers`` and not in a migration: an organisation
tree is tenant DATA, and ``migrations/agentos_core`` deliberately refuses to
invent it ("a migration that invents organisation data would fight the real
seed"). The boot path (``services/api/_app_bootstrap`` →
``worker_seed.seed_and_load_registry``) calls this, so the same code seeds a
fresh kind cluster, CI and a test DB.

All SQL is parameterised (psycopg, no ORM); ids are opaque (``ou_`` / ``jr_`` +
hex) and slugs are ASCII kebab-case English (§13.1 identifier rule) while the
``name`` stays the Vietnamese display label.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Iterable
from uuid import uuid4

from .ho_access import HO_TENANT

logger = logging.getLogger("agentos.workers.org_seed")

#: The head-office tenant — ``frt`` (B 2026-10-22, TD-1208: ``frt`` and ``ho`` are one
#: head office; there is no ``ho`` TENANT). Imported, never re-declared: ``ho_access``
#: owns the literal. (``visibility='ho'`` in the workers/skills/workflows CHECK sets
#: is a SCOPE value, not a tenant, and is unaffected.)
#: ``HO_TENANT`` is imported above and re-exported through ``__all__``.

#: Operating tenants (the two retail chains). The wall between them stays closed.
OPERATING_TENANTS = ("fptshop", "long_chau")

#: ``org_units.slug`` must be ASCII kebab-case (unique within a tenant), matching
#: the OpenAPI ``OrgUnitRef.slug`` pattern so the API never has to re-shape it.
_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

#: ``org_units.kind`` — the DDL's named CHECK set (``_status_vocab``).
_KINDS = ("division", "department", "unit")


class OrgSeedError(RuntimeError):
    """The in-code tree is malformed (programmer error — fail loud at seed time)."""


# ── The tree ─────────────────────────────────────────────────────────────────
# Shape: {tenant: [(slug, name, kind, [children…])]}. Depth is 3 by design
# (khối → phòng → bộ phận); a deeper tree needs no code change, only data.
_FINANCE_SUBTREE: tuple = (
    ("finance", "Khối Tài chính", "division", (
        ("finance-accounting", "Phòng Kế toán", "department", (
            ("finance-tax", "Bộ phận Thuế", "unit", ()),
            ("finance-reconciliation", "Bộ phận Đối soát", "unit", ()),
            ("finance-cash", "Bộ phận Quỹ và dòng tiền", "unit", ()),
        )),
        ("finance-planning", "Phòng Kế hoạch tài chính", "department", (
            ("finance-reporting", "Bộ phận Báo cáo quản trị", "unit", ()),
        )),
    )),
)

_SUPPORT_SUBTREE: tuple = (
    ("hr", "Khối Nhân sự", "division", (
        ("hr-operations", "Phòng Hành chính nhân sự", "department", (
            ("hr-payroll", "Bộ phận Lương và phúc lợi", "unit", ()),
            ("hr-policy", "Bộ phận Chính sách và quy định", "unit", ()),
        )),
    )),
    ("supply-chain", "Khối Chuỗi cung ứng", "division", (
        ("procurement", "Phòng Mua hàng", "department", (
            ("procurement-po", "Bộ phận Đơn mua hàng", "unit", ()),
        )),
        ("logistics", "Phòng Kho vận", "department", ()),
    )),
)

ORG_TREE: dict[str, tuple] = {
    "fptshop": (
        *_FINANCE_SUBTREE,
        ("retail-operations", "Khối Vận hành bán lẻ", "division", (
            ("retail-stores", "Phòng Vận hành cửa hàng", "department", (
                ("retail-store-audit", "Bộ phận Kiểm soát cửa hàng", "unit", ()),
            )),
            ("retail-ecommerce", "Phòng Thương mại điện tử", "department", ()),
        )),
        *_SUPPORT_SUBTREE,
    ),
    "long_chau": (
        *_FINANCE_SUBTREE,
        ("pharmacy-operations", "Khối Vận hành nhà thuốc", "division", (
            ("pharmacy-stores", "Phòng Vận hành nhà thuốc", "department", (
                ("pharmacy-compliance", "Bộ phận Dược chính và tuân thủ", "unit", ()),
            )),
            ("pharmacy-ecommerce", "Phòng Thương mại điện tử", "department", ()),
        )),
        *_SUPPORT_SUBTREE,
    ),
    # Head Office: BOD + group functions. Reads/aggregates the two chains through
    # the explicit cross-tenant policy (T-23, ``ho_access``) — never by owning
    # their rows.
    HO_TENANT: (
        ("group-board", "Hội đồng quản trị và Ban điều hành", "division", (
            ("group-bod-office", "Văn phòng Ban điều hành", "department", ()),
        )),
        ("group-finance", "Khối Tài chính tập đoàn", "division", (
            ("group-consolidation", "Phòng Hợp nhất báo cáo", "department", (
                ("group-tax-consolidation", "Bộ phận Hợp nhất thuế", "unit", ()),
            )),
            ("group-controlling", "Phòng Kiểm soát nội bộ", "department", ()),
        )),
        ("group-technology", "Khối Công nghệ", "division", (
            ("group-automation", "Phòng Tự động hoá và AI", "department", ()),
        )),
    ),
}

# ── Chức danh (job roles) ────────────────────────────────────────────────────
# ``default_skill_types`` are ids from the skill-type registry
# (``services/runtime/skill_types``) — validated at seed time so a typo fails loud
# instead of producing a role whose expected skills do not exist.
_FINANCE_ROLES: tuple = (
    ("Chuyên viên thuế", "finance-tax",
     ("form_upload", "transform", "reconcile", "report"), 2),
    ("Chuyên viên đối soát", "finance-reconciliation",
     ("fetch", "mapping", "reconcile", "detect"), 2),
    ("Kế toán quỹ", "finance-cash", ("form_upload", "transform", "report"), 1),
    ("Chuyên viên báo cáo quản trị", "finance-reporting",
     ("transform", "report", "narrative"), 1),
    ("Trưởng phòng kế toán", "finance-accounting",
     ("approval", "evaluator"), 4),
)

_SUPPORT_ROLES: tuple = (
    ("Chuyên viên tiền lương", "hr-payroll", ("form_upload", "transform", "report"), 2),
    ("Chuyên viên chính sách nhân sự", "hr-policy", ("narrative", "evaluator"), 1),
    ("Chuyên viên mua hàng", "procurement-po", ("form_upload", "approval"), 2),
)

#: ``{tenant: ((role_name, org_unit_slug, default_skill_types, delegation), …)}``
JOB_ROLES: dict[str, tuple] = {
    "fptshop": (
        *_FINANCE_ROLES,
        ("Chuyên viên kiểm soát cửa hàng", "retail-store-audit",
         ("fetch", "detect", "report"), 2),
        ("Chuyên viên vận hành sàn", "retail-ecommerce", ("fetch", "action"), 2),
        *_SUPPORT_ROLES,
    ),
    "long_chau": (
        *_FINANCE_ROLES,
        ("Chuyên viên dược chính", "pharmacy-compliance",
         ("detect", "evaluator", "report"), 2),
        ("Chuyên viên vận hành sàn", "pharmacy-ecommerce", ("fetch", "action"), 2),
        *_SUPPORT_ROLES,
    ),
    HO_TENANT: (
        ("Chuyên viên hợp nhất thuế", "group-tax-consolidation",
         ("fetch", "transform", "reconcile", "report"), 2),
        ("Chuyên viên kiểm soát nội bộ", "group-controlling",
         ("detect", "evaluator", "narrative"), 2),
        ("Thư ký Ban điều hành", "group-bod-office", ("narrative", "report"), 1),
        ("Kỹ sư tự động hoá", "group-automation", ("transform", "action", "sentinel"), 3),
    ),
}

# ── Persona bootstrap: which real unit/role the hardcoded roster belongs to ───
# Only the personas whose job is unambiguous are placed; the rest keep a NULL
# org_unit (they are platform/infra coordinators, not staff of a department).
# ``{worker_id: (tenant, org_unit_slug, job_role_name)}``
BOOTSTRAP_PERSONA_HOME: dict[str, tuple[str, str, str]] = {
    # Finance roster (bootstrap_finance) — the tax/reconciliation sample team.
    "automation_cqt_browser": ("fptshop", "finance-tax", "Chuyên viên thuế"),
    "automation_einvoice_browser": ("fptshop", "finance-tax", "Chuyên viên thuế"),
    "automation_bi_browser": ("fptshop", "finance-reconciliation", "Chuyên viên đối soát"),
    "transform_cqt_v1": ("fptshop", "finance-tax", "Chuyên viên thuế"),
    "transform_bi_v1": ("fptshop", "finance-reconciliation", "Chuyên viên đối soát"),
    "ai_mapping_worker": ("fptshop", "finance-reconciliation", "Chuyên viên đối soát"),
    "heuristic_mapping_worker": ("fptshop", "finance-reconciliation", "Chuyên viên đối soát"),
    "detect_anomalies_v1": ("fptshop", "finance-reconciliation", "Chuyên viên đối soát"),
    "reconcile_bi_cqt_v1": ("fptshop", "finance-reconciliation", "Chuyên viên đối soát"),
    "report_writer_v1": ("fptshop", "finance-reporting", "Chuyên viên báo cáo quản trị"),
    "api_einvoice_resubmit": ("fptshop", "finance-tax", "Chuyên viên thuế"),
    "human_approver": ("fptshop", "finance-accounting", "Trưởng phòng kế toán"),
}


# ── Validation (fail loud at seed time, never ship a malformed tree) ─────────

def _walk(nodes: Iterable[tuple], parent: str | None = None):
    """Yield ``(slug, name, kind, parent_slug, depth)`` depth-first, parents first."""
    for node in nodes:
        slug, name, kind, children = node
        yield slug, name, kind, parent
        yield from _walk(children, slug)


def validate_tree() -> None:
    """Validate the in-code tree + roles. Raises :class:`OrgSeedError`.

    Checks: slug shape (ASCII kebab-case), slug uniqueness per tenant, ``kind`` in
    the DDL CHECK set, every top-level node a ``division``, non-empty names, every job role pointing at a unit that
    EXISTS in the same tenant, and role-name uniqueness per tenant (the
    ``uq_job_roles_tenant_name`` constraint).
    """
    problems: list[str] = []
    for tenant, nodes in ORG_TREE.items():
        seen: set[str] = set()
        for slug, name, kind, parent in _walk(nodes):
            if parent is None and kind != "division":
                # A root is a khối. ``departments_store`` relies on it: the catalog is
                # the head office's parentless NON-division rows (TD-1207).
                problems.append(f"{tenant}: top-level {slug!r} must be a division")
            if not _SLUG_RE.fullmatch(slug):
                problems.append(f"{tenant}: slug {slug!r} is not ascii kebab-case")
            if slug in seen:
                problems.append(f"{tenant}: duplicate slug {slug!r}")
            seen.add(slug)
            if kind not in _KINDS:
                problems.append(f"{tenant}: {slug!r} has kind {kind!r} not in {_KINDS}")
            if not name.strip():
                problems.append(f"{tenant}: {slug!r} has an empty name")
        role_names: set[str] = set()
        for role_name, unit_slug, skill_types, level in JOB_ROLES.get(tenant, ()):
            if unit_slug not in seen:
                problems.append(
                    f"{tenant}: job role {role_name!r} points at unknown unit {unit_slug!r}")
            if role_name in role_names:
                problems.append(f"{tenant}: duplicate job role {role_name!r}")
            role_names.add(role_name)
            if not 0 <= int(level) <= 5:
                problems.append(f"{tenant}: job role {role_name!r} level {level} out of L0–L5")
            if not skill_types:
                problems.append(f"{tenant}: job role {role_name!r} has no default_skill_types")
    problems.extend(_unknown_skill_types())
    if problems:
        raise OrgSeedError("organisation seed is invalid: " + "; ".join(problems))


def _unknown_skill_types() -> list[str]:
    """Job-role ``default_skill_types`` that are not registered skill types.

    Best-effort: if the registry cannot be imported (import cycle at boot) the
    check is skipped rather than blocking the seed — the registry has its own
    tests, and a silent wrong HERE would only be a stale label.
    """
    try:
        from services.runtime.skill_types import list_skill_types

        known = {str(t.get("type_id")) for t in list_skill_types()}
    except Exception:  # noqa: BLE001 — registry unavailable: skip the cross-check
        logger.debug("org_seed: skill-type registry unavailable; skipping cross-check")
        return []
    bad: list[str] = []
    for tenant, roles in JOB_ROLES.items():
        for role_name, _unit, skill_types, _level in roles:
            for st in skill_types:
                if st not in known:
                    bad.append(f"{tenant}: job role {role_name!r} unknown skill_type {st!r}")
    return bad


# ── Platform functional catalog (the ``departments_store`` rows, TD-0374) ────

def platform_catalog_rows() -> list[dict[str, Any]]:
    """The head-office functional catalog the FE dropdown reads (``departments_store``).

    Data source stays ``migrations.sot_closeout.seed_departments`` — the ONE
    in-code list that ``departments_store`` also uses as its fail-safe — so the
    seeded rows and the fallback can never drift. Only the WRITE moved here (out
    of the store's read path, TD-0374).
    """
    from services.runtime.migrations.sot_closeout import seed_departments

    return seed_departments()


# ── Seeding ──────────────────────────────────────────────────────────────────

def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


def seed_org_tree(store: Any, tenant_id: str, nodes: Iterable[tuple]) -> dict[str, str]:
    """Idempotently seed one tenant's tree. Returns ``{slug: org_unit_id}``.

    Parents are inserted before children (``_walk`` is depth-first, parents
    first), so ``parent_id`` always resolves. Re-running does nothing: the insert
    is ``ON CONFLICT (tenant_id, slug) DO NOTHING`` and the id of an existing row
    is read back, so an admin-renamed unit keeps its name and its children keep
    pointing at it.
    """
    ids: dict[str, str] = {}
    with store._conn() as c:  # noqa: SLF001 — canonical store connection helper
        for slug, name, kind, parent_slug in _walk(nodes):
            parent_id = ids.get(parent_slug) if parent_slug else None
            store._exec(  # noqa: SLF001
                c,
                "INSERT INTO org_units (id, tenant_id, slug, name, parent_id, kind) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (tenant_id, slug) DO NOTHING",
                (_new_id("ou"), tenant_id, slug, name, parent_id, kind),
            )
            row = store._fetchone(  # noqa: SLF001
                c, "SELECT id FROM org_units WHERE tenant_id=%s AND slug=%s",
                (tenant_id, slug))
            if row is None:  # pragma: no cover — insert+select in one tx cannot miss
                raise OrgSeedError(f"org unit {tenant_id}/{slug} vanished after insert")
            ids[slug] = dict(row)["id"]
    return ids


def seed_job_roles(store: Any, tenant_id: str, unit_ids: dict[str, str]) -> dict[str, str]:
    """Idempotently seed one tenant's chức danh. Returns ``{role_name: job_role_id}``."""
    ids: dict[str, str] = {}
    roles = JOB_ROLES.get(tenant_id, ())
    if not roles:
        return ids
    from psycopg.types.json import Json

    with store._conn() as c:  # noqa: SLF001
        for role_name, unit_slug, skill_types, level in roles:
            store._exec(  # noqa: SLF001
                c,
                "INSERT INTO job_roles "
                "(id, tenant_id, org_unit_id, name, default_skill_types, "
                " default_delegation_level) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (tenant_id, name) DO NOTHING",
                (_new_id("jr"), tenant_id, unit_ids.get(unit_slug), role_name,
                 Json(list(skill_types)), int(level)),
            )
            row = store._fetchone(  # noqa: SLF001
                c, "SELECT id FROM job_roles WHERE tenant_id=%s AND name=%s",
                (tenant_id, role_name))
            if row is None:  # pragma: no cover
                raise OrgSeedError(f"job role {tenant_id}/{role_name} vanished after insert")
            ids[role_name] = dict(row)["id"]
    return ids


def seed_platform_catalog(store: Any) -> int:
    """Idempotently seed the head-office functional catalog (TD-0374's rows).

    Owned by :data:`HO_TENANT`, never the blank tenant (TD-1207); the catalog rows are
    the parentless ``department`` rows of that tenant (``departments_store``).

    Replaces ``_PgDepartmentStore._ensure_seeded`` — same statement, same
    ``ON CONFLICT (tenant_id, slug) DO NOTHING``, but run as an explicit boot
    step instead of a write hidden in a read path.
    """
    from psycopg.types.json import Json

    rows = platform_catalog_rows()
    with store._conn() as c:  # noqa: SLF001
        for row in rows:
            store._exec(  # noqa: SLF001
                c,
                "INSERT INTO org_units "
                "(id, tenant_id, slug, name, kind, domain, domain_filters, icon, "
                " display_order, enabled) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE) "
                "ON CONFLICT (tenant_id, slug) DO NOTHING",
                (_new_id("ou"), HO_TENANT, row["slug"], row["name"], "department",
                 row.get("domain") or "general",
                 Json(list(row.get("domain_filters") or [])),
                 row.get("icon", ""), int(row.get("display_order", 100))),
            )
    return len(rows)


def assign_bootstrap_personas(store: Any) -> int:
    """Give the hardcoded bootstrap personas a real organisational home (T-1c).

    Sets tenant + org unit + chức danh, and marks them ``visibility='tenant'``:
    these are the organisation's SHARED digital staff, not somebody's private
    worker. (They are seeded with the DDL default ``'personal'`` and no owner, and
    an ownerless "personal" row is a contradiction — see
    ``roster_store._scope_sql``, which also treats ownerless rows as non-private
    so an ETL-carried row can never become invisible-to-everyone.)

    Idempotent and NON-DESTRUCTIVE: a persona is only (re)homed while it still
    carries the seed defaults (``org_unit_id IS NULL``), so an admin who moves a
    worker via ``POST /workers/{id}/transfer`` or a department change is never
    overwritten on the next boot. Returns the number of rows updated.
    """
    updated = 0
    with store._conn() as c:  # noqa: SLF001
        for worker_id, (tenant, unit_slug, role_name) in BOOTSTRAP_PERSONA_HOME.items():
            res = store._exec(  # noqa: SLF001
                c,
                "UPDATE workers SET tenant_id = %s, visibility = 'tenant', "
                "  org_unit_id = (SELECT id FROM org_units "
                "                 WHERE tenant_id = %s AND slug = %s), "
                "  job_role_id = (SELECT id FROM job_roles "
                "                 WHERE tenant_id = %s AND name = %s), "
                "  updated_at = NOW() "
                "WHERE worker_id = %s AND org_unit_id IS NULL",
                (tenant, tenant, unit_slug, tenant, role_name, worker_id),
            )
            updated += max(0, int(getattr(res, "rowcount", 0) or 0))
    return updated


def seed_organisation(store: Any) -> dict[str, int]:
    """Seed the whole organisation (every tenant) + the platform catalog.

    Idempotent; safe on every boot. Returns a count summary for the caller's log.
    Validation runs FIRST so a malformed in-code tree never reaches the database.
    """
    validate_tree()
    units = roles = 0
    for tenant_id, nodes in ORG_TREE.items():
        unit_ids = seed_org_tree(store, tenant_id, nodes)
        role_ids = seed_job_roles(store, tenant_id, unit_ids)
        units += len(unit_ids)
        roles += len(role_ids)
    catalog = seed_platform_catalog(store)
    logger.info(
        "Organisation seeded (idempotent): %d org units, %d job roles, "
        "%d platform catalog rows", units, roles, catalog)
    return {"org_units": units, "job_roles": roles, "platform_catalog": catalog}


__all__ = [
    "BOOTSTRAP_PERSONA_HOME",
    "HO_TENANT",
    "JOB_ROLES",
    "OPERATING_TENANTS",
    "ORG_TREE",
    "OrgSeedError",
    "assign_bootstrap_personas",
    "platform_catalog_rows",
    "seed_job_roles",
    "seed_organisation",
    "seed_org_tree",
    "seed_platform_catalog",
    "validate_tree",
]
