"""T-3 (spec kb-doc-faq-lifecycle R-5, R-6, D-2): the ONE "đang tra cứu" decision and the
ONE serving predicate both answer tiers read.

Real Postgres, real SQL, no doubles: documents go through ``KnowledgeIngestor`` (the
upload door), FAQs through ``faq_store.insert_faq``, the T1 tier is the live
``kb_faq_sql.FAQ_SQL`` and the in-document tier is ``KnowledgeRetriever.search`` →
``hybrid.hybrid_search`` (the SQL the chat cascade grounds on).
"""
from __future__ import annotations

import itertools

import pytest

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_answer_router as router
from services.runtime.ai.kb_faq_sql import FAQ_SQL
from services.runtime.knowledge import faq_store, serving_gate
from services.runtime.knowledge.kb_acl_predicates import KB_ACL_PREDICATES, document_serving
from services.runtime.knowledge.retrieve import KnowledgeRetriever
from services.runtime.migrations._kb_vocab import DOC_LIFECYCLE_TERMINAL
from services.tests._kb_doc_fixtures import BODY, TENANT, doc, section_of

QUESTION = "Được nghỉ bao nhiêu ngày phép mỗi năm?"
ANSWER = "Nhân viên được nghỉ 12 ngày phép mỗi năm."
QUERY = "nghỉ phép hằng năm bao nhiêu ngày"
_SEQ = itertools.count(1)


# ── helpers ──────────────────────────────────────────────────────────────────


def _doc(lifecycle: str | None = "effective", **cols) -> int:
    n = next(_SEQ)
    # distinct body per document: identical content would be deduplicated at ingest
    document_id = doc(title=f"Quyết định nghỉ phép {n}", doc_code=f"QĐ-SG-{n:04d}",
                      body=f"{BODY}\nPhụ lục mã {n:04d}: áp dụng cho đơn vị số {n}.\n")
    _set_doc(document_id, lifecycle_status=lifecycle, **cols)
    return document_id


def _set_doc(document_id: int, **cols) -> None:
    sets = ", ".join(f"{k} = %({k})s" for k in cols)
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(f"UPDATE kb_document SET {sets} WHERE id = %(id)s",
                    {**cols, "id": document_id})
        conn.commit()


def _faq(document_id: int, status: str = "published", question: str = QUESTION) -> int:
    section_id, section_path = section_of(document_id)
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=question, answer=ANSWER, answer_spans=[ANSWER],
            document_id=document_id, section_id=section_id, section_path=section_path,
            status=status, published_by="gate:test" if status == "published" else None,
            embedding=faq_store.embed_question(question) if status == "published" else None)
        conn.commit()
    return faq_id


def _set_faq(faq_id: int, status: str) -> None:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_faq SET status = %s WHERE id = %s", (status, faq_id))
        conn.commit()


def _recompute(document_id: int, tenant: str = TENANT) -> serving_gate.ServingState:
    with kb_connection() as conn:
        state = serving_gate.recompute(conn, tenant, document_id)
        conn.commit()
    return state


def _row(document_id: int) -> dict:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT serving, serving_since, empty_faq_since FROM kb_document "
                    "WHERE id = %s", (document_id,))
        return dict(cur.fetchone())


def _t1_doc_ids() -> set[int]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(FAQ_SQL, {
            "tenants": [TENANT], "qvec": router._vector_literal(router.embed_question(QUESTION)),
            "groups": [], "roles": [], "scope_ids": None, "top_k": 50})
        return {int(r["source_document_id"]) for r in cur.fetchall()}


def _in_document_doc_ids() -> set[int]:
    with kb_connection() as conn:
        hits = KnowledgeRetriever(conn, TENANT).search(QUERY, groups=[], roles=[], top_n=50)
    return {int(h["document_id"]) for h in hits}


def _serving_doc() -> int:
    document_id = _doc()
    _faq(document_id)
    assert _recompute(document_id).serving is True
    return document_id


# ── §3.1 first entry ─────────────────────────────────────────────────────────


def test_all_conditions_met_enters_and_stamps_serving_since():
    document_id = _doc()
    _faq(document_id)
    state = _recompute(document_id)
    assert (state.serving, state.changed, state.active_faq, state.approved_faq) == (
        True, True, 1, 1)
    row = _row(document_id)
    assert row["serving"] is True and row["serving_since"] is not None
    assert row["empty_faq_since"] is None


@pytest.mark.parametrize("blocker", [
    "pending_effective", "no_active_faq", "faq_pending", "faq_sent_back",
    "replace_unconfirmed", "processing", "failed",
])
def test_each_condition_of_3_1_blocks_entry_and_lifting_it_enters(blocker):
    document_id = _doc()
    faq_id = _faq(document_id)
    lift: dict = {}
    if blocker == "pending_effective":
        _set_doc(document_id, lifecycle_status="pending_effective")
        lift = {"lifecycle_status": "effective"}
    elif blocker == "no_active_faq":
        _set_faq(faq_id, "rejected")
        _faq(document_id, status="retracted")
    elif blocker == "faq_pending":
        pending = _faq(document_id, status="candidate", question="Câu chờ duyệt?")
    elif blocker == "faq_sent_back":
        pending = _faq(document_id, status="changes_requested", question="Câu trả về?")
    elif blocker == "replace_unconfirmed":
        _set_doc(document_id, replace_confirmed=False)
        lift = {"replace_confirmed": True}
    else:
        _set_doc(document_id, status=blocker)
        lift = {"status": "ready"}

    state = _recompute(document_id)
    assert state.serving is False and state.changed is False
    assert _row(document_id)["serving_since"] is None

    if blocker == "no_active_faq":
        _set_faq(faq_id, "published")
    elif blocker in ("faq_pending", "faq_sent_back"):
        _set_faq(pending, "published")
    else:
        _set_doc(document_id, **lift)
    assert _recompute(document_id).serving is True


def test_a_replacement_document_needs_the_confirmation_but_null_means_not_one():
    document_id = _doc(replace_confirmed=True)
    _faq(document_id)
    assert _recompute(document_id).serving is True


# ── §3.2 staying in ──────────────────────────────────────────────────────────


def test_cancelling_or_removing_the_last_faq_keeps_serving_and_starts_br06_clock():
    document_id = _serving_doc()
    since = _row(document_id)["serving_since"]
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_faq SET status = 'retracted' WHERE source_document_id = %s",
                    (document_id,))
        conn.commit()
    state = _recompute(document_id)
    assert (state.serving, state.changed, state.approved_faq) == (True, False, 0)
    row = _row(document_id)
    assert row["serving_since"] == since, "serving_since is written once"
    assert row["empty_faq_since"] is not None
    first_empty = row["empty_faq_since"]
    _recompute(document_id)
    assert _row(document_id)["empty_faq_since"] == first_empty, "set only if NULL"

    _faq(document_id, question="Câu thêm lẻ đã duyệt?")
    _recompute(document_id)
    row = _row(document_id)
    assert row["empty_faq_since"] is None and row["serving_since"] == since


def test_a_new_pending_faq_does_not_pull_a_serving_document_out():
    document_id = _serving_doc()
    _faq(document_id, status="candidate", question="Câu nhân viên thêm?")
    state = _recompute(document_id)
    assert state.serving is True and state.active_faq == 2 and state.approved_faq == 1


@pytest.mark.parametrize("lifecycle", [*DOC_LIFECYCLE_TERMINAL, "pending_effective"])
def test_terminal_or_back_to_pending_leaves_and_both_tiers_go_dark(lifecycle):
    document_id = _serving_doc()
    since = _row(document_id)["serving_since"]
    assert document_id in _t1_doc_ids() and document_id in _in_document_doc_ids()
    _set_doc(document_id, lifecycle_status=lifecycle)
    with kb_connection() as conn:
        state = serving_gate.recompute(conn, TENANT, document_id)
        # same transaction: the predicate already hides everything before commit
        with conn.cursor() as cur:
            cur.execute(f"SELECT count(*) AS n FROM kb_document d WHERE d.id = %s "
                        f"AND {document_serving('d')}", (document_id,))
            assert cur.fetchone()["n"] == 0
        conn.commit()
    assert state.serving is False and state.changed is True
    row = _row(document_id)
    assert row["serving"] is False and row["serving_since"] == since
    assert row["empty_faq_since"] is None
    assert document_id not in _t1_doc_ids()
    assert document_id not in _in_document_doc_ids()


def test_r5_back_to_pending_then_effective_with_a_pending_faq_does_not_reenter():
    document_id = _serving_doc()
    since = _row(document_id)["serving_since"]
    _set_doc(document_id, lifecycle_status="pending_effective")
    assert _recompute(document_id).serving is False
    pending = _faq(document_id, status="candidate", question="Câu chờ duyệt cấp 2?")
    _set_doc(document_id, lifecycle_status="effective")  # the daily job reaches the date
    state = _recompute(document_id)
    assert state.serving is False, "re-entry goes through §3.1 like a new document"
    _set_faq(pending, "published")
    assert _recompute(document_id).serving is True
    assert _row(document_id)["serving_since"] == since, "first timestamp kept"


# ── one predicate, both tiers (D-2, OQ-1) ────────────────────────────────────


def test_both_tiers_serve_a_serving_document_and_neither_a_non_serving_one():
    serving = _serving_doc()
    effective_not_recomputed = _doc()
    _faq(effective_not_recomputed)
    pending = _doc("pending_effective")
    _faq(pending)
    _recompute(pending)
    t1, in_doc = _t1_doc_ids(), _in_document_doc_ids()
    assert serving in t1 and serving in in_doc
    for hidden in (effective_not_recomputed, pending):
        assert hidden not in t1 and hidden not in in_doc


def test_the_shared_fragment_is_in_both_sql_builders():
    fragment = document_serving("d")
    assert fragment in FAQ_SQL and fragment in KB_ACL_PREDICATES
    from services.runtime.knowledge import hybrid
    assert fragment in hybrid._FILTERS


# ── temporary compatibility: pre-lifecycle rows ──────────────────────────────


def test_legacy_null_lifecycle_rows_keep_the_old_rule_and_recompute_is_a_no_op():
    legacy = _doc(None)
    _faq(legacy)
    assert legacy in _t1_doc_ids() and legacy in _in_document_doc_ids()
    state = _recompute(legacy)
    assert (state.serving, state.changed, state.lifecycle_status) == (False, False, None)
    assert _row(legacy)["serving"] is False
    _set_doc(legacy, status="processing")
    assert legacy not in _t1_doc_ids(), "the old ready rule still applies"


# ── guard rails ──────────────────────────────────────────────────────────────


def test_a_document_of_another_tenant_fails_loud():
    document_id = _doc()
    with kb_connection() as conn, pytest.raises(LookupError):
        serving_gate.recompute(conn, "long_chau", document_id)


def test_recompute_serialises_on_the_document_row_lock():
    assert "FOR UPDATE OF d" in serving_gate._LOCK_SQL
