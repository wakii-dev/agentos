"""Why an MCP gateway refused a call — the gateway's OWN stated reason (GitLab #1806).

Harness component (rules.md §0): **Observability** of the **Tool** path. A gateway
(aegis/Higress authz-svc, the AgentOS MCP gateway, any other) that answers 4xx usually
says why — ``UC-LC-001 not allowed on tools ict-order-read``, ``Jwt is missing`` — and
that sentence is what lets a human resolve the refusal (grant the use case, log in
again). :func:`rpc <.mcp_wire.rpc>` used to drop it and show only the status.

WHERE THE REASON IS READ (first hit wins, generic — no server name here)
======================================================================
1. response header ``x-authz-reason`` (aegis authz-svc);
2. JSON body ``reason``, else its ``error`` (``{"error":"forbidden","reason":"…"}``);
3. for 401 only, the first line of a short ``text/*`` body (the JWT plugin's
   ``Jwt is missing``).

The reason is text from OUTSIDE shown to a user and written to logs, so it is reduced
to ONE line, control characters stripped, capped at :data:`REASON_MAX_CHARS`, and every
credential-shaped span (the commit gate's pattern set, ``secret_patterns``) plus the
caller's own token value is masked. The bounded ``reason=`` classification and the
``code`` are unchanged — only the message gains ``Lý do từ cổng: …``.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from .mcp_client_hub import McpCallError
from .secret_patterns import mask_secret_patterns

#: ``McpCallError.code`` of a gateway HTTP 401 (the bearer) / 403 (the caller).
GATEWAY_UNAUTHENTICATED, GATEWAY_FORBIDDEN = "unauthenticated", "forbidden"

REASON_HEADER = "x-authz-reason"
#: Codes of aegis (token-exchange-svc ``domain/legacy.ts``) that a new company sign-in of that
#: person clears or may clear: "no token" / "not a jwt" can also be a setting of the identity
#: provider, "not available" / "wrong tenant" an account that is missing in that chain. The wait
#: they open is bounded, and the older bare sentence covered them all. NOT here, a sign-in never
#: helps: ``lc_sso_wrong_issuer``, ``lc_sso_broker_failed``, ``lc_sso_forbidden``.
_SIGN_IN_CODES = ("lc_sso_expired", "lc_sso_cross_tenant_expired", "lc_sso_no_token",
                  "lc_sso_not_jwt", "lc_sso_not_available", "lc_sso_wrong_tenant")
#: The gateway's own reasons (a 403 ``x-authz-reason``, compared whole, case-folded) that mean
#: "I could not use the company sign-in stored for this person" — fixed only by that person
#: signing in again through company SSO. ONE list for every strategy that forwards a person's
#: bearer (``user`` #1877, ``item_actor_sso`` #2082, ``approver_sso`` ADR-0111). Source: aegis
#: authz-svc ``platform/runtime/authz-svc/src/app.ts``: ``token exchange failed: <code>``, or the
#: bare sentence when the refusal has no code (every sign-in refusal of the older release, which
#: may still run in production; #3296). Each code is listed, never matched by its prefix: any
#: other one (``… client_pat_missing: …``) is not a sign-in matter, and a use-case grant denial
#: (``UC-… not allowed on tools …``) is a real denial.
UNUSABLE_SIGN_IN_REASONS = frozenset(
    {"token exchange failed", *(f"token exchange failed: {code}" for code in _SIGN_IN_CODES)})
REASON_MAX_CHARS = 200
#: A text body longer than this is not a one-line reason (an HTML error page …).
_TEXT_BODY_MAX_BYTES = 1024
_MASK = "[đã ẩn]"
#: A caller value shorter than this is not a credential (masking it would shred words).
_SECRET_MIN_CHARS = 8
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]+")


def _header(headers: Mapping[str, str] | None, name: str) -> str:
    for key, value in (headers or {}).items():
        if key.lower() == name:
            return value
    return ""


def _from_body(status: int, body: bytes, content_type: str | None) -> str:
    ctype = (content_type or "").lower()
    if not body:
        return ""
    if "json" in ctype or body.lstrip()[:1] == b"{":
        try:
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            data = None
        if isinstance(data, dict):
            for key in ("reason", "error"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value
            return ""
    if status == 401 and (not ctype or ctype.startswith("text/")) and len(body) <= _TEXT_BODY_MAX_BYTES:
        lines = body.decode("utf-8", "replace").strip().splitlines()
        return lines[0] if lines else ""
    return ""


def sanitize_reason(text: str, *, secrets: Iterable[str] = ()) -> str:
    """One safe display line: secrets masked, control chars gone, length capped."""
    for value in secrets:
        if len(value or "") >= _SECRET_MIN_CHARS:
            text = text.replace(value, _MASK)
    text = mask_secret_patterns(text, _MASK)
    text = " ".join(_CONTROL.sub(" ", text).split())
    if len(text) > REASON_MAX_CHARS:
        text = text[: REASON_MAX_CHARS - 1].rstrip() + "…"
    return text


def gateway_reason(result: Any, *, secrets: Iterable[str] = ()) -> str:
    """The sanitized reason a gateway gave for ``result`` (an ``HttpFetchResult``),
    ``""`` when it gave none."""
    raw = _header(getattr(result, "headers", None), REASON_HEADER) or _from_body(
        result.status_code, result.body or b"", result.content_type)
    return sanitize_reason(raw, secrets=secrets) if raw else ""


def gateway_refusal(result: Any, *, secrets: Iterable[str] = ()) -> McpCallError:
    """The :class:`McpCallError` for a gateway 4xx: 401/403 ⇒ ``reason="auth"`` with the
    401/403 ``code``; any other 4xx ⇒ ``reason="http"``. The message carries the
    gateway's reason when it gave one, else it is the pre-#1806 text byte-for-byte."""
    status = result.status_code
    if status in (401, 403):
        message = f"Cổng MCP từ chối thông tin đăng nhập (HTTP {status})."
        reason, code = "auth", (GATEWAY_UNAUTHENTICATED if status == 401 else GATEWAY_FORBIDDEN)
    else:
        message, reason, code = f"Cổng MCP trả mã lỗi {status}.", "http", ""
    said = gateway_reason(result, secrets=secrets) if 400 <= status < 500 else ""
    if said:
        message = f"{message} Lý do từ cổng: {said}"
    return McpCallError(message, reason=reason, code=code, gateway_reason=said)


def gateway_cannot_use_sign_in(exc: Any) -> bool:
    """A gateway 403 whose own reason is in :data:`UNUSABLE_SIGN_IN_REASONS` (never a guess
    from other text: the sanitized ``gateway_reason`` is compared whole)."""
    return (getattr(exc, "code", "") == GATEWAY_FORBIDDEN
            and str(getattr(exc, "gateway_reason", "") or "").strip().lower()
            in UNUSABLE_SIGN_IN_REASONS)


def item_actor_relogin_message(account: str, system_name: str) -> str:
    """#2082: the gateway could not use ``account``'s company sign-in for an ``item_actor_sso``
    read (:func:`gateway_cannot_use_sign_in`). #2207: no sign-out is asked for — a fresh
    company sign-in through the platform's login page (``mcp_person_session.LOGIN_PATH``;
    the BFF always asks Keycloak for a new sign-in on SSO, ``prompt=login``) hands the new
    token to the run, which then resumes by itself."""
    from .mcp_person_session import LOGIN_PATH

    return (f"{system_name} chưa nhận được phiên đăng nhập công ty hiện tại của {account}, "
            f"thường do phiên đã cũ. {account} đăng nhập lại AgentOS bằng tài khoản công ty "
            f"tại trang đăng nhập ({LOGIN_PATH}) để quy trình chạy tiếp từ bước này.")


def item_actor_upstream_forbidden_message(system_name: str) -> str:
    """#2082: the SYSTEM ITSELF answered 403 (``upstream_forbidden``) to an ``item_actor_sso``
    read. Neutral: such a 403 also covers a record the system will not show (e.g. one that does
    not exist), so it names no person and asks for no grant."""
    return (f"{system_name} từ chối trả dữ liệu cho yêu cầu này (mã 403 của chính hệ thống), "
            "nên chưa có thông tin để kết luận.")


def item_actor_forbidden_message(account: str, system_name: str) -> str:
    """R-4 (spec ams-inc-03-1-aegis): a 403 on an ``item_actor_sso`` read — the named person
    lacks the permission. Data-driven: ``system_name`` is the server's display name."""
    return (f"Monitor {account} không có quyền xem đơn trên {system_name}. "
            "Nhờ cấp quyền hoặc đổi Monitor cho ticket.")


__all__ = ["GATEWAY_FORBIDDEN", "GATEWAY_UNAUTHENTICATED", "REASON_HEADER",
           "REASON_MAX_CHARS", "UNUSABLE_SIGN_IN_REASONS", "gateway_cannot_use_sign_in",
           "gateway_reason", "gateway_refusal", "item_actor_forbidden_message",
           "item_actor_relogin_message", "item_actor_upstream_forbidden_message",
           "sanitize_reason"]
