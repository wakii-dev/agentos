"""Which ``fixture_overrides`` key a mock call picks (spec ams-log-trace-multi-chain T-4/T-9).

``fixture_by_argument`` names the argument(s) whose value picks a per-call answer:

* a STRING — one argument, the override key is its value as given (unchanged behaviour);
* a LIST of input names — several arguments, e.g. ``["phrase", "from", "to"]``. The key is
  the values joined by ``|`` (:data:`KEY_SEP`), tried most specific first: all of them,
  then shorter PREFIXES down to the first name alone. A prefix stops at the first argument
  the call leaves out. So ``"HEAVY-1|2026-11-10T05:00:00Z|2026-11-10T05:10:00Z"`` answers
  only that range, and ``"HEAVY-1"`` answers every other range of that phrase.

A value whose input is ``format: date-time`` is read as a TIME, not text: it is written in
UTC as ``YYYY-MM-DDTHH:MM:SS[.ffffff]Z`` before it joins the key, so ``…+00:00`` and ``…Z``
(what ``datetime.isoformat`` and an author write) pick the same answer, as the real system
would. Pure data, stdlib only; the contract check is :func:`selector_problem`.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

#: Joins the values of a multi-argument selector into one override key.
KEY_SEP = "|"


def _names(by: Any) -> list[str] | None:
    if isinstance(by, str):
        return [by]
    if isinstance(by, list) and by and all(isinstance(n, str) for n in by) \
            and len(set(by)) == len(by):
        return list(by)
    return None


def _as_key(value: Any, schema: dict) -> str:
    text = str(value)
    if schema.get("format") != "date-time":
        return text
    try:
        moment = datetime.fromisoformat(text.strip())
    except ValueError:
        return text  # not a time: the input schema refuses it, the key stays the text
    if moment.tzinfo is None:
        return text
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def selector_keys(entry: dict[str, Any], arguments: dict[str, Any]) -> list[Any]:
    """Override keys to try for this call, most specific first (``[]`` = no selector)."""
    by = entry.get("fixture_by_argument")
    if not by:
        return []
    if isinstance(by, str):  # one argument: its value as given (keeps existing fixtures)
        value = arguments.get(by)
        return [] if value is None else [value]
    props = (entry.get("input_schema") or {}).get("properties") or {}
    parts: list[str] = []
    for name in _names(by) or []:
        if arguments.get(name) is None:
            break
        parts.append(_as_key(arguments[name], props.get(name) or {}))
    return [KEY_SEP.join(parts[:n]) for n in range(len(parts), 0, -1)]


def selector_problem(tool: dict[str, Any]) -> str | None:
    """Contract check of ``fixture_by_argument`` + its override keys (``None`` = valid)."""
    by = tool.get("fixture_by_argument")
    if by is None:
        return None
    names = _names(by)
    props = (tool.get("input_schema") or {}).get("properties") or {}
    if names is None:
        return (f"fixture_by_argument {by!r} must be an input name or a non-empty list of "
                "distinct input names")
    stray = [n for n in names if n not in props]
    if stray:
        return f"fixture_by_argument {stray[0]!r} is not an input"
    if isinstance(by, list):
        long = [k for k in tool.get("fixture_overrides") or {}
                if len(str(k).split(KEY_SEP)) > len(names)]
        if long:
            return (f"fixture_overrides key {long[0]!r} has more {KEY_SEP!r}-parts than "
                    f"fixture_by_argument {names} — it can never be picked")
    return None


__all__ = ["KEY_SEP", "selector_keys", "selector_problem"]
