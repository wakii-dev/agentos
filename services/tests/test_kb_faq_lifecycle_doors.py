"""TD-0710 — the FAQ lifecycle doors judge a row by ITS OWN category chain.

``PATCH /kb/faq/{id}``, ``restore`` and ``acknowledge`` used the tolerant,
tenant-wide FLOOR chain (``load_chain(conn, tenant)``) while every verdict
(``approve`` / ``reject`` / ``request_changes``) uses the row's category chain
(``faq_approval.chain_for_row``). Two consequences, each pinned red-when-reverted:

* a category step's ``role`` was replaced by the floor step's: an HR operator could
  rewrite finance content waiting at the finance step;
* with no floor chain at all, a row waiting in its category chain looked "not
  pending", so ``restore`` became a publish door that skipped the chain.

And ``acknowledge`` clears the "cần xem lại" flag only — it must not write
``published`` (that made it a second way back into T1 for a retracted row, without
the source-live and rival checks ``restore`` runs).

Helpers come from the two suites that own the fixtures (both are at the test LOC
budget, hence a new file).
"""
from __future__ import annotations

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_store

from .test_kb_approval_chain_category import (
    AF_ROLE, OPERATOR, TENANT, _af_only_chain, _category_id, _document,
    _faq as _af_faq, _stage,
)
from .test_kb_approval_chain_category import _client as _category_client
from .test_kb_faq_approval import _client, _faq, _walk_chain, seeded  # noqa: F401


def test_editing_a_category_pending_faq_needs_the_category_steps_role():
    af = _category_id()
    _stage(stage_key="draft-review", role=AF_ROLE, ord_=1, category_id=af)
    faq_id = _af_faq(_document(category_id=af))

    res = _category_client(OPERATOR).patch(f"/kb/faq/{faq_id}",
                                           json={"question": "Phép năm mấy ngày?"})

    assert res.status_code == 403, res.text
    assert res.json()["detail"]["required_role"] == AF_ROLE
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row is not None and row["question"] == "Nghỉ phép năm mấy ngày?"


def test_restore_cannot_publish_a_row_waiting_in_its_category_chain():
    af = _category_id()
    _af_only_chain(af)
    # The tenant's floor is archived too: only the AF category has a chain.
    for key, ord_ in (("draft-review", 10), ("lead-review", 20), ("director-release", 30)):
        _stage(stage_key=key, role=OPERATOR, ord_=ord_, status="archived")
    _stage(stage_key="af-draft", role=AF_ROLE, ord_=1, category_id=af)
    faq_id = _af_faq(_document(category_id=af))

    res = _category_client(OPERATOR).post(f"/kb/faq/{faq_id}/restore")

    assert res.status_code == 409, res.text
    assert res.json()["detail"]["error"] == "INVALID_TRANSITION"
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row is not None and row["status"] == faq_store.STATUS_CANDIDATE


def test_acknowledge_clears_the_flag_and_never_republishes(seeded):  # noqa: F811
    faq_id = seeded["faq_ids"][0]
    _walk_chain(faq_id)
    client = _client(OPERATOR)
    assert client.post(f"/kb/faq/{faq_id}/retract", json={}).status_code == 200
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, needs_review=True,
                             needs_review_reason="source_changed")
        conn.commit()

    res = client.post(f"/kb/faq/{faq_id}/acknowledge")

    assert res.status_code == 200, res.text
    row = _faq(faq_id)
    assert row["needs_review"] is False
    assert row["status"] == "retracted", "the way back into T1 is restore, not acknowledge"


# ── four-eyes (T-22 pass 2): nobody passes forward content they wrote ─────────


def _manual_faq(client, document_id: int, question: str) -> int:
    created = client.post("/kb/faq", json={
        "question": question, "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
        "source_document_id": document_id})
    assert created.status_code == 200, created.text
    return int(created.json()["id"])


def test_at_a_no_self_edit_step_the_author_cannot_approve_their_own_faq(seeded):  # noqa: F811
    """Red when ``assert_four_eyes`` is dropped from ``faq_approval.approve``: the
    stage role (or ``platform.admin``) would release its own text unreviewed.

    Four-eyes is per-step DATA, default ``off`` (spec kb-faq-admin-restore R-9,
    OQ-1 (b)), so the chain opts in first — the rule pinned here is the opt-in one."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_approval_stage SET sod_mode = 'no_self_edit' "
                    "WHERE tenant_id IS NULL")
        conn.commit()
    for roles in ((OPERATOR,), ("platform.admin",)):
        author = _client(*roles)
        faq_id = _manual_faq(author, seeded["document_id"],
                             f"Phép năm bao nhiêu ngày ({roles[0]})?")
        assert _faq(faq_id)["status"] == faq_store.STATUS_CANDIDATE

        res = author.post(f"/kb/approval/faq/{faq_id}/approve", json={})
        assert res.status_code == 403, res.text
        assert res.json()["detail"]["error"] == "FORBIDDEN_SELF_APPROVAL"
        assert _faq(faq_id)["approval_stage_id"] is not None

        # Somebody else holding the step's role may decide it.
        other = _client(OPERATOR, tenant=TENANT) if roles[0] != OPERATOR else \
            _client("platform.admin")
        res = other.post(f"/kb/approval/faq/{faq_id}/approve", json={})
        assert res.status_code == 200, res.text
