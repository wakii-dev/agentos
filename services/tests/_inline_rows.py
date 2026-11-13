"""Test helper: read the ROWS of an inline table value the way product code does.

An inline table output crosses the activity boundary either as plain ``records``
(``list[dict]``) or as a column-preserving ``agentos.frame_envelope/v1`` dict
(``perf.table_transport.frame_to_inline`` emits the envelope on purpose for a 0-row
frame or a frame carrying column-lineage). Tests must not pin one wire shape; they
go through the SAME consumer door the interpreter uses
(``table_transport.maybe_resolve``) and assert on the rows.
"""
from __future__ import annotations

from typing import Any

from services.runtime.perf import table_transport


def inline_rows(value: Any) -> list[dict]:
    """Rows of ``value`` (records list, frame-envelope or TableRef). Fail-loud on any
    other shape, so a broken boundary never reads as "no rows"."""
    resolved = table_transport.maybe_resolve(value)
    if isinstance(resolved, list):
        return resolved
    to_dict = getattr(resolved, "to_dict", None)
    if to_dict is None:
        raise TypeError(f"not an inline table value: {type(value).__name__}: {value!r}")
    return to_dict(orient="records")
