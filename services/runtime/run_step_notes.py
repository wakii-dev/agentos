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


#: Step titles named after a grouped note; more are counted ("và N bước khác").
NOTE_MAX_TITLES = 3


def step_titles(definition: dict | None) -> dict[str, str]:
    """``{step id: title}`` of a pinned definition (steps without a title are left out)."""
    return {str(s["id"]): str(s["title"]) for s in (definition or {}).get("steps") or []
            if isinstance(s, dict) and s.get("id") and s.get("title")}


def _named(text: str, titles: list[str]) -> str:
    """``text`` + the steps that left it (hr-07b AD-27: a bare "this step was skipped" said
    neither which step nor why the run still had results)."""
    if not titles:
        return text
    shown = ", ".join(f"«{t}»" for t in titles[:NOTE_MAX_TITLES])
    more = len(titles) - NOTE_MAX_TITLES
    return f"{text} ({shown}{f' và {more} bước khác' if more > 0 else ''})"


def collect_notes(steps: list[dict], titles: dict[str, str] | None = None) -> list[str]:
    """Distinct non-empty ``_warnings`` strings of the run's steps, in ``list_steps`` order
    (the LAST row of a step id wins, like the result tables), at most :data:`NOTES_MAX`.
    ``titles`` (:func:`step_titles`) ⇒ each note names the steps that left it."""
    last_by_id: dict[str, dict] = {str(r.get("step_id")): r for r in steps}
    by_text: dict[str, list[str]] = {}
    for step_id, row in last_by_id.items():
        outputs: Any = row.get("outputs_json")
        warnings = outputs.get("_warnings") if isinstance(outputs, dict) else None
        if not isinstance(warnings, list):
            continue
        for item in warnings:
            text = item.strip() if isinstance(item, str) else ""
            if len(text) > NOTE_MAX_CHARS:
                text = text[:NOTE_MAX_CHARS - 1] + "…"
            if not text:
                continue
            if text not in by_text:
                if len(by_text) >= NOTES_MAX:
                    continue
                by_text[text] = []
            title = (titles or {}).get(step_id)
            if title and title not in by_text[text]:
                by_text[text].append(title)
    return [_named(text, names) for text, names in by_text.items()]


__all__ = ["NOTES_MAX", "NOTE_MAX_CHARS", "NOTE_MAX_TITLES", "collect_notes", "step_titles"]
