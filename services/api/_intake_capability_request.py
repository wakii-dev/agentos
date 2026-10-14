"""R-07 map-or-refuse → notify dev — the capability-request filing helper.

Spec: ``docs/specs/teams-new-intake-mapping-layer.html`` (R-07 map-or-refuse). When the
deterministic mapper routes a verb/source to ``unmapped[]`` (``needs_capability``) — i.e.
the engine genuinely cannot build it today — we do TWO things, both fail-safe:

* file a capability request via the EXISTING review queue
  (``services.runtime.ai.team_composer`` → ``agent_types.proposals.propose_type``) so the
  dev team sees it where every other new-type proposal lands; and
* notify the dev team over FPT Chat (``services.integrations.fptchat`` ``send_message``),
  GATED behind the existing ``integrations.fptchat_enabled`` per-tenant flag.

A user-facing tracking reference (``#REF``) is surfaced in the intake response copy
("đã gửi yêu cầu cho đội phát triển #REF") so the operator knows it was escalated.

INVARIANTS:

* **Fail-safe** — a notify error (FPT Chat down, no recipient, circuit open) must NEVER
  break the intake response. Every external call is wrapped; the worst case is a logged
  warning + ``notified=False``. Filing a proposal that raises (e.g. a duplicate pending)
  is likewise swallowed (the queue already has it — still idempotent).
* **Idempotent per session** — the SAME ``needs_capability`` is filed + notified ONCE per
  session. We persist the set of already-filed capabilities (+ the stable session ``#REF``)
  on the IntakeSpec so a re-run with the same unmapped seeds does not re-file / re-notify.
* **No new infra** — reuses ``propose_type`` (the review queue) + ``FPTChatClient`` (the
  notifier). No new table, no new client.

Deterministic, thin. Heavy lifting is the two existing subsystems; this is the wiring +
the idempotency bookkeeping the ``/intake`` boundary calls.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

logger = logging.getLogger("agentops.api.intake_capability_request")

#: Session blob key for the per-session idempotency ledger (which capabilities have been
#: filed + the stable user-facing reference). Lives ALONGSIDE ``intake_spec`` on the
#: session (a sibling key, not nested in the IntakeSpec, so a re-extract that overwrites
#: ``intake_spec`` never clears the dedup ledger).
LEDGER_KEY = "intake_capability_requests"


def _capabilities_from_unmapped(unmapped: list[dict[str, Any]] | Any) -> list[dict[str, str]]:
    """Extract the distinct ``needs_capability`` requests from a MappedProposal's
    ``unmapped[]`` seeds, preserving first-seen order (deterministic). Each seed is
    ``{requirement, reason, needs_capability}``; a seed with no/blank ``needs_capability``
    is skipped (nothing actionable to file). Dedup is by ``needs_capability`` (the proposed
    type id) — two sources needing the same connector file ONE request."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    if not isinstance(unmapped, list):
        return out
    for seed in unmapped:
        if not isinstance(seed, dict):
            continue
        cap = str(seed.get("needs_capability") or "").strip()
        if not cap or cap in seen:
            continue
        seen.add(cap)
        out.append({
            "capability": cap,
            "requirement": str(seed.get("requirement") or cap),
            "reason": str(seed.get("reason") or ""),
        })
    return out


def _short_ref() -> str:
    """A short, user-facing tracking reference for the escalation. Stable per session
    (persisted on first file), uppercase hex — readable enough to quote in a chat/ticket."""
    return "CAP-" + uuid.uuid4().hex[:8].upper()


def _file_one_proposal(
    cap: str, requirement: str, reason: str, *, proposed_by: str, tenant_id: str
) -> bool:
    """File ONE capability request into the review queue via ``propose_type``. Returns True
    when it was filed (or already pending — both mean "the dev team has it"); False on a
    real failure. NEVER raises (fail-safe): a duplicate-pending ``ValueError`` is the
    idempotent-success case, any other error is logged + swallowed so the intake response
    is never broken by a queue hiccup."""
    try:
        from services.runtime.ai.team_composer import propose_type

        propose_type(
            proposed_id=cap,
            reason=(
                f"[Cổng vào R-07] Yêu cầu bổ sung năng lực '{cap}' — "
                f"{requirement}. {reason}".strip()
            ),
            # A minimal valid config schema (propose_type requires type+properties). The
            # dev refines it on review; we only need a well-formed placeholder.
            suggested_config_schema={"type": "object", "properties": {}},
            proposed_by=proposed_by,
            tenant_id=tenant_id,
        )
        return True
    except ValueError as exc:
        # Duplicate-pending (same proposed_id already queued) → already filed. Idempotent
        # success: the dev team already has this request.
        logger.info("capability '%s' already pending (idempotent): %s", cap, exc)
        return True
    except Exception as exc:  # noqa: BLE001 - fail-safe: a queue error must not break intake
        logger.warning("capability request file failed for '%s': %s", cap, exc)
        return False


def _notify_dev(
    caps: list[dict[str, str]], *, tenant_id: str, ref: str, session_id: str
) -> bool:
    """Notify the dev team over FPT Chat that new capabilities were requested. GATED behind
    the existing ``integrations.fptchat_enabled`` per-tenant flag (when OFF → no-op, returns
    False). FAIL-SAFE: any error (flag read, missing recipient, client error, circuit open)
    is swallowed + logged — a notify failure must NEVER break the intake response. Returns
    True only when a send was actually attempted and reported success."""
    try:
        from services.api.config import fptchat_enabled
        from services.api.config import settings as _settings

        if not fptchat_enabled(tenant_id=tenant_id):
            return False  # integration off for this tenant → silently skip (not an error)

        # The dev/escalation group is the in-repo notify target (a secret/config value, not
        # a per-tenant flag). With no group configured there is no one to notify → skip.
        group_id = str(getattr(_settings, "fptchat_escalation_group", "") or "").strip()
        if not group_id:
            logger.info("fptchat enabled but no escalation group configured — skip notify")
            return False

        cap_lines = "\n".join(
            f"  • {c['capability']} — {c['requirement']}" for c in caps
        )
        text = (
            f"[Cổng vào · R-07] Tenant {tenant_id or '—'} có yêu cầu bổ sung năng lực mới "
            f"(phiên {session_id}, mã {ref}):\n{cap_lines}\n"
            f"Đã đưa vào hàng đợi duyệt agent-type. Vui lòng xem xét."
        )

        from services.integrations.fptchat import FPTChatClient

        client = FPTChatClient()
        resp = client.send_message(group_id=group_id, text=text)
        return bool(getattr(resp, "success", False))
    except Exception as exc:  # noqa: BLE001 - fail-safe: notify must never break intake
        logger.warning("dev notify (fptchat) failed: %s", exc)
        return False


def file_capability_requests(
    *,
    tenant_id: str,
    session_id: str,
    unmapped: list[dict[str, Any]] | Any,
    proposed_by: str,
    store: Any,
    session: dict[str, Any],
) -> dict[str, Any] | None:
    """File a dev capability request + notify (R-07) for every NEW ``needs_capability`` in
    ``unmapped[]`` — idempotent per session, fail-safe.

    Returns a small dict the ``/intake`` boundary surfaces to the user::

        {"ref": "CAP-XXXXXXXX", "capabilities": ["email-trigger", …],
         "filed": [...newly filed...], "notified": bool,
         "message_vi": "đã gửi yêu cầu cho đội phát triển #CAP-XXXXXXXX"}

    or ``None`` when there is nothing to file (no unmapped capability). On a re-run with the
    SAME unmapped seeds the ledger short-circuits: no re-file, no re-notify, the SAME ``ref``
    is returned (so the FE copy is stable). NEVER raises — a notify/file error degrades to
    ``notified=False`` / a logged warning, the intake response is always returned.
    """
    caps = _capabilities_from_unmapped(unmapped)
    if not caps:
        return None

    # Idempotency ledger: a sibling session key (survives an intake_spec overwrite). Shape:
    # {"ref": "CAP-…", "filed": {cap: {"requirement","reason","notified"}}}.
    ledger = session.get(LEDGER_KEY)
    if not isinstance(ledger, dict):
        ledger = {}
    already: dict[str, Any] = ledger.get("filed") if isinstance(ledger.get("filed"), dict) else {}
    ref = str(ledger.get("ref") or "").strip() or _short_ref()

    new_caps = [c for c in caps if c["capability"] not in already]

    notified = False
    if new_caps:
        filed_now: list[str] = []
        for c in new_caps:
            ok = _file_one_proposal(
                c["capability"], c["requirement"], c["reason"],
                proposed_by=proposed_by, tenant_id=tenant_id,
            )
            already[c["capability"]] = {
                "requirement": c["requirement"], "reason": c["reason"],
                "filed": bool(ok), "notified": False,
            }
            filed_now.append(c["capability"])

        # Notify the dev team ONCE for this batch of newly-filed capabilities (fail-safe).
        notified = _notify_dev(new_caps, tenant_id=tenant_id, ref=ref, session_id=session_id)
        if notified:
            for c in new_caps:
                already[c["capability"]]["notified"] = True

        # Persist the ledger (stable ref + the now-filed set) so a re-run short-circuits.
        new_ledger = {"ref": ref, "filed": already}
        try:
            store.update(session_id, **{LEDGER_KEY: new_ledger})
        except Exception as exc:  # noqa: BLE001 - persistence hiccup must not break intake
            logger.warning("capability ledger persist failed (non-blocking): %s", exc)

    return {
        "ref": ref,
        "capabilities": [c["capability"] for c in caps],
        "filed": [c["capability"] for c in new_caps],
        "notified": notified,
        "message_vi": f"đã gửi yêu cầu cho đội phát triển #{ref}",
    }


__all__ = ["file_capability_requests", "LEDGER_KEY"]
