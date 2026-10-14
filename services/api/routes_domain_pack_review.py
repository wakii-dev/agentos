"""Domain-pack review queue API (honest-gaps closeout R-D1).

Closes the orphan path: the ``agentops-pack submit-for-review`` CLI now POSTs a
validated pack manifest here, where it is persisted (Postgres, tenant-scoped) and
worked through by a reviewer. Backed by ``runtime/domain_pack_review_store`` (dual
Postgres / in-memory, mirroring ``agent_type_proposals``).

Endpoints:
  - ``POST /domain-packs/review``               — submit a pack for review        [R-D1]
  - ``GET  /admin/domain-packs/queue``          — list pending (reviewer only)    [R-D1]
  - ``POST /admin/domain-packs/{id}/approve``   — approve (reviewer only)         [R-D1]
  - ``POST /admin/domain-packs/{id}/reject``    — reject + reason (reviewer only) [R-D1]

Auth / tenant: submit is open to any authenticated principal but the tenant is
taken from the verified identity (``tenant_of``), never the request body — there
is no anonymous submit. Queue / approve / reject are gated to the reviewer roles
(``finance.approver`` / ``platform.admin``, same as ``/agent-type-proposals``) and
are likewise tenant-scoped: a reviewer never sees or acts on another tenant's row
(404 — do not leak existence across tenants).

The in-memory ``DomainPackReviewQueue`` below is retained as a lightweight
dev/test backend for the queue-logic unit tests; the HTTP surface uses the
persistent store.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission, tenant_of
from ..runtime import domain_pack_review_store as review_store

# config-sot P4 (§3D): the reviewer role tuple moved into the DB-overridable RBAC
# matrix as ``domain_pack.review`` (default = finance.approver + platform.admin,
# the same set ``/agent-type-proposals`` gates approve/reject on). Submit below
# stays on ``current_principal`` (any authed caller in their own tenant). Code
# default lives in ``permissions.PERMISSIONS``.

router = APIRouter(tags=["domain-pack-review"])


# ── Request bodies ───────────────────────────────────────────────────────────

class SubmitReviewBody(BaseModel):
    pack_name: str
    pack_manifest: dict


class RejectBody(BaseModel):
    reason: str


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/domain-packs/review", status_code=201)
async def submit_domain_pack(
    body: SubmitReviewBody, p: Principal = Depends(current_principal),
) -> dict:
    """Submit a domain pack for review. Stamps the submitter + tenant from the
    verified identity (the client cannot spoof either)."""
    pack_name = (body.pack_name or "").strip()
    if not pack_name:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"pack_name": "required"}})
    if not isinstance(body.pack_manifest, dict) or not body.pack_manifest:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"pack_manifest": "required"}})
    row = review_store.submit_review(
        pack_name, body.pack_manifest,
        submitted_by=p.username, tenant_id=tenant_of(p),
    )
    return {"id": row["id"], "status": row["status"], "pack_name": row["pack_name"]}


@router.get("/admin/domain-packs/queue")
async def list_domain_pack_queue(
    p: Principal = Depends(require_permission("domain_pack.review")),
) -> dict:
    """List pending review items for the reviewer's tenant."""
    items = review_store.list_pending(tenant_of(p))
    return {"queue": items, "count": len(items)}


@router.post("/admin/domain-packs/{review_id}/approve")
async def approve_domain_pack(
    review_id: str, p: Principal = Depends(require_permission("domain_pack.review")),
) -> dict:
    """Approve a pending review item (within the reviewer's tenant)."""
    try:
        return review_store.approve_review(review_id, tenant_of(p), reviewed_by=p.username)
    except KeyError:
        raise HTTPException(404, {"error": "REVIEW_NOT_FOUND"})
    except ValueError as exc:
        raise HTTPException(409, {"error": "REVIEW_NOT_PENDING", "message": str(exc)})


@router.post("/admin/domain-packs/{review_id}/reject")
async def reject_domain_pack(
    review_id: str, body: RejectBody,
    p: Principal = Depends(require_permission("domain_pack.review")),
) -> dict:
    """Reject a pending review item with a reason (within the reviewer's tenant)."""
    reason = (body.reason or "").strip()
    if not reason:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"reason": "required"}})
    try:
        return review_store.reject_review(
            review_id, tenant_of(p), reviewed_by=p.username, reason=reason,
        )
    except KeyError:
        raise HTTPException(404, {"error": "REVIEW_NOT_FOUND"})
    except ValueError as exc:
        raise HTTPException(409, {"error": "REVIEW_NOT_PENDING", "message": str(exc)})


# ── In-memory queue (dev/test backend; queue-logic unit tests) ───────────────

@dataclass
class ReviewItem:
    id: str
    pack_name: str
    submitted_by: str
    submitted_at: float
    status: str = "pending"  # pending | approved | rejected
    reviewed_by: str = ""
    reviewed_at: float = 0.0
    reason: str = ""


class DomainPackReviewQueue:
    """In-memory review queue (dev/test backend). The HTTP surface uses the
    persistent ``domain_pack_review_store`` instead — this remains for the
    lightweight queue-logic unit tests."""

    def __init__(self) -> None:
        self._items: dict[str, ReviewItem] = {}
        self._audit: list[dict[str, Any]] = []

    def submit(self, pack_name: str, submitted_by: str) -> ReviewItem:
        item = ReviewItem(
            id=str(uuid.uuid4())[:8],
            pack_name=pack_name,
            submitted_by=submitted_by,
            submitted_at=time.time(),
        )
        self._items[item.id] = item
        self._log("submit", item.id, submitted_by)
        return item

    def get_queue(self) -> list[ReviewItem]:
        return [i for i in self._items.values() if i.status == "pending"]

    def approve(self, item_id: str, reviewer: str) -> ReviewItem:
        item = self._items[item_id]
        item.status = "approved"
        item.reviewed_by = reviewer
        item.reviewed_at = time.time()
        self._log("approve", item_id, reviewer)
        return item

    def reject(self, item_id: str, reviewer: str, reason: str = "") -> ReviewItem:
        item = self._items[item_id]
        item.status = "rejected"
        item.reviewed_by = reviewer
        item.reviewed_at = time.time()
        item.reason = reason
        self._log("reject", item_id, reviewer, reason)
        return item

    def _log(self, action: str, item_id: str, actor: str, reason: str = "") -> None:
        self._audit.append({
            "action": action, "item_id": item_id,
            "actor": actor, "reason": reason, "timestamp": time.time(),
        })

    @property
    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit)
