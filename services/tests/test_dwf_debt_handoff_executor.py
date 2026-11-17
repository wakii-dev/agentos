"""TD-1959 — the in-process (dev) ``Executor`` runs a ``handoff`` step (ADR-0093 parity).

PG-only. The decision body is the Temporal one (``activities.handoff.start_handoff``),
so what is proven here is the dev engine's own half: the child run is minted once,
started detached on the same executor, the ledger marked, the step result binds as
``${<step>.run_id}`` — and a refusal fails the parent step loud (no child run).
"""
from __future__ import annotations

import asyncio
import json

import pytest

TENANT = "fptshop"
ACTOR = "sub-actor-dwf-ex"
WORKER = "wk_dwf_ex"
TARGET_DEF = {"inputs": [{"name": "ticket", "type": "object", "required": True}],
              "steps": [{"id": "s1", "type": "noop"}]}
PARENT_DEF = {"id": "wf_ex_a", "name": "a", "version": "1",
              "steps": [{"id": "to_next", "type": "handoff",
                         "inputs": {"target_workflow": "wf_ex_b",
                                    "inputs": {"ticket": "${ticket}"},
                                    "item_key": "${ticket.key}"}},
                        {"id": "after", "type": "noop"}]}


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, "
                             "owner_sub) VALUES (%s,%s,'',%s)", (WORKER, TENANT, ACTOR))
    return pg_store


def _wf(store, wf: str, definition: dict, status: str = "published") -> None:
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                          "created_by, definition_json) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)",
                    (wf, TENANT, wf, status, WORKER, ACTOR, json.dumps(definition)))


def _execute(store, tmp_path) -> str:
    from services.runtime import parse_workflow
    from services.runtime.executor import Executor
    from services.runtime.executor_handoff import _CHILDREN

    async def go() -> str:
        run_id = await Executor(store, tmp_path).run_sync(
            parse_workflow(PARENT_DEF),
            {"chain": TENANT, "_on_behalf_of": ACTOR, "ticket": {"key": "AMS-7"}},
            initiator=ACTOR)
        if _CHILDREN:
            await asyncio.gather(*list(_CHILDREN))
        return run_id

    return asyncio.run(go())


def _runs(store, wf: str) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT run_id, status, parent_run_id, inputs_json, error FROM runs "
                  "WHERE workflow_id = %s", (wf,))]


def test_the_dev_executor_runs_a_handoff_step(store, tmp_path):
    _wf(store, "wf_ex_a", PARENT_DEF)
    _wf(store, "wf_ex_b", TARGET_DEF)
    parent_id = _execute(store, tmp_path)
    parent = store.get_run(parent_id)
    assert parent["status"] == "succeeded", parent
    children = _runs(store, "wf_ex_b")
    assert len(children) == 1
    child = children[0]
    assert child["parent_run_id"] == parent_id and child["status"] == "succeeded"
    assert child["inputs_json"]["ticket"] == {"key": "AMS-7"}
    assert child["inputs_json"]["_on_behalf_of"] == ACTOR
    outputs = parent["outputs"] if isinstance(parent.get("outputs"), dict) else json.loads(
        parent.get("outputs_json") or "{}")
    assert outputs["to_next"] == {"run_id": child["run_id"], "target_workflow": "wf_ex_b",
                                  "handoff": True, "reused": False}
    with store._conn() as conn:  # the spawn ledger says dispatched (no second start)
        row = store._fetchone(conn, "SELECT dispatched_at FROM run_spawns "
                                    "WHERE run_id = %s", (child["run_id"],))
    assert row["dispatched_at"] is not None


def test_a_refused_handoff_fails_the_parent_step_loud(store, tmp_path):
    _wf(store, "wf_ex_a", PARENT_DEF)
    _wf(store, "wf_ex_b", TARGET_DEF, status="tested")  # not published ⇒ TargetNotReady
    parent = store.get_run(_execute(store, tmp_path))
    assert parent["status"] == "failed"
    assert _runs(store, "wf_ex_b") == []
    with store._conn() as conn:
        steps = {r["step_id"]: r["status"] for r in store._fetchall(
            conn, "SELECT step_id, status FROM run_steps WHERE run_id = %s",
            (parent["run_id"],))}
    assert steps == {"to_next": "failed"}  # the step after the handoff never ran
