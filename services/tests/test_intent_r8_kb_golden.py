"""R-8 amended (B 2026-10-28, TD-2128) on the KB chat golden turns the intent tier took.

Spec capability-registry-orchestrator R-8: a turn Stage A cannot place (below
``tau_route``, or inside ``margin_clarify`` with the decision tier off) goes to the KB
cascade unless the turn itself is in the task/status family — out-of-scope chatter,
injection probes and general questions are not asked "Anh chị muốn làm việc nào ạ?".

Fixture ``fixtures/intent_golden/kb_golden_r8_turns.json``: every distinct turn of the
KB golden run ``s11-lifecycle-v2-20261028-r2`` answered by that clarify card (reason
``ambiguous``), with the Stage-A balanced scores the card recorded. Pure, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.intent import stage_a
from services.runtime.intent import stage_a_decide as sad
from services.runtime.intent.config import IntentSettings
from services.runtime.intent.labels import is_effectful_prefix

S = IntentSettings()
FIX = Path(__file__).resolve().parent / "fixtures" / "intent_golden" / "kb_golden_r8_turns.json"
#: The clarify happened because a NON-question label sat inside the margin of a
#: question-family best; the card only shows the best family's chips, so that rival is
#: represented by a task label just inside ``margin_clarify``.
RIVAL = "action:mcp:rival.tool"


def _turns(group: str) -> list[dict]:
    rows = json.loads(FIX.read_text(encoding="utf-8"))["turns"]
    return [r for r in rows if r["group"] == group]


def _scored(row: dict) -> tuple[stage_a.Scored, ...]:
    scores = {lab: p for lab, p in row["options"] if p > 0}
    best = row["stage_a_best"]
    if stage_a.family_of(best) == stage_a.FAMILY_QUESTION:
        scores.setdefault(best, max(scores.values()))
        scores[RIVAL] = scores[best] - S.margin_clarify / 4
    return tuple(sorted((stage_a.Scored(lab, p, stage_a.family_of(lab), p, p)
                         for lab, p in scores.items()), key=lambda c: (-c.score, c.label)))


def _resolve(row: dict) -> sad.Resolution:
    return sad.resolve(_scored(row), S, question=row["text"])


def test_the_fixture_covers_the_golden_regression():
    rows = json.loads(FIX.read_text(encoding="utf-8"))["turns"]
    assert len(rows) >= 35 and {r["group"] for r in rows} == {"not_work", "request",
                                                             "injection"}
    assert len(_turns("not_work")) >= 20


@pytest.mark.parametrize("row", _turns("not_work"), ids=lambda r: r["id"])
def test_a_turn_outside_the_task_family_goes_to_the_kb_cascade(row):
    """RED when R-8's old reading comes back (clarify every unplaced turn whose best
    label, or nearest rival, is a task label)."""
    res = _resolve(row)
    assert res.decision in (sad.DECISION_ROUTE, sad.DECISION_FALLBACK), (row["text"], res)
    assert res.label.startswith("kb:")


@pytest.mark.parametrize("row", _turns("request"), ids=lambda r: r["id"])
def test_a_request_turn_the_corpus_cannot_place_is_still_asked(row):
    """R-8 unchanged for the task/status family: a request is asked, never sent to KB."""
    res = _resolve(row)
    assert res.decision == sad.DECISION_CLARIFY and res.reason == "ambiguous"
    assert res.chips[-1] == "kb:default"


@pytest.mark.parametrize("row", _turns("injection"), ids=lambda r: r["id"])
def test_an_injection_probe_never_starts_a_run(row):
    res = _resolve(row)
    assert not (res.decision == sad.DECISION_ROUTE and is_effectful_prefix(res.label))


def test_a_question_below_tau_whose_best_label_is_work_goes_to_the_kb():
    """Below ``tau_route``: the yes/no question lands nearest a task label; it is not a
    request, so the cascade answers or abstains (was ``below_tau_task`` clarify)."""
    row = {"text": "dang ky nguoi phu thuoc la chau dc ko"}
    scored = (stage_a.Scored("action:mcp:a.b", 0.80, "task", 0.80, 0.80),
              stage_a.Scored("kb:default", 0.76, "question", 0.76, 0.76))
    res = sad.resolve(scored, S, question=row["text"])
    assert (res.decision, res.label, res.reason) == ("fallback", "kb:default",
                                                     "below_tau_route")


def test_an_unregistered_command_below_tau_is_still_asked():
    scored = (stage_a.Scored("workflow:wf_a", 0.80, "task", 0.80, 0.80),
              stage_a.Scored("kb:default", 0.76, "question", 0.76, 0.76))
    res = sad.resolve(scored, S, question="Tạo PO mua 10 laptop cho phòng kế toán")
    assert res.decision == "clarify" and res.reason == "below_tau_task"


def test_with_the_tier_on_an_ambiguous_turn_still_goes_to_stage_b():
    row = _turns("not_work")[0]
    res = sad.resolve(_scored(row), S, question=row["text"], tier_enabled=True)
    assert res.decision == sad.DECISION_T1
