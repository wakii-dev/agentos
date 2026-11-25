"""Admin API for a tenant's named FPT Chat bots (spec hr-07b-econtract-signing-reminder R-23).

  - ``PUT /admin/notify/bots/{name}`` — ``{tenant, token}``: store or replace the token of
    bot ``name`` for ``tenant`` in the encrypted vault (``notifications.bots.put_token``).
    A ``notify_send`` step with ``config.bot: name`` then speaks as that bot.

SECURITY: deny-by-default — ``notify.bot.admin`` (platform admin, cross-tenant). The body is
validated here, not by FastAPI, so a 422 never echoes the token; no response, log line or
audit row carries it (the audit names the tenant + bot only). Mounted through
``routes_admin_flags.router``.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["admin-notify-bots"])

_PERM = "notify.bot.admin"
_MAX_TOKEN = 512
_SCOPE = dict(scope="admin_notify_bots", phase="admin",
              phase_label="Bot FChat", phase_label_en="FPT Chat bots")


def _get_store():
    from .app import get_store
    return get_store()


def _vault():
    from .routes_sessions import _get_vault
    return _get_vault()


def _invalid(reason: str, detail: str, detail_en: str, name: str):
    return workflow_problem("VALIDATION_ERROR", detail=f"{detail} Chưa có gì được lưu.",
                            detail_en=f"{detail_en} Nothing was saved.", resource_id=name,
                            extensions={"reason": reason}, **_SCOPE)


def _token(body: Any, name: str) -> tuple[str, str]:
    """``(tenant, token)`` of the body; a refusal never repeats the token."""
    if not isinstance(body, dict) or set(body) - {"tenant", "token"}:
        raise _invalid("bad_body", "Nội dung phải có đúng hai trường tenant và token.",
                       "The body must hold exactly tenant and token.", name)
    token = body.get("token")
    if (not isinstance(token, str) or not token.strip() or len(token) > _MAX_TOKEN
            or any(c.isspace() for c in token)):
        raise _invalid("bad_token", "Token bot trống, có khoảng trắng hoặc quá dài.",
                       "The bot token is empty, has whitespace or is too long.", name)
    return normalize_tenant_slug_or_problem(str(body.get("tenant") or "")), token


@router.put("/admin/notify/bots/{name}")
@canonical_errors("VALIDATION_ERROR")
async def put_notify_bot(name: str, body: Any = Body(...),
                         p: Principal = Depends(require_permission(_PERM))) -> dict:
    from ..notifications import bots

    try:
        bots.check_name(name)
    except ValueError:
        raise _invalid("bad_name", "Tên bot chỉ gồm chữ thường, số, dấu gạch dưới (2–40 ký tự).",
                       "A bot name is lowercase letters, digits, underscore (2-40).",
                       name[:40]) from None
    tenant, token = _token(body, name)
    bots.put_token(_vault(), tenant_id=tenant, name=name, token=token, actor=p.username)
    _get_store().audit(event_type="notify.bot.set", actor=p.username, tenant_id=tenant,
                       payload={"bot": name})
    return {"bot": name, "tenant": tenant, "configured": True}
