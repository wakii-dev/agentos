"""#2517: a use-case run that hands nothing back ⇒ Assignee = Monitor + ONE comment, status kept.

Owner 2026-11-26 (option 2). After #2515, a routed use case that concludes by itself
(``ams_use_case_routes.concludes``) and ends WITHOUT handing a conclusion / reply to WF-W1-02 /
WF-W1-04 (degraded, failed, a guarded stop, a rejected card) left the ticket OPEN with Monitor +
PL, no Assignee, nobody told. Reproduced: FADS-52688 run_1e6787568ea2466b (INC-21.1, every lookup
failed ⇒ ``s05h_handoff`` skipped by its ``degrade_when_skipped``).

One shared mechanism (no use-case if): W1-01 ``s07c_action`` declares ``on_no_handback`` (the
``workflow_handoff`` 1.7.0 option, ``when`` = the route's ``concludes``); ``start_handoff`` stamps
it on the child; the engine's terminal write (``workflow_no_handback.finish_run``) makes ONE
fallback hand to W1-02 (``no_conclusion`` + the first sentence of the degrade reason) when the run
handed nothing to W1-02 / W1-04. W1-02 takes its existing ``uc_unassigned`` lane and writes ONE
fixed Jira comment; the degrade reason is shown only on the AgentOS card (owner 2026-11-26:
degrade texts never reach Jira). A cancelled run never fires: a cancel surfacing as a failure
(``is_cancellation``) skips the tail, and ``start_handoff`` refuses the hand of a cancelled run.
"""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

import pytest

from services.runtime.specs import no_handback as nh
from services.tests import test_s1_w1_02_pic_evidence as engine
from services.tests._pack_step_params import resolved_spec
from services.tests.test_ams_w1_02_conclusion_approval import (
    W1, _derive, _guard, _resolve, _run_vars, _steps,
)

definitions = engine.definitions
FIXTURES = Path(__file__).parent / "fixtures"
CASE = "no_conclusion_monitor_lane_2517"
NOT_OPEN_CASE = "no_conclusion_not_open_keeps_assignee_2517"
CONTRACT = {"targets": ["wf_ams_w1_02", "wf_ams_w1_04"], "target_workflow": "wf_ams_w1_02",
            "item_key": "FADS-52688:conclusion", "single_card": True,
            "business_keys": ["monitor", "no_conclusion", "no_conclusion_reason"],
            "reason_input": "no_conclusion_reason",
            "handoff_inputs": {"issue_key": "FADS-52688", "project_key": "FADS",
                               "issue_type": "Incident", "monitor": "70480",
                               "no_conclusion": True}}
#: The INC-21.1 degrade sentence of FADS-52688 (``s05h_handoff`` case ``lookup_failed``),
#: rendered by the engine's own rule from the pack's template (the failed-SKU text is a sample).
FADS_52688 = ("Chưa tra được SKU nào của ticket trên RSA ICT / PIM: SKU 00123456 (lỗi tra cứu)"
              " — chưa kết luận, chưa chuyển WF-W1-02; AMS kiểm tra lại mã shop / mã sản phẩm"
              " rồi chạy lại.")
#: The sentence stored in the recorded Temporal histories.
CLEAN = "Chưa có dữ liệu thanh toán của đợt trên cổng thanh toán — chưa kết luận."
VACCINE_REASON = ("Chưa xác định được cổng thanh toán đã ghi nhận khoản của đợt này hay chưa. "
                  "AMS kiểm tra và xử lý tiếp.")
#: The ONE Jira sentence of a fallback run (owner 2026-11-26, verbatim).
DEFAULT_LINE = "Chưa kiểm được, AMS xử lý tay: lượt kiểm tra tự động chưa ra kết luận cho ticket này."


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _wf(wid: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wid)


# ── pure decision (specs/no_handback) ───────────────────────────────────────────────────


@pytest.mark.parametrize("status", ["succeeded", "degraded", "failed", "partially_failed"])
def test_a_run_that_handed_nothing_hands_once_to_the_fallback(status):
    tail = nh.tail_handoff(CONTRACT, status=status, error=CLEAN, results={"s1": {"x": 1}})
    step, resolved = tail
    assert step == {"id": nh.STEP_ID, "inputs": {}}
    assert resolved["target_workflow"] == "wf_ams_w1_02"
    assert resolved["allowed_targets"] == ["wf_ams_w1_02"]
    assert resolved["item_key"] == "FADS-52688:conclusion" and resolved["single_card"] is True
    reason = resolved["inputs"]["no_conclusion_reason"]
    assert reason == (CLEAN if status == "degraded" else "")  # a failure text is never sent
    assert resolved["inputs"]["no_conclusion"] is True


@pytest.mark.parametrize("status", ["cancelled", "awaiting_approval", "running"])
def test_a_cancelled_or_waiting_run_never_hands(status):
    assert nh.tail_handoff(CONTRACT, status=status, error=None, results={}) is None


@pytest.mark.parametrize("target", ["wf_ams_w1_02", "wf_ams_w1_04.long_chau",
                                    "wf_ams_w1_02.fptshop"])
@pytest.mark.parametrize("reused", [False, True])
def test_a_run_that_handed_a_conclusion_or_reply_never_hands_again(target, reused):
    results = {"s05h_handoff": {"run_id": "run_c", "target_workflow": target, "handoff": True,
                                "reused": reused}}
    assert nh.tail_handoff(CONTRACT, status="degraded", error=CLEAN, results=results) is None


def test_a_hand_to_another_workflow_does_not_count():
    results = {"sx": {"run_id": "r", "target_workflow": "wf_ams_w1_021", "handoff": True}}
    assert nh.tail_handoff(CONTRACT, status="degraded", error=CLEAN, results=results)


def test_no_contract_no_hand():
    assert nh.tail_handoff(None, status="degraded", error=CLEAN, results={}) is None
    assert nh.contract_of({"_handoff": {"parent_run_id": "p"}}) is None
    assert nh.contract_of({}) is None


@pytest.mark.parametrize("when,stamped", [(True, True), ("true", True), ("True", True),
                                          (False, False), ("", False), (None, False),
                                          ("false", False)])
def test_stamp_follows_when(when, stamped):
    got = nh.stamp({**CONTRACT, "when": when})
    assert (got is not None) == stamped
    if got:
        assert "when" not in got and got["targets"] == CONTRACT["targets"]


def test_first_sentence_is_short_and_single():
    assert nh.first_sentence("Câu một. Câu hai.") == "Câu một."
    assert nh.first_sentence("Lý do A · Lý do B") == "Lý do A"
    assert nh.first_sentence("Dòng một\nDòng hai") == "Dòng một"
    long = nh.first_sentence("chữ " * 120)
    assert len(long) <= nh.MAX_REASON_CHARS and long.endswith("…")
    assert nh.first_sentence(None) == ""


@pytest.mark.parametrize("bad", [{}, {**CONTRACT, "targets": []}, {**CONTRACT, "oops": 1},
                                 {**CONTRACT, "reason_input": "bad name"},
                                 {**CONTRACT, "single_card": "yes"},
                                 {**CONTRACT, "single_card": False}])
def test_a_malformed_contract_is_refused_at_compile(bad):
    from services.runtime.activities.handoff_compile import HandoffStepError, compile_handoff_step

    step = {"id": "s1", "type": "handoff", "inputs": {
        "target_workflow": "wf_x", "inputs": {}, "item_key": "K", "on_no_handback": bad}}
    with pytest.raises(HandoffStepError, match="on_no_handback"):
        compile_handoff_step(step)


def test_start_handoff_stamps_only_a_true_contract():
    from services.runtime.activities.handoff import _no_handback

    assert _no_handback({"on_no_handback": {**CONTRACT, "when": True}}) == {
        "on_no_handback": CONTRACT}
    assert _no_handback({"on_no_handback": {**CONTRACT, "when": False}}) == {}
    assert _no_handback({}) == {}


# ── W1-01: the contract is declared once, from the route column ─────────────────────────


def _s07c_compiled() -> dict:
    from services.runtime.activities.handoff_compile import compile_handoff_step

    step = next(s for s in _wf("wf_ams_w1_01")["definition"]["steps"] if s["id"] == "s07c_action")
    return compile_handoff_step({"id": step["id"], "type": "ai_generated",
                                 "config": {"skill_spec": resolved_spec(step)}})


@pytest.mark.parametrize("concludes,stamped", [(True, True), (False, False), (None, False)])
def test_w1_01_contract_follows_the_route_concludes_column(concludes, stamped):
    raw = _s07c_compiled()["inputs"]["on_no_handback"]
    row = {} if concludes is None else {"concludes": concludes}
    vars_ = {"s07b_route": {"rows_mapped": [row]}, "ticket": {"key": "FADS-52688"},
             "s07a_project_key": {"rows_derived": [{"project_key": "FADS"}]},
             "s01a_jira_get_issue": {"issuetype": "Incident", "monitor_name": "70480"}}
    contract = nh.stamp(_resolve(raw, vars_))
    assert (contract is not None) == stamped
    if contract:
        assert contract["item_key"] == "FADS-52688:conclusion"
        assert contract["handoff_inputs"] == CONTRACT["handoff_inputs"]
        assert contract["targets"] == ["wf_ams_w1_02", "wf_ams_w1_04"]


def test_w1_01_hands_through_workflow_handoff_1_7_0_and_w1_02_accepts_the_inputs():
    step = next(s for s in _wf("wf_ams_w1_01")["definition"]["steps"] if s["id"] == "s07c_action")
    assert step["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.7.0"}
    declared = {i["name"]: i for i in _wf("wf_ams_w1_02")["definition"]["inputs"]}
    contract = step["params"]["on_no_handback"]
    for name in [*contract["handoff_inputs"], contract["reason_input"],
                 *contract["business_keys"]]:
        assert name in declared, name
    for name in ("no_conclusion", "no_conclusion_reason"):
        assert declared[name]["handoff_only"] is True and declared[name]["required"] is False


# ── W1-02: the existing uc_unassigned lane, one comment ─────────────────────────────────


def _s00(**inputs) -> dict:
    return _run_vars(pl="", **inputs)["s00_run_inputs"]["rows_derived"][0]


def test_no_conclusion_takes_the_uc_unassigned_lane_and_keeps_the_status():
    vars_ = _run_vars(pl="", no_conclusion=True, no_conclusion_reason=CLEAN)
    s00 = vars_["s00_run_inputs"]["rows_derived"][0]
    assert (s00["no_conclusion_run"], s00["uc_unassigned"], s00["confirmed_run"]) == (
        True, True, False)
    assert vars_["s02h_ticket_state"]["rows_derived"][0]["conclusion_lane"] is True
    for sid in ("s04_narrative", "s04k_conclusion_narrative", "s07kc_jira_transition",
                "s08k_reply_handoff"):
        assert _guard(_steps()[sid]["guard"], vars_) is False, sid


@pytest.mark.parametrize("reason", [CLEAN, VACCINE_REASON, "", "Đã chuyển PL Data", "Chưa chuyển WF-W1-02: x."])
def test_the_jira_comment_is_one_fixed_sentence_whatever_the_reason(reason):
    """Owner 2026-11-26: no degrade text ever reaches Jira — the comment is fixed; the reason
    only lands on the AgentOS card for AMS."""
    vars_ = _run_vars(pl="", no_conclusion=True, no_conclusion_reason=reason)
    assert vars_["s00_run_inputs"]["rows_derived"][0]["nc_text"] == DEFAULT_LINE
    # the reason travels to W1-02 (the AgentOS card note, golden CASE) — never into the comment
    assert vars_["s00_run_inputs"]["rows_derived"][0]["nc_reason_in"] == reason.strip()


def test_without_the_flag_nothing_changes():
    s00 = _s00(no_conclusion_reason=CLEAN)  # a reason alone never makes the lane
    assert (s00["no_conclusion_run"], s00["nc_text"]) == (False, "")
    not_handed = _run_vars(handoff=False, pl="", no_conclusion=True)
    assert not_handed["s00_run_inputs"]["rows_derived"][0]["nc_text"] == ""


def test_first_sentence_does_not_cut_a_numbered_status():
    """P3 (review): «2. In Progress» is not a sentence end (the cut is harmless now that the
    reason never reaches Jira, but the AgentOS card shows it)."""
    assert nh.first_sentence("Ticket đang 2. In Progress — giữ. Câu hai.") == (
        "Ticket đang 2. In Progress — giữ.")


def _no_reason_in(writes: list[tuple[str, dict]], reason: str) -> None:
    for tool, args in writes:
        assert reason not in json.dumps(args, ensure_ascii=False), tool


@pytest.mark.parametrize("reason", [CLEAN, nh.first_sentence(FADS_52688)], ids=["clean", "fads"])
def test_golden_writes_one_fixed_comment_and_assigns_the_monitor(definitions, tmp_path,
                                                                  monkeypatch, reason):
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, CASE,
                                  inputs={"no_conclusion_reason": reason}, expect={
                                      "outputs.s02e_transform.rows_derived.0.uc_unassigned_note":
                                          None})
    assert [tool for tool, _ in writes] == ["jira_add_comment", "jira_update_issue"]
    assert engine._comment(writes) == DEFAULT_LINE
    assert engine._sent(writes, "jira_update_issue")["fields"] == {"assignee": {"name": "70480"}}
    _no_reason_in(writes, reason)  # no Jira write of the fallback run carries the reason


def test_golden_not_open_ticket_gets_the_comment_only(definitions, tmp_path, monkeypatch):
    writes = engine._w1_02_writes(definitions, tmp_path, monkeypatch, NOT_OPEN_CASE)
    assert [tool for tool, _ in writes] == ["jira_add_comment"]  # no Assignee, no transition
    assert engine._comment(writes) == DEFAULT_LINE
    _no_reason_in(writes, CLEAN)


# ── Temporal: the tail on RunWorkflow (recorded histories, replayed) ───────────────────

DEGRADE_REASON = CLEAN + " Bước sau."
RUNS = {  # history fixture → (inputs, start_handoff_run answer)
    "handed": "run_workflow_no_handback_handed_history.json",
    "refused": "run_workflow_no_handback_refused_history.json",
    "handed_back": "run_workflow_no_handback_handed_back_history.json",
    "failed": "run_workflow_no_handback_failed_history.json",
    "cancel_mid_activity": "run_workflow_no_handback_cancel_history.json",
    "cancel_for_each": "run_workflow_no_handback_cancel_for_each_history.json",
}


def _definition(kind: str) -> dict:
    skip = {"id": "s1", "type": "transform", "activity": "stub_echo", "inputs": {},
            "guard": "go == 1", "degrade_when_skipped": {"reason": DEGRADE_REASON}}
    if kind == "failed":
        return {"id": "wf_uc", "steps": [{"id": "s1", "type": "transform",
                                          "activity": "stub_boom", "inputs": {}}]}
    if kind == "cancel_mid_activity":
        return {"id": "wf_uc", "steps": [{"id": "s1", "type": "transform",
                                          "activity": "stub_slow", "inputs": {}}]}
    if kind == "cancel_for_each":
        return {"id": "wf_uc", "steps": [
            {"id": "s0", "type": "transform", "activity": "stub_list", "inputs": {}},
            {"id": "s1", "type": "transform", "activity": "stub_slow", "inputs": {"x": "${item.x}"},
             "for_each": {"over": "${s0.items}", "on_item_error": "continue"},
             "depends_on": ["s0"]}]}
    if kind != "handed_back":
        return {"id": "wf_uc", "steps": [skip]}
    hand = {"id": "s0", "type": "handoff", "inputs": {
        "target_workflow": "wf_ams_w1_02", "inputs": {"issue_key": "FADS-52688"},
        "item_key": "FADS-52688:conclusion"}}
    return {"id": "wf_uc", "steps": [hand, {**skip, "depends_on": ["s0"]}]}


def _inputs() -> dict:
    return {"go": 0, "_handoff": {"parent_run_id": "run_w1_01", "step_id": "s07c_action",
                                  nh.CONTRACT_KEY: CONTRACT}}


def _events(path: Path) -> list[tuple[str, object]]:
    """``(activity, first arg)`` of every scheduled activity, in order."""
    hist = json.loads(path.read_text("utf-8"))
    out = []
    for e in hist["events"]:
        a = e.get("activityTaskScheduledEventAttributes")
        if a:
            payloads = a.get("input", {}).get("payloads") or []
            args = [json.loads(base64.b64decode(p["data"])) if "data" in p else None
                    for p in payloads]
            out.append((a["activityType"]["name"], args))
    return out


def _replay(path: Path, workflow_id: str) -> None:
    from temporalio.client import WorkflowHistory
    from temporalio.worker import Replayer

    from services.runtime.workflow import RunWorkflow

    hist = json.loads(path.read_text("utf-8"))
    asyncio.run(Replayer(workflows=[RunWorkflow]).replay_workflow(
        WorkflowHistory.from_json(workflow_id, hist)))


@pytest.mark.parametrize("kind", list(RUNS))
def test_recorded_tail_history_replays(kind):
    _replay(FIXTURES / RUNS[kind], f"run-nh-{kind}")


def test_tail_hands_once_with_the_reason_before_the_terminal_write():
    events = _events(FIXTURES / RUNS["handed"])
    names = [n for n, _ in events]
    assert names[-2:] == ["start_handoff_run", "set_run_status"]
    payload = events[-2][1][0]
    assert payload["step_id"] == nh.STEP_ID and payload["parent_run_id"] == "run-nh-handed"
    assert payload["target_workflow"] == "wf_ams_w1_02"
    assert payload["inputs"]["no_conclusion_reason"] == CLEAN
    assert payload["inputs"]["no_conclusion"] is True and payload["single_card"] is True
    assert events[-1][1][1] == "degraded"


def test_a_refused_tail_never_changes_the_run_status():
    events = _events(FIXTURES / RUNS["refused"])
    assert [n for n, _ in events][-2:] == ["start_handoff_run", "set_run_status"]
    assert events[-1][1][1] == "degraded"  # as decided, the refusal is only logged


def test_a_run_that_handed_back_makes_no_tail_hand():
    events = _events(FIXTURES / RUNS["handed_back"])
    hands = [args[0] for n, args in events if n == "start_handoff_run"]
    assert [h["step_id"] for h in hands] == ["s0"]  # the run's own hand only


def _names(kind: str) -> list[str]:
    return [n for n, _ in _events(FIXTURES / RUNS[kind])]


def _last_event(kind: str) -> str:
    return json.loads((FIXTURES / RUNS[kind]).read_text("utf-8"))["events"][-1]["eventType"]


def test_a_failed_run_hands_once_then_writes_failed():
    """The exception branch: the tail fires with an EMPTY reason (a failure text never leaves
    the run), then the terminal write."""
    events = _events(FIXTURES / RUNS["failed"])
    assert [n for n, _ in events][-2:] == ["start_handoff_run", "set_run_status"]
    assert events[-2][1][0]["inputs"]["no_conclusion_reason"] == ""
    assert events[-1][1][1] == "failed" and _last_event("failed").endswith("FAILED")


@pytest.mark.parametrize("kind", ["cancel_mid_activity", "cancel_for_each"])
def test_a_cancelled_run_never_hands(kind):
    """P1 (review): a cancel delivered mid-activity surfaces as ActivityError(cause=Cancelled)
    and reaches the failure branch; inside a for_each it is an item's cancel. Neither hands."""
    assert "start_handoff_run" not in _names(kind)
    assert _last_event(kind).endswith("CANCELED")


def test_an_old_history_without_the_contract_replays_unchanged():
    """Histories recorded before #2517 (no contract on the run) replay byte-identically:
    ``workflow.patched`` is only asked when the contract is present."""
    for name, wid in (("run_workflow_for_each_degraded_prepatch_history.json",
                       "run-for-each-degraded-prepatch"),
                      ("run_workflow_for_each_degraded_patched_history.json",
                       "run-for-each-degraded-patched")):
        _replay(FIXTURES / name, wid)


def record_histories():  # pragma: no cover
    """Manually regenerate the fixtures using a Temporal time-skipping test server."""
    for kind in RUNS:
        asyncio.run(_record(kind))


async def _record(kind: str) -> None:  # pragma: no cover - tooling
    from temporalio import activity
    from temporalio.exceptions import ApplicationError
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition(kind)

    @activity.defn(name="stub_echo")
    async def _echo(payload: dict) -> dict:
        return {"ok": True}

    @activity.defn(name="record_step_row")
    async def _row(*args) -> dict:
        return {"id": 1}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    started = asyncio.Event()

    @activity.defn(name="stub_boom")
    async def _boom(payload: dict) -> dict:
        raise ApplicationError("hệ thống đọc báo lỗi", type="McpCallError", non_retryable=True)

    @activity.defn(name="stub_list")
    async def _list(payload: dict) -> dict:
        return {"items": [{"x": "a"}]}

    @activity.defn(name="stub_slow")
    async def _slow(payload: dict) -> dict:
        started.set()
        while True:  # until the run is cancelled (delivered on heartbeat)
            activity.heartbeat()
            await asyncio.sleep(0.1)

    @activity.defn(name="start_handoff_run")
    async def _hand(payload: dict) -> dict:
        if kind == "refused":
            raise ApplicationError("chuyển giao lặp", type="HandoffLoop", non_retryable=True)
        if kind == "cancel_for_each":  # the DB already says cancelled (the cancel route)
            raise ApplicationError("run đã bị huỷ", type="HandoffParentCancelled",
                                   non_retryable=True)
        return {"spawn_key": "k-" + payload["step_id"], "run_id": "run_child",
                "workflow_id": payload["target_workflow"], "inputs": {}, "dispatched": True,
                "reused": False}

    workflow_id = f"run-nh-{kind}"
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _echo, _row, _srs, _hand, _boom, _list, _slow]):
            handle = await env.client.start_workflow(
                RunWorkflow.run, args=[workflow_id, "wf_uc", _inputs()], id=workflow_id,
                task_queue="tq")
            if kind.startswith("cancel"):
                await started.wait()
                await handle.cancel()
            try:
                await handle.result()
            except Exception:  # noqa: BLE001 - failed / cancelled kinds end this way
                pass
            hist = (await handle.fetch_history()).to_json_dict()
            _scrub(hist)
            (FIXTURES / RUNS[kind]).write_text(json.dumps(hist, indent=2), encoding="utf-8")


def _scrub(node) -> None:  # pragma: no cover - tooling: no local paths in a fixture
    if isinstance(node, dict):
        for key in list(node):
            if key == "stackTrace":
                node[key] = ""
            else:
                _scrub(node[key])
    elif isinstance(node, list):
        for v in node:
            _scrub(v)


# ── dev executor parity (executor_handoff.finish_run_dev) ───────────────────────────────


class _Store:
    def __init__(self):
        self.log: list[tuple] = []

    def set_run_status(self, run_id, status, outputs=None, error=None):
        self.log.append(("set_run_status", status))


@pytest.mark.parametrize("status,error,handed", [
    ("degraded", DEGRADE_REASON, True), ("failed", "boom", True), ("succeeded", None, True),
    ("awaiting_approval", None, False), ("cancelled", None, False)])
def test_dev_executor_finish_matches_the_engine(monkeypatch, status, error, handed):
    """Same decision, same order as ``finish_run``: the tail, then the status write."""
    from types import SimpleNamespace

    from services.runtime import executor_handoff
    from services.runtime.activities import handoff

    store = _Store()

    def fake_start(_store, payload):
        store.log.append(("start_handoff", payload))
        return {"spawn_key": "k", "run_id": "run_c", "workflow_id": payload["target_workflow"],
                "inputs": {}, "dispatched": True}

    monkeypatch.setattr(handoff, "start_handoff", fake_start)
    asyncio.run(executor_handoff.finish_run_dev(SimpleNamespace(store=store), "run_uc",
                                                _inputs(), status, error=error))
    names = [e[0] for e in store.log]
    assert names == (["start_handoff", "set_run_status"] if handed else ["set_run_status"])
    if handed:
        payload = store.log[0][1]
        assert payload["step_id"] == nh.STEP_ID and payload["parent_run_id"] == "run_uc"
        assert payload["inputs"]["no_conclusion_reason"] == (
            CLEAN if status == "degraded" else "")


def test_dev_executor_refused_tail_still_writes_the_status(monkeypatch):
    from types import SimpleNamespace

    from services.runtime import executor_handoff
    from services.runtime.activities import handoff
    from services.runtime.triggers.targets import SpawnRefused

    def refuse(_store, payload):
        raise SpawnRefused("huỷ", code="HandoffParentCancelled")

    monkeypatch.setattr(handoff, "start_handoff", refuse)
    store = _Store()
    asyncio.run(executor_handoff.finish_run_dev(SimpleNamespace(store=store), "run_uc",
                                                _inputs(), "degraded", error=CLEAN))
    assert store.log == [("set_run_status", "degraded")]


def test_executor_has_no_terminal_write_outside_finish_run_dev():
    """Every terminal status of the dev executor goes through the tail (bad default incl.)."""
    import re

    src = (Path(__file__).resolve().parents[1] / "runtime/executor.py").read_text("utf-8")
    direct = re.findall(r"self\.store\.set_run_status\([^)]*RunStatus\.(\w+)", src)
    assert direct == ["AWAITING_APPROVAL"]


# ── cancellation never fires the tail ───────────────────────────────────────────────────


def test_is_cancellation_walks_the_cause_chain():
    from temporalio.exceptions import (ActivityError, ApplicationError, CancelledError,
                                       RetryState)

    from services.runtime.workflow_step_policy import is_cancellation

    def wrapped(cause):
        err = ActivityError("Activity task failed", scheduled_event_id=1, started_event_id=2,
                            identity="w", activity_type="a", activity_id="1",
                            retry_state=RetryState.CANCEL_REQUESTED)
        err.__cause__ = cause
        return err

    assert is_cancellation(CancelledError("x")) is True
    assert is_cancellation(wrapped(CancelledError("x"))) is True
    assert is_cancellation(wrapped(ApplicationError("boom"))) is False
    assert is_cancellation(ValueError("x")) is False and is_cancellation(None) is False


def test_start_handoff_refuses_the_fallback_of_a_cancelled_run():
    from services.runtime.activities.handoff import _refuse_cancelled_fallback
    from services.runtime.triggers.targets import SpawnRefused
    from services.runtime.triggers.workflows import NON_RETRYABLE

    with pytest.raises(SpawnRefused) as err:
        _refuse_cancelled_fallback({"status": "cancelled"}, nh.STEP_ID)
    assert err.value.code == "HandoffParentCancelled" and err.value.code in NON_RETRYABLE
    _refuse_cancelled_fallback({"status": "degraded"}, nh.STEP_ID)      # the run ended
    _refuse_cancelled_fallback({"status": "cancelled"}, "s05h_handoff")  # not the fallback


def test_sr231_compiled_dispatch_stamps_one_fallback_on_stop_and_none_after_either_handoff():
    from services.runtime.executor import _resolve_value
    from services.runtime.triggers.workflows import handoff_payload
    from services.tests.test_ams_2126_sr231_pack import TENANT, _pack as sr_pack, _run_sr_case, _sr_steps
    from services.tests._golden_fake_engine import compile_workflows

    steps = {s["id"]: s for s in compile_workflows(_pack(), TENANT)[f"wf_ams_w1_01.{TENANT}"].definition["steps"]}
    send = steps["s07c_order_action"]
    assert send["inputs"]["on_no_handback"] == steps["s07c_exam_action"]["inputs"]["on_no_handback"]
    def row(**fields):
        return {"rows_derived": [fields]}

    state = {"ticket": {"key": "FADS-52688"},
             "s07a_project_key": row(project_key="FADS"),
             "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_sr_23_1", "concludes": True}]},
             "s01a_jira_get_issue": {"issuetype": "Incident", "monitor_name": "70480"},
             "s03r_required_values": row(values={"order_code": "58000000000000000000123"}),
             "s03v_requester_version": row(version="content-v1"),
             "s07d_fields": row(handoff_monitor="70480")}
    resolved = _resolve_value(send["inputs"], state, fail_loud=True)
    payload = handoff_payload(send, resolved, run_id="run_parent")
    assert payload["inputs"]["order_code"] == "58000000000000000000123"
    assert payload["item_version"] == "content-v1"
    assert payload["rerun_on_target_upgrade"] is True and payload["rerun_limit_per_day"] == 10
    contract = nh.stamp(payload["on_no_handback"])
    definitions = compile_workflows(sr_pack(), TENANT)

    for name, fallback in (
        ("b_order_refused", True), ("b2_order_empty", True), ("d8_no_monitor_stops", True),
        ("b3_order_not_found", False), ("c_complete_ticket_reads_the_order_step_5", False),
    ):
        sr_engine, run = _run_sr_case(name, definitions)
        vars_ = sr_engine._state[run["run_id"]]["vars"]
        results = {sid: result | {"handoff": True} if sid.endswith("handoff") else result
                   for sid, result in run["outputs"].items()}
        tail = nh.tail_handoff(contract, status=run["status"], error=run["error"], results=results,
                               reviewed=nh.reviewed_stop(list(_sr_steps(definitions).values()), results, vars_))
        assert (tail is not None) == fallback, (name, run["status"], run["error"])
        if tail:
            _, hand = tail
            assert hand["item_key"] == "FADS-52688:conclusion" and hand["single_card"] is True
            assert hand["inputs"]["no_conclusion"] is True
            assert hand["inputs"]["no_conclusion_reason"] == nh.first_sentence(run["error"])
            conclusion = _s00(no_conclusion=True, no_conclusion_reason=hand["inputs"]["no_conclusion_reason"])
            assert conclusion["uc_unassigned"] is True and conclusion["nc_text"] == DEFAULT_LINE
