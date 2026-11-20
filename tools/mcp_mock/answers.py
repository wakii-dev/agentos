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
from .contract import FIXTURE_FILTER_KEY, tool_error_text
from .records import RecordError
from .records import answer as record_answer
from .reflects import apply_reflects
from .selectors import selector_keys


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
    2b. ``fixture_overrides[<key>]`` — per-employee answers; the key is the value of the
        ``fixture_by_argument`` input, or of several (``selectors.selector_keys``);
    3. ``fixtures['default']``.

    A 2b/3 answer is then narrowed by the tool's declared ``fixture_filter``
    (:func:`apply_filter`) — a list the real system filters by an argument.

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
    overrides = entry.get("fixture_overrides") or {}
    for key in selector_keys(entry, arguments):  # most specific first (selectors.py)
        override = overrides.get(key)
        if override is not None:
            return apply_filter(entry, arguments, _copy(override))
    if DEFAULT_MODE not in fixtures:
        raise MockFixtureError(
            f"tool {server_key}.{tool_name} has no 'default' fixture")
    return apply_filter(entry, arguments, _copy(fixtures[DEFAULT_MODE]))


def apply_filter(entry: dict[str, Any], arguments: dict[str, Any], output: Any) -> Any:
    """``output`` with its declared list narrowed by one argument, as the real system does
    (``fixture_filter``, checked by ``contract.check_fixture_filter``): ``substring`` keeps
    the items containing the value, ignoring case (Jira group search: ``query="bo"``);
    ``equals`` keeps the items exactly equal to it (Confluence ``space_key``). An item is a
    string, or the ``field`` of an object. A ``total`` / ``size`` beside the list follows the
    result. The argument absent (``None``) ⇒ unfiltered; a tool error is left alone."""
    spec = entry.get(FIXTURE_FILTER_KEY)
    wanted = arguments.get(spec["argument"]) if spec else None
    if wanted is None or tool_error_text(output) is not None:
        return output
    wanted = str(wanted)
    holder = output if isinstance(output, dict) else None
    items = holder.get(spec["list"]) if holder is not None else output
    if not isinstance(items, list):
        return output

    def keep(item: Any) -> bool:
        value = str(item.get(spec["field"]) if isinstance(item, dict) else item)
        if spec["match"] == "substring":
            return wanted.casefold() in value.casefold()
        return value == wanted

    kept = [item for item in items if keep(item)]
    if holder is None:
        return kept
    holder[spec["list"]] = kept
    for count in ("total", "size"):
        if count in holder:
            holder[count] = len(kept)
    return holder


def _copy(output: Any) -> Any:
    """A deep copy of a canned answer — an object, or a JSON ARRAY (aegis
    ``createLeaveRequest`` answers ``[{result, mess}]``), never the fixture itself."""
    return copy.deepcopy(output)


__all__ = ["apply_filter", "resolve_output"]
