"""A read op may say which refusals of ITS system mean "nothing found" (#3307).

Harness (rules §0): **Validation**. Some systems answer a lookup that matches nothing with an
error. Read as one, it ends a run that has a perfectly good answer: nothing. The contract of a
tool can say so for every caller (``mcp_aegis_result.ABSENT_KEY``); this is the same statement
made by ONE op, for a tool whose other callers must keep the error (spec hr-07a AD-22).

``params.absent_on = ["404:EMPLOYEE_NOT_FOUND"]``: status AND the system's own code, both exact.
Then the call answers the contract's absent form (``absent_output``: the required arrays, empty)
and is ledgered as succeeded, so ``run_faults`` holds nothing back for it. Any other refusal
stays what it was. Never a status alone: a wrong address is a 404 too. Never 401 / 403 / 408 /
429 or a 5xx: those are about the caller or the system, not about what was looked up.

Read by the aegis transport only; on another one the error simply stays an error. No I/O.
"""
from __future__ import annotations

import dataclasses
import re
from typing import Any

ABSENT_ON_KEY = "absent_on"
MAX_CODES = 5
_CODE_RE = re.compile(r"(4[0-9]{2}):[A-Z][A-Z0-9_]{2,63}")
_NOT_ABOUT_THE_THING = frozenset({"401", "403", "408", "429"})


def problem(value: Any) -> str | None:
    """Why a declared value cannot run, or ``None``."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_CODES:
        return f"{ABSENT_ON_KEY} must be a list of 1 to {MAX_CODES} '<status>:<CODE>'"
    for item in value:
        match = _CODE_RE.fullmatch(item) if isinstance(item, str) else None
        if match is None or match[1] in _NOT_ABOUT_THE_THING:
            return (f"{ABSENT_ON_KEY}: {item!r} must be '<4xx status>:<CODE>' about what was "
                    "looked up (not 401, 403, 408 or 429)")
    return None


def absent_schema(schema: Any, declared: Any, *, is_write: bool) -> Any:
    """A copy of the output contract ``schema`` that also names ``declared`` as absent. For a
    write, or a value the compiler would refuse, ``schema`` itself (fail-closed: the error
    stays an error)."""
    from .mcp_aegis_result import ABSENT_KEY

    if not declared or is_write or problem(declared) or not isinstance(schema, dict):
        return schema
    known = schema.get(ABSENT_KEY)
    return {**schema, ABSENT_KEY: [*(known if isinstance(known, list) else []), *declared]}


def with_absent_on(policy: Any, declared: Any) -> Any:
    """``policy`` with :func:`absent_schema`; the policy itself when nothing changes."""
    schema = absent_schema(policy.output_schema, declared, is_write=policy.is_write)
    if schema is policy.output_schema:
        return policy
    return dataclasses.replace(policy, output_schema=schema)


__all__ = ["ABSENT_ON_KEY", "MAX_CODES", "absent_schema", "problem", "with_absent_on"]
