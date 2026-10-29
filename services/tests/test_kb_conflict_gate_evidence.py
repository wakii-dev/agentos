"""R-4 (spec ``kb-role-clarify-conflict-precision``) — a ``kb_conflict`` blocks only
when it touches the BASIS of the answer, not every document that surfaced.

CI 2026-10-29: "Phép năm còn dư có được cộng dồn sang năm sau không?" was refused
with "hai văn bản đang còn hiệu lực nói khác nhau" by five ``doc_date`` flags
between OFF-TOPIC documents (online sales, refunds, …) that merely ranked in the
pool. The conflict itself is filed through the canonical writer
(``supersede.record_doc_date_conflict``); the gate and the cascade are real.

Synthetic documents only.
"""
from __future__ import annotations

from services.runtime.ai import kb_answer
from services.runtime.knowledge import conflict_gate, supersede
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    ScriptedLLM, _chunk_with, _conversation, _done, _ingest, _no_ambient_mock,
    _no_rewrite, _scope, _turn,
)

TENANT = "long_chau"

LEAVE_DOC = """Quy định QĐ-2026-821 về phép năm.

Điều 3. Phép năm còn dư
Phép năm còn dư được cộng dồn sang năm sau tối đa 5 ngày.
"""

#: Two versions of an ONLINE-SALES rule that cannot be ordered by date. They share
#: the word "năm" with the question, so they rank in the pool — but they are not
#: what the answer is about.
ONLINE_A = """Quy định QĐ-2026-822 bán hàng online.

Điều 1. Đơn online cuối năm
Đơn online cuối năm được giao trong 3 ngày.
"""
ONLINE_B = """Quy định QĐ-2026-822 bán hàng online.

Điều 1. Đơn online cuối năm
Đơn online cuối năm được giao trong 5 ngày.
"""

#: A second version of the LEAVE rule that disagrees — a real same-topic conflict.
LEAVE_DOC_B = """Quy định QĐ-2026-821 về phép năm.

Điều 3. Phép năm còn dư
Phép năm còn dư được cộng dồn sang năm sau tối đa 3 ngày.
"""

QUESTION = "Phép năm còn dư có được cộng dồn sang năm sau không?"


def _flag(conn, left: int, right: int, code: str) -> int:
    conflict_id = supersede.record_doc_date_conflict(
        conn, TENANT, doc_code=code, left_id=left, right_id=right,
        reason="doc_date_missing", detail="synthetic")
    conn.commit()
    return conflict_id


def _kb(conn) -> tuple[int, dict]:
    scope_id = _scope(conn, TENANT, label="Long Châu")
    leave = _ingest(conn, TENANT, LEAVE_DOC, title="Phép năm", scope_ids=[scope_id],
                    doc_code="QĐ-2026-821")
    return scope_id, leave


# ── the gate itself ─────────────────────────────────────────────────────────


def test_conflict_outside_the_evidence_does_not_block(pg_conn):
    scope_id, leave = _kb(pg_conn)
    a = _ingest(pg_conn, TENANT, ONLINE_A, title="Bán hàng online miền Bắc",
                scope_ids=[scope_id])
    b = _ingest(pg_conn, TENANT, ONLINE_B, title="Bán hàng online miền Nam",
                scope_ids=[scope_id])
    _flag(pg_conn, a["document_id"], b["document_id"], "QĐ-2026-822")
    pool = [leave["document_id"], a["document_id"]]

    assert conflict_gate.blocking_conflicts(
        pg_conn, TENANT, document_ids=pool,
        evidence_document_ids=[leave["document_id"]]) == []
    # the pre-R-4 call (no evidence set) still blocks — backward compatible
    assert conflict_gate.blocking_conflicts(pg_conn, TENANT, document_ids=pool)


def test_one_side_in_evidence_still_blocks(pg_conn):
    """OQ-3: one version of an unorderable pair may be the OLD one — still block."""
    scope_id, leave = _kb(pg_conn)
    other = _ingest(pg_conn, TENANT, LEAVE_DOC_B, title="Phép năm (bản sửa)",
                    scope_ids=[scope_id])
    conflict_id = _flag(pg_conn, leave["document_id"], other["document_id"], "QĐ-2026-821")

    out = conflict_gate.blocking_conflicts(
        pg_conn, TENANT, document_ids=[leave["document_id"]],
        evidence_document_ids=[leave["document_id"]])
    assert [c["conflict_id"] for c in out] == [conflict_id]


def test_evidence_outside_the_pool_cannot_widen(pg_conn):
    scope_id, leave = _kb(pg_conn)
    other = _ingest(pg_conn, TENANT, LEAVE_DOC_B, title="Phép năm (bản sửa)",
                    scope_ids=[scope_id])
    _flag(pg_conn, leave["document_id"], other["document_id"], "QĐ-2026-821")
    assert conflict_gate.blocking_conflicts(
        pg_conn, TENANT, document_ids=[999_999],
        evidence_document_ids=[leave["document_id"]]) == []


# ── the cascade ─────────────────────────────────────────────────────────────


def test_off_topic_conflict_in_the_pool_does_not_block_the_answer(pg_conn, monkeypatch):
    scope_id, leave = _kb(pg_conn)
    a = _ingest(pg_conn, TENANT, ONLINE_A, title="Bán hàng online miền Bắc",
                scope_ids=[scope_id])
    b = _ingest(pg_conn, TENANT, ONLINE_B, title="Bán hàng online miền Nam",
                scope_ids=[scope_id])
    _flag(pg_conn, a["document_id"], b["document_id"], "QĐ-2026-822")
    chunk = _chunk_with(pg_conn, leave["document_id"], "tối đa 5 ngày")
    ScriptedLLM([f"Phép năm còn dư được cộng dồn sang năm sau tối đa 5 ngày "
                 f"[c:{chunk}]."]).install(monkeypatch)
    seen: list[dict] = []
    real = conflict_gate.blocking_conflicts

    def spy(conn, tenant_id, **kwargs):
        seen.append(kwargs)
        return real(conn, tenant_id, **kwargs)

    monkeypatch.setattr(kb_answer.conflict_gate, "blocking_conflicts", spy)
    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))

    # proof the fixture is the incident: the flagged document IS in the pool
    pool = {int(d) for d in seen[0]["document_ids"] if d is not None}
    assert pool & {a["document_id"], b["document_id"]}, seen
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED, data
    assert data["tier"] != kb_answer.TIER_GATE


def test_same_topic_conflict_still_blocks_the_answer(pg_conn, monkeypatch):
    scope_id, leave = _kb(pg_conn)
    other = _ingest(pg_conn, TENANT, LEAVE_DOC_B, title="Phép năm (bản sửa)",
                    scope_ids=[scope_id])
    _flag(pg_conn, leave["document_id"], other["document_id"], "QĐ-2026-821")
    monkeypatch.setattr(
        "services.runtime.ai.llm_service.LLMService.complete_stream",
        lambda self, **kw: (_ for _ in ()).throw(AssertionError("no composer call")))

    data = _done(_turn(pg_conn, QUESTION, conversation_id=_conversation(pg_conn)))
    assert data["verdict"] == kb_answer.VERDICT_ABSTAINED, data
    assert data["tier"] == kb_answer.TIER_GATE
