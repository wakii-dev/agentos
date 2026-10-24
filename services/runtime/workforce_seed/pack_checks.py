"""Per-step and per-trigger offline checks of a pack workflow (loader §6.2 split).

Pure: each raises ``ValueError`` with a message naming the step/trigger; the loader
re-raises it as ``PackValidationError`` (one error type for the CLI and lint).
Knows no use case (rules §3.2).
"""
from __future__ import annotations

from typing import Any

from ..specs.run_terminal import DECLARE_KEY as DEGRADE_DECLARE_KEY


def check_skill_steps(steps: list) -> None:
    """A skill step's spec passes the common skill-spec gate (schema + I-op + I-tool)."""
    from ..specs.validator import validate_skill_spec

    for step in steps or []:
        spec = (step.get("config") or {}).get("skill_spec")
        if step.get("type") != "ai_generated" or not isinstance(spec, dict):
            continue
        result = validate_skill_spec(spec)
        if not result.ok:
            raise ValueError(
                f"step {step.get('id')!r}: skill_spec invalid: "
                + "; ".join(f"{e.path}: {e.message}" for e in result.errors))


def check_degrade_declaration(step: dict) -> None:
    """DATA contract of the degrade writer (specs/run_terminal.py, gap F-2): a step may
    declare that SKIPPING it means the run did not achieve its purpose. Validated at the
    seam where definitions enter the platform, because a workflow body cannot fail loud
    on a malformed definition (a non-FailureError would retry the task forever)."""
    declared = step.get(DEGRADE_DECLARE_KEY)
    if declared is None:
        return
    if not isinstance(declared, dict):
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} must be an "
            "object like {\"reason\": \"<one sentence>\"}")
    if not str(declared.get("reason") or "").strip():
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY}.reason must be "
            "a non-empty sentence — a degraded run has to say why")
    if not str(step.get("guard") or "").strip():
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} is meaningless "
            "without a `guard` — nothing would ever skip the step")


def check_ticket_triggers(definition: dict, tools: dict[tuple[str, str], dict]) -> None:
    """A ticket trigger polls a READ tool this pack installs (the hub refuses anything
    else at run time — fail at install instead). Its target must accept the ticket:
    ``definition.inputs`` declares ``ticket`` (``ticket_poll.TICKET_INPUT``)."""
    from ..triggers.pack_triggers import definition_triggers
    from ..triggers.ticket_poll import TICKET_INPUT

    for tid, trigger in definition_triggers(definition):
        if trigger.get("kind") != "ticket":
            continue
        ref = (str(trigger.get("server") or ""), str(trigger.get("tool") or ""))
        decl: Any = tools.get(ref)
        if decl is None:
            raise ValueError(f"trigger {tid!r} polls {ref[0]}.{ref[1]} which this pack "
                             "does not declare")
        if (decl.get("effects") or "write") != "read":
            raise ValueError(f"trigger {tid!r}: {ref[0]}.{ref[1]} is not a read tool — a "
                             "ticket poll never writes")
        names = {str(i.get("name")) for i in definition.get("inputs") or []
                 if isinstance(i, dict)}
        if TICKET_INPUT not in names:
            raise ValueError(f"trigger {tid!r}: the workflow must declare input "
                             f"{TICKET_INPUT!r} (each new ticket is passed in it)")


__all__ = ["check_degrade_declaration", "check_skill_steps", "check_ticket_triggers"]
