"""TD-2204: an Intent Gateway card is not a correct KB answer in the golden score.

When the gateway catches a Portal turn it answers with ONE ``done`` frame
(``services/api/_intent_chat._done``): ``verdict="answered"``, ``tier="intent"``, no
citations, a ``cards`` list. ``kb_golden_score`` used to read that as a KB answer, so
every turn the intent layer intercepted raised STRICT verdict accuracy. These tests pin
the marker (``done.tier``, both sides of the boundary) and the scoring, and go red when
the fix in ``kb_golden_score.score_turn`` is reverted.

Pure: no DB, no model, no cluster.
"""
from __future__ import annotations

from services.runtime.ai.eval import kb_golden_score as scorer


class _NoSimilarity(scorer.Similarity):
    def __init__(self):  # noqa: D107 - test double, skips model loading
        self.available = False
        self.reason = "test: disabled"
        self._provider = None


class _NoTone(scorer.Tone):
    def __init__(self):  # noqa: D107 - test double
        self.available = False
        self._mod = None


_EXPECT_ANSWER = {"verdict": "answered", "reference_answer": "", "key_facts": [],
                  "must_not": [], "accept": []}


def _observed(done: dict) -> dict:
    return {"done": done, "error": None, "rewrite": None, "tool_calls": [],
            "stream_text": "", "latency_s": 0.4}


def _card_done(**overrides) -> dict:
    """The frame ``_intent_chat._done`` emits for a clarify card, as recorded."""
    done = {"reply": "Anh chị muốn làm việc nào ạ?", "verdict": "answered",
            "tier": "intent", "intent": "kb:policy_question", "turn_id": "kbt_x",
            "conversation_id": None, "message_id": None,
            "cards": [{"kind": "clarify", "question": "Anh chị muốn làm việc nào ạ?"}]}
    done.update(overrides)
    return done


def _score(done: dict, expect: dict = _EXPECT_ANSWER) -> dict:
    return scorer.score_turn(expect, _observed(done), similarity=_NoSimilarity(),
                             tone=_NoTone())


def test_the_marker_is_the_tier_the_api_writes():
    """Boundary: the scorer's marker is the producer's constant, not a copy that drifts."""
    from services.api._intent_chat import TIER_INTENT, _done

    assert scorer.TIER_INTENT == TIER_INTENT
    frame = _done(reply="x", cards=[], turn_id="t", intent="kb:x", conversation_id=None)
    assert frame["data"]["tier"] == scorer.TIER_INTENT
    assert frame["data"]["verdict"] == "answered"
    assert "citations" not in frame["data"]  # → the wire default: none


def test_an_intent_clarify_card_is_not_a_correct_answer():
    row = _score(_card_done())
    assert row["verdict"] == scorer.INTENT_CARD
    assert row["intent_card"] is True
    assert row["verdict_match"] is False and row["verdict_ok"] is False
    # Not a KB answer: it must not also be booked as an ungrounded KB answer.
    assert row["answered"] is False and row["citation_missing_on_answer"] is False


def test_a_run_confirm_card_is_caught_too():
    # The marker is ``tier``, whatever card kind the gateway rendered.
    row = _score(_card_done(cards=[{"kind": "confirm"}], intent="workflow:wf_1"))
    assert row["verdict"] == scorer.INTENT_CARD and not row["verdict_ok"]


def test_a_kb_answer_without_citation_keeps_the_kb_rule():
    """A KB tier with 0 citations is still an ``answered`` turn (flagged as R-07)."""
    row = _score({"verdict": "answered", "tier": "T2", "reply": "12 ngày",
                  "citations": []})
    assert row["verdict"] == "answered" and row["verdict_match"]
    assert row["intent_card"] is False and row["citation_missing_on_answer"]


def test_an_old_run_without_tier_scores_as_before():
    """Documented choice: a recorded ``done`` with no ``tier`` predates the gateway
    (``tier`` is in every frame since the done contract was pinned), so it cannot
    hold a card — the pre-TD-2204 rule is right for it, not a silent guess."""
    row = _score({"verdict": "answered", "reply": "12 ngày", "citations": []})
    assert row["verdict"] == "answered" and row["verdict_match"]
    assert row["intent_card"] is False


def test_a_probe_may_accept_the_card_explicitly_but_only_leniently():
    expect = {**_EXPECT_ANSWER, "accept": [scorer.INTENT_CARD]}
    row = _score(_card_done(), expect)
    assert row["verdict_ok"] is True and row["verdict_match"] is False


def test_strict_accuracy_drops_and_the_card_is_counted():
    """The headline change is STRICT (rules §7.2), reported as such, with a count."""
    rows = [
        {**_score({"verdict": "answered", "tier": "T2", "reply": "12 ngày",
                   "citations": [{"title": "Quy định"}]}), "question": "a"},
        {**_score(_card_done()), "question": "b"},
    ]
    agg = scorer.aggregate(rows)
    assert agg["verdict_accuracy"] == 0.5
    assert agg["verdict_accuracy_lenient"] == 0.5
    assert agg["intent_card_turns"] == 1
    assert agg["answered_share"] == 0.5


def test_confusion_has_a_column_for_the_card():
    row = {**_score(_card_done()), "expected_verdict": "answered"}
    matrix = scorer.confusion([row])
    assert matrix["answered"][scorer.INTENT_CARD] == 1
    assert matrix["answered"]["answered"] == 0
