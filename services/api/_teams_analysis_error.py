"""Async job-analyze failure surfacing (extracted from ``routes_teams.py``).

TD-0044: a background analyze failure is announced via the ``analysis_failed`` SSE event
and persisted on the session as BOTH the legacy ``analysis_error`` ``{code, message_vi}``
and a canonical RFC-9457 ``analysis_error_canonical`` (carrying a trace id + resolution)
the FE renders as a PERSISTENT banner. Factored into this cohesive module so the
grandfathered >400-LOC ``routes_teams.py`` router does not grow; both symbols are
re-exported from there so the ``services.api.routes_teams`` import path (and the test
fixtures that reach them through it) are unchanged.
"""
from __future__ import annotations

import logging

from ._teams_helpers import _emit_sse

logger = logging.getLogger("agentops.api.routes_teams")


def _analysis_error_canonical(code: str, message: str | None) -> dict:
    """TD-0044: build a canonical RFC-9457 problem dict for an async analyze failure.

    Lets the FE render a PERSISTENT error banner (title + detail + resolution + trace id)
    for a background analyze failure — not just a transient toast. Emitted in the
    ``analysis_failed`` SSE payload AND persisted on the session (so a resume of a failed
    analyze re-shows it). An unrecognized upstream ``code`` falls back to ``ANALYSIS_FAILED``
    so an unknown failure still gets a typed, user-safe envelope instead of a raw string.
    """
    from .errors import AppException
    from .error_handlers import build_problem_dict
    from .error_models import ErrorContext, ErrorLocation
    from .error_registry import get_error_definition

    try:
        get_error_definition(code)
        resolved_code = code
    except Exception:  # noqa: BLE001 - unknown/free-form upstream code → typed generic
        resolved_code = "ANALYSIS_FAILED"
    definition = get_error_definition(resolved_code)
    detail = (message or "").strip() or definition.title_vi
    exc = AppException(
        resolved_code,
        detail=detail,
        resolution="Vui lòng thử phân tích lại. Nếu lỗi tiếp diễn, liên hệ quản trị viên.",
        resolution_en="Please analyze again. If the problem persists, contact an administrator.",
        location=ErrorLocation(scope="team_creation", phase="recruit"),
        context=ErrorContext(phase_label="Phân tích yêu cầu", step_name="Bước 1",
                             step_task="Phân tích yêu cầu để đề xuất đội."),
    )
    return build_problem_dict(exc, language="vi")


def _fail_analysis(store, session_id: str, code: str, message: str | None) -> None:
    """Persist + announce an analysis failure (background path).

    Status flips to ``analysis_failed`` with a structured ``analysis_error`` {code,
    message_vi} the FE renders as friendly copy, PLUS a canonical
    ``analysis_error_canonical`` (TD-0044: RFC-9457 problem carrying a trace id + resolution)
    the FE surfaces as a PERSISTENT banner. An ``analysis_failed`` SSE event carries both so
    the FE reacts immediately instead of waiting for its deadline safety-net."""
    err = {"code": code, "message_vi": message}
    canonical = _analysis_error_canonical(code, message)
    try:
        store.update(session_id, analyze_status="failed",
                     analysis_error=err, analysis_error_canonical=canonical)
    except Exception as exc:  # never let failure-bookkeeping raise out of the task
        logger.warning("could not persist analysis_failed for %s: %s", session_id, exc)
    try:
        _emit_sse(session_id, "analysis_failed",
                  {"session_id": session_id, **err, "analysis_error_canonical": canonical})
    except Exception as exc:  # pragma: no cover
        logger.warning("could not emit analysis_failed SSE for %s: %s", session_id, exc)
