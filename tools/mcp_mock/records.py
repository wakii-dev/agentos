"""Seeded records — a mock answer that depends on WHICH object the call names (pure).

A canned ``fixtures.default`` answers every call the same way, so a test that needs
"one ticket per tenant, and the poll of tenant A must not see tenant B's ticket" cannot
be expressed with modes alone (E2E-3). A tool may therefore declare, as DATA in its
fixture, how it reads records seeded at run time through ``POST /<server>/__records``:

``"records": {"by_argument": "issue_key", "field": "key"}``
    a GET: the record whose ``field`` equals the argument; its ``outputs[<tool>]`` is the
    answer. Records are seeded but none matches ⇒ fail loud (an unknown object).
``"records": {"list": "issues", "filter_argument": "jql",
              "filter_pattern": "\\bproject\\s+in\\s*\\(([^)]*)\\)", "field": "project"}``
    a SEARCH: ``fixtures.default`` with ``list`` replaced by the ``outputs[<tool>]`` of
    every record whose ``field`` is one of the comma-separated values the pattern
    captures (quotes/case ignored); no capture ⇒ every record. ``total`` follows.

Nothing seeded ⇒ the tool answers exactly as before (modes / overrides / default). A
record is ``{"<field>": …, "outputs": {"<tool>": <answer>}}``; every answer is checked
against that tool's ``output_schema`` when it is seeded, so a record can never smuggle
an off-contract answer in.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from .contract_tool_error import tool_error_text

RECORDS_KEY = "records"
_GET_KEYS = {"by_argument", "field"}
_LIST_KEYS = {"list", "filter_argument", "filter_pattern", "field"}


class RecordError(ValueError):
    """A records declaration or a seeded record breaks the contract."""


def check_declaration(tool: dict[str, Any], where: str) -> None:
    """Fixture contract of a tool's ``records`` block (called by ``validate_fixture``)."""
    spec = tool.get(RECORDS_KEY)
    if spec is None:
        return
    if not isinstance(spec, dict) or set(spec) not in (_GET_KEYS, _LIST_KEYS):
        raise RecordError(f"{where}.{RECORDS_KEY}: keys must be {sorted(_GET_KEYS)} or "
                          f"{sorted(_LIST_KEYS)}")
    inputs = (tool.get("input_schema") or {}).get("properties") or {}
    argument = spec.get("by_argument") or spec.get("filter_argument")
    if argument not in inputs:
        raise RecordError(f"{where}.{RECORDS_KEY}: {argument!r} is not an input")
    if "list" in spec:
        default = (tool.get("fixtures") or {}).get("default") or {}
        if not isinstance(default.get(spec["list"]), list):
            raise RecordError(f"{where}.{RECORDS_KEY}: fixtures.default has no list "
                              f"{spec['list']!r}")
        try:
            pattern = re.compile(spec["filter_pattern"])
        except re.error as exc:
            raise RecordError(f"{where}.{RECORDS_KEY}: bad filter_pattern: {exc}") from exc
        if pattern.groups != 1:
            raise RecordError(f"{where}.{RECORDS_KEY}: filter_pattern needs one group")


def check_records(fixture: dict[str, Any], records: Any) -> list[dict[str, Any]]:
    """Validate records to seed: each names only tools that read records, and each answer
    passes that tool's ``output_schema``. Returns deep copies (the caller stores them)."""
    import jsonschema

    readers = {t["name"]: t for t in fixture["tools"] if t.get(RECORDS_KEY)}
    if not isinstance(records, list) or not records:
        raise RecordError('expected {"records": [<record>, …]} (non-empty)')
    out = []
    for i, record in enumerate(records):
        outputs = record.get("outputs") if isinstance(record, dict) else None
        if not isinstance(outputs, dict) or not outputs:
            raise RecordError(f"records[{i}]: needs a non-empty outputs object")
        for tool, answer in outputs.items():
            if tool not in readers:
                raise RecordError(f"records[{i}]: {tool!r} does not read records "
                                  f"(readers: {sorted(readers)})")
            field = readers[tool][RECORDS_KEY]["field"]
            if not str(record.get(field) or "").strip():
                raise RecordError(f"records[{i}]: {tool} selects on {field!r}, missing")
            spec = readers[tool][RECORDS_KEY]
            whole = answer
            if "list" in spec:  # a list item: checked inside the answer it will be part of
                whole = {**copy.deepcopy(readers[tool]["fixtures"]["default"]),
                         spec["list"]: [answer]}
                if "total" in whole:
                    whole["total"] = 1
            # a seeded failure of this one object (#2724): a tool error has no data to check
            if tool_error_text(answer) is not None:
                if "list" in spec:
                    raise RecordError(f"records[{i}].outputs.{tool}: a tool error is not a list item")
                continue
            try:
                jsonschema.validate(whole, readers[tool]["output_schema"])
            except jsonschema.ValidationError as exc:
                raise RecordError(f"records[{i}].outputs.{tool}: {exc.message}") from exc
        out.append(copy.deepcopy(record))
    return out


def _values(spec: dict[str, Any], arguments: dict[str, Any]) -> set[str] | None:
    match = re.search(spec["filter_pattern"], str(arguments.get(spec["filter_argument"]) or ""),
                      flags=re.IGNORECASE)
    if not match:
        return None
    return {v.strip().strip("'\"").upper() for v in match.group(1).split(",") if v.strip()}


def answer(tool: dict[str, Any], arguments: dict[str, Any],
           records: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The record-derived answer, or ``None`` when the tool reads no records / none seeded.
    Raises :class:`RecordError` for a GET of an object that was not seeded."""
    spec = tool.get(RECORDS_KEY)
    name = tool["name"]
    mine = [r for r in records if name in (r.get("outputs") or {})]
    if not spec or not mine:
        return None
    field = spec["field"]
    if "by_argument" in spec:
        wanted = str(arguments.get(spec["by_argument"]) or "")
        for record in mine:
            if str(record.get(field)) == wanted:
                return copy.deepcopy(record["outputs"][name])
        raise RecordError(f"{name}: no seeded record with {field}={wanted!r}")
    values = _values(spec, arguments)
    items = [copy.deepcopy(r["outputs"][name]) for r in mine
             if values is None or str(r.get(field) or "").upper() in values]
    out = copy.deepcopy(tool["fixtures"]["default"])
    out[spec["list"]] = items
    if "total" in out:
        out["total"] = len(items)
    return out


__all__ = ["RECORDS_KEY", "RecordError", "answer", "check_declaration", "check_records"]
