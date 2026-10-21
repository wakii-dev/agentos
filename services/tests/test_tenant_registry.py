"""Unit tests for the tenant registry store (tenant-management-db-sot R-2).

Covers: seed present (in-memory backend pre-seeded with the canonical tenants);
list active-only vs all; get; create (success + duplicate conflict); slug
normalize + validate; update partial fields; set_status enable/disable; missing
slug → not-found. Runs against the in-memory backend (tests use a sqlite
``AGENTOS_DB_URL`` so the store selects ``_InMemoryTenantStore``).
"""
from __future__ import annotations

import pytest

from services.runtime import tenant_registry as reg
from services.runtime.tenant_registry import (
    TenantConflictError, TenantNotFoundError, TenantValidationError, reset_store,
)


@pytest.fixture(autouse=True)
def _clean_store():
    reset_store()
    yield
    reset_store()


class TestSeed:
    def test_canonical_tenants_seeded(self):
        slugs = {t["slug"] for t in reg.list_tenants(active_only=True)}
        assert {"frt", "fptshop", "long_chau"} <= slugs

    def test_seed_matches_jwt_chain_values(self):
        # The seed slugs must match the dev-user chain claims (fptshop/long_chau)
        # so the FE switcher can resolve the active tenant from the JWT chain.
        get = reg.get_tenant("long_chau")
        assert get is not None
        assert get["sub_label"] == "FRT · Long Châu"
        assert get["logo"] == "LC"

    def test_public_shape_is_metadata_only(self):
        row = reg.list_tenants()[0]
        # config-sot P3 / B5 added the per-tenant reporting ``timezone`` (additive
        # metadata, defaults to Asia/Ho_Chi_Minh).
        # kb-v2-port R-19 added the read-side ``parent_slug`` (additive, null = none).
        assert set(row.keys()) == {
            "slug", "display_name", "sub_label", "logo", "brand_color",
            "timezone", "status", "parent_slug"}
        assert row["timezone"] == "Asia/Ho_Chi_Minh"


class TestList:
    def test_active_only_hides_inactive(self):
        reg.set_status("fptshop", "inactive")
        active = {t["slug"] for t in reg.list_tenants(active_only=True)}
        assert "fptshop" not in active
        all_ = {t["slug"] for t in reg.list_tenants(active_only=False)}
        assert "fptshop" in all_

    def test_list_sorted_by_slug(self):
        slugs = [t["slug"] for t in reg.list_tenants(active_only=False)]
        assert slugs == sorted(slugs)


class TestGet:
    def test_get_existing(self):
        assert reg.get_tenant("frt")["display_name"] == "AgentOS"

    def test_get_missing_returns_none(self):
        assert reg.get_tenant("nope-xyz") is None

    def test_get_normalizes_slug(self):
        assert reg.get_tenant("  FRT ")["slug"] == "frt"

    def test_get_invalid_slug_raises(self):
        with pytest.raises(TenantValidationError):
            reg.get_tenant("a")  # too short


class TestCreate:
    def test_create_success(self):
        row = reg.create_tenant("nhathuoc", "AgentOS", sub_label="FRT · Nhà thuốc",
                                logo="NT", brand_color="#0a7")
        assert row["slug"] == "nhathuoc"
        assert row["status"] == "active"
        assert row["brand_color"] == "#0a7"
        assert reg.get_tenant("nhathuoc") is not None

    def test_create_normalizes_slug(self):
        row = reg.create_tenant("Shop_2", "Shop Two")
        assert row["slug"] == "shop_2"

    def test_create_duplicate_raises_conflict(self):
        with pytest.raises(TenantConflictError):
            reg.create_tenant("frt", "AgentOS")

    def test_create_invalid_slug_raises(self):
        for bad in ("a", "x" * 41, "Bad Slug!", "", "with space"):
            with pytest.raises(TenantValidationError):
                reg.create_tenant(bad, "X")

    def test_create_empty_display_name_raises(self):
        with pytest.raises(TenantValidationError):
            reg.create_tenant("validslug", "   ")


class TestUpdate:
    def test_update_partial_fields(self):
        row = reg.update_tenant("frt", display_name="HQ", logo="HQ")
        assert row["display_name"] == "HQ"
        assert row["logo"] == "HQ"
        # untouched field preserved
        assert row["sub_label"] == "FRT · Hội sở"

    def test_update_status_via_update(self):
        row = reg.update_tenant("frt", status="inactive")
        assert row["status"] == "inactive"

    def test_update_invalid_status_raises(self):
        with pytest.raises(TenantValidationError):
            reg.update_tenant("frt", status="archived")

    def test_update_no_fields_raises(self):
        with pytest.raises(TenantValidationError):
            reg.update_tenant("frt")

    def test_update_missing_slug_raises_not_found(self):
        with pytest.raises(TenantNotFoundError):
            reg.update_tenant("nope-xyz", display_name="X")


class TestSetStatus:
    def test_disable_then_enable(self):
        assert reg.set_status("fptshop", "inactive")["status"] == "inactive"
        assert reg.set_status("fptshop", "active")["status"] == "active"

    def test_set_status_invalid_raises(self):
        with pytest.raises(TenantValidationError):
            reg.set_status("fptshop", "paused")

    def test_set_status_missing_slug_raises_not_found(self):
        with pytest.raises(TenantNotFoundError):
            reg.set_status("nope-xyz", "inactive")
