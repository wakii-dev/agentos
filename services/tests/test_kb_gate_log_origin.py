"""Spec kb-doc-faq-lifecycle v2 R-37 + R-52 — ``GET /kb/gate-log`` through the real route.

* R-37: the route reads ``gate_log_read`` with the caller's departments (Cấp 2 of ``hr``
  never sees a ``fin`` row; a row with no department is seen by both).
* R-52: sub-tabs "Huỷ" vs "Cổng chặn" — both are ``decision=rejected``; ``origin`` tells a
  person's cancel (stage / acting role recorded) from the automatic gate's own reject.
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.auth import current_principal

from ._kb_identity import claims, fake_idp, grant, principal  # noqa: F401 - autouse
from .test_kb_faq_approval import TENANT
from .test_kb_faq_quality_metrics import _sql
from .test_kb_read_scope import FIN, HR, world  # noqa: F401 - fixture


def _client(user: str, *roles: str) -> TestClient:
    from services.api import routes_kb_faq
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.add_exception_handler(AppException, app_exception_handler)
    app.include_router(routes_kb_faq.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


def _log(doc: int | None, decision: str, *, role: str = "", reason: str = "OK") -> int:
    return int(_sql(
        "INSERT INTO kb_gate_log (tenant_id, subject_kind, document_id, decision, "
        "  reason_code, actor, actor_role) VALUES (%s, 'faq', %s, %s, %s, 'x', %s) "
        "RETURNING id", (TENANT, doc, decision, reason, role))[0]["id"])


def _ids(resp) -> set[int]:
    assert resp.status_code == 200, resp.text
    return {int(e["id"]) for e in resp.json()["entries"]}


def test_route_scopes_the_journal_to_the_callers_departments(world):
    mine, theirs = _log(world["hr_doc"], "published"), _log(world["fin_doc"], "published")
    loose = _log(None, "published")
    seen = _ids(_client(HR, "kb.lead").get("/kb/gate-log?limit=500"))
    assert mine in seen and loose in seen and theirs not in seen
    assert {mine, theirs, loose} <= _ids(
        _client("admin.kb", "platform.admin").get("/kb/gate-log?limit=500"))
    entry = next(e for e in _client(FIN, "kb.lead").get("/kb/gate-log").json()["entries"]
                 if e["id"] == theirs)
    assert entry["department_slug"] == "fin"


def test_origin_splits_cancel_from_gate_block(world):
    blocked = _log(world["hr_doc"], "rejected", reason="SPAN_NOT_VERBATIM")
    cancelled = _log(world["hr_doc"], "rejected", role="kb.lead", reason="SAI_NOI_DUNG")
    hr = _client(HR, "kb.lead")
    gate = hr.get("/kb/gate-log?decision=rejected&origin=system&limit=500")
    assert blocked in _ids(gate) and cancelled not in _ids(gate)
    assert {e["origin"] for e in gate.json()["entries"]} == {"system"}
    human = hr.get("/kb/gate-log?decision=rejected&origin=human&limit=500")
    assert _ids(human) & {blocked, cancelled} == {cancelled}
    both = _ids(hr.get("/kb/gate-log?decision=rejected&limit=500"))
    assert {blocked, cancelled} <= both
    assert hr.get("/kb/gate-log?origin=robot").status_code == 422


# ── Bảng bị giữ: a table under a retired section is not work (retire contract) ───


def test_quarantine_leaves_out_tables_of_a_retired_section(world):
    from .test_kb_read_scope import _admin, _held

    live, retired = _held(world["hr_doc"], 0), _held(world["fin_doc"], 1)
    _sql("UPDATE kb_section SET status = 'archived' WHERE id = "
         "(SELECT section_id FROM kb_table WHERE id = %s)", (retired,))
    admin = _admin()
    seen = {r["id"] for r in admin.get("/kb/tables?status=quarantined&limit=200")
            .json()["items"]}
    assert live in seen and retired not in seen
    assert admin.get("/kb/worklist/counts").json()["counts"]["quarantine"] == len(seen)


# ── Daily job: the golden department never raises a threshold breach (OQ-16) ─────


def test_daily_quality_step_leaves_eval_out_like_the_dashboard(world, monkeypatch):
    from datetime import date

    from services.api._kb_db import kb_connection
    from services.runtime.activities import kb_lifecycle
    from services.runtime.knowledge import kb_notify

    from .test_kb_faq_quality_metrics import _document, faq
    from .test_kb_read_scope import T0

    golden = _document("QĐ-J-EVAL", "eval")
    for i in range(3):
        faq(golden, f"j-eval-{i}", decision="rejected", at=T0, cancel=(1, 1, "SAI_NOI_DUNG"))
    _sql("INSERT INTO kb_quality_threshold (tenant_id, department_slug, metric, period, "
         "max_ratio, min_count) VALUES (%s, NULL, 'M1', 'week', 0.1, 1)", (TENANT,))
    emitted: list = []
    monkeypatch.setattr(kb_notify, "emit", lambda *a, **k: emitted.append(k) or 1)
    with kb_connection() as conn:
        out = kb_lifecycle.quality_body(TENANT, weekly=True)(conn, date(2026, 10, 8))
    assert out["breaches"]["week"] == 0 and emitted == []
