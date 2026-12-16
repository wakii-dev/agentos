"""The ledger of files sent from a person's folder (spec ``cowork-folder-transfer`` D-9, D-10,
D-11; table in ``migrations/file_transfers.py``).

Everything ``folder_transfer`` must remember to resume lives here, one row per file. Two
rules make "never send the same file twice" hold:

* a row goes to ``sending`` WITHOUT a job, then the job and ``job_id`` are written in one
  transaction. So ``sending`` with no ``job_id`` means nothing reached a machine;
* what a job came to is read by :func:`outcome_of` alone. A job no machine ever took was not
  sent; a job a machine took and never answered for is ``uncertain``, and nothing in this
  module moves a row out of ``uncertain``: a person checks the destination (OQ-4). Saving the
  file again gives it a new modified time, which is a new row;
* every write names the run AND the try it speaks for, and the state it leaves
  (:data:`_LEAVES`): another run, or an attempt of the same run that Temporal has already
  replaced, cannot overwrite what the current one learnt.
"""
from __future__ import annotations

import unicodedata
import uuid
from typing import Any

from . import jobs as jobs_module
from .jobs_transitions import fail_degraded, live_run_sql

PENDING, SENDING, UPLOADED, MOVED = "pending", "sending", "uploaded", "moved"
FAILED, UNCERTAIN = "failed", "uncertain"
#: The destination has the file.
SENT_STATES = frozenset({UPLOADED, MOVED})

#: The states a row may be in when it moves to the key.
_LEAVES: dict[str, tuple[str, ...]] = {
    PENDING: (PENDING, SENDING, FAILED), FAILED: (PENDING, SENDING, FAILED),
    UNCERTAIN: (SENDING,), UPLOADED: (SENDING, UPLOADED), MOVED: (UPLOADED,)}

#: Host codes that mean "it may have arrived" (``folder_jobs.rs``, ``journal.rs``).
_MAYBE_SENT = frozenset({"upload_unknown", "host_restarted"})
#: Refused before the file was read (``enforcer.rs``): certainly not sent.
HOST_REFUSALS = frozenset({
    jobs_module.DEGRADE_GRANT_MISS, "upload_host_miss", "write_denied", "policy_invalid",
    "level_exceeded", "payload_invalid", "unsupported_kind"})

_COLUMNS = ("transfer_id, tenant_id, workflow_id, user_sub, destination, name, name_key, "
            "bytes, modified_at, state, attempt, run_id, step_id, device_id, job_id, error_code, "
            "uploaded_at")


def name_key(name: str) -> str:
    """One spelling per name, whichever way the disk composes its accents."""
    return unicodedata.normalize("NFC", name)


def open_batch(store: Any, connection: Any, *, tenant_id: str, workflow_id: str,
               user_sub: str, destination: str, run_id: str, step_id: str, device_id: str,
               files: list[dict]) -> dict[str, dict]:
    """``{name_key: row}`` for ``files`` (``name`` as the disk spells it, ``bytes``,
    ``modified_at``), creating the missing rows and taking over the ones no live run holds.

    ``row["busy"]`` is True for a file another LIVE run is handling: the caller must leave it
    alone. Idempotent: a resumed step reads back its own rows."""
    out: dict[str, dict] = {}
    for item in files:
        key = name_key(item["name"])
        file = (tenant_id, workflow_id, user_sub, destination, key, int(item["bytes"]),
                int(item["modified_at"]))
        store._exec(
            connection,
            "INSERT INTO file_transfers (transfer_id, tenant_id, workflow_id, user_sub, "
            "destination, name_key, bytes, modified_at, name, run_id, step_id, device_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT ON CONSTRAINT uq_file_transfers_file DO NOTHING",
            (f"ft_{uuid.uuid4().hex[:16]}", *file, item["name"], run_id, step_id, device_id))
        row = dict(store._fetchone(
            connection,
            f"SELECT {_COLUMNS}, ({live_run_sql('file_transfers')}) AS holder_live "
            "FROM file_transfers WHERE tenant_id = ? AND workflow_id = ? AND user_sub = ? "
            "AND destination = ? AND name_key = ? AND bytes = ? AND modified_at = ? "
            "FOR UPDATE", file))
        row["busy"] = (row.pop("holder_live") and row["run_id"] != run_id
                       and row["state"] in (PENDING, SENDING))
        if not row["busy"] and row["state"] != UNCERTAIN:  # that one keeps the run it is from
            store._exec(
                connection,
                "UPDATE file_transfers SET run_id = ?, step_id = ?, device_id = ?, name = ?, "
                "updated_at = NOW() WHERE transfer_id = ?",
                (run_id, step_id, device_id, item["name"], row["transfer_id"]))
            row.update(run_id=run_id, step_id=step_id, device_id=device_id, name=item["name"])
        out[key] = row
    return out


def begin(store: Any, connection: Any, *, transfer_id: str, run_id: str) -> dict | None:
    """Take the file for one try: ``sending``, next attempt number, no job yet. ``None`` when
    it is not this run's to send (sent, uncertain, or taken by another run)."""
    row = store._fetchone(
        connection,
        "UPDATE file_transfers SET state = 'sending', attempt = attempt + 1, job_id = NULL, "
        "error_code = NULL, updated_at = NOW() "
        "WHERE transfer_id = ? AND run_id = ? AND (state IN ('pending', 'failed') "
        "  OR (state = 'sending' AND job_id IS NULL)) "
        f"RETURNING {_COLUMNS}", (transfer_id, run_id))
    return dict(row) if row is not None else None


def bind_job(store: Any, connection: Any, *, transfer_id: str, run_id: str, attempt: int,
             job_id: str) -> bool:
    """Record the job that carries the file. MUST share the transaction that queued it, and
    ``False`` MUST undo it: a later attempt of the step took the file while this one was
    waiting for its link."""
    return store._fetchone(
        connection, "UPDATE file_transfers SET job_id = ?, updated_at = NOW() "
                    "WHERE transfer_id = ? AND run_id = ? AND attempt = ? AND state = 'sending' "
                    "AND job_id IS NULL RETURNING transfer_id",
        (job_id, transfer_id, run_id, attempt)) is not None


def current(store: Any, connection: Any, *, transfer_id: str) -> dict:
    return dict(store._fetchone(
        connection, f"SELECT {_COLUMNS} FROM file_transfers WHERE transfer_id = ?",
        (transfer_id,)))


def mark(store: Any, connection: Any, row: dict, *, run_id: str, state: str,
         error_code: str | None = None) -> None:
    """Write what became of the file of ``row`` (as the caller last read it), if it is still
    ``run_id``'s, on the same try, and the move is one of :data:`_LEAVES`. Otherwise nothing
    is written."""
    held = ", ".join(f"'{s}'" for s in _LEAVES[state])
    store._exec(
        connection,
        "UPDATE file_transfers SET state = ?, error_code = ?, "
        "uploaded_at = CASE WHEN ? THEN COALESCE(uploaded_at, NOW()) ELSE uploaded_at END, "
        "moved_at = CASE WHEN ? THEN NOW() ELSE moved_at END, updated_at = NOW() "
        f"WHERE transfer_id = ? AND run_id = ? AND attempt = ? "
        f"AND state IN ({held})",
        (state, error_code, state in SENT_STATES, state == MOVED,
         row["transfer_id"], run_id, row["attempt"]))


def outcome_of(job: dict) -> tuple[str, str | None]:
    """``(state, code)`` of the file an ENDED ``file_upload`` job carried."""
    status, reason = job["status"], str(job.get("degrade_reason") or "")
    if status == "succeeded":
        return UPLOADED, None
    error = str(job.get("error") or "")
    if status == "failed":
        return (UNCERTAIN, error) if error in _MAYBE_SENT else (FAILED, error or "failed")
    if reason in HOST_REFUSALS:
        return FAILED, reason
    if job.get("started_at") is None:  # no machine ever took it
        return PENDING, reason or status
    return UNCERTAIN, reason or status


def settle_job(store: Any, connection: Any, job: dict) -> None:
    """A ``degraded`` job whose outcome the ledger now holds is over: end it, so it does not
    sit in the person's list of work waiting for them."""
    if job["status"] == "degraded":
        fail_degraded(store, connection, job_id=job["job_id"],
                      error=str(job.get("degrade_reason") or "degraded"))


__all__ = ["FAILED", "HOST_REFUSALS", "MOVED", "PENDING", "SENDING", "SENT_STATES",
           "UNCERTAIN", "UPLOADED", "begin", "bind_job", "current", "mark", "name_key",
           "open_batch", "outcome_of", "settle_job"]
