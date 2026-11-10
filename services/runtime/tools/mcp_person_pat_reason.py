"""Why a person's PAT could not be used — the sentence they see (spec cross-tenant-person-pat R-6).

Harness component (rules.md §0): **Validation** (a resolvable wait must say WHAT to fix).
``mcp_person_pat`` decides THAT no usable PAT exists (its SQL is unchanged — a run reads
only its own tenant, R-3); this module only looks around, read-only and metadata-only, to
name the reason: the PAT lives in another tenant, it lacks the auto-comment consent, it
expired / was revoked — else "not registered". A failure to look (e.g. row security hides
other tenants) degrades to the generic sentence, never to an error.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.tools.mcp_person_pat_reason")

_ROWS_SQL = """
    SELECT c.tenant_id, c.status, (c.expires_at <= NOW()) AS expired, c.consent_text_version
      FROM mcp_credentials c
      JOIN mcp_servers s ON s.tenant_id = c.tenant_id AND s.server_key = c.server_key
     WHERE c.owner_sub = %s AND c.credential_kind = 'pat'
       AND (c.server_key = %s OR s.credential_system = %s)
     ORDER BY c.updated_at DESC LIMIT 50
"""


def _rows(conn: Any, person: str, server_key: str, system: str) -> list[dict]:
    try:  # a savepoint: a failed look never aborts the caller's transaction
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(_ROWS_SQL, (person, server_key, system))
            return [dict(r) for r in cur.fetchall()]
    except Exception as exc:  # noqa: BLE001 - the reason is a courtesy; the wait still holds
        logger.warning("PAT reason lookup failed: %s", type(exc).__name__)
        return []


def missing_reason(conn: Any, *, tenant_id: str, person: str, server_key: str, system: str,
                   label: str, consent: str | None, fallback: str) -> str:
    """The sentence for "``person`` has no usable PAT for ``system`` in ``tenant_id``".

    ``consent`` is the version the call required (``None`` = any). ``fallback`` is the
    generic "not registered" sentence, returned when nothing more specific is known."""
    rows = _rows(conn, person, server_key, system)
    live = [r for r in rows if r["status"] == "active" and not r["expired"]]
    here = [r for r in live if r["tenant_id"] == tenant_id]
    fix = f"Vào Kết nối của tôi → {label}"
    if here and consent and all(r["consent_text_version"] != consent for r in here):
        return (f"PAT {label} của anh/chị {person} chưa cho phép nhân viên số tự động ghi "
                f"đứng tên anh/chị. {fix}, thu hồi rồi đăng ký lại và tick ô cho phép ghi "
                "tự động; quy trình sẽ tự chạy tiếp từ bước này.")
    elsewhere = sorted({r["tenant_id"] for r in live if r["tenant_id"] != tenant_id})
    if elsewhere and not here:
        return (f"Anh/chị {person} có PAT {label} ở đơn vị {', '.join(elsewhere)} nhưng chưa "
                f"có ở đơn vị {tenant_id} (nơi quy trình này chạy). {fix}, đăng ký lại và "
                f"tick thêm đơn vị {tenant_id}; quy trình sẽ tự chạy tiếp từ bước này.")
    if not live and any(r["tenant_id"] == tenant_id for r in rows):
        return (f"PAT {label} của anh/chị {person} ở đơn vị {tenant_id} đã hết hạn hoặc bị "
                f"thu hồi. {fix} để đăng ký lại; quy trình sẽ tự chạy tiếp từ bước này.")
    return fallback


__all__ = ["missing_reason"]
