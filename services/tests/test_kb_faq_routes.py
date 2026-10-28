"""T-21 (spec kb-policy-chatbot R-28): /kb/faq API + gate journal + conflicts.

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so routes and assertions share one real DB.

Covered: deny-by-default on every route, the manual-edit contract (source link
mandatory, numbers/dates must exist in the source section ⇒ 422 in Vietnamese,
``origin`` flips to ``manual``, revision history appended), retract/restore/
acknowledge, and the read surfaces the oversight screen depends on (gate log,
conflicts, facts).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.tests._kb_faq_support import HR_EDITOR, no_chain
from services.tests.test_kb_faq_approval import DEPT, _as, _file_under_hr
from services.runtime.ai import kb_citation_compact as compact
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import faq_gen, faq_publish, faq_store
from services.runtime.knowledge.ingest import KnowledgeIngestor

#: finance.lead → authoring group ⇒ kb.admin AND kb.faq.edit.
EDITOR = "finance.lead"
#: finance.approver → kb.read only ⇒ 403 on both kb.admin and kb.faq.edit.
READER = "finance.approver"
TENANT = "fptshop"
#: Spec kb-doc-faq-lifecycle BR-04 / R-3: a released (Đã duyệt) FAQ is edited, removed,
#: restored and acknowledged by the FINAL stage (``kb.lead``) only — ``finance.lead``
#: holds no chain level, so these writes run as a level-2 holder.
LEAD_USER = "t.lead"

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.

Điều 6. Thủ tục đăng ký
Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.
"""


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _lead(role: str = "kb.lead") -> TestClient:
    """The final-stage holder (``kb.lead``; or ``role``) of ``hr`` on the real FAQ router."""
    from fastapi import FastAPI

    from services.api import routes_kb_faq
    from services.api.auth import Principal, current_principal

    app_ = FastAPI()
    app_.include_router(routes_kb_faq.router)
    principal = Principal(username=LEAD_USER, email="t@local", name="T", roles=[role],
                          groups=[role], tenant_id=TENANT, departments=[DEPT])
    app_.dependency_overrides[current_principal] = lambda: principal
    return TestClient(app_, raise_server_exceptions=False)


def _rv(faq_id: int) -> int:
    """D-12: the version the screen showed — required on every FAQ write."""
    with kb_connection() as conn:
        from services.runtime.knowledge import department_access

        return int(department_access.load_faq(conn, TENANT, faq_id)["row_version"])


def _soft_retract(faq_id: int) -> None:
    """A PRE-lifecycle retraction (the internal door, no removal code) — the only kind
    ``restore`` re-admits; a Gỡ through the HTTP door is final (R-2)."""
    from services.api import _kb_faq_db

    with kb_connection() as conn:
        _kb_faq_db.retract(conn, TENANT, faq_id, actor="system", reason="sai ngữ cảnh")
        conn.commit()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _faq_containing(faq_ids: list[int], needle: str) -> int:
    """The published FAQ whose answer carries ``needle``.

    The manual-edit guard verifies claims against THAT row's own source section, so a
    test about "12 ngày" must edit the FAQ derived from the section containing it —
    not whichever row happens to be first.
    """
    with kb_connection() as conn:
        for faq_id in faq_ids:
            row = faq_store.get_faq(conn, TENANT, faq_id)
            if row and needle in (row.get("answer") or ""):
                return faq_id
    raise AssertionError(f"no seeded FAQ contains {needle!r}")


def _seed_scope(label="FPTShop", business_unit=None) -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (TENANT, business_unit, label))
            return int(cur.fetchone()["id"])


def _seed_derived() -> tuple[int, int, list[int]]:
    """Ingest a document and run the real mock-proposer → gate chain.

    Returns ``(scope_id, document_id, published_faq_ids)``.
    """
    from services.runtime.knowledge.faq_gate import load_document, load_sections
    from services.runtime.knowledge.structure import split_sections

    scope = _seed_scope()
    with kb_connection() as conn:
        result = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown=LEAVE_DOC, title="Nghỉ phép",
            doc_code="QĐ-2026-015", scope_ids=[scope], audience=[{"kind": "all"}])
        doc_id = int(result["document_id"])
        _file_under_hr(conn, doc_id)
        doc = load_document(conn, TENANT, doc_id)
        eligible = load_sections(conn, TENANT, doc_id, doc["content"])
        sections = [s for s in split_sections(doc["content"]) if int(s.ord) in eligible]
        proposals = faq_gen.propose_for_sections(sections, tenant_id=TENANT, mock=True)
        report = faq_publish.publish_derived(conn, TENANT, doc_id, proposals,
                                             actor="test")
        conn.commit()
    assert report.published_faq_ids, "the gate must admit at least one FAQ"
    with kb_connection() as conn:
        _release(conn, report.published_faq_ids)
    return scope, doc_id, list(report.published_faq_ids)


def _release(conn, faq_ids) -> None:
    """R-19: the gate now ADMITS into the approval chain; walk it to ``published``.

    Each step is taken by the role its ``kb_approval_stage`` row names and the loop
    length comes from the chain, so a 2-level chain works unchanged (the chain is data).
    The chain itself is covered by ``test_kb_faq_approval.py``.
    """
    from services.runtime.knowledge import faq_approval

    chain = faq_approval.load_chain(conn, TENANT)
    for faq_id in list(faq_ids or ()):
        for _ in range(len(chain) + 1):
            row = faq_store.get_faq(conn, TENANT, faq_id)
            stage = faq_approval.pending_stage(chain, row)
            if stage is None:
                break
            if stage.granularity == faq_approval.GRANULARITY_PER_DOCUMENT:
                faq_approval.approve_document(
                    conn, TENANT, int(row["source_document_id"]), actor="test",
                    roles=_as(stage.role), stage_key=stage.stage_key)
            else:
                faq_approval.approve(conn, TENANT, faq_id, actor="test",
                                     roles=_as(stage.role))
    conn.commit()

# ── auth: deny by default ───────────────────────────────────────────────────


@pytest.mark.parametrize("method,path", [
    ("get", "/kb/faq"), ("get", "/kb/faq/1"), ("get", "/kb/faq/1/revisions"),
    ("get", "/kb/facts"), ("get", "/kb/gate-log"), ("get", "/kb/conflicts"),
    ("post", "/kb/faq"), ("patch", "/kb/faq/1"), ("post", "/kb/faq/1/retract"),
    ("post", "/kb/faq/1/restore"), ("post", "/kb/faq/1/acknowledge"),
    ("post", "/kb/conflicts/1/resolve"),
])
def test_routes_require_a_token(client, method, path):
    assert getattr(client, method)(path).status_code == 401


@pytest.mark.parametrize("path", ["/kb/faq", "/kb/gate-log", "/kb/conflicts",
                                  "/kb/facts", "/kb/faq/1/revisions"])
def test_reader_cannot_read_the_admin_surface(client, path):
    """kb.read (asking the chatbot) does NOT imply seeing rejected/retracted content."""
    assert client.get(path, headers=_hdr(READER)).status_code == 403


@pytest.mark.parametrize("method,path", [
    ("post", "/kb/faq"), ("patch", "/kb/faq/1"), ("post", "/kb/faq/1/retract"),
    ("post", "/kb/faq/1/restore"), ("post", "/kb/faq/1/acknowledge"),
])
def test_reader_cannot_mutate_faq(client, method, path):
    res = getattr(client, method)(path, headers=_hdr(READER), json={})
    assert res.status_code == 403, res.text


# ── reads ───────────────────────────────────────────────────────────────────


def test_list_exposes_generated_rows_and_the_retract_policy(client):
    _scope, doc_id, faq_ids = _seed_derived()
    res = client.get("/kb/faq", headers=_hdr(EDITOR))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["retract_threshold"] == 3 and body["retract_window_days"] == 30
    rows = {r["id"]: r for r in body["faq"]}
    assert set(faq_ids) <= set(rows)
    row = rows[faq_ids[0]]
    assert row["origin"] == "generated" and row["status"] == "published"
    assert row["published_by"].startswith("gate:")
    assert row["source_document_id"] == doc_id
    assert row["has_embedding"] is True
    assert row["needs_review"] is False


def test_detail_returns_source_text_and_history(client):
    _scope, _doc, faq_ids = _seed_derived()
    res = client.get(f"/kb/faq/{_faq_containing(faq_ids, '12 ngày')}",
                     headers=_hdr(EDITOR))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source_section_text"], "the editor must see the source to check figures"
    assert body["answer"] in body["source_section_text"]
    assert body["retract_threshold"] == 3
    assert isinstance(body["revisions"], list)


def test_detail_404_for_unknown_id(client):
    assert client.get("/kb/faq/999999", headers=_hdr(EDITOR)).status_code == 404


# ── R-5 on the ADMIN read path (handoff 2-D §7.1 / 3-B §1, TD-0407) ──────────

#: A spreadsheet-derived ladder whose LEAF is only a cell address — the shape that
#: used to put "dòng 154" in the FAQ source column after the chat path was cleaned.
COORD_PATH = "Bảng phụ cấp › Bảng phụ cấp · dòng 154"


def _force_section_path(faq_id: int, path: str) -> None:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_faq SET section_path=%s WHERE id=%s AND tenant_id=%s",
                        (path, faq_id, TENANT))
        conn.commit()


def test_the_faq_list_labels_the_section_without_its_cell_coordinate(client):
    """Every admin FAQ row carries the coordinate-free label, next to the raw path.

    Red when ``faq_store.list_faq`` stops going through
    ``kb_citation_compact.with_section_label``: the label disappears, and the only
    thing the screen can show is the ladder with "dòng 154" in it.
    """
    _scope, _doc, faq_ids = _seed_derived()
    _force_section_path(faq_ids[0], COORD_PATH)

    rows = client.get("/kb/faq", headers=_hdr(EDITOR)).json()["faq"]
    row = next(r for r in rows if r["id"] == faq_ids[0])
    assert row["section_path"] == COORD_PATH, "the raw ladder stays available"
    assert row["section_label"] == "Bảng phụ cấp"
    assert "dòng" not in row["section_label"]
    # One rule, not a second implementation: identical to the chat citation chip.
    assert row["section_label"] == compact.section_label(COORD_PATH)


def test_faq_detail_labels_both_the_row_and_the_resolved_source_path(client):
    """``source_section_*`` is the RESOLVED path, so it needs its own clean twin."""
    _scope, _doc, faq_ids = _seed_derived()
    faq_id = faq_ids[0]
    _force_section_path(faq_id, COORD_PATH)

    body = client.get(f"/kb/faq/{faq_id}", headers=_hdr(EDITOR)).json()
    assert body["section_label"] == "Bảng phụ cấp"
    assert body["source_section_label"] == compact.section_label(
        str(body["source_section_path"]))
    assert "dòng 154" not in body["source_section_label"]


def test_the_approval_queue_rows_carry_the_same_label(client):
    """The queue reads through ``list_faq`` — one label source for three screens.

    If the queue ever grows its own query (the thing ``pending_for_stage``'s comment
    forbids), this is what notices: the rows would arrive without the label.
    """
    from services.runtime.knowledge import faq_approval, faq_store

    _scope, _doc, faq_ids = _seed_derived()
    _force_section_path(faq_ids[0], COORD_PATH)
    with kb_connection() as conn:
        # Put the row back in front of the FIRST stage, i.e. into the queue.
        chain = faq_approval.load_chain(conn, TENANT)
        # NOT a skip: R-19's three stages are seeded SHARED (``tenant_id IS NULL``) by
        # ``migrations/kb_quality_wave2``, so EVERY tenant resolves a chain once the
        # migration has run. Skipping on an empty chain would turn a regression in that
        # seed — the thing V-13/V-14 rest on — into a green run (rules.md §13.3: never
        # go green by skipping).
        assert chain, (
            "kb_approval_stage has no active shared chain: the R-19 seed in "
            "migrations/kb_quality_wave2 did not land")
        # A published row cannot be re-submitted (ALREADY_PUBLISHED), so take the
        # real "gỡ rồi gửi duyệt lại" path; the acting role comes from the CHAIN.
        faq_store.update_faq(conn, TENANT, faq_ids[0], status="retracted")
        faq_approval.submit(conn, TENANT, faq_ids[0], actor="test",
                            roles=_as(chain[0].role))
        conn.commit()
        rows = faq_approval.pending_for_stage(conn, TENANT, chain[0])
    queued = next(r for r in rows if r["id"] == faq_ids[0])
    assert queued["section_label"] == "Bảng phụ cấp"
    assert queued["section_path"] == COORD_PATH


def test_gate_log_and_conflicts_are_readable(client):
    _seed_derived()
    # v2 R-37: the journal is read in the reader's departments — the document is filed
    # under ``hr``, so its Cấp 2 reads it (``finance.lead`` holds no level there).
    log = client.get("/kb/gate-log", headers=_hdr(HR_EDITOR))
    assert log.status_code == 200
    entries = log.json()["entries"]
    assert entries and all(e["subject_kind"] in ("faq", "fact") for e in entries)
    assert any(e["decision"] == "published" for e in entries)
    conflicts = client.get("/kb/conflicts", headers=_hdr(EDITOR))
    assert conflicts.status_code == 200 and conflicts.json()["conflicts"] == []


def test_facts_listing_carries_evidence(client):
    _seed_derived()
    res = client.get("/kb/facts", headers=_hdr(EDITOR), params={"status": "published"})
    assert res.status_code == 200
    for fact in res.json()["facts"]:
        assert fact["value"] in fact["evidence_span"]


# ── manual edit contract (R-28) ─────────────────────────────────────────────


def test_edit_flips_origin_to_manual_and_records_history(client):
    _scope, _doc, faq_ids = _seed_derived()
    faq_id = _faq_containing(faq_ids, "12 ngày")
    res = _lead().patch(f"/kb/faq/{faq_id}", json={
        "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm.", "row_version": _rv(faq_id)})
    assert res.status_code == 200, res.text
    row = res.json()
    assert row["origin"] == "manual"
    assert row["edited_by"] == LEAD_USER and row["edited_at"]
    assert row["published_by"] == f"manual:{LEAD_USER}"
    assert row["revision"] >= 2
    hist = client.get(f"/kb/faq/{faq_id}/revisions", headers=_hdr(EDITOR)).json()
    assert any(r["note"] == "sửa thủ công" for r in hist["revisions"])


def test_edit_with_a_number_absent_from_the_source_is_refused(client):
    _scope, _doc, faq_ids = _seed_derived()
    faq_id = _faq_containing(faq_ids, "12 ngày")
    res = _lead().patch(f"/kb/faq/{faq_id}", json={
        "answer": "Nhân viên được nghỉ 30 ngày phép mỗi năm.", "row_version": _rv(faq_id)})
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    # Đã duyệt is edited through the grounding gate (D-10): refused with WHERE it differs.
    assert detail["error"] == "GATE_BLOCKED"
    assert "30" in detail["detail"]
    assert "không có trong mục văn bản nguồn" in detail["detail"]
    # Nothing was persisted.
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row["origin"] == "generated" and "30 ngày" not in row["answer"]


def test_manual_create_requires_a_source_document(client):
    res = client.post("/kb/faq", headers=_hdr(EDITOR),
                      json={"question": "Nghỉ phép mấy ngày?", "answer": "12 ngày."})
    assert res.status_code == 422, res.text


def test_manual_create_grounds_its_figures(client):
    _scope, doc_id, _faq_ids = _seed_derived()
    ok = _lead("kb.author").post("/kb/faq", json={   # v2 R-25: Cấp 1 of hr
        "question": "Một năm được nghỉ phép mấy ngày?",
        "answer": "Bạn được nghỉ 12 ngày phép mỗi năm.",
        "source_document_id": doc_id,
        "paraphrases": ["số ngày phép năm"],
    })
    assert ok.status_code == 200, ok.text
    row = ok.json()
    # R-19: a hand-written FAQ enters the approval chain like every other one — it is
    # published by the final stage, not by the POST (see test_kb_faq_approval.py).
    assert row["origin"] == "manual" and row["status"] == "candidate"
    assert row["approval_stage_id"] is not None
    assert row["has_embedding"] is True
    assert row["answer_spans"] == [], "a manual answer is not a set of verified spans"

    bad = _lead("kb.author").post("/kb/faq", json={
        "question": "Nghỉ phép bao nhiêu?",
        "answer": "Bạn được nghỉ 99 ngày phép.",
        "source_document_id": doc_id,
    })
    assert bad.status_code == 422
    assert "99" in bad.json()["detail"]["detail"]


# ── retract / restore / acknowledge ─────────────────────────────────────────


def test_retract_then_restore_round_trip(client):
    """A pre-lifecycle retraction comes back through ``restore`` (the gate re-runs) — in
    a tenant WITHOUT a chain: under one these doors are 409 (v2 R-34, ``no_chain``)."""
    _scope, _doc, faq_ids = _seed_derived()
    faq_id = faq_ids[0]
    no_chain()
    _soft_retract(faq_id)
    back = _lead().post(f"/kb/faq/{faq_id}/restore", json={"row_version": _rv(faq_id)})
    assert back.status_code == 200, back.text
    assert back.json()["status"] == "published"
    assert back.json()["has_embedding"] is True
    decisions = [e["decision"] for e in
                 client.get("/kb/gate-log", headers=_hdr(HR_EDITOR)).json()["entries"]]
    assert "retracted" in decisions and "restored" in decisions

    out = _lead().post(f"/kb/faq/{faq_id}/retract",
                       json={"reason": "sai ngữ cảnh", "row_version": _rv(faq_id)})
    assert out.status_code == 200 and out.json()["status"] == "retracted"
    again = _lead().post(f"/kb/faq/{faq_id}/restore", json={"row_version": _rv(faq_id)})
    assert again.status_code == 200 and again.json()["status"] == "published"


def test_restore_is_blocked_while_the_source_is_not_live(client):
    """Restore re-runs the gate — it is not a status flip (no-chain tenant, R-34)."""
    _scope, doc_id, faq_ids = _seed_derived()
    faq_id = faq_ids[0]
    no_chain()
    _soft_retract(faq_id)
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_document SET status = 'archived' WHERE id = %s",
                        (doc_id,))
        conn.commit()
    res = _lead().post(f"/kb/faq/{faq_id}/restore", json={"row_version": _rv(faq_id)})
    assert res.status_code == 422, res.text
    assert "archived" in res.json()["detail"]["detail"]


def test_acknowledge_clears_needs_review(client):
    _scope, _doc, faq_ids = _seed_derived()
    faq_id = faq_ids[0]
    no_chain()   # v2 R-34: the door is kept for a tenant without a chain
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, origin="manual", needs_review=True,
                             needs_review_reason="source_changed")
        conn.commit()
    res = _lead().post(f"/kb/faq/{faq_id}/acknowledge", json={"row_version": _rv(faq_id)})
    assert res.status_code == 200, res.text
    assert res.json()["needs_review"] is False
    assert res.json()["status"] == "published"


def test_acknowledge_refuses_when_the_answer_no_longer_matches_the_source(client):
    _scope, _doc, faq_ids = _seed_derived()
    faq_id = faq_ids[0]
    no_chain()
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, origin="manual", needs_review=True,
                             answer="Nhân viên được nghỉ 77 ngày phép.",
                             answer_spans=[])
        conn.commit()
    res = _lead().post(f"/kb/faq/{faq_id}/acknowledge", json={"row_version": _rv(faq_id)})
    assert res.status_code == 422
    assert "77" in res.json()["detail"]["detail"]


def test_conflict_resolve_marks_it_handled(client):
    from services.runtime.knowledge import supersede

    _scope, doc_id, _faq_ids = _seed_derived()
    with kb_connection() as conn:
        conflict_id = supersede.record_doc_date_conflict(
            conn, TENANT, doc_code="QĐ-2026-015", left_id=doc_id, right_id=doc_id + 1,
            reason="equal_doc_date", detail="hai bản cùng ngày")
        conn.commit()
    listed = client.get("/kb/conflicts", headers=_hdr(EDITOR)).json()["conflicts"]
    assert [c["id"] for c in listed] == [conflict_id]
    assert listed[0]["kind"] == "doc_date"

    res = client.post(f"/kb/conflicts/{conflict_id}/resolve", headers=_hdr(EDITOR))
    assert res.status_code == 200 and res.json()["status"] == "resolved"
    assert client.get("/kb/conflicts", headers=_hdr(EDITOR)).json()["conflicts"] == []
    assert client.post(f"/kb/conflicts/{conflict_id}/resolve",
                       headers=_hdr(EDITOR)).status_code == 404
