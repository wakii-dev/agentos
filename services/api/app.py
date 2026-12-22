"""FastAPI app — donor skeleton: liveness probes + ``/metrics`` + orca RPC.

All product routes (chat / KB / intent / teach / admin / …) were removed in the
dead-code cleanup. What ships is the harness core in ``services/runtime/ai``
(LLM tiers, guard, redactor, audit), this liveness shell, and the orca runtime
RPC facade (``services.api.orca_rpc`` — POST /rpc/<method>, spec
docs/specs/orca-bridge.html).
"""
from __future__ import annotations

import json
import logging
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from services.api.auth_local import COOKIE_NAME, AuthSecretError, verify_token
from services.api.auth_routes import router as auth_router
from services.api.orca_rpc import OrcaRpcError, authenticate_bearer, get_client

logger = logging.getLogger("agentos.api")

app = FastAPI(title="HO AgentOS API", version="0.1.0")
app.include_router(auth_router)


@app.on_event("startup")
def _require_auth_secret() -> None:
    """Fail loud at boot when AGENTOS_AUTH_SECRET is missing (plan task 1.0)."""
    from services.api.auth_local import auth_secret

    try:
        auth_secret()
    except AuthSecretError as exc:
        raise RuntimeError(str(exc)) from exc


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
    claims = verify_token(request.cookies.get(COOKIE_NAME, ""))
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
