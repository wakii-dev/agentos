"""Review patch PI — the chat / MCP confirm door (``intent/dispatch.start_run``) applies the
SAME typed-parameter check and frozen parameter clock as ``POST /runs`` (review MAP-1 / R-5,
PB REQUEST 5). Real migrated PostgreSQL; Temporal is a spy.

Red when removed:
* ``_stamp_param_clock`` → a chat-started run has no ``_param_clock`` (its device sends
  resolve "now" per send) or a client-sent clock survives;
* the run-start check → a run missing a required runtime value is created, not asked.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

import pytest

from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.recording_params import ParamInvalid
from services.tests._de_support import OWNER, TENANT
from services.tests.test_teach_rec_s2l_runstart import _seed, _seed_schedule

WF = "wf_pi_chat_clock"


@dataclass
class _Plan:
    params: dict = field(default_factory=dict)
    kind: str = "run_workflow"
    target: str = f"workflow:{WF}"
    plan_hash: str = "sha256:pi"
    missing: tuple = ()

    def to_dict(self):
        return {"kind": self.kind, "target": self.target}


class _Principal:
    username, tenant_id, roles, groups = OWNER, TENANT, ("finance.operator",), ()


class _Client:
    def __init__(self):
        self.started: list[dict] = []

    async def start_workflow(self, entrypoint, *, args, id, task_queue):
        self.started.append({"args": args, "id": id})


@pytest.fixture
def store(monkeypatch):
    from services.runtime.store import Store

    @dataclass
    class _Allowed:
        allowed: bool = True
        worker_id: str | None = None
        via: str = "test"

    # The assignment rule has its own suite (test_tb_perm_intent_door.py).
    monkeypatch.setattr("services.runtime.workers.membership.may_run",
                        lambda *_a, **_k: _Allowed())
    s = Store()
    _seed(s, WF)
    _seed_schedule(s, WF, "Europe/Paris", {})
    return s


def _runs(store) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT inputs_json FROM runs WHERE workflow_id=?", (WF,))
    return [json.loads(r["inputs_json"]) if isinstance(r["inputs_json"], str)
            else r["inputs_json"] for r in rows]


def test_a_chat_run_freezes_the_server_clock_in_the_schedule_zone(store):
    client = _Client()
    plan = _Plan(params={"branch": "HN",
                         "_param_clock": {"at": "2000-01-01T00:00:00+00:00", "tz": "UTC"}})
    asyncio.run(intent_dispatch.start_run(plan, principal=_Principal(), store=store,
                                          client=client, workflow_id=WF))
    [inputs] = _runs(store)
    assert inputs["_param_clock"]["tz"] == "Europe/Paris"           # never the client's
    assert client.started[0]["args"][2]["_param_clock"] == inputs["_param_clock"]


def test_a_missing_runtime_value_is_asked_and_no_run_is_created(store):
    client = _Client()
    with pytest.raises(ParamInvalid) as caught:
        asyncio.run(intent_dispatch.start_run(_Plan(), principal=_Principal(), store=store,
                                              client=client, workflow_id=WF))
    assert (caught.value.code, caught.value.key) == ("param_missing", "branch")
    assert _runs(store) == [] and client.started == []
    result = asyncio.run(intent_dispatch.dispatch(
        _Plan(), principal=_Principal(), gate="allow", store=store, client=client))
    assert result.event == "clarify" and result.payload["fields"] == ["branch"]


def test_the_run_list_shows_a_scheduled_run_to_its_workflow_owner(store):
    """Review PC (NE-2 follow-up): the run that opens for the owner by link is also in
    their list; a co-worker's own run and another owner's scheduled run are not."""
    mine = store.create_run(workflow_id=WF, workflow_version="", inputs={"chain": TENANT},
                            workspace="", initiator="scheduler")
    theirs = store.create_run(workflow_id=WF, workflow_version="", inputs={"chain": TENANT},
                              workspace="", initiator="someone.else")
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status, tenant_id, owner_sub, "
                       "created_by, definition_json) VALUES (?,?,?,?,?,?,?)",
                    ("wf_pi_other", "x", "published", TENANT, "someone.else", "someone.else",
                     "{}"))
        c.commit()
    foreign = store.create_run(workflow_id="wf_pi_other", workflow_version="",
                               inputs={"chain": TENANT}, workspace="", initiator="scheduler")
    items, total = store.list_runs(tenant_id=TENANT, initiator=OWNER, page_size=50)
    ids = {r["run_id"] for r in items}
    assert mine in ids and theirs not in ids and foreign not in ids
    assert total == len(ids)


def test_login_resolved_names_the_parked_step(pg_store, pg_conn):
    """Review UI-8: ``run.login_resolved`` carries the parked step so a client closes only
    that step's box (both Portal and Cowork already read ``data.step_id``)."""
    from services.runtime import session_resume
    from services.runtime.migrations import run_awaiting_login
    from services.tests.test_tb_byot_resume import _park

    run_awaiting_login.apply_postgres(pg_conn)
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) "
                          "VALUES (?, ?, ?, 'published')", ("wf_pi_login", TENANT, "x"))
        pg_store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, "
                          "initiator) VALUES (?, ?, ?, 'running', ?)",
                       ("run_pi_login", TENANT, "wf_pi_login", OWNER))
    task = _park(pg_store, run_id="run_pi_login", step_id="fetch_mb")
    assert asyncio.run(session_resume.resolve_login_wait(
        pg_store, task, run_id="run_pi_login", resolved_by=OWNER))
    with pg_store._conn() as c:
        row = pg_store._fetchone(c, "SELECT payload_json FROM audit_events WHERE run_id=? AND "
                                    "event_type='run.login_resolved'", ("run_pi_login",))
    payload = dict(row)["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert payload["step_id"] == "fetch_mb"


def test_a_scheduled_run_acts_for_the_runner_the_probe_checked(pg_store):
    """Review PE R-2: ``schedule_run_actor`` reads the ONE runner rule
    (``session_probe.RUNNER_SQL``): schedule creator, else the workflow OWNER, else its
    creator — so the machine probed before a firing belongs to the person it acts for."""
    from services.runtime.session_runner_gate import schedule_run_actor

    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, tenant_id, name, definition_json, status, "
                          "owner_sub, created_by) VALUES (?,?,?,?,?,?,?)",
                       ("wf_pi_actor", TENANT, "x", "{}", "published", OWNER, "builder.x"))
        pg_store._exec(c, "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, "
                          "created_by) VALUES (?,?,?,?,?)",
                       ("sch_pi_actor", TENANT, "wf_pi_actor", "0 8 * * *", ""))
        c.commit()
    assert schedule_run_actor(pg_store, "wf_pi_actor") == OWNER
