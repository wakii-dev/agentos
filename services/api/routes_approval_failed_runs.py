"""Failed auto runs + the scan-block release of a rejected approval (spec
``approvals-rejected-block-failed-runs`` R-2, R-4, R-5, D-3, D-4).

Harness component: **Observability** (a run the platform could not finish is visible and has a
lifecycle) behind **Governance** (who sees it, who may act — ``_approval_scope``, the ONE rule).
Included into ``routes_approvals.router``; paths carry NO ``/api`` prefix (the ingress strips it).

* ``GET  /approvals/failed-runs``                         open rows the caller may see
* ``GET  /approvals/failed-runs/{id}``                    one row (any status) + faults + history
                                                          + read_results + held_writes (#2352)
* ``POST /approvals/failed-runs/{id}/rerun``              "Chạy lại"  → 202
* ``POST /approvals/failed-runs/{id}/resolve``            "Đã xử lý tay" (note required) → 200
* ``POST /approvals/{approval_id}/scan-block/release``    "Cho quét lại" → 200

A row the caller may not see is 404 (never a hint it exists); one they see but may not act on is
403. Writes are ``open``-only: any other status is 409. The tenant is the hard boundary: a
non-admin never reaches another tenant's row.
"""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator

from ._approval_scope import can_act, failed_run_visible, member_domains, view_domains
from .auth import Principal, current_principal, tenant_of
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentos.api.routes_approval_failed_runs")

router = APIRouter(tags=["approvals"])

NOTE_MAX = 500
_SELECT = ("SELECT f.*, w.name AS workflow_name, p.closed_at AS last_rerun_at, "
           "p.closed_by AS last_rerun_by FROM auto_run_failures f "
           "LEFT JOIN workflows w ON w.id = f.workflow_id "
           "LEFT JOIN auto_run_failures p ON p.id = f.rerun_of_id "
           "AND p.tenant_id = f.tenant_id ")
#: The hidden rows of one failure's key shown under its detail (newest first).
_HISTORY_LIMIT = 50


def _get_store():
    from .routes_approvals import _get_store as _store

    return _store()


async def _get_temporal_client():
    from .app import _get_temporal_client as _gtc

    return await _gtc()


# ── shapes ───────────────────────────────────────────────────────────────────

def _ticket_url(item_key: str) -> str | None:
    from .config_integrations import get_ticket_browse_url

    template = get_ticket_browse_url()
    return (template.replace("{key}", quote(item_key, safe=""))
            if item_key and "{key}" in template else None)


def _public(row: dict[str, Any], *, can: bool) -> dict[str, Any]:
    """The row as the screen reads it. ``monitor_email`` and ``tenant_id`` never leave."""
    return {
        "id": row["id"], "item_key": row["item_key"], "ticket_url": _ticket_url(row["item_key"]),
        "workflow_id": row["workflow_id"], "workflow_name": row.get("workflow_name"),
        "run_id": row["run_id"], "summary_code": row["summary_code"],
        "summary_step": row["summary_step"], "summary_tool": row["summary_tool"],
        "hint_code": row["hint_code"], "hint_system": row["hint_system"],
        "hint_person": row["hint_person"], "can_act": can, "created_at": row["created_at"],
        "rerun_count": row["rerun_count"], "last_rerun_at": row["last_rerun_at"],
        "last_rerun_by": row["last_rerun_by"],
        # GitLab #2489: "system" (a tool / platform fault) or "needs_review" (the AI was not sure)
        "kind": row.get("kind") or "system"}


def _failure_rows(store, p: Principal, where: str, params: tuple) -> list[dict[str, Any]]:
    """Rows matching ``where`` in the caller's tenant (admin: every tenant), newest first."""
    clause, args = where, params
    if not p.is_admin:
        clause, args = f"{where} AND f.tenant_id = %s", (*params, tenant_of(p))
    sql = f"{_SELECT}WHERE {clause} ORDER BY f.created_at DESC, f.id DESC"
    with store._conn() as conn:
        rows = store._fetchall(conn, sql, args)
    return [dict(r) for r in rows or []]


def _load(store, p: Principal, failure_id: int) -> dict[str, Any]:
    """The row ``p`` may see, else 404 (unknown, other tenant and not-allowed look the same)."""
    rows = _failure_rows(store, p, "f.id = %s", (failure_id,))
    if not rows or not failed_run_visible(p, rows[0]):
        raise HTTPException(404, "failed run not found")
    return rows[0]


def _require_act(p: Principal, row: dict[str, Any]) -> None:
    if can_act(p, row):
        return
    raise workflow_problem(
        "PERMISSION_DENIED",
        detail="Anh chị không có quyền xử lý lượt chạy lỗi này.",
        detail_en="You are not allowed to act on this failed run.",
        resolution="Nhờ trưởng nhóm hoặc quản trị viên xử lý.",
        resolution_en="Ask a team lead or an administrator to handle it.",
        scope="approvals", phase="failed_run", resource_id=str(row["id"]),
        extensions={"reason": "failed_run_act_forbidden"})


def _not_open(row: dict[str, Any]):
    return workflow_problem(
        "RESOURCE_CONFLICT",
        detail="Lượt chạy lỗi này đã được xử lý hoặc đã có lượt mới thay thế.",
        detail_en="This failed run was already handled or replaced by a newer one.",
        resolution="Tải lại danh sách Chạy lỗi.", resolution_en="Reload the Failed runs list.",
        scope="approvals", phase="failed_run", resource_id=str(row["id"]),
        extensions={"reason": "failed_run_not_open", "status": row["status"]})


# ── reads ────────────────────────────────────────────────────────────────────

@router.get("/approvals/failed-runs")
async def list_failed_runs(p: Principal = Depends(current_principal)) -> list[dict]:
    domains, members = view_domains(p), member_domains(p)  # once for the batch
    return [_public(r, can=can_act(p, r, domains=domains))
            for r in _failure_rows(_get_store(), p, "f.status = 'open'", ())
            if failed_run_visible(p, r, domains=domains, members=members)]


@router.get("/approvals/failed-runs/{failure_id}")
async def failed_run_detail(failure_id: int, p: Principal = Depends(current_principal)) -> dict:
    """The row + what AMS needs to finish by hand (#2352): ``read_results`` (what the run read),
    ``faults``, ``held_writes`` (what it did NOT send) — ``run_held_writes.detail``."""
    from ..runtime.run_held_writes import detail as evidence

    store = _get_store()
    row = _load(store, p, failure_id)
    with store._conn() as conn:
        run = store._fetchone(conn, "SELECT error FROM runs WHERE run_id = %s", (row["run_id"],))
        history = store._fetchall(
            conn,
            "SELECT id, status, run_id, summary_code, created_at, closed_at, closed_by, "
            "close_note, rerun_run_id FROM auto_run_failures WHERE tenant_id = %s "
            "AND item_key = %s AND source_ref = %s AND status <> 'open' AND id <> %s "
            f"ORDER BY id DESC LIMIT {_HISTORY_LIMIT}",
            (row["tenant_id"], row["item_key"], row["source_ref"], row["id"]))
        extra = evidence(store, conn, tenant_id=row["tenant_id"], run_id=row["run_id"])
    # #2533 R-3: the run's own result tables (``result_steps``: for INC-03 one row per order),
    # under THIS row's visibility — a Monitor may see the row without owning the run.
    results = _results(store, row["run_id"])
    return {**_public(row, can=can_act(p, row) and row["status"] == "open"),
            "status": row["status"], "run_status": row["run_status"],
            "faults": row["faults"] or [], "run_error": (run or {}).get("error"),
            "history": [dict(h) for h in history or []], **extra,
            **({"results": results} if results is not None else {})}


def _results(store, run_id: str) -> list[dict] | None:
    """``run_result_tables.load_results`` (the canonical reader of ``GET /runs/{id}/summary``);
    ``None`` when the definition declares no ``result_steps`` or the run row is gone."""
    from services.runtime import run_result_tables

    run = store.get_run(run_id)
    return run_result_tables.load_results(run_id, run=run, store=store) if run else None


# ── the two buttons ──────────────────────────────────────────────────────────

class ResolveBody(BaseModel):
    note: str

    @field_validator("note")
    @classmethod
    def _note(cls, value: str) -> str:
        text = value.strip()
        if not 1 <= len(text) <= NOTE_MAX:
            raise ValueError(f"note must be 1–{NOTE_MAX} characters")
        return text


@router.post("/approvals/failed-runs/{failure_id}/rerun", status_code=202)
@canonical_errors("PERMISSION_DENIED", "RESOURCE_CONFLICT", "DEPENDENCY_UNAVAILABLE")
async def rerun_failed_run(failure_id: int, p: Principal = Depends(current_principal)) -> dict:
    from ..runtime.triggers.failed_run_rerun import (FailureNotOpen, RerunDispatchFailed,
                                                     TicketScanBlocked, rerun)
    from ..runtime.triggers.targets import SpawnRefused

    store = _get_store()
    row = _load(store, p, failure_id)
    _require_act(p, row)
    if row["status"] != "open":
        raise _not_open(row)
    client = await _get_temporal_client()
    if client is None:  # no in-process fallback: a rerun needs the durable engine
        raise _engine_unavailable(row)
    try:
        outcome = await rerun(store, client, row, requested_by=p.username)
    except TicketScanBlocked as exc:  # P2-2: a person's rejection is not bypassed by a rerun
        raise workflow_problem(
            "RESOURCE_CONFLICT",
            detail="Ticket này đang dừng quét vì một phiếu duyệt của nó đã bị từ chối.",
            detail_en="This ticket is paused because one of its approval requests was rejected.",
            resolution="Mở «Cho quét lại» ở phiếu bị từ chối trước rồi chạy lại.",
            resolution_en="Allow scanning again on the rejected approval first, then re-run.",
            scope="approvals", phase="failed_run", resource_id=str(row["id"]),
            extensions={"reason": "ticket_scan_blocked"}) from exc
    except SpawnRefused as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT", detail=f"Chưa chạy lại được: {exc}",
            detail_en=f"Cannot re-run yet: {exc}",
            resolution="Xử lý nguyên nhân được nêu rồi chạy lại.",
            resolution_en="Fix the cause named, then re-run.",
            scope="approvals", phase="failed_run", resource_id=str(row["id"]),
            extensions={"reason": "rerun_refused", "refusal": exc.code}) from exc
    except FailureNotOpen as exc:
        raise _not_open(row) from exc
    except RerunDispatchFailed as exc:
        raise _engine_unavailable(row) from exc
    return {"id": row["id"], "status": "rerun_requested", "rerun_run_id": outcome.run_id}


def _engine_unavailable(row: dict[str, Any]):
    return workflow_problem(
        "DEPENDENCY_UNAVAILABLE",
        detail="Chưa chạy lại được vì dịch vụ chạy quy trình chưa phản hồi.",
        detail_en="Cannot re-run because the workflow engine did not respond.",
        resolution="Thử lại sau ít phút.", resolution_en="Try again in a few minutes.",
        scope="approvals", phase="failed_run", resource_id=str(row["id"]))


@router.post("/approvals/failed-runs/{failure_id}/resolve")
@canonical_errors("PERMISSION_DENIED", "RESOURCE_CONFLICT")
async def resolve_failed_run(failure_id: int, body: ResolveBody,
                             p: Principal = Depends(current_principal)) -> dict:
    from ..runtime.triggers.failed_run_rerun import FailureNotOpen, resolve_manual

    store = _get_store()
    row = _load(store, p, failure_id)
    _require_act(p, row)
    if row["status"] != "open":
        raise _not_open(row)
    try:
        done = resolve_manual(store, row, closed_by=p.username, note=body.note)
    except FailureNotOpen as exc:
        raise _not_open(row) from exc
    return {"id": row["id"], "status": "resolved_manual", "closed_by": done["closed_by"],
            "closed_at": done["closed_at"]}


# ── "Cho quét lại" ───────────────────────────────────────────────────────────

class ReleaseBody(BaseModel):
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, value: str | None) -> str | None:
        text = (value or "").strip()
        if len(text) > NOTE_MAX:
            raise ValueError(f"note must be at most {NOTE_MAX} characters")
        return text or None


def _in_tenant(store, p: Principal, appr: dict[str, Any]) -> bool:
    """Is ``appr`` in the caller's tenant? The SAME filter ``GET /approvals`` uses
    (``Store.list_approvals(tenant_id=…)``: own tenant + legacy untenanted rows; admin: all),
    as ONE direct read of this approval (review P3-3: never the run's whole approval list)."""
    if p.is_admin:
        return True
    with store._conn() as conn:
        return store._fetchone(
            conn, "SELECT 1 AS mine FROM approvals WHERE approval_id = %s "
                  "AND (tenant_id = %s OR tenant_id IS NULL OR tenant_id = '')",
            (appr["approval_id"], tenant_of(p))) is not None


@router.post("/approvals/{approval_id}/scan-block/release")
@canonical_errors("PERMISSION_DENIED", "RESOURCE_CONFLICT")
async def release_scan_block(approval_id: str, body: ReleaseBody | None = None,
                             p: Principal = Depends(current_principal)) -> dict:
    from ._approval_scan_block import block_of_approval, release_block
    from ._approval_scope import can_release, domains_of_runs, scope_decided

    store = _get_store()
    appr = store.get_approval(approval_id)
    if not appr or not _in_tenant(store, p, appr):  # other tenant looks like "not there"
        raise HTTPException(404, "approval not found")
    if not scope_decided(store, p, [appr]):  # D-4: the caller must be able to see it
        raise HTTPException(404, "approval not found")
    if appr.get("status") != "rejected":
        raise workflow_problem(
            "RESOURCE_CONFLICT", detail="Chỉ phiếu đã bị từ chối mới có chặn quét ticket.",
            detail_en="Only a rejected approval has a ticket scan block.",
            scope="approvals", phase="scan_block", resource_id=approval_id,
            extensions={"reason": "approval_not_rejected", "status": appr.get("status")})
    ticket = block_of_approval(store, appr)
    if ticket is None:
        raise HTTPException(404, "scan block not found")
    domain = domains_of_runs(store, [appr["run_id"]]).get(str(appr["run_id"]), "")
    if not can_release(p, appr, domain):
        raise workflow_problem(
            "PERMISSION_DENIED", detail="Anh chị không có quyền cho quét lại ticket này.",
            detail_en="You are not allowed to let this ticket be scanned again.",
            resolution="Nhờ trưởng nhóm, quản trị viên hoặc người đã từ chối phiếu xử lý.",
            resolution_en="Ask a team lead, an administrator or the person who rejected it.",
            scope="approvals", phase="scan_block", resource_id=approval_id,
            extensions={"reason": "scan_block_release_forbidden"})
    result = release_block(store, ticket, released_by=p.username, note=body.note if body else None)
    if result.row is None:  # the block vanished between the two reads (cannot be released)
        raise HTTPException(404, "scan block not found")
    return {"status": "released", "released_by": result.row["released_by"],
            "released_at": result.row["released_at"]}


__all__ = ["router"]
