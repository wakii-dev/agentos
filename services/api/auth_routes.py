"""Auth routes: POST /auth/login, POST /auth/logout, GET /auth/me (P1).

Spec: docs/specs/company-live-map.html R-1/R-2, plan tasks 1.2/1.4.
Cookie ``agentos_session`` is httpOnly + SameSite=Strict; CSRF is handled by
same-origin (Vite proxy), no separate token (docs/decisions.md).
Login is rate-limited in-memory: 5 attempts/min/email (dev scale — a process
restart resets it; that is an accepted limit, noted as shortcut).
"""
from __future__ import annotations

import time
from collections import defaultdict, deque

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from services.api.auth_local import (
    COOKIE_NAME,
    SESSION_TTL_S,
    issue_token,
    verify_password,
    verify_token,
)
from services.api.config import get_db_url

router = APIRouter(prefix="/auth", tags=["auth"])

_RATE_LIMIT = 5
_RATE_WINDOW_S = 60
_login_attempts: dict[str, deque[float]] = defaultdict(deque)


def _rate_limited(email: str) -> bool:
    now = time.monotonic()
    window = _login_attempts[email]
    while window and now - window[0] > _RATE_WINDOW_S:
        window.popleft()
    if len(window) >= _RATE_LIMIT:
        return True
    window.append(now)
    return False


# shortcut: per-request psycopg connection, sync in a worker thread. Local-dev
# scale only; upgrade to a pool when the api serves >1 process (plan P5).
def _fetch_user(email: str) -> dict | None:
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT email, password_hash, display_name, role FROM users WHERE email = %s",
            (email,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return {
        "email": row[0],
        "password_hash": row[1],
        "display_name": row[2],
        "role": row[3],
    }


@router.post("/login")
async def login(request: Request, response: Response) -> dict:
    body = await request.json()
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    if not email or not password:
        raise HTTPException(400, "email và password bắt buộc")
    if _rate_limited(f"login:{email}"):
        raise HTTPException(429, "quá nhiều lần đăng nhập — thử lại sau 1 phút")

    user = await run_in_threadpool(_fetch_user, email)
    if user is None or not verify_password(password, user["password_hash"]):
        raise HTTPException(401, "email hoặc mật khẩu sai")

    token = issue_token(user["email"], user["role"])
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_TTL_S,
        httponly=True,
        samesite="strict",
        secure=False,  # local dev is plain http; flip behind a TLS terminator
        path="/",
    )
    return {"ok": True, "user": {"email": user["email"], "role": user["role"],
                                 "display_name": user["display_name"]}}


@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
async def me(request: Request) -> dict:
    claims = verify_token(request.cookies.get(COOKIE_NAME, ""))
    if claims is None:
        raise HTTPException(401, "chưa đăng nhập hoặc phiên hết hạn")
    return {"email": claims["sub"], "role": claims["role"]}
