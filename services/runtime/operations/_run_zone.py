"""Run-scoped ``run_zone`` name for the expression engine (spec ams-inc-15-1-aegis, GitLab #2047).

``run_zone`` is the IANA zone of the run's frozen parameter clock (``run_inputs[_param_clock]``,
``run_param_check.clock_of``) — the same zone ``run_date`` takes the run's calendar day in. An
expression converts a UTC moment for a reader with ``dt_in_zone(col['…'], run_zone)``. A run
with no clock (a test replay, a run created before the clock existed) reads ``clock_of``'s
documented default zone; a malformed clock fails the step, named. A frame column literally
named ``run_zone`` keeps the bare name (the row's column), like ``run_date`` (MR !25).
"""

from __future__ import annotations

import ast
import dataclasses
from typing import Iterable

from services.runtime.specs.expr_engine import RUN_ZONE
from .base import OpContext, OperationError


def _names_run_zone(body: str) -> bool:
    try:
        tree = ast.parse(body, mode="eval")
    except SyntaxError:  # the evaluator reports the syntax error itself, named
        return False
    return any(isinstance(n, ast.Name) and n.id == RUN_ZONE for n in ast.walk(tree))


def bind_run_zone(ctx: OpContext, bodies: Iterable[str], columns: Iterable[str],
                  kind: str) -> OpContext:
    """``ctx`` whose engine binds :data:`RUN_ZONE` when an expression of ``bodies`` names it
    as a bare name and the frame has no column of that name; else ``ctx`` unchanged."""
    if RUN_ZONE in set(map(str, columns)) or not any(
            _names_run_zone(b) for b in bodies if isinstance(b, str)):
        return ctx
    from services.runtime.run_param_check import ParamClockInvalid, clock_of

    try:
        _at, zone = clock_of((ctx.extra or {}).get("run_inputs"))
    except ParamClockInvalid as exc:
        raise OperationError(f"run_zone: {exc}", kind=kind) from exc
    return dataclasses.replace(ctx, expr=ctx.expr.with_names({RUN_ZONE: zone}))


__all__ = ["bind_run_zone"]
