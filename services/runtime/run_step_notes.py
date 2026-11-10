"""The notes a finished run's steps left for the person — spec hr-16-work-assignment-decision
AD-13 (GitLab #1931).

Harness component: **Observability / Validation** — a step that did less than asked (an op skipped
because its input table had no rows, a ``split_by`` that made no file, a report that could not be
stored) says so in ``outputs["_warnings"]`` (``run_skill_spec_exec``), which is persisted with the
step's ``outputs_json``. Nothing used to read it back, so a run that ended "Hoàn thành" with an
empty result looked like silent success. ``GET /runs/{id}/summary`` now serves them as ``notes``.

Pure and generic (rules P1.2): the texts are the steps' own, passed through unchanged — no step id,
op kind or use-case name appears here. Bounded so a noisy run cannot flood the screen.
"""
from __future__ import annotations

from typing import Any

#: Most notes served for one run (the run log keeps every one).
NOTES_MAX = 20
#: Longest note (characters) served; a longer one is cut with an ellipsis.
NOTE_MAX_CHARS = 300


def collect_notes(steps: list[dict]) -> list[str]:
    """Distinct non-empty ``_warnings`` strings of the run's steps, in ``list_steps`` order
    (the LAST row of a step id wins, like the result tables), at most :data:`NOTES_MAX`."""
    last_by_id: dict[str, dict] = {str(r.get("step_id")): r for r in steps}
    out: list[str] = []
    for row in last_by_id.values():
        outputs: Any = row.get("outputs_json")
        warnings = outputs.get("_warnings") if isinstance(outputs, dict) else None
        if not isinstance(warnings, list):
            continue
        for item in warnings:
            text = item.strip() if isinstance(item, str) else ""
            if len(text) > NOTE_MAX_CHARS:
                text = text[:NOTE_MAX_CHARS - 1] + "…"
            if text and text not in out:
                out.append(text)
                if len(out) >= NOTES_MAX:
                    return out
    return out


__all__ = ["NOTES_MAX", "NOTE_MAX_CHARS", "collect_notes"]
