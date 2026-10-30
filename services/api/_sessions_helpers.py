"""Pure helpers for the ``/sessions/*`` route owners — TTL derivation, workflow
binding display and default session naming.

Split out of ``routes_sessions.py`` (code-health 400-LOC route guardrail, MR394
package 2A.1). Behaviour-preserving move: every function body, log message and
return shape is byte-identical to the pre-split version. ``routes_sessions``
re-exports each name, so the historical import surface
(``from services.api.routes_sessions import _jwt_ttl_seconds`` etc.) still works.

The logger deliberately keeps the ORIGINAL ``agentos.api.routes_sessions`` name
so the emitted log stream (logger name included) is unchanged by the split.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from services.time_utils import utc_now_iso as _iso_now  # noqa: F401 — compatibility re-export

logger = logging.getLogger("agentos.api.routes_sessions")


def _session_ttl_seconds(captured: Any) -> int | None:
    """Best-effort TTL (seconds from now) for a captured portal session, so the vault
    entry expires when the portal credential actually does.

    Two sources (a portal may use either or both):
      • a JWT ``exp`` claim — from a ``jwt`` field or any cookie value that parses as a JWT;
      • a cookie ``expires`` (Playwright storage_state cookies carry a unix-epoch
        ``expires``; a session cookie uses -1/0 and is ignored).
    Picks the LONGEST-lived signal (a portal pairs a short access token with a longer
    session/refresh cookie). Returns None ONLY when NEITHER source yields an expiry —
    which the liveness layer now treats as "unknown" (NOT "alive forever"), so a
    cookie-only session no longer reads as immortal (bug 2.2). Capped at 7 days."""
    import jwt as pyjwt

    def _exp(tok: str) -> int | None:
        try:
            c = pyjwt.decode(tok, options={"verify_signature": False})
            return int(c["exp"]) if c.get("exp") else None
        except Exception:
            return None

    now = int(time.time())
    exps: list[int] = []  # absolute unix-epoch expiries from any source
    if isinstance(captured, dict):
        if isinstance(captured.get("jwt"), str):
            if (e := _exp(captured["jwt"])):
                exps.append(e)
        for c in captured.get("cookies", []) or []:
            if not isinstance(c, dict):
                continue
            v = c.get("value")
            if isinstance(v, str) and v.count(".") == 2 and (e := _exp(v)):
                exps.append(e)
            # Cookie expiry (Playwright: epoch seconds; -1/0/absent = session cookie).
            ce = c.get("expires")
            if isinstance(ce, (int, float)) and ce > now:
                exps.append(int(ce))
    # Pick the LONGEST-lived signal (see docstring), capped so a token claiming an
    # absurd lifetime can't keep a dead session "alive".
    _MAX_TTL = 7 * 24 * 3600
    ttls = [max(1, e - now) for e in exps]
    if not ttls:
        logger.info("session capture TTL: no JWT exp / cookie expiry found → expires_at NULL (unknown)")
        return None
    best = min(max(ttls), _MAX_TTL)
    logger.info("session capture TTL: chose %ss (~%dh) from %d signal(s)", best, best // 3600, len(ttls))
    return best


def _captured_session_payload(cookies: Any, session_id: str) -> dict:
    """The capture body as the dict the vault stores, or a 422 ``VALIDATION_ERROR`` (#1615).

    Shapes + why: ``runtime.session_state.normalize_captured_session``. A body no session
    reader can decode used to be stored as ``captured`` and then refused by every run start
    with a 409 the user could not clear; it now fails at the capture that sent it."""
    from services.runtime.session_state import normalize_captured_session

    from .errors import workflow_problem
    try:
        return normalize_captured_session(cookies)
    except ValueError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Dữ liệu phiên đăng nhập không hợp lệ: {exc}.",
            detail_en=f"The captured login data is invalid: {exc}.",
            resolution="Gửi storage_state {cookies, origins} hoặc danh sách cookie.",
            resolution_en="Send a storage_state {cookies, origins} object or a cookie list.",
            scope="session", field="cookies", resource_id=session_id,
        ) from None


# Back-compat alias (was JWT-only); callers may still import the old name.
_jwt_ttl_seconds = _session_ttl_seconds


def _bound_workflows(store, session_key: str, tenant_id: str) -> list[dict]:
    """Return DISTINCT published-scope workflows bound to ``session_key`` (T6/R-05).

    Source: workflow_session_bindings (scope='published') JOIN workflows, tenant-scoped.
    Cap 200 to avoid runaway queries. Returns [] when none found or on any error
    (fail-open — missing binding display is UI-only, must never block list_sessions)."""
    if not session_key or not tenant_id:
        return []
    try:
        with store._conn() as c:
            rows = store._fetchall(
                c,
                "SELECT DISTINCT wsb.workflow_id, w.name "
                "FROM workflow_session_bindings wsb "
                "JOIN workflows w ON w.id = wsb.workflow_id "
                "WHERE wsb.session_key = %s AND wsb.scope = 'published' "
                "AND w.tenant_id = %s "
                "ORDER BY w.name "
                "LIMIT 200",
                (session_key, tenant_id),
            )
        return [{"workflow_id": (store._row(r) or {}).get("workflow_id"),
                 "name": (store._row(r) or {}).get("name")} for r in rows
                if (store._row(r) or {}).get("workflow_id")]
    except Exception:  # noqa: BLE001 - binding display is best-effort
        logger.debug("_bound_workflows failed for session=%s", session_key, exc_info=True)
        return []


def _default_session_name(source_system: str, entity: str | None = None, *,
                          portal_display_name: str | None = None,
                          context_label: str | None = None) -> str:
    """Sinh tên mặc định cho session — SoT duy nhất, gọi từ mọi đường tạo session.

    Format: ``{portal} · {context} · {dd/MM HH:mm}``
    - portal = portal_display_name nếu có, else labels dict, else source_system slug,
               else "Phiên đăng nhập" (KHÔNG bao giờ "unknown"/rỗng).
    - context = context_label (team draft name / worker display_name) nếu có, else bỏ.
    - entity đặt sau portal khi có (ví dụ HNI/HCM/DAG).
    """
    # portal label: truyền vào > hardcoded labels > slug > fallback trung tính
    _labels = {"cqt_portal": "CQT", "bi_report": "BI", "einvoice": "E-Invoice"}
    portal = (portal_display_name
              or _labels.get(source_system or "")
              or (source_system or "").strip()
              or "Phiên đăng nhập")
    suffix = f" {entity}" if entity else ""
    timestamp = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m %H:%M")
    parts = [f"{portal}{suffix}"]
    if context_label and context_label.strip():
        parts.append(context_label.strip())
    parts.append(timestamp)
    return " · ".join(parts)
