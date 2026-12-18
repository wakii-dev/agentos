"""The ``run_spawns`` ledger — exactly one run per spawn key (T-5 / T-6).

Every run the platform starts on its own (a new ticket, a handoff) goes through
:func:`mint_spawned_run`. The guarantee, stated precisely:

* **one run row per key** — the ledger row is claimed with ``INSERT … ON CONFLICT DO
  NOTHING`` and locked (``FOR UPDATE``) while the run row is minted, so two attempts
  serialize; a later attempt reuses ``run_id``. If a crash lands between the run
  row's commit and the ledger's, the next attempt finds that run by its
  ``inputs_json._spawn_key`` and adopts it instead of minting a second one.
* **one dispatch per key** — ``dispatched_at`` is written by
  :func:`mark_dispatched` only after the Temporal child start was accepted (or
  proven already started, ``WorkflowAlreadyStartedError``, with
  ``REJECT_DUPLICATE``). Rows minted but never dispatched come back from
  :func:`pending_spawns` and are dispatched with their ORIGINAL ``run_id``.

DB I/O only — called from activities, never from a workflow body.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from typing import Any

from temporalio import activity

from ..migrations.trigger_cursor import SPAWN_ORIGINS, TABLE_SPAWNS

logger = logging.getLogger("agentos.runtime.triggers.spawn")

#: Run-input key carrying the spawn key (the orphan-adoption lookup reads it).
SPAWN_KEY_INPUT = "_spawn_key"
#: Platform keys :func:`mint_spawned_run` (and its callers) stamp into a spawned run's inputs
#: WITHOUT the ``_`` prefix — the tenant chain and the owning worker. Not business inputs:
#: a reader comparing two hands' inputs strips them (``activities.handoff._business_inputs``).
STAMPED_INPUT_KEYS = ("chain", "worker_id")


def spawn_key(origin: str, *parts: str) -> str:
    """``sha256`` over ``origin`` + ``parts`` joined by ``\\x1f`` (no concat collision).

    A missing part makes the key non-derivable — raise rather than hash ``None``.
    """
    if origin not in SPAWN_ORIGINS:
        raise ValueError(f"unknown spawn origin {origin!r}")
    if any(p is None for p in parts):
        raise ValueError("spawn_key: every part is required")
    raw = "\x1f".join((origin, *(str(p) for p in parts)))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SpawnedRun:
    """One ledger row resolved to its run. ``inputs`` are the run's stored inputs."""

    spawn_key: str
    run_id: str
    workflow_id: str
    inputs: dict[str, Any] = field(default_factory=dict)
    dispatched: bool = False
    created: bool = False

    def as_dispatch(self) -> dict[str, Any]:
        """The shape ``workflows.dispatch_spawned`` consumes (JSON-safe)."""
        return {"spawn_key": self.spawn_key, "run_id": self.run_id,
                "workflow_id": self.workflow_id, "inputs": dict(self.inputs)}


def _inputs_of(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _run_inputs(store: Any, conn: Any, run_id: str) -> dict[str, Any]:
    row = store._fetchone(conn, "SELECT inputs_json FROM runs WHERE run_id = %s", (run_id,))
    return _inputs_of((row or {}).get("inputs_json"))


def _orphan_run(store: Any, conn: Any, *, key: str, tenant_id: str,
                workflow_id: str) -> str | None:
    """A run minted under ``key`` whose ledger write never committed (crash window)."""
    row = store._fetchone(
        conn,
        "SELECT run_id FROM runs WHERE tenant_id = %s AND workflow_id = %s "
        "AND inputs_json->>%s = %s ORDER BY started_at LIMIT 1",
        (tenant_id, workflow_id, SPAWN_KEY_INPUT, key))
    return (row or {}).get("run_id")


def mint_spawned_run(
    store: Any, *, key: str, tenant_id: str, origin: str, source_ref: str,
    item_key: str, item_version: str, workflow_id: str, inputs: dict[str, Any],
    initiator: str, workspace: str, parent_run_id: str | None = None,
    workflow_version_id: str | None = None,
) -> SpawnedRun:
    """The run for ``key`` — minted on first call, reused on every later call.

    ``inputs`` must already carry the server-authoritative ``chain`` (= ``tenant_id``)
    and the acting identity; this function adds only :data:`SPAWN_KEY_INPUT`.
    """
    if (inputs or {}).get("chain") != tenant_id:
        raise ValueError("spawned run inputs must carry chain == tenant_id")
    with store._conn() as conn:
        store._exec(
            conn,
            f"INSERT INTO {TABLE_SPAWNS} (spawn_key, tenant_id, origin, source_ref, "
            "item_key, item_version, workflow_id, parent_run_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (spawn_key) DO NOTHING",
            (key, tenant_id, origin, source_ref, item_key, item_version or "",
             workflow_id, parent_run_id))
        row = store._fetchone(
            conn, f"SELECT tenant_id, workflow_id, run_id, dispatched_at FROM {TABLE_SPAWNS} "
                  "WHERE spawn_key = %s FOR UPDATE", (key,))
        if row is None or row["tenant_id"] != tenant_id or row["workflow_id"] != workflow_id:
            # A key is a hash over (tenant, …): a mismatch is a bug, never a reuse.
            raise RuntimeError(f"spawn ledger row {key} does not match its request")
        if row["run_id"]:
            return SpawnedRun(key, row["run_id"], workflow_id,
                              _run_inputs(store, conn, row["run_id"]),
                              dispatched=row["dispatched_at"] is not None)
        owner = store._fetchone(
            conn, "SELECT worker_id FROM workflows WHERE id = %s", (workflow_id,))
        # A spawned run is the worker's run, like one started at a door: person PAT steps need it.
        worker_id = dict(owner)["worker_id"] if owner else None
        worker = {"worker_id": worker_id} if worker_id else {}
        run_inputs = {**worker, **inputs, SPAWN_KEY_INPUT: key}
        run_id = _orphan_run(store, conn, key=key, tenant_id=tenant_id,
                             workflow_id=workflow_id)
        created = run_id is None
        if created:
            # Own connection (store.create_run is the ONLY runs writer); the ledger row
            # lock above serializes a concurrent attempt behind this one.
            run_id = store.create_run(
                workflow_id=workflow_id, workflow_version="", inputs=run_inputs,
                workspace=workspace, initiator=initiator,
                workflow_version_id=workflow_version_id)
        else:
            run_inputs = _run_inputs(store, conn, run_id)
            logger.warning("spawn %s adopted orphan run %s (crash-window recovery)",
                           key, run_id)
        if parent_run_id:
            store._exec(conn, "UPDATE runs SET parent_run_id = %s WHERE run_id = %s "
                              "AND parent_run_id IS NULL", (parent_run_id, run_id))
        store._exec(conn, f"UPDATE {TABLE_SPAWNS} SET run_id = %s WHERE spawn_key = %s",
                    (run_id, key))
    return SpawnedRun(key, run_id, workflow_id, run_inputs, dispatched=False, created=created)


def pending_spawns(store: Any, *, tenant_id: str, origin: str,
                   source_ref: str) -> list[SpawnedRun]:
    """Rows of this source with a run but no accepted dispatch (oldest first)."""
    out: list[SpawnedRun] = []
    with store._conn() as conn:
        rows = store._fetchall(
            conn,
            f"SELECT s.spawn_key, s.run_id, s.workflow_id, r.inputs_json "
            f"FROM {TABLE_SPAWNS} s JOIN runs r ON r.run_id = s.run_id "
            "WHERE s.tenant_id = %s AND s.origin = %s AND s.source_ref = %s "
            "AND s.dispatched_at IS NULL ORDER BY s.claimed_at, s.spawn_key",
            (tenant_id, origin, source_ref))
    for r in rows or []:
        out.append(SpawnedRun(r["spawn_key"], r["run_id"], r["workflow_id"],
                              _inputs_of(r.get("inputs_json"))))
    return out


_OPEN_CONTINUATION_SQL = f"""
WITH RECURSIVE up(start_run, run_id, parent, depth) AS (
  SELECT r.run_id, r.run_id, r.parent_run_id, 0
    FROM {TABLE_SPAWNS} s JOIN runs r ON r.run_id = s.run_id
   WHERE s.tenant_id = %(tenant)s AND left(s.item_key, %(plen)s) = %(prefix)s
     AND NOT (r.status = ANY(%(terminal)s)) AND r.started_at >= %(cutoff)s
  UNION ALL
  SELECT u.start_run, r.run_id, r.parent_run_id, u.depth + 1
    FROM up u JOIN runs r ON r.run_id = u.parent
   WHERE u.depth < %(depth)s AND r.tenant_id = %(tenant)s)
SELECT s.spawn_key, s.run_id, s.item_version, r.status
  FROM up
  JOIN {TABLE_SPAWNS} s ON s.run_id = up.start_run
  JOIN runs r ON r.run_id = s.run_id
 WHERE up.parent IS NULL AND up.run_id IN (
        SELECT d.run_id FROM {TABLE_SPAWNS} d
         WHERE d.tenant_id = %(tenant)s AND d.origin = %(origin)s
           AND d.source_ref = %(source_ref)s AND d.item_key = %(item_key)s
           AND d.run_id IS NOT NULL)
 ORDER BY s.claimed_at DESC LIMIT 1
"""


def open_spawned_run(store: Any, *, tenant_id: str, origin: str, source_ref: str,
                     item_key: str, exclude_version: str = "") -> dict[str, Any] | None:
    """The newest run this source spawned for ``item_key`` (any OTHER version than
    ``exclude_version``) that is not terminal yet — running, waiting for approval … —
    or ``None``. A newer version of the item must wait for it (spec ams-w1 R-8).

    A continuation of the item's chain counts too (#3353): a run spawned by a hand-off whose
    ``item_key`` is ``<item_key>:<suffix>`` (W1-02 → W1-01 REENTRY ``<KEY>:continue``) and that
    hangs below a run this source spawned for ``item_key``. Its item_key differs from the scan's,
    so the exact-key read above cannot see it; without it a newer ticket version minted a second
    W1-01 run while the continuation waited on its card (two identical comments)."""
    from datetime import timedelta

    from services.api.config_run_limits import get_ticket_hold_horizon_hours

    from ..activities.handoff import MAX_CHAIN_DEPTH
    from ..store import _RUN_TERMINAL_STATUSES

    with store._conn() as conn:
        found = store._fetchone(
            conn,
            f"SELECT s.spawn_key, s.run_id, s.item_version, r.status "
            f"FROM {TABLE_SPAWNS} s JOIN runs r ON r.run_id = s.run_id "
            "WHERE s.tenant_id = %s AND s.origin = %s AND s.source_ref = %s "
            "AND s.item_key = %s AND s.item_version <> %s "
            "AND NOT (r.status = ANY(%s)) ORDER BY s.claimed_at DESC LIMIT 1",
            (tenant_id, origin, source_ref, item_key, exclude_version or "",
             list(_RUN_TERMINAL_STATUSES)))
        if found:
            return found
        prefix = f"{item_key}:"
        return store._fetchone(conn, _OPEN_CONTINUATION_SQL, {
            "tenant": tenant_id, "origin": origin, "source_ref": source_ref,
            "item_key": item_key, "prefix": prefix, "plen": len(prefix),
            "terminal": list(_RUN_TERMINAL_STATUSES), "depth": MAX_CHAIN_DEPTH,
            # the SAME horizon as ticket_hold.open_chain_keys: a continuation stuck for good
            # (non-terminal for days) stops blocking a newer version of the ticket
            "cutoff": store._now() - timedelta(hours=get_ticket_hold_horizon_hours())})


def mark_dispatched(store: Any, keys: list[str]) -> int:
    """Stamp ``dispatched_at`` once per key (a re-mark is a no-op). Returns rows changed."""
    clean = [str(k) for k in keys or [] if k]
    if not clean:
        return 0
    with store._conn() as conn:
        cur = store._exec(
            conn, f"UPDATE {TABLE_SPAWNS} SET dispatched_at = NOW() "
                  "WHERE spawn_key = ANY(%s) AND dispatched_at IS NULL", (clean,))
        return int(getattr(cur, "rowcount", 0) or 0)


@activity.defn(name="mark_spawns_dispatched")
async def mark_spawns_dispatched(keys: list[str]) -> dict:
    """Workflow-side seam for :func:`mark_dispatched` (DB I/O lives in an activity)."""
    from ..store import Store

    return {"marked": mark_dispatched(Store(), list(keys or []))}


__all__ = ["SPAWN_KEY_INPUT", "STAMPED_INPUT_KEYS", "SpawnedRun", "mark_dispatched", "mark_spawns_dispatched",
           "mint_spawned_run", "open_spawned_run", "pending_spawns", "spawn_key"]
