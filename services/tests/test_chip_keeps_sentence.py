"""A chip answering a clarify keeps the person's sentence for slot filling (#1595).

The bug (golden2 check ``p2`` on EKS): "xin nghỉ phép thứ 3 tuần sau, lý do việc gia
đình" always ends in ``clarify``; tapping the "Xin nghỉ phép" chip rendered the form
with ``start_date = ""`` / ``source=default``. ``run_turn`` re-read the answered turn's
sentence for a FORM only — a chip carries no text, so the gateway and ``derive_date``
ran on the workflow TITLE.

Fix (one rule, ``chat_answered_turn.answered_turn_text``): a chip that is one of the
router's readings of ``of_turn``'s sentence (that turn clarified, or ranked the label)
re-reads the sentence from the turn's own ``intent_event`` row, exactly like a form.
Revert the fix and :func:`test_a_chip_after_a_dated_clarify_fills_the_dates` goes RED.

Real PG for the audit row (the row the production code reads); the gateway decision
itself is stubbed, as in ``test_surface_cowork_definition.py``.
"""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.ai import surface_cowork
from services.runtime.intent import events

TENANT = "fptshop"
WHO = "nv.leave"
TODAY = date(2026, 10, 16)  # the tenant's calendar day (Friday) ⇒ "thứ 3 tuần sau" = 10-20
SENTENCE = "xin nghỉ phép thứ 3 tuần sau, lý do việc gia đình"
LEAVE = "workflow:wf_leave_request"
TITLE = "Xin nghỉ phép"

DEFINITION = {
    "workflow_id": "wf_leave_request", "name": TITLE, "worker_id": "wk_hr_leave_v1",
    "definition": {
        "workflow_id": "wf_leave_request", "tenant_timezone": "Asia/Ho_Chi_Minh",
        "inputs": [{"name": "start_date", "type": "date", "label": "Ngày bắt đầu",
                    "required": True, "advanced": False}],
        "steps": [{"id": "submit"}],
    },
}


class _Principal:
    username = WHO


class _Plan:
    kind = "run_workflow"
    target = LEAVE
    params: dict = {}
    missing = ("start_date",)
    plan_hash = "sha256:feedface"
    gate = "ask"


class _Missing:
    outcome = "clarify"
    reason = "missing_params"
    turn_id = "turn_chip_000000001"
    question = "Em cần thêm thông tin để chạy việc này."
    options: tuple = ()
    plan = _Plan()
    t0_top: tuple = ()


class _Allowed:
    labels = (LEAVE, "kb:default")
    titles = {LEAVE: TITLE}

    def title_of(self, label: str) -> str:
        return self.titles.get(label, label)


@pytest.fixture
def routed(monkeypatch):
    """The texts the gateway was asked to route (the real ``run_turn`` decides them)."""
    seen: list[str] = []

    def _route(conn, **kw):
        seen.append(kw["text"])
        return _Missing()

    monkeypatch.setattr(surface_cowork, "route_turn", _route)
    monkeypatch.setattr(surface_cowork, "definition_of",
                        lambda conn, label, tenant_id: dict(DEFINITION)
                        if label == LEAVE else {})
    monkeypatch.setattr("services.runtime.intent.context.allowed_labels",
                        lambda conn, principal, **kw: _Allowed())
    return seen


def _event(conn, turn: str, *, decision: str, t0_top=(), sub: str = WHO) -> None:
    events.write_intent_event(conn, tenant_id=TENANT, principal_sub=sub, surface="cowork",
                              turn_id=turn, text_redacted=SENTENCE, decision=decision,
                              t0_top=t0_top)


def _chip(conn, of_turn: str, label: str = LEAVE):
    return surface_cowork.run_turn(conn, principal=_Principal(), tenant_id=TENANT,
                                   kind="chip", text="", label=label, of_turn=of_turn,
                                   today=TODAY)


def _start_date(result) -> dict:
    assert [c["card"] for c in result.cards] == ["form"]
    return {f["name"]: f for f in result.cards[0]["fields"]}["start_date"]


def test_a_chip_after_a_dated_clarify_fills_the_dates(pg_conn, routed):
    _event(pg_conn, "turn_clarify_01", decision="clarify",
           t0_top=[{"label": LEAVE, "score": 0.9}, {"label": "kb:default", "score": 0.89}])
    field = _start_date(_chip(pg_conn, "turn_clarify_01"))
    assert routed == [SENTENCE], "the chip must route the person's sentence, not the title"
    assert field["value"] == "2026-10-20" and field["source"] == "derived"


def test_the_kb_option_of_a_clarify_also_carries_the_sentence(pg_conn, routed):
    """Every clarify option is a reading of the sentence — the KB one included."""
    _event(pg_conn, "turn_clarify_02", decision="clarify")
    _chip(pg_conn, "turn_clarify_02", label="kb:default")
    assert routed == [SENTENCE]


def test_a_ranked_chip_after_an_answer_carries_the_sentence(pg_conn, routed):
    """The workflow chips after a KB answer come from that turn's own ``t0_top``."""
    _event(pg_conn, "turn_answer_01", decision="route",
           t0_top=[{"label": "kb:default", "score": 0.8}, {"label": LEAVE, "score": 0.7}])
    assert _start_date(_chip(pg_conn, "turn_answer_01"))["value"] == "2026-10-20"


def test_an_authored_follow_up_chip_is_a_new_request(pg_conn, routed):
    """A ``next_steps`` chip the router never read from the sentence keeps its title."""
    _event(pg_conn, "turn_run_01", decision="route",
           t0_top=[{"label": "workflow:wf_other", "score": 0.9}])
    field = _start_date(_chip(pg_conn, "turn_run_01"))
    assert routed == [TITLE] and field["source"] == "default" and field["value"] == ""


def test_another_persons_turn_is_never_read(pg_conn, routed):
    _event(pg_conn, "turn_clarify_03", decision="clarify", sub="someone.else")
    _chip(pg_conn, "turn_clarify_03")
    assert routed == [TITLE]


def test_a_form_still_reads_the_sentence_it_answers(pg_conn, routed):
    _event(pg_conn, "turn_missing_01", decision="missing")
    surface_cowork.run_turn(pg_conn, principal=_Principal(), tenant_id=TENANT, kind="form",
                            text="", label=LEAVE, values={"start_date": "2026-10-21"},
                            of_turn="turn_missing_01", today=TODAY)
    assert routed == [SENTENCE]
