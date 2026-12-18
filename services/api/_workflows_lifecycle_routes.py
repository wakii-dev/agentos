"""``/workflows/{wf_id}/…`` lifecycle verbs (T-28).

Three handlers here were MOVED out of ``routes_workflows`` (``clone`` /
``versions`` / ``DELETE``) and the rest are new: ``versions/{ref}``,
``versions/diff``, ``versions/{ref}/restore``, ``deprecate``, ``archive``,
``unarchive``, ``transfer``. They form ONE state machine, so they live in one
module instead of being split across two files — and ``routes_workflows`` is at
its legacy LOC ceiling (584), which a second copy of them would break.

Mounting: this router is ``include_router``-ed into ``routes_workflows.router``
at the bottom of that module, so the paths register under the SAME
``/workflows`` prefix with **zero** lines in ``app.py`` (which this wave slice
must not edit). The three moved handlers are re-exported from
``routes_workflows`` as well, because existing tests call them as plain
functions (``routes_workflows.delete_workflow(...)``).

The rules live in :mod:`services.api._workflows_lifecycle_state`; these handlers
only resolve the caller (tenant / owner / admin / approver), map typed errors to
the HTTP contract, and shape the response. The archive mechanics stay in the
carried :mod:`services.api._workflow_lifecycle` — called, never re-implemented.

Contract note: ``contracts/openapi/agentos-core.yaml`` carries **no** ``/workflows``
paths yet (verified: ``grep '^  /'`` lists ``/catalog /workers /skills /runs
/devices /issues`` only), so these shapes are recorded as INTEGRATION REQUEST
**IR-L4** in the handoff rather than guessed into the document from here.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from services.runtime.text_utils import slugify_vi

from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from ._workflows_lifecycle_state import (
    WorkflowConflict, WorkflowNotFound, WorkflowValidationError,
    archive_workflow_guarded, deprecate_workflow, diff_definitions, load_for_write,
    owner_of, transfer_workflow, unarchive_workflow, version_row, version_rows,
)
from .auth import Principal, tenant_of

logger = logging.getLogger("agentos.api.workflows_lifecycle_routes")

#: No prefix: the parent ``routes_workflows.router`` already carries ``/workflows``.
router = APIRouter(tags=["workflows"])

MAX_NAME = 200


def _store():
    """Resolve the app store through ``routes_workflows`` at CALL time.

    Lazy import avoids an import cycle, and the call-time attribute lookup keeps
    ``monkeypatch.setattr(routes_workflows, "_get_store", …)`` observable from these
    moved handlers — the same seam ``routes_workflows_schedule`` uses.
    """
    from . import routes_workflows
    return routes_workflows._get_store()


def _actor(p: Principal) -> tuple[str, str, bool]:
    """``(tenant_id, actor_sub, is_admin)``. ``tenant_of`` is fail-closed: a token
    with no chain claim is a 403, never a guess, so a workflow can never be
    written into the wrong tenant."""
    return tenant_of(p), p.username, bool(p.is_admin)


@contextmanager
def _errors() -> Iterator[None]:
    """Map the typed lifecycle failures onto the platform error contract.

    404 not-found · 403 not-the-owner · 409 illegal transition / still referenced /
    publish refused by a pre-publish gate (``PublishRefused``, e.g. a missing owner
    credential — mcp-enabler T-6; the row stays where it was) · 422 bad field. The
    envelope is the platform's existing ``{"detail": …}`` (api-contract §4).
    """
    from services.runtime.workflow_versions import PublishRefused

    try:
        yield
    except PublishRefused as exc:
        raise HTTPException(409, f"publish refused ({exc.reason}): {exc}") from exc
    except WorkflowNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc) or "quy trình thuộc người khác") from exc
    except WorkflowValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    except WorkflowConflict as exc:
        raise HTTPException(409, str(exc)) from exc


# ── Bodies ───────────────────────────────────────────────────────────────────

class DeprecateBody(BaseModel):
    """Why it is being withdrawn, and what replaces it."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1)
    replaced_by: str | None = None


class ArchiveBody(BaseModel):
    """Archive a deprecated workflow; ``force`` is admin-only and audited."""

    model_config = ConfigDict(extra="forbid")

    reason: str = ""
    force: bool = False


class UnarchiveBody(BaseModel):
    """Un-archive (platform admin, with a reason — SDD §1.4)."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1)


class TransferBody(BaseModel):
    """Hand the workflow to another person."""

    model_config = ConfigDict(extra="forbid")

    new_owner_sub: str = Field(min_length=1)
    reason: str = ""


class RestoreBody(BaseModel):
    """Restore an older version by publishing it again (append-only)."""

    model_config = ConfigDict(extra="forbid")

    changelog: str = ""


class CloneBody(BaseModel):
    """Fork a readable workflow into a personal draft owned by the caller."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None


# ── Versions: list · diff · get · restore ────────────────────────────────────

@router.get("/{wf_id}/versions")
async def list_workflow_versions(
    wf_id: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> list[dict]:
    """Version history, newest first (MOVED from ``routes_workflows``).

    Returns a bare list, unchanged from the handler it replaces: the /templates UI
    already consumes that shape, and silently wrapping it in an envelope would
    break the consumer with a green test on this side.
    """
    tenant_id, _actor_sub, is_admin = _actor(p)
    with _errors():
        return version_rows(_store(), wf_id, tenant_id, is_admin=is_admin, principal=p)


@router.get("/{wf_id}/versions/diff")
async def diff_workflow_versions(
    wf_id: str,
    from_version: str = Query(..., alias="from", description="version id or semver"),
    to_version: str = Query(..., alias="to", description="version id or semver"),
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict:
    """What changed between two versions — deterministic, no model call.

    Declared BEFORE ``/{wf_id}/versions/{version_ref}`` on purpose: Starlette
    matches in declaration order, so the literal path must come first or ``diff``
    would be swallowed as a version id.
    """
    tenant_id, _actor_sub, is_admin = _actor(p)
    store = _store()
    with _errors():
        before = version_row(store, wf_id, tenant_id, from_version, is_admin=is_admin,
                             principal=p)
        after = version_row(store, wf_id, tenant_id, to_version, is_admin=is_admin,
                            principal=p)
    return {
        "workflow_id": wf_id,
        "from": {"version_id": before["id"], "version": before["version"]},
        "to": {"version_id": after["id"], "version": after["version"]},
        "diff": diff_definitions(before.get("definition"), after.get("definition")),
    }


@router.get("/{wf_id}/versions/{version_ref}")
async def get_workflow_version(
    wf_id: str, version_ref: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict:
    """One version, with its frozen definition. ``version_ref`` is the row id or
    the semver string, so a human-written link resolves too."""
    tenant_id, _actor_sub, is_admin = _actor(p)
    with _errors():
        return version_row(_store(), wf_id, tenant_id, version_ref, is_admin=is_admin,
                           principal=p)


@router.post("/{wf_id}/versions/{version_ref}/restore")
async def restore_workflow_version(
    wf_id: str, version_ref: str, body: RestoreBody | None = None,
    p: Principal = Depends(require_lifecycle_permission("workflow.edit")),
) -> dict:
    """Restore an older version by publishing its definition as a NEW version.

    Never an UPDATE of the old row: ``workflow_versions`` is append-only and a DB
    trigger (``trg_workflow_versions_immutable``) enforces it, because a run pinned
    to v3 must keep executing what v3 actually was. So "restore v3" means "publish
    v5 whose definition equals v3's" — the history stays truthful and the rollback
    is itself auditable.

    Goes through ``workflow_versions.publish_version`` (the ONE insert path, which
    also computes the next semver) rather than a second INSERT here.
    """
    from services.runtime.workflow_versions import (
        PublishRefused, publish_version, refresh_published_examples, set_published)
    tenant_id, actor_sub, is_admin = _actor(p)
    store = _store()
    with _errors():
        row = load_for_write(store, tenant_id, wf_id, actor_sub=actor_sub,
                             is_admin=is_admin)
        source = version_row(store, wf_id, tenant_id, version_ref, is_admin=is_admin)
    from ._workflows_source_publish import is_source_draft
    if is_source_draft(store, source["id"]):  # spec workflow-create-api R-10: no gate bypass
        raise HTTPException(409, "restore refused (source_draft): a draft written from a "
                                 "source goes live only through POST /workflows/{id}/publish "
                                 "with version_id (it needs a passing test run)")
    definition = source.get("definition")
    changelog = ((body.changelog if body else "") or "").strip() or \
        f"restore of {source['version']}"
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    try:
        with store._conn() as c:
            with c.cursor() as cur:
                out = publish_version(
                    cur, wf_id, definition, published_by=actor_sub,
                    changelog=changelog, tenant_id=row["tenant_id"],
                    skill_refs=source.get("skill_refs"))
                # The live row follows the restored definition, so the next run (and
                # the editor) sees what was restored. Registry R-2: the ONE door.
                published = set_published(
                    cur, wf_id, tenant_id=row["tenant_id"], version_id=out["version_id"],
                    version=out["version"],
                    definition=definition if isinstance(definition, dict) else {},
                    actor=actor_sub, source="restore", published_at=now)
    except PublishRefused as exc:
        raise HTTPException(409, f"restore refused ({exc.reason}): {exc}") from exc
    refresh_published_examples(published, store._conn)
    store.audit(event_type="workflow.version_restored", actor=actor_sub,
                tenant_id=row["tenant_id"],
                payload={"workflow_id": wf_id,
                         "restored_from_version_id": source["id"],
                         "restored_from_version": source["version"],
                         "new_version_id": out["version_id"],
                         "new_version": out["version"]})
    return {"workflow_id": wf_id, "status": "published",
            "restored_from": {"version_id": source["id"], "version": source["version"]},
            "version_id": out["version_id"], "version": out["version"],
            "definition_hash": out["definition_hash"]}


# ── Transitions: deprecate · archive · unarchive · transfer ─────────────────

@router.post("/{wf_id}/deprecate")
async def deprecate_workflow_route(
    wf_id: str, body: DeprecateBody,
    p: Principal = Depends(require_lifecycle_permission("workflow.deprecate")),
) -> dict:
    """``published → deprecated`` with a reason + optional replacement."""
    tenant_id, actor_sub, is_admin = _actor(p)
    with _errors():
        return deprecate_workflow(
            _store(), tenant_id, wf_id, actor_sub=actor_sub, reason=body.reason,
            replaced_by=body.replaced_by, is_admin=is_admin)


@router.post("/{wf_id}/archive")
async def archive_workflow_route(
    wf_id: str, body: ArchiveBody | None = None,
    p: Principal = Depends(require_lifecycle_permission("workflow.deprecate")),
) -> dict:
    """Soft-archive: blocked while an enabled schedule or a live shift still
    references it, and until the 30-day grace window expires (admin may force)."""
    tenant_id, actor_sub, is_admin = _actor(p)
    with _errors():
        return await archive_workflow_guarded(
            _store(), tenant_id, wf_id, actor_sub=actor_sub,
            reason=(body.reason if body else ""),
            force=bool(body.force if body else False), is_admin=is_admin)


@router.post("/{wf_id}/unarchive")
async def unarchive_workflow_route(
    wf_id: str, body: UnarchiveBody,
    p: Principal = Depends(require_lifecycle_permission("workflow.unarchive")),
) -> dict:
    """Bring an archived workflow back into the catalog (admin + reason)."""
    tenant_id, actor_sub, is_admin = _actor(p)
    with _errors():
        return unarchive_workflow(_store(), tenant_id, wf_id, actor_sub=actor_sub,
                                  reason=body.reason, is_admin=is_admin)


@router.post("/{wf_id}/transfer")
async def transfer_workflow_route(
    wf_id: str, body: TransferBody,
    p: Principal = Depends(require_lifecycle_permission("workflow.transfer")),
) -> dict:
    """Change the owner (R-22 "chuyển chủ khi owner nghỉ việc").

    Handing over your OWN process needs only ``workflow.transfer``; re-homing
    someone else's additionally needs ``workflow.transfer_any``, resolved through
    the RBAC matrix here and passed in — not a role tuple hardcoded in the state
    machine.
    """
    tenant_id, actor_sub, is_admin = _actor(p)
    with _errors():
        return transfer_workflow(
            _store(), tenant_id, wf_id, actor_sub=actor_sub,
            new_owner_sub=body.new_owner_sub, reason=body.reason, is_admin=is_admin,
            can_transfer_any=has_lifecycle_permission(p, "workflow.transfer_any"))


# ── Clone (lineage) · soft-delete ───────────────────────────────────────────

@router.post("/{wf_id}/clone")
async def clone_workflow(
    wf_id: str, body: dict | None = None,
    p: Principal = Depends(require_lifecycle_permission("workflow.clone")),
) -> dict:
    """Fork a workflow into a DRAFT owned by the caller (MOVED + lineage).

    What the moved version adds: the copy now records **full lineage** —
    ``based_on`` (which workflow it came from, as before) plus
    ``forked_from_version`` (which published VERSION it came from) and
    ``owner_sub`` = the caller. Without the version, "cloned from X" cannot be
    reproduced once X has moved on, which is the whole point of R-25 lineage.

    ``body`` stays an untyped dict ``{"name": …}`` — the shape the previous handler
    accepted — so the existing UI call keeps working unchanged.
    """
    from ._dataset_read_access import stamp_raw_dataset_grant
    tenant_id, actor_sub, is_admin = _actor(p)
    store = _store()
    from . import routes_workflows
    source = routes_workflows._load_owned_workflow(
        store, wf_id, tenant_id, json_cols=["definition_json"], is_admin=is_admin, principal=p)
    if not source:
        from .errors import workflow_problem
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail=f"Không tìm thấy quy trình {wf_id}",
            detail_en=f"Workflow {wf_id} not found",
            resolution="Kiểm tra lại mã quy trình hoặc tải lại danh sách quy trình.",
            resolution_en="Check the workflow ID or reload the workflow list.",
            scope="workflow", resource_id=wf_id)
    new_name = ((body or {}).get("name") or f"{source.get('name', '')} (copy)").strip()
    if len(new_name) > MAX_NAME:
        from .errors import workflow_problem
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Tên quy trình quá dài (tối đa 200 ký tự)",
            detail_en="Workflow name too long (max 200 characters)",
            resolution="Rút ngắn tên quy trình xuống tối đa 200 ký tự.",
            resolution_en="Shorten the workflow name to at most 200 characters.",
            scope="workflow", field="name")
    safe_slug = slugify_vi(new_name)[:60]  # accent-aware (see create_workflow)
    domain = source.get("domain", "custom")
    new_id = f"{domain}.{safe_slug}_{uuid4().hex[:6]}"
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    definition = stamp_raw_dataset_grant(
        p, source.get("definition", source.get("definition_json", {})))
    # Lineage: the source's CURRENT published version, when it has one.
    forked_from = source.get("version") if source.get("current_version_id") else None
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, based_on, forked_from_version, owner_sub, "
            "visibility, created_by, created_at, updated_at, tenant_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (new_id, new_name, source.get("description", ""), "1.0.0", domain,
             source.get("owner_role", ""), store._json(definition), "draft", wf_id,
             forked_from, actor_sub, "personal", actor_sub, now, now, tenant_id))
    store.audit(event_type="workflow.cloned", actor=actor_sub, tenant_id=tenant_id,
                payload={"workflow_id": new_id, "based_on": wf_id,
                         "forked_from_version": forked_from})
    return {"id": new_id, "name": new_name, "based_on": wf_id,
            "forked_from_version": forked_from, "owner_sub": actor_sub}


@router.delete("/{wf_id}")
async def delete_workflow(
    wf_id: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.delete")),
) -> dict:
    """Soft-delete (MOVED from ``routes_workflows``, behaviour unchanged).

    Delegates to the shared :func:`~services.api._workflow_lifecycle.archive_workflow`
    — archive the row, cancel + remove the Temporal schedules, deactivate the
    originating team session — which keeps it symmetric with the /teach delete.
    Deliberately NOT routed through the guarded archive above: this endpoint is the
    carried "delete a draft I just made" affordance, and making it refuse until a
    30-day grace window expired would be a behaviour regression on a route the UI
    already calls. Ownership IS now enforced (it was not before).
    """
    from ._workflow_lifecycle import archive_workflow
    tenant_id, actor_sub, is_admin = _actor(p)
    store = _store()
    with _errors():
        row = load_for_write(store, tenant_id, wf_id, actor_sub=actor_sub,
                             is_admin=is_admin)
    await archive_workflow(wf_id, tenant_id=row["tenant_id"], principal=p)
    store.audit(event_type="workflow.deleted", actor=actor_sub,
                tenant_id=row["tenant_id"],
                payload={"workflow_id": wf_id, "owner_sub": owner_of(row)})
    return {"id": wf_id, "status": "archived"}


__all__ = [
    "ArchiveBody",
    "CloneBody",
    "DeprecateBody",
    "RestoreBody",
    "TransferBody",
    "UnarchiveBody",
    "archive_workflow_route",
    "clone_workflow",
    "delete_workflow",
    "deprecate_workflow_route",
    "diff_workflow_versions",
    "get_workflow_version",
    "list_workflow_versions",
    "restore_workflow_version",
    "router",
    "transfer_workflow_route",
    "unarchive_workflow_route",
]
