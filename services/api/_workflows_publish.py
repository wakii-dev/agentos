"""``POST /workflows/{wf_id}/publish`` — the publish verb (TD-2057 split).

Moved out of ``routes_workflows`` (which sat at its legacy LOC ceiling) the same way
as ``_workflows_update``: ``include_router``-ed into ``routes_workflows.router`` (same
``/workflows`` prefix, zero ``app.py`` lines) and ``publish_workflow`` re-exported from
``routes_workflows`` so existing callers and tests keep resolving.

HO-shared workers (X1, TD-2057). A pack deployed ``ho_shared`` installs one worker
instance per tenant (``<worker>.<tenant>``); nobody in the instance tenant may publish
it, and its owner lives in another (home) tenant. The optional ``tenant`` query names
the tenant of ONE such instance and resolves through the SAME rule as the owner
credential routes (``_acting_tenant`` → ``mcp_credentials_shared.may_act_in_tenant``):
the caller owns the family at home and the workflow's worker in ``tenant`` — or is a
platform admin. Anything else is the ordinary 404. The publish gate itself is
unchanged (``workflow.publish``, ``workflow.publish_wide`` for wide scopes, owner
present, the quality/credential gate of ``publish_version`` / ``set_published``), and
the ``workflow.published`` audit row lands in the workflow's tenant with
``acting_tenant`` = the caller's home tenant (absent on the ordinary path).
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from ._acting_tenant import acting_payload, resolve_acting_tenant
from services.runtime.dataset_read_access import (
    parse_workflow_definition,
    requires_raw_dataset_read,
)

from ._dataset_read_access import stamp_raw_dataset_grant
from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from ._workflows_lifecycle_state import needs_approver
from .auth import Principal, tenant_of
from .errors import canonical_errors

router = APIRouter()

_JSON_COLS = ["definition_json"]


def _workflow_in_acting_tenant(store, p: Principal, wf_id: str,
                               tenant: str | None) -> tuple[dict | None, str | None]:
    """``(workflow row or None, acting_tenant for the audit)``. ``None`` ⇒ 404."""
    from ._admin_helpers import normalize_tenant_slug_or_problem
    from .routes_workflows import _load_owned_workflow

    home = tenant_of(p)
    if not tenant or tenant == home:
        return _load_owned_workflow(store, wf_id, home, json_cols=_JSON_COLS,
                                    principal=p), None
    target = normalize_tenant_slug_or_problem(tenant)
    # HO-shared instance (X1): no R-7 principal here — the roster lives in the HOME
    # tenant; ``resolve_acting_tenant`` below is this branch's access gate.
    wf = _load_owned_workflow(store, wf_id, target, json_cols=_JSON_COLS)
    if not wf:
        return None, None
    with store._conn() as conn:
        allowed = resolve_acting_tenant(conn, user=p.username, home=home, requested=target,
                                        can_admin=p.is_admin, worker_id=wf.get("worker_id"))
    if allowed is None:
        return None, None
    return wf, acting_payload(home, allowed)


@router.post("/{wf_id}/publish")
@canonical_errors("WORKFLOW_NOT_FOUND", "PERMISSION_DENIED", "RESOURCE_CONFLICT")
async def publish_workflow(
    wf_id: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.publish")),
    tenant: Annotated[str | None, Query(
        max_length=63, description="Tenant of an HO-shared worker instance (X1)")] = None,
    version_id: Annotated[str | None, Query(
        max_length=64, description="The draft to publish (spec workflow-create-api R-10)")
    ] = None,
    force: Annotated[bool, Query(
        description="Publish a draft with no passing test run (needs reason)")] = False,
    reason: Annotated[str | None, Query(
        max_length=500, description="Why a draft is published with force=true")] = None,
) -> dict:
    """Publish the live definition as the next immutable version.

    Numbering + the quality gate go through ``workflow_versions.publish_version``
    (the ONE insert path, T-26) — this route used to INSERT with a hardcoded
    ``'1.0.0'``, so publishing twice re-used the same number and "activate" was
    never vN+1 (pin handoff IR-1). ``require_gate`` stays False until the trial
    task can MINT a signature: a present signature is always verified, an absent
    one is not yet mandatory.

    A DRAFT (``version_id``, or any call on a workflow created from source) is published
    by ``_workflows_source_publish.publish_source_draft`` instead: a passing test run of
    that draft, or ``force`` + ``reason`` (spec ``workflow-create-api`` R-10, OQ-11).
    """
    from services.runtime.workflow_versions import (
        PublishRefused, publish_version, refresh_published_examples, set_published)
    from services.runtime.migrations.workflow_owner_backfill import missing_owner_reason  # O-7
    from . import routes_workflows
    from .errors import workflow_problem
    store = routes_workflows._get_store()
    wf, acting = _workflow_in_acting_tenant(store, p, wf_id, tenant)
    if not wf:
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail=f"Không tìm thấy quy trình {wf_id}",
            detail_en=f"Workflow {wf_id} not found",
            resolution="Kiểm tra lại mã quy trình hoặc tải lại danh sách quy trình.",
            resolution_en="Check the workflow ID or reload the workflow list.",
            scope="workflow", resource_id=wf_id,
        )
    # Department scope or wider is an approval decision (SDD §1.4), via the RBAC matrix.
    if needs_approver(wf.get("visibility")) and \
            not has_lifecycle_permission(p, "workflow.publish_wide"):
        raise workflow_problem("PERMISSION_DENIED", scope="workflow", resource_id=wf_id, detail=(
            f"Publish ở phạm vi {wf.get('visibility')} cần người duyệt (quyền workflow.publish_wide)"))
    if _no_owner := missing_owner_reason(wf):
        raise workflow_problem("VALIDATION_ERROR", scope="workflow", resource_id=wf_id, detail=_no_owner)
    from ._workflows_source_publish import carries_source_pack, publish_source_draft
    if version_id or carries_source_pack(wf.get("definition_json")):  # R-10: a draft
        return publish_source_draft(store, p, wf, wf_id, version_id=version_id, force=force,
                                    reason=reason, acting=acting)
    raw = wf.get("definition", wf.get("definition_json", {}))
    # A raw-dataset grant is stamped from the caller's HOME-tenant role, and the runtime
    # refuses a grant whose tenant is not the workflow's — so a cross-tenant publish of
    # such a workflow would "succeed" while every scheduled run is denied. Refuse it here.
    if acting and requires_raw_dataset_read(parse_workflow_definition(raw)):
        raise workflow_problem("PERMISSION_DENIED", scope="workflow", resource_id=wf_id, detail=(
            "Quy trình đọc dữ liệu dataset thô: người publish phải thuộc chính tenant "
            f"{wf.get('tenant_id')} (quyền datasets.raw_read ở tenant đó)."))
    definition = stamp_raw_dataset_grant(p, raw)
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    try:
        with store._conn() as c:
            with c.cursor() as cur:
                out = publish_version(
                    cur, wf_id, definition, published_by=p.username,
                    tenant_id=wf.get("tenant_id") or tenant_of(p))
                published = set_published(  # registry R-2: the ONE door to 'published'
                    cur, wf_id, tenant_id=wf.get("tenant_id"), version_id=out["version_id"],
                    version=out["version"], definition=definition, actor=p.username,
                    source="route_publish", published_at=now)
    except PublishRefused as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT", scope="workflow", resource_id=wf_id,
            # the reason code AND the sentence that names the skill + system (B-gate IR-3)
            detail=f"Publish bị từ chối ({exc.reason}): {exc}") from exc
    refresh_published_examples(published, store._conn)
    store.audit(event_type="workflow.published", actor=p.username,
                tenant_id=wf.get("tenant_id") or "",
                payload={"workflow_id": wf_id, "version_id": out["version_id"],
                         "version": out["version"],
                         "definition_hash": out["definition_hash"],
                         **({"acting_tenant": acting} if acting else {})})
    return {"id": wf_id, "status": "published", "version_id": out["version_id"],
            "version": out["version"]}
