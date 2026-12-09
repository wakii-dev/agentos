"""Spec ams-w7-mail-send T-2 / R-5 — content a step holds → an object-store ref (``write_ref``).

The generic reverse of ``read_ref``: text or base64 per row → ``minio://<platform bucket>/
tenants/<tenant>/refs/<run>/<sha256[:16]>/<name>``. Every guard fails loud; a trial never
touches the store. Synthetic, PII-free data only.
"""
from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import io
import logging
import zipfile

import pandas as pd
import pytest

from services.runtime.operation_errors import OperationError
from services.runtime.operations import known_kinds
from services.runtime.operations.base import OpContext
from services.runtime.operations.read_ref import read_header
from services.runtime.operations.write_ref import execute, write_refs
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import load_pack
from services.tests.test_s2b_support import BUCKET, library_db, object_store  # noqa: F401

TENANT = "fptshop"
SECRET = "NOI-DUNG-MOCK-0001"  # content: must never appear in a log


def _run(data, params=None, **extra):
    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": TENANT, "run_id": "run-1", **extra})
    return asyncio.run(execute(params or {}, data, ctx))


def _refused(data, params=None, **extra) -> str:
    with pytest.raises(OperationError) as exc:
        _run(data, params, **extra)
    return str(exc.value)


def test_registered_in_fetch_family():
    from services.runtime.skill_types import op_family

    assert "write_ref" in set(known_kinds()) and "write_ref" in op_family("fetch")


def test_text_and_base64_rows_are_stored_under_the_tenant(object_store, caplog):
    caplog.set_level(logging.DEBUG)
    csv = b"ma,ten\nMOCK-01,mau\n"
    out = _run(pd.DataFrame([
        {"filename": "thu.txt", "text": f"Kính gửi {SECRET}", "mime_type": "text/plain"},
        {"filename": "mau.csv", "base64": base64.b64encode(csv).decode(), "mime_type": None}]))
    assert list(out.columns) == ["name", "ref", "size_bytes", "content_type"]
    rows = out.to_dict("records")
    body = f"Kính gửi {SECRET}".encode()
    key = f"tenants/{TENANT}/refs/run-1/{hashlib.sha256(body).hexdigest()[:16]}/thu.txt"
    assert rows[0] == {"name": "thu.txt", "ref": f"minio://{BUCKET}/{key}",
                       "size_bytes": len(body), "content_type": "text/plain"}
    assert object_store[f"{BUCKET}/{key}"] == body
    assert rows[1]["content_type"] == "text/csv"  # guessed from the name
    # the ref is what read_ref reads back (round trip through the ONE door)
    assert read_header([rows[1]["ref"]], {}, {"tenant_id": TENANT})["columns"] == ["ma", "ten"]
    assert SECRET not in caplog.text and "tenants/" not in caplog.text


def test_name_is_sanitized_to_a_basename(object_store):
    out = _run([{"filename": "../../x/bao cao.txt", "text": "a"}])
    assert out["name"][0] == "bao-cao.txt" and "/x/" not in out["ref"][0]


@pytest.mark.parametrize("row,needle", [
    ({"filename": "", "text": "a"}, "thiếu tên tệp"),
    ({"filename": ".env", "text": "a"}, "không hợp lệ"),
    ({"filename": "a.txt"}, "không có nội dung"),
    ({"filename": "a.txt", "base64": "!!!"}, "base64"),
    ({"filename": "a.exe", "text": "a", "mime_type": "application/x-msdownload"}, "không được phép"),
    ({"filename": "a.xlsx", "base64": base64.b64encode(b"not a zip").decode()}, "nén"),
])
def test_bad_rows_fail_loud(object_store, row, needle):
    assert needle in _refused([row])
    assert not object_store


def test_html_body_is_writable_but_not_ingestable(object_store):
    """A rendered mail body may be stored as HTML (spec ams-w7-mail-send R-5); the hub's
    ingest list for outside systems stays without HTML."""
    from services.runtime.tools.mcp_file_ingest import ALLOWED_CONTENT_TYPES

    out = _run([{"filename": "body.html", "text": "<p>Kính gửi</p>"}])
    assert out["content_type"][0] == "text/html" and out["ref"][0].endswith("/body.html")
    assert "text/html" not in ALLOWED_CONTENT_TYPES


def test_size_cap_and_zip_bomb(object_store):
    from services.runtime.tools.mcp_file_ingest import INGEST_MAX_BYTES

    assert "giới hạn" in _refused([{"filename": "a.txt", "text": "x" * (INGEST_MAX_BYTES + 1)}])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/a.xml", "0" * (60 * 1024 * 1024))
    assert "zip bomb" in _refused([{"filename": "a.xlsx",
                                    "base64": base64.b64encode(buf.getvalue()).decode()}])


def test_no_tenant_and_store_failure_fail_loud(object_store, monkeypatch):
    with pytest.raises(OperationError, match="thiếu tenant"):
        write_refs([{"filename": "a.txt", "text": "a"}], {}, {"run_id": "r"})
    from services.infra import s3_client

    class Broken:
        def put_object(self, **_):
            raise RuntimeError("down")

    monkeypatch.setattr(s3_client, "get_s3_client", lambda: Broken())
    assert "không lưu được" in _refused([{"filename": "a.txt", "text": "a"}])


def test_max_files_cap(object_store):
    assert "vượt giới hạn" in _refused([{"filename": "a.txt", "text": "a"}] * 3, {"max_files": 2})


def test_audit_row_without_content(object_store):
    calls = []

    class Store:
        def audit(self, **kw):
            calls.append(kw)

    _run([{"filename": "a.txt", "text": SECRET}], store=Store())
    assert calls[0]["event_type"] == "object.ref.written" and SECRET not in repr(calls)


def test_trial_never_touches_the_store(monkeypatch):
    from services.infra import s3_client

    monkeypatch.setattr(s3_client, "get_s3_client", lambda: pytest.fail("store opened"))
    out = write_refs([{"filename": "a.txt", "text": "a"}], {}, {"trial": True, "run_id": "trial"})
    digest = hashlib.sha256(b"a").hexdigest()[:16]
    assert out["ref"][0] == f"minio://trial/tenants/trial/refs/trial/{digest}/a.txt"


# ── the library definition ───────────────────────────────────────────────────

def _entry() -> dict:
    return next(e for e in load_pack("library-table")["skills"]
                if (e["skill_id"], e["version"]) == ("write_ref", "1.0.0"))


def test_write_ref_is_one_generic_fetch_definition():
    e = _entry()
    assert (e["status"], e["credential"], e["delegation_level"]) == ("published", "none", "L0")
    assert [op["kind"] for op in e["spec"]["operations"]] == ["write_ref"]
    assert [o["name"] for o in e["spec"]["outputs"]] == ["refs"]


def test_write_ref_passes_its_contract_case_and_the_case_is_a_gate():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import ContractTrialError, trial
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.skills.versioning import gate_signature

    e = _entry()
    assert trial(mock, e) == gate_signature(e["spec"])
    case = copy.deepcopy(case_for(e))
    case["expect"]["refs"][0]["ref"] = "minio://trial/x"
    with pytest.raises(ContractTrialError):
        case_trial(e, case)


def test_write_ref_resolves_in_both_tenants(library_db):
    from services.runtime.workforce_seed.skill_library import resolve_step

    for tenant in ("fptshop", "long_chau"):
        with library_db._conn() as conn:
            _, ref, status = resolve_step(library_db, conn, {
                "id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": "write_ref", "version": "1.0.0"},
                "params": {}, "inputs": {"files": "${rows}"}}, tenant)
        assert status == "published" and ref["ref"] == "write_ref@1.0.0"
