"""A run's variables start with EVERY declared input (spec ams-inc-08-1-aegis R-16, AD-58).

Harness (rules §0): **Context** — the run blackboard every ``${ref}`` / guard reads. A step's
result is flattened into it with ``setdefault`` (first writer keeps a name), so a declared
input the run did not supply used to be a FREE name: the first step whose result had a key of
that name took it (``s00a`` returned ``pl: ["ICT1"]``, ``${pl || <lookup>}`` then read the list
and the handoff target refused it). Seeding the declared inputs first makes the input own its
name for the whole run; a ``None`` still falls through ``||`` and reads as absent in a guard
(``walk_path``: missing and ``None`` resolve alike).

One rule for the three engines: the Temporal body (``workflow.py``, behind
:data:`DECLARED_INPUTS_PATCH`; the frontier scheduler shares that ``vars_``) and the dev
``executor.py``. Only the in-memory variables change — the run's persisted inputs do not.
Stdlib only — imported by ``workflow.py`` inside the Temporal sandbox.
"""
from __future__ import annotations

import copy
from typing import Any, Iterable

#: ``workflow.patched`` id of the seeding on the Temporal engine. A history recorded before it
#: started with ``dict(inputs)`` only, so an un-patched replay keeps that blackboard.
DECLARED_INPUTS_PATCH = "run-vars-declared-inputs-v1"


def _field(decl: Any, key: str) -> Any:
    """``key`` of one declaration — a dict (the loaded definition) or a model (``dsl``)."""
    return decl.get(key) if isinstance(decl, dict) else getattr(decl, key, None)


def seed_declared_inputs(vars_: dict, declared: Iterable[Any] | None) -> dict:
    """Add every declared input absent from ``vars_`` with its ``default`` (else ``None``).

    A name already in ``vars_`` (supplied by the run, or an engine key such as ``run_id``)
    wins and is untouched; a declaration without a string name is skipped (the definition
    validator owns that error). The default is deep-copied so a step can never mutate the
    definition through the blackboard. Mutates and returns ``vars_``."""
    for decl in declared if isinstance(declared, (list, tuple)) else ():
        name = _field(decl, "name")
        if isinstance(name, str) and name and name not in vars_:
            vars_[name] = copy.deepcopy(_field(decl, "default"))
    return vars_


__all__ = ["DECLARED_INPUTS_PATCH", "seed_declared_inputs"]
