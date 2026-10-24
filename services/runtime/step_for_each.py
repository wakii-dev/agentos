"""Step-level ``for_each`` — run ONE step once per item of a list (factory S1c-data).

Harness (rules §0): **Orchestration** — a DSL key on any non-barrier step, run by the
SAME per-step dispatcher of each engine (Temporal ``RunWorkflow._execute_step``, dev
``Executor._run_step``), so a per-item child is exactly the step it copies: same guard,
same activity, same gates. Not a new step type (``dsl.StepType`` unchanged).

Why not the two fan-outs that already exist
-------------------------------------------
* ``map_step`` folds a DEVICE recording over a stored parameter-set (rows edited in
  the form) and expands at run start — the list is known before the run.
* a skill spec's ``iteration`` loops the INTERPRETER ops of one skill; an MCP usage is
  compiled to an ``mcp_call`` activity and never reaches the interpreter.
A list produced BY an earlier step (``${s01_search.issues}``) feeding an MCP write per
item (one comment per ticket) is neither, so this is the smallest generic construct.

Shape (``step["for_each"]``)::

    {"over": "${<step>.<list field>}",  # a full-match ref; must resolve to a list
     "as": "item",                       # binding of the current item (``${item.key}``)
     "max_items": 50,                    # bound: more items ⇒ fail loud, never truncate
     "on_item_error": "fail"}            # "fail" (default) | "continue"

Run: items run IN ORDER, one at a time (deterministic command order on Temporal). Child
``i`` is the step with id ``<id>[i]`` (same spelling as ``map_step``) and, for an
``mcp_call``, ``inputs.step_id = <id>[i]`` (its own idempotency key — an item never
de-duplicates onto another) while ``inputs.usage_id`` keeps ``<id>`` (the usage whose
owner credential the call uses). Every item sees the run blackboard plus ``as`` —
on a shallow COPY, so items never leak into each other or into the run. The step's
result is::

    {"items": [<child result> | None], "count": n, "succeeded": k, "failed": f,
     "skipped": s, "report": [{"index", "status", "error"?}]}

An empty list is a success with ``count = 0`` (nothing due is a normal outcome); a
non-list fails loud. ``on_item_error = "fail"`` runs every item, THEN fails the step
when any item failed (the report names them); ``"continue"`` keeps a partial result.
Stdlib only — imported by ``workflow.py`` inside the Temporal sandbox.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Awaitable, Callable

FOR_EACH_KEY = "for_each"
#: ``workflow.patched`` id of step-level ``for_each`` on the Temporal engine (S1c-fix
#: D-1). A history recorded before it ran such a step ONCE (the key was ignored), so an
#: un-patched replay keeps that path.
FOR_EACH_PATCH = "step-for-each-v1"
DEFAULT_AS = "item"
DEFAULT_MAX_ITEMS = 50
#: Hard ceiling of ``max_items`` (same order as ``map_step.MAX_ROWS``) — a run is not a
#: batch job; a bigger list belongs in a dataset step.
MAX_ITEMS_CEILING = 200
ON_ITEM_ERROR = ("fail", "continue")
#: Steps that wait for a person / decide policy run once, never per item.
NOT_ITERABLE_TYPES = frozenset({"approval", "governance_gate"})

_AS_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_FULL_REF_RE = re.compile(r"^\$\{([^}]+)\}$")


class ForEachError(ValueError):
    """A ``for_each`` that must not run (bad shape, not a list, too many items) or whose
    items failed under ``on_item_error = "fail"``."""


def config_problems(step: dict) -> list[str]:
    """Static shape problems of ``step['for_each']`` (empty = valid / absent). Used by
    install, lint and both engines (one rule)."""
    cfg = step.get(FOR_EACH_KEY)
    if cfg is None:
        return []
    where = f"step {step.get('id')!r} for_each"
    if not isinstance(cfg, dict):
        return [f"{where} must be an object {{over, as?, max_items?, on_item_error?}}"]
    out = []
    unknown = sorted(set(cfg) - {"over", "as", "max_items", "on_item_error"})
    if unknown:
        out.append(f"{where}: unknown key(s) {unknown}")
    over = cfg.get("over")
    if not (isinstance(over, str) and _FULL_REF_RE.match(over)):
        out.append(f"{where}.over must be one ${{ref}} to a list (got {over!r})")
    if not _AS_RE.match(str(cfg.get("as", DEFAULT_AS))):
        out.append(f"{where}.as must match {_AS_RE.pattern}")
    limit = cfg.get("max_items", DEFAULT_MAX_ITEMS)
    if not isinstance(limit, int) or isinstance(limit, bool) \
            or not 1 <= limit <= MAX_ITEMS_CEILING:
        out.append(f"{where}.max_items must be an integer 1–{MAX_ITEMS_CEILING}")
    if cfg.get("on_item_error", "fail") not in ON_ITEM_ERROR:
        out.append(f"{where}.on_item_error must be one of {ON_ITEM_ERROR}")
    if step.get("type") in NOT_ITERABLE_TYPES:
        out.append(f"{where}: a {step.get('type')} step runs once, never per item")
    return out


def item_var(step: dict) -> str:
    return str((step.get(FOR_EACH_KEY) or {}).get("as") or DEFAULT_AS)


def child_id(step_id: str, index: int) -> str:
    return f"{step_id}[{index}]"


def child_step(step: dict, index: int) -> dict:
    """The step item ``index`` runs: no ``for_each``, its own id (and MCP call key)."""
    child = copy.deepcopy({k: v for k, v in step.items() if k != FOR_EACH_KEY})
    cid = child_id(str(step["id"]), index)
    child["id"] = cid
    inputs = child.get("inputs")
    if isinstance(inputs, dict) and inputs.get("step_id") == step["id"]:
        inputs["step_id"] = cid
        inputs["usage_id"] = step["id"]
    return child


def resolve_items(step: dict, vars_: dict, resolve: Callable[[Any, dict], Any]) -> list:
    """The list to iterate (fail loud on a non-list or more than ``max_items``)."""
    problems = config_problems(step)
    if problems:
        raise ForEachError("; ".join(problems))
    cfg = step[FOR_EACH_KEY]
    items = resolve(cfg["over"], vars_)
    if hasattr(items, "to_dict") and hasattr(items, "columns"):  # in-process table
        items = items.to_dict(orient="records")
    if not isinstance(items, (list, tuple)):
        raise ForEachError(f"step {step['id']!r} for_each.over {cfg['over']} resolved to "
                           f"{type(items).__name__}, not a list")
    limit = int(cfg.get("max_items", DEFAULT_MAX_ITEMS))
    if len(items) > limit:
        raise ForEachError(f"step {step['id']!r} for_each.over has {len(items)} items, "
                           f"more than max_items {limit} — nothing was run")
    return list(items)


def collect(results: list[tuple[str, Any, str | None]]) -> dict:
    """``[(status, result, error)]`` in item order → the step result (module doc)."""
    report = []
    for i, (status, _result, error) in enumerate(results):
        row = {"index": i, "status": status}
        if error:
            row["error"] = error
        report.append(row)
    return {
        "items": [r if s == "succeeded" else None for s, r, _ in results],
        "count": len(results),
        "succeeded": sum(1 for s, _, _ in results if s == "succeeded"),
        "failed": sum(1 for s, _, _ in results if s == "failed"),
        "skipped": sum(1 for s, _, _ in results if s == "skipped"),
        "report": report,
    }


def _is_cancel(exc: BaseException) -> bool:
    # temporalio.exceptions.CancelledError is an Exception subclass: never an item error.
    return type(exc).__name__ == "CancelledError"


async def run_items(step: dict, vars_: dict, resolve: Callable[[Any, dict], Any],
                    run_child: Callable[[dict, dict], Awaitable[Any]]) -> tuple[dict, Any]:
    """Run every item through the engine's own dispatcher ``run_child(child, vars)``.

    ``run_child`` returns ``(result, control)``; a control other than ``None`` /
    ``"continue"`` (a risky-action gate parked the run) stops the loop and is returned.
    Returns ``(step result, control)``; raises :class:`ForEachError` per module doc."""
    as_var = item_var(step)
    results: list[tuple[str, Any, str | None]] = []
    for index, item in enumerate(resolve_items(step, vars_, resolve)):
        scope = dict(vars_)
        scope[as_var] = item
        try:
            result, control = await run_child(child_step(step, index), scope)
        except Exception as exc:  # noqa: BLE001 — one item's failure is reported, not lost
            if _is_cancel(exc):
                raise
            results.append(("failed", None, f"{type(exc).__name__}: {exc}"))
            continue
        if control not in (None, "continue"):
            return collect(results), control
        skipped = isinstance(result, dict) and result.get("skipped") is True
        results.append(("skipped" if skipped else "succeeded", result, None))
    out = collect(results)
    if out["failed"] and (step[FOR_EACH_KEY].get("on_item_error", "fail") == "fail"):
        bad = [r for r in out["report"] if r["status"] == "failed"]
        raise ForEachError(f"step {step['id']!r}: {out['failed']}/{out['count']} item(s) "
                           f"failed: {bad}")
    return out, None


def _merge(step_id: str, result: dict, vars_: dict) -> None:
    """Bind the step result like every step (namespaced + flat ``setdefault``)."""
    vars_[step_id] = result
    for key, value in result.items():
        vars_.setdefault(key, value)


async def run_on_temporal(host: Any, step: dict, vars_: dict, outputs: dict, *,
                          resolve: Callable[[Any, dict], Any], **dispatch: Any) -> str:
    """``RunWorkflow._execute_step`` for a ``for_each`` step; returns its control signal.
    A :class:`ForEachError` is terminal (non-retryable): retrying the workflow task
    would resolve the same list again."""
    async def child(c: dict, scope: dict) -> tuple[Any, Any]:
        scratch: dict = {}
        control = await host._execute_step(c, scope, scratch, **dispatch)
        return scratch.get(c["id"], scope.get(c["id"])), control

    try:
        result, control = await run_items(step, vars_, resolve, child)
    except ForEachError as exc:
        from temporalio.exceptions import ApplicationError

        raise ApplicationError(str(exc), type="FOR_EACH", non_retryable=True) from exc
    _merge(str(step["id"]), result, vars_)
    outputs[str(step["id"])] = result
    return control or "continue"


async def run_in_process(executor: Any, wf: Any, step: Any, ctx: Any) -> dict:
    """``Executor._run_step`` for a ``for_each`` step: each child goes through the same
    ``_run_step`` (its own ``run_steps`` row, guard, gates) on a copied blackboard."""
    import dataclasses

    from .dsl import WorkflowStep

    raw = step.model_dump()

    async def child(c: dict, scope: dict) -> tuple[Any, Any]:
        child_ctx = dataclasses.replace(ctx, vars=scope)
        return await executor._run_step(wf, WorkflowStep.model_validate(c), child_ctx), None

    result, _ = await run_items(raw, ctx.vars, executor._resolve_value, child)
    return result


__all__ = [
    "DEFAULT_AS", "DEFAULT_MAX_ITEMS", "FOR_EACH_KEY", "FOR_EACH_PATCH", "ForEachError", "MAX_ITEMS_CEILING",
    "NOT_ITERABLE_TYPES", "ON_ITEM_ERROR", "child_id", "child_step", "collect",
    "config_problems", "item_var", "resolve_items", "run_in_process", "run_items",
    "run_on_temporal",
]
