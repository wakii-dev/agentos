"""mcp-external-gateway T-10 / R-5 — a vendor token is readable ONLY by the external tool
call (access token, as the bound worker) or the platform OAuth service (both kinds).

Runs the production rule (``session_vault.vendor_token_caller``) through the vault double,
which defers to it. Red when reverted: the ``get`` gate line in either vault.
"""
from __future__ import annotations

import pytest

from services.runtime.session_vault import vendor_token_caller

from ._ext_t10_support import vault  # noqa: F401 - pytest fixture

TENANT = "fptshop"
ACCESS = "api_cred:fptshop:mcp-ext.cred1:vendor_access"
REFRESH = "api_cred:fptshop:mcp-ext.cred1:vendor_refresh"
PAT = "api_cred:fptshop:mcp-cred.cred2:token"
SERVICE = "system-vendor-oauth"


def _put(vault, key, worker="wk_a"):
    vault.put(key, b"SAMPLE-T10-VALUE", actor="owner", source_system="mcp-ext",
              tenant_id=TENANT)
    vault.bind_worker(key, worker, bound_by="owner")
    vault.bind_worker(key, SERVICE, bound_by="owner")


def test_the_tool_call_reads_the_access_token_as_the_bound_worker(vault):
    _put(vault, ACCESS)
    assert vault.get(ACCESS, tenant_id=TENANT, caller_kind="mcp_external",
                     caller_worker_id="wk_a") == b"SAMPLE-T10-VALUE"
    with pytest.raises(PermissionError):  # binding still applies
        vault.get(ACCESS, tenant_id=TENANT, caller_kind="mcp_external",
                  caller_worker_id="wk_other")


@pytest.mark.parametrize("access", [
    {"caller_kind": "human", "actor": "owner"},
    {"caller_kind": "human", "actor": "admin", "is_admin": True},
    {"caller_kind": "service", "caller_worker_id": "wk_a"},
])
def test_nobody_else_reads_a_vendor_token_back(vault, access):
    _put(vault, ACCESS)
    with pytest.raises(PermissionError, match="vendor token"):
        vault.get(ACCESS, tenant_id=TENANT, **access)


def test_the_refresh_token_is_for_the_oauth_service_only(vault):
    _put(vault, REFRESH)
    with pytest.raises(PermissionError):
        vault.get(REFRESH, tenant_id=TENANT, caller_kind="mcp_external",
                  caller_worker_id="wk_a")
    assert vault.get(REFRESH, tenant_id=TENANT, caller_kind="service",
                     caller_worker_id=SERVICE) == b"SAMPLE-T10-VALUE"


def test_the_external_caller_kind_cannot_read_anything_else(vault):
    _put(vault, PAT)
    with pytest.raises(PermissionError):
        vault.get(PAT, tenant_id=TENANT, caller_kind="mcp_external", caller_worker_id="wk_a")


def test_the_rule_maps_the_external_caller_to_a_service_read():
    assert vendor_token_caller(ACCESS, "mcp_external", "wk") == "service"
    assert vendor_token_caller(PAT, "service", "wk") == "service"
    assert vendor_token_caller(PAT, "human", None) == "human"
