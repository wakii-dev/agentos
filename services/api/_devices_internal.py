"""``/internal/edge/*`` — the Edge Gateway's door into the core.

The gateway (Rust, `services/edge-gateway`) holds **no database connection**.
Every piece of state it needs — is this machine still active, what is its public
key, what work is queued for it, which frame seq comes next, here is what the
machine reported — comes through these calls. That is deliberate: `services/runtime/devices` is the
one owner of the `edge_*` tables (rules §13: no second path to the same data),
and a second writer in another language is exactly how two vocabularies of
"revoked" appear.

Gated by `verify_edge_token`: the gateway's OWN shared secret
(`AGENTOS_EDGE_INTERNAL_TOKEN`, the variable the gateway reads in
`services/edge-gateway/src/config.rs`). TD-0521: these routes used to accept the
browser worker's `BROWSER_WORKER_INTERNAL_TOKEN`, so a leak of the browser-worker
secret opened the device channel's core API too. The browser-worker token is now
refused here, and an unset edge token fails closed (401).

These routes are **not** reachable from outside: the ingress exposes `/api/...`
and the gateway talks to the Service directly, in-cluster. They are nevertheless
written as if they were reachable — tokens checked, ids validated, scope derived
from the stored row — because "it is internal" is not an access control.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..runtime import devices
from ..runtime.devices import (
    channel_seq as seq_module,
    denylist as denylist_module,
    jobs as jobs_module,
    policy_pack as policy_module,
    policy_renewal,
    registry as registry_module,
    runless_results,
    write_approvals_store as write_store,
)
from ._devices_shapes import audit
from .auth import verify_edge_token

logger = logging.getLogger("agentos.api.devices_internal")

router = APIRouter(tags=["internal"])


def _store() -> Any:
    from .app import get_store
    return get_store()


def standing_creator_permitted(standing: dict) -> bool:
    """Does a standing approval's creator still hold ``devices.link`` (TD-0676)?

    Asked of the ONE evaluator (``authz_evaluator.authorize``) with the roles stored
    when the standing approval was given (``created_by_roles``) — so a matrix change
    that takes ``devices.link`` from those roles ends it. Fail-closed: NULL roles or
    any error ⇒ False (``write_approvals_store`` then asks a person)."""
    from ._device_permissions import DEVICES_LINK
    from .auth import Principal
    from .authz_evaluator import authorize

    roles = standing.get("created_by_roles")
    if not isinstance(roles, list) or not roles:
        return False
    try:
        creator = Principal(username=str(standing.get("created_by") or ""), email="", name="",
                            roles=[str(r) for r in roles], groups=[],
                            tenant_id=str(standing.get("tenant_id") or "") or None)
        return authorize(creator, DEVICES_LINK).allow is True
    except Exception:  # noqa: BLE001 — fail-closed: an unanswerable check asks a person
        logger.warning("standing approval %s: devices.link check failed",
                       standing.get("standing_id"), exc_info=True)
        return False


class LeaseBody(BaseModel):
    """Which connection is asking. `lease_id` identifies the socket, `lease_pod`
    the gateway replica — both recorded so a job can be traced to the pod that
    delivered it (ADR-0066 §4)."""

    model_config = ConfigDict(extra="forbid")

    lease_id: str = Field(min_length=1, max_length=128)
    lease_pod: str = Field(default="", max_length=128)


class ResumeBody(LeaseBody):
    """A re-authenticated socket asking for what it should have had: the new
    lease plus the host's own resume points from its `auth` frame (logged)."""

    last_seq_in: int = Field(default=0, ge=0)
    last_seq_out: int = Field(default=0, ge=0)

    @field_validator("last_seq_in", "last_seq_out", mode="before")
    @classmethod
    def _absent_is_zero(cls, value: Any) -> Any:
        # `EdgeFrameAuth.last_seq_*` are OPTIONAL in contracts/schemas/edge-frame.schema.json
        # and the gateway forwards them verbatim as `Option<u64>` (core.rs::ResumeRequest),
        # so a host that has not received/sent anything yet arrives as `null`. "Nothing
        # reported" is high-water mark 0; refusing it 422'd every such channel
        # (`core_unavailable`, device1 lane 2026-10-20).
        return 0 if value is None else value


class AckBody(BaseModel):
    """The host's `ack{seq}` for a server→device frame, forwarded verbatim."""

    model_config = ConfigDict(extra="forbid")

    seq: int = Field(ge=0)


class ReportBody(BaseModel):
    """What the machine said, forwarded verbatim from an `EdgeFrameJob`.

    `device_id` is checked against the job's current lease, so a reconnecting
    host cannot report on work that has since moved to another machine.
    """

    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=64)
    status: str = Field(pattern="^(running|succeeded|failed|degraded)$")
    seq: int | None = Field(default=None, ge=0)
    result_ref: dict | None = None
    error: str | None = Field(default=None, max_length=2048)
    degrade_reason: str | None = Field(default=None, max_length=64)
    policy_version: int | None = Field(default=None, ge=1)
    decision_hash: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


class ApprovalRequestBody(BaseModel):
    """An `approval_request` frame (`edge-frame.schema.json#/$defs/EdgeFrameApprovalRequest`)
    minus its envelope (`v`/`t`/`seq`), forwarded verbatim by the gateway (R-13)."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(pattern="^ej_[0-9a-f]{8,32}$")
    kind: str = Field(min_length=1, max_length=32)
    level: int = Field(ge=0, le=5)
    effect: str = Field(pattern="^(read|write|delete|send_external)$")
    summary: str = Field(min_length=1, max_length=1024)
    paths: list[str] | None = None
    origin: str | None = Field(default=None, max_length=2048)
    app_id: str | None = Field(default=None, max_length=256)
    decision_hash: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    expires_at: str | None = Field(default=None, max_length=64)


@router.get("/internal/edge/devices/{device_id}")
async def device_auth_material(
    device_id: str, _caller: dict = Depends(verify_edge_token),
) -> dict:
    """The gateway's authentication read: who this machine is, plus its policy.

    Four things the gateway cannot decide for itself:

    * ``user_sub`` — the gateway compares it with the ``sub`` of the credential
      presented on the socket. That comparison is the socket-level half of BYOT:
      a person cannot open a channel for a machine that is not theirs.
    * ``credential_kid`` — the ``jti`` of the credential **currently** in force.
      A credential whose ``jti`` differs is refused, so re-enrolling a machine
      invalidates the previous credential immediately rather than at its expiry.
    * ``pubkey_ed25519`` — verifies the Ed25519 signature over the challenge.
    * ``policy_pack`` — the signed rule set the ``hello`` frame carries. The
      machine fails closed without it, so a gateway that could not read it must
      send ``null`` and let the host deny, never a pack of its own invention.

    One call rather than four: every extra round trip is latency on every
    reconnect of every machine, and these four values are read from the same row
    at the same moment, so splitting them would also let them disagree.
    """
    store = _store()
    try:
        with store._conn() as connection:
            material = registry_module.device_auth_material(
                store, connection, device_id=device_id)
            denied = denylist_module.is_denied(
                store, connection,
                credential_kid=material.get("credential_kid") or "")
            pack = None
            if not denied:
                # Only an active machine whose credential is not denylisted may
                # cause a re-signing (R-4); any other row reads the pack as before.
                read = policy_renewal.fresh_pack if material.get("status") == "active" \
                    else policy_module.active_pack
                pack = read(store, connection, tenant_id=material.get("tenant_id") or "",
                            device_id=device_id, user_sub=material.get("user_sub"))
            marks = seq_module.seq_marks(store, connection, device_id=device_id)
    except devices.DeviceRegistryError as exc:
        # Not an HTTP 404 with a body the caller could probe: the gateway only
        # ever needs "usable or not".
        logger.info("edge device auth lookup miss device=%s: %s", device_id, exc)
        return {"device_id": device_id, "status": "unknown"}
    if denied:
        # The row says active but the credential it names is denylisted: treat
        # the machine as unusable rather than letting a denied credential ride
        # on a stale row (ADR-0066 §5, defence in depth).
        logger.warning("edge device %s presents a denylisted credential",
                       device_id)
        return {"device_id": device_id, "status": "revoked"}
    return {**material, **marks, "policy_pack": pack}


@router.post("/internal/edge/devices/{device_id}/presence")
async def device_presence(
    device_id: str, _caller: dict = Depends(verify_edge_token),
) -> dict:
    """Heartbeat. `{"active": false}` is the gateway's signal to close the socket.

    Revocation reaches the machine through this reply rather than through a
    separate notification: the gateway heartbeats on a short timer, so a revoked
    machine is disconnected within one beat — the ≤ 5 s of O-1 — with no pub/sub
    to get wrong. `touch_presence` only updates rows that are still `active`, so
    a revoked machine cannot keep itself looking alive by heartbeating.
    """
    store = _store()
    policy_version = None
    with store._conn() as connection:
        active = devices.touch_presence(store, connection, device_id=device_id)
        if active:
            # The version in force NOW, so the gateway can push a fresh
            # `policy_pack` frame the beat after it changes (A3/B-1) instead of
            # waiting for the socket to drop. A pack close to expiry is re-signed
            # here, so a connected machine never sees it expire (R-1) — unless its
            # credential is denylisted, which must never earn a new pack (R-4).
            material = registry_module.device_auth_material(
                store, connection, device_id=device_id)
            read = policy_module.active_pack if denylist_module.is_denied(
                store, connection, credential_kid=material.get("credential_kid") or "",
            ) else policy_renewal.fresh_pack
            pack = read(
                store, connection, tenant_id=material.get("tenant_id") or "",
                device_id=device_id, user_sub=material.get("user_sub"))
            policy_version = (pack or {}).get("policy_version")
    return {"device_id": device_id, "active": bool(active),
            "policy_version": policy_version}


@router.post("/internal/edge/devices/{device_id}/lease")
async def lease_job(
    device_id: str, body: LeaseBody,
    _caller: dict = Depends(verify_edge_token),
) -> dict:
    """The outbox read: the next job for this machine, or `{"job": null}`.

    Scope comes from the stored device row — tenant, owner and granted
    capabilities — never from the request, so this endpoint cannot be asked for
    another person's work.
    """
    store = _store()
    try:
        with store._conn() as connection:
            # `job` is projected onto the published `EdgeJob` shape (the gateway
            # forwards it into an `EdgeFrameJob` verbatim); `seq` is the per-
            # machine number it must travel under, stored as `dispatch_seq`.
            return seq_module.lease(
                store, connection, device_id=device_id, lease_id=body.lease_id,
                lease_pod=body.lease_pod)
    except jobs_module.DeviceJobError as exc:
        logger.info("edge lease refused device=%s: %s", device_id, exc)
        return {"job": None, "seq": None, "error": getattr(exc, "reason", "invalid")}


@router.post("/internal/edge/devices/{device_id}/resume")
async def resume_jobs(
    device_id: str, body: ResumeBody,
    _caller: dict = Depends(verify_edge_token),
) -> dict:
    """After auth on a (re)connected socket: the leased, unacknowledged jobs to
    re-send under their original seq, and `resume_from` for `hello` (D-6/M7)."""
    store = _store()
    try:
        with store._conn() as connection:
            return seq_module.resume(
                store, connection, device_id=device_id, lease_id=body.lease_id,
                lease_pod=body.lease_pod, last_seq_in=body.last_seq_in,
                last_seq_out=body.last_seq_out)
    except jobs_module.DeviceJobError as exc:
        logger.info("edge resume refused device=%s: %s", device_id, exc)
        return {"jobs": [], "resume_from": None,
                "error": getattr(exc, "reason", "invalid")}


@router.post("/internal/edge/devices/{device_id}/ack")
async def ack_frame(
    device_id: str, body: AckBody,
    _caller: dict = Depends(verify_edge_token),
) -> dict:
    """The host durably took the frame sent under `seq`. Idempotent."""
    store = _store()
    try:
        with store._conn() as connection:
            acked = seq_module.ack(store, connection, device_id=device_id,
                                   seq=body.seq)
    except jobs_module.DeviceJobError as exc:
        logger.info("edge ack refused device=%s: %s", device_id, exc)
        return {"device_id": device_id, "acked": False, "seq": body.seq,
                "error": getattr(exc, "reason", "invalid")}
    return {"device_id": device_id, "acked": acked, "seq": body.seq}


@router.post("/internal/edge/devices/{device_id}/seq")
async def issue_seq(
    device_id: str, _caller: dict = Depends(verify_edge_token),
) -> dict:
    """One server→device seq for a frame that is not a job (`policy_pack`,
    `approval_result`). `null` when the machine is not active."""
    store = _store()
    try:
        with store._conn() as connection:
            return {"seq": seq_module.allocate_seq(
                store, connection, device_id=device_id)}
    except jobs_module.DeviceJobError as exc:
        logger.info("edge seq refused device=%s: %s", device_id, exc)
        return {"seq": None, "error": getattr(exc, "reason", "invalid")}


@router.post("/internal/edge/devices/{device_id}/approvals")
async def approval_request(
    device_id: str, body: ApprovalRequestBody,
    _caller: dict = Depends(verify_edge_token),
) -> dict:
    """The machine asks before a form submit (spec mcp-enablement R-13).

    `{decision: approved|rejected|pending, approval_ref, reason, decided_by,
    decided_at, confirmation_id, decision_hash}`. `approved` carries the signed
    reference (a standing approval answered); `pending` means a person is being
    asked — the answer comes later through `approval-results`. Any request that is
    not a form submit of THIS machine stays `rejected`
    (`approval_mirroring_unsupported`), as before R-13.
    """
    store = _store()
    with store._conn() as connection:
        return write_store.handle_request(
            store, connection, device_id=device_id, request=body.model_dump(),
            creator_permitted=standing_creator_permitted)


@router.post("/internal/edge/devices/{device_id}/approval-results")
async def approval_results(
    device_id: str, body: LeaseBody,
    _caller: dict = Depends(verify_edge_token),
) -> dict:
    """ONE decided, undelivered answer for this machine, or `{"result": null}`.

    `{"result": {job_id, decision, approval_ref, reason, decided_by, decided_at,
    decision_hash, confirmation_id}, "seq": n}` — `seq` from the same per-machine
    issuer as `/seq`; the gateway sends it as an `approval_result` frame on its
    outbox beat (`confirmation_id` is ours, not a frame field)."""
    store = _store()
    with store._conn() as connection:
        out = write_store.next_result(store, connection, device_id=device_id,
                                      lease_id=body.lease_id)
    if out.get("result") is not None:
        logger.info("edge approval result device=%s job=%s decision=%s lease=%s pod=%s",
                    device_id, out["result"]["job_id"], out["result"]["decision"],
                    body.lease_id, body.lease_pod)
    return out


def _apply_report(store: Any, job_id: str, body: ReportBody) -> tuple[dict, dict]:
    """One transaction: the report, its audit row, and the run-less evidence settle."""
    with store._conn() as connection:
        job = jobs_module.report(
            store, connection, job_id=job_id, device_id=body.device_id,
            status=body.status, seq=body.seq, result_ref=body.result_ref,
            error=body.error, degrade_reason=body.degrade_reason,
            policy_version=body.policy_version,
            decision_hash=body.decision_hash)
        # The ONE audit writer for this surface (`_devices_shapes.audit`), in the
        # caller's transaction: a row that committed separately from the report it
        # describes would be a record of something that may have rolled back.
        audit(store, connection, actor=f"device:{body.device_id}",
              event_type=f"edge.job.{body.status}",
              tenant_id=job["tenant_id"], run_id=job["run_id"],
              payload={"job_id": job_id, "step_id": job["step_id"],
                       "kind": job["kind"],
                       "degrade_reason": body.degrade_reason,
                       "policy_version": body.policy_version,
                       "decision_hash": body.decision_hash})
        # A run-less job (test replay, login check) settles its evidence row in THIS
        # transaction; its notices go out after commit (the caller).
        return job, runless_results.settle(store, connection, job)


@router.post("/internal/edge/jobs/{job_id}/report")
async def report_job(
    job_id: str, body: ReportBody,
    _caller: dict = Depends(verify_edge_token),
) -> dict:
    """Record progress or the terminal outcome of one job.

    No workflow signal is sent from here: the `edge_dispatch` activity is the
    waiter and reads this row on its next poll (seconds). That keeps the
    durable-execution body (`workflow.py`) untouched — one less place where a
    machine step could diverge from every other step — at the cost of a short
    polling delay, which is invisible next to the human actions this step waits
    on. The SSE event below is what makes the portal update immediately.
    """
    store = _store()
    try:
        # The report + its run-less settle (a test replay reads the host's report and
        # parses the downloaded table) run in a worker thread: blocking DB / object-store
        # work must not stall the API event loop while the row locks are held (DEV-7).
        job, followups = await asyncio.to_thread(_apply_report, store, job_id, body)
    except jobs_module.DuplicateReport:
        # M5: already applied. Not an error — the gateway still acks the host.
        return {"accepted": False, "duplicate": True}
    except jobs_module.DeviceJobError as exc:
        logger.warning("edge job report refused job=%s: %s", job_id, exc)
        return {"accepted": False, "error": getattr(exc, "reason", "invalid")}

    await runless_results.follow_up(store, followups)
    publish_job_event(job)
    return {"accepted": True, "job": jobs_module.to_wire(job)}


def publish_job_event(job: dict) -> None:
    """Tell the portal, best-effort. A failed publish must not fail the report —
    the durable state is already committed and the activity's poll is the path
    that actually matters."""
    try:
        from .sse_bus import sse_bus, topic_run_events

        run_id = job.get("run_id")
        if not run_id:
            return
        sse_bus.publish_sync(
            topic_run_events(run_id), "edge.job.updated",
            {"job_id": job["job_id"], "step_id": job.get("step_id"),
             "status": job.get("status"),
             "degrade_reason": job.get("degrade_reason"),
             "device_id": job.get("device_id")},
            run_id=run_id)
    except Exception as exc:  # noqa: BLE001 - notification only
        logger.warning("sse publish edge.job.updated failed: %s", exc)


__all__ = ["router"]
