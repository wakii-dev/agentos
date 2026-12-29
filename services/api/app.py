"""FastAPI app — donor skeleton: liveness probes + ``/metrics`` + orca RPC.

All product routes (chat / KB / intent / teach / admin / …) were removed in the
dead-code cleanup. What ships is the harness core in ``services/runtime/ai``
(LLM tiers, guard, redactor, audit), this liveness shell, and the orca runtime
RPC facade (``services.api.orca_rpc`` — POST /rpc/<method>, spec
docs/specs/orca-bridge.html).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from services.api.auth_local import COOKIE_NAME, AuthSecretError, verify_token
from services.api.auth_routes import router as auth_router
from services.api.team_admin import router as team_admin_router
from services.api.company_snapshot import router as company_router
from services.api.company_live import router as company_live_router
from services.api.chat_orca import router as chat_router
from services.api.bot_settings import router as bot_settings_router
from services.api.bot_detail import router as bot_detail_router
from services.api.company_gates import router as company_gates_router
from services.api.company_tasks import router as company_tasks_router
from services.api.orgs import router as orgs_router
from services.api.orca_projects import router as orca_projects_router
from services.api.harness import router as harness_router
from services.api.repo_admin import router as repo_admin_router
from services.api.employee_sessions import router as employee_sessions_router
from services.api.ticket_timeline import router as ticket_timeline_router
from services.api.rai_mcp import router as rai_mcp_router
from services.api.sf1_mcp import router as sf1_mcp_router
from services.api.operations import router as operations_router
from services.api.orca_rpc import OrcaRpcError, authenticate_bearer, get_client

logger = logging.getLogger("agentos.api")

app = FastAPI(title="HO AgentOS API", version="0.1.0")
app.include_router(auth_router)
app.include_router(team_admin_router)
app.include_router(company_router)
app.include_router(company_live_router)
app.include_router(chat_router)
app.include_router(bot_settings_router)
app.include_router(bot_detail_router)
app.include_router(company_gates_router)
app.include_router(company_tasks_router)
app.include_router(orgs_router)
app.include_router(orca_projects_router)
app.include_router(harness_router)
app.include_router(repo_admin_router)
app.include_router(employee_sessions_router)
app.include_router(ticket_timeline_router)
app.include_router(rai_mcp_router)
app.include_router(sf1_mcp_router)
app.include_router(operations_router)


@app.on_event("startup")
def _require_auth_secret() -> None:
    """Fail loud at boot when AGENTOS_AUTH_SECRET is missing (plan task 1.0)."""
    from services.api.auth_local import auth_secret

    try:
        auth_secret()
    except AuthSecretError as exc:
        raise RuntimeError(str(exc)) from exc


_tick_task: asyncio.Task | None = None
_autonomy_task: asyncio.Task | None = None


@app.on_event("startup")
async def _start_advance_tick() -> None:
    """Vòng lặp làm việc server-side — advance phase kế không cần portal mở."""
    from services.api.harness_autonomy import autonomy_tick_loop
    from services.api.harness_watch import advance_tick_loop

    global _tick_task, _autonomy_task
    _tick_task = asyncio.create_task(advance_tick_loop())
    _autonomy_task = asyncio.create_task(autonomy_tick_loop())  # tk_36db086ca2


@app.on_event("shutdown")
async def _stop_advance_tick() -> None:
    if _tick_task is not None:
        _tick_task.cancel()
    if _autonomy_task is not None:
        _autonomy_task.cancel()


# ── Session guard (plan task 1.2) ────────────────────────────────────────────
# Whitelist = liveness + metrics + login/logout. Everything else (except /rpc,
# which carries its own bearer auth per orca-bridge spec) requires a valid
# session cookie. /auth/me sits behind the guard on purpose.
_OPEN_PATHS = ("/health", "/healthz", "/metrics", "/auth/login", "/auth/logout")


@app.middleware("http")
async def session_guard(request: Request, call_next):
    path = request.url.path
    if (
        path in _OPEN_PATHS
        or path.startswith("/rpc/")
        or path.startswith("/auth/")
    ):
        return await call_next(request)
    try:
        claims = verify_token(request.cookies.get(COOKIE_NAME, ""))
    except AuthSecretError:
        # Không secret thì không thể verify gì cả — fail-closed là 401, không 500.
        return JSONResponse(
            {"error": {"code": "unauthorized", "message": "chưa đăng nhập"}}, status_code=401
        )
    if claims is None:
        return JSONResponse(
            {"error": {"code": "unauthorized", "message": "chưa đăng nhập"}}, status_code=401
        )
    request.state.user = {"email": claims["sub"], "role": claims["role"]}
    return await call_next(request)


# ── Health (trivial liveness probes — kept inline) ──────────────────────────
@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


# ── Orca runtime RPC facade (POST /rpc/<method>, 1:1 with the method catalog) ──
_RPC_METHOD_RE = r"[a-zA-Z0-9_.]+"


@app.post("/rpc/{method}")
async def rpc(method: str, request: Request) -> JSONResponse:
    if not re.fullmatch(_RPC_METHOD_RE, method):
        return JSONResponse(
            {"ok": False, "error": {"code": "bad_method", "message": "invalid method name"}},
            status_code=400,
        )
    ok, scope = authenticate_bearer(request.headers.get("authorization"))
    if not ok:
        return JSONResponse(
            {"error": {"code": "unauthorized", "message": "missing or wrong bearer token"}},
            status_code=401,
        )
    raw = await request.body()
    params = None
    if raw.strip():
        try:
            params = json.loads(raw)
        except json.JSONDecodeError:
            return JSONResponse(
                {"ok": False, "error": {"code": "bad_request", "message": "body is not valid JSON"}},
                status_code=400,
            )
    try:
        result = await get_client().call(method, params)
    except OrcaRpcError as exc:
        status = 403 if exc.code == "forbidden" else 502
        return JSONResponse(
            {"ok": False, "error": {"code": exc.code or "runtime_error", "message": str(exc)}},
            status_code=status,
        )
    return JSONResponse({"ok": True, "result": result, "scope": scope})


# ── Metrics ─────────────────────────────────────────────────────────────────
try:
    from prometheus_fastapi_instrumentator import Instrumentator

    Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
except ImportError:  # pragma: no cover — metrics lib optional in the skeleton
    logger.warning("prometheus-fastapi-instrumentator not installed; /metrics disabled")
