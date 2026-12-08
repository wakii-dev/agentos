"""The ONE builder of the per-turn ``metadata`` every KB-chat model call carries (#2859).

``LLMService`` reads ``metadata`` for the M1 dataset gate (``dataset_kind``,
:mod:`dataset_gate`), the tenant (gate override, breaker, tier) and the audit row
(``turn_id`` / ``conversation_id`` / redaction facts). The KB turn makes several
model calls — rewrite, table planner, composer, condition audit — and each used
to hand-copy this dict; the planner wiring forgot it, so on a gate-ON cluster
every planner call raised ``DatasetGateError`` (GitLab #2859). Every KB-turn call
site now builds its metadata here, so a new call site cannot drift.

The guard (:mod:`guard.engine`) is not a turn call: it builds its own per-surface
metadata (no turn id) and is covered by the same contract test.
"""
from __future__ import annotations

from typing import Any

#: KB chat answers only over the tenant's ingested knowledge, served as the M1
#: synthetic/demo dataset (the gate's allowed kind; prod runs with the gate off).
DATASET_KIND = "synthetic"
#: The redaction policy the turn's ``TurnRedaction`` applies (capture-spec policy).
REDACTION_POLICY_KEY = "finance/p2_capture_spec_gen"


def llm_metadata(*, tenant_id: str | None, turn_id: str, conversation_id: str,
                 redaction_applied: bool) -> dict[str, Any]:
    """The metadata of one KB-turn model call (fresh dict — callers may not share it)."""
    return {
        "tenant_id": tenant_id or "__default__",
        "dataset_kind": DATASET_KIND,
        "turn_id": turn_id,
        "conversation_id": conversation_id,
        "redaction_applied": bool(redaction_applied),
        "redaction_policy_key": REDACTION_POLICY_KEY,
    }


def turn_llm_metadata(turn: Any) -> dict[str, Any]:
    """:func:`llm_metadata` for a :class:`kb_answer_frames.KbTurn`."""
    return llm_metadata(
        tenant_id=turn.tenant_id, turn_id=turn.turn_id,
        conversation_id=turn.conversation_id,
        redaction_applied=bool(turn.red.token_map.items()))


__all__ = ["DATASET_KIND", "REDACTION_POLICY_KEY", "llm_metadata", "turn_llm_metadata"]
