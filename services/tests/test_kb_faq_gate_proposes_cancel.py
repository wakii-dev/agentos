"""#2769 (HR feedback 4.5): the publish gate PROPOSES a cancel, HR decides.

A generated FAQ the gate refused used to be written ``rejected`` — shown as "Huỷ" with no
canceller and no reason code (R-7 makes both mandatory), and under a chain with no
button at all, before anyone in HR had seen it. Under a chain it now:

* waits at the chain's first step (Mở) flagged "Đề xuất huỷ" + the gate's reason, and is
  never served (``needs_review`` + no embedding);
* is cancelled by a person with a reason code (R-7) — final, a re-run leaves it alone —
  or released: releasing it IS overriding the gate, so the final stage needs a reason
  (D-14), whatever the reason was;
* an edit is judged on its NEW text: the gate passes it ⇒ the proposal ends; unchanged
  wording ⇒ replayed; a final-stage edit with an override decides it (no second override);
* is never carried past the gate by a per-document release (decided one by one).

A tenant with no chain keeps ``rejected``, shown "Cổng chặn" (``blocked``), never "Huỷ".
The ONE marker is ``needs_review_reason = gate_cancel:<reason>`` (review of !1134).
Real Postgres + HTTP.
"""

from __future__ import annotations

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_gate as gate
from services.runtime.knowledge import faq_gate_proposal as proposal_rules
from services.runtime.knowledge import faq_gen, faq_publish, faq_store
from services.runtime.knowledge.faq_gate import load_document, load_sections

from ._kb_identity import fake_idp  # noqa: F401 - autouse fixture
from .test_kb_faq_approval import TENANT, _chain, _ingest, _journal
from .test_kb_faq_governance import AUTHOR, LEAD, _approve, _cancel, _client, _error, _patch, _row

NOT_IN_SOURCE = "Nhân viên được nghỉ 30 ngày phép mỗi năm."
FIXED = "Nhân viên được nghỉ 12 ngày phép mỗi năm."


def _leave_section(sections: dict) -> int:
    return next(o for o, s in sections.items() if FIXED in s["text"])


def _refused(document_id: int, *, expect_refused: bool = True) -> int:
    """Run the REAL publish gate on one forged proposal whose span is not in the source."""
    with kb_connection() as conn:
        doc = load_document(conn, TENANT, document_id)
        sections = load_sections(conn, TENANT, document_id, doc["content"])
        first = _leave_section(sections)
        forged = faq_gen.DerivedProposals(
            faqs=(
                faq_gen.FaqProposal(
                    section_ord=int(first),
                    question="Nhân viên được nghỉ phép bao nhiêu ngày mỗi năm?",
                    answer_spans=(NOT_IN_SOURCE,),
                ),
            )
        )
        report = faq_publish.publish_derived(conn, TENANT, document_id, forged, actor="test")
        conn.commit()
    if not expect_refused:
        return 0
    assert report.rejected_faq_ids, report.as_dict()
    return int(report.rejected_faq_ids[0])


def _listed(client, faq_id: int) -> dict:
    res = client.get("/kb/faq", params={"q": str(faq_id)})
    assert res.status_code == 200, res.text
    return next(r for r in res.json()["faq"] if r["id"] == faq_id)


def test_a_refused_proposal_waits_at_mo_as_a_proposed_cancel_and_is_not_served():
    faq_id = _refused(_ingest())
    row = _row(faq_id)
    assert (row["status"], row["approval_stage_id"]) == ("candidate", _chain()[0].id)
    assert row["needs_review"] is True
    assert row["needs_review_reason"] == proposal_rules.MARKER + gate.REASON_ANSWER_NOT_VERBATIM
    assert not row["has_embedding"], "a refused proposal must stay unservable"
    assert row["cancel_reason_code"] is None, "nobody cancelled it"

    listed = _listed(_client(AUTHOR), faq_id)
    assert listed["review_state"] == "open"
    assert listed["cancel_proposal"]["reason"] == gate.REASON_ANSWER_NOT_VERBATIM
    assert listed["cancel_proposal"]["kind"] == proposal_rules.KIND_PROPOSED
    assert listed["cancel_proposal"]["detail"]
    assert {"edit", "approve", "cancel"} <= set(listed["allowed_actions"])
    detail = _client(AUTHOR).get(f"/kb/faq/{faq_id}").json()
    assert detail["cancel_proposal"] == listed["cancel_proposal"]
    log = [e for e in _journal(faq_id) if e["decision"] == "rejected"]
    assert log and "đề xuất huỷ" in log[-1]["detail"]


def test_hr_cancels_the_proposal_with_a_reason_code():
    faq_id = _refused(_ingest())
    res = _cancel(_client(AUTHOR), faq_id, code="SAI_NOI_DUNG")
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert (row["status"], row["cancel_reason_code"]) == ("rejected", "SAI_NOI_DUNG")
    assert _listed(_client(LEAD), faq_id)["cancel_by"] == "AUTHOR"


def test_the_final_release_is_an_override_with_a_reason_then_serves():
    faq_id = _refused(_ingest())
    passed = _approve(_client(AUTHOR), faq_id)
    assert passed.status_code == 200, passed.text
    assert _row(faq_id)["approval_stage_id"] == _chain()[1].id, "level 1 passed it on"
    assert _row(faq_id)["needs_review"] is True, "still the gate's proposal"

    lead = _client(LEAD, user="lan")
    blocked = _approve(lead, faq_id)
    assert blocked.status_code == 422 and _error(blocked) == "GATE_BLOCKED", blocked.text
    assert _row(faq_id)["status"] == "candidate"
    ok = _approve(lead, faq_id, override_gate=True, override_reason="Bản giấy ghi 30 ngày")
    assert ok.status_code == 200, ok.text
    row = _row(faq_id)
    assert row["status"] == "published" and row["has_embedding"]
    assert row["needs_review"] is False and row["gate_override"]["reason"].startswith("Bản giấy")
    assert _listed(lead, faq_id)["cancel_proposal"] is None
    assert _scopes(faq_id), "released with the document's applicability"


def test_an_edit_that_leaves_the_wording_keeps_the_proposal_and_the_release_replays_it():
    """Unchanged question + answer: nothing answered the gate, so its refusal stands."""
    faq_id = _refused(_ingest())
    res = _patch(_client(AUTHOR), faq_id, {"paraphrases": ["phép năm bao nhiêu ngày"]})
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert (row["status"], row["needs_review"]) == ("candidate", True)
    assert _listed(_client(AUTHOR), faq_id)["cancel_proposal"]["reason"] == (
        gate.REASON_ANSWER_NOT_VERBATIM)
    still_wrong = _patch(_client(AUTHOR), faq_id, {"answer": "Nghỉ 31 ngày."})
    assert still_wrong.status_code == 422 and _error(still_wrong) == "GATE_BLOCKED"
    assert _approve(_client(AUTHOR), faq_id).status_code == 200
    lead = _client(LEAD, user="lan")
    assert _error(_approve(lead, faq_id)) == "GATE_BLOCKED", "the release is the decision"
    ok = _approve(lead, faq_id, override_gate=True, override_reason="Bản giấy ghi 30 ngày")
    assert ok.status_code == 200 and _row(faq_id)["status"] == "published"


def test_an_answer_edit_the_gate_now_passes_ends_the_proposal():
    """HR corrected the answer: the gate re-judges the NEW text, and a pass is an answer
    to its objection — the final stage releases it like any FAQ, no override."""
    faq_id = _refused(_ingest())
    res = _patch(_client(AUTHOR), faq_id, {"answer": FIXED})
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert (row["answer"], row["needs_review"], row["needs_review_reason"]) == (FIXED, False, None)
    assert _listed(_client(AUTHOR), faq_id)["cancel_proposal"] is None
    assert _approve(_client(AUTHOR), faq_id).status_code == 200
    ok = _approve(_client(LEAD, user="lan"), faq_id)
    assert ok.status_code == 200, ok.text
    row = _row(faq_id)
    assert row["status"] == "published" and not row.get("gate_override")


def test_a_final_stage_edit_with_override_on_a_flagged_row_needs_no_second_override():
    """!1086 lets Cấp 2 override on an edit; that recorded override IS the decision on
    the proposal, so the approve that follows must not demand another one."""
    faq_id = _refused(_ingest())
    assert _approve(_client(AUTHOR), faq_id).status_code == 200
    lead = _client(LEAD, user="lan")
    res = _patch(lead, faq_id, {"paraphrases": ["phép năm bao nhiêu ngày"],
                                "override_gate": True, "override_reason": "Bản giấy ghi 30 ngày"})
    assert res.status_code == 200, res.text
    row = _row(faq_id)
    assert row["needs_review"] is False and row["gate_override"]["reason"].startswith("Bản giấy")
    assert row["gate_override"]["verdict"]["reason"] == gate.REASON_ANSWER_NOT_VERBATIM
    ok = _approve(lead, faq_id)
    assert ok.status_code == 200, ok.text
    assert _row(faq_id)["status"] == "published"


def test_a_cancel_by_hr_is_final_even_when_the_gate_refuses_again():
    document_id = _ingest()
    faq_id = _refused(document_id)
    assert _cancel(_client(AUTHOR), faq_id).status_code == 200
    again = _refused(document_id)
    assert again == faq_id, "the same proposal is re-found by its section"
    row = _row(faq_id)
    assert (row["status"], row["cancel_reason_code"]) == ("rejected", "SAI_NOI_DUNG")
    assert _listed(_client(LEAD), faq_id)["review_state"] == "cancelled"


def test_the_release_replays_any_refusal_even_one_the_spans_would_pass():
    flagged = {
        "id": 2,
        "status": "candidate",
        "needs_review": True,
        "needs_review_reason": proposal_rules.MARKER + gate.REASON_ANSWER_HEADING_ONLY,
        "reject_reason": f"{gate.REASON_ANSWER_HEADING_ONLY}: đáp án chỉ là tiêu đề",
    }

    def spans_pass(_row):
        return gate.GateOutcome(True)

    verdict = proposal_rules.release_verdict(flagged, spans_pass)
    assert verdict is not None and not verdict.ok
    assert verdict.reason == gate.REASON_ANSWER_HEADING_ONLY
    assert "đáp án chỉ là tiêu đề" in verdict.detail
    assert proposal_rules.release_verdict({**flagged, "needs_review": False}, spans_pass).ok
    assert proposal_rules.release_verdict({**flagged, "needs_review": False}, None) is None


def test_a_per_document_step_leaves_a_proposed_cancel_to_be_decided_alone():
    from services.runtime.knowledge.approval_chain import Stage
    from services.runtime.knowledge.faq_actions import allowed_actions

    flagged = {
        "id": 2,
        "status": "candidate",
        "approval_stage_id": 2,
        "needs_review": True,
        "needs_review_reason": proposal_rules.MARKER + "answer_not_verbatim",
        "reject_reason": "answer_not_verbatim: x",
    }
    assert proposal_rules.held_back(flagged, True) and not proposal_rules.held_back(flagged, False)
    level_1 = Stage(1, "lvl1", "Cấp 1", "kb.author", "per_question", True, 1)
    level_2 = Stage(2, "lvl2", "Cấp 2", "kb.lead", "per_document", True, 2)
    actions = allowed_actions(flagged, (level_1, level_2), ("kb.lead",), is_editor=True)
    assert {"approve", "override_gate"} <= set(actions), "decided one by one"
    plain = {**flagged, "needs_review": False}
    assert "approve" not in allowed_actions(plain, (level_1, level_2), ("kb.lead",), is_editor=True)
    # A flag another check owns (source changed, rebind, regen) overwrote the marker: not a
    # proposal any more — even with the gate's old ``reject_reason`` still on the row.
    other = {**flagged, "needs_review_reason": "source_changed"}
    assert proposal_rules.proposal_of(other) is None and proposal_rules.cleared_fields(other) == {}
    assert not proposal_rules.held_back(other, True)


def _scopes(faq_id: int) -> list[int]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT scope_id FROM kb_applicability WHERE tenant_id = %s "
            "AND subject_kind = 'faq' AND subject_id = %s ORDER BY scope_id",
            (TENANT, faq_id),
        )
        return [int(r["scope_id"]) for r in cur.fetchall()]


def test_a_proposal_is_bound_and_scoped_like_its_siblings():
    document_id = _ingest()
    faq_id = _refused(document_id)
    row = _row(faq_id)
    assert row["section_id"] and row["section_ord"] is not None
    assert row["source_content_hash"]
    with kb_connection() as conn:
        doc_scopes = sorted(int(s) for s in load_document(conn, TENANT, document_id)["scope_ids"])
    assert _scopes(faq_id) == doc_scopes, "released later, it must serve where siblings serve"


def test_a_re_run_never_sends_a_waiting_proposal_back_to_mo():
    document_id = _ingest()
    faq_id = _refused(document_id)
    assert _refused(document_id) == faq_id, "an untouched proposal: journal line only"
    assert _row(faq_id)["revision"] == 1
    assert _approve(_client(AUTHOR), faq_id).status_code == 200
    before = _row(faq_id)
    assert before["approval_stage_id"] == _chain()[1].id
    _refused(document_id, expect_refused=False)  # a human acted on it ⇒ protected
    after = _row(faq_id)
    assert (after["approval_stage_id"], after["revision"]) == (
        before["approval_stage_id"],
        before["revision"],
    ), "Cấp 1's pass-on is kept, nothing rewritten"


def _derive(document_id: int, question: str, span: str) -> faq_publish.gate.GateReport:
    with kb_connection() as conn:
        doc = load_document(conn, TENANT, document_id)
        sections = load_sections(conn, TENANT, document_id, doc["content"])
        ord_ = next(o for o, s in sections.items() if span in s["text"])
        proposals = faq_gen.DerivedProposals(
            faqs=(faq_gen.FaqProposal(section_ord=ord_, question=question, answer_spans=(span,)),)
        )
        report = faq_publish.publish_derived(conn, TENANT, document_id, proposals, actor="test")
        conn.commit()
    return report


def test_a_conflict_flags_the_waiting_faq_on_the_new_side_too():
    """Same question, same scope, different answer: the published rival is retracted and
    the waiting FAQ of the new document must not slip through unflagged ("chặn cả hai")."""
    question = "Nhân viên được nghỉ phép bao nhiêu ngày mỗi năm?"
    other = "Nhân viên được nghỉ 14 ngày phép mỗi năm."
    newer = _ingest(
        f"Quy định QĐ-2026-900 về nghỉ phép.\nĐiều 2. Nghỉ phép\n{other}\n", doc_code="QĐ-2026-900"
    )
    first = _derive(newer, question, other)
    waiting_id = first.published_faq_ids[0]
    stage = _row(waiting_id)["approval_stage_id"]
    rival = _client(LEAD).post(
        "/kb/faq", json={"question": question, "answer": FIXED, "source_document_id": _ingest()}
    )
    assert rival.status_code == 200 and rival.json()["status"] == "published", rival.text

    again = _derive(newer, question, other)
    assert waiting_id in again.rejected_faq_ids and again.conflict_ids
    row = _row(waiting_id)
    assert (row["status"], row["approval_stage_id"], row["answer"]) == ("candidate", stage, other)
    assert row["needs_review"] is True
    assert row["needs_review_reason"] == proposal_rules.MARKER + gate.REASON_CONFLICT
    assert not row["has_embedding"]
    assert _approve(_client(AUTHOR), waiting_id).status_code == 200
    assert _error(_approve(_client(LEAD, user="lan"), waiting_id)) == "GATE_BLOCKED"


def test_a_proposal_with_no_source_section_stays_quarantined():
    document_id = _ingest()
    forged = faq_gen.DerivedProposals(
        faqs=(
            faq_gen.FaqProposal(
                section_ord=999, question="Câu hỏi không có mục nguồn?", answer_spans=(FIXED,)
            ),
        )
    )
    with kb_connection() as conn:
        report = faq_publish.publish_derived(conn, TENANT, document_id, forged, actor="test")
        conn.commit()
    row = _row(report.rejected_faq_ids[0])
    assert (row["status"], row["needs_review"]) == ("rejected", False)
    assert row["reject_reason"].startswith(gate.REASON_SECTION_MISSING)
    _assert_blocked(row["id"], gate.REASON_SECTION_MISSING)


def _assert_blocked(faq_id: int, reason: str) -> None:
    """Nobody cancelled it: shown "Cổng chặn" with the gate's reason, never "Huỷ"."""
    listed = _listed(_client(LEAD), faq_id)
    assert listed["review_state"] == "blocked", listed
    assert (listed["cancel_proposal"]["kind"], listed["cancel_proposal"]["reason"]) == (
        proposal_rules.KIND_BLOCKED, reason)
    assert listed["cancel_reason_code"] is None


def test_the_seed_loader_never_decides_a_proposal():
    from services.runtime.knowledge.approval_seed import release_through_chain

    document_id = _ingest()
    faq_id = _refused(document_id)
    with kb_connection() as conn:
        released = release_through_chain(conn, TENANT, document_id, [faq_id], actor="pack")
        conn.commit()
    assert released == [] and _row(faq_id)["approval_stage_id"] == _chain()[0].id


def test_without_a_chain_the_refused_proposal_stays_quarantined_as_before():
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_approval_stage SET status = 'archived'")
        conn.commit()
    faq_id = _refused(_ingest())
    row = _row(faq_id)
    assert (row["status"], row["needs_review"]) == ("rejected", False)
    assert row["reject_reason"].startswith(gate.REASON_ANSWER_NOT_VERBATIM)
    _assert_blocked(faq_id, gate.REASON_ANSWER_NOT_VERBATIM)


def test_a_regenerated_answer_that_passes_drops_the_proposal():
    document_id = _ingest()
    faq_id = _refused(document_id)
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
        doc = load_document(conn, TENANT, document_id)
        sections = load_sections(conn, TENANT, document_id, doc["content"])
        fixed = faq_gen.DerivedProposals(
            faqs=(
                faq_gen.FaqProposal(
                    section_ord=_leave_section(sections),
                    question=row["question"],
                    answer_spans=(FIXED,),
                ),
            )
        )
        faq_publish.publish_derived(conn, TENANT, document_id, fixed, actor="test")
        conn.commit()
    row = _row(faq_id)
    assert row["needs_review"] is False and row["has_embedding"]
    assert row["status"] == "candidate"


def test_a_per_document_release_with_only_proposals_left_says_so():
    """P3: every waiting row held back ⇒ its own code, not "nothing pending"."""
    from services.runtime.knowledge import faq_approval

    from .test_kb_faq_approval import LEAD_STEP, _as, _override_stage

    _override_stage(LEAD_STEP, granularity="per_document")
    document_id = _ingest()
    faq_id = _refused(document_id)
    assert _approve(_client(AUTHOR), faq_id).status_code == 200
    with kb_connection() as conn:
        try:
            faq_approval.approve_document(conn, TENANT, document_id, actor="lan",
                                          roles=_as(LEAD), stage_key=LEAD_STEP)
        except faq_approval.ChainStateError as exc:
            assert exc.code == proposal_rules.CODE_ONLY_PROPOSALS, exc
        else:
            raise AssertionError("a release that moved nothing must refuse")
