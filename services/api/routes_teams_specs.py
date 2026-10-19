"""Worker-spec read / edit + fetch source/secret — /teach/{session_id}/workers/...

Split out of routes_teams.py (code-health 400-LOC guardrail). The per-skill spec
endpoints (GET/PATCH spec, PATCH fetch-source, POST fetch-secret). Validation +
spec merge live in ``_teams_spec``; shared session/audit helpers in
``_teams_helpers``. Its router is included in ``app.py`` exactly like
routes_teams_directives.

Every edit resets ``trial_status={}`` (R-11/R-13 publish gate); the store's
trial-verdict invariant (TD-0030 — see ``teams_session_store._apply_trial_verdict_
invariant``) auto-clears the sibling ``trial_results`` in the SAME transaction so
the two halves cannot drift into a stale-banner state. The rule lives at the
persistence boundary so no route (present or future) can forget one half.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, current_principal
from .errors import canonical_errors, spec_validation_problem, workflow_problem
from ._teams_helpers import (
    _get_tenant_id,
    _get_store,
    _require_session,
    _emit_sse,
    _record_audit,
)

router = APIRouter(prefix="/teach", tags=["teach"])


# ── 10. Worker spec read / edit ─────────────────────────────────────────────


@router.get("/{session_id}/skills/{skill_id}/spec")
async def get_skill_spec(session_id: str, skill_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Return the current executable spec for one skill (404 if none).

    Read-only: platform.admin may view any draft's specs cross-tenant (oversight).
    """
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username, is_admin=p.is_admin)

    from ._teams_spec import find_skill_spec
    spec = find_skill_spec(sess, skill_id)
    if spec is None:
        raise spec_validation_problem(
            {"status": "not_found"}, session_id=session_id, skill_id=skill_id,
        )
    return {"ok": True, "data": {"spec": spec, "version": spec.get("version")}}


@router.get("/fetch/live-capabilities")
async def list_fetch_live_capabilities(p: Principal = Depends(current_principal)) -> dict:
    """List the registered LIVE fetch capabilities for the teams/new 'live' source
    dropdown (model A — capability picker). Auth-gated like the sibling spec routes;
    the registry is GLOBAL (tenant-agnostic data) so no session is required. The 2-segment
    path (``fetch/live-capabilities``) cannot collide with the ``GET /{session_id}`` route.

    Response: ``{ok, data:{capabilities:[{id, access_method, label, description,
    params:[{name,type,label,required,placeholder, item_fields?}], needs_session,
    session_role}]}}`` — internal resolution wiring is NOT exposed."""
    _get_tenant_id(p)  # parity with the sibling routes — enforce a resolvable principal/tenant
    from services.runtime.specs.live_capabilities import list_live_capabilities
    return {"ok": True, "data": {"capabilities": list_live_capabilities()}}


@router.get("/report/formats")
async def list_report_formats(p: Principal = Depends(current_principal)) -> dict:
    """Return the report renderer registry projected for the output-format picker."""
    _get_tenant_id(p)
    from services.runtime.report_delivery.capabilities import report_format_picker_options
    return {"ok": True, "data": {"formats": report_format_picker_options()}}


@router.get("/reuse/skills")
async def list_reusable_skills_route(
    skill_type: str,
    q: str | None = None,
    p: Principal = Depends(current_principal),
) -> dict:
    """List previously-built skills (from activated workflows) the caller may REUSE at
    the Đề xuất step, filtered to ``skill_type`` (a fetch card only sees fetch skills).

    Auth-gated like the sibling spec routes; the reuse SCOPE (platform | tenant | user)
    is env-config'd (``AGENTOS_WORKER_REUSE_SCOPE``, default tenant) and enforces the
    ownership predicate — so a caller never sees skills outside the configured scope.
    The kill-switch ``AGENTOS_WORKER_REUSE_ENABLED=false`` returns ``enabled:false`` +
    an empty list, so the FE can HIDE the picker entirely (not just show it empty). The
    2-segment path (``reuse/workers``) cannot collide with ``GET /{session_id}``.

    Response: ``{ok, data:{enabled, scope, skills:[{reuse_id, display_name, skill_type,
    mission, source_workflow:{id,name}, op_count, has_recording, recording_id,
    skill_spec}]}}``.
    """
    from .config import settings
    from services.runtime.ai.skill_reuse import resolve_scope, list_reusable_skills

    scope = resolve_scope(getattr(settings, "skill_reuse_scope", "tenant"))
    enabled = bool(getattr(settings, "skill_reuse_enabled", True))
    if not enabled:
        return {"ok": True, "data": {"enabled": False, "scope": scope, "skills": []}}

    tenant_id = _get_tenant_id(p)
    # Reuse candidates live in the WORKFLOWS table → use the app DB store (PgStore),
    # NOT the module-level ``_get_store`` which returns the TeamsSessionStore (draft
    # sessions only, no ``_fetchall``/``_conn`` for workflows).
    from .app import get_store as _get_db_store
    store = _get_db_store()
    skills = list_reusable_skills(
        store,
        skill_type=skill_type,
        scope=scope,
        tenant_id=tenant_id,
        username=p.username,
        query=q,
    )
    return {"ok": True, "data": {"enabled": True, "scope": scope, "skills": skills}}


class SpecEditBody(BaseModel):
    spec: dict


@router.patch("/{session_id}/skills/{skill_id}/spec")
@canonical_errors("VALIDATION_ERROR", "WORKFLOW_CONTRACT_INVALID", "SPEC_NOT_FOUND")
async def edit_skill_spec(session_id: str, skill_id: str, body: SpecEditBody, p: Principal = Depends(current_principal)) -> dict:
    """Validate (fail-closed) then replace one skill's spec — see _teams_spec."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    _require_session(session_id, tenant_id, store, actor=p.username)

    from ._teams_spec import prepare_spec_edit
    from .teams_draft_mutations import DraftMutationError, DraftSpecEditRefused, project_spec_edit
    try:
        receipt, outcome = project_spec_edit(
            store, session_id, tenant_id, skill_id=skill_id,
            prepare=lambda fresh: prepare_spec_edit(fresh, skill_id, body.spec),
            action="edit_skill_spec",
        )
    except DraftSpecEditRefused as exc:
        # Preserve the pre-refactor client-error contract (structured
        # validation_errors + skill_id + session_id) — a schema-invalid spec is a
        # 4xx client input error, not a 5xx mutation-layer failure.
        raise spec_validation_problem(exc.outcome, session_id=session_id, skill_id=skill_id) from exc
    except DraftMutationError as exc:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail=str(exc),
            detail_en=str(exc), resolution="Làm mới bản nháp và thử lại.",
            resolution_en="Refresh the draft and try again.",
            scope="skill_spec", phase="spec", resource_id=session_id,
            skill_id=skill_id,
        ) from exc
    _record_audit(
        tenant_id, session_id, p, "edit_spec", "orchestrate",
        before_state={"skill_id": skill_id, "version": outcome["prior_version"]},
        after_state={"skill_id": skill_id, "version": outcome["version"],
                     "action_id": receipt.action_id},
    )
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id,
    })

    return {"ok": True, "data": {"spec": outcome["spec"], "version": outcome["version"],
                                    "draft_version": receipt.after_version}}


class FetchSourceBody(BaseModel):
    source: str
    # Optional api request/auth CONFIG (NON-secret), folded into this PATCH for source=api
    # (dedup: avoids a separate op-params route). The secret VALUE goes via /fetch-secret.
    config: dict | None = None


class FetchSecretBody(BaseModel):
    kind: str       # token | basic_password | client_secret | login_password
    secret: str


@router.patch("/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-source")
@canonical_errors("VALIDATION_ERROR", "WORKFLOW_CONTRACT_INVALID", "SPEC_NOT_FOUND")
async def set_fetch_source(
    session_id: str, skill_id: str, op_id: str, body: FetchSourceBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Directly switch a fetch op's data SOURCE (recording / live / upload / api) —
    the non-LLM dropdown path. The runtime source is a small fixed enum, so the user
    shouldn't have to steer it through chat: this rewrites the op's params into the
    canonical shape (e.g. recording → access_method + a recording_id placeholder;
    upload → drops recording fields) and persists via the SAME validated whole-spec
    edit (fail-closed). No LLM round-trip."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)

    from ._teams_spec import find_skill_spec, prepare_spec_edit
    from services.runtime.specs.fetch_sources import (
        FETCH_SOURCES, FetchConfigError, apply_fetch_config, apply_fetch_source,
    )

    if body.source not in FETCH_SOURCES:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Nguồn '{body.source}' không hợp lệ. Chọn một trong: {list(FETCH_SOURCES)}.",
            detail_en=f"Source '{body.source}' is not valid. Choose one of: {list(FETCH_SOURCES)}.",
            resolution="Chọn nguồn dữ liệu hợp lệ từ danh sách.",
            resolution_en="Select a valid data source from the list.",
            scope="skill_spec", phase="spec",
            phase_label="Đặc tả tác nhân", phase_label_en="Worker specification",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Cấu hình nguồn dữ liệu cho thao tác lấy dữ liệu.",
            step_task_en="Configure the data source for the fetch operation.",
            resource_id=session_id, skill_id=skill_id, operation_id=op_id, field="source",
        )
    spec = find_skill_spec(sess, skill_id)
    if spec is None:
        raise spec_validation_problem({"status": "not_found"}, session_id=session_id, skill_id=skill_id)
    try:
        new_spec = apply_fetch_source(spec, op_id, body.source)
        if body.config:
            new_spec = apply_fetch_config(new_spec, op_id, body.config)
    except FetchConfigError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Cấu hình nguồn dữ liệu không hợp lệ: {exc}",
            detail_en=f"The fetch source configuration is invalid: {exc}",
            resolution="Kiểm tra cấu hình kết nối (endpoint, loại xác thực) và thử lại.",
            resolution_en="Check the connection configuration (endpoint, auth type) and try again.",
            scope="skill_spec", phase="spec",
            phase_label="Đặc tả tác nhân", phase_label_en="Worker specification",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Cấu hình nguồn dữ liệu cho thao tác lấy dữ liệu.",
            step_task_en="Configure the data source for the fetch operation.",
            resource_id=session_id, skill_id=skill_id, operation_id=op_id,
        )
    except ValueError as exc:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail=f"Thao tác lấy dữ liệu không tìm thấy: {exc}",
            detail_en=f"The fetch operation was not found: {exc}",
            resolution="Làm mới trang và thử lại.",
            resolution_en="Refresh the page and try again.",
            scope="skill_spec", phase="spec",
            phase_label="Đặc tả tác nhân", phase_label_en="Worker specification",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Cấu hình nguồn dữ liệu cho thao tác lấy dữ liệu.",
            step_task_en="Configure the data source for the fetch operation.",
            resource_id=session_id, skill_id=skill_id, operation_id=op_id,
        )

    from .teams_draft_mutations import DraftMutationError, DraftSpecEditRefused, project_spec_edit
    def prepare_fresh_source(fresh: dict) -> dict:
        fresh_spec = find_skill_spec(fresh, skill_id)
        if fresh_spec is None:
            return {"status": "not_found"}
        candidate = apply_fetch_source(fresh_spec, op_id, body.source)
        if body.config:
            candidate = apply_fetch_config(candidate, op_id, body.config)
        return prepare_spec_edit(fresh, skill_id, candidate)

    try:
        receipt, outcome = project_spec_edit(
            store, session_id, tenant_id, skill_id=skill_id,
            prepare=prepare_fresh_source, action="set_fetch_source",
        )
    except DraftSpecEditRefused as exc:
        raise spec_validation_problem(exc.outcome, session_id=session_id, skill_id=skill_id) from exc
    except DraftMutationError as exc:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail=str(exc), detail_en=str(exc),
            resolution="Làm mới trang và thử lại.", resolution_en="Refresh and try again.",
            scope="skill_spec", phase="spec", resource_id=session_id,
            skill_id=skill_id, operation_id=op_id,
        ) from exc
    _record_audit(
        tenant_id, session_id, p, "set_fetch_source", "orchestrate",
        before_state={"skill_id": skill_id, "op_id": op_id},
        after_state={"skill_id": skill_id, "op_id": op_id, "source": body.source},
    )
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id,
    })
    return {"ok": True, "data": {"spec": outcome["spec"], "version": outcome["version"]}}


@router.post("/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-secret")
@canonical_errors("VALIDATION_ERROR", "WORKFLOW_CONTRACT_INVALID", "SPEC_NOT_FOUND")
async def set_fetch_secret(
    session_id: str, skill_id: str, op_id: str, body: FetchSecretBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Store an API credential SECRET (bearer token / api-key value / basic password /
    OAuth2 client_secret / login password) in the ENCRYPTED vault and link it to the
    fetch op via ``auth.secret_ref``. The secret VALUE is NEVER echoed back or persisted
    in the spec — only the returned ``secret_ref`` (a vault key) is. The op must be
    source=api."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)

    from ._teams_spec import find_skill_spec, prepare_spec_edit
    from services.runtime.specs.fetch_sources import apply_fetch_config, require_api_fetch_op
    from services.runtime.api_credentials import op_ref as _op_ref, put_api_secret
    from services.runtime.session_vault import SessionVault

    spec = find_skill_spec(sess, skill_id)
    if spec is None:
        raise spec_validation_problem({"status": "not_found"}, session_id=session_id, skill_id=skill_id)

    try:
        require_api_fetch_op(spec, op_id)
    except ValueError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Thao tác này chưa được cấu hình nguồn API: {exc}",
            detail_en=f"This operation is not configured as an API source: {exc}",
            resolution="Chuyển nguồn của thao tác sang API trước khi cấu hình xác thực.",
            resolution_en="Switch the operation source to API before configuring authentication.",
            scope="skill_spec", phase="spec",
            phase_label="Đặc tả tác nhân", phase_label_en="Worker specification",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Cấu hình xác thực cho thao tác lấy dữ liệu qua API.",
            step_task_en="Configure authentication for the API fetch operation.",
            resource_id=session_id, skill_id=skill_id, operation_id=op_id,
        )

    vault = SessionVault()
    try:
        secret_ref = put_api_secret(
            vault, tenant_id=tenant_id, op_ref=_op_ref(skill_id, op_id), kind=body.kind,
            secret=body.secret, worker_id=skill_id, actor=p.username)
    except ValueError:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Giá trị key/token không hợp lệ.",
            detail_en="The key or token value is invalid.",
            resolution="Kiểm tra định dạng key/token — không được trống hoặc chứa ký tự không hợp lệ.",
            resolution_en="Check the key/token format — it must not be empty or contain invalid characters.",
            scope="skill_spec", phase="spec",
            phase_label="Đặc tả tác nhân", phase_label_en="Worker specification",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Cấu hình xác thực cho thao tác lấy dữ liệu qua API.",
            step_task_en="Configure authentication for the API fetch operation.",
            resource_id=session_id, skill_id=skill_id, operation_id=op_id,
        )

    from .teams_draft_mutations import DraftMutationError, DraftSpecEditRefused, project_spec_edit
    def prepare_fresh_secret(fresh: dict) -> dict:
        fresh_spec = find_skill_spec(fresh, skill_id)
        if fresh_spec is None:
            return {"status": "not_found"}
        candidate = apply_fetch_config(
            fresh_spec, op_id, {"auth": {"secret_ref": secret_ref}},
        )
        return prepare_spec_edit(fresh, skill_id, candidate)

    try:
        receipt, outcome = project_spec_edit(
            store, session_id, tenant_id, skill_id=skill_id,
            prepare=prepare_fresh_secret, action="set_fetch_secret",
        )
    except DraftSpecEditRefused as exc:
        raise spec_validation_problem(exc.outcome, session_id=session_id, skill_id=skill_id) from exc
    except DraftMutationError as exc:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail=str(exc), detail_en=str(exc),
            resolution="Làm mới trang và thử lại.", resolution_en="Refresh and try again.",
            scope="skill_spec", phase="spec", resource_id=session_id,
            skill_id=skill_id, operation_id=op_id,
        ) from exc
    _record_audit(
        tenant_id, session_id, p, "set_fetch_secret", "orchestrate",
        before_state={"skill_id": skill_id, "op_id": op_id},
        after_state={"skill_id": skill_id, "op_id": op_id, "kind": body.kind, "secret_ref": secret_ref},
    )
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id,
    })
    # NEVER echo the secret value — only its vault ref.
    return {"ok": True, "data": {"secret_ref": secret_ref}}
