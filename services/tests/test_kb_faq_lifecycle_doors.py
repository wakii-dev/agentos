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
    AF_ROLE, LEAD, OPERATOR, TENANT, _af_only_chain, _category_id, _chain, _document,
    _faq as _af_faq, _stage,
)
from .test_kb_approval_chain_category import _client as _category_client
from ._kb_faq_support import no_chain, rv as _rv
from .test_kb_faq_approval import _client, _faq, _walk_chain, seeded  # noqa: F401


def test_editing_a_category_pending_faq_needs_the_category_steps_role():
    """The AF category has a chain of its OWN (the floor's steps archived for it), so
    the floor's level-1 role holds no step there and is refused — judged by the row's
    category chain, never the floor's (skip-ahead, D-4, only reaches LATER steps of
    the SAME chain)."""
    af = _category_id()
    _af_only_chain(af)
    _stage(stage_key="af-draft", role=AF_ROLE, ord_=1, category_id=af)
    faq_id = _af_faq(_document(category_id=af))

    res = _category_client(OPERATOR).patch(f"/kb/faq/{faq_id}",
                                           json={"row_version": _rv(faq_id),
                                                 "question": "Phép năm mấy ngày?"})

    assert res.status_code == 403, res.text
    assert res.json()["detail"]["required_role"] == AF_ROLE
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row is not None and row["question"] == "Nghỉ phép năm mấy ngày?"


def test_restore_cannot_publish_a_row_waiting_in_its_category_chain():
    af = _category_id()
    _af_only_chain(af)
    # The tenant's floor is archived too: only the AF category has a chain.
    for step in _chain(None):
        _stage(stage_key=step.stage_key, role=step.role, ord_=step.ord, status="archived")
    _stage(stage_key="af-draft", role=AF_ROLE, ord_=1, category_id=af)
    faq_id = _af_faq(_document(category_id=af))

    res = _category_client(OPERATOR).post(f"/kb/faq/{faq_id}/restore",
                                          json={"row_version": _rv(faq_id)})

    assert res.status_code == 409, res.text   # v2 R-34: no restore under any chain
    assert res.json()["detail"]["error"] == "RESTORE_DISABLED"
    with kb_connection() as conn:
        row = faq_store.get_faq(conn, TENANT, faq_id)
    assert row is not None and row["status"] == faq_store.STATUS_CANDIDATE


def test_acknowledge_clears_the_flag_and_never_republishes(seeded):  # noqa: F811
    """A pre-lifecycle retraction (the internal soft retract, no removal code) flagged
    "cần xem lại": the final stage acknowledges it — the flag clears, the status stays."""
    from services.api import _kb_faq_db

    faq_id = seeded["faq_ids"][0]
    _walk_chain(faq_id)
    no_chain()   # v2 R-34: acknowledge is kept for a tenant WITHOUT a chain
    with kb_connection() as conn:
        _kb_faq_db.retract(conn, TENANT, faq_id, actor="system", reason="nguồn đổi")
        faq_store.update_faq(conn, TENANT, faq_id, needs_review=True,
                             needs_review_reason="source_changed")
        conn.commit()

    res = _client(LEAD).post(f"/kb/faq/{faq_id}/acknowledge", json={"row_version": _rv(faq_id)})

    assert res.status_code == 200, res.text
    row = _faq(faq_id)
    assert row["needs_review"] is False
    assert row["status"] == "retracted", "the way back into T1 is restore, not acknowledge"


# ── four-eyes (T-22 pass 2): nobody passes forward content they wrote ─────────


def test_at_a_no_self_edit_step_the_editor_cannot_approve_what_they_wrote(seeded):  # noqa: F811
    """Red when ``assert_four_eyes`` is dropped from ``faq_approval.approve``: the
    holder of a step would release its own text unreviewed.

    Four-eyes is per-step DATA, default ``off`` (spec kb-faq-admin-restore R-9,
    OQ-1 (b)), so the chain opts in first. Since D-4 a hand-added FAQ enters AFTER its
    creator's step (entry-by-creator), so "content they wrote" at a step is an EDIT made
    there: the level-2 lead rewrites an FAQ waiting at Chờ duyệt, then may not release
    it; another lead may."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_approval_stage SET sod_mode = 'no_self_edit' "
                    "WHERE tenant_id IS NULL")
        conn.commit()
    faq_id = seeded["faq_ids"][0]
    assert _client(OPERATOR).post(f"/kb/approval/faq/{faq_id}/approve",
                                  json={"row_version": _rv(faq_id)}).status_code == 200          # → Chờ duyệt
    editor = _client(LEAD)
    edited = editor.patch(f"/kb/faq/{faq_id}",
                          json={"row_version": _rv(faq_id),
                                "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm."})
    assert edited.status_code == 200, edited.text

    res = editor.post(f"/kb/approval/faq/{faq_id}/approve", json={"row_version": _rv(faq_id)})
    assert res.status_code == 403, res.text
    assert res.json()["detail"]["error"] == "FORBIDDEN_SELF_APPROVAL"
    assert _faq(faq_id)["status"] == faq_store.STATUS_CANDIDATE

    # Somebody else holding the step's role may decide it (kb.lead ≡ hr.lead, D-3).
    res = _client("kb.lead").post(f"/kb/approval/faq/{faq_id}/approve",
                                  json={"row_version": _rv(faq_id)})
    assert res.status_code == 200, res.text
    assert _faq(faq_id)["status"] == faq_store.STATUS_PUBLISHED
