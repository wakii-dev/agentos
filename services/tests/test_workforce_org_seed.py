"""Organisation seed — the real org tree + chức danh (T-1).

Covers: the in-code tree is well-formed, seeding is IDEMPOTENT (the acceptance
criterion in R-2: "migration idempotent chạy 2 lần"), the parent links build an
actual tree, job roles land on their unit, the bootstrap personas get a real
organisational home, the head-office functional catalog is seeded explicitly (so the
department store no longer writes from a read path — TD-0374) and never under the
blank tenant (TD-1207), and the head office is ``frt`` — never ``ho`` (TD-1208).

Every test runs against a REAL Postgres clone (``pg_store``) — there is no SQLite
path in this repo.
"""
from __future__ import annotations

import pytest

from services.runtime.workers import org_seed


# ── The in-code data ─────────────────────────────────────────────────────────

def test_tree_validates():
    """A malformed tree must fail loud before it reaches the database."""
    org_seed.validate_tree()


def test_tree_covers_both_chains_and_the_holding_company():
    assert set(org_seed.ORG_TREE) == {"fptshop", "long_chau", org_seed.HO_TENANT}
    assert org_seed.HO_TENANT == "frt"  # TD-1208: one head office, canonical frt
    assert org_seed.OPERATING_TENANTS == ("fptshop", "long_chau")


def test_validate_tree_rejects_a_bad_slug(monkeypatch):
    """RED when the slug guard is removed: a non-kebab-case slug must be refused."""
    monkeypatch.setitem(org_seed.ORG_TREE, "fptshop",
                        (("Bộ Phận Thuế", "Bộ phận Thuế", "unit", ()),))
    with pytest.raises(org_seed.OrgSeedError, match="kebab-case"):
        org_seed.validate_tree()


def test_validate_tree_rejects_an_unknown_kind(monkeypatch):
    monkeypatch.setitem(org_seed.ORG_TREE, "fptshop",
                        (("finance", "Khối Tài chính", "squad", ()),))
    with pytest.raises(org_seed.OrgSeedError, match="kind"):
        org_seed.validate_tree()


def test_validate_tree_rejects_a_top_level_node_that_is_not_a_division(monkeypatch):
    """RED when the root-kind guard is removed: ``departments_store`` tells the
    head-office catalog from the head-office tree by "parentless and not a division"."""
    monkeypatch.setitem(org_seed.ORG_TREE, org_seed.HO_TENANT,
                        (("group-office", "Văn phòng", "department", ()),))
    monkeypatch.setitem(org_seed.JOB_ROLES, org_seed.HO_TENANT, ())
    with pytest.raises(org_seed.OrgSeedError, match="must be a division"):
        org_seed.validate_tree()


def test_validate_tree_rejects_a_role_on_a_missing_unit(monkeypatch):
    monkeypatch.setitem(org_seed.JOB_ROLES, org_seed.HO_TENANT,
                        (("Chuyên viên ảo", "no-such-unit", ("report",), 1),))
    with pytest.raises(org_seed.OrgSeedError, match="unknown unit"):
        org_seed.validate_tree()


def test_every_slug_is_ascii_english_kebab_case():
    """§13.1: machine-read identifiers on a path/key are English ASCII kebab-case;
    the Vietnamese wording lives in ``name`` (the display label)."""
    for tenant, nodes in org_seed.ORG_TREE.items():
        for slug, name, _kind, _parent in org_seed._walk(nodes):
            assert slug.isascii(), f"{tenant}: {slug!r} is not ASCII"
            assert slug == slug.lower()
            assert " " not in slug and "_" not in slug
            assert name.strip(), f"{tenant}: {slug!r} has no display name"


# ── Seeding against real Postgres ────────────────────────────────────────────

def _count(store, table: str, **where) -> int:
    clause = " AND ".join(f"{k} = %s" for k in where) or "TRUE"
    with store._conn() as c:
        row = store._fetchone(
            c, f"SELECT COUNT(*) AS n FROM {table} WHERE {clause}",
            tuple(where.values()))
    return int(dict(row)["n"])


def test_seed_organisation_is_idempotent(pg_store):
    first = org_seed.seed_organisation(pg_store)
    units_after_first = _count(pg_store, "org_units")
    roles_after_first = _count(pg_store, "job_roles")
    assert units_after_first > 0 and roles_after_first > 0

    second = org_seed.seed_organisation(pg_store)
    assert second == first, "seed counts drifted on the second run"
    assert _count(pg_store, "org_units") == units_after_first, "duplicate org units"
    assert _count(pg_store, "job_roles") == roles_after_first, "duplicate job roles"


def test_seed_builds_a_real_tree_with_parent_links(pg_store):
    org_seed.seed_organisation(pg_store)
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c,
            "SELECT o.slug, o.kind, p.slug AS parent_slug FROM org_units o "
            "LEFT JOIN org_units p ON p.id = o.parent_id "
            "WHERE o.tenant_id = %s", ("fptshop",))
    by_slug = {dict(r)["slug"]: dict(r) for r in rows}
    # A division is a root; a department hangs off its division; a unit off its
    # department — three real levels, not a flat list.
    assert by_slug["finance"]["parent_slug"] is None
    assert by_slug["finance"]["kind"] == "division"
    assert by_slug["finance-accounting"]["parent_slug"] == "finance"
    assert by_slug["finance-accounting"]["kind"] == "department"
    assert by_slug["finance-tax"]["parent_slug"] == "finance-accounting"
    assert by_slug["finance-tax"]["kind"] == "unit"


def test_slug_is_unique_per_tenant_not_globally(pg_store):
    """The same slug may exist in two tenants (v2's global PK could not)."""
    org_seed.seed_organisation(pg_store)
    assert _count(pg_store, "org_units", tenant_id="fptshop", slug="finance-tax") == 1
    assert _count(pg_store, "org_units", tenant_id="long_chau", slug="finance-tax") == 1


def test_job_roles_carry_skill_types_and_a_delegation_level(pg_store):
    org_seed.seed_organisation(pg_store)
    with pg_store._conn() as c:
        row = pg_store._fetchone(
            c,
            "SELECT jr.name, jr.default_skill_types, jr.default_delegation_level, "
            "       ou.slug AS unit_slug "
            "FROM job_roles jr JOIN org_units ou ON ou.id = jr.org_unit_id "
            "WHERE jr.tenant_id = %s AND jr.name = %s",
            ("fptshop", "Chuyên viên thuế"))
    assert row is not None, "the sample chức danh was not seeded"
    r = dict(row)
    assert r["unit_slug"] == "finance-tax"
    assert "reconcile" in r["default_skill_types"]
    assert 0 <= r["default_delegation_level"] <= 5


def test_head_office_tree_is_seeded_under_frt_never_ho(pg_store):
    """TD-1208 — RED when ``org_seed`` re-declares ``HO_TENANT = "ho"``."""
    org_seed.seed_organisation(pg_store)
    assert _count(pg_store, "org_units", tenant_id="frt", slug="group-board") == 1
    assert _count(pg_store, "job_roles", tenant_id="frt") > 0
    assert _count(pg_store, "org_units", tenant_id="ho") == 0
    assert _count(pg_store, "job_roles", tenant_id="ho") == 0


def test_platform_functional_catalog_is_seeded_explicitly(pg_store):
    """TD-0374: the catalog rows come from an explicit boot step, not from a write
    hidden inside ``departments_store``'s read path — and TD-1207: they belong to the
    head office, never the blank tenant."""
    org_seed.seed_organisation(pg_store)
    slugs = {d["slug"] for d in org_seed.platform_catalog_rows()}
    for slug in slugs:
        assert _count(pg_store, "org_units", tenant_id="frt", slug=slug) == 1
    # Re-running does not duplicate.
    org_seed.seed_platform_catalog(pg_store)
    for slug in slugs:
        assert _count(pg_store, "org_units", tenant_id="frt", slug=slug) == 1
    assert _count(pg_store, "org_units", tenant_id="") == 0


def test_department_store_no_longer_self_seeds():
    """RED when a lazy seeder comes back: the Pg backend must be a pure
    reader/writer (no ``_ensure_seeded``, no class-level ``_seeded`` latch)."""
    from services.runtime import departments_store

    pg = departments_store._PgDepartmentStore
    assert not hasattr(pg, "_ensure_seeded")
    assert not hasattr(pg, "_seeded")


# ── Persona bootstrap (T-1c) ─────────────────────────────────────────────────

def test_bootstrap_personas_get_a_real_org_home(pg_store):
    from services.runtime.workers.worker_seed import seed_workers_to_db

    org_seed.seed_organisation(pg_store)
    seed_workers_to_db(pg_store)
    placed = org_seed.assign_bootstrap_personas(pg_store)
    assert placed > 0, "no persona was placed"

    with pg_store._conn() as c:
        row = pg_store._fetchone(
            c,
            "SELECT w.tenant_id, ou.slug AS unit_slug, jr.name AS role_name "
            "FROM workers w "
            "LEFT JOIN org_units ou ON ou.id = w.org_unit_id "
            "LEFT JOIN job_roles jr ON jr.id = w.job_role_id "
            "WHERE w.worker_id = %s", ("reconcile_bi_cqt_v1",))
    r = dict(row)
    assert r["tenant_id"] == "fptshop"
    assert r["unit_slug"] == "finance-reconciliation"
    assert r["role_name"] == "Chuyên viên đối soát"


def test_persona_placement_is_idempotent_and_never_overwrites_a_transfer(pg_store):
    from services.runtime.workers.worker_seed import seed_workers_to_db

    org_seed.seed_organisation(pg_store)
    seed_workers_to_db(pg_store)
    org_seed.assign_bootstrap_personas(pg_store)
    # An admin moves the worker to another unit…
    with pg_store._conn() as c:
        other = dict(pg_store._fetchone(
            c, "SELECT id FROM org_units WHERE tenant_id = %s AND slug = %s",
            ("fptshop", "finance-reporting")))["id"]
        pg_store._exec(c, "UPDATE workers SET org_unit_id = %s WHERE worker_id = %s",
                       (other, "reconcile_bi_cqt_v1"))
    # …and the next boot must NOT drag it back.
    assert org_seed.assign_bootstrap_personas(pg_store) == 0
    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT org_unit_id FROM workers WHERE worker_id = %s",
            ("reconcile_bi_cqt_v1",)))
    assert row["org_unit_id"] == other


def test_boot_seed_path_wires_organisation_before_the_roster(pg_store):
    """The ONE boot entrypoint (``_app_bootstrap`` calls it) must seed the
    organisation, the roster AND the persona homes in a single pass."""
    from services.runtime.workers.registry import WorkerRegistry
    from services.runtime.workers.worker_seed import seed_and_load_registry

    registry = seed_and_load_registry(pg_store, WorkerRegistry())
    assert registry.list_all(), "registry loaded empty"
    assert _count(pg_store, "org_units", tenant_id="fptshop") > 0
    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT org_unit_id FROM workers WHERE worker_id = %s",
            ("reconcile_bi_cqt_v1",)))
    assert row["org_unit_id"], "boot path did not place the bootstrap personas"
