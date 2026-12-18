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
     "batch": 500,                       # optional: one run per GROUP (``for_each_batch``)
     "max_items": 50,                    # bound: more items ⇒ fail loud, never truncate
     "on_item_error": "fail",            # "fail" (default) | "continue"
     "gather": {"groups": "actors.*.group"}}  # optional fan-in (below)

Run: items run IN ORDER, one at a time (deterministic command order on Temporal). Child
``i`` is the step with id ``<id>[i]`` (same spelling as ``map_step``) and, for an
``mcp_call``, ``inputs.step_id = <id>[i]`` (its own idempotency key — an item never
de-duplicates onto another) while ``inputs.usage_id`` keeps ``<id>`` (the usage whose
owner credential the call uses). Every item sees the run blackboard plus ``as`` —
on a shallow COPY, so items never leak into each other or into the run. The step's
result is::

    {"items": [<child result> | None], "count": n, "succeeded": k, "failed": f,
     "skipped": s, "degraded": d,
     "report": [{"index", "status", "error"?, "reason"?, "code"?, "tool_error"?}]}

A FAILED item caused by an MCP call has ``report[].reason`` / ``.code`` = the hub's bounded
category / error code (``workflow_step_policy.item_error_fields``, #2082 — never parsed from
text, rule #1916); absent otherwise and on a run recorded before :data:`ITEM_REASON_PATCH`.

A child that ended DEGRADED (an MCP read that declared ``on_tool_error = "degrade"`` and could
not read, ``tools/mcp_soft_read``, #2094) is neither succeeded nor failed: status
``degraded``, counted in ``degraded``, its reason in ``report[].tool_error``, its result kept in
``items`` (``${<step>.items.<i>.tool_error}``) and NOT gathered — ``degraded > 0`` says every
``gather`` list may be missing that many items, never an "empty = nothing found" in silence.

``gather`` (optional, ``{<name>: <path>}``) adds ONE flat list per name to that result:
``<path>`` (a ``${ref}`` path, ``*`` projects a list) walked on every succeeded item's
result, list values concatenated, in item order, distinct and non-empty (the ``*`` rule of
``refs.walk_path``) — e.g. the groups of every role read per item, which a guard can test
(``x in <step>.groups``) where it cannot project a list itself. Always present (``[]``
when nothing was gathered). A name may not shadow a result key above.

An empty list is a success with ``count = 0`` (nothing due is a normal outcome), and so is
a list read from a step the run SKIPPED (its guard said it had no job — access-request-chat-
self-service T-8); any other non-list fails loud. ``on_item_error = "fail"`` runs every item, THEN fails the step
when any item failed (the report names them); ``"continue"`` keeps a partial result.
Stdlib only at import time (``temporalio`` and the pure ``workflow_step_policy`` are imported
lazily) — imported by ``workflow.py`` inside the Temporal sandbox.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Awaitable, Callable

from .for_each_batch import batch_problems, in_batches
from .refs import FRAME_ENVELOPE_KIND, TABLE_REF_KIND, walk_path

FOR_EACH_KEY = "for_each"
#: ``workflow.patched`` id of step-level ``for_each`` on the Temporal engine (S1c-fix
#: D-1). A history recorded before it ran such a step ONCE (the key was ignored), so an
#: un-patched replay keeps that path.
FOR_EACH_PATCH = "step-for-each-v1"
#: ``workflow.patched`` id of the PARENT step's ``run_steps`` row on Temporal (review P1-1:
#: the dev executor wrote it, Temporal did not, so readers that rebuild a run from rows
#: never saw ``${<id>.groups}``). A history recorded before it has no such activity.
PARENT_ROW_PATCH = "for-each-parent-row-v1"
#: ``workflow.patched`` id of the item error text (#2021): an item's ``report[].error`` is the
#: typed cause (:func:`describe_item_error`), not the ``ActivityError`` wrapper's "Activity task
#: failed". The text lands in the step result (history-derived): an older history keeps it.
ITEM_CAUSE_PATCH = "for-each-item-cause-v1"
#: ``workflow.patched`` id of the ``degraded`` item status (#2094): history-derived like the item
#: error text, so an older history keeps counting a degraded item as succeeded.
DEGRADED_PATCH = "for-each-degraded-v1"
#: ``workflow.patched`` id of ``report[].reason``/``code`` (#2082): older history keeps rows as is.
ITEM_REASON_PATCH = "for-each-item-reason-v1"
#: ``tools.mcp_soft_read.DEGRADED_FIELD`` / ``TOOL_ERROR_FIELD`` (named, not imported: sandbox).
_DEGRADED_FIELD, _TOOL_ERROR_FIELD = "degraded", "tool_error"
#: ``activities.step_row.ACTIVITY_NAME`` (named, not imported: workflow sandbox).
PARENT_ROW_ACTIVITY = "record_step_row"
DEFAULT_AS = "item"
DEFAULT_MAX_ITEMS = 50
#: Hard ceiling of ``max_items`` (same order as ``map_step.MAX_ROWS``) — a run is not a
#: batch job; a bigger list belongs in a dataset step.
MAX_ITEMS_CEILING = 200
ON_ITEM_ERROR = ("fail", "continue")
#: Steps that wait for a person / decide policy run once, never per item.
NOT_ITERABLE_TYPES = frozenset({"approval", "governance_gate"})

_AS_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_PATH_RE = re.compile(r"^[A-Za-z0-9_*]+(\.[A-Za-z0-9_*]+)*$")
#: Keys of the step result a ``gather`` name may not shadow.
RESULT_KEYS = frozenset({"items", "count", "succeeded", "failed", "skipped", "degraded",
                         "report"})
CONFIG_KEYS = frozenset("over as max_items on_item_error gather batch actor_from "
                        "actor_fallback".split())  # = contracts WorkerPackForEach
_FULL_REF_RE = re.compile(r"^\$\{([^}]+)\}$")


class ForEachError(ValueError):
    """A ``for_each`` that must not run (bad shape/not a list/too many) or failed (``fail``)."""


def for_each_config(step: dict) -> dict:  # {} if absent/not an object: config_problems names it
    return step[FOR_EACH_KEY] if isinstance(step.get(FOR_EACH_KEY), dict) else {}


def config_problems(step: dict) -> list[str]:
    """Shape problems of ``step['for_each']`` (empty = valid/absent): install, lint, engines."""
    cfg = step.get(FOR_EACH_KEY)
    if cfg is None:
        return []
    where = f"step {step.get('id')!r} for_each"
    if not isinstance(cfg, dict):
        return [f"{where} must be an object {{over, as?, max_items?, on_item_error?}}"]
    out = []
    unknown = sorted(set(cfg) - CONFIG_KEYS)
    if unknown:
        out.append(f"{where}: unknown key(s) {unknown}")
    over = cfg.get("over")
    if not (isinstance(over, str) and _FULL_REF_RE.match(over)):
        out.append(f"{where}.over must be one ${{ref}} to a list (got {over!r})")
    if not _AS_RE.match(str(cfg.get("as", DEFAULT_AS))):
        out.append(f"{where}.as must match {_AS_RE.pattern}")
    limit = cfg.get("max_items", DEFAULT_MAX_ITEMS)
    if type(limit) is not int or not 1 <= limit <= MAX_ITEMS_CEILING:
        out.append(f"{where}.max_items must be an integer 1–{MAX_ITEMS_CEILING}")
    if cfg.get("on_item_error", "fail") not in ON_ITEM_ERROR:
        out.append(f"{where}.on_item_error must be one of {ON_ITEM_ERROR}")
    out += _actor_from_problems(cfg.get("actor_from"), str(cfg.get("as", DEFAULT_AS)), where)
    if cfg.get("actor_fallback") is not None and (
            cfg.get("actor_fallback") not in ACTOR_FALLBACKS or not cfg.get("actor_from")):
        out.append(f"{where}.actor_fallback must be one of {ACTOR_FALLBACKS} "
                   "and needs actor_from")
    out += batch_problems(cfg, where) + _gather_problems(cfg.get("gather"), where)
    if step.get("type") in NOT_ITERABLE_TYPES:
        out.append(f"{where}: a {step.get('type')} step runs once, never per item")
    return out


def _gather_problems(gather: Any, where: str) -> list[str]:
    if gather is None:
        return []
    if not isinstance(gather, dict) or not gather:
        return [f"{where}.gather must be an object {{name: path}}"]
    return [f"{where}.gather {name!r}: name must match {_AS_RE.pattern} (not a result key) "
            f"and path be a dotted ${{ref}} path" for name, path in gather.items()
            if not _AS_RE.match(str(name)) or name in RESULT_KEYS
            or not (isinstance(path, str) and _PATH_RE.match(path))]


#: ``for_each.actor_from`` (spec ams-w1-03-monitor-pat-auto): a ``${<as>.<field>…}`` ref read
#: on each item to the acting person's sub, stamped per child as ``inputs._item_actor_sub``
#: for an ``item_actor_pat`` MCP call (e.g. the ticket's Monitor). Must reference the item
#: binding (``as``), never another step — the actor is a property OF the item.
def _actor_from_problems(actor_from: Any, as_var: str, where: str) -> list[str]:
    if actor_from is None:
        return []
    m = _FULL_REF_RE.match(actor_from) if isinstance(actor_from, str) else None
    if not m:
        return [f"{where}.actor_from must be one ${{ref}} to the item's actor field "
                f"(got {actor_from!r})"]
    path = m.group(1).strip()
    root = path.split(".", 1)[0]
    if root != as_var:
        return [f"{where}.actor_from {actor_from!r} must read the item binding "
                f"${{{as_var}.…}}, not {root!r}"]
    if "." not in path:
        return [f"{where}.actor_from {actor_from!r} must name a field of the item "
                f"(e.g. ${{{as_var}.monitor_name}})"]
    return []


#: ``for_each.actor_fallback`` (spec ams-w1-auto-access-monitor R-13): OPT-IN identity for an
#: item whose actor field is BLANK (no person named). ``"approver"`` ⇒ the call acts as the
#: gating approval's decider (``approver_pat``). A NAMED actor without a PAT never falls back.
ACTOR_FALLBACKS = ("approver",)
ITEM_ACTOR_FALLBACK_INPUT = "_item_actor_fallback"


def actor_sub_of(step: dict, item: Any) -> str | None:
    """The acting person's sub for ``item`` per ``for_each.actor_from`` (``None`` when the
    step declares no ``actor_from`` or the field is empty/missing). The field is read on the
    ITEM only (``actor_from`` is ``${<as>.<field>}``); a blank/missing value ⇒ ``None`` so the
    per-item MCP call fails closed (``item_actor_pat`` ⇒ resolvable 'no actor named')."""
    if not (ref := for_each_config(step).get("actor_from")):
        return None
    if not (m := _FULL_REF_RE.match(str(ref))):
        return None
    # path = "<as>.<field>[.<field>…]"; walk the tail on the item (the head is the binding).
    tail = m.group(1).strip().split(".")[1:]
    value = walk_path(item, tail) if tail else None
    text = "" if value is None else str(value).strip()
    return text or None


def gathered(results: list[tuple[str, Any, str | None]], gather: dict | None) -> dict:
    """``{name: flat list}`` of ``gather`` over the succeeded items (module doc)."""
    out: dict[str, list] = {}
    for name, path in (gather or {}).items():
        flat: list = []
        for status, result, _ in results:
            if status != "succeeded":
                continue
            value = walk_path(result, str(path).split("."))
            for v in (value if isinstance(value, list) else [value]):
                if v is not None and not (isinstance(v, str) and not v.strip()) \
                        and v not in flat:
                    flat.append(v)
        out[name] = flat
    return out


def item_var(step: dict) -> str:
    return str(for_each_config(step).get("as") or DEFAULT_AS)


def child_id(step_id: str, index: int) -> str:
    return f"{step_id}[{index}]"


def child_step(step: dict, index: int, item: Any = None) -> dict:
    """The step item ``index`` runs: no ``for_each``, its own id (and MCP call key).

    ``item`` is the current list element; when the step declares ``for_each.actor_from``
    its resolved value is stamped as ``inputs._item_actor_sub`` (spec
    ams-w1-03-monitor-pat-auto) — the per-item acting person for an ``item_actor_pat`` MCP
    call. It is a RESERVED platform input (``mcp_gate.RESERVED_CALL_INPUTS``): only this
    stamp sets it, never authored pack/user data, so who-acts stays platform-decided."""
    child = copy.deepcopy({k: v for k, v in step.items() if k != FOR_EACH_KEY})
    cid = child_id(str(step["id"]), index)
    child["id"] = cid
    inputs = child.get("inputs")
    if isinstance(inputs, dict) and inputs.get("step_id") == step["id"]:
        inputs["step_id"] = cid
        inputs["usage_id"] = step["id"]
        actor = actor_sub_of(step, item)
        if actor is not None:
            inputs["_item_actor_sub"] = actor
        elif for_each_config(step).get("actor_fallback") in ACTOR_FALLBACKS:
            inputs[ITEM_ACTOR_FALLBACK_INPUT] = for_each_config(step)["actor_fallback"]
    return child


def _skipped_source(over: str, vars_: dict) -> bool:
    """``over`` reads a step whose guard SKIPPED it (blackboard ``{"skipped": True}`` —
    the marker both engines write). Both engines resolve ``over`` before any guard (the
    step's guard is evaluated per item), so without this a list-producing step that had
    no job on the run (e.g. a project read when no project was asked) would fail every
    run that does not need the loop. Only a skipped producer counts: a ref that is simply
    missing, or a value that is not a list, still fails loud."""
    match = _FULL_REF_RE.match(over or "")
    root = match.group(1).strip().split(".", 1)[0] if match else ""
    entry = vars_.get(root) if root else None
    return isinstance(entry, dict) and entry.get("skipped") is True


def resolve_items(step: dict, vars_: dict, resolve: Callable[[Any, dict], Any]) -> list:
    """The list to iterate (fail loud on a non-list or more than ``max_items``); a list
    read from a SKIPPED step is empty (:func:`_skipped_source`)."""
    if problems := config_problems(step):
        raise ForEachError("; ".join(problems))
    cfg = step[FOR_EACH_KEY]
    items = resolve(cfg["over"], vars_)
    if items is None and _skipped_source(cfg["over"], vars_):
        return []  # the step that makes the list had no job on this run: nothing is due
    if hasattr(items, "to_dict") and hasattr(items, "columns"):  # in-process table
        items = items.to_dict(orient="records")
    elif isinstance(items, dict) and items.get("__kind__") == FRAME_ENVELOPE_KIND:
        # a table step's output crossed the activity boundary as a frame envelope (column
        # lineage / 0 rows, perf.table_transport): its rows, as walk_path reads them
        items = list(items.get("records") or [])
    if isinstance(items, dict) and items.get("__kind__") == TABLE_REF_KIND:
        # #1887: only an activity may read the rows, and whole rows would not come back through
        # a Temporal payload at this size. One column does (``workflow_table_cells``).
        raise ForEachError(
            f"step {step['id']!r} for_each.over {cfg['over']} is a table spilled to the object "
            f"store (TableRef {items.get('uri')}, {items.get('rows')} rows, {items.get('bytes')} "
            f"bytes), which for_each cannot iterate whole: iterate one column of it "
            f"(${{<step>.<table>.*.<column>}}) or make the table smaller in an earlier step")
    if not isinstance(items, (list, tuple)):
        raise ForEachError(f"step {step['id']!r} for_each.over {cfg['over']} resolved to "
                           f"{type(items).__name__}, not a list")
    items, limit = in_batches(list(items), cfg), int(cfg.get("max_items", DEFAULT_MAX_ITEMS))
    if len(items) > limit:
        raise ForEachError(f"step {step['id']!r} for_each.over has {len(items)} items, "
                           f"more than max_items {limit} — nothing was run")
    return items


def _degraded(result: Any) -> bool:
    """The child is an MCP read that ended degraded: the activity's own ``output`` is exactly
    ``mcp_soft_read.degraded_output`` (``_result`` keeps it under ``output``, an envelope key a
    tool cannot shadow) — a tool answer that merely has a ``degraded`` field is not one."""
    output = result.get("output") if isinstance(result, dict) else None
    return (isinstance(output, dict) and output.get(_DEGRADED_FIELD) is True
            and set(output) == {_DEGRADED_FIELD, _TOOL_ERROR_FIELD})


def collect(results: list[tuple[str, Any, str | None]], gather: dict | None = None,
            mark_degraded: bool = True, fields: dict[int, dict] | None = None) -> dict:
    """``[(status, result, error)]`` in item order → the step result (module doc).
    ``mark_degraded`` False = before :data:`DEGRADED_PATCH`; ``fields`` = ``{index: {reason, code}}``."""
    if mark_degraded:
        results = [("degraded" if s == "succeeded" and _degraded(r) else s, r, e)
                   for s, r, e in results]
    report = []
    for i, (status, result, error) in enumerate(results):
        row = {"index": i, "status": status}
        if error:
            row["error"] = error
        if status == "failed":
            row.update((fields or {}).get(i) or {})
        if status == "degraded":
            row[_TOOL_ERROR_FIELD] = str(result.get(_TOOL_ERROR_FIELD) or "unknown")
        report.append(row)
    return {
        "items": [r if s in ("succeeded", "degraded") else None for s, r, _ in results],
        "count": len(results),
        "succeeded": sum(1 for s, _, _ in results if s == "succeeded"),
        "failed": sum(1 for s, _, _ in results if s == "failed"),
        "skipped": sum(1 for s, _, _ in results if s == "skipped"),
        **({"degraded": sum(1 for s, _, _ in results if s == "degraded")}
           if mark_degraded else {}),
        "report": report,
        **gathered(results, gather),
    }


def _legacy_item_error(exc: BaseException) -> str:
    """The item error text of a run recorded before :data:`ITEM_CAUSE_PATCH` (replay only)."""
    return f"{type(exc).__name__}: {exc}"


def describe_item_error(exc: BaseException) -> str:
    """One item's failure as ``report[].error`` — the SAME reason the run-level path records.

    On Temporal the dispatcher raises the ``ActivityError`` WRAPPER, whose ``str()`` is the
    opaque "Activity task failed"; the real cause (e.g. ``McpCallActivityError`` with the
    person-facing "đăng nhập lại" sentence) sits on ``.cause``. A Temporal failure is therefore
    described by the canonical ``workflow_step_policy._describe_failure`` (walks ``.cause`` to
    the typed ``ApplicationError``); a plain Python exception (dev executor) already IS its
    cause and keeps ``"Type: message"``."""
    from temporalio.exceptions import FailureError

    from .workflow_step_policy import _describe_failure

    if isinstance(exc, FailureError):
        return _describe_failure(exc)
    return _legacy_item_error(exc)


def _is_cancel(exc: BaseException) -> bool:
    # temporalio.exceptions.CancelledError is an Exception subclass: never an item error.
    return type(exc).__name__ == "CancelledError"


async def run_items(step: dict, vars_: dict, resolve: Callable[[Any, dict], Any],
                    run_child: Callable[[dict, dict], Awaitable[Any]],
                    propagate: Callable[[BaseException], bool] | None = None,
                    describe: Callable[[BaseException], str] = describe_item_error,
                    mark_degraded: bool = True,
                    reason_of: Callable[[BaseException], dict] | None = None,
                    ) -> tuple[dict, Any]:
    """Run every item through the engine's own dispatcher ``run_child(child, vars)``.

    ``run_child`` returns ``(result, control)``; a control other than ``None`` /
    ``"continue"`` (a risky-action gate parked the run) stops the loop and is returned.
    ``propagate(exc)`` true ⇒ the item's error is NOT an item failure but leaves the step
    as is — a resolvable person wait (missing PAT / login, spec cross-tenant-person-pat
    R-5) that the run-level waiter parks and resumes FROM this step.
    ``describe(exc)`` / ``reason_of(exc)`` = the item's ``report[].error`` / ``.reason``+``.code``.
    Returns ``(step result, control)``; raises :class:`ForEachError` per module doc."""
    as_var = item_var(step)
    results: list[tuple[str, Any, str | None]] = []
    fields: dict[int, dict] = {}
    for index, item in enumerate(resolve_items(step, vars_, resolve)):
        scope = dict(vars_)
        scope[as_var] = item
        try:
            result, control = await run_child(child_step(step, index, item), scope)
        except Exception as exc:  # noqa: BLE001 — one item's failure is reported, not lost
            if _is_cancel(exc) or (propagate is not None and propagate(exc)):
                raise
            if reason_of is not None and (found := reason_of(exc)):
                fields[index] = found
            results.append(("failed", None, describe(exc)))
            continue
        if control not in (None, "continue"):
            return collect(results, step[FOR_EACH_KEY].get("gather"), mark_degraded,
                           fields), control
        skipped = isinstance(result, dict) and result.get("skipped") is True
        results.append(("skipped" if skipped else "succeeded", result, None))
    out = collect(results, step[FOR_EACH_KEY].get("gather"), mark_degraded, fields)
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


async def _record_parent_row(step: dict, run_id: Any, status: str,
                             result: dict | None = None, error: str | None = None) -> None:
    """The parent step's ``run_steps`` row, as the dev executor writes it (succeeded +
    the collected result incl. ``gather``, or failed + the error) — one activity, only on
    a run recorded after :data:`PARENT_ROW_PATCH` (replay-safe)."""
    from datetime import timedelta

    from temporalio import workflow

    if not workflow.patched(PARENT_ROW_PATCH):
        return
    await workflow.execute_activity(
        PARENT_ROW_ACTIVITY,
        args=[run_id, str(step["id"]), str(step.get("type") or ""), status, result, error],
        start_to_close_timeout=timedelta(seconds=30))


async def run_on_temporal(host: Any, step: dict, vars_: dict, outputs: dict, *,
                          resolve: Callable[[Any, dict], Any], **dispatch: Any) -> str:
    """``RunWorkflow._execute_step`` for a ``for_each`` step; returns its control signal.
    A :class:`ForEachError` is terminal (non-retryable): retrying the workflow task
    would resolve the same list again. The parent's own row: :func:`_record_parent_row`."""
    async def child(c: dict, scope: dict) -> tuple[Any, Any]:
        scratch: dict = {}
        control = await host._execute_step(c, scope, scratch, **dispatch)
        return scratch.get(c["id"], scope.get(c["id"])), control

    from temporalio import workflow

    from .session_resume import is_awaiting_login_failure
    # R-5: an item parked on a person wait propagates to ``frontier_with_login_waits``
    # (patched: a pre-patch run replays the old "item failed" commands).
    wait = is_awaiting_login_failure if workflow.patched("for-each-login-wait-v1") else None
    # #2021: the item's typed cause, not the wrapper (patched: an older run replays its text).
    describe = (describe_item_error if workflow.patched(ITEM_CAUSE_PATCH)
                else _legacy_item_error)
    from .workflow_step_policy import item_error_fields  # #2082 (patched: replay keeps rows)
    reason_of = item_error_fields if workflow.patched(ITEM_REASON_PATCH) else None
    try:
        result, control = await run_items(step, vars_, resolve, child, wait, describe,
                                          workflow.patched(DEGRADED_PATCH),  # #2094
                                          reason_of)
    except ForEachError as exc:
        from temporalio.exceptions import ApplicationError

        await _record_parent_row(step, dispatch.get("run_id"), "failed", error=str(exc))
        raise ApplicationError(str(exc), type="FOR_EACH", non_retryable=True) from exc
    await _record_parent_row(step, dispatch.get("run_id"), "succeeded", result)
    _merge(str(step["id"]), result, vars_)
    outputs[str(step["id"])] = result
    return control or "continue"


async def run_in_process(executor: Any, wf: Any, step: Any, ctx: Any) -> dict:
    """``Executor._run_step`` for a ``for_each`` step: each child goes through the same
    ``_run_step`` (its own ``run_steps`` row, guard, gates) on a copied blackboard."""
    import dataclasses

    from .dsl import WorkflowStep
    from .workflow_step_policy import item_error_fields

    raw = step.model_dump()

    async def child(c: dict, scope: dict) -> tuple[Any, Any]:
        child_ctx = dataclasses.replace(ctx, vars=scope)
        return await executor._run_step(wf, WorkflowStep.model_validate(c), child_ctx), None

    result, _ = await run_items(raw, ctx.vars, executor._resolve_value, child,
                                reason_of=item_error_fields)
    return result


__all__ = [
    "ITEM_ACTOR_FALLBACK_INPUT", "PARENT_ROW_ACTIVITY", "describe_item_error", "NOT_ITERABLE_TYPES",
    "DEFAULT_MAX_ITEMS", "ITEM_REASON_PATCH", "MAX_ITEMS_CEILING", "ITEM_CAUSE_PATCH", "DEFAULT_AS",
    "PARENT_ROW_PATCH", "ACTOR_FALLBACKS", "config_problems", "for_each_config", "run_on_temporal",
    "FOR_EACH_PATCH", "DEGRADED_PATCH", "run_in_process", "ON_ITEM_ERROR", "resolve_items",
    "FOR_EACH_KEY", "ForEachError", "actor_sub_of", "child_step", "run_items", "child_id",
    "gathered", "item_var", "collect",
]
