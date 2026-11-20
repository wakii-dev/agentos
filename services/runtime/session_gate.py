"""Session liveness gate + owner alert for the run-start pre-flight (R-09).

Harness components: **Validation** (is every required login still usable?) and
**AgentOS/Governance** (tell the owner which session to fix). Reads vault
METADATA only — never decrypts a credential — and returns the dead-session rows
the run-start gate turns into its refusal.

Extracted verbatim from ``session_preflight`` (MR !394 Stage 10, package 2A.1) to
keep every source file inside the 500-LOC budget. Signatures, the reason
vocabulary (``missing`` / ``revoked`` / ``expired`` / ``unknown`` /
``not_captured``) and the alert wording are unchanged, and ``session_preflight``
re-exports both functions so no caller import changed.

STATUS (MR394 package 2B): the typed replacement for this dead-only producer is
``services.runtime.session_outcome.metadata_outcome`` — same metadata rules, but it
returns a full ``ProbeOutcome`` (or ``None`` when metadata is inconclusive and the
browser probe must decide) instead of a list of dicts. Operation 3 migrated every
PRODUCTION consumer (probe route, ``POST /runs``, the scheduled + Mode-B trial gates and
the worker replay verdict) to the keyed producer through ``session_run_gate``, so
``check_liveness`` now has NO production caller — it is kept only because its five reason
strings are the vocabulary ``alert_sessions_dead`` / ``_REASON_LABEL_VI`` and
``test_session_death_reason.py`` speak, and because ``session_preflight.__all__`` is a
frozen surface (``test_session_preflight_module_surface.py``). The typed → alert-string
projection is :func:`alert_reason_of` below; a guard test
(``test_session_run_gate_contract.py::test_no_production_module_imports_the_legacy_dead_only_producers``)
fails if any production module starts calling the legacy adapter again.
"""

from __future__ import annotations

import logging
import time

logger = logging.getLogger(__name__)


def check_liveness(vault, keys: set[str], *, tenant_id: str | None = None) -> list[dict]:
    """Return a list of dead sessions ``[{session_key, reason, owner}]``.

    Dead = missing, revoked, expired (expires_at in the past — set from the
    captured token's exp), or never captured. Reads metadata only (no decrypt).
    """
    dead: list[dict] = []
    now = time.time()
    for key in sorted(keys):
        try:
            meta = vault._read_meta(key, tenant_id=tenant_id)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("preflight meta read failed for %s: %s", key, exc)
            meta = None
        if not meta:
            dead.append({"session_key": key, "reason": "missing", "owner": None})
            continue
        owner = meta.get("actor")
        if meta.get("revoked"):
            dead.append({"session_key": key, "reason": "revoked", "owner": owner})
            continue
        exp = meta.get("expires_at")
        if exp and now > exp:
            dead.append({"session_key": key, "reason": "expired", "owner": owner})
            continue
        # Bug 2.2: NULL expiry = UNKNOWN liveness, NOT "alive forever". A captured
        # session whose credential carried no JWT exp / cookie expiry can be silently
        # dead at the portal; surface it (reason "unknown") so the owner re-verifies
        # instead of a run dying mid-flight on a raw 401. Layer 1 sets expires_at from
        # the cookie when possible, so this fires only for truly expiry-less captures.
        if not exp and meta.get("status") == "captured":
            dead.append({"session_key": key, "reason": "unknown", "owner": owner})
            continue
        if meta.get("status") != "captured":
            dead.append({"session_key": key, "reason": "not_captured", "owner": owner})
    return dead


_REASON_LABEL_VI = {
    "expired": "đã hết hạn",
    "revoked": "đã bị thu hồi",
    "missing": "không tìm thấy",
    "unknown": "chưa rõ trạng thái (cần đăng nhập lại)",
    "not_captured": "chưa đăng nhập",
    # HR-07b ruling B: the scheduled lane found no session of the schedule's person BOUND
    # to the portal's worker (the runtime never self-binds) — ``session_scheduled_gate``.
    "unbound": "chưa gắn phiên",
}


def alert_reason_of(outcome) -> str:
    """Typed :class:`ProbeOutcome` → the alert reason vocabulary above.

    The FPTChat alert (and only the alert) still speaks the five historical reason
    strings, so this is the ONE place the typed reason is projected onto them. Kept next
    to ``_REASON_LABEL_VI`` so the label set and its keys cannot drift apart.

    ``AUTH_REQUIRED`` maps to ``expired`` because a portal login bounce has always been
    reported (and written back) as an expiry; every ``unknown`` reason maps to
    ``unknown``; an absent row (no target identity, no evidence at all) maps to
    ``missing`` and a present-but-unprobeable row to ``not_captured``.
    """
    from .session_probe_types import EvidenceKind, ProbeReason, ProbeStatus, TargetSource

    reason = outcome.reason
    if reason is ProbeReason.REVOKED:
        return "revoked"
    if reason in (ProbeReason.EXPIRED, ProbeReason.AUTH_REQUIRED):
        return "expired"
    if reason is ProbeReason.UNPROBEABLE:
        if (
            outcome.target_source is TargetSource.NONE
            and outcome.evidence_kind is EvidenceKind.NONE
        ):
            return "missing"
        return "not_captured"
    if outcome.status is ProbeStatus.UNKNOWN:
        return "unknown"
    return "expired"


def alert_sessions_dead(dead: list[dict], *, workflow_name: str) -> None:
    """Send an FPTChat alert so the owner re-logs in or rebinds. Best-effort: never
    raises (the caller already fails the run; a failed alert must not mask that).

    Renamed from ``alert_sessions_expired`` (OQ-2 chốt) — wording now reflects the
    per-session reason instead of blanket "hết hạn" for all."""
    if not dead:
        return
    try:
        from services.integrations.fptchat.client import FPTChatClient
        from services.api.config import settings
    except Exception as exc:  # pragma: no cover
        logger.warning("FPTChat unavailable for session alert: %s", exc)
        return
    lines = [f'⚠️ Workflow "{workflow_name}" chưa chạy được — phiên truy cập chưa sẵn sàng:']
    for d in dead:
        owner = d.get("owner") or "?"
        reason = d.get("reason", "expired")
        label = _REASON_LABEL_VI.get(reason, reason)
        lines.append(f"• {d['session_key']} — {label} — chủ phiên: {owner}")
    lines.append("Vui lòng vào 'Phiên truy cập' để xử lý (đăng nhập lại hoặc gắn phiên mới).")
    text = "\n".join(lines)
    group_id = getattr(settings, "fptchat_escalation_group", None) or None
    try:
        client = FPTChatClient()
        if group_id:
            client.send_message(group_id=group_id, text=text)
        else:  # fall back to owner emails if no escalation group configured
            owners = {d["owner"] for d in dead if d.get("owner")}
            if owners:
                client.send_message(user_emails=sorted(owners), text=text)
    except Exception as exc:  # pragma: no cover - alert is best-effort
        logger.warning("FPTChat session-dead alert failed: %s", exc)


def resolve_and_alert_dead_sessions(
    vault, rows, *, tenant_id: str, workflow_name: str
) -> None:
    """Resolve each row's session OWNER (a BLOCKING vault metadata read) AND send the
    FPTChat alert — as ONE synchronous unit meant to run inside ``asyncio.to_thread``.

    TD-0124: the owner lookup (``session_owner`` → ``vault.read_meta``, a sync DB read)
    used to be evaluated in the list-comprehension that BUILT the ``asyncio.to_thread``
    argument, so it ran on the EVENT-LOOP thread (blocking the loop) BEFORE the thread
    was ever dispatched. Doing the resolution HERE — the callable the caller hands to
    ``to_thread`` — moves the blocking read off the loop for BOTH gate lanes
    (interactive + scheduled), a single shared path (no per-lane copy to drift).

    ``rows`` are the typed OWNER-ACTIONABLE outcomes the caller already filtered; owner
    enrichment is unchanged (same reason vocabulary via ``alert_reason_of``). Not
    swallowed here: ``alert_sessions_dead`` is itself best-effort, and a ``session_owner``
    fault propagates to the caller (the scheduled lane guards it so a failed alert
    still retries next firing; both lanes keep the refusal as the load-bearing outcome)."""
    from services.runtime.session_reconcile import session_owner

    payload = [
        {
            "session_key": row.session_key,
            "reason": alert_reason_of(row),
            "owner": session_owner(vault, row.session_key, tenant_id),
        }
        for row in rows
    ]
    alert_sessions_dead(payload, workflow_name=workflow_name)
