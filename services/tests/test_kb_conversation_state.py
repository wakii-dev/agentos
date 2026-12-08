"""D-8 (spec ``kb-faq-generation-coverage``, #2817) — ONE conversation state per turn.

:func:`kb_conversation_state.state_from_rows` is the single reader of what the thread
settled (documents · question · unit · ``turn_state`` slots); the R-4 anchor is a
projection of it, and ``emit_done`` is the single writer of ``kb_message.turn_state``.
Pure tests on fake transcript rows — no DB, no model.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer_frames as frames
from services.runtime.ai import kb_conversation_state as cs
from services.runtime.ai import kb_followup_topic as followup
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_slots as slots

Q1 = "Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương?"


def _cite(*doc_ids):
    return [{"chunk_id": 5000 + d, "document_id": d, "title": f"Văn bản {d}"} for d in doc_ids]


def _thread(turn_state=None):
    return [
        {"role": "user", "content": "Mức hỗ trợ sinh con?"},
        {"role": "assistant", "content": "Anh chị chọn văn bản nha.", "verdict":
         "needs_clarify", "citations": []},
        {"role": "user", "content": Q1},
        {"role": "assistant", "content": "5 ngày / 7 ngày.", "verdict": "answered",
         "citations": _cite(408), "scope_id": 12, "standalone_question": None,
         "turn_state": turn_state},
        {"role": "user", "content": "còn nhân viên nữ thì sao?"},  # this turn's own row
    ]


def test_state_is_the_newest_answered_cited_turn():
    state = cs.state_from_rows(_thread())
    assert state.document_ids == frozenset({408})
    assert state.asked_question == Q1 and state.question == Q1
    assert state.scope_id == 12 and state.settled


def test_an_ask_back_or_refusal_settles_nothing():
    rows = _thread()[:2]
    assert cs.state_from_rows(rows) == cs.EMPTY and not cs.EMPTY.settled


def test_the_resolved_question_wins_over_the_typed_one():
    rows = _thread()
    rows[3] = {**rows[3], "standalone_question": "Nhân viên nam có vợ sinh mổ được nghỉ?"}
    assert cs.state_from_rows(rows).question == "Nhân viên nam có vợ sinh mổ được nghỉ?"


def test_the_anchor_is_a_projection_of_the_state():
    """D-13: one source — the anchor and the state can never name different documents."""
    rows = _thread()
    anchor = followup.anchor_from_rows(rows)
    assert anchor is not None and anchor.document_ids == cs.state_from_rows(rows).document_ids
    assert followup.anchor_from_rows(rows[:2]) is None


def test_turn_state_round_trips_and_an_unknown_version_is_ignored():
    payload = cs.turn_state_payload(outcome="applied", source=cs.SOURCE_SLOT,
                                    detail=("slot_drop",),
                                    slot={"decision": "drop", "subject": "Nhân viên nữ",
                                          "condition": "có vợ"})
    assert cs.state_from_rows(_thread(payload)).turn_state == payload
    assert cs.state_from_rows(_thread({"v": 99, "slot": {}})).turn_state == {}
    assert cs.state_from_rows(_thread("garbage")).turn_state == {}


class _Red:
    def __init__(self, leftover=()):
        self._left = list(leftover)

    def redact_text(self, text):
        return text

    def unredact_obj(self, obj):
        return obj

    def leftover(self, _obj):
        return self._left


@pytest.mark.parametrize("result,source", [
    (rw.Rewrite("q", "q", rw.OUTCOME_APPLIED, (rw.DETAIL_UNIT_SWITCH,)), cs.SOURCE_UNIT_SWITCH),
    (rw.Rewrite("q", "q", rw.OUTCOME_APPLIED, (slots.DETAIL_SLOT_DROP,)), cs.SOURCE_SLOT),
    (rw.Rewrite("q", "", rw.OUTCOME_GATED), cs.SOURCE_GATED),
    (rw.Rewrite("q", "q", rw.OUTCOME_APPLIED), cs.SOURCE_MODEL),
    (rw.Rewrite("q", "", rw.OUTCOME_SKIPPED), cs.SOURCE_NONE),
])
def test_record_rewrite_names_how_the_question_was_resolved(result, source):
    turn = SimpleNamespace(red=_Red())
    cs.record_rewrite(turn, result)
    assert turn.turn_state["rewrite"] == {"outcome": result.outcome, "source": source,
                                          "detail": list(result.detail)}
    assert turn.turn_state["v"] == cs.TURN_STATE_VERSION and "slot" not in turn.turn_state


def test_slot_spans_are_stored_only_when_restorable():
    slot = slots.SlotCheck(slots.ASK, "", "Nhân viên nam", "sinh con")
    result = rw.Rewrite("q", outcome=rw.OUTCOME_INVALID,
                        detail=(rw.REASON_SLOT_CONFLICT,), slot=slot)
    turn = SimpleNamespace(red=_Red())
    cs.record_rewrite(turn, result)
    assert turn.turn_state["slot"] == {"decision": "ask", "subject": "Nhân viên nam",
                                       "condition": "sinh con"}
    hidden = SimpleNamespace(red=_Red(leftover=["«NAME_1»"]))
    cs.record_rewrite(hidden, result)
    assert "slot" not in hidden.turn_state


def _turn(question, rows):
    turn = SimpleNamespace(conn=object(), tenant_id="fptshop", turn_id="kbt_s",
                           clean_question=question, redacted_question=question, red=_Red())
    setattr(turn, "_kb_history_rows", rows)  # the one memoised transcript read
    return turn


def test_rewrite_inputs_reads_the_cited_documents_for_a_follow_up(monkeypatch):
    seen = []
    monkeypatch.setattr(slots, "evidence_passages",
                        lambda conn, tenant, ids: seen.append((tenant, ids)) or ("p",))
    state, passages = cs.rewrite_inputs(_turn("còn nhân viên nữ thì sao?", _thread()))
    assert seen == [("fptshop", [408])] and passages == ("p",)
    assert state.question == Q1


def test_rewrite_inputs_reads_nothing_for_a_self_contained_question(monkeypatch):
    monkeypatch.setattr(slots, "evidence_passages",
                        lambda *a: pytest.fail("no evidence read for a gated question"))
    _state, passages = cs.rewrite_inputs(
        _turn("Hồ sơ hưởng chế độ thai sản nộp trong bao lâu?", _thread()))
    assert passages == ()


class _Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        if self.conn.fail:
            raise RuntimeError("db down")
        self.conn.calls.append((sql, params))

    def fetchall(self):
        return [{"text": "Điều 3. Nhân viên nữ sinh con được nghỉ 6 tháng."}]


class _Conn:
    def __init__(self, fail=False):
        self.fail, self.calls, self.rolled_back = fail, [], False

    def cursor(self):
        return _Cursor(self)

    def rollback(self):
        self.rolled_back = True


def test_evidence_is_a_bounded_tenant_scoped_parameterised_read():
    conn = _Conn()
    ids = list(range(1, 10))
    assert slots.evidence_passages(conn, "fptshop", ids) == (
        "Điều 3. Nhân viên nữ sinh con được nghỉ 6 tháng.",)
    sql, params = conn.calls[0]
    assert "col.tenant_id = %s" in sql and "ANY(%s::bigint[])" in sql
    assert params == (ids[:slots.MAX_DOCUMENTS], "fptshop", slots.MAX_PASSAGES)


def test_evidence_failure_degrades_to_no_check():
    conn = _Conn(fail=True)
    assert slots.evidence_passages(conn, "fptshop", [408]) == () and conn.rolled_back


def test_emit_done_writes_the_turn_state_on_the_assistant_row(monkeypatch):
    written = []
    monkeypatch.setattr(frames.store, "insert_message",
                        lambda *a, **kw: written.append(kw) or "kbm_1")
    monkeypatch.setattr(frames.outcome_mod, "dimensions", lambda *a, **k: (None, []))
    state = cs.turn_state_payload(outcome="applied", source=cs.SOURCE_MODEL)
    turn = SimpleNamespace(conn=None, tenant_id="fptshop", turn_id="kbt_w",
                           conversation_id="kbc_w", intent="policy_question",
                           standalone_question="", search_question="q", clean_question="q",
                           elapsed=lambda: 0.0, turn_state=state)
    frames.emit_done(turn, reply="Tím chưa chắc.", verdict=frames.VERDICT_NEEDS_CLARIFY,
                     tier=frames.TIER_CLARIFY)
    assert written[0]["turn_state"] == state
