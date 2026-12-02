"""Spec ams-sr-data-export T-2 / R-4 — the column names of a template file, never its rows.

A data-export ticket carries the template the requester wants filled (xlsx / xls / csv).
W7 only needs its HEADER (which columns are PII, which columns to list on the AMS card).
Generic fix: ``read_ref`` gets ``content_kind: "header"`` (same object-store door, same
``csv_io`` reader, same size cap) and the library definition ``ref_table_header@1.0.0``
wraps it. A file the reader cannot turn into named columns fails loud with the stable code
``[table_unreadable]`` (a ``for_each`` item report keeps it ⇒ «Cần xử lý»
template_unreadable); a store failure carries no code (a system fault). No model is called.
Synthetic, PII-free data only.
"""
from __future__ import annotations

import asyncio
import copy
import io
import logging

import pytest
from openpyxl import Workbook

from services.runtime.object_refs import RefError
from services.runtime.operation_errors import OperationError
from services.runtime.operations.base import OpContext
from services.runtime.operations.read_ref import TABLE_UNREADABLE, execute, read_header
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import load_pack
from services.tests.test_s2b_support import library_db, object_store, put  # noqa: F401

TENANT = "fptshop"
BASE = f"minio://mock/tenants/{TENANT}/mcp/jira-files/ingest/run-1"
COLUMNS = ["Mã cửa hàng", "Tên khách hàng", "Số điện thoại", "Doanh thu"]
SECRET_CELL = "CELL-MOCK-0001"  # a data value: must never appear in the result or a log


def _xlsx(rows: list[list]) -> bytes:
    book = Workbook()
    sheet = book.active
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _header(data, params=None, **extra):
    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": TENANT, **extra})
    return asyncio.run(execute({"content_kind": "header", **(params or {})}, data, ctx))


def _unreadable(data, **extra) -> str:
    with pytest.raises(OperationError) as exc:
        _header(data, **extra)
    assert not isinstance(exc.value, RefError)
    assert f"[{TABLE_UNREADABLE}]" in str(exc.value)
    return str(exc.value)


# ── the op ───────────────────────────────────────────────────────────────────


def test_excel_title_rows_above_the_header_are_skipped(object_store, caplog):
    ref = f"{BASE}/mau-xuat.xlsx"
    put(object_store, ref, _xlsx([["DANH SÁCH CẦN XUẤT"], [], COLUMNS,
                                  [SECRET_CELL, "KH mẫu", "0", 1000]]))
    caplog.set_level(logging.DEBUG)
    got = _header([{"ref": ref, "mime": "application/octet-stream"}])
    assert got == {"columns": COLUMNS, "files": [{"name": "mau-xuat.xlsx", "columns": COLUMNS}]}
    assert SECRET_CELL not in repr(got) and SECRET_CELL not in caplog.text


def test_a_header_only_template_reads(object_store):
    ref = f"{BASE}/chi-tieu-de.xlsx"
    put(object_store, ref, _xlsx([COLUMNS]))
    assert _header(ref)["columns"] == COLUMNS


def test_a_semicolon_csv_ref_reads_through_csv_io(object_store):
    ref = f"{BASE}/mau.csv"
    put(object_store, ref, ";".join(COLUMNS).encode("utf-8") + f"\n{SECRET_CELL};a;b;1\n".encode())
    got = _header(ref)
    assert got["columns"] == COLUMNS and SECRET_CELL not in repr(got)


def test_a_csv_the_tool_answered_as_text_reads_without_the_store(object_store):
    """The hub keeps a text attachment as ``text`` (``mcp_file_ingest``): no ref to read."""
    got = _header({"text": "Mã cửa hàng,Tháng\nCH-MOCK-01,2026-10\n", "filename": "t.csv",
                   "mime_type": "text/csv"})
    assert got == {"columns": ["Mã cửa hàng", "Tháng"],
                   "files": [{"name": "t.csv", "columns": ["Mã cửa hàng", "Tháng"]}]}
    assert object_store == {}


def test_several_files_union_their_columns_in_first_seen_order(object_store):
    import pandas as pd

    ref = f"{BASE}/a.xlsx"
    put(object_store, ref, _xlsx([["Mã cửa hàng", "Tháng"]]))
    frame = pd.DataFrame([{"ref": ref, "text": None},  # the interpreter's records seam
                          {"ref": None, "text": "Tháng;Doanh thu\n", "filename": "b.csv"}])
    got = _header(frame)
    assert got["columns"] == ["Mã cửa hàng", "Tháng", "Doanh thu"]
    assert [f["name"] for f in got["files"]] == ["a.xlsx", "b.csv"]


def test_blank_unnamed_columns_are_not_column_names(object_store):
    got = _header({"text": "Mã cửa hàng,,Tháng\nCH,,1\n", "filename": "t.csv"})
    assert got["columns"] == ["Mã cửa hàng", "Tháng"]


def test_a_broken_file_an_image_and_an_empty_file_are_unreadable(object_store):
    broken, image = f"{BASE}/hong.xlsx", f"{BASE}/anh.png"
    put(object_store, broken, b"PK\x03\x04 not a workbook")
    put(object_store, image, b"\x89PNG\r\n\x1a\n")
    assert "không đọc được bảng" in _unreadable(broken)
    assert "không phải bảng tính" in _unreadable({"ref": image, "mime": "image/png"})
    _unreadable({"text": "", "filename": "rong.csv"})
    _unreadable({"text": "a,b\n", "filename": "x.xlsx"})  # text is never a workbook


def test_a_store_failure_is_not_a_file_fault(object_store):
    with pytest.raises(RefError) as exc:
        _header(f"{BASE}/khong-co.csv")
    assert TABLE_UNREADABLE not in str(exc.value)
    with pytest.raises(RefError):  # another tenant's object is never read
        _header("minio://mock/tenants/long_chau/mcp/jira-files/x.csv")


def test_caps_and_malformed_items_fail_loud(object_store):
    item = {"text": "a,b\n", "filename": "t.csv"}
    with pytest.raises(OperationError, match="vượt giới hạn 2"):
        _header([item] * 3, {"max_files": 2})
    with pytest.raises(OperationError, match="max_files"):
        _header(item, {"max_files": 500})
    for bad in ([], [42], {"filename": "t.csv"}):
        with pytest.raises(OperationError):
            read_header(bad, {}, {"tenant_id": TENANT})
    with pytest.raises(OperationError, match="table, document hoặc header"):
        asyncio.run(execute({"content_kind": "rows"}, item,
                            OpContext(expr=ExprEngine(), extra={})))


def test_the_header_reader_calls_no_model():
    from services.runtime.ai.llm_data_class_guard import LLM_OPS

    assert LLM_OPS["read_ref"]({"content_kind": "header"}) is None


# ── the library definition ───────────────────────────────────────────────────


def _entry() -> dict:
    return next(e for e in load_pack("library-table")["skills"]
                if (e["skill_id"], e["version"]) == ("ref_table_header", "1.0.0"))


def test_ref_table_header_is_one_generic_fetch_definition():
    from services.runtime.skill_types import op_family

    e = _entry()
    spec = e["spec"]
    assert (e["status"], e["credential"], e["delegation_level"]) == ("published", "none", "L0")
    assert spec["skill_type"] == "fetch" and "owner" not in e
    assert [(op["kind"], op["params"]["content_kind"]) for op in spec["operations"]] == [
        ("read_ref", "header")]
    assert "read_ref" in op_family("fetch")
    assert spec["provenance"]["library_key"] == "fetch:đọc tên cột từ tệp tham chiếu"
    assert [o["name"] for o in spec["outputs"]] == ["header"]
    assert not {"ams", "export", "sr", "jira"} & set(e["skill_id"].split("_"))


def test_ref_table_header_passes_its_contract_case_and_the_case_is_a_gate():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import ContractTrialError, trial
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.skills.versioning import gate_signature

    e = _entry()
    assert trial(mock, e) == gate_signature(e["spec"])
    case = copy.deepcopy(case_for(e))
    case["expect"]["header"]["columns"].reverse()
    with pytest.raises(ContractTrialError):
        case_trial(e, case)


def test_ref_table_header_is_published_and_resolves_in_both_tenants(library_db, object_store):
    from services.runtime.workforce_seed.skill_library import resolve_step

    for tenant in ("fptshop", "long_chau"):
        with library_db._conn() as conn:
            step, ref, status = resolve_step(library_db, conn, {
                "id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": "ref_table_header", "version": "1.0.0"},
                "params": {"max_files": 3}, "inputs": {"files": "${attachments}"}}, tenant)
        assert status == "published" and ref["ref"] == "ref_table_header@1.0.0"
    op = step["config"]["skill_spec"]["operations"][0]
    assert op["params"] == {"content_kind": "header", "format": "auto", "max_files": 3}
    ref = f"{BASE}/mau-xuat.xlsx"
    put(object_store, ref, _xlsx([COLUMNS]))
    assert _header([{"ref": ref}], op["params"])["columns"] == COLUMNS
