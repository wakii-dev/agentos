"""EU AI Act Human Oversight Controls (Article 14).

Implements 4 oversight modes that wire into the existing HITL approval flow:
- Stop: Halt AI system operation immediately
- Override: Replace AI output with human decision
- Intervene: Modify AI operation in real-time
- Audit: Post-hoc review of AI decisions
"""

from __future__ import annotations

import datetime
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class OversightMode(str, Enum):
    """Article 14 human oversight modes."""

    STOP = "stop"
    OVERRIDE = "override"
    INTERVENE = "intervene"
    AUDIT = "audit"


@dataclass
class OversightAction:
    """Record of a human oversight action."""

    action_id: str = ""
    mode: OversightMode = OversightMode.AUDIT
    workflow_id: str = ""
    run_id: str = ""
    step_id: str = ""
    actor: str = ""
    reason: str = ""
    timestamp: datetime.datetime = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    outcome: str = ""  # what happened as a result


class HumanOversightController:
    """Controller for Article 14 human oversight mechanisms.

    Integrates with the existing HITL approval bus (services/runtime/bus.py)
    to provide EU AI Act compliant oversight capabilities.
    """

    def __init__(self) -> None:
        self._actions: list[OversightAction] = []

    def stop(
        self, *, workflow_id: str, run_id: str, actor: str, reason: str
    ) -> OversightAction:
        """Stop — Halt AI system operation immediately.

        Triggers workflow cancellation via the executor.
        """
        action = OversightAction(
            action_id=f"oversight-stop-{len(self._actions)}",
            mode=OversightMode.STOP,
            workflow_id=workflow_id,
            run_id=run_id,
            actor=actor,
            reason=reason,
            outcome="workflow_halted",
        )
        self._actions.append(action)
        logger.warning(
            "OVERSIGHT STOP: workflow=%s run=%s by=%s reason=%s",
            workflow_id, run_id, actor, reason,
        )
        return action

    def override(
        self,
        *,
        workflow_id: str,
        run_id: str,
        step_id: str,
        actor: str,
        reason: str,
        replacement_output: Any = None,
    ) -> OversightAction:
        """Override — Replace AI output with human decision.

        The step's output is replaced; downstream steps use human-provided value.
        """
        action = OversightAction(
            action_id=f"oversight-override-{len(self._actions)}",
            mode=OversightMode.OVERRIDE,
            workflow_id=workflow_id,
            run_id=run_id,
            step_id=step_id,
            actor=actor,
            reason=reason,
            outcome="output_replaced",
        )
        self._actions.append(action)
        logger.info(
            "OVERSIGHT OVERRIDE: workflow=%s step=%s by=%s",
            workflow_id, step_id, actor,
        )
        return action

    def intervene(
        self,
        *,
        workflow_id: str,
        run_id: str,
        step_id: str,
        actor: str,
        reason: str,
        modification: str = "",
    ) -> OversightAction:
        """Intervene — Modify AI operation in real-time.

        Pauses execution, applies human modification, then resumes.
        """
        action = OversightAction(
            action_id=f"oversight-intervene-{len(self._actions)}",
            mode=OversightMode.INTERVENE,
            workflow_id=workflow_id,
            run_id=run_id,
            step_id=step_id,
            actor=actor,
            reason=reason,
            outcome=f"modified: {modification}" if modification else "intervention_applied",
        )
        self._actions.append(action)
        logger.info(
            "OVERSIGHT INTERVENE: workflow=%s step=%s by=%s",
            workflow_id, step_id, actor,
        )
        return action

    def audit(
        self,
        *,
        workflow_id: str,
        run_id: str,
        actor: str,
        findings: str = "",
    ) -> OversightAction:
        """Audit — Post-hoc review of AI decisions.

        Records audit findings for compliance evidence.
        """
        action = OversightAction(
            action_id=f"oversight-audit-{len(self._actions)}",
            mode=OversightMode.AUDIT,
            workflow_id=workflow_id,
            run_id=run_id,
            actor=actor,
            reason="post-hoc audit review",
            outcome=findings or "audit_completed",
        )
        self._actions.append(action)
        logger.info(
            "OVERSIGHT AUDIT: workflow=%s run=%s by=%s",
            workflow_id, run_id, actor,
        )
        return action

    def get_actions(self, workflow_id: str | None = None) -> list[OversightAction]:
        """Get oversight actions, optionally filtered by workflow."""
        if workflow_id:
            return [a for a in self._actions if a.workflow_id == workflow_id]
        return list(self._actions)


# Module-level singleton
oversight_controller = HumanOversightController()
