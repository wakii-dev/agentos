"""Local auth primitives: scrypt password hashing + JWT session tokens (P1).

Spec: docs/specs/company-live-map.html R-1 / docs/plans/platform-build-plan.html
task 1.1. Decisions (docs/decisions.md):

- Passwords: ``hashlib.scrypt`` (n=2**14, r=8, p=1), stored as
  ``scrypt$<n>$<r>$<p>$<salt_hex>$<hash_hex>`` — no extra dependency.
- Sessions: JWT HS256, TTL 7 days ABSOLUTE (no refresh token in Phase 1 —
  expiry means log in again). Carried in an httpOnly + SameSite=Strict cookie;
  CSRF is handled by same-origin (Vite proxy), not by a separate token.
- Secret: ``AGENTOS_AUTH_SECRET``. Missing/empty ⇒ fail loud (AuthSecretError)
  — never sign or verify against an empty key.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
import uuid

import jwt

SESSION_TTL_S = 7 * 24 * 3600
COOKIE_NAME = "agentos_session"
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


class AuthSecretError(RuntimeError):
    """AGENTOS_AUTH_SECRET missing/empty — api must not run without it."""


def auth_secret() -> str:
    secret = os.environ.get("AGENTOS_AUTH_SECRET", "")
    if not secret:
        raise AuthSecretError(
            "AGENTOS_AUTH_SECRET chưa set — copy .env.example sang .env và điền "
            "`openssl rand -hex 32` (fail-closed, xem .env.example)"
        )
    return secret


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p)
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def issue_token(email: str, role: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"sub": email, "role": role, "iat": now, "exp": now + SESSION_TTL_S, "jti": uuid.uuid4().hex},
        auth_secret(),
        algorithm="HS256",
    )


def verify_token(token: str) -> dict | None:
    """Return claims (``sub``/``role``) or None on any failure incl. expiry."""
    try:
        return jwt.decode(token, auth_secret(), algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return None
