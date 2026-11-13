"""TD-0198 — a client-supplied object key is read only inside the caller's tenant.

One shared helper (``services/infra/object_key_scope.py``) guards every place a key that
came from a client is turned into bytes: the run-side upload bridge, the report template
loader, the POST /runs fail-fast and the recording test-run readers. Each test names a
key under ANOTHER tenant and asserts it is refused with ZERO bytes read.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from services.infra.object_key_scope import (
    ObjectKeyScopeError,
    is_tenant_scoped_key,
    require_tenant_scoped_key,
)
from services.runtime.operations.base import OperationError

OWN = "tenants/fptshop/uploads/up_1/data.csv"
FOREIGN = "tenants/longchau/uploads/up_9/payroll.xlsx"


# ── the helper ────────────────────────────────────────────────────────────────

def test_helper_accepts_own_tenant_key():
    assert require_tenant_scoped_key(OWN, "fptshop") == OWN
    assert require_tenant_scoped_key(OWN, "fptshop", "uploads") == OWN


@pytest.mark.parametrize("key", [
    FOREIGN,
    "tenants/fptshop",                                # the bare prefix, no object
    "tenants/fptshop/",
    "tenants/fptshopx/uploads/a.csv",                 # prefix-confusion: other tenant
    "tenants/fptshop/../longchau/uploads/a.csv",      # traversal segment
    "tenants/fptshop/./uploads/a.csv",
    "tenants/fptshop//uploads/a.csv",
    "/tenants/fptshop/uploads/a.csv",
    "runs/r1/sources/a.csv",                           # not a tenant-owned key
    "edge/fptshop/r/s/a.csv",
    "tenants\\fptshop\\a.csv",
    "",
    None,
    123,
])
def test_helper_refuses_out_of_scope_keys(key):
    with pytest.raises(ObjectKeyScopeError):
        require_tenant_scoped_key(key, "fptshop")
    assert is_tenant_scoped_key(key, "fptshop") is False


@pytest.mark.parametrize("tenant", [None, "", "a/b", "..", "."])
def test_helper_fails_closed_without_a_clean_tenant(tenant):
    with pytest.raises(ObjectKeyScopeError):
        require_tenant_scoped_key(OWN, tenant)


def test_helper_subscope_is_enforced():
    key = "tenants/fptshop/test-runs/rec_1/abc-file.xlsx"
    assert is_tenant_scoped_key(key, "fptshop", "test-runs", "rec_1")
    assert not is_tenant_scoped_key(key, "fptshop", "test-runs", "rec_2")


# ── run-side upload bridge (every run entry point lands here) ─────────────────

def _upload_spec():
    return {
        "skill_id": "ingest", "name": "ingest", "skill_type": "form_upload",
        "mission": "m", "version": 1,
        "inputs": [{"name": "up", "type": "table", "source": "upload", "required": True}],
        "outputs": [{"name": "up_data", "type": "table"}],
        "operations": [{"id": "op", "kind": "merge", "input_ref": "up",
                        "params": {"mode": "concat"}}],
    }


@pytest.fixture
def read_spy(monkeypatch):
    """Record every object read; return a tiny frame so the OWN-tenant case succeeds."""
    import pandas as pd

    import services.runtime.specs.artifact_data as ad

    reads: list[str] = []

    def fake_frame(store, *, minio_key=None, **kw):
        reads.append(minio_key)
        return pd.DataFrame({"a": [1]})

    def fake_bytes(store, key):
        reads.append(key)
        return b"%PDF-1.4", "application/pdf"

    monkeypatch.setattr(ad, "load_download_frame", fake_frame)
    monkeypatch.setattr(ad, "resolve_artifact_bytes", fake_bytes)
    return reads


def test_upload_bridge_refuses_other_tenant_key_and_reads_nothing(read_spy):
    from services.runtime.specs.upload_data import materialize_upload_inputs

    with pytest.raises(OperationError, match="tenant"):
        materialize_upload_inputs(_upload_spec(), {"up": FOREIGN}, tenant_id="fptshop")
    assert read_spy == []


def test_upload_bridge_refuses_document_key_of_other_tenant(read_spy):
    from services.runtime.specs.upload_data import materialize_upload_inputs

    with pytest.raises(OperationError, match="tenant"):
        materialize_upload_inputs(
            _upload_spec(), {"up": "tenants/longchau/uploads/up_9/contract.pdf"},
            tenant_id="fptshop")
    assert read_spy == []


def test_upload_bridge_without_tenant_fails_closed(read_spy):
    from services.runtime.specs.upload_data import materialize_upload_inputs

    with pytest.raises(OperationError, match="tenant"):
        materialize_upload_inputs(_upload_spec(), {"up": OWN})
    assert read_spy == []


def test_upload_bridge_reads_own_tenant_key(read_spy):
    from services.runtime.specs.upload_data import materialize_upload_inputs

    out = materialize_upload_inputs(_upload_spec(), {"up": OWN}, tenant_id="fptshop")
    assert read_spy == [OWN]
    assert list(out["up"].columns) == ["a"]


# ── report template loader (the run-input ref of a template deliverable) ──────

def test_template_loader_refuses_other_tenant_run_input(read_spy):
    from services.runtime.report_delivery.template_source import template_loader_from_context

    load = template_loader_from_context({
        "store": object(), "run_id": "r", "tenant_id": "fptshop",
        "run_inputs": {"mau": FOREIGN},
    })
    with pytest.raises(ValueError, match="tenant"):
        load({"input": "mau"})
    assert read_spy == []


def test_template_loader_reads_own_tenant_run_input(read_spy):
    from services.runtime.report_delivery.template_source import template_loader_from_context

    load = template_loader_from_context({
        "store": object(), "run_id": "r", "tenant_id": "fptshop",
        "run_inputs": {"mau": "tenants/fptshop/uploads/up_1/mau.xlsx"},
    })
    assert load({"input": "mau"}) == b"%PDF-1.4"
    assert read_spy == ["tenants/fptshop/uploads/up_1/mau.xlsx"]


# ── POST /runs fail-fast (no run row for a forged key) ────────────────────────

def test_run_start_refuses_other_tenant_key_in_inputs():
    from services.api._run_start_service import assert_input_object_keys_in_tenant

    from services.api.errors import AppException

    with pytest.raises(AppException) as exc:
        assert_input_object_keys_in_tenant({"up": [OWN, FOREIGN], "d": "2026-10-01"}, "fptshop")
    assert exc.value.definition.status == 403 and str(exc.value) == "PERMISSION_DENIED"
    assert_input_object_keys_in_tenant({"up": OWN, "d": "2026-10-01", "n": 3}, "fptshop")


def test_run_start_refuses_a_client_supplied_table_ref():
    """Review Pass 1 (P2): the worker skips a TableRef as already materialized, so a
    forged ``{__kind__: table_ref, uri: runs/<other>/spill/…}`` must die at the request."""
    from services.api._run_start_service import assert_input_object_keys_in_tenant
    from services.api.errors import AppException
    from services.runtime.perf.table_transport import TABLE_REF_KIND

    forged = {"__kind__": TABLE_REF_KIND, "uri": "runs/r_other/spill/s/t-abc.pkl",
              "format": "pickle"}
    for inputs in ({"up": forged}, {"up": [OWN, forged]}):
        with pytest.raises(AppException) as exc:
            assert_input_object_keys_in_tenant(inputs, "fptshop")
        assert exc.value.definition.status == 403


# ── recording test-run readers delegate to the same helper ────────────────────

def test_recording_readers_share_the_helper():
    from services.api._recording_columns import _validate_object_key
    from services.api.routes_recording_library import _valid_test_run_key

    good = "tenants/fptshop/test-runs/rec_1/abc-file.xlsx"
    assert _valid_test_run_key(good, "fptshop", "rec_1")
    assert _validate_object_key(good, tenant_id="fptshop", recording_id="rec_1") == good
    bad = "tenants/fptshop/test-runs/rec_1//../../longchau/test-runs/rec_1/x.xlsx"
    assert not _valid_test_run_key(bad, "fptshop", "rec_1")
    with pytest.raises(HTTPException):
        _validate_object_key(bad, tenant_id="fptshop", recording_id="rec_1")
