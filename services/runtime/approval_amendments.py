"""An approver changes run inputs on an approval card — generic for every workflow
(spec access-request-chat-self-service R-10).

Harness components (rules.md §0): **Governance** (only inputs the approval step
DECLARES in ``editable_inputs`` may change; who changed what is kept, append-only) and
**Validation** (a new value passes the workflow's own input contract — the ONE check
``ai/chat_card_form.value_problems`` — then every pre-approval step that reads it runs
again and the approval's own guard is evaluated on the new values; a guard that is now
cleanly false means NO write runs and the approver gets a new card with the reason).

The step declares, as data::

    "editable_inputs": ["jira_role", {"name": "jira_group",
                                      "x-agentos-options-from": {…}}]

An entry is an input name, or an object with ``name`` plus an optional choices source
for the approval-card picker (``api/_approval_options.py``) and an optional
``"suggested": "${<step>.<list>}"`` — the values the run itself suggests for that input
(e.g. the groups standing in the target project's roles). The card shows them and flags a
value outside them ("ngoài danh sách đề xuất", R-11); a suggestion never restricts the
choice (:func:`suggested_values`). A name that is not a
declared, non-``handoff_only`` input of the workflow is never editable; anything not
listed (e.g. the account being granted) is never editable either.

The run's inputs row is not rewritten: the run overlays these values (Temporal body
``RunWorkflow._settle_amendments`` / dev engine :func:`settle_in_process`, both through
:func:`dependent_steps` + :func:`recheck_problem`), so the request as asked and every
change stay readable. Top-level imports are stdlib + the pure guard reader
(``specs.guard_algebra``): the Temporal workflow module imports this file (pure
helpers, sandbox-safe); DB and engine helpers import lazily.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Iterable, Mapping

from .specs.guard_algebra import referenced_roots

#: The approval step key listing the inputs an approver may change.
EDITABLE_KEY = "editable_inputs"
#: Approval payload key carrying why a re-opened card was re-opened.
PROBLEM_KEY = "amendment_problem"
#: ``approval_is_terminal`` result key: ``{input: new value}`` of that approval.
AMENDMENTS_KEY = "amendments"
#: ``workflow.patched`` id of the Temporal re-check (new commands: re-run + re-open).
AMEND_PATCH = "approval-amendments-v1"
#: Bounds of one decision (a card is a handful of fields, never a bulk channel).
MAX_AMENDMENTS = 32
MAX_VALUE_LEN = 512
#: ``editable_inputs`` entry key: a ``${ref}`` to the run's own suggestions (R-11).
SUGGESTED_KEY = "suggested"
# R-11: suggestions read from a tool on the card's CURRENT values (an options-source shape:
# server/tool/arguments with ${input} refs/items/value), resolved per options request.
SUGGESTED_FROM_KEY = "suggested_from"
#: Most suggestions shown on one field (a card, not a list page).
MAX_SUGGESTED = 50
#: Step types never re-run by an amendment: control barriers and detached hand-offs
#: (re-running them would ask again / start a second child run), and steps with no work.
_NO_RERUN = frozenset({"approval", "governance_gate", "handoff", "noop"})
_TEMPLATE_RE = re.compile(r"\$\{([^}]*)\}")
#: A param that is exactly one input reference (``${group}``) — no expression, no path.
_SINGLE_REF_RE = re.compile(r"^\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}$")
_READ_KEYS = ("params", "inputs", "for_each", "config")

_REFUSED = "Ô này không sửa được trên phiếu duyệt."
#: Refused when a decision would approve while a required editable input is empty
#: (entry ``"required": true`` wins over the input spec) — nothing is recorded.
_REQUIRED_EMPTY = "Ô này bắt buộc — chọn giá trị trước khi duyệt."


def _get(step: Any, key: str) -> Any:
    return step.get(key) if isinstance(step, Mapping) else getattr(step, key, None)


def editable_entries(step: Any) -> dict[str, dict[str, Any]]:
    """``{name: entry}`` the approval step declares, in declared order (malformed
    entries are ignored — they make nothing editable)."""
    out: dict[str, dict[str, Any]] = {}
    for item in _get(step, EDITABLE_KEY) or ():
        entry = {"name": item} if isinstance(item, str) else item
        if isinstance(entry, Mapping) and isinstance(entry.get("name"), str):
            name = entry["name"].strip()
            if name:
                out[name] = {**dict(entry), "name": name}
    return out


def _entry_required(entry: Mapping[str, Any]) -> bool:
    """``True`` when the ``editable_inputs`` entry itself declares ``"required": true``
    (R-20). The entry wins over the input spec: a workflow input may be optional yet the
    approval step still demand a value before it approves."""
    return isinstance(entry, Mapping) and entry.get("required") is True


#: An ``editable_inputs`` entry with ``"multiple": true`` holds a LIST (spec
#: ams-w1-auto-access-monitor R-26): carried and stored as text, one value per line, so the
#: whole amendment path (API, trail, run overlay) stays the one string path.
MULTI_KEY = "multiple"
MULTI_SEP = chr(10)  # one value per line
MAX_MULTI_ITEMS = 20


def entry_multiple(entry: Any) -> bool:
    """``True`` when the ``editable_inputs`` entry declares ``"multiple": true``."""
    return isinstance(entry, Mapping) and entry.get(MULTI_KEY) is True


def multi_items(value: Any) -> list[str]:
    """The values of a multi-value text: one per line, trimmed, empty and repeated dropped
    (first one kept, order kept)."""
    if isinstance(value, (list, tuple)):
        parts = [str(v) for v in value]
    else:
        parts = str(value or "").split(MULTI_SEP)
    out: list[str] = []
    for part in parts:
        part = part.strip()
        if part and part not in out:
            out.append(part)
    return out


def suggested_values(entry: Mapping[str, Any], vars_: Mapping[str, Any]) -> list[str] | None:
    """The run's suggestions for one editable entry: ``entry["suggested"]`` (ONE
    ``${ref}``) read on the run's blackboard ``vars_`` — distinct non-empty texts, in the
    run's order, at most :data:`MAX_SUGGESTED`. ``None`` when the entry declares none or
    the declaration is not one ref; ``[]`` when the run has none (a skipped step)."""
    raw = entry.get(SUGGESTED_KEY) if isinstance(entry, Mapping) else None
    found = _TEMPLATE_RE.fullmatch(raw.strip()) if isinstance(raw, str) else None
    if found is None:
        return None
    from .refs import walk_path

    value = walk_path(dict(vars_), found.group(1).strip().split("."))
    out: list[str] = []
    for item in value if isinstance(value, (list, tuple)) else ():
        text = str(item).strip() if isinstance(item, (str, int)) and not isinstance(
            item, bool) else ""
        if text and text not in out:
            out.append(text)
    return out[:MAX_SUGGESTED]


def find_step(definition: Mapping[str, Any] | None, step_id: str) -> dict | None:
    for step in (definition or {}).get("steps") or ():
        if isinstance(step, Mapping) and step.get("id") == step_id:
            return dict(step)
    return None


def input_specs(definition: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Declared inputs by name, ``handoff_only`` ones left out (never on a card)."""
    from .intent.slots import HANDOFF_ONLY_KEY

    out: dict[str, dict[str, Any]] = {}
    for item in (definition or {}).get("inputs") or ():
        item = {"name": item} if isinstance(item, str) else item
        if isinstance(item, Mapping) and item.get(HANDOFF_ONLY_KEY) is not True:
            name = str(item.get("name") or item.get("key") or "").strip()
            if name:
                out[name] = dict(item)
    return out


def editable_inputs(definition: Mapping[str, Any] | None, step_id: str
                    ) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """``{name: (entry, input spec)}`` — declared on the step AND a card input."""
    step = find_step(definition, step_id)
    specs = input_specs(definition)
    return {name: (entry, specs[name])
            for name, entry in editable_entries(step or {}).items() if name in specs}


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def amendment_problems(
    definition: Mapping[str, Any] | None, step_id: str, amendments: Mapping[str, Any],
    *, current: Mapping[str, Any],
) -> tuple[dict[str, tuple[str | None, str]], dict[str, str]]:
    """``(changes {input: (old, new)}, problems {input: reason})`` for one decision.

    A value equal to the current one is no change (dropped). ``""`` clears an optional
    input; a required one cannot be cleared."""
    from .ai.chat_card_form import value_problems
    from .intent.slots import spec_from_input

    allowed = editable_inputs(definition, step_id)
    changes: dict[str, tuple[str | None, str]] = {}
    problems: dict[str, str] = {}
    for name, raw in amendments.items():
        name = str(name)
        if name not in allowed:
            problems[name] = _REFUSED
            continue
        entry, spec = allowed[name]
        multiple = entry_multiple(entry)
        if multiple and isinstance(raw, str):  # R-26: one per line, normalised, compared as a list
            items = multi_items(raw)
            if len(items) > MAX_MULTI_ITEMS or any(len(i) > MAX_VALUE_LEN for i in items):
                problems[name] = (f"Tối đa {MAX_MULTI_ITEMS} giá trị, mỗi giá trị tối đa "
                                  f"{MAX_VALUE_LEN} ký tự.")
                continue
            raw = MULTI_SEP.join(items)
        elif not isinstance(raw, str) or len(raw) > MAX_VALUE_LEN:
            problems[name] = f"Giá trị phải là chữ, tối đa {MAX_VALUE_LEN} ký tự."
            continue
        value = raw.strip()
        slot = spec_from_input(spec)
        if not value and (_entry_required(entry)
                          or (slot is not None and slot.required)):
            problems[name] = "Ô này bắt buộc, không để trống được."
            continue
        old = _text(current.get(name))
        old = (MULTI_SEP.join(multi_items(current.get(name))) or old) if multiple else old
        if value != (old or ""):
            changes[name] = (old, value)
    lists = {k for k, (e, _s) in allowed.items() if entry_multiple(e)}  # #2529: per value
    problems.update(value_problems(definition, {k: v for k, (_o, v) in changes.items()}, lists))
    return {k: v for k, v in changes.items() if k not in problems}, problems


def required_missing(definition: Mapping[str, Any] | None, step_id: str,
                     values: Mapping[str, Any]) -> dict[str, str]:
    """``{input: reason}`` for every editable input the approval step marks
    ``"required": true`` (R-20) whose EFFECTIVE value in ``values`` is empty — ``{}`` when
    all are filled. ``values`` is the run's inputs overlaid with this decision's
    amendments (``effective_inputs`` + ``body.amendments``). Pure: the decide route calls
    it BEFORE anything is recorded, so an empty required field refuses the approval with
    nothing written. Only entry-declared required inputs are checked here — an optional
    workflow input is unaffected unless the step demands it."""
    out: dict[str, str] = {}
    for name, (entry, _spec) in editable_inputs(definition, step_id).items():
        if not _entry_required(entry):
            continue
        raw = values.get(name)
        text = raw.strip() if isinstance(raw, str) else ("" if raw is None else str(raw).strip())
        if not text:
            out[name] = _REQUIRED_EMPTY
    out.update({k: v for k, v in constraint_problems(definition, step_id, values).items()
                if k not in out})
    return out


def _certain_input(step: Mapping[str, Any], argument: str, rule: Any,
                   values: Mapping[str, Any]) -> str | None:
    """The run input a declared write constraint reads when that is CERTAIN before the
    write: ``value_from`` naming an input, or the argument's param being exactly
    ``${<input>}``. Anything else (an expression, a step output) → ``None``: the hub
    write guard (``option_exclusions.guard_write``) checks the rendered argument."""
    if not isinstance(rule, Mapping):
        return None
    if "value_from" in rule:
        path = rule.get("value_from")
        return path if isinstance(path, str) and path in values else None
    param: Any = step.get("params") or {}
    for part in argument.split("."):
        param = param.get(part) if isinstance(param, Mapping) else None
    match = _SINGLE_REF_RE.match(param) if isinstance(param, str) else None
    return match.group(1) if match and match.group(1) in values else None


def constraint_problems(definition: Mapping[str, Any] | None, step_id: str,
                        values: Mapping[str, Any]) -> dict[str, str]:
    """``{input: reason}`` for each write after approval ``step_id`` whose declared
    ``config.input_constraints`` refuses the EFFECTIVE value of the input it certainly
    reads (#2167 R-4: the workflow precheck — a carried, un-amended system group is
    refused before consent is recorded, not by a failed write after it). The ONE
    resolver ``option_exclusions.validate_constraints``; blank values are left to the
    step's guard."""
    from .tools.option_exclusions import ExclusionError, validate_constraints

    steps = [s for s in (definition or {}).get("steps") or () if isinstance(s, Mapping)]
    skip = {s.get("id") for s in _before(steps, step_id)} | {step_id}
    out: dict[str, str] = {}
    for step in steps:
        config = step.get("config")
        constraints = config.get("input_constraints") if isinstance(config, Mapping) else None
        if step.get("id") in skip or not isinstance(constraints, Mapping):
            continue
        for argument, rule in constraints.items():
            name = _certain_input(step, str(argument), rule, values)
            for item in multi_items(values.get(name)) if name else ():
                try:
                    validate_constraints(definition or {}, {argument: {
                        "exclude_policy": rule.get("exclude_policy"), "value_from": "v"}},
                        {}, values={"v": item})
                except ExclusionError as exc:
                    out.setdefault(name, f"Không được dùng «{item}»: {exc}")
    return out


# ── which pre-approval steps read an amended input (pure, deterministic) ─────

def _roots(value: Any, out: set[str]) -> None:
    if isinstance(value, str):
        for inner in _TEMPLATE_RE.findall(value):
            out |= referenced_roots(inner)
    elif isinstance(value, Mapping):
        for item in value.values():
            _roots(item, out)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _roots(item, out)


def step_reads(step: Mapping[str, Any]) -> set[str]:
    """Every blackboard root the step reads: ``${…}`` in its params/inputs/for_each/
    config and the names in its guard."""
    out: set[str] = set(referenced_roots(step.get("guard")))
    for key in _READ_KEYS:
        _roots(step.get(key), out)
    return out


def _before(steps: list[dict], approval_id: str) -> list[dict]:
    """Steps that ran before the approval: its ``depends_on`` ancestors (DAG), else the
    steps above it (linear definition) — in definition order."""
    by_id = {s.get("id"): s for s in steps if isinstance(s, Mapping)}
    approval = by_id.get(approval_id) or {}
    if approval.get("depends_on") is None:
        ids = [s.get("id") for s in steps]
        return list(steps[: ids.index(approval_id)]) if approval_id in ids else []
    seen: set[str] = set()
    todo = list(approval.get("depends_on") or ())
    while todo:
        sid = todo.pop()
        if sid in seen or sid not in by_id:
            continue
        seen.add(sid)
        todo.extend(by_id[sid].get("depends_on") or ())
    return [s for s in steps if s.get("id") in seen]


def dependent_steps(steps: Iterable[Mapping[str, Any]], approval_id: str,
                    names: Iterable[str]) -> list[dict]:
    """Pre-approval steps to run again, in definition order: those reading an amended
    input, then (transitively) those reading a re-run step's output."""
    listed = [dict(s) for s in steps if isinstance(s, Mapping)]
    dirty = {str(n) for n in names}
    out: list[dict] = []
    for step in _before(listed, approval_id):
        if not dirty or step.get("type") in _NO_RERUN or not step_reads(step) & dirty:
            continue
        out.append(step)
        dirty.add(str(step.get("id")))
    return out


def conjuncts(expr: str) -> list[str]:
    """Top-level ``and`` parts of a guard (quotes and brackets respected)."""
    text, parts, depth, quote, start, i = str(expr or "").strip(), [], 0, "", 0, 0
    while i < len(text):
        ch = text[i]
        if quote:
            quote = "" if ch == quote else quote
            i += 2 if ch == "\\" else 1
            continue
        if ch in "'\"":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif (depth == 0 and text.startswith("and", i)
              and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_"))
              and not (text[i + 3:i + 4].isalnum() or text[i + 3:i + 4] == "_")):
            parts.append(text[start:i])
            start = i = i + 3
            continue
        i += 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def recheck_problem(guard_expr: str | None, vars_: Mapping[str, Any],
                    verdict: Callable[[str, Any], bool | None],
                    changed: Iterable[str]) -> str | None:
    """Why the approval cannot go on with the amended values, or ``None``.

    Only a CLEANLY false guard refuses (the same reading as the barrier's own skip,
    ``specs.guard.barrier_skip``); an unevaluable one already required this human."""
    if not guard_expr or verdict(guard_expr, vars_) is not False:
        return None
    failing = [c for c in conjuncts(guard_expr) if verdict(c, vars_) is False]
    names = ", ".join(sorted({str(c) for c in changed}))
    return (f"Sau khi sửa ({names}), kiểm lại cho thấy phiếu không còn đủ điều kiện: "
            + "; ".join(f"«{c}»" for c in (failing or [guard_expr]))
            + ". Chưa có bước ghi nào chạy — anh chị sửa lại giá trị hoặc từ chối phiếu.")


# ── the append-only trail (DB; API + activities only) ─────────────────────────

def record(store: Any, *, approval: Mapping[str, Any], run: Mapping[str, Any],
           changes: Mapping[str, tuple[str | None, str]], actor: str,
           flags: Mapping[str, Mapping[str, bool]] | None = None) -> None:
    """One row per changed input, one ``approval.amended`` audit event. ``flags``
    ``{input: {"outside_choices": True, "choices_unavailable": True}}`` mark a value set
    outside the loaded choices (or while they could not be loaded) on that change."""
    from .migrations.approval_amendments import TABLE

    if not changes:
        return
    tenant = str(run.get("tenant_id") or "") or None
    with store._conn() as c:  # noqa: SLF001 - runtime store boundary
        for name, (old, new) in changes.items():
            store._exec(  # noqa: SLF001
                c, f"INSERT INTO {TABLE} (approval_id, run_id, step_id, tenant_id, "
                   "input_name, old_value, new_value, amended_by) "
                   "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (approval["approval_id"], approval["run_id"], approval["step_id"], tenant,
                 name, old, new, actor))
    store.audit(run_id=str(approval["run_id"]), actor=actor, tenant_id=tenant or "",
                event_type="approval.amended",
                payload={"approval_id": approval["approval_id"],
                         "step_id": approval["step_id"],
                         "changes": [{"input": k, "old": o, "new": n,
                                      **dict((flags or {}).get(k) or {})}
                                     for k, (o, n) in changes.items()]})


def rows_for(store: Any, *, approval_id: str | None = None,
             run_id: str | None = None) -> list[dict[str, Any]]:
    """The trail of one approval or one run, oldest first."""
    from .migrations.approval_amendments import TABLE

    column, key = ("approval_id", approval_id) if approval_id else ("run_id", run_id)
    with store._conn() as c:  # noqa: SLF001 - runtime store boundary
        rows = store._fetchall(  # noqa: SLF001
            c, f"SELECT approval_id, step_id, input_name, old_value, new_value, "
               f"amended_by, amended_at FROM {TABLE} WHERE {column} = %s ORDER BY id",
            (str(key or ""),))
    return [{"approval_id": r["approval_id"], "step_id": r["step_id"],
             "input": r["input_name"], "old": r["old_value"], "new": r["new_value"],
             "by": r["amended_by"], "at": r["amended_at"].isoformat()} for r in rows]


def amended_values(rows: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """``{input: latest new value}`` of a trail (later rows win)."""
    return {str(r["input"]): str(r["new"]) for r in rows}


def effective_inputs(store: Any, run: Mapping[str, Any]) -> dict[str, Any]:
    """The run's inputs as its steps see them now: the request + every amendment."""
    return {**dict(run.get("inputs") or {}),
            **amended_values(rows_for(store, run_id=str(run.get("run_id") or "")))}


# ── dev engine (in-process executor) parity of the Temporal body ──────────────

async def settle_in_process(executor: Any, wf: Any, step: Any, ctx: Any,
                            approval_id: str, decision: dict, run_status: Any
                            ) -> tuple[str, dict]:
    """Apply the approver's amendments, re-run the steps that read them, re-check the
    approval guard; re-open the card with the reason until it passes or is rejected.
    Returns the final ``(approval_id, decision)`` (same loop as the Temporal body)."""
    from .bus import bus
    from .approval_card_enrich import enrich_card_for
    from .executor_governance import evaluate_and_maybe_auto_approve
    from .specs.text_render import resolve_display

    if not editable_entries(step):
        return approval_id, decision
    by_id = {s.id: s for s in wf.steps}
    changed: set[str] = set()
    while decision.get("status") == "approved":
        amended = amended_values(rows_for(executor.store, approval_id=approval_id))
        if not amended and not changed:
            return approval_id, decision
        ctx.vars.update(amended)
        ctx.inputs.update(amended)
        changed |= set(amended)
        steps = [s.model_dump(exclude_none=True) for s in wf.steps]
        for dep in dependent_steps(steps, step.id, amended):
            ctx.vars.pop(dep["id"], None)
            await executor._run_step(wf, by_id[dep["id"]], ctx)  # noqa: SLF001
        problem = recheck_problem(step.guard, ctx.vars, executor._guard_verdict, changed)
        if problem is None:
            return approval_id, decision
        payload = await enrich_card_for(executor, wf, step, ctx, {  # keeps title/ticket_view
            **resolve_display(step.payload, ctx.vars, executor._resolve_value), PROBLEM_KEY: problem})
        # amount_expr dropped: a re-opened card is never policy-auto-approved (a human
        # must see the reason), quorum still applies.
        _auto, approval_id, _eff = evaluate_and_maybe_auto_approve(
            executor, step.model_copy(update={"amount_expr": None}), ctx,
            approver_role=step.approver_role or (wf.approver_role or ""), payload=payload)
        executor.store.set_run_status(ctx.run_id, run_status.AWAITING_APPROVAL.value)
        decision = await bus.wait(f"approval:{approval_id}")
        executor.store.set_run_status(ctx.run_id, run_status.RUNNING.value)
    return approval_id, decision


__all__ = ["MAX_MULTI_ITEMS", "MULTI_KEY", "MULTI_SEP", "entry_multiple", "multi_items",
           "SUGGESTED_FROM_KEY", "AMENDMENTS_KEY", "AMEND_PATCH", "EDITABLE_KEY", "MAX_AMENDMENTS",
           "MAX_VALUE_LEN", "PROBLEM_KEY", "amended_values", "amendment_problems",
           "conjuncts", "dependent_steps", "editable_entries", "editable_inputs",
           "effective_inputs", "find_step", "input_specs", "recheck_problem",
           "record", "required_missing", "rows_for", "settle_in_process",
           "step_reads", "suggested_values"]
