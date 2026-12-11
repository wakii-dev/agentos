"""``/issues`` — report a wrong result, triage it, deep-link the fix (T-29).

Follows ``contracts/openapi/agentos-core.yaml`` exactly for the four operations it
carries (``list_issues`` · ``create_issue`` · ``get_issue`` · ``update_issue``):
the request bodies are ``IssueCreate`` / ``IssuePatch``, the responses are
``Issue`` / ``IssuePage``, and all of those declare ``additionalProperties:
false`` — so no extra key is smuggled into a payload here.

Two operations are NOT in the document yet and are recorded as INTEGRATION
REQUEST **IR-L4** in the handoff instead of being guessed into it:
``GET /issues/{issue_id}/open-in-wizard`` (R-23 deep link) and
``GET /issues/regressions`` (R-23 golden set).

Mounting: this is a NEW router, so ``app.py`` needs one ``include_router`` line —
IR-L2. Until it lands the surface is exercised on a local app in
``services/tests/test_issues_api.py`` (the same shape the sibling ``/skills``
slice used), which keeps the wave's file boundary intact.

Rules live in ``services/runtime/issues/``; these handlers resolve the caller,
map typed errors to the HTTP contract, and close the loop with the two people
involved (owner task in, reporter notification out).
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from services.runtime.issues import (
    IssueConflict, IssueNotFound, IssueValidationError, golden, notify,
    store as issues_store,
)
from services.runtime.issues.wizard import open_in_wizard

from ._lifecycle_permissions import require_lifecycle_permission
from .auth import Principal, tenant_of

logger = logging.getLogger("agentos.api.routes_issues")

router = APIRouter(prefix="/issues", tags=["issues"])


def _get_store():
    """The ONE process store the app owns (same accessor the carried routers use)."""
    from .app import get_store
    return get_store()


def _actor(p: Principal) -> tuple[str, str, bool]:
    """``(tenant_id, actor_sub, is_admin)`` — ``tenant_of`` is fail-closed."""
    return tenant_of(p), p.username, bool(p.is_admin)


@contextmanager
def _errors() -> Iterator[None]:
    """Map the typed issue failures onto the contract's statuses.

    404 ``NotFound`` · 403 ``Forbidden`` · 409 ``Conflict`` ·
    422 ``UnprocessableEntity`` — the four the ``/issues`` paths declare.
    """
    try:
        yield
    except IssueNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc) or "không có quyền với báo sai này") from exc
    except IssueValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    except IssueConflict as exc:
        raise HTTPException(409, str(exc)) from exc


class EvidenceRefBody(BaseModel):
    """Contract ``EvidenceRef`` — a POINTER to stored evidence, never a payload."""

    model_config = ConfigDict(extra="forbid")

    object_key: str = Field(min_length=1)
    sha256: str | None = None
    bytes: int | None = Field(default=None, ge=0)
    label: str | None = None


class IssueCreateBody(BaseModel):
    """Contract ``IssueCreate``."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    description: str = Field(min_length=1)
    expected: str | None = None
    run_id: str | None = None
    step_id: str | None = None
    workflow_id: str | None = None
    workflow_version_id: str | None = None
    skill_id: str | None = None
    skill_version_id: str | None = None
    evidence_refs: list[EvidenceRefBody] = Field(default_factory=list)


class IssuePatchBody(BaseModel):
    """Contract ``IssuePatch``."""

    model_config = ConfigDict(extra="forbid")

    status: str | None = None
    assignee_sub: str | None = None
    expected: str | None = None
    fixed_in_version_id: str | None = None
    note: str = ""


@router.get("")
async def list_issues(
    mine: bool = Query(False, description="Only issues reported by the caller."),
    owner: bool = Query(False, description="Only issues assigned to the caller as owner."),
    status: str | None = Query(None),
    run_id: str | None = Query(None),
    workflow_id: str | None = Query(None, description="Filter by workflow (owner view)."),
    open_only: bool = Query(False, description="Only issues still needing attention."),
    cursor: str | None = Query(None, description="Opaque cursor from next_cursor."),
    limit: int = Query(50, ge=1, le=200),
    p: Principal = Depends(require_lifecycle_permission("issue.report")),
) -> dict:
    """A page of the issues the caller may see (contract ``IssuePage``).

    Gated on ``issue.report``, not a triage permission: reading one's OWN reports
    is part of reporting — the row-level predicate (reporter ∨ assignee ∨ owner of
    the target ∨ admin, all tenant-scoped) is what actually limits the set.
    """
    tenant_id, actor_sub, is_admin = _actor(p)
    with _errors():
        items, next_cursor, has_more = issues_store.list_issues(
            _get_store(), tenant_id, viewer_sub=actor_sub, is_admin=is_admin,
            mine=mine, owner=owner, status=status, run_id=run_id,
            workflow_id=workflow_id, open_only=open_only, cursor=cursor, limit=limit)
    return {"items": items, "next_cursor": next_cursor, "has_more": has_more}


@router.post("", status_code=201)
async def create_issue(
    body: IssueCreateBody,
    p: Principal = Depends(require_lifecycle_permission("issue.report")),
) -> dict:
    """Report a wrong result on a shift or a step (contract ``Issue``).

    Three things happen, in this order, and the order matters: the issue row is
    written (so the report is never lost), the owner's inbox task is opened, then
    the reporter is told it was received. A failure in step 2 or 3 leaves a
    readable issue plus a counted gap — never a dropped report.
    """
    tenant_id, actor_sub, _is_admin = _actor(p)
    store = _get_store()
    with _errors():
        issue = issues_store.create_issue(
            store, tenant_id, reporter_sub=actor_sub, kind=body.kind,
            description=body.description, expected=body.expected,
            evidence_refs=[ref.model_dump(exclude_none=True)
                           for ref in body.evidence_refs],
            targets={"workflow_id": body.workflow_id,
                     "workflow_version_id": body.workflow_version_id,
                     "skill_id": body.skill_id,
                     "skill_version_id": body.skill_version_id,
                     "run_id": body.run_id, "step_id": body.step_id})
    task_id = await notify.open_owner_task(store, issue, tenant_id=tenant_id)
    if task_id:
        issues_store.attach_human_task(store, tenant_id, issue["issue_id"], task_id)
        issue["human_task_id"] = task_id
    notify.notify_reporter(store, issue, event="received", tenant_id=tenant_id,
                           actor_sub=actor_sub)
    return issue


@router.get("/regressions")
async def list_regressions(
    workflow_id: str = Query(..., description="The workflow whose golden set to read."),
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict:
    """The workflow's regression suite derived from reported errors (R-23).

    ``proven`` = cases an earlier fix closed and that must keep passing;
    ``pending`` = cases the next version still has to close. Declared BEFORE
    ``/{issue_id}`` so the literal path is not swallowed as an issue id.
    """
    tenant_id, _actor_sub, _is_admin = _actor(p)
    store = _get_store()
    # Read-scope guard: the suite exposes evidence pointers + expectations, so the
    # caller must be able to see the workflow itself. Reuses the ONE tenant check.
    from ._workflows_lifecycle_state import WorkflowNotFound, version_rows
    try:
        version_rows(store, workflow_id, tenant_id, is_admin=bool(p.is_admin), principal=p)
    except WorkflowNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    suite = golden.regression_suite(store, tenant_id, workflow_id)
    suite["verdict"] = golden.unresolved_summary(store, tenant_id, workflow_id)
    return suite


@router.get("/{issue_id}")
async def get_issue(
    issue_id: str,
    p: Principal = Depends(require_lifecycle_permission("issue.report")),
) -> dict:
    """One issue (contract ``Issue``)."""
    tenant_id, actor_sub, is_admin = _actor(p)
    with _errors():
        return issues_store.read(_get_store(), tenant_id, issue_id,
                                 viewer_sub=actor_sub, is_admin=is_admin)


@router.get("/{issue_id}/timeline")
async def get_issue_timeline(
    issue_id: str,
    p: Principal = Depends(require_lifecycle_permission("issue.report")),
) -> dict:
    """What the reporter has been told so far — read back from the audit log.

    One source for "was the loop closed": the same ``issue.reporter_notified``
    rows :func:`notify.notify_reporter` writes.
    """
    tenant_id, actor_sub, is_admin = _actor(p)
    store = _get_store()
    with _errors():
        issue = issues_store.read(store, tenant_id, issue_id, viewer_sub=actor_sub,
                                  is_admin=is_admin)
    return {"issue_id": issue["issue_id"], "status": issue["status"],
            "notifications": notify.reporter_notifications(store, tenant_id, issue_id)}


@router.get("/{issue_id}/open-in-wizard")
async def open_issue_in_wizard(
    issue_id: str,
    p: Principal = Depends(require_lifecycle_permission("issue.triage")),
) -> dict:
    """Deep-link this issue into the wizard step that can fix it, with evidence."""
    tenant_id, actor_sub, is_admin = _actor(p)
    store = _get_store()
    with _errors():
        issue = issues_store.read(store, tenant_id, issue_id, viewer_sub=actor_sub,
                                  is_admin=is_admin)
        return open_in_wizard(store, tenant_id, issue)


@router.patch("/{issue_id}")
async def update_issue(
    issue_id: str, body: IssuePatchBody,
    p: Principal = Depends(require_lifecycle_permission("issue.triage")),
) -> dict:
    """Triage, assign, fix or close an issue (contract ``Issue``).

    When the status moves to something the reporter should hear about, the loop is
    closed in the SAME request — so "fixed" and "the reporter was told" cannot
    drift apart.
    """
    tenant_id, actor_sub, is_admin = _actor(p)
    store = _get_store()
    with _errors():
        before = issues_store.read(store, tenant_id, issue_id, viewer_sub=actor_sub,
                                   is_admin=is_admin)
        issue = issues_store.patch_issue(
            store, tenant_id, issue_id, actor_sub=actor_sub, is_admin=is_admin,
            status=body.status, assignee_sub=body.assignee_sub,
            expected=body.expected, fixed_in_version_id=body.fixed_in_version_id,
            note=body.note)
    if issue["status"] != before["status"]:
        event = notify.event_for_status(issue["status"])
        if event:
            notify.notify_reporter(store, issue, event=event, tenant_id=tenant_id,
                                   actor_sub=actor_sub)
    return issue


__all__ = [
    "EvidenceRefBody",
    "IssueCreateBody",
    "IssuePatchBody",
    "create_issue",
    "get_issue",
    "get_issue_timeline",
    "list_issues",
    "list_regressions",
    "open_issue_in_wizard",
    "router",
    "update_issue",
]
