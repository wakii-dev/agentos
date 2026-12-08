"""#2861 — ONE answer to "is this a follow-up?" (:func:`kb_conversation_state.follow_up`).

Before the fix the rewrite gate (``kb_rewrite.is_standalone_question``) read frame
words only, while in the same turn the anchor treated the thread as settled. Elided
follow-ups of the multi-turn golden (``fixtures/kb_multiturn_context``) carry no frame
word, were gated, searched as typed and abstained (live repro 2026-12-08: API log
"question already standalone — rewrite gated", ``turn_state.rewrite.outcome=gated``).

Pure tests: the rewrite model is the ``kb_rewrite._complete`` seam, the cache is off.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_anaphora as anaphora
from services.runtime.ai import kb_conversation_state as cs
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache

# (first question, follow-up) — verbatim from the multi-turn golden, where turn 1
# was ANSWERED (so the thread is settled) and the follow-up was gated on CI.
GATED_FOLLOW_UPS = [
    pytest.param("Nhân viên làm 7 năm được bao nhiêu ngày phép năm?",
                 "nếu đã nghỉ 4 ngày rồi thì còn lại bao nhiêu ngày?", id="calc_prior_01"),
    pytest.param("Phụ cấp lưu trú của nhân viên đi công tác là bao nhiêu một ngày?",
                 "đi 3 ngày thì tổng được bao nhiêu?", id="calc_prior_03"),
    pytest.param("Nhân viên nữ sinh con được công ty hỗ trợ bao nhiêu?",
                 "nếu sinh hai lần thì tổng cộng được bao nhiêu?", id="calc_prior_04"),
    pytest.param("Nhân viên có thâm niên 4 năm được bao nhiêu ngày phép?",
                 "khi làm đủ 10 năm thì được thêm bao nhiêu ngày so với bây giờ?",
                 id="calc_prior_05"),
    pytest.param("Phụ cấp lưu trú của trưởng nhóm là bao nhiêu một ngày?",
                 "nếu công tác ở huyện đảo thì mỗi ngày được bao nhiêu?", id="calc_prior_06"),
    pytest.param("Phụ cấp đi lại của Khối Orion bao nhiêu một tháng?",
                 "Khối Lyra thì bao nhiêu?", id="switch_unit_04"),
    pytest.param("Nhân viên nữ sinh con được nghỉ thai sản bao lâu?",
                 "hồ sơ cần những gì?", id="dossier_01"),
    pytest.param("Nhân viên nam có vợ sinh con được nghỉ mấy ngày?",
                 "thủ tục hồ sơ gồm những gì?", id="dossier_02"),
    pytest.param("Nhân viên nam có vợ sinh con được nghỉ mấy ngày?",
                 "hạn nộp là khi nào?", id="dossier_02_t2"),
    pytest.param("Phụ cấp lưu trú của trưởng nhóm khi đi công tác là bao nhiêu?",
                 "đi về thì phải quyết toán trong bao lâu?", id="dossier_03"),
    pytest.param("Nhân viên làm 12 năm được mấy ngày phép năm?",
                 "phải đăng ký trước bao lâu?", id="dossier_04"),
    pytest.param("Phép năm chưa dùng hết có được chuyển sang năm sau không?",
                 "phải dùng hết trước khi nào?", id="dossier_06"),
]

# The golden's unrelated_new turns on a settled thread: a new topic with its own
# subject — must stay gated (no model call).
NEW_TOPICS = [
    pytest.param("Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương?",
                 "Phụ cấp đi lại của Khối Vega là bao nhiêu?", id="unrelated_new_01"),
    pytest.param("Nhân viên làm 16 năm được mấy ngày phép năm?",
                 "Hồ sơ quyết toán công tác phí gồm những gì?", id="unrelated_new_04"),
    pytest.param("Nhân viên nữ sinh con được hỗ trợ bao nhiêu tiền?",
                 "Viết giúp tôi một đoạn code Python sắp xếp danh sách", id="unrelated_new_05"),
    pytest.param("Tiền phòng tối đa của trưởng phòng khi đi công tác là bao nhiêu?",
                 "Phép năm chưa dùng được chuyển sang năm sau tối đa mấy ngày?",
                 id="unrelated_new_06"),
]


def _settled(question: str) -> cs.ConversationState:
    return cs.ConversationState(document_ids=frozenset({409}), asked_question=question)


def _call(prior, question, state):
    return rw.rewrite_question(
        question=question, scopes=[], tenant_id="fptshop", conversation_id="kbc_2861",
        turn_id="kbt_2861", state=state,
        history=[{"role": "user", "content": prior},
                 {"role": "assistant", "content": "Tím trả lời theo văn bản."}])


@pytest.mark.parametrize("prior,question", GATED_FOLLOW_UPS)
def test_a_settled_threads_elided_follow_up_reaches_the_rewrite(prior, question, monkeypatch):
    """RED WHEN REVERTED: make ``is_standalone_question`` return
    ``anaphora.self_contained(question)`` again and every row is gated (the CI bug)."""
    assert anaphora.self_contained(question) is True        # the old gate's verdict
    calls: list[int] = []
    monkeypatch.setattr(rw, "_complete", lambda **_: calls.append(1) or question)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    out = _call(prior, question, _settled(prior))
    assert calls == [1] and out.outcome != rw.OUTCOME_GATED


@pytest.mark.parametrize("prior,question", NEW_TOPICS)
def test_a_new_topic_on_a_settled_thread_stays_gated(prior, question, monkeypatch):
    monkeypatch.setattr(rw, "_complete", lambda **_: pytest.fail("no model call"))
    monkeypatch.setattr(rwcache, "redis_client", lambda: pytest.fail("gate before cache"))
    out = _call(prior, question, _settled(prior))
    assert out.outcome == rw.OUTCOME_GATED and out.question == question


def test_nothing_settled_keeps_the_structural_gate():
    """#36 (t1 abstained, so nothing settled): the complete question stays gated."""
    assert cs.follow_up("tôi muốn nghỉ phép") is False
    assert cs.follow_up("tôi muốn nghỉ phép", cs.EMPTY) is False
    assert rw.is_standalone_question("tôi muốn nghỉ phép") is True


def test_the_gate_and_the_passage_reader_ask_the_same_function(monkeypatch):
    """One source: ``rewrite_inputs`` reads passages exactly when the gate lets the
    question through."""
    from types import SimpleNamespace

    from services.runtime.ai import kb_rewrite_slots as slots

    class _Red:
        def redact_text(self, text):
            return text

    prior, question = "Nhân viên làm 7 năm được bao nhiêu ngày phép năm?", \
        "nếu đã nghỉ 4 ngày rồi thì còn lại bao nhiêu ngày?"
    rows = [{"role": "user", "content": prior},
            {"role": "assistant", "content": "12 ngày.", "verdict": "answered",
             "citations": [{"document_id": 409}]},
            {"role": "user", "content": question}]
    seen: list[int] = []
    monkeypatch.setattr(slots, "evidence_passages", lambda *a: seen.append(1) or ("p",))
    turn = SimpleNamespace(conn=object(), tenant_id="fptshop", turn_id="t",
                           redacted_question=question, red=_Red(), _kb_history_rows=rows)
    state, passages = cs.rewrite_inputs(turn)
    assert passages == ("p",) and not rw.is_standalone_question(question, state)


def test_elided_quantity_reads_the_consequent_only():
    assert anaphora.elided_quantity("đi 3 ngày thì tổng được bao nhiêu?")
    assert anaphora.elided_quantity("Khối Lyra thì bao nhiêu?")
    assert not anaphora.elided_quantity("Đi công tác được phụ cấp bao nhiêu một ngày?")
    assert not anaphora.elided_quantity("Nhân viên làm 7 năm được bao nhiêu ngày phép năm?")
    # typed without marks: folded matching, as the #2818 policy says
    assert anaphora.elided_quantity("di 3 ngay thi tong duoc bao nhieu?")
    assert anaphora.elided_quantity("lam 7 nam thi duoc may ngay?")
    # typed WITH marks: "máy" (machine) is not "mấy" (how many) — #2818's trap
    assert not anaphora.elided_quantity("Làm việc tại nhà thì có được cấp máy tính không?")
    # a second "thì" closes the first consequent
    assert not anaphora.elided_quantity("bao nhiêu thì đủ thì sao")
    # elided_quantity is NOT a frame: question_swapped stays armed for these turns
    assert not anaphora.has_frame("đi 3 ngày thì tổng được bao nhiêu?")


def test_a_marked_machine_noun_is_not_an_elided_quantity():
    """G8 Pass 12: folding read "máy tính" as "mấy" and sent this new topic to the
    model. RED WHEN REVERTED to matching on folded text."""
    state = _settled("Nhân viên làm 7 năm được bao nhiêu ngày phép năm?")
    assert cs.follow_up("Nhân viên mới vào thì được cấp máy tính loại nào theo quy định?",
                        state) is False
