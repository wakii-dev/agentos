"""#2154 — W1-01 does not ask the requester back when the ticket has NO route.

No route = ``s07b_route.rows_mapped.0.workflow_id`` empty: the use case has no row in
``ams_use_case_routes``, or none was recognised. There is nothing to comment about (AMS picks the
workflow by hand), so ``s04_approval`` (the card) and ``s05_jira_add_comment`` (the comment) do
not run, and ``s07c_action`` says it was left to AMS — not that the requester was asked. A ticket
WITH a route and missing data is asked back as before. ``use_case_unknown`` is unchanged.

The rule reads the route value only — no use-case code in the guards (G0). Offline, no DB: guards
run through ``specs.guard`` and the skip reason through ``specs.run_terminal``, the functions the
engine calls (pattern of ``test_ams_w1_confirm_gate.py``).

Red when reverted: (a), (b) and the version test. (c) pins the unchanged path (it turns red if the
route clause over-blocks).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
W1_01 = "wf_ams_w1_01"
ASK_BACK_STEPS = ("s04_approval", "s05_jira_add_comment")
NO_ROUTE = ("Chưa nhận diện được quy trình xử lý cho ticket này ({why}) — AMS chọn quy trình "
            "và chạy tay.")
MISSING_INFO = ("Ticket còn thiếu thông tin — đã hỏi lại requester, chưa chuyển sang workflow "
                "use case.")
NOT_IN_TABLE = "XX-99.9"  # a code no row of the route table carries (asserted below)


def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == W1_01)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _routes() -> list[dict]:
    return next(t for t in _pack()["tables"] if t["name"] == "ams_use_case_routes")["rows"]


def _guard(step_id: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(_steps()[step_id]["guard"], vars_)


def _vars(rows_mapped: list, *, applies: int = 0, monitor: str = "", route_reason: str = "",
          blocked: int = 1) -> dict:
    """The W1-01 blackboard after s03/s05a/s07b/s07d for one ticket (the steps' own outputs)."""
    return {"s03_evaluator": {"verdict": {"blocked": blocked}},
            "s05a_ask_text": {"rows_derived": [{"posted_before": 0}]},
            "s07a_project_key": {"rows_derived": [{"route_reason": route_reason}]},
            "s07b_route": {"rows_mapped": rows_mapped},
            "s07d_fields": {"rows_derived": [{"applies": applies, "monitor": monitor}]}}


def _skip_reasons(vars_: dict) -> list[str]:
    """What ``s07c_action`` reports when its guard skipped it (the run's degrade reasons)."""
    from services.runtime.specs.run_terminal import degrade_causes

    step = _steps()["s07c_action"]
    return [text for text, _ in degrade_causes(
        [step], {step["id"]: {"skipped": True, "guard": step["guard"]}}, vars_=vars_)]


# ── (a) the use case is recognised, the route table has no row for it ─────────

def test_a_recognised_use_case_without_a_route_is_not_asked_back():
    assert NOT_IN_TABLE not in {r["use_case"] for r in _routes()}
    why = f"mã use case {NOT_IN_TABLE} không có trong bảng quy trình"
    vars_ = _vars([{"use_case": NOT_IN_TABLE, "workflow_id": None}], route_reason=why)
    assert vars_["s03_evaluator"]["verdict"]["blocked"] > 0
    for sid in ASK_BACK_STEPS:
        assert _guard(sid, vars_) is False, sid
        assert "s07b_route" in _steps()[sid]["depends_on"], sid
    assert _skip_reasons(vars_) == [NO_ROUTE.format(why=why)]


# ── (b) no use case recognised at all (use_case empty, route empty) ───────────

@pytest.mark.parametrize("rows_mapped", [
    [{"use_case": "", "workflow_id": ""}],
    [{"use_case": "", "workflow_id": None}],
    [],                                          # no route row at all
])
def test_a_ticket_without_a_recognised_use_case_is_not_asked_back(rows_mapped):
    vars_ = _vars(rows_mapped)
    for sid in ASK_BACK_STEPS:
        assert _guard(sid, vars_) is False, sid
    assert _skip_reasons(vars_) == [
        NO_ROUTE.format(why="mã use case không có trong bảng quy trình")]


def test_use_case_unknown_still_blocks_a_ticket_without_route():
    """Unchanged rule: the run still ends degraded with the reason; only the comment goes. Since
    #2559 it fires only for a route that is empty WITHOUT a cause (``route_cause == ''``): a
    recognised code whose workflow cannot run is ``use_case_unavailable`` instead."""
    checks = {c["id"]: c for c in _steps()["s03_evaluator"]["params"]["checks"]}
    assert checks["use_case_unknown"]["severity"] == "error"
    assert checks["use_case_unknown"]["conditions"] == [
        {"column": "route_workflow", "op": "==", "value": ""},
        {"column": "route_cause", "op": "==", "value": ""}]


# ── (c) a route and missing data: asked back as before ────────────────────────

def test_a_ticket_with_a_route_and_missing_data_is_still_asked_back():
    route = next(r for r in _routes() if r["workflow_id"])
    vars_ = _vars([{"use_case": route["use_case"], "workflow_id": route["workflow_id"]}],
                  applies=1, monitor="66096")
    for sid in ASK_BACK_STEPS:
        assert _guard(sid, vars_) is True, sid
    assert _skip_reasons(vars_) == [MISSING_INFO]
    # once is enough: the same text already on the ticket ⇒ no second comment
    vars_["s05a_ask_text"]["rows_derived"][0]["posted_before"] = 1
    assert [_guard(sid, vars_) for sid in ASK_BACK_STEPS] == [False, False]


def test_the_workflow_version_moved():
    assert tuple(int(x) for x in _wf()["version"].split(".")) >= (1, 39, 0)
