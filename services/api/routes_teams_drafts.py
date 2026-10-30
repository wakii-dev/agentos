"""Team draft lifecycle — list / detail / meta / delete (/teach[/{session_id}]).

Split out of routes_teams.py (code-health 400-LOC guardrail). The draft CRUD
surface + its read-time helpers (``_draft_summary`` list projection,
``_hydrate_recording_bindings`` F-31 reconciliation, ``_active_domain_slugs``
domain-override validation). Shared session helpers from ``_teams_helpers``;
gate/flag bits from ``_teams_gates``. Its router is included in ``app.py`` exactly
like routes_teams_directives.
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .auth import Principal, current_principal, require_permission
from ._teams_gates import _intake_structured_enabled_flag, _publish_gate_enabled
from ._teams_helpers import (
    _get_tenant_id,
    _get_store,
    _require_session,
)
from ._teach_activation_extras import TYPED_KEYS as TYPED_FORM_KEYS
from ._teach_activation_extras import FormDraftInvalid, merge_form_draft
from .teams_draft_read_helpers import compute_skill_input_columns, uploaded_samples_projection
from .routes_teams_draft_delete import delete_router
from .routes_teach_events import bind_teach_door
from .teams_session_store import DraftVersionStale

logger = logging.getLogger("agentos.api.routes_teams")
# ``bind_teach_door``: the ``X-AgentOS-Door`` of this request stamps the session
# events its writes produce (spec teach-recorded-workflow-e2e D-13).
router = APIRouter(prefix="/teach", tags=["teach"], dependencies=[Depends(bind_teach_door)])


# ── 1b. Drafts: list / detail / meta / delete ───────────────────────────────

def _draft_summary(sess: dict) -> dict:
    """Lightweight list item — never leaks the full analysis/graph payload."""
    proposal = sess.get("team_proposal") or {}
    skills = proposal.get("skills") or []
    return {
        "session_id": sess.get("session_id"),
        "name": sess.get("name"),
        "phase": sess.get("phase") or "recruit",
        "status": sess.get("status") or "draft",
        "skill_count": len(skills),
        "updated_at": sess.get("updated_at"),
    }


@router.get("")
async def list_drafts(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
    p: Principal = Depends(require_permission("teams.list")),
    mine: int = Query(0, ge=0, le=1),
) -> dict:
    """R-03: the caller's own team drafts within their tenant, newest first.

    Phase-1 pagination: keeps the ``{ok, ...}`` wrapper but NESTS the paginated
    fields → ``{ok:true, data:[...], page, page_size, total}``. The tenant + owner
    predicate scopes BOTH the COUNT (``total``) and the page slice in
    ``list_by_owner`` (backend-agnostic across the in-memory + psql stores)."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    offset = (page - 1) * page_size
    # Admin (platform.admin) sees ALL team drafts across every tenant + owner
    # (test/debug); a non-admin sees ONLY their own (tenant + owner scoped).
    # ``mine=1`` (Cowork "phiên của tôi", D-13) is the owner filter even for an admin.
    # Compared to 1 (not truthiness): a direct call (the v2 facade) leaves the Query default.
    if p.is_admin and mine != 1:
        rows, total = store.list_all(limit=page_size, offset=offset)
    else:
        rows, total = store.list_by_owner(tenant_id, p.username, limit=page_size, offset=offset)
    summaries = [_draft_summary(s) for s in rows]

    # Enrich activated teams with workflows.name (single source of truth for the
    # published workflow display name — the same human name shown on Runs and the
    # Workflows catalog). Draft-only (not-yet-activated) teams keep their session
    # name. One batched query; absent ids keep their fallback name.
    # NOTE: the ``workflows`` table is owned by the RUNTIME store (app.get_store),
    # NOT the TeamsSessionStore that _get_store() returns here — so resolve it
    # explicitly (import inline to avoid a module-load import cycle).
    activated_ids = [s["session_id"] for s in summaries
                     if s.get("status") == "activated" and s.get("session_id")]
    if activated_ids:
        from .app import get_store as _get_runs_store
        wf_names = _get_runs_store().workflow_names_by_session(activated_ids)
        for s in summaries:
            new_name = wf_names.get(s.get("session_id"))
            if new_name:
                s["name"] = new_name

    return {"ok": True, "data": summaries,
            "page": page, "page_size": page_size, "total": total}


def _hydrate_recording_bindings(team_proposal: dict | None, *, team_session_id: str | None = None,
                                tenant_id: str | None = None) -> None:
    """Read-time: stamp each proposal skill's ``config_draft.recording_id`` (+ ``access_method``)
    from the authoritative source.

    D4 recording-first: when ``team_session_id`` is provided, resolve from
    ``workflow_session_bindings`` (draft scope) FIRST — this is per-team-session and
    avoids cross-team leak. Falls back to ``skills.config_json`` (global) when no
    draft-scoped binding exists (backward compat for old sessions without D4 bindings).

    The team_proposal is a snapshot frozen at propose time. A recording taught afterwards is
    written to ``workers.config_json`` (PUT /workers/{id}/config) and never back into that
    snapshot — so resume/reload would show a just-taught skill as "needs teaching" (the upload
    form) even though the binding exists. We reconcile here so the proposal the wizard reads
    reflects the one source of truth. Mutates ``team_proposal`` in place; the change is NOT
    persisted (pure read-time hydration). Best-effort: a query failure must never break resume."""
    if not team_proposal:
        return
    skills = team_proposal.get("skills")
    if not isinstance(skills, list) or not skills:
        return
    ids = [a.get("id") for a in skills if isinstance(a, dict) and a.get("id")]
    if not ids:
        return
    from .app import get_store as _get_skills_store
    try:
        st = _get_skills_store()

        # D4: try draft-scoped bindings first (per-team-session, no cross-team leak).
        scoped_recs: dict[str, str] = {}  # {skill_id: recording_id}
        if team_session_id:
            with st._conn() as c:
                for aid in ids:
                    if tenant_id:
                        row = st._fetchone(
                            c,
                            "SELECT recording_id FROM workflow_session_bindings "
                            "WHERE tenant_id = ? AND team_session_id = ? AND worker_id = ? "
                            "AND scope = 'draft' ORDER BY bound_at DESC LIMIT 1",
                            (tenant_id, team_session_id, aid),
                        )
                    else:
                        row = st._fetchone(
                            c,
                            "SELECT recording_id FROM workflow_session_bindings "
                            "WHERE team_session_id = ? AND worker_id = ? AND scope = 'draft' "
                            "ORDER BY bound_at DESC LIMIT 1",
                            (team_session_id, aid),
                        )
                    if row and row.get("recording_id"):
                        scoped_recs[aid] = row["recording_id"]

        # Fallback: global workers.config_json for skills not resolved via scope.
        unresolved_ids = [aid for aid in ids if aid not in scoped_recs]
        cfg_by_id: dict[str, dict] = {}
        if unresolved_ids:
            placeholders = ",".join(["%s"] * len(unresolved_ids))
            with st._conn() as c:
                rows = st._fetchall(
                    c, f"SELECT worker_id, config_json FROM workers WHERE worker_id IN ({placeholders})",
                    tuple(unresolved_ids),
                )
            for r in rows:
                r = dict(r)
                cj = r.get("config_json")
                if isinstance(cj, str):
                    try:
                        cj = json.loads(cj)
                    except (ValueError, TypeError):
                        cj = {}
                # Keyed by the ROSTER id the SELECT above returns (``workers.worker_id``);
                # reading ``skill_id`` here silently yielded None for every row, so the
                # global fallback never resolved a recording (silent-wrong at the
                # node↔roster boundary).
                cfg_by_id[r.get("worker_id")] = cj if isinstance(cj, dict) else {}
    except Exception:  # noqa: BLE001 — hydration is best-effort; never break resume
        logger.warning("recording-binding hydration failed for session proposal", exc_info=True)
        return

    for a in skills:
        if not isinstance(a, dict):
            continue
        aid = a.get("id")

        # D4: prefer draft-scoped recording_id (per-team-session).
        if aid and aid in scoped_recs:
            cd = a.get("config_draft")
            if not isinstance(cd, dict):
                cd = {}
                a["config_draft"] = cd
            cd["recording_id"] = scoped_recs[aid]
            cd["access_method"] = "browser_recording"
            continue

        # Fallback: global skills.config_json.
        cj = cfg_by_id.get(aid)
        rid = cj.get("recording_id") if cj else None
        if not rid:
            continue
        cd = a.get("config_draft")
        if not isinstance(cd, dict):
            cd = {}
            a["config_draft"] = cd
        cd["recording_id"] = rid
        am = cj.get("access_method")
        if am:
            cd["access_method"] = am



@router.get("/{session_id}")
async def get_draft(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """R-04/R-07: full session state for rehydrating the wizard on resume.

    platform.admin may VIEW any draft cross-tenant for oversight (parity with the
    drafts list_all + the runs/workflows surfaces); a non-admin stays owner-scoped.
    """
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    # D-13: read the sync counters BEFORE the blob — the state handed back is then at
    # least as new as ``last_event_seq`` (a replay from it may repeat, never skip).
    sync = store.sync_state(session_id)
    sess = _require_session(session_id, tenant_id, store, actor=p.username, is_admin=p.is_admin)
    team_proposal = sess.get("team_proposal")
    # F-31 / bug 2.3: the badge ("Đề xuất") reads config_draft.recording_id while the
    # detail ("Đặc tả") reads the embedded op's params.recording_id. Stamping ONLY
    # config_draft (the old _hydrate_recording_bindings) left the op on its
    # rec_pending_* sentinel → badge "Đã dạy" vs detail "Cần dạy" (split source).
    # Resolve BOTH from the SAME authoritative binding via the shared resolver (hydrate
    # config_draft + rewrite the op — the EXACT mechanism build/trial use), so every
    # surface reads one source (teams-wizard INV-2). Read-time only, never persisted.
    from ._teams_trial_binding import bind_recordings_into_proposal
    bind_recordings_into_proposal(
        team_proposal,
        team_session_id=session_id,
        tenant_id=tenant_id,
        reconcile_provisional=False,
    )
    # Domain-override: fold the persisted override into the analysis blob the FE reads,
    # so a resumed draft shows the corrected domain (the FE mapper reads domain_detected)
    # without a second field. analysis stays the single domain SoT for the wizard.
    analysis = sess.get("analysis")
    override = sess.get("domain_override")
    if override and isinstance(analysis, dict):
        analysis = {**analysis, "domain_detected": override}
    from services.runtime.ai.rule_coverage import evaluate_rule_coverage
    from ._teams_contract import _build_definition_for_validation
    current_definition, _ = _build_definition_for_validation(sess, tenant_id)
    rule_coverage = evaluate_rule_coverage(
        analysis, sess.get("skill_specs"), current_definition,
    )
    # T-1.3b (AC-2.1): the persisted chat transcript hydrates the chat dock on
    # resume/F5 — the 50 most recent rows in the contract projection. Best-effort:
    # a chat-store read failure must never break resume of the wizard itself
    # (same fail-soft policy as _hydrate_recording_bindings above).
    try:
        from .routes_teams_chat import chat_history_projection
        chat_history = chat_history_projection(session_id, tenant_id)
    except Exception:  # noqa: BLE001 — hydration is best-effort; never break resume
        logger.warning("chat-history hydration failed for session %s", session_id, exc_info=True)
        chat_history = []
    return {"ok": True, "data": {
        "session_id": sess.get("session_id"),
        "name": sess.get("name"),
        "phase": sess.get("phase") or "recruit",
        "status": sess.get("status") or "draft",
        # D-13: optimistic version for PATCH + the event seq this state already folds in.
        "draft_version": sync[0] if sync else 0,
        "last_event_seq": sync[1] if sync else 0,
        "analysis": analysis,
        "rule_coverage": rule_coverage,
        # R-1/R-4 (async analyze): lifecycle separate from draft ``status``. "failed" carries
        # analysis_error {code,message_vi} (toast) + analysis_error_canonical (TD-0044 banner).
        "analyze_status": sess.get("analyze_status"),
        "analysis_error": sess.get("analysis_error"),
        "analysis_error_canonical": sess.get("analysis_error_canonical"),
        "team_proposal": team_proposal,
        "current_graph": sess.get("current_graph"),
        "activation": sess.get("activation"),
        "activation_pending": sess.get("activation_pending"),  # #1585: held at tested
        # B1/B2: trial results + Phase-5 form draft persist server-side so they
        # survive resume (were client-only, lost after the sessionStorage TTL).
        "trial_results": sess.get("trial_results") or [],
        # R-11/R-13: the persisted per-mode trial verdict {latest, mode_a, mode_b}
        # so the FE publish gate hydrates the SAME honest state the activate gate
        # reads — never inferred from row tags (which can't tell Mode A from Mode B).
        "trial_status": sess.get("trial_status") or {},
        # R-13: whether THIS tenant enforces the publish gate — the FE blocks the
        # activate button only when activate would actually 409, so the two gates
        # stay in lock-step (opt-in back-compat: flag OFF keeps one-click publish).
        "publish_gate_enabled": _publish_gate_enabled(tenant_id),
        # Phase 5 (intake): whether the structured-intake "Cổng vào" front door is ON
        # for THIS tenant — the FE mounts the IntakePanel only when true (additive;
        # absent/false leaves the established wizard untouched). Resolved through the
        # intake router's flag helper (its single owner) so the detail bit and the
        # 404-when-OFF endpoint gate can never drift apart.
        "intake_structured_enabled": _intake_structured_enabled_flag(tenant_id),
        "form_draft": sess.get("form_draft") or {},
        # T-1.3b (AC-2.1): durable transcript — {role, content, ts, phase, turn_id}.
        "chat_history": chat_history,
        # spec intake-column-provenance-picker R-1/R-2: per-skill input columns with
        # provenance (producing skill id/name/op kind) so the picker edit surface can
        # show "sum_DueDebitAmount — from An Khánh (Gộp)" instead of an empty dropdown.
        # Computed deterministically from current_graph + skill_specs; no I/O.
        "skill_input_columns": compute_skill_input_columns(sess),
        # O-5: the sample files the session already holds — {slot, filename, columns}.
        # Reopening a teach session must show the SAME "File mẫu" cards it had (the
        # grounding evidence), and the stable slot lets the Portal recognise a file it
        # already uploaded instead of merging a second one into that slot.
        "uploaded_samples": uploaded_samples_projection(sess),
    }}


class DraftMetaBody(BaseModel):
    name: str | None = None
    phase: str | None = None
    # B2: Phase-5 activation form draft (schedule/departments/notifyOn/supervisor).
    form_draft: dict | None = None
    # Domain-override: the user corrects an LLM mis-detection. Validated against the
    # active Domain SoT (no free text) and persisted as `domain_override` so the
    # activate flow prefers it over analysis.domain_detected. Tenant comes from the
    # JWT (not this body) — the override is allowed user input, not a tenant claim.
    domain: str | None = None
    # D-13: the version the client last read; stale ⇒ 409 ``draft_version_stale``.
    # Omitted = accepted unchecked (pre-spec clients, last write wins).
    draft_version: int | None = Field(default=None, ge=0)


def _active_domain_slugs() -> set[str]:
    """Slugs of ACTIVE domains from the Domain SoT (same source as GET /domains).
    Used to reject a domain-override that is not a real active domain."""
    from ..runtime import domain_registry_store
    return {d["slug"] for d in domain_registry_store.list_domains(active_only=True)}


_ALLOWED_PHASES = {"recruit", "propose", "orchestrate", "trial", "activate"}
# B2 / R-3 (AC-4.1): only these keys are accepted into the persisted form_draft
# (fail-safe — a stray client key never lands in the session blob). ``scheduleMode``
# is the step-5 run-mode enum ('auto'|'manual'); it MUST round-trip so a manual
# selection survives resume (without it the FE hydrates back to the default 'auto').
# B-4 (INV-1): ``timezone`` / ``paramSets`` / ``notifyExtras`` are typed BEFORE activation
# and persisted by the activation door (``_teach_activation_extras``).
_FORM_DRAFT_KEYS = {"schedule", "scheduleMode", "departments", "notifyOn", "supervisor",
                    "workflow_name", *TYPED_FORM_KEYS}
# scheduleMode is a short enum stored inside the JSONB blob (not bound into a typed
# column) — defensively clamp it to the allowed set so a bad client value can't poison
# the resume hydration; an out-of-range value is dropped rather than persisted.
_SCHEDULE_MODE_VALUES = {"auto", "manual"}


@router.patch("/{session_id}")
async def patch_draft_meta(session_id: str, body: DraftMetaBody, p: Principal = Depends(current_principal)) -> dict:
    """R-04: update name and/or current phase as the user progresses."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    updates: dict = {}
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"name": "required"}})
        updates["name"] = name
    if body.phase is not None:
        if body.phase not in _ALLOWED_PHASES:
            raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"phase": "invalid"}})
        updates["phase"] = body.phase
    if body.form_draft is not None:
        # SHALLOW MERGE over the stored draft (sent key replaces, null removes, absent
        # kept — two surfaces write different keys); whitelisted keys only, typed keys
        # validated fail-loud. An out-of-range run mode is dropped from the patch (kept
        # as stored) rather than persisted — it would corrupt resume hydration.
        patch = dict(body.form_draft)
        if patch.get("scheduleMode") not in (None, *_SCHEDULE_MODE_VALUES):
            patch.pop("scheduleMode")
        try:
            updates["form_draft"] = merge_form_draft(sess.get("form_draft"), patch,
                                                     _FORM_DRAFT_KEYS)
        except FormDraftInvalid as exc:
            raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                      "fields": {exc.key: "invalid"}}) from None
    if body.domain is not None:
        domain = body.domain.strip()
        if domain and domain not in _active_domain_slugs():
            # Reject anything that is not an active domain slug — no free text.
            raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"domain": "unknown_domain"}})
        updates["domain_override"] = domain
    try:
        if updates:
            version = store.update(session_id, expect_tenant=tenant_id,
                                   expect_version=body.draft_version, **updates)
        else:
            version = store.draft_version(session_id)
            if body.draft_version is not None and body.draft_version != version:
                raise DraftVersionStale(session_id)
    except DraftVersionStale:
        raise HTTPException(409, "draft_version_stale") from None
    return {"ok": True, "data": {"session_id": session_id, "draft_version": version, **updates}}


router.include_router(delete_router)
