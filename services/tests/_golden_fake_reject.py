"""``on_reject_steps`` in the offline golden engine (#2149) — the twin of the engines' rule
(``runtime/reject_steps``: Temporal frontier + in-process ``DAGScheduler``).

On a rejected approval that declares the list: the decision fields land on the blackboard
(``${<approval>.reason_note}`` / ``.decided_by``), the listed steps run in array order through
the engine's own ``_run_one``, every other later step is skipped; the run still ends
``succeeded`` + ``outcome='rejected'``. On any other outcome the listed steps are skipped.
"""
from __future__ import annotations

from typing import Any

from services.runtime.reject_steps import (DECISION_KEYS, REJECT_STEPS_PATCH, decision_vars,
                                           reject_step_ids, skip_record)


def reject_vars(step: dict, body: dict, user: str) -> dict:
    """``vars_[approval]`` for a rejection, as the Temporal engine writes it."""
    note = body.get("reason_note")
    decision = {"status": body["status"], "decided_by": user, "reason_note": note,
                "reason_category": body.get("reason_category"),
                "comment": body.get("comment") or (
                    f"[{body['reason_category']}] {note}" if body.get("reason_category") else note)}
    return decision_vars(step, decision, lambda patch: patch == REJECT_STEPS_PATCH)


def run_reject_steps(engine: Any, run: dict, state: dict, step: dict) -> bool:
    """Run the reject steps, skip the rest; ``False`` = a reject step failed (run failed)."""
    steps = state["compiled"].definition["steps"]
    keep = set(reject_step_ids(step))
    after = [s for s in steps[[s["id"] for s in steps].index(step["id"]) + 1:]]
    for s in after:
        if s["id"] not in keep:
            state["vars"][s["id"]] = skip_record(step["id"], True)
            continue
        try:
            engine._run_one(run, state, s)  # noqa: SLF001 — the engine's own step runner
        except Exception as exc:  # noqa: BLE001 — a failing step fails the run, loudly
            run.update(status="failed", error=f"{s['id']}: {type(exc).__name__}: {exc}")
            return False
    return True


def skipped_unless_rejected(step: dict, steps: list[dict], vars_: dict) -> bool:
    """A reject-only step reached on the normal (not rejected) path: skip it."""
    owner = next((a for a in steps if step["id"] in reject_step_ids(a)), None)
    if owner is None:
        return False
    vars_[step["id"]] = skip_record(owner["id"], False)
    return True


__all__ = ["DECISION_KEYS", "reject_vars", "run_reject_steps", "skipped_unless_rejected"]
