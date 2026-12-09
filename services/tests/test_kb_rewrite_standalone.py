"""Stage 5 fix round 2 — the rewrite's OUTPUT must be REPEATABLE and STANDALONE.

Pure unit tests: the rewrite model is the ``kb_rewrite._complete`` seam and the
rewrite cache is switched off by TTL, so no DB / endpoint / network is touched.

The defect being locked (golden ``20261020-w3-kind-t0-s200-seed11``,
``by_kind.multiturn`` 0.8611 < gate 0.88 — 15 of 108 turns missed, reproduced
in-pod on kind turn-by-turn in the original conversations):

=====================  =========================================================
``g_multi_000636`` t2  resolved to *"**Thế nếu** các hành vi bị cấm theo nội quy
                       lao động **thì thế nào ạ?**"* — a CONDITION. The composer's
                       pool held the exact Q&A row *"Các hành vi bị cấm theo nội
                       quy lao động công ty gồm những gì? → TRẢ LỜI: … tham khảo
                       Nội quy lao động tại FPT QMS …"*, which IS the golden
                       reference answer, and it still emitted
                       ``[[KHONG_CO_CAN_CU]]``.
``g_multi_000560`` t3  resolved to *"Thủ tục … mua hàng **có khác không?**"* — a
                       comparison against a referent that is not in the question.
``g_multi_000080`` t2  the model returned the question UNCHANGED, frame and all,
                       so there was nothing to fall back to: rejecting the rewrite
                       would have searched the same framed text.
=====================  =========================================================

11 of the 15 resolved questions still carried a frame. The frame is not content —
it is the part of the utterance the thread supplies — so it is removed by code
(:func:`kb_rewrite_standalone.repair`), not by asking the model for better prose
(rules.md §G0 invariant 2: "fix the harness, not the model").

Three layers are tested, each proven RED when reverted:

1. the repair itself, on the measured strings (§1);
2. the WIRING — ``kb_rewrite.rewrite_question`` repairs the model's candidate
   before validating it, so the frame cannot reach retrieval / the cache key / the
   composer prompt (§2);
3. the two things that make the result reproducible: the rewrite call is greedy and
   the cache keyspace rotated with the contract (§3).

What must stay untouched is tested too (§4): an INDEFINITE "khác" ("có cách nào
khác không?") is the employee's content, a politeness particle with no tail under
it is content ("Lương của em?"), and a question that already stands alone is
returned byte-identical — the repair must never be a subtractive guess
(``kb_anaphora`` header: the word-level guard that was measured and rejected).
"""
from __future__ import annotations

import re

import pytest

from services.runtime import redis_keys as rk
from services.runtime.ai import kb_anaphora as anaphora
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai import kb_rewrite_standalone as standalone
from services.runtime.ai import kb_scope as scope_mod

# ── the resolved questions, verbatim from the in-pod replay of the 15 misses ──
#: ``(item#turn, resolved question as measured, the frame-free form it must become)``
#:
#: Round 2 removes TWO edges and deliberately not a third. The first pass also
#: stripped an anaphoric TRAIL ("… thì thế nào ạ?") and replaced it with
#: :data:`kb_rewrite_standalone.PLAIN_INTERROGATIVE`; measured on the full golden
#: that cost four turns which had answered before (``g_multi_000415#3``,
#: ``g_multi_000846#2``, ``g_multi_000844#1``, ``g_multi_000505#1``), because a
#: Q&A row asks *"… thì làm thế nào?"* — the trail IS the question's own
#: interrogative. So the rows below keep theirs, and only the OPENER goes.
MEASURED = [
    ("g_multi_000636#2",
     "Thế nếu các hành vi bị cấm theo nội quy lao động thì thế nào ạ?",
     "Các hành vi bị cấm theo nội quy lao động thì thế nào ạ?"),
    ("g_multi_000080#2",
     "Thế nếu tôi có nguyện vọng làm việc tại thì thế nào ạ?",
     "Tôi có nguyện vọng làm việc tại thì thế nào ạ?"),
    ("g_multi_000405#1",
     "Thế nếu người đang trong quá trình hưởng BHTN thì việc thay đổi nơi khám chữa "
     "bệnh BHYT thế nào ạ?",
     "Người đang trong quá trình hưởng BHTN thì việc thay đổi nơi khám chữa bệnh "
     "BHYT thế nào ạ?"),
    ("g_multi_000196#2",
     "Thế nếu các loại hồ sơ/giấy tờ gì thay thế cho giấy xác nhận nhân thân là gì "
     "thì thế nào ạ?",
     "Các loại hồ sơ/giấy tờ gì thay thế cho giấy xác nhận nhân thân là gì thì thế "
     "nào ạ?"),
    # ── the comparative tail: no referent in the question, so it is replaced by a
    # plain information request on the subject the employee introduced ──
    ("g_multi_000560#3",
     "Thủ tục đăng ký sử dụng chính sách trả góp/ứng lương mua hàng có khác không?",
     "Thủ tục đăng ký sử dụng chính sách trả góp/ứng lương mua hàng như thế nào?"),
    ("g_multi_000270#1",
     "Hướng dẫn sử dụng app VssID khi sử dụng quyền lợi FPT Care có khác không?",
     "Hướng dẫn sử dụng app VssID khi sử dụng quyền lợi FPT Care như thế nào?"),
    ("g_multi_000405#2",
     "Việc thay đổi nơi khám chữa bệnh BHYT đối với người lao động hiện đang có từ "
     "thì có khác không?",
     "Việc thay đổi nơi khám chữa bệnh BHYT đối với người lao động hiện đang có từ "
     "như thế nào?"),
    ("g_multi_000160#3",
     "Trường hợp mới nghỉ thai sản đi làm lại mà bị truy thu thì chi tiết số tiền "
     "có khác không?",
     "Trường hợp mới nghỉ thai sản đi làm lại mà bị truy thu thì chi tiết số tiền "
     "như thế nào?"),
    # the comparison the rewrite INVENTED: the referent came from the thread, not
    # from the employee, and no policy document states a difference between two
    # subjects — so the question collapses to the one the employee introduced.
    ("g_multi_000886#1",
     "Hướng dẫn làm hồ sơ thanh toán có khác với việc liên hệ ai để được hướng dẫn "
     "cách đăng nhập chấm công khi mới nhận việc không?",
     "Hướng dẫn làm hồ sơ thanh toán như thế nào?"),
]

#: Resolved questions from the SAME run that already stood alone — the repair must
#: return them byte-identical (it is additive-safe or it is nothing). The last two
#: are the measured reason the TRAIL edge is not touched: the ellipsis is the only
#: interrogative they have.
UNTOUCHED = [
    "Cách tạo ticket chế độ BHXH cho hồ sơ nam nghỉ vợ sinh con/ thai sản nam như thế nào ạ?",
    "Quy trình để được tham gia đội ngũ Quản lý Hạt như thế nào?",
    "Đi khám bệnh có được hưởng chế độ phúc lợi không?",
    "Tôi có thể đề xuất tham gia các khoá học tập đoàn được cấp chứng chỉ thì tính sao?",
    "Nếu tôi có thể đề xuất tham gia các khoá học tập đoàn được cấp chứng chỉ thì thế nào ạ?",
]

#: The two rows that measured-and-rejected the subtractive word-level guard
#: (``kb_anaphora`` header). Both must still be APPLIED, never rejected.
ASKED_106 = "Còn cách tính thưởng ecom thì có khác không?"
HISTORY_106 = "Cách tính thưởng gold tập thể như thế nào?"
RETARGETED_106 = "Cách tính thưởng gold tập thể có khác không?"


def _tokens(text: str) -> list[str]:
    """Folded WORD tokens — punctuation split out, as :func:`kb_anaphora._tokens`
    does, so "gì" and "gì?" are the same word (the assertions below are about
    words the repair may not invent, not about punctuation)."""
    return [t for t in re.split(r"[^\w]+", scope_mod.fold(text)) if t]


# ══════════════════════════════════════════════════════════════════════════
# 1 · the repair, on the measured strings
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("tag,resolved,expected", MEASURED, ids=[m[0] for m in MEASURED])
def test_a_measured_resolved_question_is_repaired_to_a_standalone_one(tag, resolved, expected):
    """RED WHEN REVERTED: drop :func:`kb_rewrite_standalone.repair` (or its
    :data:`CONTRAST` half) and the frame survives into the question the composer is
    asked — which is the abstention these 15 turns are."""
    assert standalone.framed(resolved), f"{tag}: the frame must be detected first"
    assert standalone.repair(resolved) == expected


@pytest.mark.parametrize("tag,resolved,expected", MEASURED, ids=[m[0] for m in MEASURED])
def test_the_repair_drops_only_frame_tokens(tag, resolved, expected):
    """Additive-safe: every token of the OUTPUT (bar the appended interrogative)
    came from the input. The repair may never introduce a word — that is what
    :func:`kb_rewrite.validate_rewrite` would reject as an invented entity."""
    added = set(_tokens(expected)) - set(_tokens(resolved))
    assert added <= set(_tokens(standalone.PLAIN_INTERROGATIVE)), (
        f"{tag}: the repair invented {added}")


@pytest.mark.parametrize("tag,resolved,expected", MEASURED, ids=[m[0] for m in MEASURED])
def test_the_repair_is_idempotent(tag, resolved, expected):
    """A repaired question is already standalone, so repairing it again is a no-op
    (the stage can run twice — cache replay, retry — without eroding the text)."""
    assert standalone.framed(expected) == ()
    assert standalone.repair(expected) == expected


def test_the_repair_never_invents_a_number():
    """The rewrite validator rejects a new number; a repair that added one would
    turn a good rewrite into an ask-back."""
    for _, resolved, expected in MEASURED:
        assert rw.numbers_in(expected) <= rw.numbers_in(resolved)


# ══════════════════════════════════════════════════════════════════════════
# 2 · the WIRING — the frame cannot reach retrieval, the cache key or the prompt
# ══════════════════════════════════════════════════════════════════════════


def _call(question, candidate, history, monkeypatch):
    """``rewrite_question`` with the model answering ``candidate``, cache off."""
    monkeypatch.setattr(rw, "_complete", lambda **_: candidate)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    return rw.rewrite_question(
        question=question, history=[{"role": "user", "content": history}], scopes=[],
        tenant_id="fptshop", conversation_id="kbc_r2", turn_id="kbt_r2")


def test_the_stage_repairs_the_models_candidate_before_adopting_it(monkeypatch):
    """End to end on ``g_multi_000636#2``: the model returns the framed question and
    the turn adopts the REPAIRED one.

    RED WHEN REVERTED: restore ``candidate = _first_line(raw)`` in
    ``kb_rewrite.rewrite_question`` and ``standalone_question`` is the framed text —
    which is what retrieval, the answer-cache key and the composer prompt all read.
    """
    asked = "Thế nếu các hành vi bị cấm theo nội thì thế nào ạ?"
    framed = "Thế nếu các hành vi bị cấm theo nội quy lao động thì thế nào ạ?"

    out = _call(asked, framed, "Tôi cần xem nội quy lao động ở đâu?", monkeypatch)

    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.standalone_question == "Các hành vi bị cấm theo nội quy lao động thì thế nào ạ?"
    assert standalone.framed(out.question) == ()


def test_a_model_echo_of_the_framed_question_still_resolves(monkeypatch):
    """``g_multi_000080#2``: the model returned the question UNCHANGED. Before the
    repair that was ``OUTCOME_UNCHANGED`` and the framed text went to the composer;
    now the frame is removed, so the turn still has something searchable."""
    asked = "Thế nếu tôi có nguyện vọng làm việc tại thì thế nào ạ?"

    out = _call(asked, asked, "Vậy còn xin nghỉ việc thì sao?", monkeypatch)

    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.question == "Tôi có nguyện vọng làm việc tại thì thế nào ạ?"


def test_a_repaired_candidate_still_passes_the_whole_validator(monkeypatch):
    """The repair runs BEFORE :func:`kb_rewrite.validate_rewrite`, so a repair that
    broke a validation rule would cost the turn its rewrite (ask-back)."""
    for _, resolved, _expected in MEASURED:
        assert rw.validate_rewrite(
            standalone.repair(resolved), question="Còn X thì có khác không?",
            history_text=resolved, scopes=[], prior_user_turns=[]) == ()


@pytest.mark.parametrize("asked,candidate", [
    (ASKED_106, RETARGETED_106),
    ("Còn cho em xin chi tiết số tiền thì có khác không?",
     "Nếu em mới nghỉ thai sản đi làm lại thì chi tiết số tiền có khác không?"),
])
def test_the_rejected_word_level_guard_has_not_come_back(asked, candidate, monkeypatch):
    """``g_multi_000106`` / ``g_multi_000160`` — the rows that rejected the
    subtractive guard. Still APPLIED (never ``invalid``), and the employee's own
    subject still survives: the repair removes a FRAME, never a content word."""
    out = _call(asked, candidate, HISTORY_106, monkeypatch)

    assert out.outcome == rw.OUTCOME_APPLIED
    assert not out.needs_clarify
    kept = set(_tokens(out.standalone_question))
    frame = set(_tokens("con thi co khac khong neu vay the"))\
        | set(_tokens(standalone.PLAIN_INTERROGATIVE))
    assert set(_tokens(candidate)) - kept <= frame


# ══════════════════════════════════════════════════════════════════════════
# 3 · REPEATABLE — greedy sampling + a cache keyspace that rotates with it
# ══════════════════════════════════════════════════════════════════════════


def test_the_rewrite_call_is_greedy(monkeypatch):
    """The resolved question is a DECISION the whole grounding chain runs on, so it
    may not be a sample (round 1 pinned the composer; the rewrite was still at the
    provider default, and the same 15 turns gave three different outcomes).

    RED WHEN REVERTED: remove ``temperature=standalone.TEMPERATURE`` from
    ``kb_rewrite._complete`` and ``temperature`` is absent from the call.
    """
    seen: dict = {}

    class _Svc:
        def complete(self, **kw):
            seen.update(kw)
            return type("R", (), {"text": "Câu hỏi đã giải quyết như thế nào?"})()

    monkeypatch.setattr(rw, "LLMService", lambda: _Svc())
    rw._complete(system_prompt="s", user_prompt="u", metadata={})

    assert standalone.TEMPERATURE == 0.0
    assert seen.get("temperature") == standalone.TEMPERATURE


def test_the_rewrite_cache_keyspace_rotated_with_the_contract(monkeypatch):
    """A v2 entry was written by the OLD contract (framed, sampled). Serving one
    would hand the frame back for the whole TTL, so the keyspace must rotate.

    RED WHEN REVERTED: put ``REWRITE_SCHEMA_VERSION`` back to 2 and the key is the
    one the pre-fix entries are stored under.
    """
    history = [{"role": "user", "content": "Tôi cần xem nội quy lao động ở đâu?"}]
    question = "Thế nếu các hành vi bị cấm theo nội thì thế nào ạ?"

    new_key = rwcache.key("fptshop", history, question)
    monkeypatch.setattr(rk, "REWRITE_SCHEMA_VERSION", 2)
    old_key = rwcache.key("fptshop", history, question)

    assert new_key.startswith("kbrw:v8:")  # #2876 v7 → v8 (#2868 v6 → v7, #2850 v5 → v6)
    assert new_key != old_key


# ══════════════════════════════════════════════════════════════════════════
# 4 · the repair must never be a subtractive GUESS
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("question", UNTOUCHED + [
    "Nghỉ phép năm được bao nhiêu ngày?",
    "Quy trình này như thế nào ạ?",
    # "khác" as the employee's CONTENT ("other"), not a comparison
    "Có cách nào khác không?",
    # a comparison the EMPLOYEE made, with both subjects named
    "Chế độ thai sản có khác chế độ nghỉ phép không?",
    # a politeness particle with no tail under it
    "Lương của em?",
])
def test_a_question_that_stands_alone_is_returned_byte_identical(question):
    assert standalone.repair(question) == question


def test_an_indefinite_khac_survives_an_opener_strip():
    """"Còn" IS the anaphoric opener, so it goes — but "nào khác không" is the
    employee's content and every word of it stays (the two look-behinds of
    :data:`CONTRAST`). RED WHEN REVERTED: drop them and the question becomes
    "Còn quy định như thế nào?", i.e. a different question."""
    out = standalone.repair("Còn quy định nào khác không?")
    assert out == "Quy định nào khác không?"
    assert set(_tokens("quy dinh nao khac khong")) <= set(_tokens(out))


def test_an_empty_or_frame_only_question_is_never_emptied():
    """Degrade-to-resolvable: a question that is ONLY a frame has no content to
    search, and the raw text is a better search string than ``""``."""
    for question in ("", "   ", "thì sao?", "Vậy còn thì sao?"):
        assert standalone.repair(question) == question


def test_the_frame_vocabulary_has_one_home():
    """The existing shapes are READ from :mod:`kb_anaphora` (one home); this module
    adds only the two that measurement showed missing, and it does NOT change
    :func:`kb_anaphora.has_frame` — that predicate also decides R-9's first
    condition and the rewrite's input gate, neither of which this round touches."""
    assert standalone._strip_prefix(["Vậy", "còn", "phép"], anaphora.LEAD)[1] is True
    assert standalone._strip_suffix(["phép", "thì", "sao"], anaphora.TRAIL)[1] is True
    assert anaphora.has_frame("Thủ tục mua hàng có khác không?") is False
    assert anaphora.self_contained("Thủ tục mua hàng có khác không?") is True
