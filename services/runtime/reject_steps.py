"""``on_reject_steps`` — the steps an ``approval`` runs when a person REJECTS it (GitLab #2149).

Harness component (rules.md §0): **Governance** (what happens after a human "no" is declared
DATA on the gate, not an ad-hoc branch) + **Orchestration** (one rule for both engines).

Why steps, not ``on_reject`` (#2148): ``on_reject`` is an activity branch and an MCP call nested
in it is refused by ``mcp_gate`` (R-9: it would dodge the level resolver and the credential
gate). A side effect after a rejection is therefore an ORDINARY step of the workflow — it has
its own guard, ``for_each`` / ``actor_from`` identity and credential gate — which the approval
names::

    {"id": "s05_approval", "type": "approval", "on_reject_steps": ["s05r_comment", ...]}

Semantics (identical on the Temporal frontier and the in-process ``DAGScheduler``)
* reject  — ``vars_[approval]`` carries the decision (``status``, ``decided_by``, ``comment``,
  ``reason_category``, ``reason_note``); the listed steps run (normal DAG rules among
  themselves); every OTHER step that has not run is skipped with a recorded reason; the run
  still ends ``succeeded`` with ``outcome='rejected'`` (``run_outcome`` reads the approvals row).
* anything else (approved / auto-skipped) — the listed steps are skipped (they only exist for a
  rejection).
* an approval WITHOUT the field behaves exactly as before (``break`` on reject).

The skip marker deliberately has NO ``skipped`` key: ``run_terminal`` degrades a run whose
declared step was ``skipped``, and a rejected run must stay ``succeeded`` so its outcome is
written (``run_outcome`` only runs for ``succeeded``).

Pure and sandbox-safe (stdlib only): imported from the Temporal workflow body.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping

#: ``workflow.patched`` id of the Temporal frontier behaviour (replay safety).
REJECT_STEPS_PATCH = "approval-reject-steps-v1"
#: Blackboard key of a step skipped because of an approval's outcome.
SKIP_KEY = "skipped_by_approval"
DECISION_KEYS = ("decided_by", "comment", "reason_category", "reason_note")


def _get(step: Any, key: str) -> Any:
    if isinstance(step, Mapping):
        return step.get(key)
    return getattr(step, key, None)


def reject_step_ids(step: Any) -> list[str]:
    """The ids an approval step declares in ``on_reject_steps`` (``[]`` when none)."""
    ids = _get(step, "on_reject_steps")
    return [str(i) for i in ids] if isinstance(ids, (list, tuple)) else []


def validate_reject_steps(steps: Iterable[Any]) -> list[str]:
    """Problems of every ``on_reject_steps`` declaration (``[]`` = valid). Rules: only an
    ``approval`` declares it; every listed id is an existing, distinct step that depends
    (transitively) on the approval; a listed step depends only on the approval, its ancestors
    or other listed steps; no step OUTSIDE the list depends on a listed step (a reject-only
    step never feeds the normal flow)."""
    steps = list(steps)
    by_id = {str(_get(s, "id")): s for s in steps}
    deps = {i: [str(d) for d in (_get(s, "depends_on") or [])] for i, s in by_id.items()}

    def ancestors(sid: str) -> set[str]:
        seen: set[str] = set()
        todo = list(deps.get(sid, []))
        while todo:
            cur = todo.pop()
            if cur not in seen:
                seen.add(cur)
                todo.extend(deps.get(cur, []))
        return seen

    problems: list[str] = []
    listed_by: dict[str, str] = {}
    for sid, step in by_id.items():
        ids = reject_step_ids(step)
        if _get(step, "on_reject_steps") is None:
            continue
        if _get(step, "type") != "approval":
            problems.append(f"step {sid!r}: on_reject_steps is only valid on an approval step")
            continue
        if len(set(ids)) != len(ids) or not ids:
            problems.append(f"step {sid!r}: on_reject_steps must list each step once (non-empty)")
        for rid in ids:
            if rid not in by_id:
                problems.append(f"step {sid!r}: on_reject_steps names unknown step {rid!r}")
                continue
            if rid == sid or sid not in ancestors(rid):
                problems.append(f"step {rid!r}: listed in {sid!r}.on_reject_steps but does not "
                                f"depend on it")
            if rid in listed_by and listed_by[rid] != sid:
                problems.append(f"step {rid!r}: listed by two approvals")
            listed_by[rid] = sid
        allowed = set(ids) | ancestors(sid) | {sid}
        for rid in ids:
            stray = [d for d in deps.get(rid, []) if rid in by_id and d not in allowed]
            if stray:
                problems.append(f"step {rid!r}: reject step depends on {stray} which are neither "
                                f"{sid!r}, its ancestors nor reject steps")
    for sid, ds in deps.items():
        for d in ds:
            if d in listed_by and sid not in {i for i in reject_step_ids(by_id[listed_by[d]])}:
                problems.append(f"step {sid!r}: depends on reject-only step {d!r} but is not "
                                f"listed in {listed_by[d]!r}.on_reject_steps")
    return problems


def decision_vars(step: Any, decision: Any, patched: Callable[[str], bool]) -> dict:
    """The blackboard record of a REJECTED approval: ``{"status"}`` as always, plus the decision
    fields when the step declares ``on_reject_steps`` (so a reject step can read
    ``${<approval>.reason_note}`` / ``.decided_by``). ``patched`` is ``workflow.patched``,
    asked only for a declaring step (no marker for any other definition)."""
    src = decision if isinstance(decision, dict) else {}
    rec: dict[str, Any] = {"status": src.get("status", "rejected")}
    if reject_step_ids(step) and patched(REJECT_STEPS_PATCH):
        rec.update({k: src.get(k) for k in DECISION_KEYS})
    return rec


def skip_record(approval_id: str, rejected: bool) -> dict:
    why = ("approval rejected: only its on_reject_steps run" if rejected
           else "approval not rejected: reject-only step")
    return {SKIP_KEY: approval_id, "reason": why}


def settle_frontier(step: Any, ctl: str | None, steps: list[dict], done: set[str],
                    vars_: dict, outputs: dict, patched: Callable[[str], bool]) -> bool:
    """Frontier hook, called right after a barrier ``step`` finished with ``ctl``.

    Returns ``True`` when the run must KEEP going (a rejected approval with reject steps: the
    caller must not ``break``). Marks the steps that will not run as done (``vars_`` +
    ``outputs`` + ``done``): on reject everything not yet run except the reject steps, else the
    reject steps. A step without ``on_reject_steps`` (or a run before the patch) is untouched."""
    ids = reject_step_ids(step)
    if not ids or ctl not in ("break", "continue", None) or not patched(REJECT_STEPS_PATCH):
        return False
    rejected = ctl == "break"
    sid = str(_get(step, "id"))
    keep = set(ids)
    for s in steps:
        cid = str(s["id"])
        if cid in done or cid == sid:
            continue
        if (rejected and cid not in keep) or (not rejected and cid in keep):
            vars_[cid] = outputs[cid] = skip_record(sid, rejected)
            done.add(cid)
    return rejected
