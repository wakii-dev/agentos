"""Factory S2b (OQ-S2b-1, P1) — an object ref is read ONLY under the run's tenant prefix.

A tool answer is a capability a server (or a forged fixture) could aim at another tenant's
object in the same bucket. The platform's ONE tenant key convention is
``tenants/<tenant_id>/…`` (``services.infra.object_key_scope``, TD-0198); ``read_ref`` (and
so every definition that consumes a ref) checks it before any byte is read. The other half:
servers write refs under ``tenants/<tenant>/mcp/<server>/`` — the platform tells them the
tenant (``X-AgentOS-Tenant`` from the client hub, never fillable by a credential header),
the SDK builds the key (``agentos_mcp_sdk.refs``), the mock renders ``{tenant}``.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from services.runtime.object_refs import RefError, read_ref_bytes, require_tenant_ref
from services.tests.test_mcp_client_hub import _call, captured, hub_db  # noqa: F401
from services.tests.test_s2b_support import object_store, put  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
SDK = ROOT / "connectors" / "agentos-mcps-template" / "sdk"


def test_a_ref_in_the_own_tenant_prefix_is_read(object_store):
    ref = "minio://mock/tenants/fptshop/mcp/payroll/x.csv"
    put(object_store, ref, b"a\n1\n")
    assert read_ref_bytes(ref, max_bytes=1024, extra={"tenant_id": "fptshop"}) == b"a\n1\n"


@pytest.mark.parametrize("ref", [
    "minio://mock/tenants/long_chau/mcp/payroll/x.csv",   # another tenant, same bucket
    "minio://mock/tenants/fptshop",                        # the prefix itself, no object
    "minio://mock/payroll/x.csv",                          # no tenant prefix at all
    "minio://mock/kb/fptshop/x.csv",                       # a platform area, not the tenant's
    "minio://mock/tenants/fptshopx/mcp/payroll/x.csv",    # a lookalike tenant id
])
def test_a_ref_outside_the_own_tenant_prefix_is_refused_before_any_read(object_store, ref):
    put(object_store, ref, b"secret-of-another-tenant")
    with pytest.raises(RefError, match="ngoài vùng dữ liệu"):
        read_ref_bytes(ref, max_bytes=1024, extra={"tenant_id": "fptshop"})


def test_no_known_tenant_refuses_every_ref(object_store):
    ref = "minio://mock/tenants/fptshop/mcp/payroll/x.csv"
    put(object_store, ref, b"a\n1\n")
    with pytest.raises(RefError, match="ngoài vùng dữ liệu"):
        read_ref_bytes(ref, max_bytes=1024, extra={})
    with pytest.raises(RefError):
        require_tenant_ref(ref, "")


def test_the_read_ref_op_reads_as_the_runs_tenant(object_store):
    """The op takes the tenant from the run context the interpreter is given (both
    engines: ``run_skill_spec_exec`` sets ``extra["tenant_id"]``)."""
    import asyncio

    from services.runtime.operation_errors import OperationError
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.read_ref import execute
    from services.runtime.specs.expr_engine import ExprEngine

    ref = "minio://mock/tenants/long_chau/mcp/payroll/x.csv"
    put(object_store, ref, b"ma_nv\nNV-MOCK-0001\n")
    params = {"content_kind": "table", "columns": ["ma_nv"]}
    ok = asyncio.run(execute(params, ref, OpContext(ExprEngine(),
                                                    extra={"tenant_id": "long_chau"})))
    assert len(ok) == 1
    with pytest.raises(OperationError, match="ngoài vùng dữ liệu"):
        asyncio.run(execute(params, ref, OpContext(ExprEngine(), extra={"tenant_id": "fptshop"})))


# ── the server side: tenant header, SDK key builder, mock rendering ──────────


@pytest.mark.asyncio
async def test_the_client_hub_tells_the_server_the_tenant(hub_db, captured):  # noqa: F811
    await _call(hub_db)
    assert captured[0]["headers"]["X-AgentOS-Tenant"] == "fptshop"


def test_a_credential_header_can_never_take_the_tenant_header_name():
    from services.runtime.tools.mcp_credentials_resolve import RESERVED_HEADERS

    assert "x-agentos-tenant" in RESERVED_HEADERS


@pytest.fixture
def sdk_refs():
    sys.path.insert(0, str(SDK))
    try:
        from agentos_mcp_sdk import refs
        from agentos_mcp_sdk.contract import ToolFailure

        yield refs, ToolFailure
    finally:
        sys.path.remove(str(SDK))


def test_the_sdk_writes_refs_under_the_callers_tenant(sdk_refs):
    refs, _ = sdk_refs
    ref = refs.object_ref({"x-agentos-tenant": "long_chau"}, "payroll", "2026-10", "rows.csv",
                          bucket="agentos")
    assert ref == "minio://agentos/tenants/long_chau/mcp/payroll/2026-10/rows.csv"
    assert require_tenant_ref(ref, "long_chau") == ("agentos", ref.split("agentos/", 1)[1])


@pytest.mark.parametrize("headers,parts", [
    ({}, ("rows.csv",)),                                    # no tenant header
    ({"x-agentos-tenant": "a/../b"}, ("rows.csv",)),        # unclean tenant
    ({"x-agentos-tenant": "fptshop"}, ("..",)),            # traversal in a part
    ({"x-agentos-tenant": "fptshop"}, ()),                  # no file name
])
def test_the_sdk_refuses_to_build_an_unattributable_key(sdk_refs, headers, parts):
    refs, tool_failure = sdk_refs
    with pytest.raises(tool_failure):
        refs.object_key(headers, "payroll", *parts)


def test_the_sdk_mock_mode_renders_the_tenant_or_leaves_it_to_fail_closed(sdk_refs):
    refs, _ = sdk_refs
    fixture = {"rows_ref": "minio://mock/tenants/{tenant}/mcp/payroll/x.csv"}
    assert refs.render_tenant(fixture, {"x-agentos-tenant": "fptshop"}) == {
        "rows_ref": "minio://mock/tenants/fptshop/mcp/payroll/x.csv"}
    assert refs.render_tenant(fixture, {}) == fixture
    assert refs.render_tenant(fixture, {"x-agentos-tenant": "a/b"}) == fixture


def test_every_mock_ref_is_rendered_under_the_calling_tenant():
    """Every fixture ref of the mock contract sits under ``tenants/{tenant}/mcp/<server>/``;
    a call renders it for the caller, a call without a tenant leaves it unreadable."""
    import json

    import tools.mcp_mock as mock

    fixtures = sorted((ROOT / "tools" / "mcp_mock" / "fixtures").glob("*.json"))
    refs = [ref for f in fixtures for ref in _refs(json.loads(f.read_text(encoding="utf-8")))]
    assert refs and all(r.startswith("minio://mock/tenants/{tenant}/mcp/") for r in refs)
    state = mock.MockState("payroll")
    args = {"period": "2026-10", "employee_ids": ["NV-MOCK-0001"]}
    out = mock.run_call(state, "payroll", "list_payroll_rows", args, idempotency_key=None,
                        tenant="long_chau").output
    assert out["rows_ref"] == "minio://mock/tenants/long_chau/mcp/payroll/2026-10-mock.csv"
    bare = mock.run_call(state, "payroll", "list_payroll_rows", args, idempotency_key=None)
    with pytest.raises(RefError):
        require_tenant_ref(bare.output["rows_ref"], "long_chau")


def _refs(value):
    if isinstance(value, str):
        return [value] if value.startswith("minio://") else []
    if isinstance(value, list):
        return [r for v in value for r in _refs(v)]
    if isinstance(value, dict):
        return [r for v in value.values() for r in _refs(v)]
    return []
