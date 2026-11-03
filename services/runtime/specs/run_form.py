"""Layout of a workflow's run form — ``definition.form`` (spec hr-bhxh-worker-consolidation R-9).

The run form (Portal ``pages/WorkflowRun.tsx``) lays the run inputs out in ONE column. A
definition may opt in to a two-column grid with DATA, never with code per workflow::

    {"inputs": [...], "steps": [...], "form": {"columns": 2}}

``columns`` is 1 or 2 (absent = 1, today's form byte-for-byte). The Portal keeps the
declaration order, spans a wide input (object/json, several files) across both columns and
stays one column on a narrow screen.

ONE rule for every reader: the pack loader refuses a malformed ``form`` at install (fail
loud where a human can fix it) and the run-form API (``services/api/_v2_shapes``) serves
only what this function returns — an unknown key or value never reaches the Portal.
"""
from __future__ import annotations

from typing import Any, Mapping

#: Definition key holding the run-form layout.
FORM_KEY = "form"
#: ``form.columns`` — how many columns the run form uses from ``md`` width up.
COLUMNS_KEY = "columns"
#: Allowed ``form.columns`` values.
COLUMN_CHOICES: tuple[int, ...] = (1, 2)
_KNOWN_KEYS = frozenset({COLUMNS_KEY})


def run_form_layout(definition: Mapping[str, Any]) -> dict[str, int] | None:
    """The run-form layout a definition declares — ``None`` when it declares none.

    Raises ``ValueError`` for anything but an object with only ``columns`` ∈ {1, 2}
    (a bool or float is refused: ``True == 1`` and ``2.0 == 2`` must not slip through)."""
    if FORM_KEY not in definition:
        return None
    form = definition[FORM_KEY]
    if not isinstance(form, dict):
        raise ValueError(f"definition.{FORM_KEY} must be an object, got {form!r}")
    unknown = sorted(str(key) for key in form if key not in _KNOWN_KEYS)
    if unknown:
        raise ValueError(f"definition.{FORM_KEY}: unknown key(s) {unknown}; "
                         f"allowed: {sorted(_KNOWN_KEYS)}")
    layout: dict[str, int] = {}
    if COLUMNS_KEY in form:
        columns = form[COLUMNS_KEY]
        if type(columns) is not int or columns not in COLUMN_CHOICES:
            raise ValueError(f"definition.{FORM_KEY}.{COLUMNS_KEY} must be one of "
                             f"{list(COLUMN_CHOICES)}, got {columns!r}")
        layout[COLUMNS_KEY] = columns
    return layout
