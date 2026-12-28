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
from services.api.rbac import can
from fastapi.concurrency import run_in_threadpool

from services.api.auth_local import (
    COOKIE_NAME,
    SESSION_TTL_S,
    hash_password,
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
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_TTL_S,
        httponly=True,
        samesite="none" if is_https else "lax",
        secure=is_https,
        path="/",
    )
    return {"ok": True, "user": {"email": user["email"], "role": user["role"],
                                 "display_name": user["display_name"]}}


@router.post("/logout")
async def logout(request: Request, response: Response) -> dict:
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"
    )
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        samesite="none" if is_https else "lax",
        secure=is_https,
    )
    return {"ok": True}


@router.get("/me")
async def me(request: Request) -> dict:
    claims = verify_token(request.cookies.get(COOKIE_NAME, ""))
    if claims is None:
        raise HTTPException(401, "chưa đăng nhập hoặc phiên hết hạn")
    return {"email": claims["sub"], "role": claims["role"]}


def _require_role(request: Request, action: str) -> dict:
    """Guard dùng chung: lấy role từ session cookie, 401/403 theo rbac.can."""
    claims = verify_token(request.cookies.get(COOKIE_NAME, ""))
    if claims is None:
        raise HTTPException(401, "chưa đăng nhập hoặc phiên hết hạn")
    role = claims["role"]
    if not can(role, action):
        raise HTTPException(403, f"role {role} không có quyền {action}")
    return claims


@router.post("/users")
async def create_user_endpoint(request: Request) -> dict:
    """Tạo user (rbac: users.create — chỉ admin). Thân request: email, password, role?"""
    me_claims = _require_role(request, "users.create")
    body = await request.json()
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    role = str(body.get("role", "member"))
    if not email or not password:
        raise HTTPException(400, "email và password bắt buộc")
    if role not in ("admin", "member"):
        raise HTTPException(400, "role chỉ nhận admin|member")

    def _insert() -> str:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
            (admin_count,) = cur.fetchone()
            effective = "admin" if admin_count == 0 else role
            cur.execute(
                "INSERT INTO users (email, password_hash, display_name, role) "
                "VALUES (%s, %s, %s, %s) RETURNING role",
                (email, hash_password(password), email.split("@")[0], effective),
            )
            return cur.fetchone()[0]

    try:
        effective = await run_in_threadpool(_insert)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "email đã tồn tại")
    return {"ok": True, "email": email, "role": effective, "by": me_claims["sub"]}


@router.get("/users")
async def list_users(request: Request) -> dict:
    """Danh sách user (rbac: users.list — chỉ admin), không trả hash."""
    _require_role(request, "users.list")

    def _rows() -> list[dict]:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("SELECT email, display_name, role, created_at FROM users ORDER BY created_at")
            return [
                {"email": r[0], "display_name": r[1], "role": r[2],
                 "created_at": r[3].isoformat() if hasattr(r[3], "isoformat") else str(r[3])}
                for r in cur.fetchall()
            ]

    return {"users": await run_in_threadpool(_rows)}
