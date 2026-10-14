"""Tenant_config override tests for SoT-closeout A1.

  * _FEATURE_TIER → tenant_config (llm.feature_tier.<feature>): default = code map;
    per-tenant override; per-tenant isolation; malformed/invalid → code default;
    blank tenant → code default. End-to-end via llm_service._resolve_model.
  * Per-chain integration URLs → tenant_config (integration.<name>_url): default =
    env/code; per-tenant override; isolation; blank tenant → default.
"""
from __future__ import annotations

import pytest

from services.api import config
from services.api.config_infra import (
    get_bi_url_for_tenant,
    get_cqt_base_url_for_tenant,
    get_einvoice_portal_origin_for_tenant,
    get_fptshop_bi_url_for_tenant,
    get_longchau_bi_url_for_tenant,
)
from services.runtime import tenant_config_store
from services.runtime.ai import llm_service


# ── _FEATURE_TIER → tenant_config ────────────────────────────────────────────

class TestFeatureTierOverride:
    def test_default_is_code_map(self, monkeypatch, pg_store):
        store = pg_store
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        # 'explain' defaults to 'light' in the code map → no tenant override.
        assert config.llm_feature_tier("explain", "light", "T") == "light"
        assert config.llm_feature_tier("draft_workflow", "standard", "T") == "standard"

    def test_per_tenant_override_and_isolation(self, monkeypatch, pg_store):
        store = pg_store
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        tenant_config_store.set_value(store, "T", "llm.feature_tier.explain", "heavy")
        assert config.llm_feature_tier("explain", "light", "T") == "heavy"
        # isolation: another tenant still gets the code default
        assert config.llm_feature_tier("explain", "light", "OTHER") == "light"

    def test_invalid_tier_falls_to_default(self, monkeypatch, pg_store):
        store = pg_store
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        tenant_config_store.set_value(store, "T", "llm.feature_tier.explain", "ultra")
        assert config.llm_feature_tier("explain", "light", "T") == "light"

    def test_blank_tenant_is_default(self):
        assert config.llm_feature_tier("explain", "light", None) == "light"

    def test_resolve_model_end_to_end(self, monkeypatch, pg_store):
        store = pg_store
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        # auto routing for 'explain' → light model by default
        light = llm_service._resolve_model("explain", "auto", "T")
        assert light == llm_service.MODEL_LIGHT
        # override the tenant's tier to heavy → resolves the heavy model
        tenant_config_store.set_value(store, "T", "llm.feature_tier.explain", "heavy")
        heavy = llm_service._resolve_model("explain", "auto", "T")
        assert heavy == llm_service.MODEL_HEAVY
        # isolation: a different tenant still gets light
        assert llm_service._resolve_model("explain", "auto", "OTHER") == llm_service.MODEL_LIGHT
        # explicit model_tier still wins regardless of tenant override
        assert llm_service._resolve_model("explain", "standard", "T") == llm_service.MODEL_STANDARD

    def test_resolve_model_default_tenant_uses_code_map(self, monkeypatch, pg_store):
        store = pg_store
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        # __default__ tenant is treated as "no tenant" → code map only
        assert llm_service._resolve_model("explain", "auto", "__default__") == llm_service.MODEL_LIGHT


# ── Per-chain integration URLs → tenant_config ───────────────────────────────

_URL_CASES = [
    (get_bi_url_for_tenant, "integration.bi_url", "https://bi.example/bi"),
    (get_fptshop_bi_url_for_tenant, "integration.fptshop_bi_url", "https://fptshop.example/bi"),
    (get_longchau_bi_url_for_tenant, "integration.longchau_bi_url", "https://lc.example/bi"),
    (get_cqt_base_url_for_tenant, "integration.cqt_url", "https://cqt.example"),
    (get_einvoice_portal_origin_for_tenant, "integration.einvoice_portal_url", "https://einv.example"),
]


@pytest.mark.parametrize("accessor,key,override", _URL_CASES, ids=[c[1] for c in _URL_CASES])
def test_integration_url_default_and_override(accessor, key, override, monkeypatch, pg_store):
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    # No tenant → env/code default (non-empty URL).
    default = accessor(None)
    assert default and default.startswith("http")
    # No override for tenant → same default; isolation holds.
    assert accessor("T") == default
    tenant_config_store.set_value(store, "T", key, override)
    assert accessor("T") == override
    assert accessor("OTHER") == default


def test_blank_value_falls_to_default(monkeypatch, pg_store):
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    default = get_cqt_base_url_for_tenant(None)
    tenant_config_store.set_value(store, "T", "integration.cqt_url", "   ")
    assert get_cqt_base_url_for_tenant("T") == default


def test_chain_config_url_accessors(monkeypatch, pg_store):
    """The chain config bi_url_for / tax_portal_url_for resolve per-tenant."""
    import services.domain.tax_reconciliation.chains.fptshop  # noqa: F401 (register)
    import services.domain.tax_reconciliation.chains.longchau  # noqa: F401 (register)
    from services.domain.tax_reconciliation.core import ChainRegistry

    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    fptshop = ChainRegistry.get("fptshop")
    # default = the chain's env/code bi_url
    assert fptshop.bi_url_for(None) == fptshop.bi_url
    tenant_config_store.set_value(store, "T", "integration.fptshop_bi_url", "https://t.example/bi")
    assert fptshop.bi_url_for("T") == "https://t.example/bi"
    # isolation
    assert fptshop.bi_url_for("OTHER") == fptshop.bi_url
