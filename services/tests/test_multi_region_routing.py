"""Tests for multi-region routing, geo-routing, and tenant residency enforcement.

WS 4.1 — Multi-region deployment.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

REGIONS = ("vn", "jp", "eu", "us")
REPO_ROOT = Path(__file__).resolve().parents[2]
REGIONS_DIR = REPO_ROOT / "infra" / "helm" / "regions"
CDN_CONFIG = REPO_ROOT / "infra" / "cdn" / "edge-config.yaml"
TENANTS_SEED = REPO_ROOT / "sample_data" / "tenants_seed.json"


def load_region_values(region: str) -> dict:
    path = REGIONS_DIR / f"values-{region}.yaml"
    with open(path) as f:
        return yaml.safe_load(f)


def load_cdn_config() -> dict:
    with open(CDN_CONFIG) as f:
        return yaml.safe_load(f)


def load_tenants() -> list:
    with open(TENANTS_SEED) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Region selection logic (mock implementation for testing)
# ---------------------------------------------------------------------------

GEO_ROUTING_RULES = {
    "VN": "vn", "KH": "vn", "LA": "vn", "MM": "vn", "TH": "vn",
    "JP": "jp", "KR": "jp", "TW": "jp", "HK": "jp", "SG": "jp",
    "MY": "jp", "PH": "jp", "ID": "jp", "AU": "jp", "NZ": "jp",
    "DE": "eu", "FR": "eu", "GB": "eu", "NL": "eu", "IT": "eu",
    "ES": "eu", "PL": "eu", "SE": "eu", "NO": "eu", "DK": "eu",
    "US": "us", "CA": "us", "MX": "us", "BR": "us",
}


def resolve_region_for_country(country_code: str) -> str:
    """Resolve region from country code. Default: vn."""
    return GEO_ROUTING_RULES.get(country_code.upper(), "vn")


def enforce_tenant_residency(tenant_id: str, tenants: list) -> str | None:
    """Return the region_code for a tenant, or None if not found."""
    for t in tenants:
        if t["tenant_id"] == tenant_id:
            return t.get("region_code", "vn")
    return None


def is_request_allowed(tenant_region: str, request_region: str) -> bool:
    """Check if a request to a region is allowed for a tenant bound to another."""
    return tenant_region == request_region


# ---------------------------------------------------------------------------
# Tests: Region YAML parsing
# ---------------------------------------------------------------------------


class TestRegionYamlParsing:
    @pytest.mark.parametrize("region", REGIONS)
    def test_region_values_parse(self, region: str):
        """All region YAML files must parse without error."""
        data = load_region_values(region)
        assert data is not None
        assert data["region"]["code"] == region

    @pytest.mark.parametrize("region", REGIONS)
    def test_region_has_required_fields(self, region: str):
        data = load_region_values(region)
        assert "env" in data
        assert "AGENTOPS_REGION" in data["env"]
        assert "AGENTOPS_DB_URL" in data["env"]
        assert "AGENTOPS_REDIS_URL" in data["env"]
        assert "AGENTOPS_S3_ENDPOINT" in data["env"]
        assert "AGENTOPS_KMS_REGION" in data["env"]


# ---------------------------------------------------------------------------
# Tests: Geo-routing
# ---------------------------------------------------------------------------


class TestGeoRouting:
    def test_vietnam_routes_to_vn(self):
        assert resolve_region_for_country("VN") == "vn"

    def test_japan_routes_to_jp(self):
        assert resolve_region_for_country("JP") == "jp"

    def test_germany_routes_to_eu(self):
        assert resolve_region_for_country("DE") == "eu"

    def test_us_routes_to_us(self):
        assert resolve_region_for_country("US") == "us"

    def test_unknown_country_defaults_to_vn(self):
        assert resolve_region_for_country("ZZ") == "vn"

    def test_case_insensitive(self):
        assert resolve_region_for_country("vn") == "vn"


# ---------------------------------------------------------------------------
# Tests: Tenant residency enforcement
# ---------------------------------------------------------------------------


class TestTenantResidency:
    def test_fptshop_bound_to_vn(self):
        tenants = load_tenants()
        assert enforce_tenant_residency("fptshop", tenants) == "vn"

    def test_jp_enterprise_bound_to_jp(self):
        tenants = load_tenants()
        assert enforce_tenant_residency("jp-enterprise-01", tenants) == "jp"

    def test_eu_compliance_bound_to_eu(self):
        tenants = load_tenants()
        assert enforce_tenant_residency("eu-compliance-01", tenants) == "eu"

    def test_unknown_tenant_returns_none(self):
        tenants = load_tenants()
        assert enforce_tenant_residency("nonexistent", tenants) is None

    def test_request_allowed_same_region(self):
        assert is_request_allowed("vn", "vn") is True

    def test_request_denied_cross_region(self):
        assert is_request_allowed("vn", "eu") is False


# ---------------------------------------------------------------------------
# Tests: CDN config
# ---------------------------------------------------------------------------


class TestCDNConfig:
    def test_cdn_config_parses(self):
        data = load_cdn_config()
        assert data["provider"] == "cloudflare"

    def test_geo_routing_has_all_regions(self):
        data = load_cdn_config()
        rules = data["geoRouting"]["rules"]
        regions_in_rules = {r["region"] for r in rules}
        assert regions_in_rules == {"vn", "jp", "eu", "us"}
