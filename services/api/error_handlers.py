"""Central API error boundary and low-cardinality error telemetry."""

from __future__ import annotations

import logging
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace
from prometheus_client import Counter

from .error_models import ErrorContext, ErrorLocation, ProblemDetail
from .error_registry import get_error_definition
from .errors import AppException


logger = logging.getLogger(__name__)

API_ERROR_CONTRACT_TOTAL = Counter(
    "agentops_api_error_contract_total",
    "API errors by stable, low-cardinality contract attributes.",
    ("code", "category", "status", "route", "source"),
)


def _trace_id() -> str:
    span_context = trace.get_current_span().get_span_context()
    if span_context.is_valid:
        return format(span_context.trace_id, "032x")
    return uuid4().hex


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return str(getattr(route, "path", "<unmatched>"))


def _record(request: Request, *, code: str, category: str, status: int, source: str) -> None:
    API_ERROR_CONTRACT_TOTAL.labels(
        code=code,
        category=category,
        status=str(status),
        route=_route_template(request),
        source=source,
    ).inc()


def _language(request: Request) -> str:
    return "en" if request.headers.get("accept-language", "vi").lower().startswith("en") else "vi"


def build_problem_dict(exc: AppException, *, language: str = "vi", trace_id: str | None = None) -> dict:
    """Serialize an ``AppException`` to its RFC-9457 problem body dict.

    This is the SAME body ``_problem_response`` returns, factored out so it can be built
    OFF the request path — e.g. TD-0044's async-analyze failure, which must carry a
    canonical error (code / detail / location / resolution / trace_id) into an
    ``analysis_failed`` SSE event where there is no ``Request`` to derive language/trace
    from. ``trace_id`` defaults to a fresh id so a background failure still gets a
    correlatable problem instance.
    """
    definition = exc.definition
    tid = trace_id or _trace_id()
    title = definition.title_en if language == "en" else definition.title_vi
    problem = ProblemDetail(
        type=definition.problem_type,
        title=title,
        status=definition.status,
        detail=exc.safe_detail_en if language == "en" else exc.safe_detail,
        instance=f"/problem-instances/{tid}",
        code=definition.code,
        category=definition.category,
        location=exc.location,
        context=exc.context_en if language == "en" else exc.context,
        resolution=exc.resolution_en if language == "en" else exc.resolution,
        retryable=definition.retryable,
        trace_id=tid,
        errors=exc.errors,
    )
    body = problem.model_dump(mode="json")
    # RFC 9457 §3.1: additional members beyond the standard problem detail. setdefault so an
    # extension can NEVER redefine a standard/canonical member (mirrors _problem_response).
    if exc.extensions:
        for _k, _v in exc.extensions.items():
            body.setdefault(_k, _v)
    return body


def _problem_response(request: Request, exc: AppException) -> JSONResponse:
    definition = exc.definition
    trace_id = _trace_id()
    language = _language(request)
    body = build_problem_dict(exc, language=language, trace_id=trace_id)
    _record(request, code=definition.code, category=definition.category.value,
            status=definition.status, source="canonical")
    logger.info(
        "Canonical API error code=%s status=%s route=%s trace_id=%s",
        definition.code, definition.status, _route_template(request), trace_id,
    )
    headers = {**exc.headers, "X-Trace-Id": trace_id}
    return JSONResponse(body, status_code=definition.status,
                        headers=headers, media_type="application/problem+json")


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    return _problem_response(request, exc)


async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Observe FastAPI validation while preserving its legacy body until migrated."""
    _record(request, code="REQUEST_VALIDATION_ERROR", category="validation", status=422,
            source="legacy")
    return JSONResponse(jsonable_encoder({"detail": exc.errors()}), status_code=422)


async def legacy_http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    _record(request, code="LEGACY_HTTP_ERROR", category="legacy", status=exc.status_code,
            source="legacy")
    return JSONResponse(jsonable_encoder({"detail": detail}), status_code=exc.status_code,
                        headers=exc.headers)


async def trial_state_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Map the trial state machine's two faults to typed problems (TD-0130).

    ``ContradictoryTrialWriteError`` and ``MalformedTrialStateError`` are refusals by the
    state machine, not server crashes: one means the CALLER asked for a self-contradictory
    write, the other means the STORED row cannot be interpreted. Without this they fell to
    the catch-all and surfaced as an opaque 500 that no client could branch on. No
    production caller triggers either today — which is the moment to give them an identity,
    not after one does.
    """
    from .teams_trial_state import ContradictoryTrialWriteError

    code = (
        "TRIAL_STATE_CONTRADICTORY"
        if isinstance(exc, ContradictoryTrialWriteError)
        else "TRIAL_STATE_MALFORMED"
    )
    definition = get_error_definition(code)
    logger.warning("trial state fault on %s: %s", _route_template(request), exc)
    problem = AppException(
        definition.code,
        detail=definition.title_vi,
        detail_en=definition.title_en,
        resolution="Tải lại trang để lấy trạng thái mới nhất rồi thử lại.",
        resolution_en="Reload the page to pick up the current state, then retry.",
        location=ErrorLocation(scope="request"),
        context=ErrorContext(),
    )
    return _problem_response(request, problem)


async def unexpected_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API exception on %s", _route_template(request), exc_info=exc)
    definition = get_error_definition("INTERNAL_ERROR")
    safe = AppException(
        definition.code,
        detail="Hệ thống không hoàn tất được yêu cầu.",
        detail_en="The system could not complete the request.",
        resolution="Vui lòng thử lại. Nếu lỗi tiếp diễn, cung cấp mã tra cứu cho bộ phận hỗ trợ.",
        resolution_en="Try again. If the problem continues, provide the reference code to support.",
        location=ErrorLocation(scope="request"),
        context=ErrorContext(),
    )
    return _problem_response(request, safe)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.add_exception_handler(HTTPException, legacy_http_exception_handler)
    # Registered BEFORE the catch-all so a trial-state refusal keeps its typed identity.
    from .teams_trial_state import ContradictoryTrialWriteError, MalformedTrialStateError

    app.add_exception_handler(ContradictoryTrialWriteError, trial_state_exception_handler)
    app.add_exception_handler(MalformedTrialStateError, trial_state_exception_handler)
    app.add_exception_handler(Exception, unexpected_exception_handler)
