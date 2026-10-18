"""Workflow management — /workflows/* routes.

Extracted from app.py: CRUD, publish, versions. Schedules → routes_workflows_schedule (TD-0041).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from services.runtime.session_preflight import derive_required_sessions
from services.runtime.ai.spec_workflow import derive_run_inputs_from_definition
from services.runtime.ai.document_url_inputs import ensure_document_url_run_inputs
from services.runtime.ai.spec_inputs import (
    correct_recording_fetch_inputs,
    drop_unreferenced_recording_upload_inputs,
    enrich_inputs_with_recording_params,
    normalize_upload_input_types,
    pending_recordings_from_definition,
    recording_bindings_from_proposal,
    resolve_pending_recording_ops,
    strip_recording_fetch_step_inputs,
)
from services.runtime.text_utils import slugify_vi

from ._dataset_read_access import assert_workflow_definition_mutable, stamp_raw_dataset_grant
from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from ._workflow_owner import WORKFLOW_SURFACE, assign_workflow_owner
from ._workflows_lifecycle_state import needs_approver
from .auth import Principal, tenant_of
from .errors import canonical_errors, workflow_problem
logger = logging.getLogger("agentos.api.routes_workflows")
router = APIRouter(prefix="/workflows", tags=["workflows"])
def _get_store():
    from .app import get_store
    return get_store()
async def _get_temporal_client():
    from .app import _get_temporal_client as _gtc
    return await _gtc()
# ── Models ───────────────────────────────────────────────────────────────────

class WorkflowCreateBody(BaseModel):
    name: str
    description: str = ""
    domain: str = ""
    owner_role: str = ""
    definition: dict = {}


class WorkflowUpdateBody(BaseModel):
    name: str | None = None
    description: str | None = None
    definition: dict | None = None
    # O-3 (``_workflow_owner``): the owner verb this surface lacked; "" ⇒ 422 at the edge.
    worker_id: str | None = Field(None, min_length=1, max_length=64)
# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("")
async def list_workflows(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
    q: str | None = Query(None, description="Free-text search over name/description/domain"),
    domains: str | None = Query(None, description="CSV of domain substrings (department filter)"),
    created_after: str | None = Query(None, description="ISO cutoff; only workflows created on/after"),
    trigger: str | None = Query(None, description="'manual' | 'scheduled' — filter by run trigger"),
    sort: str | None = Query(None, description="name_asc | name_desc (else recency)"),
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict:
    """List the CALLER'S tenant's non-archived workflows (paginated + filtered).

    Hard multi-tenant isolation: the filter is STRICT (``tenant_id = tenant_of(p)``)
    so another tenant's workflows — and legacy NULL-tenant rows — never appear on
    /templates. ``tenant_of`` is fail-closed (no chain claim → 403).

    Phase-2 SERVER-SIDE filtering: every filter (search ``q``, ``domains`` = the
    department→domain substrings, ``created_after`` range cutoff, ``trigger`` =
    manual/scheduled) is pushed into the SAME ``from_where`` the COUNT(*) and the page
    SELECT share (via ``paginate_query``), so ``total`` AND the returned slice both
    reflect the filters — the pager is accurate across the WHOLE filtered set (no more
    client-side "filters only narrow the current page"). Envelope:
    {items, page, page_size, total}."""
    from services.runtime._store_base import paginate_query
    # Workflows are TENANT-SHARED (an operator runs the workflow a tax_lead activated),
    # so a non-admin sees their whole tenant's workflows. Admin (platform.admin) sees
    # ALL tenants' workflows (test/debug) — drop the tenant filter for admin.
    store = _get_store()
    where = ["status != 'archived'"]
    params: list = []
    if not p.is_admin:
        where.append("tenant_id = ?")
        params.append(tenant_of(p))
    if q and q.strip():
        where.append("(name ILIKE ? OR description ILIKE ? OR domain ILIKE ?)")
        like = f"%{q.strip()}%"
        params += [like, like, like]
    if domains:
        doms = [f"%{d.strip()}%" for d in domains.split(",") if d.strip()]
        if doms:
            # A department groups several domain substrings; match ANY of them.
            where.append("domain ILIKE ANY(?)")
            params.append(doms)
    if created_after and created_after.strip():
        # Bind a real datetime (psycopg adapts → timestamptz) rather than casting a text
        # param; fail-open on an unparseable value (don't 500 the list).
        try:
            from datetime import datetime as _dt
            cutoff = _dt.fromisoformat(created_after.strip().replace("Z", "+00:00"))
            where.append("created_at >= ?")
            params.append(cutoff)
        except ValueError:
            pass
    if trigger in ("manual", "scheduled"):
        # is_scheduled = an ENABLED auto schedule exists (same predicate as get_workflow).
        _exists = ("EXISTS (SELECT 1 FROM workflow_schedules s WHERE s.workflow_id = workflows.id "
                   "AND s.enabled = TRUE AND s.schedule_mode = 'auto')")
        where.append(_exists if trigger == "scheduled" else f"NOT {_exists}")
    from_where = "FROM workflows WHERE " + " AND ".join(where)
    # Server-side sort so ordering is stable across pages (name is a column; the runs
    # sort modes are not a workflows column, so they fall back to the recency default).
    order_by = {
        "name_asc": "ORDER BY name ASC",
        "name_desc": "ORDER BY name DESC",
    }.get(sort or "", "ORDER BY updated_at DESC")
    rows, total = paginate_query(
        store,
        select_cols="id, name, description, version, domain, owner_role, status, "
                    "based_on, created_by, created_at, updated_at, published_at, "
                    "input_count, step_count",
        from_where=from_where,
        order_by=order_by,
        page=page, page_size=page_size, params=params)
    items = [store._row(r) or {} for r in rows]
    # Surface ``is_scheduled`` per item (an ENABLED auto schedule exists) so the /templates
    # list shows the schedule badge WITHOUT an N+1 per-workflow GET. ONE batch query over
    # the page's ids, SAME predicate as the trigger filter above. No match → False.
    ids = [w["id"] for w in items if w.get("id")]
    if ids:
        with store._conn() as c:
            srows = store._fetchall(
                c,
                "SELECT DISTINCT workflow_id FROM workflow_schedules "
                "WHERE enabled = TRUE AND schedule_mode = 'auto' AND workflow_id = ANY(%s)",
                (ids,),
            )
        scheduled = {(store._row(r) or {}).get("workflow_id") for r in srows}
        for w in items:
            w["is_scheduled"] = w.get("id") in scheduled
    return {"items": items, "page": page, "page_size": page_size, "total": total}


def _workflow_definition(result: dict) -> dict:
    """Return the workflow's parsed definition dict from a loaded row.

    ``store._row`` already decodes ``definition_json`` into a ``definition`` key,
    but be defensive: fall back to parsing the raw ``definition_json`` string and
    to ``{}`` so session derivation never raises on a malformed/absent row."""
    definition = result.get("definition")
    if isinstance(definition, dict):
        return definition
    raw = result.get("definition_json")
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return raw if isinstance(raw, dict) else {}


def _recording_steps_loader(store, tenant_id: str):
    """A tenant-scoped ``(recording_id, skill_id) -> recorded_steps | None`` loader for
    ``enrich_inputs_with_recording_params``. Reads the ``skill_recordings`` row in the
    CALLER'S tenant so a recording's runtime params surface on the run form. Returns
    None on any miss (pending/absent recording, cross-tenant, malformed) so enrichment
    fail-opens — the replay still fail-closes on a genuinely missing value at run."""
    def _load(recording_id, skill_id):
        if not recording_id:
            return None
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT recorded_steps FROM skill_recordings "
                "WHERE id=%s AND tenant_id=%s",
                (recording_id, tenant_id),
            )
        if not row:
            return None
        steps = dict(row).get("recorded_steps")
        if isinstance(steps, str):
            try:
                steps = json.loads(steps)
            except (json.JSONDecodeError, TypeError):
                return None
        return steps if isinstance(steps, list) else None
    return _load


def _recording_bindings_for_session(session_id, tenant_id: str) -> dict[str, str]:
    """BUG-v3: ``{skill → real recording id}`` for a published workflow's originating
    teams session (its ``activated_by_session``) → the session's ``team_proposal`` →
    each skill's ``config_draft.recording_id``.

    A published team-built workflow's spec op may still carry the ``rec_pending`` sentinel
    even though the originating session's proposal skill was taught a real recording (the
    binding lives in ``config_draft.recording_id``, never re-written into the spec at build
    time for already-published rows). This loads that real binding so the read path can
    resolve the served definition (``resolve_pending_recording_ops`` stays I/O-free —
    mirrors ``_recording_steps_loader``). TENANT-SCOPED: the session must belong to the
    CALLER's tenant (sessions stamp ``tenant_id`` at create; the activate route only links
    same-tenant sessions, so a mismatch means corruption/foreign pointer) — a foreign,
    absent, or garbage session yields ``{}`` (fail-open, NO cross-tenant read). Any other
    miss (no session id, no proposal) likewise yields ``{}`` so the served definition is
    unchanged (the op stays genuinely-pending)."""
    if not session_id:
        return {}
    try:
        from services.api.teams_session_store import get_teams_session_store
        sess = get_teams_session_store().get(session_id)
        if not isinstance(sess, dict) or sess.get("tenant_id") != tenant_id:
            return {}
        tp = sess.get("team_proposal") or {}
        # The session's team_proposal is a snapshot frozen at PROPOSE time — a recording
        # taught afterwards is written to skills.config_json, NOT back into the snapshot, so
        # the raw stored config_draft lacks the real recording_id. Hydrate it from the
        # authoritative skills.config_json first (same read-time reconciliation the teams API
        # does), THEN extract the binding — otherwise we'd resolve nothing for an
        # already-published workflow whose recording was taught after activation.
        from services.api.routes_teams import _hydrate_recording_bindings
        _hydrate_recording_bindings(tp)
        return recording_bindings_from_proposal(tp.get("skills"))
    except Exception:  # noqa: BLE001 — read-path resolution is best-effort, fail-open
        logger.warning(
            "recording-binding read-path resolution failed for session %s", session_id,
            exc_info=True)
        return {}


def _load_owned_workflow(store, wf_id: str, tenant_id: str, *, json_cols=None,
                         is_admin: bool = False) -> dict | None:
    """Fetch a workflow by id ONLY when it belongs to ``tenant_id``.

    Returns None for a non-existent row, a cross-tenant row, AND a legacy
    NULL-tenant row — callers turn None into a 404 so there is no cross-tenant
    read and no existence leak. ``tenant_id`` is bound as TEXT.

    ``is_admin`` (platform.admin) drops the tenant predicate so a platform admin
    can READ any workflow cross-tenant for oversight — parity with the workflows
    list (``p.is_admin`` branch). Callers pass it ONLY on read endpoints;
    mutations (clone, publish) stay tenant-scoped."""
    with store._conn() as c:
        if is_admin:
            row = store._fetchone(c, "SELECT * FROM workflows WHERE id=%s", (wf_id,))
        else:
            row = store._fetchone(
                c, "SELECT * FROM workflows WHERE id=%s AND tenant_id=%s", (wf_id, tenant_id))
    return store._row(row, json_cols=json_cols or [])


@router.get("/{wf_id}")
async def get_workflow(
    wf_id: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict:
    store = _get_store()
    result = _load_owned_workflow(store, wf_id, tenant_of(p), json_cols=["definition_json"], is_admin=p.is_admin)
    if not result:
        from .errors import workflow_problem
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail=f"Không tìm thấy quy trình {wf_id}",
            detail_en=f"Workflow {wf_id} not found",
            resolution="Kiểm tra lại mã quy trình hoặc tải lại danh sách quy trình.",
            resolution_en="Check the workflow ID or reload the workflow list.",
            scope="workflow", resource_id=wf_id,
        )
    _defn = _workflow_definition(result)
    _stored_defn = _defn
    _defn = ensure_document_url_run_inputs(_defn)
    # BUG-v3: an ALREADY-PUBLISHED team-built workflow may carry a recording-fetch op
    # still holding the rec_pending sentinel even though the originating session's skill
    # was taught a real recording (config_draft.recording_id). Resolve the served
    # definition against that binding (via activated_by_session, TENANT-SCOPED) BEFORE
    # deriving inputs + the pending list, so no FALSE "cần dạy" banner shows. Fail-open —
    # no binding leaves it pending. ``result`` already carries activated_by_session
    # (SELECT *), so the hot path (no session link) costs no extra query.
    _resolved = resolve_pending_recording_ops(
        _defn,
        _recording_bindings_for_session(result.get("activated_by_session"), tenant_of(p)),
    )
    # A recording-fetch step also carries a DANGLING self-ref step input ({garbage: ${garbage}})
    # — the recording is the data source, so that input was dropped from the run form, leaving a
    # ${ref} that fails the run with UNRESOLVED_REFERENCE. Strip it (+ clear the op input_ref)
    # for the SERVED/PERSISTED/run definition (``_served``). NOTE: the run-form input derivation
    # below still reads the UN-stripped ``_resolved`` — correct_recording_fetch_inputs needs the
    # op's input_ref to identify the garbage upload to drop. HEAL-PERSIST the stripped def so the
    # next run reads a clean definition.
    _served = strip_recording_fetch_step_inputs(_resolved)
    if _served is not _stored_defn:
        # HEAL-PERSIST: the run path does NOT serve from this GET — start_run and the
        # Temporal worker re-load ``definition_json`` from the row, and the replay
        # activity SKIPS a rec_pending op (resolve_browser_recording_fetch_data). A
        # serve-only resolution would clear the banner while a run still replays the
        # sentinel and fails. Persist the resolved definition (tenant-scoped, idempotent
        # — only pending ops with a real binding were rewritten) so the row converges
        # and the next run replays the taught recording. Fail-open: a failed write
        # still serves the resolved view and heals on a later GET.
        try:
            _now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
            with store._conn() as c:
                store._exec(
                    c,
                    "UPDATE workflows SET definition_json=%s, updated_at=%s "
                    "WHERE id=%s AND tenant_id=%s",
                    (store._json(_served), _now, wf_id, tenant_of(p)))
            logger.info("recording-binding heal: persisted resolved definition for %s", wf_id)
        except Exception:  # noqa: BLE001 — best-effort back-fill; serving still works
            logger.warning("recording-binding heal-persist failed for workflow %s",
                           wf_id, exc_info=True)
        result["definition"] = _served  # serve the stripped body (run-safe, pending=[])
        # Input derivation below uses the UN-stripped _resolved (op input_ref intact) so the
        # garbage upload is still identified + dropped; the SERVED definition is _served.
        _defn = _resolved
    result["required_sessions"] = derive_required_sessions(_defn)
    # Surface the RUN-LEVEL inputs the run form must collect. Prefer the definition's
    # explicit ``inputs`` (builtin templates declare them); for a legacy team-built
    # workflow whose top-level ``inputs`` was never populated, DERIVE them from the
    # steps so an upload-source fetch skill's file input (and dates/enums) render +
    # are required — instead of "no parameters needed" followed by a run-time
    # "missing input" failure. Set at the top level (RunNew reads ``inputs`` first).
    _declared = _defn.get("inputs")
    _inputs = _declared if _declared else derive_run_inputs_from_definition(_defn)
    # BUG-v2: a browser-recording FETCH skill composed by teams/new wrongly minted a
    # user-upload input (a "table" named after the source description) and pointed the
    # recording op's input_ref at it — e.g. wf_fc501dcd01c5's
    # inputs=[{name:"h_th_ng_bi_fptshop",type:"table",source:"user"}]. A recording fetch's
    # data comes from the DOWNLOAD, not a user upload, so re-derive on READ: drop that
    # spurious upload (referenced ONLY by the recording op) and surface from_Date/to_Date
    # when the mission describes a date-range report. This auto-fixes an already-stored
    # garbage definition WITHOUT re-creation; pure + fail-open + ONLY the garbage pattern.
    _inputs = correct_recording_fetch_inputs(_defn, _inputs)
    # IDEMPOTENCY SAFETY NET: an already-heal-persisted def has the recording op input_ref
    # cleared, so correct_recording_fetch_inputs can no longer drop the now-ORPHANED garbage
    # upload (in definition.inputs, referenced by no step) — drop it here so it does not
    # reappear in the run form (the wf_fc501dcd01c5 regression).
    _inputs = drop_unreferenced_recording_upload_inputs(_defn, _inputs)
    # BUG #2: a browser-recording fetch op declares only {source,recording_id,
    # access_method} — for a TAUGHT recording its REQUIRED runtime params
    # ({{runtime.from_Date}}/{{runtime.to_Date}} …) live in the recording's
    # recorded_steps, never in the spec inputs. Promote each taught recording's runtime
    # params to declared inputs so RunNew renders a (date-typed, labelled) field per
    # param (de-duped against the date-range surfaced above). Fail-open: a not-yet-
    # taught/unloadable recording simply adds nothing (the replay still fail-closes).
    result["inputs"] = enrich_inputs_with_recording_params(
        _defn, _inputs, _recording_steps_loader(store, tenant_of(p)),
    )
    # Upload input render-type fix: the intake builder types a single-file upload
    # source ``table`` (runtime frame shape) — which the run form (RunNew) drew as a
    # TEXT FIELD instead of a FileDrop (a folder correctly became ``file[]``). Cross-
    # reference the embedded skill_specs and coerce any ``source:"upload"`` run input's
    # type to ``file``/``file[]`` (+ stamp ``source``) so the form renders the upload
    # affordance. Fixes an ALREADY-STORED definition without re-activation; the
    # skill_spec type (runtime coercion) is left untouched. Pure + fail-open.
    result["inputs"] = normalize_upload_input_types(_defn, result["inputs"])
    # BUG-v2: surface which steps carry an UNTAUGHT recording (recording_id starts
    # "rec_pending") so RunNew can show "cần dạy" + a "Dạy" link. Contract:
    # pending_recordings = [{step_id, skill_id, recording_id}].
    result["pending_recordings"] = pending_recordings_from_definition(_defn)
    # R-4 (Issue 4): is_scheduled = an ENABLED auto schedule row exists. A manual
    # (or paused/disabled) workflow is FALSE → the UI shows "Chỉ chạy thủ công"
    # instead of "Đã lên lịch". The TRUE literal works on both Postgres and the
    # test store (where the enabled flag is stored as the integer 1).
    with store._conn() as c:
        sched_row = store._fetchone(
            c,
            "SELECT id FROM workflow_schedules "
            "WHERE workflow_id=%s AND enabled=TRUE AND schedule_mode='auto' LIMIT 1",
            (wf_id,),
        )
    result["is_scheduled"] = sched_row is not None
    return result


@router.post("")
async def create_workflow(
    body: WorkflowCreateBody,
    p: Principal = Depends(require_lifecycle_permission("workflow.create")),
) -> dict:
    store = _get_store()
    if len(body.name) > 200:
        from .errors import workflow_problem
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Tên quy trình quá dài (tối đa 200 ký tự)",
            detail_en="Workflow name too long (max 200 characters)",
            resolution="Rút ngắn tên quy trình xuống tối đa 200 ký tự.",
            resolution_en="Shorten the workflow name to at most 200 characters.",
            scope="workflow", field="name",
        )
    tenant_id = tenant_of(p)
    # Vietnamese-aware (BUG #1): transliterate accents so a workflow named
    # "Đối soát Ví" yields "doi_soat_vi", not "_i_so_t_v_" with letters dropped.
    safe_slug = slugify_vi(body.name)[:60]
    wf_id = f"{body.domain or 'custom'}.{safe_slug}_{uuid4().hex[:6]}"
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    definition = stamp_raw_dataset_grant(p, body.definition)
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, created_at, updated_at, tenant_id, "
            "owner_sub, visibility) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (wf_id, body.name, body.description, "1.0.0", body.domain,
             body.owner_role, store._json(definition), "draft", p.username, now, now,
             tenant_id,
             # R-22: ownership is the PRIMARY mutation control on the lifecycle verbs
             # (_workflows_lifecycle_state.can_write). Stamping it here is what makes
             # "only the owner may deprecate/transfer this" true for new rows; rows
             # created before this task fall back to created_by (see that module).
             p.username, "personal"))
    return {"id": wf_id, "name": body.name, "status": "draft"}


@router.put("/{wf_id}")
async def update_workflow(wf_id: str, body: WorkflowUpdateBody, p: Principal = Depends(
        require_lifecycle_permission("workflow.edit"))) -> dict:
    store = _get_store()
    # IR-L7: PUT was permission-gated + tenant-scoped but NOT owner-scoped, so a
    # colleague could rename someone else's process. ``load_for_write`` is the same
    # check every other lifecycle verb uses (404 in your own tenant before any 403).
    from ._workflows_lifecycle_state import WorkflowNotFound, load_for_write
    try:
        load_for_write(store, tenant_of(p), wf_id, actor_sub=p.username, is_admin=p.is_admin)
    except (WorkflowNotFound, PermissionError) as exc:
        mine = not isinstance(exc, WorkflowNotFound)
        raise workflow_problem(
            "PERMISSION_DENIED" if mine else "WORKFLOW_NOT_FOUND",
            detail=str(exc) if mine else f"Không tìm thấy quy trình {wf_id}",
            scope="workflow", resource_id=wf_id) from None
    # O-3: the ONE owner verb (``_workflow_owner``, shared with /teach/*/activate).
    if body.worker_id is not None:
        assign_workflow_owner(wf_id, body.worker_id, p, tenant_of(p), surface=WORKFLOW_SURFACE)
    sets, params = [], []
    if body.name is not None:
        sets.append("name=%s")
        params.append(body.name)
    if body.description is not None:
        sets.append("description=%s")
        params.append(body.description)
    if body.definition is not None:
        sets.append("definition_json=%s")
        params.append(store._json(stamp_raw_dataset_grant(p, body.definition)))
    if not sets and body.worker_id is None:
        raise workflow_problem(
            "VALIDATION_ERROR", detail="Không có trường nào để cập nhật",
            detail_en="No fields to update", scope="workflow",
            resolution="Cung cấp ít nhất một trường để cập nhật.",
            resolution_en="Provide at least one field to update.")
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    sets.append("updated_at=%s")
    params.append(now)
    params.append(wf_id)
    sql = f"UPDATE workflows SET {', '.join(sets)} WHERE id=%s"
    with store._conn() as c:
        if body.definition is not None:
            locked = store._fetchone(
                c, "SELECT id, status, EXISTS (SELECT 1 FROM workflow_schedules s WHERE "
                "s.workflow_id=workflows.id AND s.enabled=TRUE) AS has_enabled_schedule "
                "FROM workflows WHERE id=%s AND tenant_id=%s FOR UPDATE",
                (wf_id, tenant_of(p)))
            assert_workflow_definition_mutable(store._row(locked), wf_id)
        store._exec(c, sql, tuple(params))
    return {"id": wf_id, "updated": True}


@router.post("/{wf_id}/publish")
@canonical_errors("WORKFLOW_NOT_FOUND", "PERMISSION_DENIED", "RESOURCE_CONFLICT")
async def publish_workflow(
    wf_id: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.publish")),
) -> dict:
    """Publish the live definition as the next immutable version.

    Numbering + the quality gate go through ``workflow_versions.publish_version``
    (the ONE insert path, T-26) — this route used to INSERT with a hardcoded
    ``'1.0.0'``, so publishing twice re-used the same number and "activate" was
    never vN+1 (pin handoff IR-1). ``require_gate`` stays False until the trial
    task can MINT a signature: a present signature is always verified, an absent
    one is not yet mandatory.
    """
    from services.runtime.workflow_versions import PublishRefused, publish_version
    from services.runtime.migrations.workflow_owner_backfill import missing_owner_reason  # O-7
    from .errors import workflow_problem
    store = _get_store()
    wf = _load_owned_workflow(store, wf_id, tenant_of(p), json_cols=["definition_json"])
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
    definition = stamp_raw_dataset_grant(p, wf.get("definition", wf.get("definition_json", {})))
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    try:
        with store._conn() as c:
            with c.cursor() as cur:
                out = publish_version(
                    cur, wf_id, definition, published_by=p.username,
                    tenant_id=wf.get("tenant_id") or tenant_of(p))
            store._exec(c, "UPDATE workflows SET status='published', definition_json=%s, "
                         "version=%s, current_version_id=%s, published_at=%s, updated_at=%s "
                         "WHERE id=%s",
                         (store._json(definition), out["version"], out["version_id"],
                          now, now, wf_id))
    except PublishRefused as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT", scope="workflow", resource_id=wf_id,
            detail=f"Publish bị từ chối: {exc.reason}") from exc
    store.audit(event_type="workflow.published", actor=p.username,
                tenant_id=wf.get("tenant_id") or "",
                payload={"workflow_id": wf_id, "version_id": out["version_id"],
                         "version": out["version"],
                         "definition_hash": out["definition_hash"]})
    return {"id": wf_id, "status": "published", "version_id": out["version_id"],
            "version": out["version"]}

def _assert_owned(store, wf_id: str, tenant_id: str) -> None:
    """404 unless the workflow exists AND belongs to ``tenant_id``.

    Used by sub-resource endpoints (versions, schedule, delete) so a caller can
    only touch sub-resources of a workflow their tenant owns — no cross-tenant
    read/write, no existence leak. ``tenant_id`` is bound as TEXT."""
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT id FROM workflows WHERE id=%s AND tenant_id=%s", (wf_id, tenant_id))
    if not row:
        from .errors import workflow_problem
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail=f"Không tìm thấy quy trình {wf_id}",
            detail_en=f"Workflow {wf_id} not found",
            resolution="Kiểm tra lại mã quy trình hoặc tải lại danh sách quy trình.",
            resolution_en="Check the workflow ID or reload the workflow list.",
            scope="workflow", resource_id=wf_id,
        )


# T-28: the lifecycle verbs (versions get/diff/restore, deprecate, archive,
# unarchive, transfer, clone, DELETE) live in ONE module because they are ONE state
# machine — and this file sits at its legacy LOC ceiling. Mounted into THIS router
# so they register under the same /workflows prefix with no app.py edit; the three
# handlers moved out of this file are re-exported below so
# ``routes_workflows.<symbol>`` keeps resolving for existing callers/tests.
from ._workflows_lifecycle_routes import (  # noqa: E402
    router as _lifecycle_router,
    clone_workflow, delete_workflow, list_workflow_versions,  # noqa: F401
    ArchiveBody, DeprecateBody, RestoreBody, TransferBody, UnarchiveBody,  # noqa: F401
    archive_workflow_route, deprecate_workflow_route, diff_workflow_versions,  # noqa: F401
    get_workflow_version, restore_workflow_version, transfer_workflow_route,  # noqa: F401
    unarchive_workflow_route,  # noqa: F401
)

router.include_router(_lifecycle_router)


from .routes_workflows_schedule import (  # noqa: F401,E402 — re-exported after the TD-0041 schedule split so services.api.routes_workflows.<symbol> keeps resolving
    create_schedule, preview_schedule_dates, get_schedule, update_schedule, delete_schedule,
    ScheduleCreateBody, ScheduleUpdateBody, SchedulePreviewBody,
    _reconcile_temporal_mode_change, _validate_cron,
    _invalid_schedule_error, _invalid_natural_language_schedule_error, _schedule_engine_unavailable_error,
)
