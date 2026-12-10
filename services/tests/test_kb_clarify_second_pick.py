"""#3003 — the SECOND button of one ask-back bubble answers THAT button.

Spec ``kb-chat-clarify-pick`` R-10..R-12. Measured on dev (``kbc_588e88530b2f``,
``kbc_0b275c3c7bd3``): after press A was answered, press B was rewritten to A's
wording, pinned to it, and anchored to A's document, then refused.

The fixture is that transcript. Pure unit tests (no DB, no model).

Red-when-removed:

* R-10 ``picked`` → make ``kb_answer._turn_body`` call ``pinned`` for a press, or
  make ``picked_question`` read the newest non-empty ``standalone_question``;
* R-11 → drop the ``if picked:`` early return in ``kb_evidence_admit.candidates``;
* R-12 → make ``ask_back_row`` look at the newest assistant row only.
"""
from __future__ import annotations

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_clarify_pick as clarify
from services.runtime.ai import kb_evidence_admit as admit
from services.runtime.ai import kb_followup_topic as followup
DOC_A, DOC_B = 324, 325  # staff / manager policy
A_TEXT = "Hạn mức khám: tối đa 700.000 đồng/người."
B_TEXT = "Hạn mức khám: tối đa 2.500.000 đồng/người."


def _hit(document_id: int, *, score: float, text: str) -> dict:
    return {"chunk_id": document_id, "document_id": document_id, "score": score,
            "fts_rank": 1, "vector_rank": 1, "vector_score": 0.8, "text": text,
            "title": "Khám sức khoẻ", "section_path": "Hạn mức", "section_id": document_id}


QUESTION = "chi phí khám sức khoẻ định kì là bao nhiêu?"
STAFF, MANAGER = 2941, 2942
OPTIONS = [
    {"label": "cấp nhân viên", "section_id": STAFF, "document_title": "Khám cấp nhân viên"},
    {"label": "cho cấp quản lý", "section_id": MANAGER, "document_title": "Khám cấp quản lý"},
]


def _user(content: str = QUESTION, picked: dict | None = None) -> dict:
    return {"role": "user", "content": content, "verdict": None, "citations": None,
            "standalone_question": None,
            "clarify_options": [picked] if picked else None}


def _ask_back(standalone: str = "") -> dict:
    return {"role": "assistant", "verdict": "needs_clarify", "citations": [],
            "standalone_question": standalone, "clarify_options": OPTIONS,
            "content": "Tím thấy mấy mục…"}


def _reply(verdict: str, standalone: str = "", cites: list | None = None) -> dict:
    return {"role": "assistant", "verdict": verdict, "citations": cites or [],
            "standalone_question": standalone, "clarify_options": None, "content": "…"}


def _after_two_presses() -> list[dict]:
    """The measured thread: ask-back, press MANAGER (answered), press STAFF (the model
    rewrote it to MANAGER's wording and refused), and now a third press."""
    return [
        _user(), _ask_back(),
        _user(picked=OPTIONS[1]), _reply("answered", cites=[{"document_id": DOC_B}]),
        _user(), _reply("abstained", standalone=f"{QUESTION[:-1]} cho cấp quản lý?"),
        _user(),
    ]


class _Turn:
    def __init__(self, rows: list[dict], question: str = QUESTION) -> None:
        self.turn_id = "kbt_test"
        self.tenant_id = None
        self.clean_question = question
        self.search_question = question
        self.standalone_question = ""
        self._kb_history_rows = list(rows)


# ── R-10 · a press is resolved from its own ask-back, not the thread's memory ──


def test_the_old_pin_replays_an_earlier_presses_rewrite():
    """Documents the defect: ``pinned_question`` walks oldest-first and returns the
    first NON-EMPTY resolution, i.e. the line the failed second press left behind."""
    got = followup.pinned_question(_after_two_presses(), QUESTION)
    assert got is not None and "quản lý" in got


def test_a_press_keeps_the_question_as_typed_not_an_earlier_presses_rewrite():
    turn = _Turn(_after_two_presses())

    got = clarify.picked(turn, STAFF)

    assert got.standalone_question == ""
    assert got.question == QUESTION
    assert turn.standalone_question == "" and turn.search_question == QUESTION
    assert not got.needs_clarify


def test_a_press_reuses_the_resolution_of_the_ask_back_that_offered_it():
    """A follow-up that was resolved BEFORE it was asked back keeps that wording."""
    resolved = "chi phí khám sức khoẻ định kì của nhân viên cửa hàng là bao nhiêu?"
    rows = [_user(), _ask_back(standalone=resolved), _user(picked=OPTIONS[1]),
            _reply("answered", cites=[{"document_id": DOC_B}]), _user()]
    turn = _Turn(rows)

    got = clarify.picked(turn, STAFF)

    assert got.standalone_question == resolved
    assert turn.standalone_question == resolved


def test_a_typed_repeat_still_uses_the_pin():
    """R-9 is untouched for a turn without a button: the pin replays the first
    non-empty resolution."""
    rows = [_user(), _reply("answered", standalone="câu đã viết lại"), _user()]
    assert followup.pinned_question(rows, QUESTION) == "câu đã viết lại"


# ── R-11 · a press is not anchored to the previous answer's document ──────────


def _anchored_turn() -> _Turn:
    return _Turn([_user(), _ask_back(), _user(picked=OPTIONS[1]),
                  _reply("answered", cites=[{"document_id": DOC_A}]), _user()])


def _pool() -> list[dict]:
    return [_hit(DOC_B, score=0.0170, text=B_TEXT), _hit(DOC_A, score=0.0164, text=A_TEXT)]


def test_a_typed_follow_up_is_still_anchored():
    kept = admit.candidates(_anchored_turn(), _pool()).hits
    assert {h["document_id"] for h in kept} == {DOC_A}


def test_a_press_keeps_the_document_it_chose():
    kept = admit.candidates(_anchored_turn(), _pool(), picked=True).hits
    assert {h["document_id"] for h in kept} == {DOC_A, DOC_B}


# ── R-12 · the ask-back is found even after an answer to an earlier press ─────


def test_ask_back_row_skips_the_answer_that_came_after_it():
    rows = _after_two_presses()

    found = clarify.ask_back_row(rows, STAFF)

    assert found is rows[1]


def test_ask_back_row_ignores_user_rows_and_unknown_sections():
    rows = [_user(picked=OPTIONS[0]), _reply("answered")]
    assert clarify.ask_back_row(rows, STAFF) is None
    assert clarify.ask_back_row(_after_two_presses(), 999) is None
    assert clarify.ask_back_row(_after_two_presses(), "x") is None


def test_the_user_row_of_a_second_press_records_the_button(monkeypatch):
    monkeypatch.setattr(kb_answer.store, "list_messages",
                        lambda *a, **k: _after_two_presses()[:-1])

    got = kb_answer._picked_option(object(), "t", "c", STAFF)

    assert got is not None and got["section_id"] == STAFF
    assert got["label"] == "cấp nhân viên"
    assert kb_answer._picked_option(object(), "t", "c", None) is None
