"""S6 — dispatch a gated plan. ONE executor, no second path (SDD ch.3.8).

Everything that RUNS runs on Temporal. That includes the ad-hoc ``run_skill``
case: instead of a bespoke "just execute these skills" lane, the plan is
compiled into an **ephemeral workflow row** (``workflows.ephemeral = TRUE``,
``expires_at = now() + 7 days`` — columns already in the v3 core schema) and then
started exactly like any other run (B's decision at OQ-17). "Save as a workflow"
later is a single ``UPDATE ephemeral = FALSE``, not a migration of a different
execution model.

Kinds that do not run server-side (``kb_answer``, ``teach``, ``brain``,
``status``, ``clarify``) return a typed FRAME and nothing else: the KB cascade still owns
answering (ADR-0048) and the wizard still owns teaching. The gateway does not
re-implement either — it hands over with the label pinned, which is the whole
point of having one gate in front of many surfaces.

``gate == "ask"`` never starts an effect: it creates a human task
(``human_inbox``) carrying the plan preview, and the effect waits for the
approval signal that the run workflow already implements.

``store`` and ``client`` are INJECTED. In the API they are the real store and
Temporal client; a test passes doubles and asserts the call shape. That keeps
this module free of app-singleton imports and makes "did it start exactly one
run?" assertable.
"""
from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from typing import Any

from ..recording_params import ParamInvalid
from ..run_param_check import PARAM_CLOCK_KEY, typed_run_inputs
from ..session_runner_gate import (
    INITIATOR_EMPLOYEE_CODE_INPUT_KEY, ORIGIN_DEVICE_INPUT_KEY, RUN_ACTOR_INPUT_KEY,
    TRIGGER_INPUT_KEY, initiator_identity_inputs,
)
from .labels import ref_of
from .plan import GATE_ASK, GATE_DENY, JobPlan

#: Task queue of the durable run workflow (same constant the runs route uses).
TASK_QUEUE = "agentos-default"
WORKFLOW_ENTRYPOINT = "RunWorkflow"

#: Lifetime of an ad-hoc compiled workflow before the GC archives it (SDD 3.11).
EPHEMERAL_TTL_DAYS = 7
#: ``_trigger.kind`` of a run started from a chat turn (a ticket poll stamps ``ticket``).
TRIGGER_CHAT = "chat"


class DispatchError(RuntimeError):
    """Dispatch could not be performed (fail-loud, never silently dropped)."""


@dataclass(frozen=True)
class DispatchResult:
    """What the surface should render."""

    event: str
    payload: dict[str, Any]


async def dispatch(
    plan: JobPlan, *, principal: Any, gate: str, conn: Any = None,
    store: Any = None, client: Any = None,
) -> DispatchResult:
    """Execute (or defer) ``plan``. ``gate`` is the S5 verdict, not a suggestion."""
    if gate == GATE_DENY:
        return DispatchResult("refused", {"plan": plan.to_dict(),
                                          "reason": "policy_deny"})
    if plan.missing:
        return DispatchResult("clarify", {"reason": "missing_params",
                                          "fields": list(plan.missing),
                                          "plan": plan.to_dict()})
    handler = _HANDLERS.get(plan.kind)
    if handler is None:
        # A kind outside the dispatch table is a programming error — the one
        # thing we must never do is quietly treat it as "answer from the KB".
        raise DispatchError(f"no dispatch route for kind {plan.kind!r}")
    return await handler(plan, principal, gate, conn, store, client)


async def _dispatch_kb(plan, principal, gate, conn, store, client):
    """Hand over to the KB cascade with the label pinned."""
    del principal, gate, conn, store, client
    return DispatchResult("kb_answer", {"target": plan.target,
                                        "plan": plan.to_dict()})


async def _dispatch_frame(plan, principal, gate, conn, store, client):
    """Teach / brain / clarify: a frame for the client, no server-side effect."""
    del principal, gate, conn, store, client
    return DispatchResult(plan.kind, {"target": plan.target,
                                      "plan": plan.to_dict()})


async def _dispatch_workflow(plan, principal, gate, conn, store, client):
    if gate == GATE_ASK:
        return _preview(plan, principal, conn)
    try:
        run_id = await start_run(plan, principal=principal, store=store,
                                 client=client, workflow_id=ref_of(plan.target),
                                 conn=conn)
    except ParamInvalid as exc:     # R-5: asked back, exactly like a missing param
        return _param_clarify(plan, exc)
    return DispatchResult("run_started", {"run_id": run_id,
                                          "workflow_id": ref_of(plan.target),
                                          "plan_hash": plan.plan_hash})


async def _dispatch_skill(plan, principal, gate, conn, store, client):
    if gate == GATE_ASK:
        return _preview(plan, principal, conn)
    workflow_id = compile_ephemeral(plan, principal=principal, conn=conn)
    try:
        run_id = await start_run(plan, principal=principal, store=store,
                                 client=client, workflow_id=workflow_id, conn=conn)
    except ParamInvalid as exc:
        return _param_clarify(plan, exc)
    return DispatchResult("run_started", {"run_id": run_id,
                                          "workflow_id": workflow_id,
                                          "ephemeral": True,
                                          "plan_hash": plan.plan_hash})


async def _dispatch_action(plan, principal, gate, conn, store, client):
    """A tool call ALWAYS goes through a human task first (ADR-0053 §5).

    Even ``gate == "allow"`` only means "no approval needed to PREPARE it"; the
    actual ``tools/call`` belongs to the MCP chapter (T-16) and is not reachable
    from this slice. Returning a preview is the honest behaviour — the
    alternative (calling the tool here) would be a second execution path.
    """
    del store, client
    return _preview(plan, principal, conn)


_HANDLERS = {
    "kb_answer": _dispatch_kb,
    "run_workflow": _dispatch_workflow,
    "run_skill": _dispatch_skill,
    "action": _dispatch_action,
    "teach": _dispatch_frame,
    "brain": _dispatch_frame,
    # Read-only: the surface renders the run list (``intent/chat_kinds.py``).
    "status": _dispatch_frame,
    "clarify": _dispatch_frame,
}


def _param_clarify(plan: JobPlan, exc: Any) -> DispatchResult:
    """A typed recording parameter refused at run start ⇒ the person is asked for it."""
    return DispatchResult("clarify", {"reason": exc.code, "fields": [exc.key],
                                      "detail": str(exc), "plan": plan.to_dict()})


def _preview(plan: JobPlan, principal: Any, conn: Any) -> DispatchResult:
    """Return the "here is what I would do" frame for a gated plan.

    The human-task row is deliberately NOT created here. ``human_inbox.
    create_task`` is an ``async`` function keyed on ``worker_id`` +
    ``input_fields`` (it is the worker-step inbox), and a chat-turn preview has
    no worker step yet — inventing one would mean inventing its contract. The
    approval inbox wiring is handoff IR-9 (T-16 / Governance chapter). Until
    then the surface shows the preview and nothing runs, which is the safe
    direction: a plan that needs a human is never dispatched.
    """
    del principal, conn
    return DispatchResult("approval_required", {
        "plan": plan.to_dict(), "plan_hash": plan.plan_hash,
        "approval_inbox": "pending_integration",
    })


#: The workflow row a run door authorises (``ephemeral`` feeds ``may_trigger``, R-9).
_RUN_ROW_SQL = ("SELECT id, tenant_id, worker_id, visibility, ephemeral, definition_json "
                "FROM workflows WHERE id = %(id)s AND tenant_id = %(tenant)s")


def may_start_plan(target: Any, principal: Any, *, kind: str, plan_target: str,
                   tenant_id: str) -> Any:
    """R-9 at the chat confirm doors, BEFORE the confirmation is consumed (a refusal must
    not burn it). A ``runs.trigger`` holder passes as before (no DB read; the assignment
    half is applied at the effect by :func:`_assert_assigned`). Without it,
    ``membership_access.may_trigger`` decides: a ``run_workflow`` plan on its workflow
    row (an explicit runner row opens it); every other startable kind (``run_skill``,
    ``sheet_page_read``, an MCP tool plan) runs a NEW / ephemeral row ⇒ refused."""
    from services.runtime.workers import membership as mb
    from services.runtime.workers.membership_access import may_trigger

    from .labels import is_valid_label

    if mb.has_permission(principal, mb.PERMISSION_RUN_TRIGGER):
        return mb.Decision(True, "runs_trigger")
    row: dict = {"tenant_id": tenant_id, "ephemeral": True}
    if kind == "run_workflow" and is_valid_label(plan_target):
        row = mb.fetch_one(target, _RUN_ROW_SQL,
                           {"id": ref_of(plan_target), "tenant": tenant_id}) or {
                            "tenant_id": tenant_id}   # vanished ⇒ start_run refuses later
    return may_trigger(target, principal, row)


def _assert_assigned(store: Any, principal: Any, workflow_id: str,
                     tenant_id: str, conn: Any = None) -> dict:
    """Chat-confirm door for the worker-assignment rule (spec O-3).

    Chat is a SECOND door onto the same effect as ``POST /runs``, so it must apply
    the same authorisation or it becomes the weak one (the reason the route already
    re-checks ``runs.trigger`` on a confirm — plan AD-9). The rule is not duplicated
    here: ``workers/membership.may_run`` (= ``membership_access.may_trigger``, R-9: an
    explicit runner row runs without ``runs.trigger``) is the one implementation, and this reads
    the workflow row it is about to start so the decision is about that exact row.

    Reads through ``conn`` when the caller already holds one (``dispatch()`` does),
    else through the store. A target that cannot be read is NOT silently allowed — a
    confirm whose workflow vanished must fail, and ``create_run``'s FK would fail
    anyway, later and less legibly.

    The lookup is scoped to the caller's tenant with NO legacy ``tenant_id IS NULL``
    carve-out, because ``_run_start_service.resolve_workflow_for_run`` has none
    either ("legacy NULL-tenant rows are likewise not runnable"). Two doors onto the
    same effect must agree on the hard isolation boundary, or the newer one silently
    becomes the weak one. Nothing legitimate arrives here with a NULL tenant: the
    workflow lane's candidates come from ``intent/context`` (``WHERE tenant_id =
    %(tenant)s``), the skill lane's row is minted by :func:`compile_ephemeral` with
    the principal's own tenant, and ``start_run`` refuses a tenant-less caller above.

    Raises ``PermissionError`` (not ``DispatchError``): "you may not" is not "the
    queue is unavailable", and the surface maps the two to different HTTP statuses
    (403 vs 503 — handoff IR-4).
    """
    from services.runtime.workers.membership import fetch_one, may_run

    target = conn if conn is not None else store
    row = fetch_one(target, _RUN_ROW_SQL, {"id": workflow_id, "tenant": tenant_id})
    if not row:
        raise DispatchError(
            f"workflow {workflow_id} not found in tenant {tenant_id!r}; refusing "
            "to start a run for a target that cannot be authorised")
    decision = may_run(target, principal, row)
    if not decision.allowed:
        raise PermissionError(
            f"{getattr(principal, 'username', '')!r} is not assigned to worker "
            f"{decision.worker_id!r} which owns workflow {workflow_id} "
            f"({decision.via})")
    return row


def _definition_of(row: Any) -> Any:
    """The stored definition of a workflow row (JSON text or already parsed)."""
    raw = (row or {}).get("definition_json") if isinstance(row, dict) else None
    return json.loads(raw) if isinstance(raw, str) else raw


def _stamp_param_clock(store: Any, row: Any, inputs: dict, *, tenant_id: str,
                       workflow_id: str) -> None:
    """The chat / MCP confirm is a person's door like ``POST /runs`` (review MAP-1 / R-5):
    a workflow that replays recordings gets the SAME typed-parameter check and the SAME
    frozen parameter clock (``run_param_check.run_start_clock``) before any run row. A bad
    or missing value raises ``ParamInvalid`` (the caller asks for it); an unreadable stored
    schedule zone is a :class:`DispatchError` — never guessed."""
    from ..ai.spec_inputs import recording_fetch_ops
    from ..run_param_check import ScheduleZoneError, run_start_clock

    definition = _definition_of(row)
    if not isinstance(definition, dict) or not recording_fetch_ops(definition):
        return
    try:
        inputs[PARAM_CLOCK_KEY] = run_start_clock(
            store, definition, inputs, tenant_id=tenant_id, workflow_id=workflow_id)
    except ScheduleZoneError as exc:
        raise DispatchError(str(exc)) from exc


async def start_run(
    plan: JobPlan, *, principal: Any, store: Any, client: Any, workflow_id: str,
    principal_token: str | None = None, worker_id: str | None = None,
    conn: Any = None,
) -> str:
    """Create the run row then start the durable workflow (one effect, one id).

    Mirrors ``api/routes_runs.py`` (the canonical path): ``create_run`` stamps
    the pinned version, then ``start_workflow`` uses the run id as the Temporal
    workflow id, which makes a duplicate start a no-op rather than a second run.
    A start failure marks the run ``failed`` instead of leaving it ``pending``
    forever.
    """
    if store is None or client is None:
        raise DispatchError(
            "dispatch needs a run store and a Temporal client; refusing to run "
            "a plan through a non-durable path")
    initiator = str(getattr(principal, "username", "") or "")
    # The AUTHORITATIVE tenant must travel INSIDE the run inputs, exactly as the
    # canonical ``POST /runs`` path does (``api/_run_start_service.py``:
    # ``run_inputs["chain"] = tenant_id``). Two things read it and both break
    # silently without it: ``store.create_run`` stamps ``runs.tenant_id`` from
    # ``inputs["chain"]``, and the engine threads ``vars_["chain"]`` into every
    # activity payload as ``_tenant_id`` — which is how a tool call knows which
    # tenant's registry and credentials it may touch. Fail LOUD instead of
    # starting a tenant-less run: a run with no tenant is unattributable work.
    tenant_id = str(getattr(principal, "tenant_id", "") or "")
    if not tenant_id:
        raise DispatchError(
            "refusing to start a run without a tenant: the caller has no chain")
    row = _assert_assigned(store, principal, workflow_id, tenant_id, conn)
    # A slot's choice is text ("11"), a declared number must reach its tool as one (#1916).
    params = typed_run_inputs(_definition_of(row), dict(plan.params))
    _assert_credentials_ready(store, row, tenant_id=tenant_id, workflow_id=workflow_id,
                              conn=conn,
                              identity_provider=getattr(principal, "identity_provider", None),
                              inputs=params)
    # #2201: the door that started the run, and the person it acts for (the asker), are
    # SERVER-owned (``SERVER_OWNED_RUN_INPUT_KEYS``): a workflow tells a chat run apart
    # from a scanned / Portal one by ``${_trigger.kind}`` alone.
    inputs = {**params, "chain": tenant_id, "initiator": initiator,
              "plan_hash": plan.plan_hash, TRIGGER_INPUT_KEY: {"kind": TRIGGER_CHAT},
              RUN_ACTOR_INPUT_KEY: initiator}
    inputs.pop(PARAM_CLOCK_KEY, None)               # server-owned, never from a client
    # The asker's company employee code, from the verified token only (hr-07-fptshop AD-22).
    inputs.pop(INITIATOR_EMPLOYEE_CODE_INPUT_KEY, None)
    inputs.update(initiator_identity_inputs(principal))
    from ..devices.origin import origin_inputs

    inputs.pop(ORIGIN_DEVICE_INPUT_KEY, None)       # the machine it is started from (#3325)
    inputs.update(origin_inputs(store, tenant_id=tenant_id, user_sub=initiator))
    _stamp_param_clock(store, row, inputs, tenant_id=tenant_id, workflow_id=workflow_id)
    # The digital worker that owns the process: plain attribution data (never a
    # secret) which the tool activity needs as its IDENTITY — the vault only
    # lets a BOUND worker read the credential stored below.
    if worker_id:
        inputs["worker_id"] = worker_id
    run_id = store.create_run(
        workflow_id=workflow_id, workflow_version="", inputs=inputs,
        workspace="", initiator=initiator)
    # The requester's own credential, for a tool server configured
    # ``token_strategy="user"``. It goes to the VAULT keyed by this run — never
    # into ``inputs`` above, which is persisted on the run row and copied into
    # audit payloads (that would be a live token at rest in plain data). No
    # token = the run still starts: only a `user`-strategy tool needs one, and
    # that call fails closed with a message naming the tool.
    if principal_token:
        from ..session_vault import SessionVault
        from ..tools.mcp_user_token import store_user_token

        try:
            store_user_token(SessionVault(), tenant_id=tenant_id, run_id=run_id,
                             token=principal_token, actor=initiator,
                             worker_id=worker_id)
        except Exception as exc:  # noqa: BLE001 - fail before the workflow starts
            store.set_run_status(run_id, "failed", error=f"vault: {exc}")
            raise DispatchError(
                f"could not store the requester credential for the run: {exc}"
            ) from exc
    try:
        await client.start_workflow(
            WORKFLOW_ENTRYPOINT,
            args=[run_id, workflow_id, {**inputs, "run_id": run_id}],
            id=run_id, task_queue=TASK_QUEUE)
    except Exception as exc:  # noqa: BLE001 - re-raised after marking the run
        store.set_run_status(run_id, "failed", error=str(exc))
        raise DispatchError(f"failed to start workflow: {exc}") from exc
    from ..factory_metrics import record_run
    record_run(worker=(row or {}).get("worker_id"), workflow=workflow_id, trigger="chat",
               outcome="started")
    return run_id


def _assert_credentials_ready(store: Any, row: dict, *, tenant_id: str, workflow_id: str,
                              conn: Any = None, identity_provider: str | None = None,
                              inputs: dict | None = None) -> None:
    """mcp-enabler R-7 / T-6: a chat run never starts while a ``skill_owner_secret``
    usage of the workflow lacks a live binding. Refused BEFORE the run row exists, so the
    person sees the sentence naming skill + system instead of a run that fails at the
    tool. Re-raised as the gate's ``CredentialNotReady`` (not a :class:`DispatchError`):
    "the owner must connect X" is a 409 for the surface, not "the queue is down".

    Same door, same refusal: a requester signed in by password (no ``identity_provider``)
    whose run would forward that bearer to a company system (``mcp_requester_identity``)."""
    from ..factory_metrics import record_run
    from ..tools.mcp_credential_gate import CredentialNotReady
    from ..tools.mcp_requester_identity import assert_person_run_ready

    # The row ``_assert_assigned`` just read IS the definition this run starts (same
    # decision, same row) — never a second read that could see another definition.
    row = row or {}
    try:
        assert_person_run_ready(conn if conn is not None else store, tenant_id=tenant_id,
                                workflow_id=workflow_id,
                                definition=row.get("definition_json") or {},
                                identity_provider=identity_provider, inputs=inputs)
    except CredentialNotReady:
        record_run(worker=row.get("worker_id"), workflow=workflow_id, trigger="chat",
                   outcome="refused")
        raise


def compile_ephemeral(plan: JobPlan, *, principal: Any, conn: Any) -> str:
    """Compile a ``run_skill`` plan into a temporary workflow row.

    Uses the two canonical builders — ``ai._skill_factory.op_to_skill`` for the
    skill spec + graph node, and ``ai.spec_workflow.build_workflow_definition``
    for the definition — so an ad-hoc plan is validated by the SAME DAG rules as
    a designed one, and there is no second compiler (§6.4 / SDD 3.8).

    The op kind comes from the skill type's op family. When the family has more
    than one member (``transform`` has six) the caller must say which one via
    ``params["op_kind"]``; an ambiguous family raises instead of picking one,
    because "pick the first" would silently run a different operation than the
    user asked for.
    """
    if conn is None:
        raise DispatchError("compiling an ad-hoc plan needs a DB connection")
    from services.runtime.ai._skill_factory import op_to_skill
    from services.runtime.ai.spec_workflow import build_workflow_definition
    from services.runtime.skill_types import op_family

    skill_type = ref_of(plan.target)
    params = dict(plan.params)
    op_kind = str(params.pop("op_kind", "") or "") or _single_op_kind(
        skill_type, op_family(skill_type))
    workflow_id = "wf_eph_" + secrets.token_hex(5)
    name = str(params.get("title") or f"Việc tạm: {skill_type}")[:80]
    skill_id = f"{skill_type}_1"
    spec, node = op_to_skill(
        skill_id, {"id": "op_1", "kind": op_kind, "params": params},
        skill_type=skill_type, op_label=name, mission=name, node_desc=name,
        input_refs=[])
    try:
        definition = build_workflow_definition(
            {"nodes": [node], "edges": []}, [spec], workflow_id=workflow_id,
            name=name, domain=str(getattr(principal, "domain", "") or ""))
    except ValueError as exc:
        # A one-skill plan cannot carry its own approval step, so an MCP write
        # (``action``/``tool_call``) is refused here by the build's gate — never run.
        raise DispatchError(f"ad-hoc plan cannot be compiled: {exc}") from exc
    return insert_ephemeral_workflow(conn, principal=principal, workflow_id=workflow_id,
                                     name=name, definition=definition)


def insert_ephemeral_workflow(conn: Any, *, principal: Any, workflow_id: str, name: str,
                              definition: dict) -> str:
    """Persist an ad-hoc definition as the caller's ephemeral, personal workflow row.

    The ONE writer of chat-compiled workflows (``run_skill`` here, an MCP tool plan in
    ``ai/mcp_chat_plan``): same TTL, visibility and owner rule for both."""
    tenant_id = str(getattr(principal, "tenant_id", "") or "")
    owner = str(getattr(principal, "username", "") or "")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, "
            "visibility, status, ephemeral, expires_at, definition_json, "
            "created_by) VALUES (%s, %s, %s, %s, %s, 'personal', 'published', "
            "TRUE, NOW() + make_interval(days => %s), %s, %s)",
            (workflow_id, tenant_id, name, "Kế hoạch tạm từ Cổng ý định", owner,
             EPHEMERAL_TTL_DAYS, _as_json(definition), owner))
    conn.commit()
    return workflow_id


def _single_op_kind(skill_type: str, family: frozenset) -> str:
    """The one op kind of ``skill_type``, or fail loud (never a silent pick)."""
    if len(family) == 1:
        return next(iter(family))
    if not family:
        raise DispatchError(
            f"skill type {skill_type!r} runs no interpreter op, so it cannot be "
            "an ad-hoc plan on its own")
    raise DispatchError(
        f"skill type {skill_type!r} has {len(family)} possible operations "
        f"({sorted(family)}); the plan must name one in params['op_kind']")



def _as_json(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=str)


__all__ = [
    "EPHEMERAL_TTL_DAYS", "TASK_QUEUE", "WORKFLOW_ENTRYPOINT", "DispatchError",
    "DispatchResult", "compile_ephemeral", "dispatch", "insert_ephemeral_workflow",
    "may_start_plan", "start_run",
]
