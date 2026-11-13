"""A free-text turn must reach the typed FORM, not a formless clarify.

The bug this pins (found by running Golden 2 through the real ingress, not by a
unit test): ``run_turn`` resolved the workflow definition from the label the
CLIENT sent. A chip or form turn carries one, a plain ``text`` turn does not —
discovering the target is the router's whole job — so on the real "log giúp nghỉ
phép thứ 3 tuần sau" turn the definition was empty, and the ``missing_params``
branch fell back to ``clarify`` with ZERO options: a dead end for the user
instead of the form that collects exactly what is missing.

Fix (one place, right layer): resolve the definition from ``plan.target``. Revert
that and :func:`test_a_text_turn_renders_the_form_from_the_plan_target` goes RED.
"""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.ai import surface_cowork

TODAY = date(2026, 10, 16)  # a Friday — "thứ 3 tuần sau" is 2026-10-20

LABEL = "workflow:wf_leave_request"

DEFINITION = {
    "workflow_id": "wf_leave_request",
    "name": "Xin nghỉ phép",
    "worker_id": "wk_hr_leave_v1",
    "definition": {
        "workflow_id": "wf_leave_request",
        "tenant_timezone": "Asia/Ho_Chi_Minh",
        "inputs": [
            {"name": "start_date", "type": "date", "label": "Ngày bắt đầu",
             "required": True, "advanced": False},
            {"name": "days", "type": "integer", "label": "Số ngày",
             "required": True, "advanced": False, "min": 1, "max": 30,
             "default": 1},
            {"name": "leave_type", "type": "enum", "label": "Loại phép",
             "required": True, "advanced": True,
             "values": ["annual", "sick", "unpaid"], "default": "annual"},
        ],
        "steps": [{"id": "check_balance"}],
    },
}


class _Plan:
    kind = "run_workflow"
    target = LABEL
    params: dict = {}
    missing = ("start_date", "days", "leave_type")
    plan_hash = "sha256:deadbeef"
    gate = "ask"


class _Outcome:
    outcome = "clarify"
    reason = "missing_params"
    turn_id = "turn_abc123456789"
    question = "Em cần thêm thông tin để chạy việc này."
    options: tuple = ()
    plan = _Plan()
    t0_top: tuple = ()


class _Allowed:
    labels = (LABEL, "kb:default")
    titles = {LABEL: "Xin nghỉ phép"}

    def title_of(self, label: str) -> str:
        return self.titles.get(label, label)


@pytest.fixture()
def patched(monkeypatch):
    """Everything around the decision is stubbed; the decision itself is real."""
    seen: list[str | None] = []

    def _definition_of(conn, label, tenant_id):
        seen.append(label)
        # The REAL function answers {} for anything that is not this workflow —
        # including ``None``/"" — which is exactly how the bug surfaced.
        return dict(DEFINITION) if label == LABEL else {}

    monkeypatch.setattr(surface_cowork, "definition_of", _definition_of)
    monkeypatch.setattr(surface_cowork, "route_turn",
                        lambda conn, **kw: _Outcome())
    monkeypatch.setattr(
        "services.runtime.intent.context.allowed_labels",
        lambda conn, principal, **kw: _Allowed())
    return seen


def test_a_text_turn_renders_the_form_from_the_plan_target(patched):
    result = surface_cowork.run_turn(
        object(), principal=object(), tenant_id="fptshop", kind="text",
        text="log giúp nghỉ phép thứ 3 tuần sau", label=None, today=TODAY)
    kinds = [card["card"] for card in result.cards]
    assert kinds == ["form"], (
        "a text turn whose router found the workflow must get the typed form; "
        f"got {kinds} (a formless clarify is a dead end for the user)")
    form = result.cards[0]
    assert form["form_id"] == LABEL
    assert form["turn_id"] == _Outcome.turn_id
    assert form["plan_hash"] == _Plan.plan_hash
    names = {field["name"]: field for field in form["fields"]}
    assert names["start_date"]["value"] == "2026-10-20", (
        "the date is computed by CODE from the person's own words")
    assert names["start_date"]["source"] == "derived"
    assert names["days"]["required"] is True
    # Only what is still missing is asked (access-request-chat-self-service R-2 / OQ-10):
    # the missing technical field is a field, nothing goes to `advanced`.
    assert form["advanced"] == [] and "leave_type" in names
    assert LABEL in patched, "the definition must be looked up by plan.target"


def test_a_chip_turn_still_works_without_a_second_lookup(patched):
    """The label path is unchanged: when the client already named the target the
    first lookup answers and the plan-target lookup is a no-op."""
    result = surface_cowork.run_turn(
        object(), principal=object(), tenant_id="fptshop", kind="chip",
        text="Xin nghỉ phép", label=LABEL, today=TODAY)
    assert [card["card"] for card in result.cards] == ["form"]
    assert patched == [LABEL], "no redundant definition lookup for a chip turn"


def test_a_clarify_without_a_workflow_plan_stays_a_clarify(monkeypatch):
    """Guard against over-correction: an ambiguous turn (no workflow target) must
    still render the choices, never an invented form."""
    class _Ambiguous(_Outcome):
        reason = "low_confidence"
        plan = None
        options = ({"label": LABEL, "title": "Xin nghỉ phép", "p": 0.52},
                   {"label": "kb:default", "title": "Hỏi đáp", "p": 0.48})

    monkeypatch.setattr(surface_cowork, "definition_of",
                        lambda conn, label, tenant_id: {})
    monkeypatch.setattr(surface_cowork, "route_turn",
                        lambda conn, **kw: _Ambiguous())
    monkeypatch.setattr(
        "services.runtime.intent.context.allowed_labels",
        lambda conn, principal, **kw: _Allowed())
    result = surface_cowork.run_turn(
        object(), principal=object(), tenant_id="fptshop", kind="text",
        text="nghỉ phép", label=None, today=TODAY)
    assert [card["card"] for card in result.cards] == ["clarify"]
    assert len(result.cards[0]["options"]) == 2
