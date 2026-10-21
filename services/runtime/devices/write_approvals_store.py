"""Form-submit confirmations on a machine: ask, decide, deliver (spec mcp-enablement
R-13). Storage half of ``write_approvals`` — split for the size budget (rules §6.2).

The ONE writer of ``edge_write_confirmations`` / ``edge_standing_approvals``:

* :func:`handle_request` — the machine's ``approval_request`` (via the gateway's
  internal door). Only a job of THIS machine that carries ``payload.confirm`` is
  handled; every other request stays rejected (``approval_mirroring_unsupported``),
  the fail-closed behaviour the gateway had before R-13. A hash/level that does
  not match the job is ``refused`` (``write_confirm_mismatch``). A valid standing
  approval (tenant flag on, fingerprint unchanged) answers at once with a signed
  ``standing`` reference; otherwise one ``pending`` row per job asks the owner.
* :func:`decide` — the owner's Xác nhận / Huỷ (Portal or Cowork), optionally
  creating a standing approval.
* :func:`next_result` — the next decided, undelivered answer for one machine,
  under a core-issued ``seq`` (``channel_seq.allocate_seq``); expires overdue asks
  first.
* :func:`revoke_standing` — the Portal's "Thu hồi" (the reads live in
  ``write_approvals.list_confirmations`` / ``list_standing``).

Every state change writes an ``edge.write.*`` audit row in the caller's
transaction. Errors are :class:`WriteApprovalError` (a ``DeviceJobError``), so the
API's ``device_errors`` maps them onto the platform envelope unchanged.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from . import channel_seq
from . import jobs as jobs_module
from . import write_approvals as wa
from .write_approvals import (
    _CONF_COLUMNS, _STANDING_COLUMNS, _iso_or_none, _now, _standing_rows, _ts,
)
from .ids import mint_confirmation_id, mint_standing_id
from .replay_payload import _json

logger = logging.getLogger("agentos.runtime.devices.write_approvals")

#: The tenant flag (``admin_flags.FEATURE_FLAGS``) an admin turns off to stop every
#: standing approval of the tenant from being honoured (or created).
FLAG_STANDING = "devices.standing_approval_enabled"

DECISION_APPROVED = "approved"
DECISION_REJECTED = "rejected"
DECISION_PENDING = "pending"
DECISION_EXPIRED = "expired"

#: Reasons on a rejected answer that is not one of the job degrade reasons.
REJECT_UNSUPPORTED = "approval_mirroring_unsupported"
REJECT_JOB_NOT_LIVE = "job_not_live"
REJECT_DEVICE_NOT_ACTIVE = "device_not_active"
#: The job's level is above what a confirmation may lift (``wa.CONFIRMABLE_LEVEL``);
#: the host's enforcer reason for the same case.
REJECT_LEVEL_EXCEEDED = "level_exceeded"
#: ``end_reason`` of a standing approval the fingerprint no longer matches / that a
#: newer one replaced.
END_WORKFLOW_CHANGED = "workflow_changed"
END_REPLACED = "replaced"

#: Job statuses during which the machine can be holding a filled form.
_LIVE_JOB_STATUSES = frozenset({"leased", "running"})
#: Decided statuses that still owe the machine an answer.
_DELIVERABLE = ("confirmed", "cancelled", "expired")
_SYSTEM_ACTOR = "system:write_approvals"
MIN_REVOKE_REASON = 5

class WriteApprovalError(jobs_module.DeviceJobError):
    """A refused confirmation operation. ``reason`` ∈ {invalid, forbidden,
    not_found, conflict} — the categories ``_devices_shapes.STATUS_BY_REASON`` maps."""


def standing_enabled(store: Any, tenant_id: str) -> bool:
    """The tenant's ``devices.standing_approval_enabled``: the per-tenant override
    when set, else the flag's default (ON) — the same resolution
    ``routes_admin_flags._resolve_flag`` reports."""
    from ..admin_flags import get_flag, parse_bool
    from ..tenant_config_store import get_value

    raw = get_value(store, tenant_id, FLAG_STANDING)
    if raw is not None:
        return parse_bool(raw)
    flag = get_flag(FLAG_STANDING)
    if flag is None:  # pragma: no cover - registry and this module ship together
        raise RuntimeError(f"tenant flag {FLAG_STANDING!r} is not registered")
    return bool(flag.default_resolver())


def _audit(store: Any, connection: Any, *, actor: str, event_type: str, tenant_id: str,
           run_id: str | None, payload: dict) -> None:
    """One audit row in the caller's transaction (same row shape as
    ``api._devices_shapes.audit``; the runtime cannot import the API layer)."""
    store._exec(  # noqa: SLF001 — runtime store boundary
        connection,
        "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
        "tenant_id) VALUES (?,?,?,?,?,?)",
        (run_id, actor, event_type, store._json(payload), store._now(), tenant_id))


def _answer(decision: str, *, reason: str | None = None, ref: dict | None = None,
            decided_by: str | None = None, decided_at: Any = None,
            confirmation_id: str | None = None, decision_hash: str | None = None) -> dict:
    return {"decision": decision, "approval_ref": ref, "reason": reason,
            "decided_by": decided_by, "decided_at": _iso_or_none(decided_at),
            "confirmation_id": confirmation_id, "decision_hash": decision_hash}


def _conf_row(store: Any, connection: Any, where: str, params: tuple, *,
              lock: bool = False) -> dict | None:
    record = store._fetchone(  # noqa: SLF001
        connection,
        f"SELECT {_CONF_COLUMNS} FROM edge_write_confirmations c WHERE {where} "
        "ORDER BY c.created_at DESC LIMIT 1" + (" FOR UPDATE" if lock else ""), params)
    return dict(record) if record is not None else None


def _insert_confirmation(store: Any, connection: Any, **row: Any) -> dict | None:
    """INSERT one row; ``None`` when a ``pending`` row for the job already exists
    (the partial unique index decides a race, not a read-then-write)."""
    columns = ("confirmation_id", "tenant_id", "job_id", "run_id", "step_id", "device_id",
               "user_sub", "workflow_id", "workflow_fingerprint", "level", "summary",
               "summary_hash", "mode", "standing_id", "status", "decided_by", "decided_at",
               "reason", "approval_ref", "expires_at", "result_delivered_at")
    values = tuple(store._json(row[c]) if c in ("summary", "approval_ref") and row.get(c)
                   is not None else row.get(c) for c in columns)
    record = store._fetchone(  # noqa: SLF001
        connection,
        f"INSERT INTO edge_write_confirmations ({', '.join(columns)}) "
        f"VALUES ({', '.join('?' for _ in columns)}) "
        "ON CONFLICT (job_id) WHERE status = 'pending' DO NOTHING RETURNING confirmation_id",
        values)
    return dict(record) if record is not None else None


def _active_standing(store: Any, connection: Any, *, tenant_id: str, workflow_id: str,
                     step_id: str, user_sub: str, device_id: str) -> dict | None:
    record = store._fetchone(  # noqa: SLF001
        connection,
        f"SELECT {_STANDING_COLUMNS} FROM edge_standing_approvals s WHERE s.tenant_id = ? "
        "AND s.workflow_id = ? AND s.step_id = ? AND s.user_sub = ? AND s.device_id = ? "
        "AND s.status = 'active' FOR UPDATE",
        (tenant_id, workflow_id, step_id, user_sub, device_id))
    return dict(record) if record is not None else None


def _end_standing(store: Any, connection: Any, standing: dict, *, status: str,
                  ended_by: str, end_reason: str, event_type: str) -> None:
    store._exec(  # noqa: SLF001
        connection,
        "UPDATE edge_standing_approvals SET status = ?, ended_by = ?, ended_at = NOW(), "
        "end_reason = ? WHERE standing_id = ? AND status = 'active'",
        (status, ended_by, end_reason, standing["standing_id"]))
    _audit(store, connection, actor=ended_by if ":" in ended_by else f"user:{ended_by}",
           event_type=event_type, tenant_id=standing["tenant_id"], run_id=None,
           payload={"standing_id": standing["standing_id"],
                    "workflow_id": standing["workflow_id"], "step_id": standing["step_id"],
                    "device_id": standing["device_id"], "user_sub": standing["user_sub"],
                    "end_reason": end_reason})


# ── the machine asks ─────────────────────────────────────────────────────────

def handle_request(store: Any, connection: Any, *, device_id: str, request: dict) -> dict:
    """Answer one ``approval_request`` frame (minus ``v``/``t``/``seq``): ``approved``
    with a signed reference, ``rejected`` with a named reason, or ``pending``."""
    asked_hash = request.get("decision_hash")
    device = store._fetchone(  # noqa: SLF001
        connection, "SELECT tenant_id, user_sub, status FROM edge_devices WHERE device_id = ?",
        (device_id,))
    device = dict(device) if device is not None else {}
    if device.get("status") != "active":
        return _answer(DECISION_REJECTED, reason=REJECT_DEVICE_NOT_ACTIVE,
                       decision_hash=asked_hash)
    try:
        job = jobs_module.get_job(store, connection, job_id=str(request.get("job_id") or ""),
                                  tenant_id=device["tenant_id"])
    except jobs_module.DeviceJobError:
        job = {}
    payload = _json(job.get("payload"), {}) or {}
    confirm = payload.get("confirm")
    if job.get("device_id") != device_id or not isinstance(confirm, dict):
        # Not a form submit of this machine: the pre-R-13 answer, unchanged.
        return _answer(DECISION_REJECTED, reason=REJECT_UNSUPPORTED, decision_hash=asked_hash)
    if job.get("status") not in _LIVE_JOB_STATUSES:
        return _answer(DECISION_REJECTED, reason=REJECT_JOB_NOT_LIVE, decision_hash=asked_hash)

    tenant_id, owner = device["tenant_id"], device["user_sub"]
    level = int(payload.get("level") if isinstance(payload.get("level"), int) else 5)
    expected_hash = str(confirm.get("summary_hash") or "")
    ctx = wa.run_context(store, connection, run_id=job["run_id"])
    fingerprint = wa.workflow_fingerprint(
        store, connection, tenant_id=tenant_id, run_id=job["run_id"], step_id=job["step_id"],
        recording_id=str(payload.get("recording_id") or ""))
    now = _now()
    base = {"tenant_id": tenant_id, "job_id": job["job_id"], "run_id": job["run_id"],
            "step_id": job["step_id"], "device_id": device_id, "user_sub": owner,
            "workflow_id": ctx.get("workflow_id"), "workflow_fingerprint": fingerprint,
            "level": level, "summary": confirm.get("summary") or {},
            "summary_hash": expected_hash}
    audit_base = {"job_id": job["job_id"], "step_id": job["step_id"], "device_id": device_id,
                  "summary_hash": expected_hash}

    refusal = None
    if asked_hash != expected_hash or request.get("level") != level:
        refusal = jobs_module.DEGRADE_WRITE_CONFIRM_MISMATCH
    elif level > wa.CONFIRMABLE_LEVEL:
        # L4+ is never lifted by a confirmation (spec R-13 invariant): no reference
        # is signed for it, whatever the job carries — the host's own check is not
        # the only lock.
        refusal = REJECT_LEVEL_EXCEEDED
    if refusal is not None:
        confirmation_id = mint_confirmation_id()
        _insert_confirmation(
            store, connection, **base, confirmation_id=confirmation_id, mode=wa.MODE_MANUAL,
            status="refused", decided_by=_SYSTEM_ACTOR, decided_at=now,
            reason=refusal, expires_at=now, result_delivered_at=now)
        _audit(store, connection, actor=f"device:{device_id}", event_type="edge.write.refused",
               tenant_id=tenant_id, run_id=job["run_id"],
               payload={**audit_base, "confirmation_id": confirmation_id, "reason": refusal,
                        "asked_hash": asked_hash, "asked_level": request.get("level")})
        return _answer(DECISION_REJECTED, reason=refusal, decided_at=now,
                       confirmation_id=confirmation_id, decision_hash=asked_hash)

    # One decision per job (review Pass 2): serialise asks for this job, and never sign
    # a second reference for a job that was already approved — a redelivered job asking
    # again could otherwise submit the same form twice.
    store._exec(connection, "SELECT pg_advisory_xact_lock(hashtext(?))",  # noqa: SLF001
                (f"edge_write:{job['job_id']}",))
    if _conf_row(store, connection, "c.job_id = ? AND c.status IN ('confirmed', "
                 "'auto_approved') AND c.result_delivered_at IS NOT NULL",
                 (job["job_id"],)) is not None:
        _audit(store, connection, actor=f"device:{device_id}", event_type="edge.write.refused",
               tenant_id=tenant_id, run_id=job["run_id"],
               payload={**audit_base, "reason": "already_approved"})
        return _answer(DECISION_REJECTED, reason=jobs_module.DEGRADE_WRITE_REF_INVALID,
                       decided_at=now, decision_hash=asked_hash)
    waiting = _conf_row(
        store, connection,
        "c.job_id = ? AND (c.status = 'pending' OR (c.status IN ('confirmed', 'cancelled', "
        "'expired') AND c.result_delivered_at IS NULL))", (job["job_id"],))
    if waiting is not None:  # a re-sent request: the answer comes through approval-results
        return _answer(DECISION_PENDING, confirmation_id=waiting["confirmation_id"],
                       decision_hash=expected_hash)

    standing = _active_standing(
        store, connection, tenant_id=tenant_id, workflow_id=str(ctx.get("workflow_id") or ""),
        step_id=job["step_id"], user_sub=owner, device_id=device_id)
    if standing is not None and standing["workflow_fingerprint"] != fingerprint:
        _end_standing(store, connection, standing, status="invalidated",
                      ended_by=_SYSTEM_ACTOR, end_reason=END_WORKFLOW_CHANGED,
                      event_type="edge.write.standing_invalidated")
        standing = None
    if standing is not None and standing_enabled(store, tenant_id):
        confirmation_id = mint_confirmation_id()
        ref = wa.sign_ref(
            approval_id=confirmation_id, tenant_id=tenant_id, job_id=job["job_id"],
            run_id=job["run_id"], step_id=job["step_id"], device_id=device_id, level=level,
            summary_hash_hex=expected_hash, mode=wa.MODE_STANDING,
            standing_id=standing["standing_id"], now=now)
        _insert_confirmation(
            store, connection, **base, confirmation_id=confirmation_id,
            mode=wa.MODE_STANDING, standing_id=standing["standing_id"],
            status="auto_approved", decided_by=standing["created_by"], decided_at=now,
            approval_ref=ref, expires_at=_ts(ref["expires_at"]), result_delivered_at=now)
        store._exec(  # noqa: SLF001
            connection, "UPDATE edge_standing_approvals SET last_used_at = NOW() "
            "WHERE standing_id = ?", (standing["standing_id"],))
        _audit(store, connection, actor=f"device:{device_id}",
               event_type="edge.write.auto_approved", tenant_id=tenant_id,
               run_id=job["run_id"], payload={**audit_base, "confirmation_id": confirmation_id,
                                              "standing_id": standing["standing_id"]})
        return _answer(DECISION_APPROVED, ref=ref, decided_by=standing["created_by"],
                       decided_at=now, confirmation_id=confirmation_id,
                       decision_hash=expected_hash)

    asked_expiry = _ts(request.get("expires_at"))
    ceiling = now + timedelta(seconds=wa.CONFIRM_TIMEOUT_S)
    confirmation_id = mint_confirmation_id()
    inserted = _insert_confirmation(
        store, connection, **base, confirmation_id=confirmation_id, mode=wa.MODE_MANUAL,
        status="pending", expires_at=min(asked_expiry, ceiling) if asked_expiry else ceiling)
    if inserted is None:  # lost a race with the same request: one ask per job
        waiting = _conf_row(store, connection, "c.job_id = ? AND c.status = 'pending'",
                            (job["job_id"],))
        confirmation_id = (waiting or {}).get("confirmation_id") or confirmation_id
    else:
        _audit(store, connection, actor=f"device:{device_id}",
               event_type="edge.write.confirmation_requested", tenant_id=tenant_id,
               run_id=job["run_id"], payload={**audit_base, "confirmation_id": confirmation_id})
    return _answer(DECISION_PENDING, confirmation_id=confirmation_id,
                   decision_hash=expected_hash)


# ── the owner decides ────────────────────────────────────────────────────────

def decide(store: Any, connection: Any, *, tenant_id: str, principal_sub: str,
           confirmation_id: str, decision: str, standing: bool = False,
           reason: str | None = None) -> dict:
    """Xác nhận (``confirm``) or Huỷ (``cancel``) one pending ask. Only the machine's
    owner decides — this is their consent to a write on their own machine."""
    if decision not in ("confirm", "cancel"):
        raise WriteApprovalError(f"Quyết định không hợp lệ: {decision!r}.")
    if standing and decision != "confirm":
        raise WriteApprovalError("Chỉ có thể bật tự duyệt khi xác nhận gửi.")
    row = _conf_row(store, connection, "c.confirmation_id = ? AND c.tenant_id = ?",
                    (confirmation_id, tenant_id), lock=True)
    if row is None:
        raise WriteApprovalError("Không tìm thấy yêu cầu xác nhận.", reason="not_found")
    if row["user_sub"] != principal_sub:
        raise WriteApprovalError("Chỉ chủ máy được xác nhận lần gửi này.", reason="forbidden")
    now = _now()
    expires = _ts(row["expires_at"])
    if row["status"] != "pending" or (expires is not None and expires <= now):
        raise WriteApprovalError(
            "Yêu cầu này đã được quyết định hoặc đã hết hạn.", reason="conflict")
    if standing and not standing_enabled(store, tenant_id):
        raise WriteApprovalError(
            "Đơn vị đã tắt tự duyệt gửi biểu mẫu trên máy.", reason="conflict")
    note = (reason or "").strip()[:500] or None
    audit_base = {"confirmation_id": confirmation_id, "job_id": row["job_id"],
                  "step_id": row["step_id"], "device_id": row["device_id"]}
    if decision == "cancel":
        store._exec(  # noqa: SLF001
            connection,
            "UPDATE edge_write_confirmations SET status = 'cancelled', decided_by = ?, "
            "decided_at = ?, reason = ? WHERE confirmation_id = ?",
            (principal_sub, now, note, confirmation_id))
        _audit(store, connection, actor=f"user:{principal_sub}",
               event_type="edge.write.cancelled", tenant_id=tenant_id, run_id=row["run_id"],
               payload=audit_base)
    else:
        ref = wa.sign_ref(
            approval_id=confirmation_id, tenant_id=tenant_id, job_id=row["job_id"],
            run_id=row["run_id"], step_id=row["step_id"], device_id=row["device_id"],
            level=int(row["level"]), summary_hash_hex=row["summary_hash"],
            mode=wa.MODE_MANUAL, now=now)
        store._exec(  # noqa: SLF001
            connection,
            "UPDATE edge_write_confirmations SET status = 'confirmed', decided_by = ?, "
            "decided_at = ?, reason = ?, approval_ref = ? WHERE confirmation_id = ?",
            (principal_sub, now, note, store._json(ref), confirmation_id))
        _audit(store, connection, actor=f"user:{principal_sub}",
               event_type="edge.write.confirmed", tenant_id=tenant_id, run_id=row["run_id"],
               payload={**audit_base, "standing": bool(standing)})
        if standing:
            _create_standing(store, connection, row=row, principal_sub=principal_sub)
    # The Portal's row shape (device name joined), not the bare table row.
    rows = wa.list_confirmations(store, connection, tenant_id=tenant_id, user_sub=None,
                                 pending_only=False, confirmation_id=confirmation_id)
    return rows[0] if rows else {}


def _create_standing(store: Any, connection: Any, *, row: dict, principal_sub: str) -> str:
    previous = _active_standing(
        store, connection, tenant_id=row["tenant_id"], workflow_id=str(row["workflow_id"]),
        step_id=row["step_id"], user_sub=row["user_sub"], device_id=row["device_id"])
    if previous is not None:
        _end_standing(store, connection, previous, status="invalidated",
                      ended_by=principal_sub, end_reason=END_REPLACED,
                      event_type="edge.write.standing_invalidated")
    standing_id = mint_standing_id()
    store._exec(  # noqa: SLF001
        connection,
        "INSERT INTO edge_standing_approvals (standing_id, tenant_id, workflow_id, step_id, "
        "user_sub, device_id, workflow_fingerprint, status, created_from, created_by) "
        "VALUES (?,?,?,?,?,?,?, 'active', ?, ?)",
        (standing_id, row["tenant_id"], row["workflow_id"], row["step_id"], row["user_sub"],
         row["device_id"], row["workflow_fingerprint"], row["confirmation_id"], principal_sub))
    _audit(store, connection, actor=f"user:{principal_sub}",
           event_type="edge.write.standing_created", tenant_id=row["tenant_id"],
           run_id=row["run_id"],
           payload={"standing_id": standing_id, "confirmation_id": row["confirmation_id"],
                    "workflow_id": row["workflow_id"], "step_id": row["step_id"],
                    "device_id": row["device_id"]})
    return standing_id


# ── the answer goes back to the machine ──────────────────────────────────────

def expire_overdue(store: Any, connection: Any, *, device_id: str) -> int:
    """Move this machine's overdue ``pending`` asks to ``expired`` (audited)."""
    rows = store._fetchall(  # noqa: SLF001
        connection,
        "UPDATE edge_write_confirmations SET status = 'expired', decided_at = NOW(), "
        "reason = ? WHERE device_id = ? AND status = 'pending' AND expires_at <= NOW() "
        "RETURNING confirmation_id, tenant_id, run_id, job_id, step_id",
        (jobs_module.DEGRADE_WRITE_CONFIRM_TIMEOUT, device_id))
    for record in rows:
        row = dict(record)
        _audit(store, connection, actor=_SYSTEM_ACTOR, event_type="edge.write.expired",
               tenant_id=row["tenant_id"], run_id=row["run_id"],
               payload={"confirmation_id": row["confirmation_id"], "job_id": row["job_id"],
                        "step_id": row["step_id"], "device_id": device_id})
    return len(rows)


def _result_of(row: dict) -> dict:
    if row["status"] == "confirmed":
        decision, reason = DECISION_APPROVED, None
    elif row["status"] == "cancelled":
        decision, reason = DECISION_REJECTED, jobs_module.DEGRADE_WRITE_NOT_CONFIRMED
    else:
        decision, reason = DECISION_EXPIRED, jobs_module.DEGRADE_WRITE_CONFIRM_TIMEOUT
    ref = _json(row.get("approval_ref"), None) if decision == DECISION_APPROVED else None
    return {"job_id": row["job_id"],
            **_answer(decision, reason=reason, ref=ref,
                      decided_by=row.get("decided_by") if row["status"] != "expired" else None,
                      decided_at=row.get("decided_at"),
                      confirmation_id=row["confirmation_id"],
                      decision_hash=row["summary_hash"])}


def next_result(store: Any, connection: Any, *, device_id: str,
                lease_id: str | None = None) -> dict:
    """``{"result": null}`` or ``{"result": {...}, "seq": n}`` — ONE decided,
    undelivered answer for this machine, marked delivered under a fresh seq. No seq
    (machine no longer active) ⇒ nothing is marked, nothing is returned.

    ``lease_id`` (the gateway socket's lease): only the pod whose lease holds the
    asking job is handed — and consumes — its answer; a stale pod gets nothing and
    the row stays undelivered (review Pass 2: a lost decision is a needless
    ``write_confirm_timeout``)."""
    expire_overdue(store, connection, device_id=device_id)
    lease_sql, params = "", [device_id]
    if lease_id is not None:
        lease_sql = ("AND EXISTS (SELECT 1 FROM edge_jobs j WHERE j.job_id = c.job_id "
                     "AND j.lease_id = ?) ")
        params.append(lease_id)
    record = store._fetchone(  # noqa: SLF001
        connection,
        f"SELECT {_CONF_COLUMNS} FROM edge_write_confirmations c WHERE c.device_id = ? "
        "AND c.status IN ('confirmed', 'cancelled', 'expired') "
        f"AND c.result_delivered_at IS NULL {lease_sql}"
        "ORDER BY c.decided_at, c.created_at LIMIT 1 "
        "FOR UPDATE OF c SKIP LOCKED", tuple(params))
    if record is None:
        return {"result": None}
    row = dict(record)
    seq = channel_seq.allocate_seq(store, connection, device_id=device_id)
    if seq is None:
        return {"result": None}
    store._exec(  # noqa: SLF001
        connection, "UPDATE edge_write_confirmations SET result_delivered_at = NOW() "
        "WHERE confirmation_id = ?", (row["confirmation_id"],))
    return {"result": _result_of(row), "seq": seq}


# ── Portal reads + revoke ────────────────────────────────────────────────────

def revoke_standing(store: Any, connection: Any, *, tenant_id: str, standing_id: str,
                    actor_sub: str, owner_sub: str | None, reason: str) -> dict:
    """Soft-revoke. ``owner_sub`` set ⇒ only that person's own row (someone else's
    is a 404, as for machines); None ⇒ any row in the tenant (devices.manage)."""
    text = (reason or "").strip()
    if len(text) < MIN_REVOKE_REASON:
        raise WriteApprovalError(f"Lý do thu hồi cần ít nhất {MIN_REVOKE_REASON} ký tự.")
    record = store._fetchone(  # noqa: SLF001
        connection,
        f"SELECT {_STANDING_COLUMNS} FROM edge_standing_approvals s "
        "WHERE s.standing_id = ? AND s.tenant_id = ? FOR UPDATE", (standing_id, tenant_id))
    row = dict(record) if record is not None else None
    if row is None or (owner_sub is not None and row["user_sub"] != owner_sub):
        raise WriteApprovalError("Không tìm thấy duyệt thường trực.", reason="not_found")
    if row["status"] != "active":
        raise WriteApprovalError("Duyệt thường trực này không còn hiệu lực.",
                                 reason="conflict")
    _end_standing(store, connection, row, status="revoked", ended_by=actor_sub,
                  end_reason=text[:500], event_type="edge.write.standing_revoked")
    return _standing_rows(store, connection, ["s.standing_id = ?"], [standing_id])[0]


__all__ = [
    "DECISION_APPROVED",
    "DECISION_EXPIRED",
    "DECISION_PENDING",
    "DECISION_REJECTED",
    "FLAG_STANDING",
    "REJECT_DEVICE_NOT_ACTIVE",
    "REJECT_LEVEL_EXCEEDED",
    "REJECT_JOB_NOT_LIVE",
    "REJECT_UNSUPPORTED",
    "WriteApprovalError",
    "decide",
    "expire_overdue",
    "handle_request",
    "next_result",
    "revoke_standing",
    "standing_enabled",
]
