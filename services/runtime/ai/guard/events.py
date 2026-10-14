"""Guard decision persistence (spec ``llm-guardrails`` T-3, R-10).

One door for writing a ``guard_event`` row — the admin audit trail of what the
guard DID (blocks + escalations). Two invariants it owns:

* **Never store raw text.** The message is redacted through the shared
  :class:`~services.runtime.ai.chat_turn_redaction.TurnRedaction` (identity
  masking: names / CCCD / tax-id / invoice no.) BEFORE it touches the row, so a
  name or national id can never land in the audit table. Presidio NER is OFF
  here on purpose — the guard log must be fast and deterministic, and the regex
  identity layer is the PII that matters for a short conversational line.
* **Never entangle the caller's transaction.** The insert runs inside a
  ``conn.transaction()`` SAVEPOINT, so a failed insert (e.g. a vocabulary
  CHECK) rolls back only itself, never the caller's pending work — AND it does
  not COMMIT the caller's transaction. The caller owns the commit (the surface
  commits at the end of the turn, even a blocked one).

The row vocabulary (``direction`` / ``action`` / ``source``) is validated by the
``guard_event`` CHECK constraints, whose values live in
``services.runtime.migrations.guard_tables`` — one source for schema + writer.
"""
from __future__ import annotations

import logging

from ..chat_turn_redaction import TurnRedaction
from ..redactor import RedactionPolicy

logger = logging.getLogger("agentops.runtime.ai.guard.events")

#: Identity-masking only (regex layer), presidio OFF — fast + deterministic for a
#: short audit line. mask_identity catches NAME / CCCD / TAXID / INV spans.
_GUARD_LOG_POLICY = RedactionPolicy(
    domain="guard", feature="content_safety",
    mask_identity=True, use_presidio_ner=False,
)


def redact_for_log(text: str, tenant_id: str | None) -> str:
    """Identity-redacted copy of ``text`` for the audit row (never the raw text).

    Fail-SAFE: if redaction itself raised, we DROP the text (store an empty
    marker) rather than risk persisting raw PII — the decision metadata (category,
    action) is what the audit view needs; the text is a convenience."""
    try:
        red = TurnRedaction(_GUARD_LOG_POLICY, tenant_id or "")
        return red.redact_text(text or "")
    except Exception:  # noqa: BLE001 - never persist raw text on a redaction fault
        logger.warning("guard: redaction failed; storing empty text_redacted", exc_info=True)
        return ""


def record_guard_event(
    conn,
    *,
    tenant_id: str | None,
    surface: str,
    direction: str,
    category: str,
    action: str,
    source: str,
    text: str,
    model: str,
    latency_ms: int,
    turn_id: str | None,
    policy_version: int,
) -> None:
    """Insert one ``guard_event`` row (REDACTED text) on ``conn``.

    Runs under a SAVEPOINT so a failure never aborts the caller's transaction and
    never commits it — the caller owns the commit. Best-effort: a persistence
    failure is logged, never raised (the guard verdict must still return)."""
    redacted = redact_for_log(text, tenant_id)
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO guard_event "
                    "(tenant_id, surface, direction, category, action, source, "
                    " text_redacted, model, latency_ms, turn_id, policy_version) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (tenant_id, surface, direction, category, action, source,
                     redacted, model or "", int(latency_ms), turn_id,
                     int(policy_version)),
                )
    except Exception:  # noqa: BLE001 - audit write is best-effort; verdict still returns
        logger.warning(
            "guard: failed to record guard_event (surface=%s direction=%s action=%s)",
            surface, direction, action, exc_info=True)


__all__ = ["record_guard_event", "redact_for_log"]
