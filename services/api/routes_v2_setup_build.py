"""Portal v2 BFF — setup wizard facade, part 2 (``/v2/setup/*``): the team-build steps
(intake · propose · trial · validate · activate).

Tầng D of ``docs/specs/portal_v2/`` (spec ``portal-v2-bff-facade`` §(b)/§(d)). Split
from ``routes_v2_setup`` for the route LOC budget; SAME contract: COMPOSE-ONLY
passthroughs that mirror the engine wizard sub-paths 1:1, keep ``session_id`` across
steps (teams-wizard-architecture INV-1), forward the engine result verbatim, and never
fork wizard state/logic. Auth mirrors each engine endpoint (default-DENY, spec CR-5).
Routes register WITHOUT ``/api/`` (ingress strips it — rules.md §5.6).
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from .auth import Principal, current_principal
from ._intake_routes_helpers import (
    IntakeBody,
    IntakeConfirmBody,
    _require_intake_session,
)
from .routes_teams import RefineBody
from .routes_teams_activate import ActivateBody
from .routes_teams_trial import TrialBody
from ._v2_setup_contracts import (
    ApplyFixBody,
    BuildFromColumnsBody,
    DeriveBody,
    DescribeColumnsBody,
    missing_example_data,
)

router = APIRouter(prefix="/v2/setup", tags=["portal-v2"])


# ── B1: derive intake FROM DATA (show-me, no-description) ─────────────────────
# spec ``portal-v2-setup-from-data`` §(c) Contract-2: the ONLY HTTP surface for the
# engine E3 producer ``infer_intake_from_example`` (services/runtime/ai/intake_from_example.py,
# delivered by Worker-E / T-E3). This route gates the session (auth mirror — same
# current_principal + tenant/owner + intake flag as the sibling intake routes), then (D↔E
# cách B) resolves the NAMED slots → the engine's pure-data example inputs via the api-layer
# adapter ``_v2_setup_derive`` (which owns the persisted ``sample_columns`` shape) and forwards
# to the engine, returning its Contract-1 (§b) envelope verbatim. The business logic — grounding,
# map_intake, build, golden verify, column scoring — is ALL the engine's (E1/E2/E3); the route
# only adapts the persisted slot shape → pure data. Registered WITHOUT ``/api/`` (ingress strips
# it — rules.md §5.6). Contract-1 carries pure data (no self-referencing URLs), so there is no
# ``/v1→/v2`` rewrite to do (spec R-4 vacuously satisfied).


# ── B0: wizard entry — create MỚI (HANDOFF-E §C, OQ-7) ───────────────────────
# Compose the engine team-creation ENTRY (mounted at /teams) under /v2/setup so the
# v2 UI's "Tạo mới" reaches it without touching /v1. Auth mirrors the engine
# (current_principal; tenant/rate limits enforced inside). SSE forwarded verbatim.

@router.post("/teams/from-requirement")
async def v2_from_requirement(
    request: Request,
    file: UploadFile | None = File(default=None),
    description: str = Form(""),
    name: str = Form(""),
    session_id: str = Form(""),
    p: Principal = Depends(current_principal),
) -> dict:
    """Composes ``POST /teams/from-requirement`` — mint a wizard session + analyze the
    requirement (upload / description). Returns ``session_id`` + analysis (or
    ``status:"analyzing"``). Multipart mirrors the engine field-for-field."""
    from .routes_teams import create_from_requirement

    return await create_from_requirement(
        file=file, description=description, name=name,
        session_id=session_id, request=request, p=p,
    )


@router.get("/teams/{session_id}/stream")
async def v2_teams_stream(
    session_id: str, request: Request, p: Principal = Depends(current_principal)
):
    """Composes ``GET /teams/{id}/stream`` — analyze-progress SSE. Delegates to the
    engine handler verbatim (tenant gate + session-scoped topic are the engine's); the
    ``EventSourceResponse`` is returned as-is."""
    from .routes_teams import stream_events

    return await stream_events(session_id, request, p)


@router.post("/teams/{session_id}/refine")
async def v2_teams_refine(
    session_id: str, body: RefineBody, request: Request,
    p: Principal = Depends(current_principal),
) -> dict:
    """Composes ``POST /teams/{id}/refine`` — chat-refine the analysis."""
    from .routes_teams import refine_analysis

    return await refine_analysis(session_id, body, request, p)


@router.post("/teams/{session_id}/derive")
async def v2_derive_intake(
    session_id: str, body: DeriveBody, p: Principal = Depends(current_principal)
) -> dict:
    """Composes engine E3 ``infer_intake_from_example`` — derive an IntakeSchema + the
    friendly per-output-column "cách tính" table FROM DATA (input + expected samples),
    verified against expected by the deterministic golden engine (spec R-2/R-3/R-4). Used
    at wizard 3.1 (enter step) and 3.2 (re-derive after edit).

    Auth mirrors the sibling intake routes: ``current_principal`` + ``_require_intake_session``
    (tenant/owner gate + the ``intake.structured`` flag, 404 when the door is off). The
    engine's own opt-in flag (``intake.from_example``, default OFF — spec R-8/OQ-2) is
    enforced INSIDE the callable, not here.

    Returns Contract-1 (§b) verbatim under the engine's ``{ok, data}`` envelope (the SAME
    shape the sibling intake routes use). Until Worker-E ships T-E3 the callable is absent →
    503 ``E3_UNAVAILABLE`` (an unmet dependency, like the ``LLM_UNAVAILABLE`` case — NOT a
    wrapper bug); the route itself is already reachable (auth/tenant/flag gates live).

    D↔E boundary (cách B, B=KhoiPD 2026-09-16): the engine takes PURE DATA (columns+samples),
    not a session dict. This route resolves the named slots → the engine's example inputs via
    ``_v2_setup_derive.build_engine_inputs_from_slots`` (an api-layer adapter that owns the
    persisted ``sample_columns`` shape), keeping the runtime engine free of the api blob."""
    tenant_id, _store, sess = _require_intake_session(session_id, p)

    try:
        from services.runtime.ai.intake_from_example import infer_intake_from_example
    except ImportError:
        raise HTTPException(
            503,
            {
                "error": "E3_UNAVAILABLE",
                "message": "Chức năng dựng đội từ dữ liệu chưa sẵn sàng "
                "(engine infer_intake_from_example / T-E3 chưa được giao).",
            },
        )

    from ._v2_setup_derive import build_engine_inputs_from_slots

    # Resolve the named slots → the engine's PURE-DATA example inputs (cách B). The engine
    # then grounds/maps/builds/verifies and returns the complete Contract-1 (map_intake +
    # per-column verify bundled — T-E1..E3). Off-thread: inference + golden verify may block.
    input_columns_samples, expected_columns_samples = build_engine_inputs_from_slots(
        sess, body.input_slots, body.expected_slot,
    )
    result = await asyncio.to_thread(
        infer_intake_from_example,
        input_columns_samples,
        expected_columns_samples,
        [],  # portal_sources — taught-portal show-me is DEFER (spec scope: uploaded samples)
        tenant_id=tenant_id,
        locale=body.locale,
        intake_override=body.intake,  # §c.1: edited-intake verify-only → engine skips LLM
    )
    # Forward the engine envelope VERBATIM ({ok, data, ...}) — do NOT re-wrap (a double
    # ``{ok:True, data:result}`` would mask an engine ``ok:False`` as success). Compose-only.
    return result


@router.post("/teams/{session_id}/describe-columns")
async def v2_describe_columns(
    session_id: str, body: DescribeColumnsBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """T-B5: compose pass-1 column descriptions from persisted upload slots."""
    tenant_id, store, sess = _require_intake_session(session_id, p)
    from ._v2_setup_derive import build_engine_inputs_from_slots
    from services.runtime.ai.intake_from_columns import describe_columns_from_example

    inputs, expected = build_engine_inputs_from_slots(
        sess, body.input_slots, body.expected_slot,
    )
    if missing := missing_example_data(inputs, expected):
        return missing
    result = await asyncio.to_thread(
        describe_columns_from_example, inputs, expected, [],
        tenant_id=tenant_id, locale=body.locale,
    )
    data = result.get("data") if isinstance(result, dict) else None
    if result.get("ok") and isinstance(data, dict):
        v2_setup = dict(sess.get("v2_setup") or {})
        v2_setup.update({"step": 3, "columns": data.get("columns") or []})
        store.update(session_id, v2_setup=v2_setup)
    return result


@router.post("/teams/{session_id}/build-from-columns")
async def v2_build_from_columns(
    session_id: str, body: BuildFromColumnsBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """T-B6: build/verify from user-confirmed columns and persist an activatable team."""
    tenant_id, store, sess = _require_intake_session(session_id, p)
    from ._v2_setup_derive import build_engine_inputs_from_slots
    from ._v2_setup_persist import persist_built_team
    from services.runtime.ai.intake_from_columns import build_team_from_columns

    inputs, expected = build_engine_inputs_from_slots(
        sess, body.input_slots, body.expected_slot,
    )
    if missing := missing_example_data(inputs, expected):
        return missing
    result = await asyncio.to_thread(
        build_team_from_columns, inputs, expected, [], body.columns,
        tenant_id=tenant_id, locale=body.locale, output_config=body.output_config,
    )
    return persist_built_team(
        result, session_id=session_id, sess=sess, store=store,
        confirmed_columns=body.columns, input_slots=body.input_slots,
        expected_slot=body.expected_slot, output_config=body.output_config,
    )


@router.post("/teams/{session_id}/apply-fix")
async def v2_apply_fix(
    session_id: str, body: ApplyFixBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """T-B7: apply one verify suggestion to the persisted intake and re-verify."""
    tenant_id, store, sess = _require_intake_session(session_id, p)
    from ._intake_routes_helpers import _INTAKE_SPEC_KEY
    from ._v2_setup_derive import build_engine_inputs_from_slots
    from ._v2_setup_persist import persist_built_team
    from services.runtime.ai.intake_from_columns import apply_fix_on_team

    persisted = sess.get(_INTAKE_SPEC_KEY)
    intake = persisted.get("intake") if isinstance(persisted, dict) else None
    if not isinstance(intake, dict):
        return {"ok": False, "error": "NO_PERSISTED_TEAM",
                "message_vi": "Chưa có đội đã dựng để áp dụng gợi ý."}
    setup_state = sess.get("v2_setup")
    setup_state = setup_state if isinstance(setup_state, dict) else {}
    input_slots = setup_state.get("input_slots") or []
    expected_slot = setup_state.get("expected_slot") or ""
    inputs, expected = build_engine_inputs_from_slots(sess, input_slots, expected_slot)
    if missing := missing_example_data(inputs, expected):
        return missing
    result = await asyncio.to_thread(
        apply_fix_on_team, inputs, expected, [], intake, body.cluster_id,
        params=body.params, tenant_id=tenant_id, locale="vi",
    )
    confirmed = (sess.get("v2_setup") or {}).get("columns") or []
    return persist_built_team(
        result, session_id=session_id, sess=sess, store=store,
        confirmed_columns=confirmed,
    )


# ── B2: intake (đọc dữ liệu / khớp cột) ──────────────────────────────────────

@router.post("/teams/{session_id}/intake")
async def v2_run_intake(
    session_id: str, body: IntakeBody, p: Principal = Depends(current_principal)
) -> dict:
    """Composes ``POST /teams/{sid}/intake`` — extract + map + persist IntakeSpec."""
    from .routes_intake import run_intake

    return await run_intake(session_id, body, p)


@router.get("/teams/{session_id}/intake")
async def v2_get_intake(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Composes ``GET /teams/{sid}/intake`` — restore the persisted IntakeSpec."""
    from ._intake_routes_read import get_intake

    response = await get_intake(session_id, p)
    _tenant_id, _store, sess = _require_intake_session(session_id, p)
    data = response.get("data") if isinstance(response, dict) else None
    if isinstance(data, dict):
        data["v2_setup"] = sess.get("v2_setup") or {}
    return response


@router.post("/teams/{session_id}/intake/sample-columns")
async def v2_sample_columns(
    session_id: str,
    file: UploadFile = File(...),
    input_name: str = Form(""),
    slot_id: str = Form(""),
    # ``sheet`` PHẢI khai + chuyển tiếp dù route này không tự dùng: hàm bọc gọi
    # ``sample_columns`` như hàm thường, nên field không truyền giữ mặc định là
    # chính đối tượng ``Form(...)`` ⇒ ``sheet.strip()`` nổ (500 cho MỌI lần nạp
    # file mẫu). Luật + test: ``services/tests/test_v2_setup_wrapper_form_forwarding.py``.
    sheet: str = Form(""),
    p: Principal = Depends(current_principal),
) -> dict:
    """Composes ``POST /teams/{sid}/intake/sample-columns`` — detect columns."""
    from ._intake_routes_read import sample_columns

    return await sample_columns(
        session_id, file=file, input_name=input_name, slot_id=slot_id, sheet=sheet, p=p
    )


@router.post("/teams/{session_id}/intake/infer-join")
async def v2_infer_join(
    session_id: str,
    left: UploadFile | None = File(None),
    right: UploadFile | None = File(None),
    # Cùng lý do, hậu quả khó thấy hơn: một ``Form("")`` là **truthy** nên
    # ``if left_source or right_source`` của ``infer_join`` luôn đúng ⇒ 422
    # MIXED_SAMPLE_MODES cho cả request chỉ gửi file, không traceback nào.
    left_source: str = Form(""),
    right_source: str = Form(""),
    p: Principal = Depends(current_principal),
) -> dict:
    """Composes ``POST /teams/{sid}/intake/infer-join`` — value-based join discovery."""
    from ._intake_routes_read import infer_join

    return await infer_join(
        session_id, left=left, right=right,
        left_source=left_source, right_source=right_source, p=p,
    )


# ── B3: dựng team + chạy thử ─────────────────────────────────────────────────

@router.post("/teams/{session_id}/propose")
async def v2_propose(
    session_id: str, request: Request, p: Principal = Depends(current_principal)
) -> dict:
    """Composes ``POST /teams/{sid}/propose`` (Request forwarded — the handler reads
    the raw body for optional proposal directives)."""
    from .routes_teams_propose import propose

    return await propose(session_id, request, p)


@router.post("/teams/{session_id}/intake/confirm")
async def v2_confirm_intake(
    session_id: str, body: IntakeConfirmBody, p: Principal = Depends(current_principal)
) -> dict:
    """Composes ``POST /teams/{sid}/intake/confirm`` — persist user overrides + build."""
    from .routes_intake import confirm_intake

    return await confirm_intake(session_id, body, p)


@router.post("/teams/{session_id}/intake/dry-run")
async def v2_intake_dry_run(
    session_id: str,
    files: list[UploadFile] | None = File(None),
    expected: UploadFile | None = File(None),
    golden_keys: str = Form(""),
    golden_tolerance: str = Form(""),
    include_clusters: bool = Form(False),
    p: Principal = Depends(current_principal),
) -> dict:
    """Composes ``POST /teams/{sid}/intake/dry-run`` — sample run + golden diff.

    ``files`` is OPTIONAL: when omitted the composed route runs over the session's
    PERSISTED source samples (the normal wizard flow); a multipart upload is the
    transitional path only. ER-1 D-wrap: forwards ``include_clusters`` so wizard B3
    "nhóm lệch" gets the engine's ``preview.golden.clusters[]`` (grouped-diff root cause
    + suggested_fix) — computed at the engine tier (opt-in), NOT in the BFF (compose-only)."""
    from ._intake_routes_dry_run import intake_dry_run

    return await intake_dry_run(
        session_id, files=files, expected=expected,
        golden_keys=golden_keys, golden_tolerance=golden_tolerance,
        include_clusters=include_clusters, p=p,
    )


@router.post("/teams/{session_id}/trial")
async def v2_trial(
    session_id: str, body: TrialBody, p: Principal = Depends(current_principal)
) -> dict:
    """Composes ``POST /teams/{sid}/trial`` — honest sample/real trial run."""
    from .routes_teams_trial import trial_run

    return await trial_run(session_id, body, p)


# ── B4/B5: validate + activate ───────────────────────────────────────────────

@router.post("/teams/{session_id}/validate")
async def v2_validate(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Composes ``POST /teams/{sid}/validate`` — front-door contract checklist."""
    from .routes_teams_activate import validate_contract

    return await validate_contract(session_id, p)


@router.post("/teams/{session_id}/activate")
async def v2_activate(
    session_id: str, body: ActivateBody, p: Principal = Depends(current_principal)
) -> dict:
    """Composes ``POST /teams/{sid}/activate`` — publish the workflow + set schedule."""
    from .routes_teams_activate import activate
    from ._v2_schedule import with_v2_monthly_schedule
    from ._v2_workflow_presentation import setup_presentation, save_snapshot

    session, presentation = setup_presentation(session_id, p)
    prior = session.get("activation")
    result = {"ok": True, "data": prior} if isinstance(prior, dict) and prior.get("workflow_id") else (
        await activate(session_id, with_v2_monthly_schedule(body), p)
    )
    workflow_id = (result.get("data") or {}).get("workflow_id")
    if workflow_id:
        save_snapshot(session_id, workflow_id, p, presentation)
    return result
