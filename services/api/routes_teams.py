"""G5 — AI Team Creation API routes (recruit/analyze entry + stream + refine).

The AI-native workflow creation flow is one wizard split across cohesive router
modules, each ``APIRouter(prefix="/teach")`` included separately in ``app.py``:

* THIS module — ``POST /from-requirement`` (upload/analyze), ``GET /{id}/stream``
  (SSE progress), ``POST /{id}/refine`` (chat-refine analysis).
* ``routes_teams_drafts``    — list / detail / meta / delete drafts.
* ``routes_teams_propose``   — ``POST /{id}/propose`` (op→skill team compose).
* ``routes_teams_trial``     — ``POST /{id}/trial`` (honest two-mode trial).
* ``routes_teams_activate``  — ``POST /{id}/validate`` + ``POST /{id}/activate``.
* ``routes_teams_specs``     — per-skill spec read/edit + fetch source/secret.
* ``routes_teams_directives``/``routes_teams_chat`` — directive + chat phases.

Shared session/SSE/audit helpers live in ``_teams_helpers``; the intake/publish
gate helpers in ``_teams_gates``. A handful of symbols are re-exported below so
external lazy importers (chat_worker_tools, routes_intake, routes_workflows,
_teams_trial_binding) and the test fixtures keep their ``services.api.routes_teams``
import path after the split.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sse_starlette import EventSourceResponse, ServerSentEvent

from .auth import Principal, current_principal
from .config import settings
from .errors import canonical_errors, workflow_problem
from ._teams_analysis_error import (  # noqa: F401 — re-exported: _run_analysis + test fixtures reach these via services.api.routes_teams
    _analysis_error_canonical,
    _fail_analysis,
)
from .sse_drain import SSE_HEARTBEAT_SECONDS, drain_subscription
from ._teams_helpers import (
    check_tenant_limit,
    _reset_rate_limits,  # noqa: F401 — re-exported for test fixtures
    SSE_TOPIC_PREFIX,
    _get_tenant_id,
    _get_store,
    _require_session,
    _emit_sse,
    _reset_directive_history,  # noqa: F401 — re-exported for test fixtures
    _record_audit,
    _reset_audit,  # noqa: F401 — re-exported for test fixtures
    _reset_activate_store,  # noqa: F401 — re-exported for test fixtures
)
from ._teams_gates import (
    _intake_structured_enabled_flag,
    _publish_gate_block_reason,  # noqa: F401 — re-exported for test_intake_dry_run_gate
    _intake_dry_run_gate_satisfies,  # noqa: F401 — re-exported for test_intake_dry_run_gate
)
# Re-exports so external lazy importers keep their ``services.api.routes_teams``
# import path after the P6c-BE split (the symbols now live in sibling modules).
from .routes_teams_propose import _analysis_input_hash  # noqa: F401 — chat_worker_tools, routes_intake, tests
from .routes_teams_drafts import _hydrate_recording_bindings  # noqa: F401 — routes_workflows, _teams_trial_binding
from services.runtime.ai.process_ir.version import stamp_new_session

logger = logging.getLogger("agentos.api.routes_teams")

router = APIRouter(prefix="/teach", tags=["teach"])

_ALLOWED_EXTENSIONS = {".docx", ".pdf", ".txt", ".md"}
_MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

# R-1/R-8: hard deadline for the background LLM analyze. Matches the Anthropic
# client read-timeout (90s, services/runtime/ai/llm_service.py) — past this the
# call cannot succeed, so we fail loud with ANALYSIS_TIMEOUT rather than leaking
# a task or wedging the session in "analyzing" forever.
ANALYZE_DEADLINE_SECONDS = 90

# Hybrid sync/async budget: the analyze ALWAYS runs as a background task, but the
# request waits up to this long for it to settle. A fast analyze (or any mock /
# fast failure in tests) finishes within the budget → the response carries the
# analysis (or a friendly error) synchronously, exactly as before. A slow analyze
# (large BRD, ~tens of seconds) exceeds the budget → the request returns
# ``status:"analyzing"`` immediately and the FE hydrates on the SSE event. Either
# way the HTTP response returns well under the upstream LB request timeout (~50s)
# that caused the "Lỗi máy chủ" — that is the whole point.
ANALYZE_SYNC_BUDGET_SECONDS = 8

# Strong refs to fire-and-forget analyze tasks so the event loop does not GC a
# task mid-flight (asyncio only holds a weak ref). Discarded on completion.
_analysis_tasks: set = set()


async def _run_analysis(*, session_id: str, text: str, tenant_id: str, locale: str,
                        principal: Principal, audit_sources: dict) -> None:
    """Background LLM analyze: persist result + announce via SSE. Never raises.

    On success: status→``analyzed`` + analysis stored + ``phase_complete`` SSE.
    On any failure (LLM unavailable, timeout, crash): status→``analysis_failed``
    with a stable code the FE maps to friendly copy."""
    store = _get_store()
    try:
        from services.runtime.ai.job_analyzer import analyze_requirement
        try:
            analysis_result = await asyncio.wait_for(
                asyncio.to_thread(
                    analyze_requirement, text, tenant_id=tenant_id, session_id=session_id,
                    locale=locale, owner_email=getattr(principal, "email", "") or "",
                ),
                timeout=ANALYZE_DEADLINE_SECONDS,
            )
        except asyncio.TimeoutError:
            _fail_analysis(store, session_id, "ANALYSIS_TIMEOUT",
                           "Phân tích yêu cầu quá thời gian cho phép — vui lòng thử lại.")
            return

        if not analysis_result.get("ok"):
            err = analysis_result.get("error", "ANALYSIS_FAILED")
            # Preserve the friendly LLM-unavailable copy (T-3.4 / F-10) now carried
            # on the session instead of a synchronous 503.
            msg = analysis_result.get("message_vi") or analysis_result.get("message")
            if err == "LLM_UNAVAILABLE" and not msg:
                msg = ("AI chưa được cấu hình hoặc tạm thời không phản hồi — "
                       "vui lòng thử lại sau.")
            _fail_analysis(store, session_id, err, msg)
            return

        analysis = analysis_result["data"]["analysis"]
        # R-05/T-06: detect which login portals this job needs a captured session for.
        analysis["required_sessions"] = _detect_required_sessions(
            analysis, tenant_id=tenant_id
        )
        # ``analyze_status`` is the analyze lifecycle; the durable draft ``status``
        # is intentionally untouched (stays "draft" — drafts list + activate gates
        # key off it, NOT off the analyze progress).
        store.update(session_id, analysis=analysis, analyze_status="analyzed",
                     analysis_error=None, analysis_error_canonical=None)
        _emit_sse(session_id, "phase_complete", {"phase": "analysis", "session_id": session_id})
        try:
            _record_audit(
                tenant_id, session_id, principal, "upload", "recruit",
                after_state={"analysis_keys": list(analysis.keys()),
                             "input_sources": audit_sources},
            )
        except Exception as exc:  # audit is best-effort — never fail the analyze on it
            logger.warning("analyze audit failed for %s (non-fatal): %s", session_id, exc)
    except Exception as exc:  # noqa: BLE001 — a crashed task must still settle the session
        logger.exception("background analyze crashed for %s", session_id)
        _fail_analysis(store, session_id, "ANALYSIS_FAILED", str(exc))


def _spawn_analysis(**kwargs) -> asyncio.Task:
    """Fire-and-forget the background analyze, keeping a strong task ref.

    Returns the task so the caller can OPTIONALLY await it within a short budget
    (hybrid sync/async) — the strong ref + done-callback keep it alive whether or
    not the caller awaits."""
    task = asyncio.create_task(_run_analysis(**kwargs))
    _analysis_tasks.add(task)
    task.add_done_callback(_analysis_tasks.discard)
    return task


def _detect_required_sessions(analysis: dict, *, tenant_id: str,
                              extra_text: str = "") -> list[dict]:
    """R-05/T-06: map the job's data sources + chat to portal_catalog entries.
    Fail-soft — a catalog read error must never break analysis/refine, so on any
    failure we return whatever we can (empty list)."""
    from services.runtime.ai.portal_detector import detect_required_portals
    try:
        from services.runtime.session_vault import SessionVault
        portals = SessionVault().list_portals(tenant_id=tenant_id)
    except Exception as exc:  # pragma: no cover - catalog read is best-effort
        logger.warning("portal catalog unavailable for detection: %s", exc)
        portals = []
    try:
        return detect_required_portals(analysis, portals, extra_text=extra_text)
    except Exception as exc:  # pragma: no cover - detection must not break flow
        logger.warning("portal detection failed: %s", exc)
        return []


# ── 1. POST /from-requirement ───────────────────────────────────────────────

@router.post("/from-requirement")
@canonical_errors(
    "VALIDATION_ERROR", "UNSUPPORTED_FILE_FORMAT", "FILE_TOO_LARGE",
    "EMPTY_DOCUMENT", "LLM_UNAVAILABLE", "DEPENDENCY_UNAVAILABLE",
)
async def create_from_requirement(
    file: UploadFile | None = File(default=None),
    description: str = Form(""),
    name: str = Form(""),
    # Optional: re-analyze IN PLACE on an existing OWNED session instead of minting
    # a new one. The FE sends this ONLY for a genuine, user-confirmed re-analyze
    # (the no-op guard blocks same-input re-clicks). When present we overwrite that
    # session's analysis on the same row — its prior proposal/graph/trial are
    # intentionally reset by the FE (wipe-with-confirm), but the session_id is
    # preserved so the URL anchor + resume keep working.
    session_id: str = Form(""),
    request: Request = None,
    p: Principal = Depends(current_principal),
) -> dict:
    tenant_id = _get_tenant_id(p)
    store = _get_store()

    # Rate limits gate the endpoint first (cheap DoS protection), then field
    # validation before any file parsing.
    if not check_tenant_limit(tenant_id, "uploads", 50, 86400):
        raise HTTPException(429, "upload limit exceeded (50/day)")
    # A genuine re-analyze reuses an existing session row, so it must NOT consume
    # the per-hour session-creation budget (only fresh sessions do).
    reanalyze_session_id = session_id.strip()
    _sess_limit = settings.teams_session_create_limit_per_hour
    if not reanalyze_session_id and not check_tenant_limit(tenant_id, "sessions", _sess_limit, 3600):
        raise HTTPException(
            429,
            f"Đã tạo {_sess_limit} đội mới trong 1 giờ qua. Vui lòng thử lại sau ít phút, "
            f"hoặc mở một đội nháp đang có (danh sách Công việc) để tiếp tục.",
        )

    # R-01: team name is required up-front so every draft in the list is
    # identifiable. Fail-closed with a field-level 422 the FE can render inline.
    team_name = name.strip()
    if not team_name:
        from .error_models import ValidationIssue
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Tên đội là bắt buộc.",
            detail_en="Team name is required.",
            resolution="Nhập tên quy trình để tiếp tục.",
            resolution_en="Enter a workflow name to continue.",
            scope="workflow_config", phase="recruit",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Nhập thông tin", step_name_en="Enter information",
            step_task="Đặt tên cho quy trình.",
            step_task_en="Name the workflow.",
            field="name",
            errors=[ValidationIssue(
                code="REQUIRED_FIELD", detail="Tên đội là bắt buộc.",
                pointer="/name",
                location={"scope": "workflow_config", "phase": "recruit", "field": "name"},
            )],
        )

    # R-2 (Issue 2): the file is now OPTIONAL — a user can describe the job in text
    # alone. Gate: on a FRESH analyze (not a re-analyze) there must be at least one
    # input source — a file OR a non-empty typed description. Both empty → 422 the
    # FE renders inline (mirrors the FE OR-gate on the Analyze button). A re-analyze
    # reuses the existing session's analysis text, so it is exempt from this gate.
    typed_description = description.strip()
    if not reanalyze_session_id and file is None and not typed_description:
        from .error_models import ValidationIssue
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Cần tải lên tài liệu hoặc nhập mô tả yêu cầu.",
            detail_en="Please upload a document or enter a requirement description.",
            resolution="Tải lên file (.docx, .pdf, .txt, .md) hoặc mô tả yêu cầu bằng văn bản.",
            resolution_en="Upload a file (.docx, .pdf, .txt, .md) or describe the requirement in text.",
            scope="workflow_config", phase="recruit",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Nhập tài liệu yêu cầu", step_name_en="Enter requirement document",
            step_task="Cung cấp tài liệu hoặc mô tả yêu cầu.",
            step_task_en="Provide a document or requirement description.",
            field="input",
            errors=[ValidationIssue(
                code="REQUIRED_FIELD",
                detail="Cần tải lên tài liệu hoặc nhập mô tả yêu cầu.",
                pointer="/input",
                location={"scope": "workflow_config", "phase": "recruit", "field": "input"},
            )],
        )

    # Re-analyze path: resolve + owner-check the target session BEFORE any file work
    # so a client cannot re-target an arbitrary session (reuse the same owner/tenant
    # guard as every other session-scoped endpoint). 404 if absent, 403 if not owned.
    if reanalyze_session_id:
        _require_session(reanalyze_session_id, tenant_id, store, actor=p.username)

    # ── File handling is OPTIONAL: every step below (sanitize, ext/size check,
    # storage.put, doc parse) runs ONLY when a file was supplied. filename is
    # captured for the audit trail; file_path stays None for a text-only analyze.
    filename: str | None = None
    file_path: Path | None = None
    storage_result: dict | None = None
    parsed_file_text = ""
    if file:
        from .teams_storage import teams_sanitize_filename

        raw_filename = file.filename or "unknown"
        filename = teams_sanitize_filename(raw_filename)
        if not filename or filename == ".." or filename.startswith("."):
            raise workflow_problem(
                "VALIDATION_ERROR",
                detail="Tên file tải lên không hợp lệ.",
                detail_en="The uploaded file name is invalid.",
                resolution="Đổi tên file (không bắt đầu bằng dấu chấm) rồi tải lên lại.",
                resolution_en="Rename the file (it must not start with a dot) and upload again.",
                scope="workflow_config", phase="recruit",
                phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
                step_name="Tải lên tài liệu", step_name_en="Upload document",
                step_task="Tải lên file yêu cầu có tên hợp lệ.",
                step_task_en="Upload a requirement file with a valid name.",
                field="file",
            )
        ext = Path(filename).suffix.lower()
        if ext not in _ALLOWED_EXTENSIONS:
            _allowed = ", ".join(sorted(_ALLOWED_EXTENSIONS))
            raise workflow_problem(
                "UNSUPPORTED_FILE_FORMAT",
                detail=f"File '{filename}' không thuộc định dạng hỗ trợ. Định dạng hợp lệ: {_allowed}.",
                detail_en=f"File '{filename}' is not a supported format. Accepted formats: {_allowed}.",
                resolution=f"Tải lên file định dạng {_allowed}.",
                resolution_en=f"Upload a file in one of these formats: {_allowed}.",
                scope="workflow_config", phase="recruit",
                phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
                step_name="Tải lên tài liệu", step_name_en="Upload document",
                step_task="Tải lên file yêu cầu đúng định dạng.",
                step_task_en="Upload a requirement file in an accepted format.",
                field="file",
            )

        content = await file.read()
        if len(content) > _MAX_FILE_SIZE:
            raise workflow_problem(
                "FILE_TOO_LARGE",
                detail=f"File '{filename}' vượt quá giới hạn 10 MB.",
                detail_en=f"File '{filename}' exceeds the 10 MB limit.",
                resolution="Nén hoặc chia nhỏ tài liệu để dưới 10 MB rồi tải lên lại.",
                resolution_en="Compress or split the document to under 10 MB and upload again.",
                scope="workflow_config", phase="recruit",
                phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
                step_name="Tải lên tài liệu", step_name_en="Upload document",
                step_task="Tải lên file yêu cầu đúng kích thước.",
                step_task_en="Upload a requirement file within the size limit.",
                field="file",
            )

    # Reuse the owned session for a re-analyze; otherwise mint a fresh one.
    # teams-unified-flow (R-01 / OQ-4): no entry-mode fork — /workflows/new is one flow.
    if reanalyze_session_id:
        session_id = reanalyze_session_id
        store.update(session_id, name=team_name)
    else:
        session_id = store.create_session(tenant_id, owner=p.username, name=team_name)
        stamp_new_session(store, session_id, tenant_id)  # teach-compose-v2 R-14: once

    if file:
        from .teams_storage import TeamsFileStorage
        storage = TeamsFileStorage()
        storage_result = storage.put(tenant_id, session_id, filename, content)
        file_path = Path(storage_result["path"]) if storage_result["backend"] == "local" else None

        from services.runtime.onboarding.doc_parser import parse_document_bytes
        from ._intake_helpers import flatten_doc_content
        parse_result = parse_document_bytes(content, filename)
        if not parse_result.get("ok"):
            raise workflow_problem(
                "VALIDATION_ERROR",
                detail=f"Không đọc được nội dung file '{filename}'. File có thể bị hỏng hoặc sai định dạng.",
                detail_en=f"Could not read the contents of '{filename}'. The file may be corrupt or malformed.",
                resolution="Kiểm tra lại file và tải lên một bản hợp lệ (không bị hỏng).",
                resolution_en="Check the file and upload a valid, uncorrupted copy.",
                scope="workflow_config", phase="recruit",
                phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
                step_name="Tải lên tài liệu", step_name_en="Upload document",
                step_task="Tải lên file yêu cầu đọc được.",
                step_task_en="Upload a readable requirement file.",
                field="file",
            )
        # Flatten paragraphs + TABLES via the SAME shared helper the intake lane uses.
        # A .docx whose whole body is a table previously parsed to empty text here →
        # grounded-confidence 0 while the LLM still guessed a plausible formula (silent
        # wrong). flatten_doc_content makes the analysis SEE every cell. Generic/all UC.
        parsed_file_text = flatten_doc_content(parse_result.get("content"))
        # Fail-loud: a parsed-but-empty doc (e.g. an image-only/scanned file, or a parser
        # that yielded neither text nor tables) must NOT proceed to a 0-grounded analysis
        # that emits a misleading formula — surface it so the user fixes the input.
        if not parsed_file_text.strip():
            raise workflow_problem(
                "EMPTY_DOCUMENT",
                detail=(
                    "Không trích xuất được nội dung từ tài liệu. "
                    "File có thể là scan/ảnh hoặc định dạng bảng không đọc được."
                ),
                detail_en=(
                    "No content could be extracted from the document. "
                    "The file may be a scanned image or contain unreadable table formatting."
                ),
                resolution=(
                    "Kiểm tra lại file: dùng file có nội dung text thật, "
                    "không phải file scan. Nếu là bảng, lưu dưới dạng .xlsx hoặc .csv."
                ),
                resolution_en=(
                    "Check the file: use a document with actual text content, not a scan. "
                    "If it is a spreadsheet, save as .xlsx or .csv."
                ),
                scope="workflow_config", phase="recruit",
                phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
                step_name="Tải lên tài liệu", step_name_en="Upload document",
                step_task="Tải lên file yêu cầu có nội dung đọc được.",
                step_task_en="Upload a requirement file with readable content.",
                field="file",
            )

    # Build the analysis input text. With a file: description (if any) prepended to
    # the parsed file text (existing behaviour). Without a file: the typed
    # description alone is the requirement.
    if file:
        text = parsed_file_text
        if description:
            text = f"{description}\n\n{text}"
    else:
        text = typed_description

    locale = (request.headers.get("accept-language", "") if request else "")[:2] or "vi"

    # R-1 (async analyze): the LLM analyze takes tens of seconds — running it
    # synchronously made the POST hang ~54s and trip the upstream LB request
    # timeout (~50s) → "Lỗi máy chủ" on large BRDs. Instead: flip the session to
    # ``analyzing``, spawn the LLM call in the BACKGROUND, and return in <3s. The
    # result is persisted to the session store + announced via SSE; the FE
    # hydrates on the event (Redis fan-out makes that reliable across replicas)
    # with a deadline safety-net re-fetch. Fast input validation above stays
    # synchronous, so a bad file still fails inline immediately (R-2).
    # ``analyze_status`` (analyzing → analyzed | failed) is a SEPARATE lifecycle
    # from the durable draft ``status`` (draft → activated → deactivated): the FE
    # waits on it without disturbing the drafts list / activate gates that key off
    # ``status``. A fresh analyze leaves ``status`` as the create default ("draft").
    pre_updates: dict = {
        "analyze_status": "analyzing", "analysis_error": None,
        "typed_description": typed_description,
    }
    if storage_result is not None:
        pre_updates.update({
            "uploaded_file_name": filename,
            "uploaded_file_key": storage_result["path"],
            "uploaded_file_backend": storage_result["backend"],
            # Local storage's returned path is durable. MinIO uploads no longer
            # create a second, pod-local copy merely to feed the parser.
            "uploaded_file_path": str(file_path) if file_path is not None else None,
        })
    elif reanalyze_session_id:
        # A text-only re-analysis replaces the previous source; do not let intake
        # silently combine the new description with a stale upload.
        pre_updates.update({
            "uploaded_file_name": None,
            "uploaded_file_key": None,
            "uploaded_file_backend": None,
            "uploaded_file_path": None,
        })
    if reanalyze_session_id:
        # A re-analyze invalidates any prior proposal/graph/trial/spec — reset them
        # NOW (before the new analysis lands) so the FE can't act on stale derived
        # state mid-analyze. Mirrors the FE wipe-with-confirm + the prior sync reset
        # (status back to "draft", phase back to "recruit").
        pre_updates.update({
            "team_proposal": None, "current_graph": None, "skill_specs": None,
            "trial_results": [], "activation": None, "status": "draft", "phase": "recruit",
            "proposal_input_hash": None, "domain_override": None, "analysis": None,
        })
    store.update(session_id, **pre_updates)

    audit_sources = {
        "file": file is not None,
        "file_name": filename if file else None,
        "typed_description_present": bool(typed_description),
    }
    task = _spawn_analysis(
        session_id=session_id, text=text, tenant_id=tenant_id, locale=locale,
        principal=p, audit_sources=audit_sources,
    )

    intake_flag = _intake_structured_enabled_flag(tenant_id)
    analyzing_payload = {"ok": True, "data": {
        "session_id": session_id, "name": team_name, "analyze_status": "analyzing",
        # Surface the structured-intake flag on the analyze response too (not just
        # the resume teamGet) so the IntakePanel mounts once analysis lands.
        "intake_structured_enabled": intake_flag,
    }}

    # Hybrid: wait up to the budget for a fast analyze to settle. ``shield`` keeps
    # the task running if we time out (the FE then hydrates via SSE). A slow BRD
    # returns "analyzing" here — the path that dodges the LB timeout.
    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=ANALYZE_SYNC_BUDGET_SECONDS)
    except (asyncio.TimeoutError, Exception):  # noqa: BLE001 — task swallows its own errors
        return analyzing_payload

    # Settled within budget — read the outcome from the store (single write path:
    # the background task already persisted it) and answer the legacy synchronous
    # contract so fast docs + existing callers see the analysis inline.
    sess = store.get(session_id) or {}
    astatus = sess.get("analyze_status")
    if astatus == "analyzed":
        return {"ok": True, "data": {
            "session_id": session_id, "name": team_name, "analyze_status": "analyzed",
            "analysis": sess.get("analysis"),
            "intake_structured_enabled": intake_flag,
        }}
    if astatus == "failed":
        err = sess.get("analysis_error") or {}
        code = err.get("code", "ANALYSIS_FAILED")
        msg = err.get("message_vi")
        # LLM not configured or unreachable — canonical dependency error.
        if code == "LLM_UNAVAILABLE":
            raise workflow_problem(
                "LLM_UNAVAILABLE",
                detail=msg or "AI chưa được cấu hình hoặc tạm thời không phản hồi.",
                detail_en="The AI service is not configured or temporarily unavailable.",
                resolution="Thử lại sau hoặc liên hệ quản trị viên để bật trợ lý AI.",
                resolution_en="Try again later or contact an administrator to enable the AI service.",
                scope="analyze", phase="analyze",
                phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
                step_name="Phân tích", step_name_en="Analysis",
                step_task="Phân tích tài liệu yêu cầu bằng AI.",
                step_task_en="Analyze the requirement document using AI.",
            )
        if code == "ANALYSIS_TIMEOUT":  # within budget this can't really happen
            return analyzing_payload
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE",
            detail="Phân tích yêu cầu không hoàn tất được.",
            detail_en="The requirement analysis could not be completed.",
            resolution="Thử lại. Nếu lỗi tiếp diễn, cung cấp mã tra cứu cho bộ phận hỗ trợ.",
            resolution_en="Try again. If the problem continues, provide the reference code to support.",
            scope="analyze", phase="analyze",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Phân tích", step_name_en="Analysis",
            step_task="Phân tích tài liệu yêu cầu bằng AI.",
            step_task_en="Analyze the requirement document using AI.",
        )
    # Still "analyzing" (task not done despite the await returning) — let the FE wait.
    return analyzing_payload


# ── 8. GET /{session_id}/stream — SSE ──────────────────────────────────────

@router.get("/{session_id}/stream")
async def stream_events(session_id: str, request: Request, p: Principal = Depends(current_principal)) -> EventSourceResponse:
    """SSE stream for team creation session progress events.

    Uses sse_starlette EventSourceResponse with Last-Event-ID replay (matching
    the pattern used by /runs/{id}/events, /approvals/stream, /runs/stream).
    The tenant gate (_require_session) is enforced before opening the subscription;
    the topic is session-scoped so no per-event tenant filter is needed here.
    """
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    # platform.admin may stream any draft cross-tenant (read-only oversight),
    # parity with the draft detail GET; non-admins stay owner-scoped.
    _require_session(session_id, tenant_id, store, actor=p.username, is_admin=p.is_admin)

    last_id: int | None = None
    raw_last = request.headers.get("Last-Event-ID")
    if raw_last:
        try:
            last_id = int(raw_last)
        except (TypeError, ValueError):
            pass

    topic = f"{SSE_TOPIC_PREFIX}{session_id}"
    return EventSourceResponse(
        drain_subscription(request, topic, last_event_id=last_id),
        ping=SSE_HEARTBEAT_SECONDS,
        ping_message_factory=lambda: ServerSentEvent(comment="ping"),
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


# ── 9. POST /{session_id}/refine — Refine analysis via chat ─────────────────

class RefineBody(BaseModel):
    message: str


@router.post("/{session_id}/refine")
async def refine_analysis(session_id: str, body: RefineBody, request: Request, p: Principal = Depends(current_principal)) -> dict:
    """Refine the analysis based on user feedback. Returns updated analysis."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)

    if not sess.get("analysis"):
        raise HTTPException(400, "no analysis available — upload a requirement first")

    from services.runtime.ai.analysis_refiner import refine_analysis as _refine
    locale = (request.headers.get("accept-language", "") if request else "")[:2] or "vi"
    result = await asyncio.to_thread(_refine, sess["analysis"], body.message, tenant_id=tenant_id, session_id=session_id, locale=locale)

    if not result.get("ok"):
        raise HTTPException(500, {"error": result.get("error", "REFINE_FAILED")})

    updated_analysis = result["data"]["analysis"]
    # R-05/T-06: re-detect required portals, including any mentioned in this chat
    # turn (e.g. "data also comes from report.frt.vn") not yet a data source.
    updated_analysis["required_sessions"] = _detect_required_sessions(
        updated_analysis, tenant_id=tenant_id, extra_text=body.message
    )
    from ._teams_refine_commit import commit_refined_analysis  # TD-0570: via mutate_draft
    commit_refined_analysis(store, session_id, tenant_id, sess, updated_analysis)
    return {"ok": True, "data": {"analysis": updated_analysis, "reply": result["data"]["reply"]}}
