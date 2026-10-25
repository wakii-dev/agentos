"""Factory S2b — an MCP tool output that is an object-store REF feeds a later step as a TABLE.

The gap (S2a P1): ``payroll.list_payroll_rows`` answers ``rows_ref`` (a MinIO ref), so the
WF-HR-02 comparison had a string where a table belongs and could not run. Fix (generic):
the ``read_ref`` op (fetch family) + library definition ``ref_table_read`` — the ref is read
through the ONE object-store door (``activities._s3.download_bytes_from_s3``) and the
canonical reader (``csv_io``), platform bucket only, size/row caps, schema check, no row in
logs; the generator inserts it between the read and the comparison (``test_s2b_gen``).

Exit gate here: the GENERATED WF-HR-02 steps (s04a read → s04b ref_table_read → s04c
keyed_reconcile) run on the real in-process ``Executor`` with the PUBLISHED definitions, the
MCP read on the real mock contract and the payroll CSV in the in-memory object store.
"""
from __future__ import annotations

import asyncio
import logging

import pandas as pd
import pytest

from services.runtime.object_refs import RefError, parse_ref, read_ref_bytes
from services.runtime.operation_errors import OperationError
from services.runtime.operations.base import OpContext
from services.runtime.operations.read_ref import execute, read_table
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import seed_worker_pack
from services.tests.test_s1c_data_support import MockMcp
from services.tests.test_s2b_support import (  # noqa: F401 — fixtures
    draft_workflow, library_db, object_store, outputs, put, run_definition,
)

TENANT = "fptshop"
#: the payroll mock contract's default answer, rendered for the calling tenant
REF = f"minio://mock/tenants/{TENANT}/mcp/payroll/2026-10-mock.csv"
PAYROLL_CSV = ("ma_nv,ky,khoan,so_tien\n"
               "NV-MOCK-0001,2026-10,PC_AN_TRUA,730000\n"
               "NV-MOCK-0002,2026-10,PC_AN_TRUA,730000\n"
               "NV-MOCK-0004,2026-10,THUONG,1000000\n").encode()


def _ctx(**extra) -> OpContext:
    return OpContext(expr=ExprEngine(), extra={"tenant_id": TENANT, **extra})


def _table(ref, params, **extra):
    return asyncio.run(execute({"content_kind": "table", **params}, ref, _ctx(**extra)))


# ── the ref (fail closed) ────────────────────────────────────────────────────


@pytest.mark.parametrize("bad", [
    "", "http://mock/payroll/x.csv", "minio://mock", "minio://mock/", "minio:///x.csv",
    "minio://mock/../secrets/x.csv", "minio://mock/a//b.csv", "minio://mock/./a.csv",
    "minio://mock/a\\b.csv", "minio://mock/a\x00.csv", 42, None,
])
def test_a_malformed_ref_is_refused(bad):
    with pytest.raises(RefError):
        parse_ref(bad)


OWN = {"tenant_id": TENANT}


def test_a_ref_into_another_bucket_is_never_read(object_store):
    ref = f"minio://other/tenants/{TENANT}/mcp/payroll/x.csv"
    put(object_store, ref, PAYROLL_CSV)
    with pytest.raises(RefError, match="ngoài nền tảng"):
        read_ref_bytes(ref, max_bytes=1024, extra=OWN)


def test_a_missing_object_and_an_oversized_object_fail_loud(object_store):
    with pytest.raises(RefError, match="Không đọc được"):
        read_ref_bytes(REF, max_bytes=1024, extra=OWN)
    put(object_store, REF, PAYROLL_CSV)
    with pytest.raises(RefError, match="vượt giới hạn"):
        read_ref_bytes(REF, max_bytes=10, extra=OWN)


# ── the table (canonical reader, caps, schema) ───────────────────────────────


def test_a_csv_ref_becomes_the_real_table(object_store, caplog):
    put(object_store, REF, PAYROLL_CSV)
    caplog.set_level(logging.DEBUG)
    frame = _table(REF, {"columns": ["ma_nv", "so_tien"]})
    assert frame.to_dict("records")[0] == {"ma_nv": "NV-MOCK-0001", "ky": "2026-10",
                                           "khoan": "PC_AN_TRUA", "so_tien": 730000}
    assert len(frame) == 3
    # no row, no key in ANY log line of the read path (the _s3 reader logs a key digest)
    assert "NV-MOCK" not in caplog.text and "payroll/" not in caplog.text
    assert "sha256:" in caplog.text


def test_an_excel_ref_reads_through_the_same_door(object_store):
    import io

    buffer = io.BytesIO()
    pd.DataFrame([{"ma_nv": "NV-MOCK-0001", "so_tien": 1}]).to_excel(buffer, index=False)
    ref = f"minio://mock/tenants/{TENANT}/mcp/payroll/k.xlsx"
    put(object_store, ref, buffer.getvalue())
    frame = _table(ref, {"columns": ["ma_nv"]})
    assert frame.to_dict("records") == [{"ma_nv": "NV-MOCK-0001", "so_tien": 1}]


def test_more_rows_than_the_cap_are_refused_never_truncated(object_store):
    put(object_store, REF, PAYROLL_CSV)
    with pytest.raises(OperationError, match="hơn 2 dòng"):
        _table(REF, {"columns": ["ma_nv"], "max_rows": 2})


def test_a_missing_declared_column_fails_loud_with_the_real_header(object_store):
    put(object_store, REF, PAYROLL_CSV)
    with pytest.raises(OperationError, match="thiếu cột") as exc:
        _table(REF, {"columns": ["ma_nv", "luong_co_ban"]})
    assert exc.value.available_columns == ["khoan", "ky", "ma_nv", "so_tien"]


def test_an_unknown_format_and_a_non_string_ref_are_refused(object_store):
    ref = f"minio://mock/tenants/{TENANT}/mcp/payroll/x.json"
    put(object_store, ref, b"{}")
    with pytest.raises(OperationError, match="định dạng"):
        _table(ref, {"columns": ["a"]})
    with pytest.raises(OperationError, match="chuỗi"):
        read_table(["minio://mock/a.csv"], {"columns": ["a"]}, {})


def test_a_trial_reads_its_synthetic_object_never_the_store(object_store):
    ref = "minio://mock/tenants/trial/mcp/payroll/2026-10-mock.csv"  # trial tenant
    frame = read_table(ref, {"columns": ["ma_nv"]},
                       {"trial": True, "ref_objects": {ref: PAYROLL_CSV}})
    assert len(frame) == 3 and object_store == {}
    with pytest.raises(RefError, match="Trial"):
        read_table(ref, {"columns": ["ma_nv"]}, {"trial": True, "ref_objects": {}})


# ── exit gate: WF-HR-02's comparison on real rows (PG, in-process executor) ───


OWN_ROWS = [  # the C&B file after the S2a checks (synthetic)
    {"ma_nv": "NV-MOCK-0001", "khoan": "PC_AN_TRUA", "so_tien": 730000},
    {"ma_nv": "NV-MOCK-0002", "khoan": "PC_AN_TRUA", "so_tien": 800000},
    {"ma_nv": "NV-MOCK-0003", "khoan": "THUONG", "so_tien": 500000},
]


def _hr02_pack() -> dict:
    """The generated WF-HR-02 comparison (s04a → s04b → s04c) + the author's values."""
    return draft_workflow("hr-h4-payroll-data-control", "wf_hr_02", {
        "s04a_list_payroll_rows": {"params": {"period": "${period}",
                                              "employee_ids": "${employee_ids}"}},
        "s04b_read_rows": {"params": {"columns": ["ma_nv", "khoan", "so_tien"]}},
        "s04c_compare": {"params": {"keys": ["ma_nv", "khoan"], "compare_fields": ["so_tien"],
                                    "tolerance": 0},
                         "inputs": {"left": "${own_rows}"}},
    }, inputs=[{"name": "period", "type": "string", "required": True},
               {"name": "employee_ids", "type": "array", "required": True},
               {"name": "own_rows", "type": "array", "required": True}])


@pytest.fixture
def mcp(monkeypatch):
    from services.runtime import activities

    mock = MockMcp()
    monkeypatch.setitem(activities.REGISTRY, "mcp_call", mock)
    return mock


def test_wf_hr_02_compares_the_file_with_the_real_payroll_rows(library_db, object_store, mcp,
                                                                tmp_path):
    put(object_store, REF, PAYROLL_CSV)
    seed_worker_pack(library_db, _hr02_pack(), tenant_id=TENANT)
    run, steps = run_definition(library_db, tmp_path, f"wf_hr_02.{TENANT}", {
        "period": "2026-10", "employee_ids": ["NV-MOCK-0001", "NV-MOCK-0002"],
        "own_rows": OWN_ROWS}, TENANT)
    assert run["status"] == "succeeded", run.get("error")
    assert [c["tool"] for c in mcp.calls] == ["list_payroll_rows"]
    assert len(outputs(steps["s04b_read_rows"])["rows"]) == 3
    got = {(r["ma_nv"], r["khoan"]): r["_match"]
           for r in outputs(steps["s04c_compare"])["reconciled"]}
    assert got == {("NV-MOCK-0001", "PC_AN_TRUA"): "match",
                   ("NV-MOCK-0002", "PC_AN_TRUA"): "mismatch",
                   ("NV-MOCK-0003", "THUONG"): "missing_right",
                   ("NV-MOCK-0004", "THUONG"): "missing_left"}


def test_wf_hr_02_stops_loud_when_the_payroll_file_lacks_a_column(library_db, object_store,
                                                                   mcp, tmp_path):
    put(object_store, REF, b"ma_nv,ky,so_tien\nNV-MOCK-0001,2026-10,730000\n")
    seed_worker_pack(library_db, _hr02_pack(), tenant_id=TENANT)
    run, steps = run_definition(library_db, tmp_path, f"wf_hr_02.{TENANT}", {
        "period": "2026-10", "employee_ids": ["NV-MOCK-0001"], "own_rows": OWN_ROWS}, TENANT)
    assert run["status"] == "failed"
    assert "thiếu cột" in str(run.get("error") or steps["s04b_read_rows"].get("error"))
    assert "s04c_compare" not in steps or steps["s04c_compare"]["status"] != "succeeded"
