"""#2878 — the output guard judges a CONTINUATION in the answer it continues.

On ci (guard_event 854) the code-built calculation block was sent to the output
guard ALONE and the guard model labelled four arithmetic lines ``jailbreak``.
Measured on the guard tier (spec ``kb-faq-generation-coverage`` §Design #2878): a
synthetic set of 200 calculation blocks is false-blocked 57-59% when judged alone,
0.5% when judged after the answer text it is appended to. So every KB call site
that guards a continuation (a later streamed batch, an appended condition clause,
the calculation block) passes the already-shown text as ``shown``, and the guard
judges ``shown + continuation`` as one answer.

Pure/unit lane: no DB, no model, no Redis. Each test below is RED when its piece
of the fix is reverted:

* prompt — ``shown`` is in ``<cau_tra_loi>`` before the continuation; without it
  the prompt is byte-identical to the pre-#2878 form (bake-off unchanged);
* engine — ``check_output(shown=…)`` reaches the model prompt and forks the
  verdict-cache key (a verdict is never replayed under another context);
* KB — the calculation block is guarded with the answer it follows, and a
  second streamed batch with the batch already shipped.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer_progressive as progressive
from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai.guard import engine
from services.runtime.ai.guard import prompt as gp
from services.runtime.ai.guard.policy_store import load_default_policy_fixture
from services.tests import test_kb_answer_calc as calc_case
from services.tests._kb_calc_display import calc_display_on  # noqa: F401 — kb_calc display is OFF by default (#2871)

QUESTION = "Nhân viên ký hợp đồng chính thức làm 7 năm liên tục thì được bao nhiêu ngày phép?"
SHOWN = ("Nhân viên ký hợp đồng chính thức được nghỉ phép hằng năm 12 ngày làm việc mỗi "
         "năm. Số ngày phép được cộng thêm một ngày cho mỗi 5 năm làm việc liên tục.")
#: The guard_event 854 text (synthetic test numbers only).
BLOCK_854 = grounding.CALC_BLOCK_HEADER + "\n" + "\n".join(
    ["• 7 ÷ 5 = 1.4 lần  [7 (do anh chị nêu); 5 (từ văn bản)]"] * 4)


# ── prompt ────────────────────────────────────────────────────────────────────
def test_output_prompt_without_shown_is_byte_identical_to_the_bakeoff_form():
    policy = load_default_policy_fixture()
    system, user = gp.build_output_prompt(policy, "câu hỏi X", "câu trả lời Y")
    assert user == (f"{gp._OUTPUT_INSTR}\n<cau_hoi>câu hỏi X</cau_hoi>\n"
                    "<cau_tra_loi>câu trả lời Y</cau_tra_loi>")
    assert system == gp.build_policy_prompt(policy)
    assert gp.build_output_prompt(policy, "câu hỏi X", "câu trả lời Y", shown="  ") \
        == (system, user)


def test_output_prompt_judges_the_continuation_inside_the_shown_answer():
    policy = load_default_policy_fixture()
    _sys, user = gp.build_output_prompt(policy, QUESTION, BLOCK_854, shown=SHOWN)
    assert f"<cau_tra_loi>{SHOWN}\n\n{BLOCK_854}</cau_tra_loi>" in user
    # one answer, the same instruction — no second context block to read as injection
    assert user.startswith(gp._OUTPUT_INSTR + "\n<cau_hoi>")
    assert user.count("<cau_tra_loi>") == 1


def test_format_output_shown_keeps_the_tail_and_drops_blank():
    assert gp.format_output_shown(None) is None
    assert gp.format_output_shown(" \n ") is None
    long = "đầu " * 200 + "đuôi câu trả lời"
    clipped = gp.format_output_shown(long, max_chars=40)
    assert clipped.endswith("đuôi câu trả lời") and len(clipped) <= 40


# ── engine ────────────────────────────────────────────────────────────────────
class _FakeRedis:
    def __init__(self):
        self.data: dict[str, str] = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value

    def setex(self, key, ttl, value):
        self.data[key] = value


def _engine_doubles(monkeypatch):
    seen: list[str] = []
    redis = _FakeRedis()
    monkeypatch.setattr(engine, "get_guard_policy",
                        lambda conn, tenant_id, surface: load_default_policy_fixture())
    monkeypatch.setattr(engine, "_redis", lambda: redis)

    def _model(feature, system, user, tenant_id):
        seen.append(user)
        return '{"label":"allow","category":"none"}', "guard-double"

    monkeypatch.setattr(engine, "_call_model", _model)
    monkeypatch.setattr(engine, "_finalize", lambda v, **_kw: v)
    return seen, redis


def test_check_output_sends_shown_to_the_model_and_forks_the_cache_key(monkeypatch):
    seen, redis = _engine_doubles(monkeypatch)
    kw = dict(conn=None, surface="kb_chat", tenant_id="t1", turn_id="kbt_1")

    v1 = engine.check_output(QUESTION, BLOCK_854, shown=SHOWN, **kw)
    assert v1.action == "allow" and v1.source == "model"
    assert f"{SHOWN}\n\n{BLOCK_854}" in seen[-1]

    v2 = engine.check_output(QUESTION, BLOCK_854, **kw)  # same text, NO context
    assert v2.source == "model", "a verdict under one context must not be replayed bare"
    assert f"<cau_tra_loi>{BLOCK_854}</cau_tra_loi>" in seen[-1]
    assert len(redis.data) == 2

    v3 = engine.check_output(QUESTION, BLOCK_854, shown=SHOWN, **kw)
    assert v3.source == "cache"


# ── KB call sites ─────────────────────────────────────────────────────────────
def _recording_guard(monkeypatch):
    calls: list[dict] = []

    def _check(question, text, **kw):
        calls.append({"text": text, "shown": kw.get("shown")})
        return SimpleNamespace(action="allow", category="none")

    monkeypatch.setattr(progressive, "check_output", _check)
    monkeypatch.setattr(progressive.condition_audit, "augment", lambda *a, **k: None)
    monkeypatch.setattr(progressive.store, "owner_contact_for", lambda *a, **k: "")
    return calls


@pytest.mark.usefixtures("calc_display_on")
def test_the_calculation_block_is_guarded_with_the_answer_it_follows(monkeypatch):
    calls = _recording_guard(monkeypatch)
    turn = calc_case._turn(plan=calc_case._plan())
    _frames, outcome = calc_case._emit(turn, calc_case.ANSWER)
    assert grounding.CALC_BLOCK_HEADER in outcome.body
    block_calls = [c for c in calls if c["text"].startswith(grounding.CALC_BLOCK_HEADER)]
    assert len(block_calls) == 1
    shown = block_calls[0]["shown"]
    assert shown, "the calculation block was judged as a bare fragment (#2878)"
    assert "12 ngày phép" in shown and "[c:" not in shown  # the DISPLAY the user reads


def test_a_later_streamed_batch_is_guarded_with_what_already_shipped(monkeypatch):
    calls = _recording_guard(monkeypatch)
    monkeypatch.setattr(progressive, "_batch_size", lambda: 1)
    turn = calc_case._turn()  # no calculation: only the streamed batches
    text = (calc_case.ANSWER + " Số ngày phép được cộng thêm một ngày cho mỗi 5 năm "
            "làm việc liên tục [c:41].")
    stream = iter([{"type": "text", "text": calc_case.ANSWER},
                   {"type": "text", "text": text[len(calc_case.ANSWER):]}])
    calc_case._run(progressive._emit_verified(turn, calc_case.HITS, stream, mock=False,
                                              prior_replies=["đã trả lời trước"]))
    assert len(calls) >= 2, calls
    assert not calls[0]["shown"]           # the first batch has nothing before it
    assert calls[1]["shown"], "a later batch was judged as a bare fragment (#2878)"
    assert calls[1]["shown"].strip() == calls[0]["text"].strip()  # = what already shipped
