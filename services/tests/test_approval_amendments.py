"""R-10 (spec access-request-chat-self-service): an approver changes declared run inputs
on the approval card — generic for every workflow (``editable_inputs``).

Pinned here (each red when its rule is removed):
  * API: only declared inputs (422 otherwise), the workflow's own contract (422 on a bad
    value), not with ``rejected``, the initiator still 403 (separation of duties), an
    append-only trail row per change, choices loaded AS THE APPROVER from a read tool;
  * engine: the new value overlays the run inputs, the pre-approval steps that read it
    run again, the approval guard is re-checked — cleanly false ⇒ NO write, the card is
    re-opened with the reason; a workflow without ``editable_inputs`` is unchanged.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime import approval_amendments as am
from services.runtime.activities import register

WF_ID = "wf_amend_test"
_GROUPS_SOURCE = {"server": "jira", "tool": "jira_list_groups", "items": "/groups",
                  "value": "name", "label": "name", "search": "query"}


def _definition(*, editable=("group", {"name": "role", "x-agentos-options-from": _GROUPS_SOURCE}),
                guard: str = "group and not lookup.member") -> dict:
    appr = {"id": "appr", "type": "approval", "approver_role": "finance.approver",
            "guard": guard, "depends_on": ["derived"], "payload": {"summary": "Cấp ${group} cho ${username}"}}
    if editable is not None:
        appr[am.EDITABLE_KEY] = list(editable)
    return {
        "id": WF_ID, "name": "amend", "version": "1.0.0",
        "inputs": [
            {"name": "username", "type": "string", "required": True},
            {"name": "group", "type": "string", "required": False,
             "pattern": "^[a-z][a-z0-9-]*$", "label": "Nhóm"},
            {"name": "role", "type": "string", "required": False},
            {"name": "order_code", "type": "string", "required": False,
             "handoff_only": True},
        ],
        "steps": [
            {"id": "other", "type": "transform", "activity": "amend_other",
             "inputs": {"username": "${username}"}, "depends_on": []},
            {"id": "lookup", "type": "transform", "activity": "amend_lookup",
             "inputs": {"username": "${username}", "group": "${group}"},
             "depends_on": ["other"]},
            {"id": "derived", "type": "transform", "activity": "amend_derived",
             "inputs": {"member": "${lookup.member}"}, "depends_on": ["lookup"]},
            appr,
            {"id": "grant", "type": "transform", "activity": "amend_grant",
             "inputs": {"group": "${group}"}, "guard": guard, "depends_on": ["appr"]},
        ],
    }


# ── pure helpers ──────────────────────────────────────────────────────────────

def test_dependent_steps_are_the_readers_of_the_input_then_of_their_outputs():
    steps = _definition()["steps"]
    got = [s["id"] for s in am.dependent_steps(steps, "appr", {"group"})]
    assert got == ["lookup", "derived"]  # "other" reads username only; never after appr
    assert am.dependent_steps(steps, "appr", set()) == []


def test_dependent_steps_follow_depends_on_and_skip_barriers():
    steps = [
        {"id": "a", "type": "ai_generated", "params": {"k": "${group}"}},
        {"id": "gate", "type": "approval", "guard": "group", "depends_on": ["a"]},
        {"id": "b", "type": "ai_generated", "guard": "group", "depends_on": ["gate"]},
        {"id": "appr", "type": "approval", "depends_on": ["b"]},
        {"id": "z", "type": "ai_generated", "params": {"k": "${group}"}},  # not an ancestor
    ]
    assert [s["id"] for s in am.dependent_steps(steps, "appr", ["group"])] == ["a", "b"]


def test_conjuncts_respect_brackets_and_quotes():
    expr = "(a or b) and not c and x == 'p and q' and android"
    assert am.conjuncts(expr) == ["(a or b)", "not c", "x == 'p and q'", "android"]


def test_recheck_problem_names_the_failing_condition_only_when_cleanly_false():
    from services.runtime.specs.guard import eval_guard_tristate as v

    expr = "group and not lookup.member"
    assert am.recheck_problem(expr, {"group": "g", "lookup": {"member": False}}, v, ["group"]) \
        is None
    why = am.recheck_problem(expr, {"group": "g", "lookup": {"member": True}}, v, ["group"])
    assert "«not lookup.member»" in why and "«group»" not in why and "(group)" in why
    assert am.recheck_problem(None, {}, v, ["group"]) is None


def test_contract_check_refuses_undeclared_handoff_and_bad_values():
    d = _definition()
    changes, problems = am.amendment_problems(
        d, "appr", {"group": "bo-new", "username": "x", "order_code": "1",
                    "role": "dev"}, current={"group": "bo-old", "role": "dev"})
    assert changes == {"group": ("bo-old", "bo-new")}  # role unchanged ⇒ no change
    assert set(problems) == {"username", "order_code"}
    _c, problems = am.amendment_problems(d, "appr", {"group": "Bad Value!"}, current={})
    assert set(problems) == {"group"}


def test_a_multi_value_with_a_fixed_list_is_checked_one_value_at_a_time():
    """#2529 (SR-10.1 s01_select_systems): «jira\\nconfluence» is two listed values, not one
    unlisted value; a value outside the list is still refused."""
    d = _definition(editable=({"name": "systems", "multiple": True},))
    d["inputs"].append({"name": "systems", "type": "string", "required": False,
                        "max_length": 64, "values": ["jira", "confluence", "tailieu"]})
    changes, problems = am.amendment_problems(
        d, "appr", {"systems": "jira\nconfluence"}, current={})
    assert problems == {}
    assert changes == {"systems": (None, "jira\nconfluence")}
    _c, problems = am.amendment_problems(d, "appr", {"systems": "jira\nbitbucket"}, current={})
    assert set(problems) == {"systems"} and "bitbucket" in problems["systems"]


# ── API ───────────────────────────────────────────────────────────────────────

def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    from services.api import routes_runs

    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    return pg_store


def _seed(store, *, definition: dict | None = None, initiator: str = "finance.lead",
          inputs: dict | None = None) -> tuple[str, str]:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status, definition_json) "
                       "VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                    (WF_ID, "amend", "published", json.dumps(definition or _definition())))
    run_id = store.create_run(WF_ID, "1.0.0", {"chain": "fptshop", "username": "31184",
                                               "group": "bo-old", **(inputs or {})},
                              workspace="/tmp/ws", initiator=initiator)
    return run_id, store.create_approval(run_id, "appr", "finance.approver", {})


def _decide(client, appr, body, user="finance.approver"):
    return client.post(f"/approvals/{appr}/decide", json=body, headers=_bearer(user))


def test_a_valid_amendment_is_recorded_before_the_decision(client, store):
    run_id, appr = _seed(store)
    r = _decide(client, appr, {"status": "approved", "amendments": {"group": "bo-new"}})
    assert r.status_code not in (403, 422), r.text
    assert store.get_approval(appr)["status"] == "approved"
    rows = am.rows_for(store, run_id=run_id)
    assert [(x["input"], x["old"], x["new"], x["by"]) for x in rows] == [
        ("group", "bo-old", "bo-new", "finance.approver")]
    assert am.amended_values(am.rows_for(store, approval_id=appr)) == {"group": "bo-new"}
    assert am.effective_inputs(store, store.get_run(run_id))["group"] == "bo-new"
    events = [e for e in store.list_audit_for_run(run_id)
              if e["event_type"] == "approval.amended"]
    assert events and events[0]["payload"]["changes"] == [
        {"new": "bo-new", "old": "bo-old", "input": "group", "label": "Nhóm"}]


@pytest.mark.parametrize("amendments, field", [
    ({"username": "99999"}, "username"),        # not declared editable (the account)
    ({"order_code": "X1"}, "order_code"),       # handoff_only — never on a card
    ({"group": "Not A Group!"}, "group"),       # the input's own pattern
])
def test_a_refused_amendment_is_422_and_writes_nothing(client, store, amendments, field):
    run_id, appr = _seed(store)
    r = _decide(client, appr, {"status": "approved", "amendments": amendments})
    assert r.status_code == 422, r.text
    assert field in r.json()["fields"]
    assert store.get_approval(appr)["status"] == "pending"
    assert am.rows_for(store, run_id=run_id) == []


def test_amendments_with_a_reject_are_refused(client, store):
    run_id, appr = _seed(store)
    r = _decide(client, appr, {"status": "rejected", "amendments": {"group": "bo-new"}})
    assert r.status_code == 422, r.text
    assert store.get_approval(appr)["status"] == "pending"
    assert am.rows_for(store, run_id=run_id) == []


def test_a_workflow_without_editable_inputs_refuses_every_amendment(client, store):
    run_id, appr = _seed(store, definition=_definition(editable=None))
    r = _decide(client, appr, {"status": "approved", "amendments": {"group": "bo-new"}})
    assert r.status_code == 422, r.text
    r = _decide(client, appr, {"status": "approved"})  # the plain decision is unchanged
    assert r.status_code not in (403, 422), r.text
    assert store.get_approval(appr)["status"] == "approved"


def test_the_initiator_still_cannot_decide_even_with_amendments(client, store):
    run_id, appr = _seed(store, initiator="finance.approver")
    r = _decide(client, appr, {"status": "approved", "amendments": {"group": "bo-new"}})
    assert r.status_code == 403, r.text
    assert am.rows_for(store, run_id=run_id) == []


def test_a_pending_row_carries_its_editable_inputs_prefilled(client, store):
    run_id, appr = _seed(store)
    am.record(store, approval=store.get_approval(appr), run=store.get_run(run_id),
              changes={"group": ("bo-old", "bo-mid")}, actor="finance.approver")
    r = client.get("/approvals", params={"status": "pending"},
                   headers=_bearer("finance.approver"))
    assert r.status_code == 200, r.text
    row = next(x for x in r.json() if x["approval_id"] == appr)
    fields = {f["name"]: f for f in row["editable_inputs"]}
    assert list(fields) == ["group", "role"]  # declared order; never username/handoff
    assert fields["group"]["value"] == "bo-mid" and fields["group"]["label"] == "Nhóm"
    assert fields["role"]["has_options"] is True and fields["group"]["has_options"] is False


def test_a_row_without_editable_inputs_is_unchanged(client, store):
    _run, appr = _seed(store, definition=_definition(editable=None))
    r = client.get("/approvals", params={"status": "pending"},
                   headers=_bearer("finance.approver"))
    row = next(x for x in r.json() if x["approval_id"] == appr)
    assert "editable_inputs" not in row


@pytest.fixture
def tools(monkeypatch):
    from services.runtime.tools import mcp_client_hub, mcp_policy

    seen: list[dict] = []
    level = {"effects": "read"}

    def _policy(conn, *, tenant_id, server_key, tool_name):
        return SimpleNamespace(effects=level["effects"], delegation_level="L1")

    async def _call(conn, **kw):
        seen.append(kw)
        return SimpleNamespace(output={"groups": [{"name": "bo-longchau"},
                                                  {"name": "bo-fptshop"}]})

    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", _policy)
    monkeypatch.setattr(mcp_client_hub, "call_tool", _call)
    return SimpleNamespace(seen=seen, level=level)


def test_choices_are_loaded_as_the_approver_with_server_side_search(client, store, tools):
    _run, appr = _seed(store)
    r = client.get(f"/approvals/{appr}/options/role", params={"q": "bo"},
                   headers=_bearer("finance.approver"))
    assert r.status_code == 200, r.text
    assert [o["value"] for o in r.json()["items"]] == ["bo-longchau", "bo-fptshop"]
    assert r.json()["has_more"] is False
    r = client.get(f"/approvals/{appr}/options/role", params={"q": "bo", "limit": 1},
                   headers=_bearer("finance.approver"))
    assert r.json()["items"] == [{"value": "bo-longchau", "label": "bo-longchau", "hint": None}]
    assert r.json()["has_more"] is True
    call = tools.seen[0]
    assert call["arguments"] == {"query": "bo"}
    assert call["principal_sub"] == "finance.approver"
    assert call["principal_token"] == _bearer("finance.approver")["Authorization"][7:]
    assert call["tool_name"] == "jira_list_groups" and call["compiled_effects"] == "read"


def test_a_write_tool_is_never_a_source_of_choices(client, store, tools):
    _run, appr = _seed(store)
    tools.level["effects"] = "write"
    r = client.get(f"/approvals/{appr}/options/role", headers=_bearer("finance.approver"))
    assert r.status_code == 200, r.text
    assert r.json()["items"] == [] and r.json()["reason"]
    assert tools.seen == []  # refused before any call


def _amended_changes(store, run_id: str) -> list[dict]:
    return [c for e in store.list_audit_for_run(run_id) if e["event_type"] == "approval.amended"
            for c in e["payload"]["changes"]]


def test_a_value_outside_the_loaded_choices_is_accepted_and_flagged(client, store, tools):
    # T-22 / R-11: the list only suggests — AMS may set a value the system did not list.
    run_id, appr = _seed(store)
    r = _decide(client, appr, {"status": "approved", "amendments": {"role": "bo-typed"}})
    assert r.status_code not in (403, 422), r.text
    assert am.amended_values(am.rows_for(store, run_id=run_id)) == {"role": "bo-typed"}
    assert _amended_changes(store, run_id) == [
        {"input": "role", "label": "role", "old": None, "new": "bo-typed", "outside_choices": True}]


def test_a_listed_choice_carries_no_flag(client, store, tools):
    run_id, appr = _seed(store)
    r = _decide(client, appr, {"status": "approved", "amendments": {"role": "bo-fptshop"}})
    assert r.status_code not in (403, 422), r.text
    assert _amended_changes(store, run_id) == [
        {"input": "role", "label": "role", "old": None, "new": "bo-fptshop"}]


def test_a_value_set_while_the_choices_cannot_load_is_accepted_and_flagged(
        client, store, tools):
    run_id, appr = _seed(store)
    tools.level["effects"] = "write"  # the source is refused ⇒ no list, a reason
    r = _decide(client, appr, {"status": "approved", "amendments": {"role": "bo-typed"}})
    assert r.status_code not in (403, 422), r.text
    assert _amended_changes(store, run_id) == [
        {"input": "role", "label": "role", "old": None, "new": "bo-typed", "outside_choices": True,
         "choices_unavailable": True}]


def test_a_fixed_values_list_still_refuses_a_value_outside_it(client, store, tools):
    definition = _definition()
    for item in definition["inputs"]:
        if item["name"] == "role":
            item["values"] = ["bo-longchau", "bo-fptshop"]
    run_id, appr = _seed(store, definition=definition)
    r = _decide(client, appr, {"status": "approved", "amendments": {"role": "bo-typed"}})
    assert r.status_code == 422, r.text
    assert "role" in r.json()["fields"]
    assert am.rows_for(store, run_id=run_id) == []


def test_the_trail_is_append_only(store):
    run_id, appr = _seed(store)
    am.record(store, approval=store.get_approval(appr), run=store.get_run(run_id),
              changes={"group": ("bo-old", "bo-new")}, actor="finance.approver")
    import psycopg

    for sql in ("UPDATE approval_amendments SET new_value = 'x'",
                "DELETE FROM approval_amendments"):
        with pytest.raises(psycopg.errors.RaiseException):
            with store._conn() as c:
                store._exec(c, sql)
    assert am.rows_for(store, run_id=run_id)[0]["new"] == "bo-new"


def test_the_migration_applies_twice(pg_conn):
    from services.runtime.migrations import approval_amendments as mig

    mig.apply_postgres(pg_conn)
    mig.apply_postgres(pg_conn)


# ── engine (in-process executor; same helpers as the Temporal body) ───────────

_CALLS: list[tuple[str, dict]] = []
_MEMBER_OF = {"bo-member"}


@register("amend_other")
async def _other(ctx, **kw) -> dict:
    _CALLS.append(("other", kw))
    return {"seen": True}


@register("amend_lookup")
async def _lookup(ctx, **kw) -> dict:
    _CALLS.append(("lookup", kw))
    return {"member": kw.get("group") in _MEMBER_OF}


@register("amend_derived")
async def _derived(ctx, **kw) -> dict:
    _CALLS.append(("derived", kw))
    return {"from_member": kw.get("member")}


@register("amend_grant")
async def _grant(ctx, **kw) -> dict:
    _CALLS.append(("grant", kw))
    return {"granted": kw.get("group")}


def _run_engine(pg_store, tmp_path, monkeypatch, script, *, editable=True, reads_amended=False):
    """``script`` = one ``(amendments, status)`` per card the run shows. ``reads_amended`` ⇒
    ``lookup`` also reads ``${amended_inputs?}`` (#3246, R-6)."""
    from services.runtime import executor_governance
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor

    definition = _definition(editable=("group",) if editable else None)
    if reads_amended:
        lookup = next(s for s in definition["steps"] if s["id"] == "lookup")
        lookup["inputs"]["amended"] = "${" + am.AMENDED_INPUTS_VAR + "?}"
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, name, status, definition_json) "
                          "VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                       (WF_ID, "amend", "published", json.dumps(definition)))
    cards: list[str] = []

    async def _wait(topic):
        approval_id = topic.split(":", 1)[1]
        cards.append(approval_id)
        amendments, status = script[len(cards) - 1]
        appr = pg_store.get_approval(approval_id)
        run = pg_store.get_run(appr["run_id"])
        if amendments:
            current = am.effective_inputs(pg_store, run)
            am.record(pg_store, approval=appr, run=run, actor="finance.approver",
                      changes={k: (current.get(k), v) for k, v in amendments.items()})
        pg_store.decide_approval(approval_id, status, decided_by="finance.approver")
        return {"status": status, "decided_by": "finance.approver"}

    monkeypatch.setattr(executor_governance.bus, "wait", _wait)
    _CALLS.clear()
    run_id = asyncio.run(Executor(pg_store, tmp_path / "ws").run_sync(
        WorkflowDefinition.model_validate(definition),
        {"chain": "fptshop", "username": "31184", "group": "bo-new"},
        initiator="finance.lead"))
    return pg_store.get_run(run_id), cards


def test_an_amended_value_reruns_its_readers_and_reaches_the_write(pg_store, tmp_path,
                                                                    monkeypatch):
    run, cards = _run_engine(pg_store, tmp_path, monkeypatch,
                             [({"group": "bo-other"}, "approved")])
    assert run["status"] == "succeeded", run.get("error")
    assert len(cards) == 1
    names = [n for n, _kw in _CALLS]
    assert names == ["other", "lookup", "derived", "lookup", "derived", "grant"], names
    assert _CALLS[3][1]["group"] == "bo-other"  # the re-run read saw the new value
    assert _CALLS[-1][1]["group"] == "bo-other"  # and so did the write


def test_a_failed_recheck_reopens_the_card_and_writes_nothing(pg_store, tmp_path,
                                                             monkeypatch):
    run, cards = _run_engine(pg_store, tmp_path, monkeypatch,
                             [({"group": "bo-member"}, "approved"), ({}, "rejected")])
    assert len(cards) == 2, cards  # the card came back
    assert "grant" not in [n for n, _kw in _CALLS]  # no write
    second = pg_store.get_approval(cards[1])
    assert "lookup.member" in second["payload"][am.PROBLEM_KEY]
    assert pg_store.get_approval(cards[0])["status"] == "approved"


def test_a_reopened_card_fixed_by_a_second_amendment_goes_on(pg_store, tmp_path,
                                                            monkeypatch):
    run, cards = _run_engine(pg_store, tmp_path, monkeypatch, [
        ({"group": "bo-member"}, "approved"), ({"group": "bo-third"}, "approved")])
    assert run["status"] == "succeeded", run.get("error")
    assert len(cards) == 2
    assert _CALLS[-1] == ("grant", {"group": "bo-third"})


def test_a_rerun_step_reads_which_inputs_the_approver_changed(pg_store, tmp_path,
                                                             monkeypatch):
    """#3246 (R-6): after the approver changes ``group`` the re-run reader sees
    ``${amended_inputs?}`` == ["group"]; before the card it is absent."""
    run, _cards = _run_engine(pg_store, tmp_path, monkeypatch,
                              [({"group": "bo-other"}, "approved")], reads_amended=True)
    assert run["status"] == "succeeded", run.get("error")
    lookups = [kw for n, kw in _CALLS if n == "lookup"]
    assert len(lookups) == 2
    assert lookups[0].get("amended") is None  # before the card: no variable
    assert lookups[1]["amended"] == ["group"]


def test_without_an_amendment_there_is_no_amended_inputs(pg_store, tmp_path, monkeypatch):
    run, _cards = _run_engine(pg_store, tmp_path, monkeypatch, [({}, "approved")],
                              reads_amended=True)
    assert run["status"] == "succeeded", run.get("error")
    lookups = [kw for n, kw in _CALLS if n == "lookup"]
    assert len(lookups) == 1 and lookups[0].get("amended") is None


def test_both_engines_set_the_amended_inputs_variable():
    """Structural pin: the Temporal body sets the same variable as the dev engine."""
    import inspect

    from services.runtime import workflow

    body = inspect.getsource(workflow.RunWorkflow._settle_amendments)
    assert "mark_amended(vars_, changed)" in body
    assert "mark_amended(ctx.vars, changed)" in inspect.getsource(am.settle_in_process)


def test_mark_amended_is_sorted_cumulative_and_absent_when_empty():
    vars_: dict = {}
    am.mark_amended(vars_, [])
    assert am.AMENDED_INPUTS_VAR not in vars_
    am.mark_amended(vars_, {"monitor"})
    am.mark_amended(vars_, ["group", "monitor"])
    assert vars_[am.AMENDED_INPUTS_VAR] == ["group", "monitor"]


def test_without_editable_inputs_the_engine_is_unchanged(pg_store, tmp_path, monkeypatch):
    run, cards = _run_engine(pg_store, tmp_path, monkeypatch, [({}, "approved")],
                             editable=False)
    assert run["status"] == "succeeded", run.get("error")
    assert [n for n, _kw in _CALLS] == ["other", "lookup", "derived", "grant"]


def test_both_engines_share_the_recheck():
    """Structural pin: the dev executor and the Temporal body run the same helpers."""
    import inspect

    from services.runtime import executor_governance, workflow

    assert "settle_in_process(" in inspect.getsource(executor_governance.handle_approval)
    body = inspect.getsource(workflow.RunWorkflow._settle_amendments)
    assert "dependent_steps(" in body and "recheck_problem(" in body
    assert "_settle_amendments(" in inspect.getsource(workflow.RunWorkflow._execute_step)


# ── Temporal body (real time-skipping WorkflowEnvironment, real approval activities) ──

async def _temporal_run(store, run_id: str, script):
    from temporalio import activity
    from temporalio.worker import Worker

    from services.runtime.workflow import (
        RunWorkflow, approval_is_terminal, finish_approval_step,
        record_governed_approval_step)

    try:
        from temporalio.testing import WorkflowEnvironment
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")
    awaiting = asyncio.Event()
    cards: list[str] = []

    @activity.defn(name="load_workflow_def")
    async def _load(_wid: str) -> dict:
        return _definition(editable=("group",))

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        store.set_run_status(rid, status, outputs=outputs, error=error)
        if status == "awaiting_approval":
            awaiting.set()
        return {"run_id": rid, "status": status}

    def _fake(name, fn):
        @activity.defn(name=name)
        async def _act(payload: dict) -> dict:
            return await fn(None, **{k: v for k, v in payload.items()
                                     if not k.startswith("_")})
        return _act

    fakes = [_fake(n, f) for n, f in (("amend_other", _other), ("amend_lookup", _lookup),
                                      ("amend_derived", _derived), ("amend_grant", _grant))]

    async with env:
        async with Worker(env.client, task_queue="tq-amend", workflows=[RunWorkflow],
                          activities=[_load, _srs, record_governed_approval_step,
                                      approval_is_terminal, finish_approval_step, *fakes]):
            handle = await env.client.start_workflow(
                RunWorkflow.run, args=[run_id, WF_ID, {
                    "chain": "fptshop", "username": "31184", "group": "bo-new"}],
                id=run_id, task_queue="tq-amend")

            async def _approver():
                for amendments, status in script:
                    await awaiting.wait()
                    awaiting.clear()
                    pending = [a for a in store.list_approvals(run_id=run_id)
                               if a["status"] == "pending"]
                    appr = pending[0]
                    cards.append(appr["approval_id"])
                    if amendments:
                        current = am.effective_inputs(store, store.get_run(run_id))
                        am.record(store, approval=appr, run=store.get_run(run_id),
                                  actor="finance.approver",
                                  changes={k: (current.get(k), v)
                                           for k, v in amendments.items()})
                    store.decide_approval(appr["approval_id"], status,
                                          decided_by="finance.approver")
                    await handle.signal(RunWorkflow.approve, {
                        "approval_id": appr["approval_id"], "status": status})

            task = asyncio.ensure_future(_approver())
            try:
                await handle.result()
            finally:
                task.cancel()
    return cards


def _temporal_seed():
    from services.runtime.store import Store

    store = Store()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status, definition_json) "
                       "VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                    (WF_ID, "amend", "published", json.dumps(_definition())))
    return store, store.create_run(WF_ID, "1.0.0", {"chain": "fptshop"}, workspace="/tmp/ws",
                                   initiator="finance.lead")


def test_temporal_an_amended_value_reruns_its_readers_and_reaches_the_write():
    store, run_id = _temporal_seed()
    _CALLS.clear()
    cards = asyncio.run(_temporal_run(store, run_id, [({"group": "bo-other"}, "approved")]))
    assert len(cards) == 1
    assert [n for n, _ in _CALLS] == ["other", "lookup", "derived", "lookup", "derived",
                                      "grant"], _CALLS
    assert _CALLS[-1] == ("grant", {"group": "bo-other"})
    assert store.get_run(run_id)["status"] == "succeeded"


def test_temporal_a_failed_recheck_reopens_the_card_and_writes_nothing():
    store, run_id = _temporal_seed()
    _CALLS.clear()
    cards = asyncio.run(_temporal_run(store, run_id, [({"group": "bo-member"}, "approved"),
                                                      ({}, "rejected")]))
    assert len(cards) == 2
    assert "grant" not in [n for n, _ in _CALLS]
    assert "lookup.member" in store.get_approval(cards[1])["payload"][am.PROBLEM_KEY]


def test_the_reopened_card_reason_key_is_the_one_the_portal_dialog_reads():
    """Boundary §8.5 (final review Pass 3): a re-opened card carries its reason under
    ``PROBLEM_KEY``; the Portal approval dialog reads it through ``AMENDMENT_PROBLEM_KEY``
    (``services/ui-v2/src/lib/approvalAmendments.ts``). Red when either side renames it."""
    from pathlib import Path

    ts = (Path(__file__).resolve().parents[1] / "ui-v2" / "src" / "lib"
          / "approvalAmendments.ts").read_text(encoding="utf-8")
    assert f'export const AMENDMENT_PROBLEM_KEY = "{am.PROBLEM_KEY}";' in ts
