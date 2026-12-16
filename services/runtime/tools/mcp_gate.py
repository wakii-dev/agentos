"""The ONE activation gate for MCP tool steps (spec mcp-enablement R-5, ADR-0053 step 3).

Harness mapping (rules §0): **Governance** — a write into a company system must have a
human approval upstream of it, proven BEFORE the definition can run.

Why this module exists
----------------------
``mcp_policy.assert_approval_ancestor`` is pure: it needs ``step_id → effective level``
and only proves the DAG shape. Until R-5 the only caller that computed those levels was
the seed loader, with its own inline loop, so a workflow built by Dạy việc, a team
activation, a re-publish or an ad-hoc chat plan reached the database without the gate.
This module owns the level resolution ONCE (:func:`mcp_step_levels`) and every path
that makes a definition runnable calls :func:`assert_mcp_gate` with the tool catalog it
has at hand:

* ``ai/spec_workflow.build_workflow_definition`` — no catalog (static: the op kind says
  read or write) — covers activate, Dạy việc, intent ad-hoc plans, cross-domain, intake;
  the chat tool plan passes the tenant's resolved views as ``tool_lookup`` (ADR-0096);
* ``ai/activate_flow.activate_workflow`` — :func:`activation_block_reason` (DB catalog);
* ``workflow_versions.publish_version`` — the one ``workflow_versions`` writer (DB);
* ``workforce_seed/loader`` — the pack's own tool declarations (offline).

Teach-recorded R-15: a ``notify`` step that sends to anyone but the run owner (an
``extra`` row in ``notify_recipients``) is an external write at the action floor. The
DB callers pass those steps as ``external_writes`` (:func:`db_notify_extra_levels`), so
the same guarded-approval proof covers them — on every version pin (publish + the
run-start snapshot); ``notify_send`` re-checks at send time.

R-8: a form submitted by replaying a recording on the person's machine
(``edge_dispatch`` compiled from an ``action``/``tool_call`` op, ``device_for``) is a write
into a company system just like an MCP write, so it is governed here too — same level
rule, same approval-ancestor proof, same error codes.

How a step's level is resolved
------------------------------
* effects: the op kind of the skill the step was compiled from (``mcp_for.op_kind``:
  ``fetch`` → read, ``tool_call`` → write) and the catalog's ``effects``. Only "both
  known sources say read" is a read; anything unknown is a WRITE (fail-closed — an
  unknown effect must never be why a side effect escapes its approval).
* a ``fetch`` skill calling a tool the catalog marks ``write`` is refused outright: the
  read side cannot carry a write (R-1, ADR-0073).
* level: the catalog's declared level; with no catalog a read is L0 (OQ-6) and a write
  the action floor L3. Then ``mcp_policy.effective_level`` (THE level function: a
  destructive write ⇒ ``max(tool, L3)``; a catalog row whose annotations mark it
  non-destructive keeps its declared level).
* a step compiled from a skill also passes ``binding.check_mcp_tool_delegation``.

All refusals are ``ValueError`` subclasses whose message starts with a stable
``ERR_MCP_*`` code, so every caller maps them with its existing structural-error path
(``GRAPH_INVALID`` / ``PublishRefused`` / ``PackValidationError``) and the activate
route can name the reason.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from .mcp_policy import (
    ACTION_FLOOR_LEVEL,
    _ancestors,
    assert_approval_ancestor,
    effective_level,
    requires_approval,
)
from .mcp_catalog_levels import is_destructive
from .mcp_schema_ddl import TABLE_SERVER_TOOLS
from .mcp_targets import is_activity_only

logger = logging.getLogger("agentos.runtime.tools.mcp_gate")

#: The activity a tool-calling step dispatches (``activities/mcp_call.py``).
MCP_ACTIVITY = "mcp_call"
#: Sends a folder of a person's machine to an outside system through links that the tool named
#: in its inputs issues (``activities/folder_transfer.py``): always an L3 write, whatever the
#: catalog says about that tool — asking for the link is harmless, sending the files is not.
FOLDER_TRANSFER_ACTIVITY = "folder_transfer"
#: Every activity whose ``inputs.server`` / ``inputs.tool`` name a tool it calls.
MCP_CALL_ACTIVITIES = frozenset({MCP_ACTIVITY, FOLDER_TRANSFER_ACTIVITY})
#: Keys the ``mcp_call`` activity sets on a step result BESIDE the tool's own (flattened)
#: keys (``activities.mcp_call._result``; pinned by a test). A guard may read them on any
#: MCP step; every other key must be one the tool's contract declares (pack_checks).
MCP_RESULT_ENVELOPE = frozenset({"ok", "output", "idempotency_key", "server", "tool",
                                 "latency_ms", "delegation_level", "reused"})
#: Key on a compiled step naming the skill/op it came from (``ai/mcp_step``).
MCP_ORIGIN_KEY = "mcp_for"
#: Same provenance on a machine step (``ai/device_step``); R-8 gates the ``tool_call`` one.
DEVICE_ORIGIN_KEY = "device_for"
#: Op kind → what the op does to the company system (R-1: one op-kind per side).
MCP_OP_EFFECTS: dict[str, str] = {"fetch": "read", "tool_call": "write"}
#: OQ-6: a read with no catalog entry resolves at L0, the ``fetch`` skill's level.
READ_DEFAULT_LEVEL = "L0"
#: The activity a ``notify`` step compiles to (``activities/notify_send.py``, R-15).
NOTIFY_ACTIVITY = "notify_send"

#: The always-true guard of an approval that gates a write. Before TD-1216 the engine
#: AUTO-APPROVED a guardless approval, so an approval that proves R-5 had to carry one —
#: the same reason ``cross_domain/compile`` has ``_BOUNDARY_GUARD``. Found on kind (lane
#: mcp_onboarding, 2026-10-21): a taught "HR lead duyệt" was auto-approved by ``system``.
#: The engine now fails closed on a missing guard (``specs.guard.barrier_skip``,
#: patch ``approval-no-guard-failclosed-v1``); this guard stays as defence in depth for
#: runs replaying pre-patch histories. Retiring it = TD-1216.
ENFORCED_APPROVAL_GUARD = "True"

#: Stable error codes (message prefixes).
ERR_APPROVAL_REQUIRED = "ERR_MCP_APPROVAL_REQUIRED"
ERR_BINDING = "ERR_MCP_BINDING"
ERR_UNRESOLVED = "ERR_MCP_POLICY_UNRESOLVED"

#: ``(server_key, tool_name)`` → ``{"effects", "delegation_level", "destructive"?}`` or
#: ``None`` (``destructive`` absent ⇒ ``True``).
ToolLookup = Callable[[str, str], "dict[str, Any] | None"]


class McpGateError(ValueError):
    """An MCP step that must not become runnable. ``code`` ∈ the ``ERR_MCP_*`` set."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


#: What a recorded form submit IS at run time (``edge_dispatch`` replays a recording
#: and reads its result back) — governed by what it does, not only by provenance.
DEVICE_SUBMIT_SHAPE = {"activity": "edge_dispatch", "kind": "replay_web", "expect": "result"}


def _device_write_origin(step: dict) -> dict | None:
    """The ``device_for`` provenance of a recorded form submit (R-8), else — for a step
    with the run-time shape of a form submit but no provenance (hand-written, PUT
    /workflows) — a synthetic ``tool_call`` origin, else ``None``."""
    origin = step.get(DEVICE_ORIGIN_KEY)
    if isinstance(origin, dict) and origin.get("op_kind") in MCP_OP_EFFECTS:
        return origin
    inputs = step.get("inputs") if isinstance(step.get("inputs"), dict) else {}
    if (step.get("activity") == DEVICE_SUBMIT_SHAPE["activity"]
            and inputs.get("kind") == DEVICE_SUBMIT_SHAPE["kind"]
            and inputs.get("expect") == DEVICE_SUBMIT_SHAPE["expect"]):
        return {"op_kind": "tool_call"}
    return None


def mcp_steps(definition: dict) -> list[dict]:
    """Every step this gate governs: an MCP tool call (the step names the activity), a folder
    sent from a person's machine (``folder_transfer``) or a
    form submitted through a recording on the person's machine (R-8, ``device_for``
    names the ``tool_call`` op it was compiled from) — both write into a company system."""
    return [s for s in (definition.get("steps") or [])
            if isinstance(s, dict) and (s.get("activity") in MCP_CALL_ACTIVITIES
                                        or _device_write_origin(s) is not None)]


def _resolve_effects(step_id: str, server: str, tool: str, op_effects: str | None,
                     tool_effects: str | None) -> str:
    if op_effects == "read" and tool_effects not in (None, "read"):
        raise McpGateError(
            ERR_BINDING,
            f"step {step_id!r} is a read (fetch) but {server}.{tool} is a "
            f"{tool_effects!r} tool — a write belongs to an action skill (tool_call)")
    known = {e for e in (op_effects, tool_effects) if e}
    return "read" if known == {"read"} else "write"


def mcp_step_levels(definition: dict, *, tool_lookup: ToolLookup | None = None) -> dict[str, str]:
    """``step_id`` → EFFECTIVE delegation level for every MCP step (the ONE resolver).

    A step whose server/tool is a run-time ``${…}`` (``tools/mcp_targets``, R-6) is
    resolved for EACH pair of its ``allowed_targets`` exactly as a literal step would be
    (same effects check, same delegation check) and takes the HIGHEST level; bound with no
    valid list ⇒ ``ERR_BINDING``."""
    from .binding import check_mcp_tool_delegation
    from .mcp_policy import _level_int
    from .mcp_targets import TOOL_RE, call_targets, is_bound, target_problems
    from .mcp_absent_on import ABSENT_ON_KEY, problem as absent_on_problem
    from .mcp_soft_read import ON_ERROR_KEY

    levels: dict[str, str] = {}
    for step in mcp_steps(definition):
        step_id = str(step.get("id"))
        inputs = step.get("inputs") or {}
        device = _device_write_origin(step)
        origin = device or (step.get(MCP_ORIGIN_KEY)
                            if isinstance(step.get(MCP_ORIGIN_KEY), dict) else {})
        op_effects = MCP_OP_EFFECTS.get(str(origin.get("op_kind") or ""))
        if not device and (is_bound(inputs) or inputs.get("allowed_targets") is not None):
            issues = target_problems(inputs, effects=op_effects or "write")
            if issues:
                raise McpGateError(ERR_BINDING, f"step {step_id!r}: " + "; ".join(issues))
        literal = (str(inputs.get("server") or ""), str(inputs.get("tool") or ""))
        transfer = step.get("activity") == FOLDER_TRANSFER_ACTIVITY
        if transfer and step.get("for_each") is not None:
            raise McpGateError(ERR_BINDING, f"step {step_id!r}: folder_transfer walks the whole "
                               "folder itself and takes no for_each")
        confirm = inputs.get("confirm")
        if transfer and confirm is not None and not (
                isinstance(confirm, dict) and TOOL_RE.match(str(confirm.get("tool") or ""))):
            raise McpGateError(ERR_BINDING, f"step {step_id!r}: confirm must be an object that "
                               "names its tool literally")
        if transfer:
            from ..activities.folder_transfer_plan import confirm_problem

            problem = confirm_problem(inputs)
            if problem:
                raise McpGateError(ERR_BINDING, f"step {step_id!r}: {problem}")
        absent_on = inputs.get(ABSENT_ON_KEY)  # a step written by hand skips the compiler
        if absent_on is not None and (issue := absent_on_problem(absent_on)):
            raise McpGateError(ERR_BINDING, f"step {step_id!r}: {issue}")
        pair_levels = []
        for server, tool in ([literal] if device else call_targets(inputs)):
            # A recorded form has no catalog entry: its level comes from the op kind alone.
            decl = tool_lookup(server, tool) if tool_lookup is not None and not device else None
            if decl and decl.get("activity_only") and not transfer:
                raise McpGateError(ERR_BINDING, f"step {step_id!r}: {server}.{tool} answers with "
                                   "a credential or is half of an exchange; only an activity "
                                   "of the platform calls it (folder_transfer)")
            tool_effects = str(decl.get("effects")) if decl and decl.get("effects") else None
            effects = "write" if transfer else _resolve_effects(
                step_id, server, tool, op_effects, tool_effects)
            if effects != "read" and absent_on is not None:
                raise McpGateError(ERR_BINDING, f"step {step_id!r}: {ABSENT_ON_KEY} is declared "
                                   f"but {server}.{tool} resolves to a write")
            if effects != "read" and inputs.get(ON_ERROR_KEY) is not None:  # #2094: any stamp
                raise McpGateError(ERR_BINDING, f"step {step_id!r}: on_tool_error is declared "
                                   f"but {server}.{tool} resolves to a write — a failed write "
                                   "is never 'nothing to do' (tools/mcp_soft_read)")
            if decl and decl.get("delegation_level"):
                declared = str(decl["delegation_level"])
            else:
                declared = READ_DEFAULT_LEVEL if effects == "read" else ACTION_FLOOR_LEVEL
            # No catalog row (static / pack lookup without hints) ⇒ destructive (strict).
            destructive = bool(decl.get("destructive", True)) if decl else True
            skill_type = origin.get("skill_type")
            if skill_type:
                refusal = check_mcp_tool_delegation(
                    str(skill_type), effects=effects, tool_level=declared,
                    destructive=destructive)
                if refusal:
                    raise McpGateError(ERR_BINDING, f"step {step_id!r}: {refusal}")
            pair_levels.append(effective_level(declared, effects=effects,
                                               destructive=destructive))
        if transfer:
            pair_levels.append(ACTION_FLOOR_LEVEL)
        levels[step_id] = max(pair_levels, key=_level_int)
    return levels


def _gating_approvals(steps: list[dict], step_id: str) -> list[dict]:
    ancestors = _ancestors(steps, step_id)
    return [s for s in steps
            if str(s.get("type")) == "approval" and str(s.get("id")) in ancestors]


#: Step-input keys only the platform stamps on a governed call (tenant, identity, level,
#: run, usage) — the compiler never writes them (``ai.mcp_step._MCP_INPUT_KEYS``), so an
#: authored one (PUT /workflows, pack data) could re-point the call at another tenant's
#: server/credential or relabel who acts. ``usage_id`` names WHOSE approval / owner PAT a
#: call uses (spec mcp-aegis-jira-confluence review P1-2); ``_item_actor_sub`` names WHOSE
#: PAT a per-item ``item_actor_pat`` write is attributed to (spec ams-w1-03-monitor-pat-auto).
#: Both are stamped by ``step_for_each`` at run time, after this gate. Refused on every
#: governed step so a pack/user can never relabel who acts.
ITEM_ACTOR_SUB_INPUT = "_item_actor_sub"
RESERVED_CALL_INPUTS = frozenset({"tenant_id", "_tenant_id", "worker_id", "principal_token",
                                  "delegation_level", "run_id", "usage_id", "_run_id",
                                  "_task_id", "_inputs",  # whose run, approval, machine
                                  ITEM_ACTOR_SUB_INPUT, "_item_actor_fallback"})
#: Activities a governed side effect dispatches (never allowed in an approval branch).
_GOVERNED_ACTIVITIES = MCP_CALL_ACTIVITIES | {DEVICE_SUBMIT_SHAPE["activity"]}


def _decided_before(approval: dict, guard: str, steps: list[dict]) -> bool:
    """Every step the approval's ``guard`` reads is an ANCESTOR of the approval — so the
    value it decided on is the value the write later sees (a step runs once and its
    blackboard entry is never rewritten). A name that is no step id is a run input."""
    step_ids = {str(s.get("id")) for s in steps if isinstance(s, dict)}
    ancestors = _ancestors(steps, str(approval.get("id")))
    from ..specs.guard_algebra import referenced_roots

    return all(root in ancestors for root in referenced_roots(guard) if root in step_ids)


def _enforces(approval: dict, write: dict, steps: list[dict] | None = None) -> bool:
    """Does this approval ancestor really put a human in front of ``write``?

    * a guard that may be cleanly FALSE at run time SKIPS the barrier (no human,
      ``specs.guard.barrier_skip``) — so it only counts when it is the always-true
      :data:`ENFORCED_APPROVAL_GUARD`, the SAME expression as the write's own guard (the
      write is skipped exactly when the approval is), or — R-5, mcp-aegis-jira-confluence
      — a condition the write's guard IMPLIES (``write.guard = X and G``, approval ``G``:
      every conjunct of ``G`` is one of the write's, parsed by ``specs.guard_algebra``).
      Both guard rules hold only when the guard reads run inputs and steps decided BEFORE
      the approval (final review Pass 2: the SAME guard reading a step that runs after the
      approval is false at the barrier — skipped — and true at the write). ``X or G``
      proves nothing and stays refused;
    * an ``amount_expr`` lets the governance policy auto-approve below a threshold
      (``executor_governance.evaluate_and_maybe_auto_approve``) — never a gate."""
    if approval.get("amount_expr"):
        return False
    guard = str(approval.get("guard") or "").strip()
    write_guard = str(write.get("guard") or "").strip()
    if not guard:
        return False
    if guard == ENFORCED_APPROVAL_GUARD:
        return True
    if steps is None:  # no definition to read the order from: the identical guard only
        return guard == write_guard
    from ..specs.guard_algebra import implied_by

    return ((guard == write_guard or implied_by(guard, write_guard))
            and _decided_before(approval, guard, steps))


def enforced_approval_upstream(steps: list[dict], write: dict) -> bool:
    """Is at least one approval ancestor of ``write`` ENFORCED (:func:`_enforces`)? Pure
    over ``depends_on`` — the one rule shared by the gate below, the pack lint and the
    pack generator (a personal-data notice, factory TD-2035)."""
    return any(_enforces(a, write, steps)
               for a in _gating_approvals(steps, str(write.get("id"))))


def _assert_no_hidden_governed_calls(definition: dict) -> None:
    """A governed call nested in an approval's ``on_approve`` / ``on_reject`` branch is
    invisible to the level resolver and the credential gate, and ``on_reject`` runs AFTER
    a human said no — refused; a side effect is a step of its own."""
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        for branch in ("on_approve", "on_reject"):
            act = step.get(branch)
            if isinstance(act, dict) and act.get("activity") in _GOVERNED_ACTIVITIES:
                raise McpGateError(
                    ERR_APPROVAL_REQUIRED,
                    f"step {step.get('id')!r}: {branch} dispatches {act.get('activity')!r}"
                    " — a governed call must be its own step behind the approval")


def _assert_no_reserved_inputs(definition: dict) -> None:
    for step in mcp_steps(definition):
        inputs = step.get("inputs") if isinstance(step.get("inputs"), dict) else {}
        clash = sorted(set(inputs) & RESERVED_CALL_INPUTS)
        if clash:
            raise McpGateError(
                ERR_BINDING, f"step {step.get('id')!r}: input(s) {clash} are stamped by the "
                "platform (tenant / identity / level) and may not be authored")
        # The call's own key (``mcp_step`` writes the step's id): another step's id would
        # borrow that step's approval, approver PAT and idempotency slot.
        if "step_id" in inputs and str(inputs["step_id"]) != str(step.get("id")):
            raise McpGateError(
                ERR_BINDING, f"step {step.get('id')!r}: input 'step_id' must be the step's "
                "own id")


def assert_mcp_gate(definition: dict, *, tool_lookup: ToolLookup | None = None,
                    external_writes: dict[str, str] | None = None) -> None:
    """Resolve every MCP step's level and prove an ENFORCED ``approval`` ancestor gates
    each L3+ one (:func:`_enforces`: always-true guard, the write's own guard or a
    condition the write's guard implies; no policy auto-approve). ``external_writes`` adds other governed steps with their level
    (R-15: a notify step with extra recipients). Also refuses governed calls hidden in an
    approval branch and authored platform keys. Raises :class:`McpGateError`; a
    definition with nothing to govern is a no-op."""
    _assert_no_hidden_governed_calls(definition)
    from ..reject_steps import validate_reject_steps  # #2149: a malformed reject list is refused

    problems = validate_reject_steps(s for s in definition.get("steps") or [] if isinstance(s, dict))
    if problems:
        raise McpGateError(ERR_BINDING, "; ".join(problems))
    if not mcp_steps(definition) and not external_writes:
        return
    _assert_no_reserved_inputs(definition)
    levels = {**mcp_step_levels(definition, tool_lookup=tool_lookup),
              **(external_writes or {})}
    try:
        assert_approval_ancestor(definition, levels=levels)
    except ValueError as exc:
        raise McpGateError(ERR_APPROVAL_REQUIRED, str(exc)) from exc
    steps = list(definition.get("steps") or [])
    by_id = {str(s.get("id")): s for s in steps if isinstance(s, dict)}
    for step_id, level in levels.items():
        write = by_id.get(step_id, {})
        if requires_approval(level) and not enforced_approval_upstream(steps, write):
            raise McpGateError(
                ERR_APPROVAL_REQUIRED,
                f"step {step_id!r} calls an {level} tool but no approval upstream of it is "
                f"enforced — each one has no guard, a condition the write does not share "
                f"(a false guard auto-approves the barrier) or an amount_expr the policy "
                f"may auto-approve, so the write could run un-approved")


def govern_mcp_writes(definition: dict, *, tool_lookup: ToolLookup | None = None) -> None:
    """Build seam (``spec_workflow``): give every guardless approval upstream of a
    governed write the always-true guard, IN PLACE, then run :func:`assert_mcp_gate`.
    A guarded approval keeps its own guard (its condition is the author's).
    ``tool_lookup`` — a caller that already holds the tenant's resolved tools (the chat
    plan, ADR-0096); ``None`` ⇒ the strict static resolution (a write is L3)."""
    steps = list(definition.get("steps") or [])
    for write in mcp_steps(definition):
        for approval in _gating_approvals(steps, str(write.get("id"))):
            if not approval.get("guard"):
                approval["guard"] = ENFORCED_APPROVAL_GUARD
    assert_mcp_gate(definition, tool_lookup=tool_lookup)


def _cell(row: Any, key: str, index: int) -> Any:
    if row is None:
        return None
    return row[key] if isinstance(row, dict) else row[index]


def db_tool_lookup(cur, tenant_id: str | None) -> ToolLookup:
    """A :data:`ToolLookup` over ``mcp_server_tools`` for ``tenant_id`` (psycopg cursor).

    Reads the platform layer only (``effects`` + declared level of an ENABLED tool); the
    allow-list intersection stays a run-time decision of ``mcp_policy``. The table's
    existence is probed with ``to_regclass`` (never raises), so a database without the
    MCP tables degrades to the static resolution instead of aborting the caller's
    transaction. All SQL parameterised."""
    state: dict[str, Any] = {}

    def lookup(server: str, tool: str) -> dict[str, Any] | None:
        if not tenant_id:
            return None
        if "exists" not in state:
            cur.execute("SELECT to_regclass(%s) AS t", (TABLE_SERVER_TOOLS,))
            state["exists"] = bool(_cell(cur.fetchone(), "t", 0))
        if not state["exists"]:
            return None
        cur.execute(
            "SELECT effects, delegation_level, annotations, output_schema "
            f"FROM {TABLE_SERVER_TOOLS} "
            "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s AND enabled",
            (tenant_id, server, tool))
        row = cur.fetchone()
        if row is None:
            return None
        return {"effects": _cell(row, "effects", 0),
                "delegation_level": _cell(row, "delegation_level", 1),
                "destructive": is_destructive(_cell(row, "annotations", 2)),
                "activity_only": is_activity_only(_cell(row, "output_schema", 3))}

    return lookup


def db_notify_extra_levels(cur, tenant_id: str | None, workflow_id: str | None,
                           definition: dict) -> dict[str, str]:
    """``{notify step id: L3}`` for every ``notify_send`` step of ``definition`` that has
    an ACTIVE ``extra`` recipient in ``notify_recipients`` (R-15: sending outside the run
    owner is an external write at the action floor). No tenant / workflow id / notify
    step ⇒ ``{}``. Parameterised SQL over the caller's cursor."""
    step_ids = [str(s.get("id")) for s in (definition.get("steps") or [])
                if isinstance(s, dict) and s.get("activity") == NOTIFY_ACTIVITY]
    if not (tenant_id and workflow_id and step_ids):
        return {}
    cur.execute(
        "SELECT DISTINCT step_id FROM notify_recipients WHERE tenant_id = %s "
        "AND workflow_id = %s AND role = 'extra' AND status = 'active' "
        "AND step_id = ANY(%s)", (tenant_id, workflow_id, step_ids))
    return {str(_cell(row, "step_id", 0)): ACTION_FLOOR_LEVEL for row in cur.fetchall()}


def activation_block_reason(definition: dict, *, tenant_id: str, store: Any) -> str | None:
    """The activate path's form of the gate: ``None`` when the definition may run, else
    the ``ERR_MCP_*`` reason. Uses the tenant's catalog through ``store``; a failure to
    READ the catalog blocks (fail-closed) — "may this tenant write to that system" has
    no safe default. (Notify extras, R-15, are not read here: activation mints a NEW
    workflow id, so no recipient row can exist yet — the version pin re-runs the gate
    with them, ``workflow_versions.publish._assert_mcp_gate``.)"""
    if not mcp_steps(definition):
        return None
    try:
        if store is None:
            assert_mcp_gate(definition)
        else:
            with store._conn() as conn, conn.cursor() as cur:
                assert_mcp_gate(definition, tool_lookup=db_tool_lookup(cur, tenant_id))
    except McpGateError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: an unread catalog blocks
        logger.warning("mcp_gate: catalog read failed for tenant=%s: %s", tenant_id, exc)
        return f"{ERR_UNRESOLVED}: could not read the tool catalog ({type(exc).__name__})"
    return None


__all__ = [
    "DEVICE_ORIGIN_KEY", "ERR_APPROVAL_REQUIRED", "ERR_BINDING", "ERR_UNRESOLVED", "MCP_ACTIVITY",
    "FOLDER_TRANSFER_ACTIVITY", "MCP_CALL_ACTIVITIES",
    "MCP_RESULT_ENVELOPE",
    "MCP_OP_EFFECTS", "MCP_ORIGIN_KEY", "McpGateError", "NOTIFY_ACTIVITY", "READ_DEFAULT_LEVEL",
    "ToolLookup", "activation_block_reason", "assert_mcp_gate", "db_notify_extra_levels",
    "db_tool_lookup",
    "ENFORCED_APPROVAL_GUARD", "govern_mcp_writes",
    "mcp_step_levels", "mcp_steps",
]
