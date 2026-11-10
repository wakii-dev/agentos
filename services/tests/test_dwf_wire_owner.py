"""stage-0c-wire fix 1 (R-18) — pack schedules and ticket polls act as the WORKER OWNER.

Not ``workflows.created_by`` (``'seed'`` for a pack). The firing's subject comes from the
ONE owner rule (``triggers.targets.worker_owner``) through the existing schedule identity
path (``schedule_identity.apply_schedule_identity``); which schedule fired is read from the
server-side action id. No owner ⇒ never armed, and a firing refuses ``OwnerMissing``.
Real PostgreSQL; ``create_scheduled_run`` runs in the SDK's ``ActivityEnvironment``.
"""
from __future__ import annotations

import asyncio
import dataclasses

import pytest
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    OWNER, SCHEDULE, TENANT, rows, store, temporal, wire_pack,
)

WF = "wf_dwf_wire"


def _fire(store, monkeypatch, action_id: str):  # noqa: F811
    """One firing of ``create_scheduled_run`` as Temporal would start it."""
    from services.runtime import store as store_mod
    from services.runtime.workflow import create_scheduled_run

    monkeypatch.setattr(store_mod, "Store", lambda: store)  # the activity's own Store()
    env = ActivityEnvironment()
    env.info = dataclasses.replace(env.info, workflow_id=action_id)
    return asyncio.run(env.run(create_scheduled_run, WF, {}))


def _pack_action(temporal) -> str:  # noqa: F811
    from services.runtime.triggers.arming import schedule_row_id

    assert f"agentos-{schedule_row_id(WF, 'schedule0')}" in temporal.schedules
    return f"sched-run-{schedule_row_id(WF, 'schedule0')}-2026-10-24T08:00:00Z"


def test_a_pack_schedule_fire_acts_as_the_worker_owner(store, temporal,  # noqa: F811
                                                       monkeypatch):
    seed_worker_pack(store, wire_pack(triggers=[SCHEDULE]))
    assert rows(store, "SELECT created_by FROM workflows WHERE id = %s",
                (WF,))[0]["created_by"] == "seed"
    with store._conn() as conn:  # a person's own schedule on the same workflow sorts first
        store._exec(conn, "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, "
                          "cron_expression, enabled, created_by) VALUES "
                          "('sched_person01', %s, %s, '0 9 * * *', TRUE, 'person.other')",
                    (TENANT, WF))
    out = _fire(store, monkeypatch, _pack_action(temporal))
    assert out["inputs"]["_on_behalf_of"] == OWNER
    run = rows(store, "SELECT initiator, inputs_json FROM runs WHERE run_id = %s",
               (out["run_id"],))[0]
    assert run["initiator"] == "scheduler" and run["inputs_json"]["_on_behalf_of"] == OWNER


def test_a_pack_schedule_fire_carries_the_workflows_worker(store, temporal,  # noqa: F811
                                                          monkeypatch):
    """#1940: a scheduled run carries its workflow's ``worker_id`` in the run inputs (a
    person-PAT step reads the vault AS that worker). Through the REAL firing path
    (``create_scheduled_run`` loads the workflow row itself) — red when its SELECT drops
    ``worker_id`` or ``schedule_identity`` stops stamping it."""
    seed_worker_pack(store, wire_pack(triggers=[SCHEDULE]))
    worker = rows(store, "SELECT worker_id FROM workflows WHERE id = %s", (WF,))[0]["worker_id"]
    assert worker
    out = _fire(store, monkeypatch, _pack_action(temporal))
    run = rows(store, "SELECT inputs_json FROM runs WHERE run_id = %s", (out["run_id"],))[0]
    assert run["inputs_json"]["worker_id"] == worker


def test_a_person_schedule_keeps_its_creator_rule(store, temporal, monkeypatch):  # noqa: F811
    """A non-pack firing (action id ``sched-run-<wf>-…``) is unchanged: the creator rule."""
    from services.runtime.triggers.arming import pack_schedule_firing

    seed_worker_pack(store, wire_pack(triggers=[SCHEDULE]))
    env = ActivityEnvironment()
    env.info = dataclasses.replace(env.info, workflow_id=f"sched-run-{WF}-abcd1234")
    assert env.run(pack_schedule_firing, store, WF) is False
    assert pack_schedule_firing(store, WF) is False  # outside an activity


def test_without_an_owner_nothing_is_armed_and_a_fire_refuses(store, temporal,  # noqa: F811
                                                              monkeypatch):
    from services.runtime.triggers.arming import sync_workflow_triggers

    seed_worker_pack(store, wire_pack())
    action = _pack_action(temporal)
    with store._conn() as conn:
        store._exec(conn, "UPDATE workers SET owner_sub = '' WHERE worker_id = %s",
                    ("wk_dwf_wire",))
        # the pack install copies the worker owner onto its workflows (E2E-1); an
        # ownerless WORKFLOW is what the OWNER_SQL fallback (worker → workflow) refuses
        store._exec(conn, "UPDATE workflows SET owner_sub = '' WHERE id = %s", (WF,))
    out = asyncio.run(sync_workflow_triggers(temporal, store, WF))
    assert out["refused"] == "owner_missing" and out["armed"] == []
    assert temporal.schedules == {}  # disarmed, never re-armed without an owner
    assert rows(store, "SELECT 1 FROM audit_events WHERE event_type = "
                       "'trigger.arm_refused'")
    with pytest.raises(ApplicationError) as exc:  # a firing already in flight
        _fire(store, monkeypatch, action)
    assert exc.value.type == "OwnerMissing" and exc.value.non_retryable


def test_an_ownerless_pack_install_is_never_armed(store, temporal):  # noqa: F811
    pack = wire_pack()
    pack["worker"].pop("owner_sub")
    seed_worker_pack(store, pack)
    assert temporal.schedules == {}
    assert rows(store, "SELECT 1 FROM trigger_cursor WHERE workflow_id = %s", (WF,)) == []


def test_pack_workflows_are_owned_by_the_worker_owner(store):  # noqa: F811
    """E2E-1 (kind): a pack workflow carried ``owner_sub`` NULL / ``created_by='seed'``, so
    the run and lifecycle owner rules named 'seed' — the worker owner could not open the
    run a ticket poll started for them, nor retire the workflow. A person re-assigned
    later keeps the workflow on a re-seed."""
    from services.runtime.run_owner import run_owner

    seed_worker_pack(store, wire_pack(triggers=[SCHEDULE]))
    row = rows(store, "SELECT owner_sub, created_by FROM workflows WHERE id = %s", (WF,))[0]
    assert row["owner_sub"] == OWNER
    assert run_owner({"initiator": "ticket_poll"}, row) == OWNER
    with store._conn() as conn:
        store._exec(conn, "UPDATE workflows SET owner_sub = 'person.new' WHERE id = %s", (WF,))
    seed_worker_pack(store, wire_pack(triggers=[SCHEDULE]))
    assert rows(store, "SELECT owner_sub FROM workflows WHERE id = %s",
                (WF,))[0]["owner_sub"] == "person.new"


def test_a_workflow_a_later_pack_version_adds_follows_the_re_assigned_worker_owner(store):  # noqa: F811
    """E2E-4 (kind): W6 was re-assigned in the Portal; its next pack version added five
    workflows and they went to the PACK's owner, not the worker's — a person who cannot
    open, bind or retire them."""
    import copy

    seed_worker_pack(store, wire_pack(triggers=[SCHEDULE]))
    with store._conn() as conn:
        store._exec(conn, "UPDATE workers SET owner_sub = 'person.new' "
                          "WHERE worker_id = 'wk_dwf_wire'")
    pack = wire_pack(triggers=[SCHEDULE], version="3.1.0")
    extra = copy.deepcopy(pack["workflows"][0])
    extra["id"] = "wf_dwf_wire_added"
    pack["workflows"].append(extra)
    pack["intent_labels"] = []
    seed_worker_pack(store, pack)
    assert rows(store, "SELECT owner_sub FROM workflows WHERE id = %s",
                ("wf_dwf_wire_added",))[0]["owner_sub"] == "person.new"
