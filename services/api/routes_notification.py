"""REST API routes for Notification Management portal.
Routes API cho quản lý Notification trên portal.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException

from services.api.config import settings
from services.runtime.db_pool import pooled_connection
from services.api.auth import current_principal
from services.time_utils import utc_now_iso as _now

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/notifications", tags=["notifications"], dependencies=[Depends(current_principal)])


# ---------------------------------------------------------------------------
# DB helpers / Hàm hỗ trợ DB
# ---------------------------------------------------------------------------


def _conn():
    """Scoped DB connection via the canonical pool (TD-0274) — same commit-on-exit /
    rollback-on-error contract as the raw connect it replaced."""
    return pooled_connection(settings.db_url)


def _ensure_tables() -> None:
    """Create notification tables if they don't exist."""
    try:
        with _conn() as c:
            c.execute("""
                CREATE TABLE IF NOT EXISTS notification_templates (
                    name TEXT PRIMARY KEY,
                    content TEXT,
                    updated_by TEXT,
                    updated_at TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS notification_escalation_groups (
                    chain_id TEXT PRIMARY KEY,
                    group_id TEXT,
                    updated_by TEXT,
                    updated_at TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS notification_role_overrides (
                    id SERIAL PRIMARY KEY,
                    chain_id TEXT,
                    role TEXT,
                    emails TEXT,
                    updated_by TEXT,
                    updated_at TEXT,
                    UNIQUE(chain_id, role)
                )
            """)
            c.commit()
    except Exception as exc:
        logger.warning("_ensure_tables failed (DB may not be available): %s", exc)


_ensure_tables()


def _db_query(sql: str, params: tuple = ()) -> list[dict]:
    with _conn() as c:
        rows = c.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def _db_execute(sql: str, params: tuple = ()) -> None:
    with _conn() as c:
        c.execute(sql, params)
        c.commit()


# ---------------------------------------------------------------------------
# Settings helper — uses config.settings directly
# ---------------------------------------------------------------------------


def _settings_dict() -> dict:
    return {
        "enabled": settings.fptchat_enabled,
        "base_url": settings.fptchat_base_url,
        "rate_limit_rpm": settings.fptchat_rate_limit_rpm,
        "timeout_s": settings.fptchat_timeout_s,
        "max_retries": settings.fptchat_max_retries,
        "escalation_group": settings.fptchat_escalation_group,
    }


# ---------------------------------------------------------------------------
# Health + Stats / Sức khoẻ + Thống kê
# ---------------------------------------------------------------------------


@router.get("/health")
async def notification_health() -> dict:
    from services.integrations.fptchat.client import (
        _cb_failure_count,
        _CB_FAILURE_THRESHOLD,
    )

    cfg = _settings_dict()
    circuit_state = "open" if _cb_failure_count >= _CB_FAILURE_THRESHOLD else "closed"
    return {
        "enabled": cfg["enabled"],
        "circuit_state": circuit_state,
        "circuit_failures": _cb_failure_count,
        "rate_limit_rpm": cfg["rate_limit_rpm"],
        "base_url": cfg["base_url"],
    }


@router.get("/stats")
async def notification_stats() -> dict:
    return {"total_sent_24h": 0, "total_failed_24h": 0, "success_rate": 0.0, "note": "Connect to ELK for real stats"}


@router.get("/recent")
async def notification_recent(limit: int = 50) -> dict:
    return {"notifications": [], "total": 0, "limit": limit}


@router.get("/report")
async def notification_report(days: int = 7) -> dict:
    return {"days": days, "data": []}


# ---------------------------------------------------------------------------
# Templates CRUD / CRUD Templates
# ---------------------------------------------------------------------------


@router.get("/templates")
async def list_templates() -> dict:
    from services.notifications.templates import _load_templates

    yaml_templates = _load_templates()
    db_overrides = _db_query("SELECT name, content, updated_by, updated_at FROM notification_templates")
    db_map = {r["name"]: r for r in db_overrides}

    result = []
    for name, content in yaml_templates.items():
        if name in db_map:
            result.append({"name": name, "content": db_map[name]["content"], "source": "db", "updated_by": db_map[name]["updated_by"], "updated_at": db_map[name]["updated_at"]})
        else:
            result.append({"name": name, "content": content, "source": "yaml", "updated_by": "", "updated_at": ""})
    return {"templates": result, "total": len(result)}


@router.get("/templates/{name}")
async def get_template(name: str) -> dict:
    from services.notifications.templates import _load_templates

    rows = _db_query("SELECT content, updated_by, updated_at FROM notification_templates WHERE name = %s", (name,))
    if rows:
        return {"name": name, "content": rows[0]["content"], "source": "db", "updated_by": rows[0]["updated_by"], "updated_at": rows[0]["updated_at"]}

    yaml_templates = _load_templates()
    if name in yaml_templates:
        return {"name": name, "content": yaml_templates[name], "source": "yaml", "updated_by": "", "updated_at": ""}

    raise HTTPException(status_code=404, detail=f"Template '{name}' not found")


@router.put("/templates/{name}")
async def update_template(name: str, body: dict) -> dict:
    content = body.get("content", "")
    updated_by = body.get("updated_by", "")
    if not content:
        raise HTTPException(status_code=422, detail="content is required")

    now = _now()
    _db_execute(
        "INSERT INTO notification_templates (name, content, updated_by, updated_at) "
        "VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (name) DO UPDATE SET content=excluded.content, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
        (name, content, updated_by, now),
    )

    from services.notifications.templates import reload_templates
    reload_templates()

    return {"name": name, "status": "updated"}


@router.post("/templates/{name}/reset")
async def reset_template(name: str) -> dict:
    _db_execute("DELETE FROM notification_templates WHERE name = %s", (name,))

    from services.notifications.templates import reload_templates
    reload_templates()

    return {"name": name, "status": "reset_to_default"}


# ---------------------------------------------------------------------------
# Test Send / Gửi thử
# ---------------------------------------------------------------------------


@router.post("/test-send")
async def test_send(body: dict) -> dict:
    recipient = body.get("recipient", "")
    event_type = body.get("event_type", "custom")
    data = body.get("data", {})

    if not recipient:
        raise HTTPException(status_code=422, detail="recipient email is required")

    from services.notifications.service import NotificationEvent, notify

    event = NotificationEvent(event_type=event_type, data=data, recipients=[recipient], trace_id="test-send")
    result = notify(event)
    return {"sent": result.sent, "error": result.error, "trace_id": result.trace_id}


# ---------------------------------------------------------------------------
# Config / Cấu hình
# ---------------------------------------------------------------------------


@router.get("/config")
async def get_config() -> dict:
    return _settings_dict()


@router.get("/bot-info")
async def get_bot_info() -> dict:
    cfg = _settings_dict()
    if not cfg["enabled"]:
        return {"error": "FPT Chat not configured"}

    from services.integrations.fptchat import FPTChatClient

    client = FPTChatClient()
    healthy = client.health_check()
    return {"healthy": healthy, "base_url": cfg["base_url"]}


# ---------------------------------------------------------------------------
# Escalation Groups / Nhóm escalation
# ---------------------------------------------------------------------------


@router.get("/escalation-groups")
async def list_escalation_groups() -> dict:
    rows = _db_query("SELECT chain_id, group_id, updated_by, updated_at FROM notification_escalation_groups ORDER BY chain_id")
    return {"groups": [{"chain_id": r["chain_id"], "group_id": r["group_id"], "updated_by": r["updated_by"], "updated_at": r["updated_at"]} for r in rows]}


@router.put("/escalation-groups")
async def update_escalation_groups(body: dict) -> dict:
    groups: list[dict] = body.get("groups", [])
    now = _now()
    for g in groups:
        chain_id = g.get("chain_id", "")
        group_id = g.get("group_id", "")
        updated_by = g.get("updated_by", "")
        if not chain_id or not group_id:
            continue
        _db_execute(
            "INSERT INTO notification_escalation_groups (chain_id, group_id, updated_by, updated_at) "
            "VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (chain_id) DO UPDATE SET group_id=excluded.group_id, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            (chain_id, group_id, updated_by, now),
        )
    return {"status": "updated", "count": len(groups)}


# ---------------------------------------------------------------------------
# Role Overrides / Override vai trò
# ---------------------------------------------------------------------------


@router.get("/role-overrides")
async def list_role_overrides() -> dict:
    rows = _db_query("SELECT id, chain_id, role, emails, updated_by, updated_at FROM notification_role_overrides ORDER BY chain_id, role")
    return {"overrides": [{"id": r["id"], "chain_id": r["chain_id"], "role": r["role"], "emails": json.loads(r["emails"]), "updated_by": r["updated_by"], "updated_at": r["updated_at"]} for r in rows]}


@router.put("/role-overrides")
async def update_role_overrides(body: dict) -> dict:
    overrides: list[dict] = body.get("overrides", [])
    now = _now()
    for o in overrides:
        chain_id = o.get("chain_id", "")
        role = o.get("role", "")
        emails = o.get("emails", [])
        updated_by = o.get("updated_by", "")
        if not chain_id or not role or not emails:
            continue
        _db_execute(
            "INSERT INTO notification_role_overrides (chain_id, role, emails, updated_by, updated_at) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (chain_id, role) DO UPDATE SET emails=excluded.emails, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            (chain_id, role, json.dumps(emails), updated_by, now),
        )
    return {"status": "updated", "count": len(overrides)}
