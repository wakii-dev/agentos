"""Which canned answer one mock call gets (split from ``__init__``, size budget).

The base answer — fixture mode, seeded record, per-argument override or the default — then,
on top of it, the reflected writes of the call's run (``reflects.apply_reflects``, spec
mcp-aegis-jira-confluence R-21). Pure stdlib like the rest of the pure half;
``tools.mcp_mock`` re-exports :func:`resolve_output`.
"""
from __future__ import annotations

import copy
from typing import Any

from . import DEFAULT_MODE, MockFixtureError  # defined before ``__init__`` imports this module
from .records import RecordError
from .records import answer as record_answer
from .reflects import apply_reflects


def resolve_output(
    server_key: str, tool_name: str, arguments: dict[str, Any], *, mode: str = DEFAULT_MODE,
    records: list[dict[str, Any]] | None = None,
    writes: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | list[dict[str, Any]]:
    """The canned output for one call.

    Precedence, most specific first:

    1. an explicitly set fixture ``mode`` (``/__fixture``) — the operator asked for
       this branch, so it wins over any argument-derived answer;
    2. a seeded record (``records.py``) that answers this call;
    2b. ``fixture_overrides[arguments[fixture_by_argument]]`` — per-employee answers;
    3. ``fixtures['default']``.

    Then, on top of whichever base answer was chosen, the ``writes`` of the call's run
    the tool declares it ``reflects`` (``reflects.run_writes``): the system as it is AFTER
    those writes — a mode that makes a read answer "no group" still shows the group a
    write of this run just added. A tool-error answer reflects nothing.

    A tool whose fixture declares neither a matching mode nor a default is an
    error, not an empty object: returning ``{}`` would fail the caller's
    ``output_schema`` validation with a confusing message instead of naming the
    real problem (an incomplete fixture).

    Note: aegis createLeaveRequest returns a JSON array, so we preserve list fixtures as-is.
    """
    from . import _tool_entry  # late: defined after this module is imported

    entry = _tool_entry(server_key, tool_name)
    return apply_reflects(entry, arguments, _base_output(entry, server_key, tool_name,
                                                         arguments, mode, records), writes)


def _base_output(entry: dict[str, Any], server_key: str, tool_name: str,
                 arguments: dict[str, Any], mode: str,
                 records: list[dict[str, Any]] | None) -> Any:
    fixtures = entry.get("fixtures") or {}
    if mode != DEFAULT_MODE:
        if mode not in fixtures:
            raise MockFixtureError(
                f"tool {server_key}.{tool_name} has no fixture mode {mode!r}")
        return _copy(fixtures[mode])
    try:  # 2. seeded records (records.py) — nothing seeded ⇒ None, unchanged behaviour
        seeded = record_answer(entry, arguments, records or [])
    except RecordError as exc:
        raise MockFixtureError(str(exc)) from exc
    if seeded is not None:
        return seeded
    by_argument = entry.get("fixture_by_argument")
    if by_argument:
        selector = arguments.get(by_argument)
        override = (entry.get("fixture_overrides") or {}).get(selector)
        if override is not None:
            return _copy(override)
    if DEFAULT_MODE not in fixtures:
        raise MockFixtureError(
            f"tool {server_key}.{tool_name} has no 'default' fixture")
    return _copy(fixtures[DEFAULT_MODE])


def _copy(output: Any) -> Any:
    """A deep copy of a canned answer — an object, or a JSON ARRAY (aegis
    ``createLeaveRequest`` answers ``[{result, mess}]``), never the fixture itself."""
    return copy.deepcopy(output)


__all__ = ["resolve_output"]
