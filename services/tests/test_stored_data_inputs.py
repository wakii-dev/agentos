"""Stored DATA inputs — ``"stored": true`` on a file read into a table (spec
``hr-12-bhxh-decrease-resigned`` R-20, T-18).

One rule decides which version a run uses (``template_store.choose_for_run``), shared by
report templates and the upload bridge (``specs.upload_data``): the run sent a file ⇒ that
file; no file and a saved version ⇒ the newest saved version; nothing saved ⇒ exactly the
path before stored inputs. Every use is audited (``workflow_template.used``).

The first block is DB-free (the run → workflow → definition lookups are stubbed at the
``template_store`` seams); the second runs on real PostgreSQL (``pg_store``) with MinIO
replaced by an in-memory dict, like ``test_template_store.py``. Synthetic workbook only.
"""
from __future__ import annotations

import io
import json
import shutil
import uuid

import openpyxl
import pytest

from services.api.config import UPLOAD_DIR
from services.runtime.operations.base import OperationError
from services.runtime.report_delivery import template_store as ts
from services.runtime.specs.upload_data import materialize_upload_inputs
from services.tests._de_support import OWNER, TENANT

WF = "wf_stored_data"
INPUT = "bang_quy_doi"
STEP = "s02_doc_bang"
SHEET = "Bảng kho (giả)"
DEFINITION = {"name": "Bảng quy đổi lưu một lần", "inputs": [
    {"name": INPUT, "label": "File bảng quy đổi", "type": "file", "required": True,
     "stored": True},
    {"name": "phu_luc", "type": "file", "required": False},
], "steps": [
    {"id": STEP, "type": "ai_generated", "inputs": {"file": f"${{{INPUT}?}}"}},
    {"id": "s03_phu_luc", "type": "ai_generated", "inputs": {"file": "${phu_luc?}"}},
    {"id": "s04_dong", "type": "ai_generated", "inputs": {"file": f"${{{STEP}.rows}}"}},
]}
SPEC = {
    "skill_id": "uploaded_table_intake", "name": "Nhận", "skill_type": "form_upload",
    "mission": "m", "version": 1,
    "inputs": [{"name": "file", "type": "table", "source": "upload", "required": True}],
    "outputs": [{"name": "rows", "type": "table"}],
    "operations": [{"id": "ingest", "kind": "merge", "input_ref": "file",
                    "params": {"mode": "concat", "sheet": SHEET, "text_columns": ["Mã kho"]}}],
}


def workbook(code: int = 10001) -> bytes:
    book = openpyxl.Workbook()
    book.active.title = "Ghi chú"
    sheet = book.create_sheet(SHEET)
    sheet.append(["Mã kho", "Mã QH"])
    sheet.append([code, "QH-01"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


ROW = {"template_id": "wst_0000000000000001", "tenant_id": TENANT, "workflow_id": WF,
       "input_name": INPUT, "version": 3, "filename": "quy-doi.xlsx",
       "object_key": f"tenants/{TENANT}/workflow-templates/{WF}/{INPUT}/v3/template.xlsx",
       "content_sha256": "x", "header_fingerprint": {}}


class FakeStore:
    """A store with a database seam (``_conn``) and an audit sink — the lookups themselves
    are stubbed on ``template_store``."""

    def __init__(self):
        self.audits: list[dict] = []

    def _conn(self):  # pragma: no cover - never entered (lookups are stubbed)
        raise AssertionError("no SQL in the DB-free tests")

    def audit(self, **kwargs):
        self.audits.append(kwargs)


@pytest.fixture()
def stubbed(monkeypatch):
    """Run → workflow → definition, and the saved object, without a database."""
    state = {"saved": ROW, "bytes": workbook()}
    monkeypatch.setattr(ts, "_run_workflow_id", lambda store, run_id, tenant_id: WF)
    monkeypatch.setattr(
        "services.runtime.workflow_versions.runtime_load.definition_for_activity",
        lambda store, wf, run_id=None: (DEFINITION, "live"))
    monkeypatch.setattr(ts, "latest", lambda store, **kw: (
        state["saved"] if kw["input_name"] == INPUT else None))
    monkeypatch.setattr(ts, "read_stored", lambda store, row: state["bytes"])
    return state


@pytest.fixture()
def upload_dir():
    folder = UPLOAD_DIR / f"pytest_stored_{uuid.uuid4().hex[:8]}"
    folder.mkdir(parents=True, exist_ok=True)
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def materialize(store, inputs: dict, step_id: str = STEP) -> dict:
    return materialize_upload_inputs(SPEC, inputs, store=store, run_id="run_1",
                                     step_id=step_id, tenant_id=TENANT)


# ── the shared rule (pure) ───────────────────────────────────────────────────────

def test_choose_for_run_is_one_rule_for_both_paths(monkeypatch):
    monkeypatch.setattr(ts, "for_run", lambda store, **kw: ROW)
    assert ts.choose_for_run(None, run_id="r", tenant_id=TENANT, input_name=INPUT,
                             client_supplied=False, definition=DEFINITION) == (
        ROW, ts.SOURCE_STORED)
    assert ts.choose_for_run(None, run_id="r", tenant_id=TENANT, input_name=INPUT,
                             client_supplied=True, definition=DEFINITION) == (
        ROW, ts.SOURCE_RUN_UPLOAD)
    monkeypatch.setattr(ts, "for_run", lambda store, **kw: None)
    assert ts.choose_for_run(None, run_id="r", tenant_id=TENANT, input_name=INPUT,
                             client_supplied=False, definition=DEFINITION) == (None, None)


def _without_stored(definition: dict) -> dict:
    """A later version of ``definition`` whose INPUT no longer carries ``"stored": true``."""
    return {**definition, "inputs": [
        {k: v for k, v in d.items() if k != "stored"} if d["name"] == INPUT else d
        for d in definition["inputs"]]}


@pytest.mark.parametrize("definition", [
    _without_stored(DEFINITION),  # same input name, no longer stored (GitLab #1629)
    {**DEFINITION, "inputs": [d for d in DEFINITION["inputs"] if d["name"] != INPUT]},
    None,  # the run's definition could not be resolved ⇒ fail closed
], ids=["stored-dropped", "input-dropped", "no-definition"])
def test_a_saved_version_counts_only_while_the_run_definition_declares_it_stored(
        monkeypatch, definition):
    looked_up = []
    monkeypatch.setattr(ts, "for_run", lambda store, **kw: looked_up.append(kw) or ROW)
    for client_supplied in (False, True):
        assert ts.choose_for_run(None, run_id="r", tenant_id=TENANT, input_name=INPUT,
                                 client_supplied=client_supplied,
                                 definition=definition) == (None, None)
    assert looked_up == []  # the name match alone never reaches the saved row


def test_the_report_template_loader_uses_the_shared_rule(monkeypatch):
    from services.runtime.report_delivery.template_source import template_loader_from_context

    calls = []

    def choose(store, **kw):
        calls.append(kw)
        return None, None

    monkeypatch.setattr(ts, "choose_for_run", choose)
    load = template_loader_from_context({"template_files": {}, "run_inputs": {"x": b"PK"}})
    assert load({"input": "x"}) == b"PK"  # bytes in run_inputs: no lookup at all
    with pytest.raises(ValueError):
        template_loader_from_context({"run_id": "r", "tenant_id": TENANT})({"input": "y"})
    assert calls == [{"run_id": "r", "tenant_id": TENANT, "input_name": "y",
                      "client_supplied": False, "definition": None}]


def test_bound_workflow_input_is_a_whole_input_ref_of_that_step_only():
    assert ts.bound_workflow_input(DEFINITION, STEP, "file") == INPUT
    assert ts.bound_workflow_input(DEFINITION, "s03_phu_luc", "file") == "phu_luc"
    assert ts.bound_workflow_input(DEFINITION, "s04_dong", "file") is None  # a step output
    assert ts.bound_workflow_input(DEFINITION, "khong_co", "file") is None
    assert ts.bound_workflow_input({"steps": [{"id": "a", "inputs": {"file": "x ${y}"}}]},
                                   "a", "file") is None
    assert ts.bound_workflow_input(None, STEP, "file") is None


def test_only_an_input_declared_stored_is_looked_up(stubbed):
    store = FakeStore()
    assert ts.stored_input_of_step(store, run_id="r", tenant_id=TENANT, step_id=STEP,
                                   skill_input="file") == INPUT
    assert ts.stored_input_of_step(store, run_id="r", tenant_id=TENANT,
                                   step_id="s03_phu_luc", skill_input="file") is None


# ── the upload bridge (DB-free) ──────────────────────────────────────────────────

def test_run_without_a_file_reads_the_newest_stored_version_and_audits_it(stubbed):
    store = FakeStore()
    out = materialize(store, {})  # the run form sent nothing for the input
    assert out["file"]["Mã kho"].tolist() == ["10001"]  # chosen sheet, code read as text
    assert out["file"]["Mã QH"].tolist() == ["QH-01"]
    (used,) = store.audits
    assert used["event_type"] == ts.AUDIT_USED and used["run_id"] == "run_1"
    assert used["payload"] == {"workflow_id": WF, "input_name": INPUT, "role": "stored",
                               "version": 3, "template_id": ROW["template_id"],
                               "source": "stored"}
    assert materialize(FakeStore(), {"file": None})["file"]["Mã kho"].tolist() == ["10001"]


def test_run_with_its_own_file_uses_that_file_and_audits_the_override(stubbed, upload_dir):
    path = upload_dir / "lan-nay.xlsx"
    path.write_bytes(workbook(code=20002))
    store = FakeStore()
    out = materialize(store, {"file": str(path)})
    assert out["file"]["Mã kho"].tolist() == ["20002"]
    assert [a["payload"]["source"] for a in store.audits] == ["run_upload"]


def test_nothing_saved_behaves_exactly_as_before(stubbed):
    stubbed["saved"] = None
    store = FakeStore()
    assert materialize(store, {}) == {}  # absent: left for the op to fail closed, as today
    with pytest.raises(OperationError, match="no readable file"):
        materialize(store, {"file": None})
    assert store.audits == []


def test_an_input_not_declared_stored_is_never_replaced(stubbed):
    store = FakeStore()
    assert materialize(store, {}, step_id="s03_phu_luc") == {}
    assert store.audits == []


def test_a_later_version_that_dropped_stored_never_reads_the_old_saved_file(stubbed,
                                                                            monkeypatch):
    """GitLab #1629: the run executes a definition where INPUT is no longer stored, yet a
    version saved under that name still exists ⇒ the run behaves as without a saved file."""
    monkeypatch.setattr(
        "services.runtime.workflow_versions.runtime_load.definition_for_activity",
        lambda store, wf, run_id=None: (_without_stored(DEFINITION), "pinned"))
    store = FakeStore()
    assert materialize(store, {}) == {}  # absent: left for the op to fail closed, as today
    with pytest.raises(OperationError, match="no readable file"):
        materialize(store, {"file": None})
    assert store.audits == []


# ── a sample file is never run data (spec run-input-sample-file R-3) ─────────────

def _as_sample(definition: dict) -> dict:
    """``definition`` whose INPUT is a per-run upload offering a sample file."""
    return {**definition, "inputs": [
        {**{k: v for k, v in d.items() if k != "stored"}, "sample": True}
        if d["name"] == INPUT else d for d in definition["inputs"]]}


def test_the_run_side_lookup_reads_the_stored_role_only(monkeypatch):
    looked_up = []
    monkeypatch.setattr(ts, "_run_workflow_id", lambda store, run_id, tenant_id: WF)
    monkeypatch.setattr(ts, "latest", lambda store, **kw: looked_up.append(kw) or ROW)
    assert ts.for_run(FakeStore(), run_id="r", tenant_id=TENANT, input_name=INPUT) is ROW
    assert [kw["role"] for kw in looked_up] == ["stored"]


def test_a_sample_input_with_a_saved_sample_still_misses_its_file(stubbed, monkeypatch):
    """A sample saved under INPUT (the stub answers any lookup) never fills a run that sent
    no file: the input is not stored ⇒ no lookup ⇒ the op fails closed as today."""
    monkeypatch.setattr(
        "services.runtime.workflow_versions.runtime_load.definition_for_activity",
        lambda store, wf, run_id=None: (_as_sample(DEFINITION), "live"))
    store = FakeStore()
    assert ts.choose_for_run(store, run_id="r", tenant_id=TENANT, input_name=INPUT,
                             client_supplied=False, definition=_as_sample(DEFINITION)) == (
        None, None)
    assert materialize(store, {}) == {}
    with pytest.raises(OperationError, match="no readable file"):
        materialize(store, {"file": None})
    assert store.audits == []


def test_without_a_database_or_tenant_nothing_is_looked_up(monkeypatch):
    def boom(*a, **kw):
        raise AssertionError("looked up")

    monkeypatch.setattr(ts, "run_definition", boom)
    monkeypatch.setattr(ts, "stored_input_bound", boom)
    assert materialize_upload_inputs(SPEC, {}, store=object(), run_id="r", step_id=STEP,
                                     tenant_id=TENANT) == {}
    assert materialize_upload_inputs(SPEC, {}, store=FakeStore(), run_id="r",
                                     step_id=STEP) == {}


def test_a_stored_version_missing_the_sheet_stops_naming_the_version(stubbed):
    book = openpyxl.Workbook()
    book.active.title = "Khác"
    buffer = io.BytesIO()
    book.save(buffer)
    stubbed["bytes"] = buffer.getvalue()
    with pytest.raises(OperationError, match="phiên bản 3"):
        materialize(FakeStore(), {})


# ── real PostgreSQL (EKS lane) ───────────────────────────────────────────────────

@pytest.fixture
def objects(monkeypatch) -> dict[str, bytes]:
    bucket: dict[str, bytes] = {}
    monkeypatch.setattr(ts, "_put_object", lambda key, content: bucket.__setitem__(key, content))

    def fake_bytes(store, key, **_kw):
        return bucket[key], "application/octet-stream"

    monkeypatch.setattr("services.runtime.specs.artifact_data.resolve_artifact_bytes", fake_bytes)
    return bucket


def seed(pg_store, definition: dict = DEFINITION) -> str:
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
               "created_by, definition_json, created_at, updated_at) "
               "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (WF, "Bảng quy đổi", "hr", "draft", TENANT, OWNER, OWNER,
             pg_store._json(definition), now, now))
        pg_store._exec(
            c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
               "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
            ("run_1", TENANT, WF, "running", f"user:{OWNER}", pg_store._json({}), now))
    return "run_1"


def used_events(pg_store) -> list[dict]:
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT run_id, payload_json FROM audit_events WHERE event_type = %s "
               "ORDER BY id", (ts.AUDIT_USED,))
    return [json.loads(r["payload_json"]) if isinstance(r["payload_json"], str)
            else r["payload_json"] for r in rows]


def test_pg_saved_data_file_is_read_by_a_run_without_a_file(pg_store, objects):
    seed(pg_store)
    ts.save_version(pg_store, tenant_id=TENANT, workflow_id=WF, input_name=INPUT,
                    filename="quy-doi.xlsx", content=workbook(10001), actor=OWNER)
    ts.save_version(pg_store, tenant_id=TENANT, workflow_id=WF, input_name=INPUT,
                    filename="quy-doi-2.xlsx", content=workbook(10002), actor=OWNER)
    out = materialize(pg_store, {})
    assert out["file"]["Mã kho"].tolist() == ["10002"]  # the newest version
    assert [(e["version"], e["source"]) for e in used_events(pg_store)] == [(2, "stored")]


def test_pg_no_saved_version_keeps_todays_path(pg_store):
    seed(pg_store)
    assert materialize(pg_store, {}) == {}
    assert used_events(pg_store) == []


def test_pg_another_tenants_run_never_reads_the_saved_file(pg_store, objects):
    seed(pg_store)
    ts.save_version(pg_store, tenant_id=TENANT, workflow_id=WF, input_name=INPUT,
                    filename="quy-doi.xlsx", content=workbook(), actor=OWNER)
    out = materialize_upload_inputs(SPEC, {}, store=pg_store, run_id="run_1", step_id=STEP,
                                    tenant_id="long_chau")
    assert out == {} and used_events(pg_store) == []
