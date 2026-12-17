"""Which machine a run was started from, and which machine its steps therefore run on (#3325).

Harness component (rules.md §0): **Orchestration** (placement) over **Security** (a machine
is named by a header, so it is believed only after the server found it among the starter's
own, active machines).

A person may have several machines. A run started in Cowork on one of them belongs THERE:
its folder question, and every step that runs on a machine. Cowork names its machine in
``X-Cowork-Device`` (``api/_origin_device`` binds it for the request); the two doors that
start a run for a person (``intent/dispatch.start_run`` and ``POST /runs``) stamp it as the
server-owned run input :data:`~..session_runner_gate.ORIGIN_DEVICE_INPUT_KEY`.

Choosing the folder on ANOTHER machine moves the whole run there (:func:`move_run`): the
steps after it must find what that folder step left on that machine.

No origin (the Portal, a schedule, an older Cowork, a machine that is not the starter's) ⇒
no pin, as before: any of the person's machines may take the step, and each one asks for a
folder; the one where it is chosen gets the work.
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from ..session_runner_gate import ORIGIN_DEVICE_INPUT_KEY
from .features import may_run
from .ids import is_device_id

#: The machine the request being served says it comes from. Unproven: see :func:`origin_inputs`.
_claimed: ContextVar[str | None] = ContextVar("agentos_origin_device", default=None)


def claim_origin(device_id: object) -> None:
    """Remember for this request what the client says; a malformed id is no claim."""
    _claimed.set(device_id if is_device_id(device_id) else None)


def _own_active(store: Any, connection: Any, *, device_id: str, tenant_id: str,
                user_sub: str) -> dict | None:
    row = store._fetchone(
        connection,
        "SELECT device_id, capabilities, features FROM edge_devices "
        "WHERE device_id = ? AND tenant_id = ? AND user_sub = ? AND status = 'active'",
        (device_id, tenant_id, user_sub))
    return dict(row) if row is not None else None


def origin_inputs(store: Any, *, tenant_id: str, user_sub: str) -> dict[str, str]:
    """The run input naming the machine the run is started from; ``{}`` when the request
    named none, or one that is not an active machine of this person in this tenant."""
    claimed = _claimed.get()
    if not claimed or not tenant_id or not user_sub:
        return {}
    with store._conn() as connection:
        found = _own_active(store, connection, device_id=claimed, tenant_id=tenant_id,
                            user_sub=user_sub)
    return {ORIGIN_DEVICE_INPUT_KEY: claimed} if found else {}


def machine_for(store: Any, connection: Any, *, run_id: str, tenant_id: str, user_sub: str,
                kind: str) -> str | None:
    """The machine this step is for, or ``None`` = any machine of the person.

    Read again for every step: a machine unlinked since the start no longer holds its run.
    One that may not run ``kind`` does not either, or the step would wait for nothing. A
    ``file_list`` is pinned regardless: choosing the folder there is what approves it."""
    row = store._fetchone(
        connection, "SELECT inputs_json ->> ? AS origin FROM runs WHERE run_id = ?",
        (ORIGIN_DEVICE_INPUT_KEY, run_id))
    origin = dict(row or {}).get("origin")
    if not is_device_id(origin):
        return None
    device = _own_active(store, connection, device_id=origin, tenant_id=tenant_id,
                         user_sub=user_sub)
    if device is None or (kind != "file_list" and not may_run(device, kind)):
        return None
    return origin


def machine_to_resume(store: Any, connection: Any, job: dict) -> str | None:
    """Where a parked job goes when its person says "carry on". A download stays on the
    machine whose folder its payload names; any other goes to :func:`machine_for`."""
    if (job.get("payload") or {}).get("download_dir"):
        held = job.get("device_id")
        mine = is_device_id(held) and _own_active(
            store, connection, device_id=held, tenant_id=job["tenant_id"],
            user_sub=job["user_scope"])
        return held if mine else None
    return machine_for(store, connection, run_id=job["run_id"], tenant_id=job["tenant_id"],
                       user_sub=job["user_scope"], kind=job["kind"])


def move_run(store: Any, connection: Any, *, run_id: str, device_id: str) -> None:
    """The run belongs to ``device_id`` from now on. The caller has checked whose it is.

    Also what no machine has taken yet: a step queued, or a folder asked for, in a branch
    that runs beside this one. Work that names a folder stays with the machine that holds
    it: on another one the same path is another folder, with other files in it."""
    store._exec(
        connection, "UPDATE runs SET inputs_json = inputs_json || ?::jsonb WHERE run_id = ?",
        (store._json({ORIGIN_DEVICE_INPUT_KEY: device_id}), run_id))
    for row in store._fetchall(
            connection,
            "SELECT job_id, kind, tenant_id, user_scope FROM edge_jobs WHERE run_id = ? "
            "AND device_id IS DISTINCT FROM ? AND payload ->> 'download_dir' IS NULL "
            "AND ((status = 'queued' AND payload ->> 'grant_id' IS NULL) "
            " OR (status = 'degraded' AND kind = 'file_list')) "
            "FOR UPDATE SKIP LOCKED", (run_id, device_id)):
        job = dict(row)
        store._exec(connection, "UPDATE edge_jobs SET device_id = ? WHERE job_id = ?", (
            machine_for(store, connection, run_id=run_id, tenant_id=job["tenant_id"],
                        user_sub=job["user_scope"], kind=job["kind"]), job["job_id"]))


def carried_origin(parent_inputs: dict) -> dict[str, str]:
    """What a hand-off child keeps of its parent's machine: it acts for the same person."""
    device_id = parent_inputs.get(ORIGIN_DEVICE_INPUT_KEY)
    return {ORIGIN_DEVICE_INPUT_KEY: device_id} if is_device_id(device_id) else {}


__all__ = ["carried_origin", "claim_origin", "machine_for", "machine_to_resume", "move_run",
           "origin_inputs"]
