"""Shared models + helpers for the skill-recording routes.

Split out of routes_recording.py (code-health: keep each routes_*.py under the
400-LOC guardrail). The stateful bits (_active_recordings, the SessionVault
singleton, _get_store/_get_vault/_vault_tenant) deliberately stay in
routes_recording.py — tests + app wiring reference them there — and the
library router imports those from it. This module holds only the stateless
request models + the WebSocket authenticator, shared by both route modules.
"""

from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import AfterValidator, BaseModel

from .auth import Principal
from .config import DEV_AUTH


# ── Models ───────────────────────────────────────────────────────────────────


def _http_url(value: str) -> str:
    """Accept only an absolute ``http(s)://host…`` URL (TD-0527).

    ``target_url`` is opened by the recording browser and shown back to people; a
    ``javascript:`` / ``file:`` / ``data:`` value must be refused at the boundary
    (422), never stored. ONE rule for every recording writer.
    """
    parts = urlsplit(value.strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError("target_url must be an absolute http(s) URL")
    return value.strip()


#: The validated recording target URL — shared by ``RecordingStartBody`` (browser
#: recording) and the device-recording upload body.
HttpTargetUrl = Annotated[str, AfterValidator(_http_url)]


class RecordingStartBody(BaseModel):
    target_url: HttpTargetUrl
    success_pattern: str | None = None
    # R-06/R-07: reuse a previously-captured login session so the recording
    # browser lands already authenticated and we record only the fetch steps.
    session_ref: str | None = None
    # D4: optional team_session_id so the teach path can write a draft-scoped
    # binding (workflow_session_bindings) instead of relying only on global
    # session_worker_binding. The FE wizard passes this from its DraftState.
    team_session_id: str | None = None
    # Portal v2: stable source identity used while the fetch skill does not yet
    # exist. It is valid only together with team_session_id.
    source_key: str | None = None


class TestRunBody(BaseModel):
    dynamic_params: dict[str, str] = {}
    session_id: str | None = None


class RecordingUpdateBody(BaseModel):
    recorded_steps: list[dict] | None = None
    session_phase_end: int | None = None
    # TD-0674: the read/write classification. Replacing ``recorded_steps`` replaces it
    # too — with this value, else NULL (a changed form is re-classified fail-closed,
    # i.e. treated as ``write``). A copy-on-write fork gets this value, never the
    # parent's.
    effect: Literal["read", "write"] | None = None


def ws_authenticate(token: str | None, allowed_roles: tuple[str, ...] | None = None) -> Principal:
    """Validate a JWT for WebSocket connections (no Depends on a WS route)."""
    if not token:
        raise HTTPException(401, "missing token")
    import jwt as pyjwt
    from .auth import _decode_dev, _decode_keycloak, principal_from_claims

    try:
        claims = _decode_dev(token) if DEV_AUTH else _decode_keycloak(token)
    except pyjwt.PyJWTError:
        raise HTTPException(401, "invalid token")
    # ONE canonical claims→Principal mapping shared with HTTP current_principal.
    principal = principal_from_claims(claims)
    if allowed_roles and not principal.has_any(list(allowed_roles)):
        raise PermissionError("forbidden")
    return principal


async def ensure_reused_session_alive(vault, session_ref: str, *, tenant_id: str):
    """TD-0163: probe a REUSED login capture (``recording_start`` ``body.session_ref``)
    for liveness BEFORE recording against it.

    A DEAD/expired/revoked verdict FAILS LOUD (HTTP 409, clear reason) instead of
    silently recording against a logged-out portal — a dead capture would land the
    recording on a login page, so it captures login steps rather than the intended
    authenticated fetch (silent-wrong at the boundary). An UNKNOWN verdict (probe infra
    unavailable / not conclusive) DEGRADES to resolvable: teaching is interactive +
    user-present and the downstream test-run / replay liveness gate remains the backstop,
    so an infra hiccup never blocks teaching.

    Reuses the ONE keyed probe producer (``session_outcome.probe_session_outcome_for_key``)
    — no new probe, no per-portal logic (rules.md §0: generic tier). A metadata-dead
    (expired/revoked) capture is convicted WITHOUT a browser (fast, pool-free); an
    inconclusive one escalates to the shared browser probe.

    Returns the :class:`ProbeOutcome` (alive/unknown) when recording may proceed; raises
    :class:`fastapi.HTTPException` (409) when the reused session is dead.
    """
    from services.runtime.session_outcome import probe_session_outcome_for_key
    from services.runtime.session_probe_types import ProbeStatus

    outcome = await probe_session_outcome_for_key(vault, session_ref, tenant_id=tenant_id)
    if outcome.status is ProbeStatus.DEAD:
        raise HTTPException(
            409,
            {
                "error": "SESSION_NOT_ALIVE",
                "reason": outcome.reason.value,
                "message": (
                    "Phiên đăng nhập bạn chọn để ghi đã hết hạn hoặc bị thu hồi "
                    f"({outcome.reason.value}). Hãy đăng nhập lại phiên đó ở mục "
                    "'Phiên truy cập' rồi thử lại — hoặc ghi mới bằng cách đăng nhập "
                    "trong lúc ghi (không chọn phiên có sẵn)."
                ),
            },
        )
    return outcome

def ensure_skill_row(store, cursor, *, skill_id: str, tenant_id: str,
                     skill_type: str = "fetch", name: str | None = None) -> None:
    """Idempotently create the ``skills`` row a recording hangs off.

    ``skill_recordings.skill_id`` is a FK → ``skills(id)`` in v3 (v2 pointed at
    ``agents(agent_id)``  naming-ignore: names the v2 FK target), and the real skill
    factory is the proposal/compose path
    (T-2/T-31). The carried v1 teach-a-recording lane records against an id the caller
    supplies, so it must materialise that parent or every INSERT fails the FK. Columns
    without a DDL default (``tenant_id``, ``skill_type``, ``name``) are supplied; the
    rest take their defaults (``status='draft'``, ``visibility='personal'``).

    TENANT GUARD — ``skills.id`` is a GLOBAL primary key while ``tenant_id`` is a
    separate NOT NULL column, and the id here is CALLER-supplied. So
    ``ON CONFLICT (id) DO NOTHING`` is silent on the one case that matters: the id
    already exists under a DIFFERENT tenant. The recording would then FK-attach to
    another tenant's skill (its own row keeps its own ``tenant_id``, so nothing looks
    wrong locally) — a cross-tenant parent, created silently. Fail loud instead
    (409, rules.md §0 invariant 4), mirroring ``ensure_reused_session_alive`` above:
    the caller's tenant is verified against the row that actually exists, whether we
    just inserted it or found it.
    """
    store._exec(
        cursor,
        "INSERT INTO skills (id, tenant_id, skill_type, name) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
        (skill_id, tenant_id, skill_type, name or skill_id.replace("_", " ").title()),
    )
    row = store._fetchone(
        cursor, "SELECT tenant_id FROM skills WHERE id = %s", (skill_id,))
    owner = (dict(row).get("tenant_id") if row else None) or ""
    if owner != tenant_id:
        raise HTTPException(
            409,
            {
                "error": "SKILL_TENANT_MISMATCH",
                "message": (
                    f"Kỹ năng '{skill_id}' đã thuộc một đơn vị khác, không thể gắn "
                    f"bản ghi của đơn vị này vào đó. Hãy dùng một mã kỹ năng khác "
                    f"hoặc tạo kỹ năng mới rồi ghi lại."
                ),
            },
        )
