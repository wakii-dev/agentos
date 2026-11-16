"""A run's variables start with EVERY declared input (spec ams-inc-08-1-aegis R-16, AD-58).

Harness (rules §0): **Context** — the run blackboard every ``${ref}`` / guard reads. A step's
result is flattened into it with ``setdefault`` (first writer keeps a name), so a declared
input the run did not supply used to be a FREE name: the first step whose result had a key of
that name took it (``s00a`` returned ``pl: ["ICT1"]``, ``${pl || <lookup>}`` then read the list
and the handoff target refused it). Seeding the declared inputs first makes the input own its
name for the whole run; a ``None`` still falls through ``||`` and reads as absent in a guard
(``walk_path``: missing and ``None`` resolve alike).

A default that is a RELATIVE date (``{"relative": "D-1", "format"?}``, ``relative_date``) is
resolved here too (spec ams-sr-23-ict-order-checks, GitLab #2128): the form fills ``D±N`` in the
browser, but a chat, a hand-over or an API run supplies nothing, and the descriptor itself used to
reach a date column (``run_6c1bfcbd09b54a36``). This is the ONE place a default is applied, so
every door is covered. The day is the run's frozen ``_param_clock`` (``POST /runs`` / chat confirm
stamp it) when it has one, else ``now`` in :data:`DEFAULT_SCHEDULE_TZ` — the meaning of
``run_param_check.clock_of``. ``now=None`` keeps the old copy, which a Temporal history recorded
before :data:`RELATIVE_DEFAULTS_PATCH` replays.

One rule for the three engines: the Temporal body (``workflow.py``, behind
:data:`DECLARED_INPUTS_PATCH`; the frontier scheduler shares that ``vars_``), the dev
``executor.py`` (through ``executor_vars``) and the golden fake engine. Only the in-memory
variables change — the run's persisted inputs do not. Pure modules only (``relative_date``,
``run_param_check``): ``workflow.py`` passes this module through into the Temporal sandbox.
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from .relative_date import is_relative_descriptor, resolve_descriptor
from .run_param_check import DEFAULT_SCHEDULE_TZ, clock_of

#: ``workflow.patched`` id of the seeding on the Temporal engine. A history recorded before it
#: started with ``dict(inputs)`` only, so an un-patched replay keeps that blackboard.
DECLARED_INPUTS_PATCH = "run-vars-declared-inputs-v1"
#: ``workflow.patched`` id of resolving a relative-date default (inside the seeding above): a
#: history recorded before it seeded the descriptor as is, so an un-patched replay keeps that.
RELATIVE_DEFAULTS_PATCH = "run-vars-relative-defaults-v1"


def _field(decl: Any, key: str) -> Any:
    """``key`` of one declaration — a dict (the loaded definition) or a model (``dsl``)."""
    return decl.get(key) if isinstance(decl, dict) else getattr(decl, key, None)


def _seed_instant(vars_: dict, now: datetime) -> datetime:
    """The instant a relative default resolves against: the run's frozen ``_param_clock`` in its
    zone, else ``now`` in the default schedule zone. A malformed clock raises ``ValueError``."""
    at, zone = clock_of(vars_)
    if at is None:
        if now.tzinfo is None:
            raise ValueError("seed_declared_inputs: now must be a time zone-aware datetime")
        at, zone = now, DEFAULT_SCHEDULE_TZ
    return at.astimezone(ZoneInfo(zone))


def seed_declared_inputs(vars_: dict, declared: Iterable[Any] | None, *,
                         now: datetime | None = None) -> dict:
    """Add every declared input absent from ``vars_`` with its ``default`` (else ``None``).

    A name already in ``vars_`` (supplied by the run, or an engine key such as ``run_id``)
    wins and is untouched; a declaration without a string name is skipped (the definition
    validator owns that error). The default is deep-copied so a step can never mutate the
    definition through the blackboard. With ``now`` (a zoned instant), a default that is a
    relative-date descriptor is resolved to its date text (:func:`_seed_instant`); a malformed
    token or clock raises ``ValueError`` — never a guessed date. Mutates and returns ``vars_``."""
    for decl in declared if isinstance(declared, (list, tuple)) else ():
        name = _field(decl, "name")
        if isinstance(name, str) and name and name not in vars_:
            default = _field(decl, "default")
            if now is not None and is_relative_descriptor(default):
                vars_[name] = resolve_descriptor(default, _seed_instant(vars_, now))
            else:
                vars_[name] = copy.deepcopy(default)
    return vars_


__all__ = ["DECLARED_INPUTS_PATCH", "RELATIVE_DEFAULTS_PATCH", "seed_declared_inputs"]
