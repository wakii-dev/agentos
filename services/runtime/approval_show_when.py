"""``show_when`` on an approval card's ``editable_inputs`` entry (#2610, spec ams-sr-05-1-go-live R-16).

Opt-in: an entry without the key is shown exactly as before and the card reads no blackboard. The
value is a guard expression evaluated on the run's blackboard (step results + effective inputs):

* cleanly false  => the field is NOT on the card and an amendment to it is refused (422);
* true           => shown;
* a value the run has not produced yet reads cleanly false => hidden;
* an expression that cannot be parsed => shown (never silently hidden).

Entries that carry ``show_when`` must not be ``required`` (a hidden field cannot be demanded).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

SHOW_WHEN_KEY = "show_when"


def has_show_when(entries: Iterable[Any]) -> bool:
    """Does any entry declare ``show_when``? (only then the card needs the blackboard)"""
    return any(isinstance(e, Mapping) and e.get(SHOW_WHEN_KEY) for e in entries)


def entry_shown(entry: Mapping[str, Any], board: Mapping[str, Any] | None) -> bool:
    """Is this field on the card now? See the module docstring for the verdicts."""
    expr = entry.get(SHOW_WHEN_KEY) if isinstance(entry, Mapping) else None
    if not expr:
        return True
    from .specs.guard import eval_guard_tristate

    return eval_guard_tristate(str(expr), dict(board or {})) is not False
