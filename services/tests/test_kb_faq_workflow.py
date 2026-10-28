"""T-2 (spec kb-feedback-wave): FAQ review lifecycle R-6 + paraphrase suggestions R-11.

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so routes, stores and assertions share one real DB — the status
CHECK constraints widened by T-0 are the ones under test here.

Covered:

* **R-6** ``POST /kb/faq/{id}/request-changes`` (note MANDATORY) → ``changes_requested``
  + ``review_note``; editing a sent-back row returns it to ``candidate`` (never
  straight back to employees) while editing any other row still publishes; EVERY
  transition is journalled in ``kb_gate_log``; ``restore`` is the approve door and
  clears the note; the answer router serves ``published`` only; the error envelope
  carries ``error`` + ``message_vi`` (403/404/409/422); list filters by status,
  document, inherited category and free text.
* **R-11** ``POST /kb/faq/{id}/paraphrase-suggestions`` — suggestions are returned,
  de-duplicated and NOT saved; a model outage is a 503 with ``message_vi``; the
  autogen prompt asks for 3–5 ways of asking without loosening the publish gate.

Since **R-19** (kb-quality-wave-2) the gate no longer publishes: a proposal enters the
approval chain and serves only after the final stage. So the ``seeded`` fixture now DRIVES
the chain to the end — "a published FAQ exists to review" is still its contract.

Since spec **kb-doc-faq-lifecycle** (D-4, BR-04) a configured chain has NO send-back and
Đã duyệt belongs to the final stage, so the R-6 review loop (send back → fix → restore)
is the behaviour of a tenant WITHOUT a chain (degrade-to-resolvable, still supported):
those tests run under the ``no_chain`` fixture, and the chain's refusal is pinned by
``test_send_back_is_refused_while_a_chain_is_configured``.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.tests._kb_faq_support import HR_EDITOR
from services.tests.test_kb_faq_approval import DEPT, _as, _file_under_hr
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import faq_approval, faq_gen, faq_publish, faq_store

from ._kb_faq_support import rv as _rv

#: Cấp 2 of hr (test-only identity, ``_kb_faq_support``) ⇒ kb.admin AND kb.faq.edit.
EDITOR = HR_EDITOR   # v2 R-25: a level in the documents' department (hr)
#: finance.approver → kb.read only ⇒ 403 on kb.admin and kb.faq.edit.
READER = "finance.approver"
TENANT = "fptshop"

LEAVE_DOC = """Quyết định QĐ-2026-311 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.

Điều 6. Thủ tục đăng ký
Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.
"""


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed_scope() -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, None, "FPTShop"))
        return int(cur.fetchone()["id"])


@pytest.fixture()
def seeded() -> dict:
    """Ingest a document and publish FAQ through the REAL proposer → gate chain."""
    from services.runtime.knowledge.faq_gate import load_document, load_sections
    from services.runtime.knowledge.ingest import KnowledgeIngestor
    from services.runtime.knowledge.structure import split_sections

    scope = _seed_scope()
    with kb_connection() as conn:
        result = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown=LEAVE_DOC, title="Nghỉ phép",
            doc_code="QĐ-2026-311", scope_ids=[scope], audience=[{"kind": "all"}])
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
    faq_ids = list(report.published_faq_ids)
    _release(faq_ids)
    return {"scope": scope, "document_id": doc_id, "faq_ids": faq_ids}


def _release(faq_ids: list[int]) -> None:
    """Walk every admitted FAQ to ``published`` through the configured chain (R-19).

    Each step is taken BY THE ROLE the stage row names, and the loop length comes from
    the chain, so this keeps working if HR switches to 2 levels (the chain is data).
    """
    with kb_connection() as conn:
        chain = faq_approval.load_chain(conn, TENANT)
        for faq_id in faq_ids:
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
    for faq_id in faq_ids:
        with kb_connection() as conn:
            assert faq_store.get_faq(conn, TENANT, faq_id)["status"] == "published"


@pytest.fixture()
def no_chain() -> None:
    """Archive every active step of the tenant's chain (a tenant-owned archived row
    removes the shared step, R-19): the tenant has no chain, the historical R-6 loop
    applies. Requested AFTER ``seeded`` so the seeded FAQ are already released."""
    with kb_connection() as conn:
        chain = faq_approval.load_chain(conn, TENANT)
        with conn.cursor() as cur:
            for stage in chain:
                cur.execute(
                    "INSERT INTO kb_approval_stage (tenant_id, stage_key, label, role, "
                    "granularity, can_edit, ord, status) VALUES (%s, %s, %s, %s, %s, %s, "
                    "%s, 'archived') ON CONFLICT (coalesce(tenant_id,''), "
                    "coalesce(category_id,0), stage_key) DO UPDATE SET status = 'archived'",
                    (TENANT, stage.stage_key, stage.label, stage.role, stage.granularity,
                     stage.can_edit, stage.ord))
        conn.commit()
        assert faq_approval.load_chain(conn, TENANT) == ()


def _stage_client(stage_key: str, *, username: str = "") -> TestClient:
    """A client acting as the ROLE of one approval stage.

    The HR roles exist in ``auth.VALID_ROLES`` + the realm but have no dev-token seed
    user, so the principal is injected instead of inventing a shared seed identity.
    """
    from fastapi import FastAPI

    from services.api import routes_kb_faq
    from services.api.auth import Principal, current_principal

    with kb_connection() as conn:
        stage = faq_approval.stage_by_key(
            faq_approval.load_chain(conn, TENANT), stage_key)
    assert stage is not None, stage_key
    app_ = FastAPI()
    app_.include_router(routes_kb_faq.router)
    principal = Principal(username=username or f"test.{stage.role}", email="t@local", name="T",
                          roles=[stage.role], groups=[stage.role], tenant_id=TENANT,
                          departments=[DEPT])
    app_.dependency_overrides[current_principal] = lambda: principal
    return TestClient(app_, raise_server_exceptions=False)


def _faq(faq_id: int) -> dict:
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row is not None
    return row


def _gate_decisions(faq_id: int) -> list[tuple[str, str]]:
    """``(decision, detail)`` journalled for one FAQ, newest first."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT decision, coalesce(detail, '') AS detail FROM kb_gate_log "
            "WHERE tenant_id = %s AND subject_kind = 'faq' AND subject_id = %s "
            "ORDER BY id DESC", (TENANT, int(faq_id)))
        return [(r["decision"], r["detail"]) for r in cur.fetchall()]


# ── R-6 · request-changes ───────────────────────────────────────────────────


def test_request_changes_needs_a_note_in_the_shared_error_envelope(client, seeded):
    """A sent-back FAQ with no instruction is a dead end ⇒ refused, readably."""
    faq_id = seeded["faq_ids"][0]
    for body in ({}, {"note": ""}, {"note": "   "}):
        res = client.post(f"/kb/faq/{faq_id}/request-changes", headers=_hdr(EDITOR),
                          json={**body, "row_version": _rv(faq_id)})
        assert res.status_code == 422, res.text
        payload = res.json()["detail"]
        assert payload["error"] == "VALIDATION_ERROR"
        assert "ghi chú" in payload["message_vi"].lower()
    assert _faq(faq_id)["status"] == "published", "a refused request must not move the row"


def test_request_changes_sets_status_note_revision_and_journal(client, seeded, no_chain):
    faq_id = seeded["faq_ids"][0]
    before = _faq(faq_id)["revision"]
    res = client.post(f"/kb/faq/{faq_id}/request-changes", headers=_hdr(EDITOR),
                      json={"row_version": _rv(faq_id), "note": "Thiếu mốc 3 ngày làm việc"})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "changes_requested"
    row = _faq(faq_id)
    assert row["status"] == "changes_requested"
    assert row["review_note"] == "Thiếu mốc 3 ngày làm việc"
    assert row["revision"] > before, "a review step is a new revision"
    decision, detail = _gate_decisions(faq_id)[0]
    assert decision == "changes_requested"
    assert "3 ngày" in detail, "the journal must carry WHAT was asked"
    with kb_connection() as conn:
        snapshots = faq_store.list_revisions(conn, TENANT, faq_id)
    assert any(s["note"] == "yêu cầu chỉnh sửa" for s in snapshots)


def test_changes_requested_row_is_out_of_t1(client, seeded, no_chain):
    """The answer router serves ``published`` only, so no second write is needed."""
    from services.runtime.ai import kb_answer_router

    assert "f.status = 'published'" in kb_answer_router._FAQ_SQL, (
        "T1 must stay status-gated: widening this query would serve a row the "
        "reviewer pulled back")
    faq_id = seeded["faq_ids"][0]
    client.post(f"/kb/faq/{faq_id}/request-changes", headers=_hdr(EDITOR),
                json={"row_version": _rv(faq_id), "note": "sửa lại câu hỏi"})
    published = client.get("/kb/faq?status=published", headers=_hdr(EDITOR)).json()
    assert faq_id not in [row["id"] for row in published["faq"]]
    sent_back = client.get("/kb/faq?status=changes_requested",
                           headers=_hdr(EDITOR)).json()
    assert faq_id in [row["id"] for row in sent_back["faq"]]


def test_request_changes_on_a_retracted_row_is_409(client, seeded, no_chain):
    """``retracted``/``archived`` rows come back through ``restore`` (which re-gates)."""
    faq_id = seeded["faq_ids"][0]
    assert client.post(f"/kb/faq/{faq_id}/retract", headers=_hdr(EDITOR),
                       json={"row_version": _rv(faq_id), "reason": "nguồn đổi"}).status_code == 200
    res = client.post(f"/kb/faq/{faq_id}/request-changes", headers=_hdr(EDITOR),
                      json={"row_version": _rv(faq_id), "note": "sửa giúp"})
    assert res.status_code == 409, res.text
    payload = res.json()["detail"]
    assert payload["error"] == "INVALID_TRANSITION"
    assert payload["status"] == "retracted"
    assert payload["message_vi"]
    assert _faq(faq_id)["status"] == "retracted"


def test_request_changes_unknown_faq_is_404_with_message(client):
    res = client.post("/kb/faq/987654/request-changes", headers=_hdr(EDITOR),
                      json={"note": "x", "row_version": 1})
    assert res.status_code == 404, res.text
    assert res.json()["detail"] == {"error": "FAQ_NOT_FOUND",
                                    "message_vi": "Không tìm thấy FAQ này."}


# ── R-6 · edit → candidate, restore → published ─────────────────────────────


def test_editing_a_sent_back_faq_returns_it_to_candidate(client, seeded, no_chain):
    """The fix waits for approval — a save must not re-publish it silently (R-6)."""
    faq_id = seeded["faq_ids"][0]
    client.post(f"/kb/faq/{faq_id}/request-changes", headers=_hdr(EDITOR),
                json={"row_version": _rv(faq_id), "note": "ghi rõ số ngày"})
    res = client.patch(f"/kb/faq/{faq_id}", headers=_hdr(EDITOR),
                       json={"row_version": _rv(faq_id),
                             "question": "Nghỉ phép năm được bao nhiêu ngày?"})
    assert res.status_code == 200, res.text
    row = res.json()
    assert row["status"] == "candidate"
    assert row["review_note"] == "ghi rõ số ngày", "the approver must still see the ask"
    assert row["published_by"] is None
    # The journal must name the transition, and must NOT claim the row published.
    # `retracted` is the only word in the decision vocabulary meaning "not serving"
    # (there is no `candidate` value), so it is the word used; the detail carries the rest.
    decision, detail = _gate_decisions(faq_id)[0]
    assert decision == "retracted", decision
    assert decision in faq_store.FAQ_GATE_DECISIONS
    assert "chờ duyệt" in detail


def test_editing_any_other_faq_still_publishes(client, seeded, no_chain):
    """ADR-0055 §6b: with no approval queue, editing IS the approval."""
    faq_id = seeded["faq_ids"][0]
    res = client.patch(f"/kb/faq/{faq_id}", headers=_hdr(EDITOR),
                       json={"row_version": _rv(faq_id), "question": "Phép năm mấy ngày?"})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "published"
    assert _gate_decisions(faq_id)[0] == ("published", "sửa thủ công")


def test_status_after_edit_is_the_single_rule():
    """Red when the R-6 rule is removed from the store (route + store share it)."""
    assert faq_store.status_after_edit("changes_requested") == "candidate"
    for other in ("candidate", "published", "rejected", "retracted", "archived", ""):
        assert faq_store.status_after_edit(other) == "published"


def test_send_back_is_refused_while_a_chain_is_configured(seeded):
    """D-4 / BR-04: the upper level never returns an FAQ — it edits, approves or cancels.
    ``request-changes`` answers 409 ``SEND_BACK_DISABLED`` and the row is untouched."""
    faq_id = seeded["faq_ids"][0]
    before = _faq(faq_id)
    res = _stage_client("lead-review").post(f"/kb/faq/{faq_id}/request-changes",
                                            json={"row_version": _rv(faq_id),
                                                  "note": "ghi rõ số ngày"})
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["error"] == "SEND_BACK_DISABLED"
    assert res.json()["detail"]["message_vi"]
    after = _faq(faq_id)
    assert (after["status"], after["revision"]) == ("published", before["revision"])


def test_restore_releases_a_sent_back_fix_and_clears_the_note(client, seeded, no_chain):
    """Without a chain ``restore`` stays the approve door of the R-6 loop: the fix goes
    back in front of employees only through the gate, and the open note is cleared."""
    faq_id = seeded["faq_ids"][0]
    client.post(f"/kb/faq/{faq_id}/request-changes", headers=_hdr(EDITOR),
                json={"row_version": _rv(faq_id), "note": "ghi rõ số ngày"})
    client.patch(f"/kb/faq/{faq_id}", headers=_hdr(EDITOR),
                 json={"row_version": _rv(faq_id), "question": "Phép năm được mấy ngày?"})
    res = client.post(f"/kb/faq/{faq_id}/restore", headers=_hdr(EDITOR),
                      json={"row_version": _rv(faq_id)})
    assert res.status_code == 200, res.text
    row = _faq(faq_id)
    assert row["status"] == "published"
    assert row["review_note"] is None, "a published row must carry no open review note"
    assert _gate_decisions(faq_id)[0][0] == "restored"


def test_restore_still_re_runs_the_gate(client, seeded, no_chain):
    """Re-admitting is not "set published": an ungrounded answer stays out (R-6 ∧ R-24).

    Driven from ``retracted`` — the state ``restore`` still owns after R-19 (a row that
    already cleared the chain and was pulled from T1, #14).
    """
    faq_id = seeded["faq_ids"][0]
    client.post(f"/kb/faq/{faq_id}/retract", headers=_hdr(EDITOR),
                json={"row_version": _rv(faq_id)})
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, answer="Nghỉ 99 ngày phép mỗi năm.",
                             answer_spans=[])
        conn.commit()
    res = client.post(f"/kb/faq/{faq_id}/restore", headers=_hdr(EDITOR),
                      json={"row_version": _rv(faq_id)})
    assert res.status_code == 422, res.text
    assert res.json()["detail"]["error"] == "VALIDATION_ERROR"
    assert res.json()["detail"]["message_vi"]
    assert _faq(faq_id)["status"] != "published"


# ── R-6 · error envelope + list filters ─────────────────────────────────────


@pytest.mark.parametrize("method,path,body", [
    ("post", "/kb/faq/1/request-changes", {"note": "x"}),
    ("post", "/kb/faq/1/paraphrase-suggestions", None),
    ("patch", "/kb/faq/1", {"question": "x"}),
    ("post", "/kb/faq/1/retract", {}),
    ("post", "/kb/faq/1/restore", None),
    ("post", "/kb/faq/1/acknowledge", None),
])
def test_missing_faq_edit_permission_is_a_readable_403(client, method, path, body):
    res = getattr(client, method)(path, headers=_hdr(READER), json=body)
    assert res.status_code == 403, res.text
    payload = res.json()["detail"]
    assert payload["error"] == "FORBIDDEN_FAQ_EDIT"
    assert payload["required_permission"] == "kb.faq.edit"
    assert "quyền" in payload["message_vi"]


@pytest.mark.parametrize("method,path", [
    ("post", "/kb/faq/1/request-changes"),
    ("post", "/kb/faq/1/paraphrase-suggestions"),
])
def test_new_routes_require_a_token(client, method, path):
    assert getattr(client, method)(path, json={"note": "x"}).status_code == 401


def test_list_filters_by_status_document_category_and_text(client, seeded):
    faq_id = seeded["faq_ids"][0]
    document_id = seeded["document_id"]
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_category WHERE slug = 'human-resources'")
        category_id = int(cur.fetchone()["id"])
        cur.execute("UPDATE kb_document SET category_id = %s WHERE id = %s",
                    (category_id, document_id))
        conn.commit()
    hdr = _hdr(EDITOR)

    rows = client.get(f"/kb/faq?category_id={category_id}", headers=hdr).json()["faq"]
    assert faq_id in [r["id"] for r in rows]
    assert all(r["category_slug"] == "human-resources" for r in rows), (
        "R-12/AD-10: an FAQ inherits the category of the document it cites")
    assert client.get(f"/kb/faq?category_id={category_id + 9999}",
                      headers=hdr).json()["faq"] == []
    assert faq_id in [r["id"] for r in client.get(
        f"/kb/faq?document_id={document_id}", headers=hdr).json()["faq"]]
    assert client.get(f"/kb/faq?document_id={document_id + 9999}",
                      headers=hdr).json()["faq"] == []

    question = _faq(faq_id)["question"]
    found = client.get(f"/kb/faq?q={question[:12]}", headers=hdr).json()["faq"]
    assert faq_id in [r["id"] for r in found]
    assert client.get("/kb/faq?q=khong-he-ton-tai", headers=hdr).json()["faq"] == []

    listed = client.get("/kb/faq", headers=hdr).json()
    assert listed["statuses"] == list(faq_store.FAQ_STATUSES)


def test_unknown_status_filter_is_rejected_not_ignored(client, seeded):
    res = client.get("/kb/faq?status=da-duyet", headers=_hdr(EDITOR))
    assert res.status_code == 422, res.text
    assert res.json()["detail"]["error"] == "VALIDATION_ERROR"


# ── R-11 · paraphrase suggestions (HITL, nothing saved) ─────────────────────


def _stub_llm(monkeypatch, *, text: str | None = None, exc: Exception | None = None):
    from services.runtime.ai.llm_service import LLMResponse, LLMService

    def fake_complete(self, **kwargs):
        assert kwargs["feature"] == "kb.faq.paraphrase"
        assert kwargs["model_tier"] == "auto", "tier comes from config, not code"
        assert kwargs["metadata"]["dataset_kind"] == "synthetic"
        if exc is not None:
            raise exc
        return LLMResponse(text=text or "", model="stub-light")

    monkeypatch.setattr(LLMService, "complete", fake_complete)


def test_paraphrase_suggestions_are_deduped_and_never_saved(client, seeded, monkeypatch):
    faq_id = seeded["faq_ids"][0]
    question = _faq(faq_id)["question"]
    before = list(_faq(faq_id)["paraphrases"] or [])
    _stub_llm(monkeypatch, text=(
        '```json\n{"paraphrases": ["Phép năm được mấy ngày?", '
        '"  Phép năm được mấy ngày?  ", "phep nam duoc may ngay", '
        '"Phép năm bn ngày?", ' + f'"{question}", ' + f'"{"x" * 300}", 42, ""]}}\n```'))
    res = client.post(f"/kb/faq/{faq_id}/paraphrase-suggestions", headers=_hdr(EDITOR))
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["faq_id"] == faq_id and payload["model"] == "stub-light"
    got = payload["suggestions"]
    assert got == ["Phép năm được mấy ngày?", "phep nam duoc may ngay",
                   "Phép năm bn ngày?"], got
    assert question not in got, "the FAQ's own question is not a new way of asking"
    assert _faq(faq_id)["paraphrases"] == before or list(
        _faq(faq_id)["paraphrases"] or []) == before, "suggestions must NOT be saved"


def test_paraphrase_keeps_the_no_diacritics_variant(client, seeded, monkeypatch):
    """Dedupe folds whitespace/case only — folding diacritics would delete kiểu 3."""
    faq_id = seeded["faq_ids"][0]
    _stub_llm(monkeypatch, text='{"paraphrases": ["Nghỉ phép mấy ngày?", '
                                '"Nghi phep may ngay?"]}')
    got = client.post(f"/kb/faq/{faq_id}/paraphrase-suggestions",
                      headers=_hdr(EDITOR)).json()["suggestions"]
    assert got == ["Nghỉ phép mấy ngày?", "Nghi phep may ngay?"]


def test_paraphrase_excludes_what_the_row_already_has(client, seeded, monkeypatch):
    faq_id = seeded["faq_ids"][0]
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, paraphrases=["Phép năm bn ngày?"])
        conn.commit()
    _stub_llm(monkeypatch, text='{"paraphrases": ["phép năm BN ngày?", "Phép năm?"]}')
    got = client.post(f"/kb/faq/{faq_id}/paraphrase-suggestions",
                      headers=_hdr(EDITOR)).json()["suggestions"]
    assert got == ["Phép năm?"]


@pytest.mark.parametrize("text", ["", "xin lỗi, em không rõ", '{"items": ["a"]}',
                                  '{"paraphrases": []}', '{"paraphrases": "a"}'])
def test_paraphrase_unusable_output_is_503_not_an_empty_list(
        client, seeded, monkeypatch, text):
    """An empty list would read as "this FAQ needs no other phrasing"."""
    _stub_llm(monkeypatch, text=text)
    res = client.post(f"/kb/faq/{seeded['faq_ids'][0]}/paraphrase-suggestions",
                      headers=_hdr(EDITOR))
    assert res.status_code == 503, res.text
    payload = res.json()["detail"]
    assert payload["error"] == "PARAPHRASE_UNAVAILABLE"
    assert "thử lại" in payload["message_vi"]


def test_paraphrase_model_outage_is_503(client, seeded, monkeypatch):
    from services.runtime.ai.llm_errors import LLMUnavailableError

    _stub_llm(monkeypatch, exc=LLMUnavailableError("model down"))
    res = client.post(f"/kb/faq/{seeded['faq_ids'][0]}/paraphrase-suggestions",
                      headers=_hdr(EDITOR))
    assert res.status_code == 503, res.text
    assert res.json()["detail"]["error"] == "PARAPHRASE_UNAVAILABLE"


def test_paraphrase_breaker_open_is_503(client, seeded, monkeypatch):
    from services.runtime.ai.llm_errors import BreakerOpenError

    _stub_llm(monkeypatch, exc=BreakerOpenError("circuit open"))
    assert client.post(f"/kb/faq/{seeded['faq_ids'][0]}/paraphrase-suggestions",
                       headers=_hdr(EDITOR)).status_code == 503


def test_paraphrase_unknown_faq_is_404(client, monkeypatch):
    _stub_llm(monkeypatch, text='{"paraphrases": ["a"]}')
    res = client.post("/kb/faq/987654/paraphrase-suggestions", headers=_hdr(EDITOR))
    assert res.status_code == 404, res.text
    assert res.json()["detail"]["error"] == "FAQ_NOT_FOUND"


# ── R-11 #8 · autogen asks for ways of asking (gate untouched) ──────────────


def test_autogen_prompt_asks_for_3_to_5_ways_of_asking():
    prompt = faq_gen._SYSTEM_PROMPT.lower()
    assert faq_gen.MIN_PARAPHRASES == 3 and faq_gen.MAX_PARAPHRASES == 5
    assert "3–5 `paraphrases`" in faq_gen._SYSTEM_PROMPT
    for family in ("spoken phrasing", "abbreviation", "no diacritics"):
        assert family in prompt, family
    schema = (faq_gen._PROPOSE_TOOL["input_schema"]["properties"]["faqs"]["items"])
    paraphrases = schema["properties"]["paraphrases"]
    assert paraphrases["minItems"] == 3 and paraphrases["maxItems"] == 5
    assert "paraphrases" not in schema["required"], (
        "a model that omits them must still yield its verified FAQ")


def test_autogen_still_refuses_unverifiable_answers():
    """R-11 #8 must not loosen the gate: only `answer_spans` are verified, and a
    paraphrase can never become an answer."""
    kept = faq_gen._coerce_faqs([{
        "question": "Phép năm mấy ngày?",
        "paraphrases": ["phep nam may ngay", "phép năm bn ngày", "nghỉ phép năm",
                        "phép năm thế nào", "nghỉ phép", "thừa thứ 6"],
        "answer_spans": ["Nhân viên được nghỉ 12 ngày phép mỗi năm."],
    }, {"question": "Không có span?", "paraphrases": ["x"], "answer_spans": []}], 1)
    assert len(kept) == 1, "no verbatim span ⇒ no FAQ, paraphrases cannot rescue it"
    assert len(kept[0].paraphrases) == faq_gen.MAX_PARAPHRASES
    assert "Phép năm mấy ngày?" not in kept[0].paraphrases
