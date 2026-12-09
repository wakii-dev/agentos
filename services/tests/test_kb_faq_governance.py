"""Spec kb-doc-faq-lifecycle T-2: the FAQ governance rules of the 2-level chain.

Runs on the per-test PostgreSQL clone, through the REAL engine (``faq_approval``,
``faq_delete``, ``department_access``) and the REAL HTTP surface (``routes_kb_faq``
with its approval + lifecycle sub-routers). Each block is red when its rule is removed:

* **D-4** skip-ahead (level 2 decides at Mở ⇒ Đã duyệt; never through a
  ``no_prev_actor`` step), owner-lock (``origin_kind = LEAD`` / serving document ⇒
  final stage only), no send-back (``test_kb_faq_workflow``), entry-by-creator.
* **R-4 / D-5 / D-15** department level from the identity token (ADR-0097: groups
  ``kb/<dept>/<level>`` via the fake IdP ``_kb_identity``), the group level replacing the
  role level, platform admin read-only, department-scoped worklists.
* **R-7** cancel at Mở / Chờ duyệt with a reason CODE from the catalogue, the 6.3
  attributes, immutability. **R-8** remove: level 2, Đã duyệt, mandatory reason.
* **R-9** manual add per creator and per document state, duplicates warn only.
* **R-10 / R-10b / D-14** edit = new revision; level 2 edits Đã duyệt in place
  through the grounding gate; override = recorded reason, level 2 only.
* **R-17** row version 409; **R-24** audit; **D-2** serving recompute after each
  decision that can change serving.
"""
from __future__ import annotations

import pytest
from ._isolated_app import isolated_app
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge import faq_approval, faq_store, serving_gate
from services.runtime.knowledge.faq_lifecycle_store import set_lifecycle_fields

from ._kb_identity import fake_idp, grant, principal  # noqa: F401 - autouse fixture
from .test_kb_faq_approval import (  # noqa: F401 - `seeded` is a fixture
    LEAVE_DOC,
    TENANT,
    _chain,
    _faq,
    _ingest,
    _journal,
    _run_gate,
    seeded,
)

AUTHOR, LEAD, ADMIN = "kb.author", "kb.lead", "platform.admin"
GOOD = "Nhân viên được nghỉ 12 ngày phép mỗi năm."
BAD = "Nhân viên được nghỉ 99 ngày phép mỗi năm."
HR_DEPT, FIN_DEPT = "hr", "finance"


# ── helpers ──────────────────────────────────────────────────────────────────


def _client(*roles: str, user: str = "",
            departments: tuple[str, ...] = ("hr",)) -> TestClient:
    """``departments`` = the SSO claim (default ``hr``, the seeded documents' department —
    spec v2 R-25: a token with no department holds no level anywhere)."""
    from services.api import routes_kb_faq

    app = isolated_app(routes_kb_faq.router)
    name = user or f"t.{roles[0]}"
    # built per request: carries what the fake IdP granted at that moment (ADR-0097)
    app.dependency_overrides[current_principal] = lambda: principal(
        name, roles, TENANT, departments=departments)
    return TestClient(app, raise_server_exceptions=False)


def _row(faq_id: int) -> dict:
    from services.runtime.knowledge import department_access

    with kb_connection() as conn:
        row = department_access.load_faq(conn, TENANT, faq_id)
    assert row is not None
    return row


def _sql(sql: str, params: tuple = ()) -> None:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        conn.commit()


def _set(faq_id: int, **fields) -> None:
    with kb_connection() as conn:
        set_lifecycle_fields(conn, TENANT, faq_id, **fields)
        conn.commit()


def _department(document_id: int, slug: str, *, category: str = "human-resources") -> None:
    """File the document under ``category`` and make ``slug`` its owner department."""
    _sql("UPDATE kb_category SET owner_department_slug = %s WHERE slug = %s", (slug, category))
    _sql("UPDATE kb_document SET category_id = (SELECT id FROM kb_category WHERE slug = %s "
         "ORDER BY (tenant_id IS NULL) DESC, id LIMIT 1) WHERE id = %s", (category, document_id))


def _member(user: str, slug: str, role: str) -> None:
    """The IdP grants ``user`` group ``kb/<slug>/<level>`` (no AgentOS membership row)."""
    grant(user, slug, role)


def _approve(client: TestClient, faq_id: int, **body):
    body.setdefault("row_version", _row(faq_id)["row_version"])   # D-12: required
    return client.post(f"/kb/approval/faq/{faq_id}/approve", json=body)


def _patch(client: TestClient, faq_id: int, body: dict):
    return client.patch(f"/kb/faq/{faq_id}",
                        json={"row_version": _row(faq_id)["row_version"], **body})


def _cancel(client: TestClient, faq_id: int, code: str = "SAI_NOI_DUNG", **extra):
    body = {"reason_code": code, "row_version": _row(faq_id)["row_version"], **extra}
    return client.post(f"/kb/faq/{faq_id}/cancel", json=body)


def _remove(client: TestClient, faq_id: int, reason: str = "hết áp dụng"):
    return client.post(f"/kb/faq/{faq_id}/remove",
                       json={"reason": reason, "row_version": _row(faq_id)["row_version"]})


def _error(res) -> str:
    return res.json()["detail"]["error"]


@pytest.fixture()
def recompute_calls(monkeypatch) -> list[int]:
    """Record every D-2 recompute (the real body is pinned separately below)."""
    calls: list[int] = []

    def record(conn, tenant, document_id):   # returns a state like the real one
        calls.append(int(document_id))
        return serving_gate.ServingState(int(document_id), False, False, 0, 0)

    monkeypatch.setattr(serving_gate, "recompute", record)
    return calls


# ── D-4 · skip-ahead · owner-lock · entry-by-creator ─────────────────────────


def test_level_two_approving_at_mo_releases_directly(seeded, recompute_calls):
    faq_id = seeded["faq_ids"][0]
    res = _approve(_client(LEAD), faq_id)
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert row["status"] == "published" and row["approval_stage_id"] == _chain()[-1].id
    assert row["first_decision"] == "published" and row["first_decided_at"] is not None
    last = _journal(faq_id)[-1]
    assert (last["decision"], last["actor_role"]) == ("published", LEAD)
    assert "duyệt thay" in last["detail"]
    assert recompute_calls == [seeded["document_id"]]


def test_level_one_approval_goes_to_cho_duyet_and_keeps_serving_unchanged(
        seeded, recompute_calls):
    faq_id = seeded["faq_ids"][0]
    assert _approve(_client(AUTHOR), faq_id).status_code == 200
    row = _row(faq_id)
    assert row["status"] == "candidate" and row["approval_stage_id"] == _chain()[1].id
    assert row["first_decided_at"] is None, "only a release or a cancel decides first"
    assert recompute_calls == []


def test_skip_ahead_never_jumps_a_no_prev_actor_step(seeded):
    _sql("UPDATE kb_approval_stage SET sod_mode = 'no_prev_actor' WHERE tenant_id IS NULL "
         "AND stage_key = 'lead-review'")
    faq_id = seeded["faq_ids"][0]
    lead = _client(LEAD, AUTHOR, user="lan")
    assert _approve(lead, faq_id).status_code == 200
    assert _row(faq_id)["approval_stage_id"] == _chain()[1].id, "stopped before step 2"
    res = _approve(lead, faq_id)
    assert res.status_code == 403 and _error(res) == "FORBIDDEN_SOD"
    assert _approve(_client(LEAD, user="minh"), faq_id).status_code == 200


def test_owner_lock_leaves_level_one_read_only(seeded):
    faq_id = seeded["faq_ids"][0]
    _set(faq_id, origin_kind="LEAD")
    author = _client(AUTHOR)
    for res in (_approve(author, faq_id), _cancel(author, faq_id),
                _patch(author, faq_id, {"answer": GOOD})):
        assert res.status_code == 403, res.text
        assert _error(res) == "FINAL_STAGE_ONLY"
    assert _approve(_client(LEAD), faq_id).status_code == 200


def test_a_serving_document_is_level_two_only_except_adding(seeded):
    """BR-04: on a document "đang tra cứu" level 1 only adds FAQ."""
    faq_id = seeded["faq_ids"][0]
    _sql("UPDATE kb_document SET serving = TRUE, serving_since = NOW() WHERE id = %s",
         (seeded["document_id"],))
    res = _cancel(_client(AUTHOR), faq_id)
    assert res.status_code == 403 and _error(res) == "FINAL_STAGE_ONLY"
    added = _client(AUTHOR).post("/kb/faq", json={
        "question": "Phép năm có bao nhiêu ngày?", "answer": GOOD,
        "source_document_id": seeded["document_id"]})
    assert added.status_code == 200, added.text


def test_legacy_hr_tokens_act_as_the_two_levels(seeded):
    faq_id = seeded["faq_ids"][0]
    assert _approve(_client("hr.operator"), faq_id).status_code == 200
    assert _approve(_client("hr.lead"), faq_id).status_code == 200
    assert _row(faq_id)["status"] == "published"
    assert _approve(_client("hr.approver"), seeded["faq_ids"][1]).status_code == 403


# ── R-4 / D-5 / D-15 · departments and the admin ─────────────────────────────


def test_a_lead_of_another_department_is_refused(seeded):
    _department(seeded["document_id"], HR_DEPT)
    _member("fin.lead", FIN_DEPT, LEAD)
    res = _approve(_client(LEAD, user="fin.lead"), seeded["faq_ids"][0])
    assert res.status_code == 403, res.text
    assert _error(res) == "FORBIDDEN_DEPARTMENT" and res.json()["detail"]["department"] == HR_DEPT
    _member("hr.boss", HR_DEPT, LEAD)
    assert _approve(_client(LEAD, user="hr.boss"), seeded["faq_ids"][0]).status_code == 200


def test_the_group_level_replaces_the_role_level(seeded):
    """Role ``kb.lead`` but group ``kb/hr/author`` ⇒ acts as level 1 in ``hr``."""
    _department(seeded["document_id"], HR_DEPT)
    _member("half.lead", HR_DEPT, AUTHOR)
    client = _client(LEAD, user="half.lead")
    faq_id = seeded["faq_ids"][0]
    assert _approve(client, faq_id).status_code == 200
    assert _row(faq_id)["approval_stage_id"] == _chain()[1].id, "level 1, not a release"
    res = _approve(client, faq_id)
    assert res.status_code == 403 and _error(res) == "FORBIDDEN_APPROVAL_STAGE"


def test_without_kb_groups_the_role_applies_to_the_sso_departments(seeded):
    """Fallback (ADR-0097): no ``kb/*`` group ⇒ role × the ``departments`` claim."""
    _department(seeded["document_id"], HR_DEPT)
    elsewhere = _approve(_client(LEAD, user="fin.x", departments=(FIN_DEPT,)),
                         seeded["faq_ids"][0])
    assert elsewhere.status_code == 403 and _error(elsewhere) == "FORBIDDEN_DEPARTMENT"
    nowhere = _approve(_client(LEAD, user="no.dept", departments=()), seeded["faq_ids"][0])
    assert nowhere.status_code == 403 and _error(nowhere) == "FORBIDDEN_DEPARTMENT"
    res = _approve(_client(LEAD, user="hr.sso", departments=(HR_DEPT,)), seeded["faq_ids"][0])
    assert res.status_code == 200, res.text
    # a kb/* group wins over the departments claim: the claim no longer counts
    _member("hr.grouped", FIN_DEPT, LEAD)
    grouped = _approve(_client(LEAD, user="hr.grouped", departments=(HR_DEPT,)),
                       seeded["faq_ids"][1])
    assert grouped.status_code == 403 and _error(grouped) == "FORBIDDEN_DEPARTMENT"


@pytest.mark.parametrize("department", [None, HR_DEPT])
def test_platform_admin_reads_and_configures_but_never_writes_faq(seeded, department):
    if department:
        _department(seeded["document_id"], department)
    faq_id = seeded["faq_ids"][0]
    admin = _client(ADMIN)
    writes = [_approve(admin, faq_id), _cancel(admin, faq_id),
              _patch(admin, faq_id, {"answer": GOOD}),
              admin.post("/kb/faq", json={"question": "Q?", "answer": GOOD,
                                          "source_document_id": seeded["document_id"]})]
    for res in writes:
        assert res.status_code == 403, res.text
        assert _error(res) == "ADMIN_READ_ONLY", res.text
    for path in (f"/kb/faq/{faq_id}", "/kb/approval/chain", "/kb/approval/stages",
                 "/kb/approval/queue?stage=author-review"):
        assert admin.get(path).status_code == 200, path


def test_worklists_show_only_the_callers_departments(seeded):
    other_doc = _ingest(LEAVE_DOC.replace("12 ngày", "13 ngày"), doc_code="QĐ-2026-901")
    other_ids = _run_gate(other_doc)
    _department(seeded["document_id"], HR_DEPT)
    _department(other_doc, FIN_DEPT, category="finance-accounting")
    _member("hr.boss", HR_DEPT, LEAD)
    queue = _client(LEAD, user="hr.boss").get("/kb/approval/queue?stage=author-review")
    ids = {r["id"] for r in queue.json()["faq"]}
    assert set(seeded["faq_ids"]) <= ids and not ids & set(other_ids)
    chain = _client(LEAD, user="hr.boss").get("/kb/approval/chain").json()
    assert chain["stages"][0]["pending_total"] == len(seeded["faq_ids"])
    everything = _client(ADMIN).get("/kb/approval/queue?stage=author-review").json()
    assert set(other_ids) <= {r["id"] for r in everything["faq"]}, "admins read all"


# ── R-7 · cancel ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("roles,advance,level,stage", [
    ((AUTHOR,), False, 1, 1), ((LEAD,), False, 2, 1), ((LEAD,), True, 2, 2)])
def test_cancel_records_who_and_at_which_level(seeded, recompute_calls, roles, advance,
                                               level, stage):
    faq_id = seeded["faq_ids"][0]
    if advance:
        _approve(_client(AUTHOR), faq_id)
    revision = _row(faq_id)["revision"]
    res = _cancel(_client(*roles, user="huy"), faq_id, "KHONG_HUU_ICH")
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert row["status"] == "rejected" and row["has_embedding"] is False
    assert (row["cancel_by_level"], row["cancel_stage"]) == (level, stage)
    assert row["cancel_reason_code"] == "KHONG_HUU_ICH" and row["cancel_revision"] == revision
    assert row["cancel_edited_before"] is False
    assert row["first_decision"] == "rejected"
    last = _journal(faq_id)[-1]
    assert (last["decision"], last["actor"]) == ("rejected", "huy")
    assert recompute_calls == [seeded["document_id"]]


def test_level_one_cannot_cancel_at_cho_duyet(seeded):
    faq_id = seeded["faq_ids"][0]
    _approve(_client(AUTHOR), faq_id)
    res = _cancel(_client(AUTHOR), faq_id)
    assert res.status_code == 403 and _error(res) == "FORBIDDEN_APPROVAL_STAGE"


@pytest.mark.parametrize("code,extra,fragment", [
    ("", {}, "mã lý do"), ("KHONG_CO_MA", {}, "mã lý do"), ("KHAC", {}, "ghi chú"),
    ("LOI_OCR", {}, "OCR"), ("KHAC", {"note": "x" * 501}, None)])
def test_cancel_refuses_a_missing_or_invalid_reason(seeded, code, extra, fragment):
    faq_id = seeded["faq_ids"][0]
    res = _cancel(_client(AUTHOR), faq_id, code, **extra)
    assert res.status_code == 422, res.text
    if fragment:
        assert fragment.lower() in res.json()["detail"]["message_vi"].lower()
    assert _row(faq_id)["status"] == "candidate"


def test_ocr_codes_are_for_ocr_faq_and_khac_takes_a_note(seeded):
    ocr, other = seeded["faq_ids"][0], seeded["faq_ids"][1]
    _set(ocr, source_kind="OCR")
    assert _cancel(_client(AUTHOR), ocr, "LOI_OCR").status_code == 200
    res = _cancel(_client(AUTHOR), other, "KHAC", note="Câu hỏi đã có ở văn bản khác")
    assert res.status_code == 200 and res.json()["cancel_note"].startswith("Câu hỏi")


def test_an_archived_reason_code_is_refused(seeded):
    _sql("UPDATE kb_cancel_reason SET status = 'archived' WHERE code = 'TRUNG_LAP'")
    assert _cancel(_client(AUTHOR), seeded["faq_ids"][0], "TRUNG_LAP").status_code == 422


def test_a_cancel_is_final_and_its_attributes_never_change(seeded):
    faq_id = seeded["faq_ids"][0]
    assert _cancel(_client(AUTHOR), faq_id, "THIEU_Y").status_code == 200
    before = _row(faq_id)
    lead = _client(LEAD)
    for res in (_cancel(lead, faq_id, "SAI_NOI_DUNG"), _approve(lead, faq_id),
                _patch(lead, faq_id, {"answer": GOOD}),
                lead.post(f"/kb/approval/faq/{faq_id}/submit",
                          json={"row_version": _row(faq_id)["row_version"]})):
        assert res.status_code == 409 and _error(res) == "FAQ_TERMINAL", res.text
    after = _row(faq_id)
    keys = [k for k in before if k.startswith("cancel_")] + ["status", "revision"]
    assert {k: after[k] for k in keys} == {k: before[k] for k in keys}


def test_cancel_edited_before_compares_with_the_first_version(seeded):
    faq_id = seeded["faq_ids"][0]
    edited = _patch(_client(AUTHOR), faq_id, {"answer": GOOD + " "})
    assert edited.status_code == 200
    _patch(_client(AUTHOR), faq_id, {"question": "Phép năm là bao nhiêu?"})
    assert _cancel(_client(AUTHOR), faq_id).status_code == 200
    assert _row(faq_id)["cancel_edited_before"] is True
    manual = _client(AUTHOR).post("/kb/faq", json={
        "question": "Ai duyệt đơn phép?", "answer": GOOD,
        "source_document_id": seeded["document_id"]}).json()["id"]
    assert _cancel(_client(LEAD), manual).status_code == 200
    assert _row(manual)["cancel_edited_before"] is None, "not applicable to a manual FAQ"


def test_a_published_faq_is_removed_not_cancelled(seeded):
    faq_id = seeded["faq_ids"][0]
    _approve(_client(LEAD), faq_id)
    res = _cancel(_client(LEAD), faq_id)
    assert res.status_code == 409 and _error(res) == "NOT_IN_CHAIN"


# ── R-8 · remove ─────────────────────────────────────────────────────────────


def test_level_two_removes_a_published_faq_with_a_reason(seeded, recompute_calls):
    faq_id = seeded["faq_ids"][0]
    _approve(_client(LEAD), faq_id)
    assert _remove(_client(AUTHOR), faq_id).status_code == 403
    assert _remove(_client(LEAD), faq_id, reason="  ").status_code == 422
    res = _remove(_client(LEAD, user="lan"), faq_id, reason="Điều khoản đã bỏ")
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert (row["status"], row["removal_code"], row["removal_note"]) == (
        "retracted", "GO_LE", "Điều khoản đã bỏ")
    last = _journal(faq_id)[-1]
    assert (last["decision"], last["actor"], last["actor_role"]) == ("retracted", "lan", LEAD)
    assert recompute_calls[-1] == seeded["document_id"]
    again = _remove(_client(LEAD), faq_id)
    assert again.status_code == 409 and _error(again) == "FAQ_TERMINAL"


def test_only_a_published_faq_can_be_removed(seeded):
    res = _remove(_client(LEAD), seeded["faq_ids"][0])
    assert res.status_code == 409 and _error(res) == "NOT_PUBLISHED"


# ── R-9 · manual add ─────────────────────────────────────────────────────────


def _add(client: TestClient, document_id: int, answer: str = GOOD, **extra):
    return client.post("/kb/faq", json={"question": "Đơn phép gửi trước mấy ngày?",
                                        "answer": answer, "source_document_id": document_id,
                                        **extra})


def test_manual_add_enters_after_the_creators_level(seeded, recompute_calls):
    by_author = _add(_client(AUTHOR), seeded["document_id"])
    assert by_author.status_code == 200, by_author.text
    row = _row(by_author.json()["id"])
    assert (row["status"], row["approval_stage_id"]) == ("candidate", _chain()[1].id)
    assert (row["origin_kind"], row["source_kind"]) == ("MANUAL_AUTHOR", "TEXT")
    assert row["display_seq"] and row["ai_model_version"] is None
    assert recompute_calls == []
    by_lead = _add(_client(LEAD), seeded["document_id"],
                   answer="Nhân viên gửi đơn trước 3 ngày làm việc.")
    assert by_lead.status_code == 200, by_lead.text
    lead_row = _row(by_lead.json()["id"])
    assert (lead_row["status"], lead_row["origin_kind"]) == ("published", "MANUAL_LEAD")
    assert lead_row["first_decision"] == "published"
    assert lead_row["display_seq"] > row["display_seq"]
    assert _journal(lead_row["id"])[-1]["actor_role"] == LEAD
    assert recompute_calls == [seeded["document_id"]]


@pytest.mark.parametrize("status,lifecycle", [
    ("ocr_review", "ocr_review"), ("processing", None), ("ready", "expired"),
    ("ready", "removed")])
def test_manual_add_needs_a_document_open_for_it(seeded, status, lifecycle):
    _sql("UPDATE kb_document SET status = %s, lifecycle_status = %s WHERE id = %s",
         (status, lifecycle, seeded["document_id"]))
    res = _add(_client(LEAD), seeded["document_id"])
    assert res.status_code == 409, res.text
    assert _error(res) == "DOCUMENT_NOT_ELIGIBLE"


@pytest.mark.parametrize("lifecycle", ["pending_effective", "effective"])
def test_manual_add_is_open_on_pending_and_effective_documents(seeded, lifecycle):
    _sql("UPDATE kb_document SET lifecycle_status = %s WHERE id = %s",
         (lifecycle, seeded["document_id"]))
    assert _add(_client(AUTHOR), seeded["document_id"]).status_code == 200


def test_a_suspected_duplicate_warns_and_never_blocks(seeded):
    first = _add(_client(AUTHOR), seeded["document_id"])
    second = _add(_client(AUTHOR), seeded["document_id"])
    assert first.status_code == second.status_code == 200
    warnings = second.json()["warnings"]
    assert [w["code"] for w in warnings][:1] == ["DUPLICATE_QUESTION"]
    assert warnings[0]["faq_id"] == first.json()["id"]


# ── R-10 / R-10b / D-14 · edits and the grounding gate ───────────────────────


def test_level_two_edits_a_published_faq_in_place(seeded, recompute_calls):
    faq_id = seeded["faq_ids"][0]
    _approve(_client(LEAD), faq_id)
    revision = _row(faq_id)["revision"]
    assert _patch(_client(AUTHOR), faq_id, {"answer": GOOD}).status_code == 403
    res = _patch(_client(LEAD), faq_id, {"answer": GOOD + " (cập nhật)"})
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert row["status"] == "published" and row["answer"].endswith("(cập nhật)")
    assert row["revision"] > revision, "every edit is a new revision"
    assert recompute_calls[-1] == seeded["document_id"]


def test_a_published_edit_that_breaks_a_number_is_blocked_then_overridable(seeded):
    faq_id = seeded["faq_ids"][0]
    _approve(_client(LEAD), faq_id)
    lead = _client(LEAD, user="lan")
    blocked = _patch(lead, faq_id, {"answer": BAD})
    assert blocked.status_code == 422 and _error(blocked) == "GATE_BLOCKED"
    assert "99" in blocked.json()["detail"]["mismatch"]
    assert _row(faq_id)["answer"] != BAD, "the old version keeps serving"
    no_reason = _patch(lead, faq_id, {"answer": BAD, "override_gate": True})
    assert no_reason.status_code == 422 and _error(no_reason) == "VALIDATION_ERROR"
    author = _patch(_client(AUTHOR), faq_id, {
        "answer": BAD, "override_gate": True, "override_reason": "OCR sai số"})
    assert author.status_code == 403
    ok = _patch(lead, faq_id, {
        "answer": BAD, "override_gate": True, "override_reason": "Văn bản OCR đọc sai số"})
    assert ok.status_code == 200, ok.text
    override = _row(faq_id)["gate_override"]
    assert override["by"] == "lan" and override["reason"] == "Văn bản OCR đọc sai số"
    assert override["at"] and "99" in override["verdict"]["detail"]
    decisions = [e["decision"] for e in _journal(faq_id)]
    assert decisions[-1] == "overridden"


def test_level_one_may_never_override(seeded):
    res = _patch(_client(AUTHOR), seeded['faq_ids'][0], {
        "answer": BAD, "override_gate": True, "override_reason": "thử"})
    assert res.status_code == 403 and _error(res) == "OVERRIDE_FORBIDDEN"


def test_a_lead_manual_add_goes_through_the_gate(seeded):
    lead = _client(LEAD)
    blocked = _add(lead, seeded["document_id"], answer=BAD)
    assert blocked.status_code == 422 and _error(blocked) == "GATE_BLOCKED"
    ok = _add(lead, seeded["document_id"], answer=BAD, override_gate=True,
              override_reason="Bảng lương phụ lục chưa OCR")
    assert ok.status_code == 200, ok.text
    assert _row(ok.json()["id"])["gate_override"]["reason"] == "Bảng lương phụ lục chưa OCR"
    author = _add(_client(AUTHOR), seeded["document_id"], answer=BAD, override_gate=True,
                  override_reason="x")
    assert author.status_code == 403 and _error(author) == "OVERRIDE_FORBIDDEN"


def test_a_direct_release_at_mo_runs_the_gate(seeded):
    faq_id = seeded["faq_ids"][0]
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, answer=BAD, answer_spans=[BAD])
        conn.commit()
    blocked = _approve(_client(LEAD), faq_id)
    assert blocked.status_code == 422 and _error(blocked) == "GATE_BLOCKED"
    assert _row(faq_id)["status"] == "candidate"
    ok = _approve(_client(LEAD), faq_id, override_gate=True, override_reason="OCR sai")
    assert ok.status_code == 200 and _row(faq_id)["status"] == "published"
    assert _row(faq_id)["gate_override"]["reason"] == "OCR sai"


# ── R-17 · concurrency ───────────────────────────────────────────────────────


def test_two_people_approving_the_same_faq_one_wins_one_gets_409(seeded):
    faq_id = seeded["faq_ids"][0]
    seen = _row(faq_id)["row_version"]
    first = _approve(_client(AUTHOR, user="an"), faq_id, row_version=seen)
    second = _approve(_client(LEAD, user="binh"), faq_id, row_version=seen)
    assert first.status_code == 200, first.text
    assert second.status_code == 409, second.text
    body = second.json()["detail"]
    assert body["code"] == "STALE_VERSION" and body["edited_by"] == "an"
    assert body["updated_at"] and "an" in body["message_vi"]
    assert _row(faq_id)["approval_stage_id"] == _chain()[1].id


def test_edit_without_row_version_is_refused_without_a_write(seeded):
    faq_id = seeded["faq_ids"][0]
    before = _row(faq_id)
    res = _client(AUTHOR).patch(f"/kb/faq/{faq_id}", json={"answer": GOOD})
    assert res.status_code == 422, res.text
    assert "row_version" in res.text
    after = _row(faq_id)
    assert (after["row_version"], after["answer"]) == (before["row_version"], before["answer"])


def test_a_stale_edit_or_cancel_is_refused(seeded):
    faq_id = seeded["faq_ids"][0]
    stale = _row(faq_id)["row_version"]
    assert _patch(_client(AUTHOR), faq_id, {"answer": GOOD}).status_code == 200
    res = _patch(_client(AUTHOR), faq_id, {"answer": GOOD, "row_version": stale})
    assert res.status_code == 409 and _error(res) == "STALE_VERSION"
    res = _client(AUTHOR).post(f"/kb/faq/{faq_id}/cancel",
                               json={"reason_code": "THIEU_Y", "row_version": stale})
    assert res.status_code == 409 and _row(faq_id)["status"] == "candidate"


# ── D-2 · the real serving gate is called inside the transaction ─────────────


def test_decisions_run_the_real_serving_gate(seeded):
    """Against the REAL ``serving_gate.recompute`` (S2-C): skipped while it is a stub."""
    with kb_connection() as conn:
        try:
            serving_gate.recompute(conn, TENANT, seeded["document_id"])
        except NotImplementedError:
            pytest.skip("serving_gate.recompute not implemented yet (T-3)")
        conn.rollback()
    _sql("UPDATE kb_document SET lifecycle_status = 'effective' WHERE id = %s",
         (seeded["document_id"],))
    for faq_id in seeded["faq_ids"]:
        assert _approve(_client(LEAD), faq_id).status_code == 200
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT serving FROM kb_document WHERE id = %s", (seeded["document_id"],))
        assert cur.fetchone()["serving"] is True, "every active FAQ approved ⇒ serving (3.1)"
    assert _remove(_client(LEAD), seeded["faq_ids"][0]).status_code == 200


def test_the_delete_route_does_not_exist(seeded):
    res = _client(LEAD).delete(f"/kb/faq/{seeded['faq_ids'][0]}")
    assert res.status_code in (404, 405)
    assert faq_approval.CODE_SEND_BACK_DISABLED == "SEND_BACK_DISABLED"
