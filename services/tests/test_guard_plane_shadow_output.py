"""S3: each streamed KB output batch is shadowed with its question, before the block return."""

from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer_cache as cache_mod
from services.runtime.ai import kb_answer_progressive as progressive
from services.runtime.ai.guard import GuardVerdict
from services.runtime.ai.guard.prompt import build_output_prompt, format_output_shown
from services.runtime.ai.kb_answer_verify import VerifyResult
from services.tests._guard_plane_shadow_support import (
    QUESTION,
    RecordingShadow,
    TEXT,
    TURN_ID,
    fake_turn,
    install_shadow,
    shadow_module,
)

FIRST = "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
SECOND = "Thử việc không thuộc đối tượng áp dụng [c:1]. "


def _drain(gen):
    frames = []
    while True:
        try:
            frames.append(next(gen))
        except StopIteration as stop:
            return frames, stop.value


def _stream(*chunks):
    for chunk in chunks:
        yield {"type": "text", "text": chunk}


def test_kb_output_batch_shadowed(monkeypatch):
    events: list = []
    shadow = RecordingShadow(events)
    install_shadow(monkeypatch, shadow)
    verdicts = iter(
        [
            GuardVerdict("allow", "none", "output", "model", 3),
            GuardVerdict("block", "politics", "output", "model", 3),
        ]
    )

    def fake_check_output(question, text, **kw):
        events.append(("legacy", text, question, kw.get("shown")))
        return next(verdicts)

    monkeypatch.setattr(progressive, "check_output", fake_check_output)
    monkeypatch.setattr(
        progressive, "verify_answer", lambda body, hits, **kw: VerifyResult(ok=True, cited_ids=(1,))
    )
    monkeypatch.setattr(progressive, "_batch_size", lambda: 1)

    turn = fake_turn(search_question=QUESTION)
    frames, outcome = _drain(
        progressive._emit_verified(turn, [], _stream(FIRST, SECOND), mock=False, prior_replies=[])
    )

    kinds = [e[0] for e in events]
    assert kinds == ["legacy", "shadow", "legacy", "shadow"]
    first_text, second_text = events[0][1], events[2][1]
    assert events[0][2] == QUESTION and events[2][2] == QUESTION
    # The legacy guard judged each batch with what was already on screen (#2878)…
    assert events[0][3] == ""
    assert events[2][3] == first_text
    assert len(shadow.calls) == 2
    assert [c["check_id"] for c in shadow.calls] == [f"{TURN_ID}:output:1", f"{TURN_ID}:output:2"]
    # … so the shadow must judge the SAME text: the shown tail, then the batch.
    for call, (text, shown) in zip(
        shadow.calls, [(first_text, events[0][3]), (second_text, events[2][3])]
    ):
        assert call["hook"] == "output"
        assert call["surface"] == "kb_chat"
        assert call["context"] == QUESTION
        user = build_output_prompt({}, QUESTION, text, shown=format_output_shown(shown))[1]
        assert f"<cau_tra_loi>{call['text']}</cau_tra_loi>" in user
    assert shadow.calls[1]["legacy"].action == "block"
    assert outcome == cache_mod.ComposeOutcome(cache_mod.GUARD_BLOCKED)
    shipped = "".join(f["data"]["text"] for f in frames if f["event"] == "delta")
    assert first_text.strip() in shipped
    assert second_text.strip() not in shipped


@pytest.mark.parametrize(
    "shown",
    ["x" * 500, "   \n\t "],
    ids=["shown-tail-clipped", "blank-shown-leaves-text"],
)
def test_shadow_check_joins_the_shown_tail(monkeypatch, shown):
    """shadow_check joins the shown text exactly as the legacy guard judged it."""
    shadow = RecordingShadow()
    mod = shadow_module()  # reload first: install_shadow's reload would undo the patch
    install_shadow(monkeypatch, shadow)
    mod.shadow_check(
        f"{TURN_ID}:output:9",
        "output",
        TEXT,
        QUESTION,
        GuardVerdict("allow", "none", "output", "model", 3),
        shown=shown,
    )
    user = build_output_prompt({}, QUESTION, TEXT, shown=format_output_shown(shown))[1]
    assert f"<cau_tra_loi>{shadow.calls[0]['text']}</cau_tra_loi>" in user
