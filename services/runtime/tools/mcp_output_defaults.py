"""Declared defaults of a tool's output contract (spec hr-07a-econtract-import-prep AD-37).

An upstream may lag behind the platform contract: the contract already declares an OPTIONAL
field (in ``properties``, not in ``required``) that the upstream does not send yet. Without
a value the field is absent from the row, so a table built from the answer has no such
column and every step that reads it fails on a missing name. A property that declares a
JSON-Schema ``default`` fixes the meaning of "absent": the hub reads it as that default
(``null`` = "the upstream did not say"), so the workflow sees an empty cell it can check and
warn about — degrade-to-resolvable, never a silent value and never a crash.

Only properties that declare ``default`` are filled; a contract without one is unchanged,
so no other tool reads differently. Walks ``properties`` and ``items`` (an object schema or
an array's item schema); ``$ref`` / ``anyOf`` / ``oneOf`` are not followed (a default there
is not applied — the schema check then decides). Pure: ``payload`` is never mutated; with
nothing to fill it is returned AS IS (same object)."""

from __future__ import annotations

import copy
from typing import Any


def fill_declared_defaults(payload: Any, schema: Any) -> Any:
    """``payload`` with every absent property that ``schema`` declares with a ``default``
    set to (a copy of) that default, at any depth reached by ``properties`` / ``items``."""
    if not isinstance(schema, dict):
        return payload
    if isinstance(payload, dict):
        props = schema.get("properties")
        if not isinstance(props, dict):
            return payload
        out: dict[str, Any] | None = None
        for name, sub in props.items():
            if not isinstance(sub, dict):
                continue
            if name not in payload:
                if "default" in sub:
                    out = out if out is not None else dict(payload)
                    out[name] = copy.deepcopy(sub["default"])
                continue
            filled = fill_declared_defaults(payload[name], sub)
            if filled is not payload[name]:
                out = out if out is not None else dict(payload)
                out[name] = filled
        return payload if out is None else out
    if isinstance(payload, list):
        item = schema.get("items")
        if not isinstance(item, dict):
            return payload
        filled = [fill_declared_defaults(v, item) for v in payload]
        if all(a is b for a, b in zip(filled, payload)):
            return payload
        return filled
    return payload
