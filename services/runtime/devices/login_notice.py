"""Tell a person that a site on their machine needs them to sign in (spec
teach-recorded-workflow-e2e R-13 / D-11). Harness mapping (rules §0): **Governance**
(HITL — the sign-in is always done by the person, Q1) + **Observability** (audit
``device.probe.notified``).

One notice, three doors, no second path:

* Portal + Cowork — a ``login_required`` task in the existing HITL inbox through its ONE
  writer ``human_inbox.create_task`` (``GET /tasks/pending``; Cowork reads the same
  inbox). A parked run already has its task from ``session_resume.park_login_wait``,
  so the run path asks for FPT Chat only (``inbox=False``).
* FPT Chat — ``services.notifications.service.send_text`` (the one notification path:
  metered ``agentos_notify_send_total``, never raises), to the owner's e-mail.

De-dup is a DATA fact: a probe notifies only when this call is the one that moved
``device_session_probes.notified_at`` from NULL (:func:`claim_probe_notice`) — the
row itself is unique per (workflow, firing, origin, profile_key). Best-effort by
design: a failed notice is logged + counted and never fails the probe or the run.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.devices.login_notice")

REASON_LOGIN_REQUIRED = "login_required"
REASON_OFFLINE = "offline"
REASON_LOGIN_TIMEOUT = "login_timeout"

_TEXT = {
    REASON_LOGIN_REQUIRED: "🔐 Cần đăng nhập {site}{row} trên máy của anh chị{wf}. "
                           "Trang đăng nhập đã được mở sẵn trên máy — đăng nhập xong bấm "
                           "\"Tôi đã đăng nhập\".",
    REASON_OFFLINE: "💤 Máy của anh chị đang tắt hoặc chưa mở Cowork{wf}. Hãy mở máy và "
                    "Cowork để kiểm tra đăng nhập {site}{row} trước giờ chạy.",
    REASON_LOGIN_TIMEOUT: "⛔ Quá thời gian chờ đăng nhập {site}{row}{wf} — lượt chạy đã "
                          "dừng (login_timeout). Đăng nhập rồi chạy lại.",
}


def claim_probe_notice(store: Any, *, probe_id: str) -> dict | None:
    """The probe row when THIS call claimed its one notice, else None (already sent)."""
    with store._conn() as connection:  # noqa: SLF001
        row = store._fetchone(  # noqa: SLF001
            connection,
            "UPDATE device_session_probes SET notified_at = NOW() "
            "WHERE probe_id = ? AND notified_at IS NULL "
            "AND result IN ('login_required', 'offline') "
            "RETURNING probe_id, tenant_id, device_id, origin, url, row_label, workflow_id, "
            "result", (probe_id,))
        if row is None:
            return None
        owner = store._fetchone(  # noqa: SLF001
            connection, "SELECT user_sub FROM edge_devices WHERE device_id = ?",
            (dict(row)["device_id"],))
    return {**dict(row), "user_sub": dict(owner or {}).get("user_sub")}


def _owner_email(store: Any, *, tenant_id: str, user_sub: str,
                 workflow_id: str | None) -> str | None:
    """The owner's FPT Chat address: the sub when it is an e-mail, else the workflow's
    ``owner`` row in ``notify_recipients`` (T-5 data, e-mail from the Keycloak claim)."""
    if "@" in (user_sub or ""):
        return user_sub
    if not workflow_id:
        return None
    with store._conn() as connection:  # noqa: SLF001
        row = store._fetchone(  # noqa: SLF001
            connection,
            "SELECT email FROM notify_recipients WHERE tenant_id = ? AND workflow_id = ? "
            "AND role = 'owner' AND status = 'active' ORDER BY added_at LIMIT 1",
            (tenant_id, workflow_id))
    return dict(row)["email"] if row else None


def _message(reason: str, *, origin: str, row_label: str | None,
             workflow_name: str | None) -> str:
    return _TEXT[reason].format(site=origin, row=f" cho {row_label}" if row_label else "",
                                wf=f" (quy trình \"{workflow_name}\")" if workflow_name else "")


async def notify(store: Any, *, reason: str, tenant_id: str, user_sub: str, origin: str,
                 url: str | None = None, row_label: str | None = None,
                 workflow_id: str | None = None, workflow_name: str | None = None,
                 run_id: str | None = None, step_id: str | None = None,
                 probe_id: str | None = None, inbox: bool = True) -> dict:
    """Send one notice. Returns ``{"inbox": task_id|None, "fptchat": bool}``."""
    text = _message(reason, origin=origin, row_label=row_label, workflow_name=workflow_name)
    out: dict[str, Any] = {"inbox": None, "fptchat": False}
    if inbox:
        try:
            from ..human_inbox import create_task
            from ..session_resume import LOGIN_TASK_TYPE, login_task_title

            out["inbox"] = await create_task(
                task_type=LOGIN_TASK_TYPE, title=login_task_title(origin), description=text,
                input_fields=[{"name": "login", "label": "Đăng nhập hệ thống",
                               "type": "session_login", "required": True,
                               "target_url": url or origin, "probe_id": probe_id or "",
                               "row_label": row_label or ""}],
                timeout_seconds=4 * 3600, tenant_id=tenant_id, worker_id="",
                workflow_id=workflow_id, run_id=run_id, step_id=step_id, assignee=user_sub,
                source_system=origin, store=store)
        except Exception as exc:  # noqa: BLE001 — a notice must never fail the probe/run
            logger.warning("login notice inbox failed reason=%s: %s", reason, exc)
    email = await asyncio.to_thread(_owner_email, store, tenant_id=tenant_id,
                                    user_sub=user_sub, workflow_id=workflow_id)
    if email:
        from services.notifications.service import send_text

        result = await asyncio.to_thread(send_text, [email], text, tenant_id=tenant_id)
        out["fptchat"] = bool(result.sent)
    else:
        logger.info("login notice has no FPT Chat address (sub=%s wf=%s)", user_sub, workflow_id)
    store.audit(event_type="device.probe.notified", run_id=run_id, actor="system:devices",
                tenant_id=tenant_id,
                payload={"reason": reason, "probe_id": probe_id, "step_id": step_id,
                         "origin": origin, "inbox": out["inbox"], "fptchat": out["fptchat"]})
    return out


async def notify_probe(store: Any, probe_id: str, *, workflow_name: str | None = None) -> bool:
    """The one notice for a probe whose result is ``login_required`` / ``offline``."""
    probe = await asyncio.to_thread(claim_probe_notice, store, probe_id=probe_id)
    if probe is None:
        return False
    await notify(store, reason=probe["result"], tenant_id=probe["tenant_id"],
                 user_sub=probe.get("user_sub") or "", origin=probe["origin"],
                 url=probe.get("url"), row_label=probe.get("row_label"),
                 workflow_id=probe.get("workflow_id"), workflow_name=workflow_name,
                 probe_id=probe_id)
    return True


__all__ = ["REASON_LOGIN_REQUIRED", "REASON_LOGIN_TIMEOUT", "REASON_OFFLINE",
           "claim_probe_notice", "notify", "notify_probe"]
