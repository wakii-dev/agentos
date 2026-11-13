"""The device channel's sequence numbers, owned by the core (handoff
`device-real-machine-mac` §4, D-6 / A2 / M7).

`EdgeFrameSeq` is "per-direction, **per-device**". The gateway used to number
server→device frames per *connection*, from 0, so after a reconnect the host
dropped every new job as a duplicate and a job leased on a socket that died was
never sent again. The numbering therefore lives here, in Postgres, on the
machine's own row:

* `edge_devices.seq_out` — highest server→device seq issued. Every frame that
  carries a `seq` (a job, a policy pack, an approval result) takes its number
  from `allocate_seq` — one atomic `UPDATE … RETURNING`, so two gateway pods can
  never hand out the same number.
* `edge_devices.seq_in` — highest device→server seq accepted (`jobs.report`
  raises it), handed back as `hello.resume_from`.
* `edge_jobs.dispatch_seq` / `acked_at` — the seq a job went out under, and when
  the host durably took it. A leased job with no ack is what `resume` re-sends,
  under its ORIGINAL seq, so the host's own duplicate filter stays correct.

`jobs.lease_next` stays the only reader of queued work; this module wraps it and
never decides *which* job a machine may run.
"""
from __future__ import annotations

import logging
from typing import Any

from . import artifacts
from . import jobs as jobs_module
from .ids import is_device_id

logger = logging.getLogger("agentos.runtime.devices.channel_seq")

#: Upper bound accepted from a host-reported sequence (BIGINT headroom).
_SEQ_CEILING = 2**62


def _require_device(store: Any, connection: Any, device_id: str) -> dict:
    if not is_device_id(device_id):
        raise jobs_module.DeviceJobError("Mã máy không hợp lệ.", reason="not_found")
    record = store._fetchone(
        connection,
        "SELECT device_id, status, seq_out, seq_in FROM edge_devices "
        "WHERE device_id = ?",
        (device_id,),
    )
    if record is None:
        raise jobs_module.DeviceJobError("Không tìm thấy máy.", reason="not_found")
    return dict(record)


def seq_marks(store: Any, connection: Any, *, device_id: str) -> dict:
    """`{"seq_out", "seq_in"}` — the two high-water marks of one machine."""
    device = _require_device(store, connection, device_id)
    return {"seq_out": int(device["seq_out"]), "seq_in": int(device["seq_in"])}


def allocate_seq(store: Any, connection: Any, *, device_id: str) -> int | None:
    """Issue the next server→device seq for an ACTIVE machine, else `None`.

    Atomic in the database (`seq_out = seq_out + 1 … RETURNING`): the row lock
    serialises concurrent callers, so the numbers are strictly increasing per
    machine across connections, pods and restarts.
    """
    _require_device(store, connection, device_id)
    record = store._fetchone(
        connection,
        "UPDATE edge_devices SET seq_out = seq_out + 1 "
        "WHERE device_id = ? AND status = 'active' RETURNING seq_out",
        (device_id,),
    )
    return int(dict(record)["seq_out"]) if record is not None else None


def _wire(job: dict) -> dict:
    """The contract projection, with the upload grant re-signed now (B-2)."""
    wire = jobs_module.to_wire(job)
    try:
        wire["payload"] = artifacts.refresh_upload(wire.get("payload"))
    except ValueError as exc:
        raise jobs_module.DeviceJobError(str(exc), reason="invalid") from exc
    return wire


def lease(
    store: Any, connection: Any, *, device_id: str, lease_id: str,
    lease_pod: str = "",
) -> dict:
    """`{"job": <wire>|None, "seq": int|None}` — lease the next job and number it.

    Lease, seq and `dispatch_seq` are written in the caller's ONE transaction: a
    job is never leased without the number it will travel under, and a number
    is never burnt on a lease that rolled back.
    """
    job = jobs_module.lease_next(
        store, connection, device_id=device_id, lease_id=lease_id,
        lease_pod=lease_pod)
    if not job:
        return {"job": None, "seq": None}
    seq = allocate_seq(store, connection, device_id=device_id)
    if seq is None:  # pragma: no cover - lease_next already required `active`
        raise jobs_module.DeviceJobError("Máy không còn hoạt động.", reason="conflict")
    store._exec(
        connection,
        "UPDATE edge_jobs SET dispatch_seq = ?, acked_at = NULL WHERE job_id = ?",
        (seq, job["job_id"]),
    )
    logger.info("edge job numbered id=%s device=%s seq=%s", job["job_id"],
                device_id, seq)
    return {"job": _wire(job), "seq": seq}


def resume(
    store: Any, connection: Any, *, device_id: str, lease_id: str,
    lease_pod: str = "", last_seq_in: int = 0, last_seq_out: int = 0,
) -> dict:
    """`{"jobs": [{"job", "seq"}…], "resume_from": <seq_in>}` after a reconnect.

    Every job this machine leased that the host never acknowledged, oldest seq
    first, re-pointed at the new socket's lease and re-signed. Each keeps its
    original `dispatch_seq`: the host either has it (and drops the resend as a
    duplicate, then acks) or does not (and runs it) — both correct. A machine
    that is no longer active gets nothing back.

    `last_seq_in`/`last_seq_out` are what the host reported in `auth`; they are
    logged as evidence, not trusted — the database is the record of what was
    sent and received.
    """
    device = _require_device(store, connection, device_id)
    resume_from = int(device["seq_in"])
    logger.info("edge resume device=%s host_in=%s host_out=%s core_out=%s core_in=%s",
                device_id, last_seq_in, last_seq_out, device["seq_out"], resume_from)
    if device["status"] != "active":
        return {"jobs": [], "resume_from": resume_from}
    # Never number a new frame at or below what the host already accepted: after
    # a reset of `seq_out` (migration, restore) the host's high-water mark is
    # higher, and every new job would be dropped as a duplicate. Raising only
    # skips numbers — it cannot make two frames share one.
    store._exec(
        connection,
        "UPDATE edge_devices SET seq_out = GREATEST(seq_out, ?) WHERE device_id = ?",
        (min(int(last_seq_in), _SEQ_CEILING), device_id),
    )
    # I-2: a leased job whose run ended while the socket was down is settled,
    # never re-sent (the lifecycle rule in `jobs_transitions`).
    jobs_module.settle_ended(store, connection, scope_sql="device_id = ?",
                             params=(device_id,))
    rows = store._fetchall(
        connection,
        f"SELECT {jobs_module._JOB_COLUMNS} FROM edge_jobs "
        "WHERE device_id = ? AND status = 'leased' AND acked_at IS NULL "
        "  AND dispatch_seq IS NOT NULL AND timeout_at > NOW() "
        f"  AND {jobs_module.live_run_sql()} "
        "ORDER BY dispatch_seq FOR UPDATE",
        (device_id,),
    )
    jobs = [dict(r) for r in rows]
    if jobs:
        store._exec(
            connection,
            "UPDATE edge_jobs SET lease_id = ?, lease_pod = ? "
            "WHERE job_id = ANY(?)",
            (lease_id, lease_pod[:128], [j["job_id"] for j in jobs]),
        )
    return {"jobs": [{"job": _wire(j), "seq": int(j["dispatch_seq"])} for j in jobs],
            "resume_from": resume_from}


def ack(store: Any, connection: Any, *, device_id: str, seq: int) -> bool:
    """Mark the job sent to this machine under `seq` as durably taken.

    Idempotent: a repeated ack keeps the first `acked_at` and still answers
    `True`. Scoped to the machine, so one host cannot acknowledge another's job.
    Returns `False` when no job of this machine went out under `seq` (a policy
    pack or approval frame also carries a seq, and acking those is harmless).
    """
    _require_device(store, connection, device_id)
    cursor = store._exec(
        connection,
        "UPDATE edge_jobs SET acked_at = COALESCE(acked_at, NOW()) "
        "WHERE device_id = ? AND dispatch_seq = ?",
        (device_id, int(seq)),
    )
    return bool(getattr(cursor, "rowcount", 0))


__all__ = ["ack", "allocate_seq", "lease", "resume", "seq_marks"]
