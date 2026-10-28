"""Spec kb-doc-faq-lifecycle T-4 / R-11, R-22: Văn bản thay thế (UC8, BR-09, BR-10) and
layer-1 duplicate warnings (BR-11).

Every row of the business doc's §7 edge-case table is one test below (marked "§7 row
N"), plus the BR-09 preconditions, confirm / reject, deferred cutover by event and by
the daily job, and a full rollback when the cutover fails half-way.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import doc_lifecycle as lc
from services.runtime.knowledge import replacement, serving_gate
from services.tests._kb_doc_fixtures import TENANT, today
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    AUTHOR, LEAD, LEAD_ROLES, AUTHOR_ROLES, doc, faq, faq_row, ingest, people, recompute,
    run, serving_doc, set_state, sql, version,
)


def _confirm(new: int, user: str = LEAD, roles=None) -> dict:
    return run(replacement.confirm, TENANT, new, actor=user, roles=roles or LEAD_ROLES,
               row_version=version(new))


def _reject(new: int, reason: str = "không đúng văn bản") -> dict:
    return run(replacement.reject, TENANT, new, actor=LEAD, roles=LEAD_ROLES,
               row_version=version(new), reason=reason)


def _ready_replacement(old: int, **kwargs) -> tuple[int, int]:
    """A replacement of ``old`` with one approved FAQ (ready to be confirmed)."""
    new = ingest(supersedes_id=old, **kwargs)
    return new, faq(new)


# ── BR-09 preconditions · layer 1 ────────────────────────────────────────────


def test_target_must_be_pending_or_effective_and_alone(people):
    old, _ = serving_doc()
    run(replacement.validate_target, TENANT, old)
    ingest(supersedes_id=old)
    with pytest.raises(lc.InvalidTransition) as err:
        run(replacement.validate_target, TENANT, old)
    assert err.value.code == "REPLACEMENT_IN_PROGRESS"
    ended = ingest()
    set_state(ended, "expired")
    with pytest.raises(lc.InvalidTransition) as err:
        run(replacement.validate_target, TENANT, ended)
    assert err.value.code == "REPLACE_TARGET_STATE"


def test_layer_one_warns_on_same_file_or_code_and_skips_the_replaced(people):
    from services.api._kb_docs_db import get_document

    old, _ = serving_doc(doc_code="QĐ-DUP-1")
    twin = ingest(doc_code="QĐ-DUP-2")
    content = doc(twin)["content"]
    same_file = ingest(doc_code="QĐ-DUP-3", body=content)
    same_code = ingest(doc_code=" QĐ-DUP-1 ")
    replacing = ingest(doc_code="QĐ-DUP-1", supersedes_id=old)
    with kb_connection() as conn:
        file_hits = get_document(conn, TENANT, same_file)["duplicate_warnings"]
        code_hits = get_document(conn, TENANT, same_code)["duplicate_warnings"]
        replace_hits = get_document(conn, TENANT, replacing)["duplicate_warnings"]
    assert [(h["document_id"], h["match"]) for h in file_hits] == [(twin, ["same_file"])]
    assert {h["document_id"] for h in code_hits} == {old, replacing}
    assert all(h["suggest_replacement"] for h in code_hits)
    assert old not in {h["document_id"] for h in replace_hits}, "BR-11: replaced excluded"
    assert doc(same_file)["lifecycle_status"] == "effective", "a warning, never a block"


def test_ended_documents_are_not_duplicates(people):
    old = ingest(doc_code="QĐ-END-1")
    set_state(old, "removed")
    new = ingest(doc_code="QĐ-END-1")
    assert run(replacement.warnings_for, TENANT, new) == []


# ── confirm ──────────────────────────────────────────────────────────────────


def test_confirm_is_lead_only_and_needs_every_active_faq_approved(people):
    old, _ = serving_doc()
    new = ingest(supersedes_id=old)
    pending = faq(new, "candidate")
    with pytest.raises(PermissionError):
        _confirm(new, AUTHOR, AUTHOR_ROLES)
    with pytest.raises(lc.InvalidTransition) as err:
        _confirm(new)
    assert err.value.code == "REPLACEMENT_NOT_READY"
    sql("UPDATE kb_faq SET status = 'published' WHERE id = %s", (pending,))
    assert _confirm(new)["outcome"] == "cut_over"
    with pytest.raises(lc.InvalidTransition) as err:
        _confirm(new)
    assert err.value.code in ("ALREADY_CONFIRMED", "DOCUMENT_TERMINAL")


def test_confirm_cuts_over_in_one_go(people):
    old, old_faq = serving_doc()
    new, new_faq = _ready_replacement(old)
    out = _confirm(new)
    assert out["outcome"] == "cut_over" and out["new_serving"] is True
    assert (doc(old)["lifecycle_status"], doc(old)["serving"]) == ("superseded", False)
    assert faq_row(old_faq)["removal_code"] == "CASCADE_THAY_THE"
    assert (doc(new)["serving"], doc(new)["replace_confirmed"]) == (True, True)
    assert faq_row(new_faq)["status"] == "published"


def test_old_not_serving_is_cut_over_even_if_new_is_pending(people):
    old = ingest()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=5))
    out = _confirm(new)
    assert out["outcome"] == "cut_over" and out["new_serving"] is False
    assert doc(old)["lifecycle_status"] == "superseded"


def test_cutover_failure_rolls_everything_back(people, monkeypatch):
    old, old_faq = serving_doc()
    new, _ = _ready_replacement(old)
    real = serving_gate.recompute
    calls = {"n": 0}

    def flaky(conn, tenant, document_id):
        state = real(conn, tenant, document_id)
        if int(document_id) == new:
            calls["n"] += 1
            if calls["n"] == 2:   # the recompute INSIDE the cutover, after old was cut
                raise RuntimeError("injected failure mid-cutover")
        return state

    monkeypatch.setattr(serving_gate, "recompute", flaky)
    with pytest.raises(RuntimeError):
        _confirm(new)
    monkeypatch.setattr(serving_gate, "recompute", real)
    assert (doc(old)["lifecycle_status"], doc(old)["serving"]) == ("effective", True)
    assert faq_row(old_faq)["status"] == "published"
    assert doc(new)["replace_confirmed"] is False and doc(new)["serving"] is False


# ── deferred cutover ─────────────────────────────────────────────────────────


def test_deferred_while_old_serves_then_cut_when_new_becomes_effective(people):
    old, old_faq = serving_doc()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=2))
    out = _confirm(new)
    assert out["outcome"] == "deferred"
    assert doc(old)["serving"] is True and doc(new)["replace_confirmed"] is True
    moved = run(lc.apply_dates, TENANT, today() + timedelta(days=2))
    assert moved["effective"] == 1
    assert doc(old)["lifecycle_status"] == "superseded"
    assert faq_row(old_faq)["removal_code"] == "CASCADE_THAY_THE"
    assert doc(new)["serving"] is True


def test_run_due_cutovers_is_idempotent_and_reports_overdue(people):
    old, _ = serving_doc()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=2))
    assert _confirm(new)["outcome"] == "deferred"
    late = faq(new, "candidate")
    set_state(new, "effective")
    due = run(lc.run_due_cutovers, TENANT, today())
    assert due["cut_over"] == []
    assert due["overdue"] == [{"new_id": new, "old_id": old, "pending_faq_ids": [late],
                               "as_of": today().isoformat()}]
    sql("UPDATE kb_faq SET status = 'published' WHERE id = %s", (late,))
    assert [c["old_id"] for c in run(lc.run_due_cutovers, TENANT, today())["cut_over"]] == [old]
    assert run(lc.run_due_cutovers, TENANT, today()) == {"cut_over": [], "overdue": []}


# ── reject ───────────────────────────────────────────────────────────────────


def test_reject_needs_reason_and_keeps_the_old_document(people):
    old, old_faq = serving_doc()
    new, new_faq = _ready_replacement(old)
    with pytest.raises(ValueError):
        _reject(new, "  ")
    _reject(new)
    assert doc(new)["lifecycle_status"] == "replace_rejected"
    assert faq_row(new_faq)["removal_code"] == "CASCADE_TU_CHOI_THAY_THE"
    assert doc(old)["lifecycle_status"] == "effective" and doc(old)["serving"] is True
    assert faq_row(old_faq)["status"] == "published"
    run(replacement.validate_target, TENANT, old)   # another replacement may start


def test_reject_while_new_is_still_at_ocr_review(people):
    old, _ = serving_doc()
    scan = ingest(supersedes_id=old, ocr=True)
    _reject(scan)
    assert (doc(scan)["lifecycle_status"], doc(scan)["status"]) == (
        "replace_rejected", "archived")


def test_reject_during_deferral_and_refused_after_cutover(people):
    old, _ = serving_doc()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=2))
    _confirm(new)
    _reject(new)
    assert doc(old)["lifecycle_status"] == "effective"
    old2 = ingest()
    new2, _ = _ready_replacement(old2)
    _confirm(new2)
    with pytest.raises(lc.InvalidTransition):
        _reject(new2)


# ── §7 edge cases ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ending", ["expired", "removed"])
def test_s7_row1_old_ends_before_confirm_new_becomes_independent(people, ending):
    old, _ = serving_doc()
    new, _ = _ready_replacement(old)
    run(lc.transition, TENANT, old, ending, actor=LEAD, reason="x")
    out = _confirm(new)
    assert out["outcome"] == "independent"
    assert doc(old)["lifecycle_status"] == ending
    row = doc(new)
    assert (row["serving"], row["supersedes_id"]) == (True, old)


@pytest.mark.parametrize("ending", ["expired", "removed"])
def test_s7_row2_old_ends_during_deferral_no_cutover(people, ending):
    old, _ = serving_doc()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=3))
    assert _confirm(new)["outcome"] == "deferred"
    run(lc.transition, TENANT, old, ending, actor=LEAD, reason="x")
    assert doc(old)["lifecycle_status"] == ending, "never turned into superseded"
    run(lc.apply_dates, TENANT, today() + timedelta(days=3))
    assert doc(new)["serving"] is True
    assert run(lc.run_due_cutovers, TENANT, today() + timedelta(days=3))["cut_over"] == []


@pytest.mark.parametrize("ending", ["ocr_rejected", "removed"])
def test_s7_row3_new_rejected_by_ocr_or_removed_old_unchanged(people, ending):
    old, old_faq = serving_doc()
    new = ingest(supersedes_id=old, ocr=True)
    run(lc.transition, TENANT, new, ending, actor=AUTHOR, reason="x")
    assert doc(old)["lifecycle_status"] == "effective" and doc(old)["serving"] is True
    assert faq_row(old_faq)["status"] == "published"
    run(replacement.validate_target, TENANT, old)


def test_s7_row4_cancelling_a_new_faq(people):
    old, _ = serving_doc()
    new, kept = _ready_replacement(old)
    dropped = faq(new, "rejected")
    assert _confirm(new)["outcome"] == "cut_over", "a Huỷ FAQ does not block"
    old2, _ = serving_doc()
    new2, only = _ready_replacement(old2, effective_from=today() + timedelta(days=1))
    assert _confirm(new2)["outcome"] == "deferred"
    sql("UPDATE kb_faq SET status = 'rejected' WHERE id = %s", (only,))
    run(lc.apply_dates, TENANT, today() + timedelta(days=1))
    assert doc(new2)["serving"] is False, "0 active FAQ ⇒ not §3.1"
    assert doc(old2)["lifecycle_status"] == "effective" and doc(old2)["serving"] is True
    assert faq_row(dropped)["status"] == "rejected" and faq_row(kept)["status"] == "published"


def test_s7_row5_author_adds_to_new_after_confirm_defers_until_approved(people):
    old, _ = serving_doc()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=1))
    assert _confirm(new)["outcome"] == "deferred"
    added = faq(new, "candidate", origin_kind="MANUAL_AUTHOR")
    run(lc.apply_dates, TENANT, today() + timedelta(days=1))
    assert doc(new)["lifecycle_status"] == "effective" and doc(new)["serving"] is False
    assert doc(old)["serving"] is True, "old keeps serving: no gap"
    overdue = run(lc.run_due_cutovers, TENANT, today() + timedelta(days=1))["overdue"]
    assert overdue[0]["pending_faq_ids"] == [added]
    sql("UPDATE kb_faq SET status = 'published' WHERE id = %s", (added,))
    run(lc.run_due_cutovers, TENANT, today() + timedelta(days=1))
    assert doc(old)["lifecycle_status"] == "superseded" and doc(new)["serving"] is True


def test_s7_row6_faq_added_to_old_while_waiting_leaves_with_the_old_set(people):
    old, old_faq = serving_doc()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=1))
    assert _confirm(new)["outcome"] == "deferred"
    added = faq(old, "published", origin_kind="MANUAL_LEAD")
    run(lc.apply_dates, TENANT, today() + timedelta(days=1))
    for faq_id in (old_faq, added):
        assert faq_row(faq_id)["removal_code"] == "CASCADE_THAY_THE"


def test_recompute_alone_never_cuts(people):
    """Serving of the new one is decided by serving_gate; the cut is ours (after_event /
    run_due) — a plain recompute leaves the old document as it is."""
    old, _ = serving_doc()
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=1))
    _confirm(new)
    set_state(new, "effective")
    assert recompute(new).serving is True
    assert doc(old)["lifecycle_status"] == "effective"
    run(replacement.after_event, TENANT, new, actor="SYSTEM")
    assert doc(old)["lifecycle_status"] == "superseded"
