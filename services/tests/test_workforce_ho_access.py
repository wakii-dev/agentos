"""Head-Office cross-tenant READ policy (T-23, spec R-19 · ADR-0062).

Covers B's decisions: the head office is ONE tenant, canonical ``frt`` (2026-10-22,
TD-1208 — the T-23 ``ho`` slug is folded into it); cross-tenant access is
READ-ONLY (``WITH CHECK`` keeps the home tenant); the policy is DATA with an
in-code default that a DB row may only NARROW; and every boundary crossing is
audited with the SOURCE tenant. Plus the invariant no row may touch: the wall
between FPTShop and Long Châu stays closed.
"""
from __future__ import annotations

import pytest

from services.runtime.workers import ho_access as ha

#: The head office (B 2026-10-22, TD-1208: ``frt`` and ``ho`` are one; canonical ``frt``).
HO = ha.HO_TENANT


# ── Tenant identity (ho → frt, TD-1208) ──────────────────────────────────────

def test_the_head_office_tenant_is_frt_never_ho():
    assert ha.HO_TENANT == "frt"
    assert "ho" not in ha._CHAIN_WALL
    assert all(g.tenant == "frt" for g in ha.DEFAULT_POLICY)


# ── The wall between the two chains ──────────────────────────────────────────

@pytest.mark.parametrize("tenant", ["fptshop", "long_chau"])
def test_a_chain_tenant_can_never_read_another_tenant(pg_store, tenant):
    assert ha.allowed_read_tenants(pg_store, tenant) == (tenant,)


def test_a_policy_row_cannot_open_the_wall_between_the_chains(pg_store, monkeypatch):
    """RED if the wall becomes data-driven: even a grant naming the other chain
    must be refused, because ``_CHAIN_WALL`` is code, not a row."""
    monkeypatch.setattr(ha, "CROSS_TENANT_READ_ENABLED", True)
    monkeypatch.setattr(ha, "DEFAULT_POLICY", (
        ha.CrossTenantGrant(tenant="fptshop", source_tenant="long_chau"),
    ))
    assert ha.allowed_read_tenants(pg_store, "fptshop") == ("fptshop",)


# ── Read-only ────────────────────────────────────────────────────────────────

def test_cross_tenant_write_is_denied():
    with pytest.raises(ha.CrossTenantWriteDenied):
        ha.assert_read_only(HO, "fptshop")


def test_writing_your_own_tenant_is_allowed():
    ha.assert_read_only(HO, HO)  # must not raise


def test_writable_tenant_is_always_the_home_tenant():
    for tenant in (HO, "fptshop", "long_chau"):
        assert ha.writable_tenant(tenant) == tenant


# ── Live cross-read stays off until RLS is enforced ──────────────────────────

def test_live_cross_read_is_off_by_default(pg_store):
    """B: "đọc chéo live chỉ sau khi RLS enforce thật"."""
    assert ha.CROSS_TENANT_READ_ENABLED is False
    assert ha.allowed_read_tenants(pg_store, HO) == (HO,)


def test_ho_reads_both_chains_once_enabled(pg_store, monkeypatch):
    monkeypatch.setattr(ha, "CROSS_TENANT_READ_ENABLED", True)
    allowed = ha.allowed_read_tenants(pg_store, HO)
    assert allowed[0] == HO
    assert set(allowed[1:]) == {"fptshop", "long_chau"}


# ── Policy is data, and data may only narrow ─────────────────────────────────

def _policy_table(store) -> None:
    """Create the policy table the INTEGRATION REQUEST ships, so the override
    path is exercised for real rather than mocked."""
    with store._conn() as c:
        store._exec(c, """
            CREATE TABLE IF NOT EXISTS cross_tenant_policies (
                id            TEXT PRIMARY KEY,
                tenant_id     TEXT NOT NULL,
                source_tenant TEXT NOT NULL,
                org_unit_scopes JSONB NOT NULL DEFAULT '[]',
                mode          TEXT NOT NULL DEFAULT 'read',
                enabled       BOOLEAN NOT NULL DEFAULT TRUE,
                created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CONSTRAINT uq_cross_tenant_policies UNIQUE (tenant_id, source_tenant)
            )""")


def _insert_policy(store, **row) -> None:
    from psycopg.types.json import Json

    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO cross_tenant_policies "
            "(id, tenant_id, source_tenant, org_unit_scopes, mode, enabled) "
            "VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id, source_tenant) DO UPDATE SET "
            "org_unit_scopes = EXCLUDED.org_unit_scopes, mode = EXCLUDED.mode, "
            "enabled = EXCLUDED.enabled",
            (f"ctp_{row['tenant_id']}_{row['source_tenant']}", row["tenant_id"],
             row["source_tenant"], Json(row.get("org_unit_scopes", [])),
             row.get("mode", "read"), row.get("enabled", True)))


def test_default_policy_applies_when_no_row_exists(pg_store):
    _policy_table(pg_store)
    grants = ha.resolve_grants(pg_store, HO)
    assert {g.source_tenant for g in grants} == {"fptshop", "long_chau"}
    assert all(g.mode == "read" for g in grants)


def test_a_db_row_narrows_the_scopes(pg_store):
    _policy_table(pg_store)
    _insert_policy(pg_store, tenant_id=HO, source_tenant="fptshop",
                   org_unit_scopes=["finance-tax"])
    grants = {g.source_tenant: g for g in ha.resolve_grants(pg_store, HO)}
    assert grants["fptshop"].org_unit_scopes == ("finance-tax",)
    assert grants["fptshop"].covers("finance-tax")
    assert not grants["fptshop"].covers("retail-ecommerce")


def test_a_db_row_can_never_widen_beyond_the_code_default(pg_store):
    """RED if the intersection is dropped: a row naming a scope outside the code
    default must not grant it."""
    _policy_table(pg_store)
    _insert_policy(pg_store, tenant_id=HO, source_tenant="fptshop",
                   org_unit_scopes=["retail-ecommerce", "finance-tax"])
    grants = {g.source_tenant: g for g in ha.resolve_grants(pg_store, HO)}
    assert grants["fptshop"].org_unit_scopes == ("finance-tax",)
    assert not grants["fptshop"].covers("retail-ecommerce")


def test_a_row_for_an_ungranted_source_tenant_is_ignored(pg_store):
    _policy_table(pg_store)
    _insert_policy(pg_store, tenant_id="fptshop", source_tenant="long_chau",
                   org_unit_scopes=["*"])
    assert ha.resolve_grants(pg_store, "fptshop") == ()


def test_a_write_mode_row_cannot_even_be_stored(pg_store):
    """A cross-tenant WRITE grant is impossible at BOTH layers.

    ``resolve_grants`` ignores a non-``read`` mode (the code layer), and the
    migration the integration stage landed carries
    ``CHECK (mode IN ('read'))`` — so the row cannot exist in the first place.
    This asserts the stronger, outer guarantee: the insert is REFUSED. Before the
    migration this test inserted a ``write`` row and proved the code ignored it;
    that scenario is now unreachable, which is the point of the constraint.
    """
    import psycopg

    _policy_table(pg_store)
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_policy(pg_store, tenant_id=HO, source_tenant="fptshop",
                       org_unit_scopes=["*"], mode="write")
    # And the wall is still closed afterwards: no grant leaked from the attempt.
    grants = {g.source_tenant for g in ha.resolve_grants(pg_store, HO)}
    assert grants == {"fptshop", "long_chau"}, "the refused row changed the grants"
    assert all(g.mode == "read" for g in ha.resolve_grants(pg_store, HO))


def test_a_disabled_row_falls_back_to_the_default(pg_store):
    _policy_table(pg_store)
    _insert_policy(pg_store, tenant_id=HO, source_tenant="fptshop",
                   org_unit_scopes=["finance-tax"], enabled=False)
    grants = {g.source_tenant for g in ha.resolve_grants(pg_store, HO)}
    assert grants == {"fptshop", "long_chau"}


def test_a_db_fault_degrades_to_the_code_default(pg_store):
    """No policy table at all (the pre-integration state) → the in-code default,
    never an exception and never a wider scope."""
    grants = ha.resolve_grants(pg_store, HO)
    assert {g.source_tenant for g in grants} == {"fptshop", "long_chau"}


# ── Audit ────────────────────────────────────────────────────────────────────

def _audit_rows(store, event_type: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT actor, payload_json, tenant_id FROM audit_events "
               "WHERE event_type = %s", (event_type,))
    return [dict(r) for r in rows]


def test_a_cross_tenant_read_is_audited_with_the_source_tenant(pg_store):
    ha.audit_cross_tenant_read(
        pg_store, tenant=HO, source_tenants=[HO, "fptshop"],
        actor="bod.user", resource="worker:list", org_unit="finance-tax")
    rows = _audit_rows(pg_store, "cross_tenant.read")
    assert len(rows) == 1, rows
    payload = rows[0]["payload_json"]
    assert payload["source_tenants"] == ["fptshop"], "the home tenant leaked in"
    assert payload["mode"] == "read"
    assert payload["org_unit"] == "finance-tax"
    assert rows[0]["actor"] == "bod.user"
    assert rows[0]["tenant_id"] == HO


def test_a_same_tenant_read_writes_no_audit_noise(pg_store):
    ha.audit_cross_tenant_read(
        pg_store, tenant="fptshop", source_tenants=["fptshop", ""],
        actor="finance.lead", resource="worker:list")
    assert _audit_rows(pg_store, "cross_tenant.read") == []


def test_an_audit_fault_never_fails_the_read(pg_store):
    class _Broken:
        def audit(self, **_kw):
            raise RuntimeError("audit sink down")

    # Must not raise: the caller already passed policy; losing the audit row is
    # logged + metered, not a denial of a lawful read.
    ha.audit_cross_tenant_read(
        _Broken(), tenant=HO, source_tenants=["fptshop"], actor="x",
        resource="worker:list")
