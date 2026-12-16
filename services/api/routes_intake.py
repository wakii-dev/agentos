"""Phase 4/6 — Structured intake API (the teams/new "Cổng vào" back door).

Spec: ``docs/specs/teams-new-intake-mapping-layer.html`` (R-01 deterministic
builder, R-04 validate gate, R-06 per-op sample dry-run, R-09 IntakeSpec SoT, R-10
golden-fixture verify).

Pipeline: ``doc → extract_intake → map_intake → (user-confirmed overrides) →
DETERMINISTIC build → contract_validate → runnable WorkflowDefinition``. The LLM
NEVER composes the graph (R-01); it only fills the fixed IntakeSchema.

ADDITIVE + behind the per-tenant ``intake.structured`` flag (404 when OFF —
mirrors ``teams.publish_gate``), leaving every existing analyze→propose→activate
path untouched. Endpoints (``/teach/{session_id}/intake*``): ``POST /intake``
(extract+map+persist), ``POST /intake/confirm`` (merge overrides+build), ``GET
/intake`` (restore SoT), ``POST /intake/sample-columns`` (detect columns), ``POST
/intake/dry-run`` (R-06 per-op dry-run + R-10 golden diff). Heavy lifting lives in
``services.runtime.ai.intake_*`` + ``_intake_{helpers,sampling,dry_run,golden}`` (thin lane)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from .auth import Principal, current_principal
from ._intake_capability_request import (
    file_capability_requests as _file_capability_requests,
)
from ._intake_column_gate import (
    apply_column_gate as _apply_column_gate,
    ground_columns as _ground_columns,
    known_sample_columns as _known_sample_columns,
    sample_sheets_by_source,
)
from ._intake_helpers import (
    parse_uploaded_doc as _parse_uploaded_doc,  # noqa: F401 - re-exported for tests
    readiness_checklist as _readiness_checklist,
    resolve_session_source as _resolve_session_source,
    session_source_text as _session_source_text,  # noqa: F401 - re-exported for tests
    user_facing_readiness as _user_facing_readiness,
)
from ._intake_routes_helpers import (
    _INTAKE_SPEC_KEY,
    IntakeBody,
    IntakeConfirmBody,
    persist_intake_if_sample_unchanged,
    _intake_structured_enabled,  # noqa: F401 - re-exported for tests/back-compat
    _require_intake_session,
)
from ._intake_routes_read import read_router
from ._intake_routes_dry_run import dry_run_router, intake_dry_run  # noqa: F401 - compat
from ._intake_test_inputs import test_input_router
from ._teams_helpers import (
    _emit_sse,
    _record_audit,
)

logger = logging.getLogger("agentos.api.routes_intake")

router = APIRouter(prefix="/teach", tags=["teach-intake"])

# Read-side handlers (GET /intake, POST /intake/sample-columns) live in
# ._intake_routes_read; sub-routers keep this route in the thin lane. Mounting
# the sub-router keeps the public paths UNCHANGED (same /teach prefix + tags).
router.include_router(read_router)
router.include_router(test_input_router)
router.include_router(dry_run_router)


def _extract_failure_status(error_code: object) -> int:
    """TD-0158: a DETERMINISTIC client-side refusal — a schema-invalid extraction or a strict-redaction policy refusal — is 422 (the same input will always fail, so a retry is pointless); only a genuine upstream outage (``LLM_UNAVAILABLE``) or an unclassified extract failure stays 503 (retryable)."""
    return 422 if error_code in ("INVALID_INTAKE_OUTPUT", "REDACTION_FAILED", "INPUT_BLOCKED") else 503


# ── 1. POST /{session_id}/intake — extract + map + persist ────────────────────


@router.post("/{session_id}/intake")
async def run_intake(
    session_id: str, body: IntakeBody, p: Principal = Depends(current_principal)
) -> dict:
    """R-01/R-02/R-09: extract a structured IntakeSchema (``extract_intake`` — the LLM
    fills the fixed schema, never composes a graph) then DETERMINISTICALLY ``map_intake``;
    persist the IntakeSpec (editable SoT) + return ``{intake, mapped, readiness}``.
    Behind the ``intake.structured`` flag (404 when OFF)."""
    tenant_id, store, sess = _require_intake_session(session_id, p)

    # to_thread: session resolution may download + parse the durable uploaded doc.
    request_doc = (body.doc or "").strip()
    source = None if request_doc else await asyncio.to_thread(_resolve_session_source, sess)
    doc = request_doc or (source.text if source else "")
    if not doc:
        raise HTTPException(
            400, "no source text — provide 'doc' or upload a requirement first"
        )

    from .config import llm_mock_enabled
    from services.runtime.ai.intake_extractor import extract_intake

    extract = await asyncio.to_thread(
        extract_intake,
        doc,
        tenant_id=tenant_id,
        mock=llm_mock_enabled(None),
        locale=body.locale or "vi",
    )
    if not extract.get("ok"):
        # Fail-loud on a schema-invalid extraction or an unavailable LLM (R-01).
        error_code = extract.get("error", "EXTRACT_FAILED")
        status_code = _extract_failure_status(error_code)
        validation_errors = extract.get("validation_errors", [])
        validation_message = validation_errors[0] if validation_errors else None
        raise HTTPException(
            status_code,
            {
                "error": error_code,
                "message": extract.get("message")
                or extract.get("message_vi")
                or validation_message
                or "Không trích xuất được yêu cầu thành cấu trúc.",
                "validation_errors": validation_errors,
            },
        )

    intake = (extract.get("data") or {}).get("intake") or {}

    # teams-unified-flow B2 (generic, use-case agnostic): if the extraction has ≥2 producer
    # sources but no join/merge step, PREPEND a proposed fan-in step so the report doesn't
    # silently use one source. It persists into the intake spec + shows in the op-chain editor
    # (the user confirms the non-obvious key); map_intake below then sees the fan-in.
    from services.runtime.ai.intake_schema import ensure_fan_in
    ensure_fan_in(intake)

    from services.runtime.ai.intake_mapper import map_intake

    try:
        mapped = (await asyncio.to_thread(map_intake, intake, tenant_id=tenant_id)).as_dict()
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, {"error": "MAP_FAILED", "message": str(exc)})

    readiness = dict(mapped.get("readiness") or {})

    previous_spec = sess.get(_INTAKE_SPEC_KEY)
    spec = {
        "intake": intake,
        "mapped": mapped,
        "overrides": {},
        "definition": None,
        "readiness": readiness,
        # Carry forward any columns the user already sampled (POST /sample-columns) so the
        # ALWAYS-ON column-fidelity gate (P0-A) can judge the freshly-mapped chain.
        "sample_columns": previous_spec.get("sample_columns")
        if isinstance(previous_spec, dict) else None,
        "source_samples": previous_spec.get("source_samples")
        if isinstance(previous_spec, dict) else None,
        "source_sample_revision": previous_spec.get("source_sample_revision", 0)
        if isinstance(previous_spec, dict) else 0,
    }
    # P0-A column-fidelity gate (ALWAYS-ON, no flag): when sample columns ARE known, a
    # chain referencing a column absent from the real header is forced NOT-ready with the
    # phantom columns NAMED — never "ready/blocking:0" that only crashes at run time.
    readiness = _apply_column_gate(readiness, spec)
    spec["readiness"] = readiness
    updates: dict[str, Any] = {_INTAKE_SPEC_KEY: spec}
    if source is not None:
        updates["intake_source"] = source.provenance()
    persist_intake_if_sample_unchanged(
        store, session_id, tenant_id, spec["source_sample_revision"], spec,
        {k: v for k, v in updates.items() if k != _INTAKE_SPEC_KEY},
    )

    # R-07 map-or-refuse → notify dev: when the deterministic mapper routed a verb/source
    # to ``unmapped[]`` (the engine cannot build it today), file a capability request in the
    # existing review queue + notify the dev team over FPT Chat, and surface a user-facing
    # tracking reference. Idempotent per session (the same needs_capability is filed once),
    # and FAIL-SAFE — a notify/file error never breaks this response (the helper swallows
    # its own external errors; this boundary try also guards against any unexpected fault so
    # the intake response is ALWAYS returned, capability escalation being best-effort).
    capability_request: dict | None = None
    try:
        capability_request = await asyncio.to_thread(
            _file_capability_requests,
            tenant_id=tenant_id,
            session_id=session_id,
            unmapped=mapped.get("unmapped"),
            proposed_by=f"intake:{p.username}",
            store=store,
            session=store.get(session_id) or {},
        )
    except Exception:  # noqa: BLE001 - escalation is best-effort; never break the intake
        logger.warning("capability request escalation failed (non-blocking)", exc_info=True)

    _record_audit(
        tenant_id, session_id, p, action="intake.extract_map", phase="intake",
        after_state={"sources": len(intake.get("sources") or []),
                     "transforms": len(intake.get("transforms") or []),
                     "readiness_ok": bool(readiness.get("ok")),
                     "unmapped": len(mapped.get("unmapped") or []),
                     "capability_ref": (capability_request or {}).get("ref")},
    )
    _emit_sse(session_id, "phase_complete", {"phase": "intake", "session_id": session_id})

    data: dict[str, Any] = {"intake": intake, "mapped": mapped, "readiness": readiness}
    if capability_request is not None:
        # The FE renders ``message_vi`` ("đã gửi yêu cầu cho đội phát triển #REF") next to
        # the unmapped seeds so the operator knows the gap was escalated to the dev team.
        data["capability_request"] = capability_request
    return {"ok": True, "data": data}


# ── 2. POST /{session_id}/intake/confirm — merge overrides + build + persist ──


@router.post("/{session_id}/intake/confirm")
async def confirm_intake(
    session_id: str, body: IntakeConfirmBody, p: Principal = Depends(current_principal)
) -> dict:
    """R-01/R-04/R-09: merge the user's confirmed overrides (the authoritative SoT,
    R-03), DETERMINISTICALLY build the WorkflowDefinition, run the contract gate,
    persist + return it. On success the buildable definition is persisted + the R-04
    readiness checklist attached; on a build/contract refusal the issues are returned
    (HTTP 200 — a refusal is a normal outcome, NOT a 500). Behind the flag."""
    tenant_id, store, sess = _require_intake_session(session_id, p)

    spec = sess.get(_INTAKE_SPEC_KEY)
    if not isinstance(spec, dict) or not isinstance(spec.get("intake"), dict):
        raise HTTPException(409, "no intake to confirm — run POST /intake first")

    # The user's edited proposal (round-tripped MappedProposal) is the SoT (R-03); fall back to the persisted one when confirming with no edits.
    intake = body.intake if isinstance(body.intake, dict) else spec["intake"]
    mapped = body.mapped if isinstance(body.mapped, dict) else (spec.get("mapped") or {})
    name = (body.name or "").strip() or (sess.get("name") or "").strip() or "Đội intake"

    # P0-C / RC-1 / RC-2: ground Excel-LETTER + fuzzy column-NAME refs to the REAL sampled
    # header by POSITION/fuzzy-match BEFORE the build (the SAME ``ground_columns`` helper the
    # dry-run uses, so confirm + dry-run can never disagree), so ``derive 'AF & B'`` /
    # ``'Số HĐ Đỏ'`` / ``group by ['A','C',…]`` bind to the real Vietnamese columns instead of
    # building a phantom-column chain (no-op without a sample). An AMBIGUOUS ref is captured
    # in ``_ground_issues`` and folded into the build refusal below (fail-loud, RC-2).
    grounded_intake, _ground_issues = _ground_columns(intake, _known_sample_columns(spec))
    intake = grounded_intake or intake

    # Build the WorkflowDefinition from the user's (grounded) intake via the generic
    # deterministic builder. Correctness comes from the user editing the auto-proposed team
    # via the per-skill Đặc tả form + dry-run/golden-gate, NOT a per-case composer (arch-conformance §1).
    from services.runtime.ai.intake_builder import build_from_mapped

    try:
        result = await asyncio.to_thread(
            build_from_mapped, intake, mapped, tenant_id=tenant_id, name=name,
            analysis=sess.get("analysis"), source_sheets=sample_sheets_by_source(spec),
        )
    except ValueError as exc:
        # blank tenant_id/name is a caller bug — surface as a 400, not a 500.
        raise HTTPException(400, {"error": "BUILD_ARG_INVALID", "message": str(exc)})

    # Typed RESOLVABLE gaps degraded to a DRAFT (spec intake-resolvable-inputs): a
    # source_choice (ambiguous branch source) or op_param (incomplete union). A draft WITH
    # unresolved is still ok=True (HTTP 200) — the FE surfaces + resolves them, activation
    # blocked until empty (R-5). Captured BEFORE the _ground_issues reassignment so it is
    # persisted + returned regardless of a subsequent ambiguous-column fail-loud refusal.
    built_unresolved = list(result.get("unresolved") or [])

    # RC-2 fail-loud: an AMBIGUOUS column ref (matches ≥2 real columns) is a refusal even if
    # the build otherwise succeeds — never silently pick one. Prepend the named issues.
    if _ground_issues:
        result = {"ok": False, "issues": [*_ground_issues, *(result.get("issues") or [])],
                  "unresolved": built_unresolved}

    overrides = body.overrides or {}
    if body.mapped is not None or body.intake is not None:
        # Record WHAT the user confirmed so a re-open restores the edited SoT (R-09).
        overrides = {**overrides, "confirmed": True}

    # Persist (possibly edited) intake+mapped+overrides regardless of build outcome — re-open restores the user's locked choices (R-09); definition+readiness only on success.
    new_spec: dict[str, Any] = {
        "intake": intake,
        "mapped": mapped,
        "overrides": overrides,
        "definition": None,
        "readiness": dict((spec.get("mapped") or {}).get("readiness") or {}),
    }

    # P0-A: carry the user's sampled columns into the gate-spec view (survives confirm).
    new_spec["sample_columns"] = (spec.get("sample_columns")
                                  if isinstance(spec.get("sample_columns"), dict) else None)
    new_spec["test_inputs"] = spec.get("test_inputs") if isinstance(spec.get("test_inputs"), dict) else {}
    new_spec["source_samples"] = spec.get("source_samples") if isinstance(spec.get("source_samples"), dict) else {}
    new_spec["source_sample_revision"] = spec.get("source_sample_revision", 0)
    # Persist the RESOLVABLE gaps so GET /intake restores them on resume (spec intake-
    # resolvable-inputs R-4) — a draft is re-openable with its pending source_choice/op_param.
    new_spec["unresolved"] = built_unresolved

    if not result.get("ok"):
        issues = result.get("issues") or []
        refusal = {"ok": False, "issues": list(issues)}
        # ALWAYS-ON column gate: even on a build refusal, name any phantom columns so the
        # user fixes both the missing-param AND the wrong-column issues together.
        gated = _apply_column_gate(refusal, {**new_spec, "definition": None})
        # Structured per-op issues (same gates as /intake — no drift) so the op-chain editor
        # COLORS the exact incomplete step after a live edit-then-reload too, not just on the
        # first map. Persisted into the readiness so GET /intake re-hydrates it.
        from services.runtime.ai._intake_build_parts import transform_param_op_issues
        gated["op_issues"] = transform_param_op_issues(intake, mapped)
        new_spec["readiness"] = gated
        persist_intake_if_sample_unchanged(
            store, session_id, tenant_id, spec.get("source_sample_revision", 0), new_spec,
        )
        _record_audit(
            tenant_id, session_id, p, action="intake.confirm_refused", phase="intake",
            after_state={"issues": len(gated.get("issues") or [])},
        )
        return {"ok": True, "data": {"built": False, "issues": gated.get("issues") or [],
                                     "op_issues": gated.get("op_issues") or [],
                                     "unresolved": built_unresolved,
                                     # SoT: echo the persisted (grounded) intake so the FE
                                     # re-syncs its working copy from the server even on a
                                     # refusal — no stale client copy can later overwrite it.
                                     "intake": intake}}

    definition = result["definition"]
    # P0-A: thread the REAL sampled header into the contract checklist so a present-but-
    # absent column surfaces as a BLOCKING COLUMN_NOT_IN_SAMPLE issue (the contract gate
    # used to defer that to a dry-run a fetch team never runs).
    known_cols = _known_sample_columns(new_spec)  # imported at module top (RC-1 grounding)
    # Issue-1: scrub the technical ``where`` (op/skill id path) off readiness; persist it too.
    readiness = _user_facing_readiness(_readiness_checklist(definition, known_cols))
    new_spec["definition"] = definition
    # Belt-and-braces: the string-form blocker (idempotent vs the structured one above) so
    # the FE's bare-string readiness path ALSO shows the named phantom columns.
    readiness = _apply_column_gate(readiness, new_spec)
    new_spec["readiness"] = readiness

    # Root-cause wiring: an intake-built definition must become DIRECTLY activatable.
    # ``/activate`` reads current_graph + skill_specs + team_proposal (none of which the
    # intake flow set before), so without this an intake team could be dry-run but never
    # activated AS BUILT (activate 409'd NO_GRAPH; the FE fell through to propose which
    # re-ran the LLM and discarded the deterministic definition). Persist the three
    # activate inputs from the definition + the propose input-hash so the cached-propose
    # short-circuit returns THIS graph instead of regenerating. See _intake_activate_bridge.
    from ._intake_activate_bridge import (
        preserve_trial_status_if_unchanged,
        session_blobs_from_definition,
    )
    from services.api.routes_teams import _analysis_input_hash

    activate_blobs = session_blobs_from_definition(
        definition, analysis_hash=_analysis_input_hash(sess.get("analysis")),
    )
    # RC publish-gate boundary: session_blobs resets trial_status to {} so a CHANGED build
    # never inherits a stale green; an IDENTICAL re-confirm (the deterministic builder re-emits
    # the SAME chain — the wizard's intake-build step after a green dry-run) must NOT
    # wipe the dry-run's Mode-B verdict, else the publish gate falsely demands a re-run.
    preserve_trial_status_if_unchanged(
        activate_blobs, spec.get("definition"), definition, sess.get("trial_status"),
    )
    persist_intake_if_sample_unchanged(
        store, session_id, tenant_id, spec.get("source_sample_revision", 0),
        new_spec, activate_blobs,
    )
    _record_audit(
        tenant_id, session_id, p, action="intake.confirm_built", phase="intake",
        after_state={"workflow_id": definition.get("id"),
                     "steps": len(definition.get("steps") or []),
                     "readiness_ok": bool(readiness.get("ok"))},
    )
    # Only a genuine, user-initiated build emits the advance signal. The FE SSE listener
    # treats ``phase_complete{intake_confirm}`` as "team built → advance to Propose"; a
    # non-build confirm (op-param edit, dry-run prep, source-kind change) still builds +
    # persists the definition above, but must NOT trip that auto-advance — otherwise a
    # config/dry-run on an already-buildable intake yanks the user (and any cross-tab
    # session) forward without them clicking "Dựng đội".
    if body.build_intent:
        _emit_sse(
            session_id, "phase_complete",
            {"phase": "intake_confirm", "session_id": session_id},
        )

    return {
        "ok": True,
        "data": {"built": True, "definition": definition, "readiness": readiness,
                 "unresolved": built_unresolved,
                 # SoT: echo the persisted (grounded) intake so the FE adopts the server's
                 # authoritative op-chain after every confirm — this is the single source of
                 # truth; the FE never keeps a divergent copy that could overwrite it.
                 "intake": intake},
    }
