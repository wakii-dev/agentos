"""Stored templates of workflow file inputs (spec ``hr-12-bhxh-decrease-resigned`` R-11 /
R-12, T-16) — ``report_delivery.template_store`` + its use by ``template_source``.

Synthetic workbooks only (built here with openpyxl; no real HR form, no personal data).
MinIO is replaced by an in-memory dict at the two object seams (``_put_object`` /
``resolve_artifact_bytes``); everything else — the table, the advisory lock, the version
numbering, the audit rows, the run → workflow lookup — runs on real PostgreSQL.
"""
from __future__ import annotations

import io
import json

import openpyxl
import pytest

from services.runtime.report_delivery import template_store as ts
from services.runtime.report_delivery.template_source import template_loader_from_context
from services.tests._de_support import OWNER, TENANT

WF = "wf_stored_tpl"
INPUT = "mau_bao_cao"
SHEET = "Giảm BHXH"
DEFINITION = {"name": "Mẫu cố định", "steps": [], "inputs": [
    {"name": "from_date", "type": "string", "required": True},
    {"name": INPUT, "label": "File mẫu", "type": "file", "required": True, "stored": True},
    {"name": "phu_luc", "type": "file", "required": False},
]}
MARKER_TEMPLATE = {"input": INPUT, "mode": "marker", "sheet": SHEET}


def workbook(title: str = "DANH SÁCH BÁO GIẢM", *, marker_row: int = 3,
             sheet: str = SHEET) -> bytes:
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = sheet
    ws["A1"] = title
    ws.cell(row=marker_row - 1, column=1, value="STT")
    ws.cell(row=marker_row - 1, column=2, value="Mã nhân viên")
    ws.cell(row=marker_row, column=1, value="{{stt}}")
    ws.cell(row=marker_row, column=2, value="{{ma_nv}}")
    book.create_sheet("Hướng dẫn")["A1"] = "không có dòng đánh dấu"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# ── pure: declaration, file checks, fingerprint ──────────────────────────────

def test_only_single_file_inputs_marked_stored_are_stored_inputs():
    assert [d["name"] for d in ts.stored_inputs(DEFINITION)] == [INPUT]
    assert ts.stored_inputs({"inputs": [{"name": "x", "type": "file[]", "stored": True}]}) == []
    assert ts.stored_inputs({"inputs": [{"name": "x", "type": "file", "stored": "yes"}]}) == []
    assert ts.stored_inputs(None) == []


@pytest.mark.parametrize("name", ["", "..", ".an.xlsx", "mau.xls", "mau.xlsm", "mau.csv",
                                  "a\\b.xlsx"])
def test_safe_filename_refuses_bad_names_and_non_xlsx(name):
    with pytest.raises(ts.StoredTemplateError):
        ts.safe_filename(name)


def test_safe_filename_keeps_only_the_base_name():
    assert ts.safe_filename("../../etc/mẫu D02.xlsx") == "mẫu D02.xlsx"


def test_validate_workbook_refuses_non_zip_and_macro_workbooks():
    with pytest.raises(ValueError, match="xlsx"):
        ts.validate_workbook(b"not a zip")
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/vbaProject.bin", b"\x00")
    with pytest.raises(ts.StoredTemplateError, match="macro"):
        ts.validate_workbook(buf.getvalue())


def test_fingerprint_is_the_header_block_above_the_marker_row_of_marker_sheets_only():
    fp = ts.header_fingerprint(workbook())
    assert list(fp) == [SHEET]  # "Hướng dẫn" has no marker row
    assert fp[SHEET] == {"marker_row": 3, "cells": {
        "A1": "DANH SÁCH BÁO GIẢM", "A2": "STT", "B2": "Mã nhân viên"}}
    assert ts.fingerprint_digest(fp) == ts.fingerprint_digest(ts.header_fingerprint(workbook()))


def test_same_header_passes_the_check():
    ts.check_header(ts.header_fingerprint(workbook()), workbook(), sheet=SHEET)


def test_changed_header_cell_stops_and_names_that_cell():
    fp = ts.header_fingerprint(workbook())
    with pytest.raises(ts.TemplateChanged) as exc:
        ts.check_header(fp, workbook("TIÊU ĐỀ KHÁC"), sheet=SHEET)
    assert "mẫu đã đổi, cần xác nhận lại" in str(exc.value)
    assert "ô A1" in str(exc.value) and SHEET in str(exc.value)


def test_moved_marker_row_stops():
    fp = ts.header_fingerprint(workbook())
    with pytest.raises(ts.TemplateChanged, match="dòng đánh dấu"):
        ts.check_header(fp, workbook(marker_row=4), sheet=SHEET)


def test_unknown_configured_sheet_checks_every_saved_marker_sheet():
    fp = ts.header_fingerprint(workbook())
    with pytest.raises(ts.TemplateChanged, match="ô A1"):
        ts.check_header(fp, workbook("KHÁC"), sheet="Giảm - BHXH")


def test_loader_without_a_database_store_keeps_todays_behaviour(monkeypatch):
    """A store without DB access (unit fakes) has no stored templates: the run-form key is
    read exactly as before (tenant check + object read), nothing else is queried."""
    reads: list[str] = []

    def fake_bytes(store, key, **_kw):
        reads.append(key)
        return workbook("ANY"), None

    monkeypatch.setattr("services.runtime.specs.artifact_data.resolve_artifact_bytes", fake_bytes)
    load = template_loader_from_context({
        "store": object(), "run_id": "r", "tenant_id": TENANT,
        "run_inputs": {INPUT: f"tenants/{TENANT}/uploads/up_1/mau.xlsx"}})
    assert load(MARKER_TEMPLATE)[:2] == b"PK"
    assert reads == [f"tenants/{TENANT}/uploads/up_1/mau.xlsx"]


# ── PostgreSQL: versions, run-time use, audit ────────────────────────────────

@pytest.fixture
def objects(monkeypatch) -> dict[str, bytes]:
    bucket: dict[str, bytes] = {}
    monkeypatch.setattr(ts, "_put_object", lambda key, content: bucket.__setitem__(key, content))

    def fake_bytes(store, key, **_kw):
        return bucket[key], None

    monkeypatch.setattr("services.runtime.specs.artifact_data.resolve_artifact_bytes", fake_bytes)
    return bucket


def seed_workflow(pg_store, wf_id: str = WF, owner: str = OWNER, tenant: str = TENANT) -> None:
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
               "created_by, definition_json, created_at, updated_at) "
               "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (wf_id, "Mẫu cố định", "hr", "draft", tenant, owner, owner,
             pg_store._json(DEFINITION), now, now))


def seed_run(pg_store, run_id: str = "run_tpl_1", wf_id: str = WF) -> str:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
               "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
            (run_id, TENANT, wf_id, "running", f"user:{OWNER}", pg_store._json({}),
             pg_store._now()))
    return run_id


def save(pg_store, content: bytes, name: str = "mau.xlsx") -> dict:
    return ts.save_version(pg_store, tenant_id=TENANT, workflow_id=WF, input_name=INPUT,
                           filename=name, content=content, actor=OWNER)


def audits(pg_store, event_type: str) -> list[dict]:
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT run_id, payload_json FROM audit_events WHERE event_type = %s "
               "ORDER BY id", (event_type,))
    return [{"run_id": r["run_id"], **(json.loads(r["payload_json"])
             if isinstance(r["payload_json"], str) else r["payload_json"])} for r in rows]


def test_migration_is_idempotent(pg_store):
    from services.runtime.migrations.workflow_stored_templates import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
        apply_postgres(conn)


def test_replacing_creates_a_new_version_and_keeps_the_old_one(pg_store, objects):
    seed_workflow(pg_store)
    first = save(pg_store, workbook())
    second = save(pg_store, workbook("BẢN 2"), "mau-v2.xlsx")
    assert (first["version"], second["version"]) == (1, 2)
    assert second["header_sheets"] == [SHEET] and "object_key" not in second
    rows = ts.history(pg_store, tenant_id=TENANT, workflow_id=WF, input_name=INPUT)
    assert [r["version"] for r in rows] == [2, 1]
    assert rows[0]["object_key"] == (
        f"tenants/{TENANT}/workflow-templates/{WF}/{INPUT}/v2/template.xlsx")
    assert set(objects) == {r["object_key"] for r in rows}
    saved = audits(pg_store, ts.AUDIT_SAVED)
    assert [a["version"] for a in saved] == [1, 2]
    assert all("cells" not in json.dumps(a) for a in saved)  # hashes only, never cell values


def test_invalid_upload_writes_nothing(pg_store, objects):
    seed_workflow(pg_store)
    with pytest.raises(ValueError):
        save(pg_store, b"not a workbook")
    assert objects == {}
    assert ts.latest(pg_store, tenant_id=TENANT, workflow_id=WF, input_name=INPUT) is None


def test_run_without_a_file_uses_the_newest_stored_version_and_audits_it(pg_store, objects):
    seed_workflow(pg_store)
    save(pg_store, workbook())
    save(pg_store, workbook("BẢN 2"))
    run_id = seed_run(pg_store)
    load = template_loader_from_context({"store": pg_store, "run_id": run_id,
                                         "tenant_id": TENANT, "run_inputs": {}})
    body = load(MARKER_TEMPLATE)
    assert ts.header_fingerprint(body)[SHEET]["cells"]["A1"] == "BẢN 2"
    used = audits(pg_store, ts.AUDIT_USED)
    assert used == [{"run_id": run_id, "workflow_id": WF, "input_name": INPUT, "version": 2,
                     "template_id": used[0]["template_id"], "source": "stored"}]


def test_run_upload_with_the_same_header_is_used_for_that_run_only(pg_store, objects):
    seed_workflow(pg_store)
    save(pg_store, workbook())
    run_id = seed_run(pg_store)
    key = f"tenants/{TENANT}/uploads/up_1/mau.xlsx"
    objects[key] = workbook()
    load = template_loader_from_context({"store": pg_store, "run_id": run_id,
                                         "tenant_id": TENANT, "run_inputs": {INPUT: key}})
    assert load(MARKER_TEMPLATE) == objects[key]
    assert audits(pg_store, ts.AUDIT_USED)[0]["source"] == "run_upload"
    assert ts.latest(pg_store, tenant_id=TENANT, workflow_id=WF,
                     input_name=INPUT)["version"] == 1  # the run upload is not saved


def test_changed_header_stops_the_run_naming_the_cell(pg_store, objects):
    seed_workflow(pg_store)
    save(pg_store, workbook())
    run_id = seed_run(pg_store)
    key = f"tenants/{TENANT}/uploads/up_2/mau.xlsx"
    objects[key] = workbook("TIÊU ĐỀ ĐÃ SỬA")
    load = template_loader_from_context({"store": pg_store, "run_id": run_id,
                                         "tenant_id": TENANT, "run_inputs": {INPUT: key}})
    with pytest.raises(ts.TemplateChanged, match="ô A1"):
        load(MARKER_TEMPLATE)
    assert audits(pg_store, ts.AUDIT_USED) == []


def test_tampered_stored_object_stops_the_run(pg_store, objects):
    seed_workflow(pg_store)
    saved = save(pg_store, workbook())
    run_id = seed_run(pg_store)
    row = ts.latest(pg_store, tenant_id=TENANT, workflow_id=WF, input_name=INPUT)
    objects[row["object_key"]] = workbook("ĐÃ BỊ THAY")
    load = template_loader_from_context({"store": pg_store, "run_id": run_id,
                                         "tenant_id": TENANT, "run_inputs": {}})
    with pytest.raises(ts.TemplateChanged, match=f"phiên bản {saved['version']}"):
        load(MARKER_TEMPLATE)


def test_no_stored_and_no_file_still_fails_loud(pg_store, objects):
    seed_workflow(pg_store)
    run_id = seed_run(pg_store)
    load = template_loader_from_context({"store": pg_store, "run_id": run_id,
                                         "tenant_id": TENANT, "run_inputs": {}})
    with pytest.raises(ValueError, match=INPUT):
        load(MARKER_TEMPLATE)


def test_another_tenants_run_never_sees_the_stored_template(pg_store, objects):
    seed_workflow(pg_store)
    save(pg_store, workbook())
    run_id = seed_run(pg_store)
    assert ts.for_run(pg_store, run_id=run_id, tenant_id="long_chau", input_name=INPUT) is None
