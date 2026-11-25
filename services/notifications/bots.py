"""Named FPT Chat bots per tenant (spec hr-07b-econtract-signing-reminder R-23, AD-25).

Harness components: **Security** (the bot token lives in the tenant's encrypted vault, never
in a pack, a response, a log line or an audit row) and **Tool** (a ``notify_send`` step picks
WHICH bot speaks with ``config.bot``; without it the platform's default bot speaks, as before).

The token rides the ONE vault door, ``api_credentials.put_api_secret`` / ``load_api_secret``
(Fernet ``SessionVault``) under ``api_cred:{tenant}:fptchat_bot.{name}:token``. Only the
``notify_send`` service reader is bound to it, so no other worker can read it.
A step that names a bot the tenant has no token for fails loud (``NOTIFY_BOT_NOT_CONFIGURED``):
it never falls back to another bot.
"""
from __future__ import annotations

import re
from typing import Any

BOT_KEY = "bot"
NAME = re.compile(r"[a-z][a-z0-9_]{1,39}\Z")
#: The service reader bound to every bot token (``SessionVault`` worker binding).
READER = "notify_send"
_KIND = "token"


class BotNotConfigured(ValueError):
    """The step names a bot the tenant has no token for (permanent: a retry cannot fix it)."""


def op_ref(name: str) -> str:
    return f"fptchat_bot.{name}"


def check_name(name: Any) -> str:
    """The bot name, or ``ValueError`` (``NOTIFY_BOT_INVALID``) when it is not one."""
    if not isinstance(name, str) or not NAME.match(name):
        raise ValueError(f"NOTIFY_BOT_INVALID: bot name {name!r} must match {NAME.pattern}")
    return name


def config_problems(step: dict) -> list[str]:
    """Lint/install problems of ``config.bot`` (empty = valid / absent)."""
    cfg = (step.get("config") or {}) if isinstance(step, dict) else {}
    if not isinstance(cfg, dict) or BOT_KEY not in cfg:
        return []
    try:
        check_name(cfg[BOT_KEY])
    except ValueError as exc:
        return [f"step {step.get('id')!r}: {exc}"]
    return []


def put_token(vault: Any, *, tenant_id: str, name: str, token: str, actor: str) -> None:
    """Store (or replace) ``name``'s token for ``tenant_id``; binds the notify reader."""
    from services.runtime.api_credentials import put_api_secret

    put_api_secret(vault, tenant_id=tenant_id, op_ref=op_ref(check_name(name)), kind=_KIND,
                   secret=token, worker_id=READER, actor=actor)


def token_for(config: dict, tenant_id: str, *, vault: Any = None) -> str | None:
    """The token of the bot ``config.bot`` names for ``tenant_id``; ``None`` when the step
    names no bot (the default bot speaks). Raises :class:`BotNotConfigured` when the tenant
    has no token for that bot, ``ValueError`` on a bad name."""
    name = (config or {}).get(BOT_KEY)
    if name is None:
        return None
    check_name(name)
    from services.runtime.api_credentials import load_api_secret

    if vault is None:
        from services.runtime.session_vault import SessionVault
        vault = SessionVault()
    token = load_api_secret(vault, tenant_id=tenant_id, op_ref=op_ref(name), kind=_KIND,
                            caller_kind="service", caller_worker_id=READER)
    if not token:
        raise BotNotConfigured(f"NOTIFY_BOT_NOT_CONFIGURED: tenant {tenant_id!r} has no token "
                               f"for bot {name!r} (PUT /admin/notify/bots/{name})")
    return token


__all__ = ["BOT_KEY", "BotNotConfigured", "READER", "check_name", "config_problems",
           "op_ref", "put_token", "token_for"]
