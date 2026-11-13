"""G8 — Activate Flow: persist workflow + schedule to PostgreSQL.

Validates schedule, department scope, graph integrity, then persists
to workflows, workflow_versions, workflow_schedules tables.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from uuid import uuid4

from ..tenant_stamp import inherited_tenant_params, inherited_tenant_sql
from .schedule_parser import parse_schedule

logger = logging.getLogger("agentos.ai.activate_flow")


def _resolve_schedule_tz(parsed_tz: str | None, tenant_id: str | None) -> str:
    """Resolve the schedule's effective timezone (config-sot P3 / B5).

    ``parse_schedule`` does not extract an explicit zone from the natural-language
    text — it always emits its bare default (``Asia/Ho_Chi_Minh``). So a parsed
    value equal to that default means "no explicit zone": fall back to the tenant's
    reporting TZ (``tenants.timezone`` → Asia/Ho_Chi_Minh). A parsed value that
    DIFFERS from the parser default is an explicit user choice and wins outright,
    keeping this forward-compatible if the parser later learns to read zones.
    """
    from .schedule_parser import _DEFAULT_TZ
    from services.api.config import tenant_timezone

    if parsed_tz and parsed_tz != _DEFAULT_TZ:
        return parsed_tz
    return tenant_timezone(tenant_id)


def compute_next_run(
    cron: str, time_zone: str = "Asia/Ho_Chi_Minh", *, now: datetime | None = None
) -> str:
    """Compute the next run from ``cron``, evaluated in ``time_zone``.

    Uses ``croniter`` — the SAME engine that resolves the cron at fire time — so
    the persisted/displayed ``next_run`` agrees with when Temporal actually fires,
    for EVERY field (minute step, hour, day-of-month incl. the last-day ``L`` from
    structured monthly schedules, and day-of-week). A previous hand-rolled
    heuristic split the cron but discarded the day-of-month/day-of-week fields, so
    ``0 8 L * *`` and weekly/monthly crons showed a wrong next_run even though the
    Temporal cron fired correctly (silent-wrong display). Delegating to croniter
    removes that whole class of drift. Falls back to "+1h" only if croniter cannot
    parse the expression, matching the old defensive behaviour. ``now`` is an
    injection point for deterministic tests; production passes nothing.
    """
    from zoneinfo import ZoneInfo

    from croniter import croniter

    base = now or datetime.now(ZoneInfo(time_zone))
    try:
        return croniter(cron, base).get_next(datetime).isoformat()
    except (ValueError, KeyError):
        return (base + timedelta(hours=1)).isoformat()


def _create_temporal_schedule(
    workflow_id: str,
    cron: str,
    *,
    time_zone_name: str | None = None,
    namespace: str = "",
    default_inputs: dict | None = None,
) -> str | None:
    """Create a Temporal schedule. Returns schedule_id or None on failure.

    MR-B (P0-2 + Hazard-1): the Schedule starts the BOOTSTRAP workflow
    ``ScheduledRunWorkflow`` (NOT ``RunWorkflow`` directly). On each cron firing the
    bootstrap mints a VISIBLE, tenant-stamped ``runs`` row via the
    ``create_scheduled_run`` activity, then starts ``RunWorkflow`` with the CORRECT
    3-arg arity ``(run_id, workflow_def_id, inputs)``. The Schedule args are
    ``[workflow_def_id, default_inputs]`` — the schedule's stored
    ``{department_scope, notify_on}`` so the fired run inherits them (the tenant is
    inherited from ``workflows.tenant_id`` inside the bootstrap activity, never from
    a client-supplied value). The previous ``args=[payload]`` (ONE dict against
    ``RunWorkflow.run(run_id, def_id, inputs)``) was an arity mismatch that produced
    a malformed, invisible scheduled run.
    """
    from services.api.config import get_temporal_host, get_temporal_namespace
    host = get_temporal_host()
    if not host:
        return None

    ns = namespace or get_temporal_namespace()

    async def _async_create() -> str:
        from temporalio.client import Client
        # FIXED: build the Schedule via the shared helper so the resolved timezone is
        # forwarded to Temporal (was dropped → cron ran in UTC, firing +7h off).
        from services.runtime.temporal_schedule import build_scheduled_run_schedule

        from services.runtime.perf.payload_codec import build_data_converter
        client = await Client.connect(
            host, namespace=ns, data_converter=build_data_converter())
        schedule_id = f"sched_{workflow_id}"
        await client.create_schedule(
            schedule_id,
            build_scheduled_run_schedule(
                workflow_id=workflow_id,
                cron=cron,
                time_zone_name=time_zone_name,
                action_run_id=f"sched-run-{workflow_id}",
                default_inputs=default_inputs or {},
            ),
        )
        return schedule_id

    try:
        loop = None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            pass

        if loop and loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(asyncio.run, _async_create())
                return future.result(timeout=10)
        else:
            return asyncio.run(_async_create())
    except Exception as exc:
        logger.warning("Temporal schedule creation failed for %s: %s", workflow_id, exc)
        return None


def _unresolved_capabilities(definition: dict) -> list[tuple[str, str]]:
    """P1-1-residual: the ``(step_id, capability)`` of every step in a built definition
    that DECLARES a ``capability`` which resolves NO registered skill. Empty for an
    ai_generated team (its steps carry no capability) and for a well-configured
    template. A non-empty result means the step would fail closed at runtime, so
    activation must reject it up-front."""
    steps = definition.get("steps") if isinstance(definition, dict) else None
    if not steps:
        return []
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    from services.runtime.workers.registry import worker_registry
    if not worker_registry.list_all():
        register_finance_workers(worker_registry)
    out: list[tuple[str, str]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        cap = step.get("capability")
        if cap and not worker_registry.find_by_capability(cap):
            out.append((str(step.get("id") or "?"), str(cap)))
    return out


def _invalid_guards(definition: dict) -> list[tuple[str, str]]:
    """P1-11 (fail-loud at activate): the ``(step_id, guard)`` of every step whose
    ``guard`` expression is malformed/unsafe (e.g. ``'a > '``). A guard that cannot
    parse would fail-safe to a fixed verdict at runtime (silently mis-gating an
    approval auto-skip), so reject it at activation instead. Uses the SAME
    ``expr_engine.check_expr`` the shared guard evaluator is built on — a valid dotted
    guard (``approve_publish.approved == true``) passes; only true syntax/safety
    violations are flagged.

    The legacy ``a || b`` fallback operator (handled by ``_lookup``, not Python syntax)
    is neutralised to a placeholder before the static check via the SAME helper the
    runtime evaluator uses (``guard.neutralize_fallbacks``) so a valid ``||`` guard is
    NOT false-rejected here while still parsing the surrounding boolean structure."""
    steps = definition.get("steps") if isinstance(definition, dict) else None
    if not steps:
        return []
    from services.runtime.specs.expr_engine import ExprError, check_bool_expr
    from services.runtime.specs.guard import neutralize_fallbacks
    out: list[tuple[str, str]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        guard = step.get("guard")
        if not guard:
            continue
        try:
            check_bool_expr(neutralize_fallbacks(str(guard)))
        except ExprError as exc:
            out.append((str(step.get("id") or "?"), f"{guard} ({exc})"))
    return out


def _invalid_spec_expressions(skill_specs: object) -> list[tuple[str, object]]:
    """Static expression-vocabulary findings used by the activate fail-closed gate."""
    from services.runtime.specs.validator import validate_expression_fields

    if not isinstance(skill_specs, list):
        return []
    return [
        (str(spec.get("id") or spec.get("name") or "?"), finding)
        for spec in skill_specs if isinstance(spec, dict)
        for finding in validate_expression_fields(spec)
    ]


def activate_workflow(
    session_id: str,
    current_graph: dict,
    schedule_nl: str,
    department_scope: list[str],
    notify_on: list[str],
    supervisor: str,
    *,
    workflow_name: str = "",
    tenant_id: str = "",
    created_by: str = "",
    authorization_grants: dict | None = None, schedule_timezone: str = "",
    schedule_mode: str = "auto", store=None, team_proposal: dict | None = None,
    schedule_spec: dict | None = None,
) -> dict:
    """Activate a workflow from a team creation session.
    Persists to workflows + workflow_versions + workflow_schedules through a
    single dialect-aware store path. ``store`` is injected by the caller
    (``routes_teams`` passes the app store); when absent it falls back to the
    app store. No direct psycopg connection is opened for the write path.
    ``schedule_mode`` (R-3/R-4, Issue 3+4):
    - ``'auto'`` (default): parse the natural-language schedule → cron, register a
      Temporal Schedule, enabled=TRUE (existing behaviour, fail-loud on Temporal
      outage in prod).
    - ``'manual'``: run-on-demand only — SKIP parse_schedule (cron stored as the
      empty string ''), no next_run, enabled=FALSE, NO Temporal schedule, and the
      TEMPORAL_UNAVAILABLE fail-loud branch does NOT apply (a manual workflow has
      no schedule to register). The workflow still lists + is triggerable via
      POST /runs.
    Returns: {ok, data: {workflow_id, status, cron, next_run, department_scope, supervisor, temporal_schedule_id, schedule_mode}, error?}
    """
    is_manual = schedule_mode == "manual"

    # 1. Parse schedule — only auto mode has a schedule to parse. Manual stores an
    #    empty cron (the column is NOT NULL → '' sentinel) and never reaches Temporal.
    sched: dict = {}
    if is_manual:
        cron = ""
    elif schedule_spec:
        # Structured choice from the Cowork wizard (freq/day/time) — exact, never
        # guessed. Build the cron deterministically; a malformed spec is a 422.
        from .schedule_parser import ScheduleSpecError, schedule_spec_to_cron
        try:
            cron = schedule_spec_to_cron(schedule_spec)
        except ScheduleSpecError:
            return {"ok": False, "error": "INVALID_SCHEDULE", "data": None}
        logger.info("activate schedule cron built from structured spec: %s", cron)
    else:
        sched = parse_schedule(schedule_nl)
        if not sched["ok"]:
            return {"ok": False, "error": "INVALID_SCHEDULE", "data": None}
        cron = sched["cron"]
        logger.info("activate schedule cron parsed from natural language: %s", cron)

    # ADDED: resolve the effective schedule timezone HERE (was previously resolved
    # much later, right before the Temporal call) so the SAME zone drives both the
    # next_run display value below AND the Temporal ScheduleSpec/DB row further
    # down — a single source of truth instead of two independent resolutions that
    # could silently diverge. An explicit ``schedule_timezone`` (B-2) wins outright.
    schedule_tz = schedule_timezone or _resolve_schedule_tz(None if is_manual else sched.get("timezone"), tenant_id)

    # 2. department_scope is optional (spec R-02 requires only schedule; the FE
    # treats it as optional alongside notify_on/supervisor). Empty = no
    # department restriction.

    # 3. Validate graph
    from .directive_engine import validate_graph
    errors = validate_graph(current_graph) if current_graph else ["No graph provided"]
    if errors:
        return {"ok": False, "error": f"GRAPH_INVALID: {'; '.join(errors)}", "data": None}

    # 4. Persist to DB
    workflow_id = f"wf_{uuid4().hex[:12]}"
    ver_id = f"wfv_{uuid4().hex[:12]}"
    sched_id = f"wfs_{uuid4().hex[:12]}"
    # Manual has no cron → no next run. Auto computes the next fire from its cron,
    # evaluated in schedule_tz (FIXED — was UTC regardless of the resolved zone).
    next_run = None if is_manual else compute_next_run(cron, schedule_tz)

    # Derive name/domain + skill_specs from session data if available
    name = f"Workflow {workflow_id}"
    domain = ""
    skill_specs = None
    recording_bindings: dict[str, str] = {}
    try:
        from services.api.teams_session_store import get_teams_session_store
        sess = get_teams_session_store().get(session_id)
        if sess:
            analysis = sess.get("analysis") or {}
            # workflow_name is required and user-confirmed; bare wf_{id} is unreachable in normal flow.
            name = workflow_name or name
            # Domain-override (user correction of an LLM mis-detection) wins over the
            # auto-detected domain. Persisted via PATCH /{session_id} {domain} and
            # validated there against the active Domain SoT, so it is a trusted slug.
            domain = sess.get("domain_override") or analysis.get("domain_detected") or ""
            skill_specs = sess.get("skill_specs")
            # D1 (group-key silent-drop, GENERIC): the session's intake_spec is the
            # COLUMN-RESOLVED source of truth. If an aggregate op's group_by was DROPPED
            # (empty) — the analysis/propose lane missed the key, or a stale edit cleared it —
            # restore it from the intake transform it descends from (provenance.intake_idx →
            # intake.transforms[].by). Conservative: FILLS an empty group_by only, never
            # overrides a non-empty one, never invents a key. Runs BEFORE the DAG/contract
            # build so the reconciled specs flow into both. A group meant to group must never
            # silently emit one global-sum row.
            _intake_spec = sess.get("intake_spec")
            _intake = _intake_spec.get("intake") if isinstance(_intake_spec, dict) else None
            if skill_specs and isinstance(_intake, dict):
                from .group_key_reconcile import reconcile_group_by_from_intake
                skill_specs, _restored = reconcile_group_by_from_intake(skill_specs, _intake)
                if _restored:
                    logger.info(
                        "Activation (session %s): auto-reconciled aggregate group_by from the "
                        "intake SoT for %d skill(s): %s",
                        session_id,
                        len(_restored),
                        _restored,
                    )
            # BUG-v3: the {skill → real recording id} map from config_draft.recording_id
            # so the published definition stores the taught recording, not rec_pending.
            # ``team_proposal`` = the proposal the contract gate already BOUND (step-keyed
            # recordings, R-4); the stored snapshot predates recordings made after propose.
            from .spec_inputs import recording_bindings_from_proposal
            proposal = team_proposal if isinstance(team_proposal, dict) else (
                sess.get("team_proposal") or {})
            recording_bindings = recording_bindings_from_proposal(proposal.get("skills"))
    except Exception:
        pass

    # Add-node spec-gap gate: a node added in the interactive editor carries
    # data.needs_spec=true but no executable skill_spec — build_workflow_definition
    # would compile it to a SILENT noop, so activation would silently no-op. BLOCK
    # at activate (the UI warning can't cover a resumed session or a direct API
    # call). Clears the moment a matching spec exists (e.g. after training).
    from .spec_workflow import find_unspecified_nodes
    unspecified = find_unspecified_nodes(current_graph, skill_specs)
    if unspecified:
        return {"ok": False, "error": f"NEEDS_SPEC: {', '.join(unspecified)}", "data": None}

    # Spec-DAG type check: when the session carries skill_specs, verify the data
    # flow across skills (output schema of A covers what B consumes for each edge
    # A->B) BEFORE compiling the runnable definition. Catches schema-mismatch /
    # orphan-edge / dangling-ref as a GRAPH_INVALID (not a 500). No specs → no-op.
    if skill_specs:
        expr_findings = _invalid_spec_expressions(skill_specs)
        if expr_findings:
            details = "; ".join(f"{sid}:{finding.path}: {finding.message}" for sid, finding in expr_findings)
            return {
                "ok": False,
                "error": f"GRAPH_INVALID: ERR_EXPR_VOCABULARY ({details})",
                "data": None,
            }
        from services.runtime.specs.dag_validator import validate_spec_dag
        # Item B / R-B2: enforce TYPED cross-skill contracts only when the config
        # flag is on (default OFF → fail-open preserved, existing untyped teams pass).
        from services.api.config import strict_output_schema
        dag_result = validate_spec_dag(
            current_graph,
            skill_specs,
            strict_outputs=strict_output_schema(tenant_id=tenant_id),
        )
        if not dag_result["ok"]:
            details = "; ".join(err["detail"] for err in dag_result["errors"])
            return {"ok": False, "error": f"GRAPH_INVALID: {details}", "data": None}

    # R-05/P2: when the session carries generated skill_specs, persist a RUNNABLE
    # WorkflowDefinition (ai_generated steps that execute via the interpreter)
    # instead of the bare graph — graph keys are preserved for display. Without
    # specs we keep the legacy graph blob (backward-compat).
    definition = current_graph
    trust_summary: dict | None = None
    if skill_specs:
        from .spec_workflow import build_workflow_definition
        try:
            definition = build_workflow_definition(
                current_graph,
                skill_specs,
                workflow_id=workflow_id,
                name=name,
                domain=domain,
                recording_bindings=recording_bindings,
            )
        except ValueError as exc:
            # A structural problem the graph validator didn't catch (e.g. a
            # duplicate node id) — fail as a graph-validation error, not a 500.
            return {"ok": False, "error": f"GRAPH_INVALID: {exc}", "data": None}

        # P1-1-residual (activate-time gate, PRIMARY): a step that DECLARES a
        # ``capability`` which resolves NO registered skill can never be risk-gated,
        # so it must NOT activate — otherwise it would fail closed at runtime (the
        # risk_gate / worker backstops). Catch it loudly here. ai_generated steps carry
        # no capability (this is a no-op for them); it guards any capability-bearing
        # step from reaching a worker where it would block.
        unresolved = _unresolved_capabilities(definition)
        if unresolved:
            details = ", ".join(f"{sid}→{cap}" for sid, cap in unresolved)
            return {
                "ok": False,
                "error": f"GRAPH_INVALID: ERR_CAPABILITY_UNRESOLVED "
                f"(declared capabilities resolve no registered skill: {details})",
                "data": None,
            }

        # P1-11: reject a malformed/unsafe step guard at activate-time (fail-loud)
        # rather than let it fail-safe to a silent fixed verdict at runtime.
        bad_guards = _invalid_guards(definition)
        if bad_guards:
            details = "; ".join(f"{sid}: {g}" for sid, g in bad_guards)
            return {
                "ok": False,
                "error": f"GRAPH_INVALID: ERR_GUARD_INVALID "
                f"(unparseable guard expression: {details})",
                "data": None,
            }

        # I-trust (spec persona-inherits-skill_type R-9): roll the skills' execution_mode
        # facets up to a FLOW-level trust summary — ADVISORY (surfaced, never blocking).
        # A flow whose every skill is deterministic is byte-reproducible ("100% chính
        # xác", auto-runnable, no LLM-HITL); any LLM step flips determinism and flags a
        # recommended approval (HITL) gate. Drives the FE trust badge + cost expectation.
        from services.runtime.skill_types import flow_execution_summary
        trust_summary = flow_execution_summary(
            [(s.get("skill_type") or "", s.get("config")) for s in skill_specs]
        )
        if trust_summary.get("needs_llm_hitl"):
            logger.info(
                "Workflow %s: %d LLM step(s), determinism=%s — recommend an approval "
                "(HITL) gate before trusting output (I-trust advisory)",
                workflow_id, trust_summary["llm_skills"],
                trust_summary["determinism"],
            )

    # R-2 fail-loud gate: without specs the definition is the BARE GRAPH (no ``steps``)
    # — the executor would report "succeeded" with zero work (the silent fake-success).
    # Refuse to persist it; NOT_RUNNABLE tells the caller to (re)generate the specs.
    if not definition.get("steps"):
        logger.warning(
            "Activation refused for session %s: workflow definition has no "
            "executable steps (skill_specs absent → bare graph). Not persisting.",
            session_id,
        )
        return {
            "ok": False,
            "error": "NOT_RUNNABLE: workflow has no executable skill steps — "
            "(re)generate the team specs before activating",
            "data": None,
        }
    # mcp R-5: an MCP write with no approval ancestor never activates (tenant catalog).
    from services.runtime.tools.mcp_gate import activation_block_reason
    if mcp_block := activation_block_reason(definition, tenant_id=tenant_id, store=store):
        return {"ok": False, "error": f"GRAPH_INVALID: {mcp_block}", "data": None}

    if authorization_grants:
        definition["_authorization_grants"] = dict(authorization_grants)
    # Persist via the store — a single, dialect-aware write path. The store's
    # _json()/_now() helpers yield psycopg-native Json/datetime on Postgres and
    # JSON strings/ISO timestamps on the SQLite test store, and bools adapt
    # natively on both, so the same SQL is correct for either backend. (Binding
    # raw int/str for boolean/jsonb columns is what caused the activate 500 —
    # psycopg does not implicitly cast int→boolean.)
    if store is None:
        from services.api.app import _store as store  # type: ignore[import]
    ts = store._now()
    with store._conn() as conn:
        store._exec(
            conn,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, created_at, updated_at, published_at, tenant_id, activated_by_session, "
            "owner_sub) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                workflow_id,
                name,
                "",
                "1.0.0",
                domain,
                supervisor,
                store._json(definition),
                "tested",  # → 'published' only via set_published below (registry R-2)

                # created_by = the actual creator, from the caller's JWT (``p.username``).
                # ``supervisor`` is the hand-entered "người giám sát" (may be blank or a
                # different person) → it must NOT double as created_by, or the skill-reuse
                # ``user`` scope never matches (TD-0018). Fall back to supervisor only for
                # callers that don't pass created_by (tests / legacy).
                created_by or supervisor,
                ts,
                ts,
                ts,
                tenant_id or None,
                session_id or None,
                # #1597: the teacher OWNS the row (as POST /workflows, R-22) — the owner-
                # credential path falls back to it when the worker has no owner (G0 inv. 4).
                created_by or "",  # NOT NULL DEFAULT ''
            ),
        )
        store._exec(conn,  # TD-1207: version + schedule inherit the workflow's tenant (never '')
            "INSERT INTO workflow_versions (id, workflow_id, version, definition_json, published_by, published_at, "
            f"tenant_id) VALUES (?, ?, ?, ?, ?, ?, {inherited_tenant_sql('workflows', 'id')})",
            (ver_id, workflow_id, "1.0.0", store._json(definition), supervisor, ts, *inherited_tenant_params(tenant_id, workflow_id)),
        )
        from ._activate_publish import publish_or_hold  # #1585: resolvable refusal ⇒ held
        held = publish_or_hold(conn, workflow_id, tenant_id=tenant_id or None, published_at=ts,
                               actor=created_by or supervisor)
        # enabled is a real Python bool (True only for auto) — never bind an int
        # into the BOOLEAN column (psycopg has no implicit int→bool cast).
        # schedule_tz was already resolved above (single source of truth shared
        # with next_run and the Temporal registration below).
        store._exec(
            conn,
            "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, timezone, enabled, "
            "schedule_mode, default_inputs, created_by, created_at, tenant_id) "
            f"VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, {inherited_tenant_sql('workflows', 'id')})",
            (
                sched_id,
                workflow_id,
                cron,
                schedule_tz,
                schedule_mode == "auto" and held is None,  # held ⇒ schedule off (#1585)
                schedule_mode,
                store._json({"department_scope": department_scope, "notify_on": notify_on}),
                # creator = who a firing ACTS FOR (RUNNER_SQL): the caller, not the supervisor text
                created_by or supervisor, ts, *inherited_tenant_params(tenant_id, workflow_id),
            ),
        )

    # 4b. D4: snapshot workflow-scoped session bindings at activation time.
    # Each taught recording skill's login session is persisted to the scoped table
    # as a SAFETY NET fallback. The primary resolution at run-start is recording-first
    # (recording_id → skill_recordings.session_ref), which is inherently per-workflow.
    # This snapshot is priority 2 — used when recording's session_ref is NULL/revoked.
    # Best-effort — failure falls back to legacy session_worker_binding at run.
    if recording_bindings and workflow_id and tenant_id:
        try:
            from services.runtime.workflow_session_bindings import snapshot_bindings_on_activate

            snapshot_bindings_on_activate(
                store,
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                session_id=session_id,
                recording_bindings=recording_bindings,
                bound_by=supervisor,
            )
        except Exception:
            logger.warning(
                "D4 snapshot_bindings_on_activate failed for workflow=%s — "
                "legacy fallback will be used at run-start",
                workflow_id,
                exc_info=True,
            )

    # 5. Temporal schedule. Manual mode has NO schedule to register — skip the
    #    Temporal call AND the fail-loud branch entirely (there is nothing that
    #    "would never fire"; the workflow is triggered on demand via POST /runs).
    if held is not None:  # committed at ``tested`` — the owner resolves it on this row
        raise held
    temporal_schedule_id = None
    if not is_manual:
        # Auto mode (graceful in dev — never fails the request; fail-loud in prod).
        # Gating MR2 item B (other None-client site): this activation persists a
        # ``workflow_schedules`` DB row whose ONLY trigger is the live Temporal
        # Schedule. If Temporal is unavailable (host unset OR connect failed →
        # ``_create_temporal_schedule`` returns None) the schedule will NEVER fire —
        # a silent durability failure identical to the create_schedule endpoint. In
        # prod (AGENTOS_REQUIRE_TEMPORAL) fail loud so the operator sees the outage
        # instead of a dead DB schedule.
        # default_inputs mirrors what is persisted on the workflow_schedules row
        # ({department_scope, notify_on}); the bootstrap stamps the tenant from the
        # workflow itself, so we do NOT pass a client-supplied tenant/chain here.
        # FIXED: pass the resolved schedule timezone (same value persisted to the
        # workflow_schedules.timezone column) so Temporal evaluates the cron in the
        # user's zone (Asia/Ho_Chi_Minh) instead of UTC — root cause of the +7h drift.
        temporal_schedule_id = _create_temporal_schedule(
            workflow_id,
            cron,
            time_zone_name=schedule_tz,
            default_inputs={"department_scope": department_scope, "notify_on": notify_on},
        )

        if temporal_schedule_id is None:
            from services.api.config import get_require_temporal
            if get_require_temporal():
                logger.error(
                    "Activation refused for workflow %s: durable engine (Temporal) "
                    "unavailable and AGENTOS_REQUIRE_TEMPORAL is set — the schedule "
                    "would never fire",
                    workflow_id,
                )
                return {"ok": False, "error": "TEMPORAL_UNAVAILABLE", "data": None}
            logger.warning(
                "Temporal unavailable — workflow %s activated with a DB-only schedule "
                "that will NOT fire (dev only; prod must fail loud)",
                workflow_id,
            )

    # Persist temporal_schedule_id via the same store (best-effort — a failure
    # here must not fail an otherwise-successful activation).
    if temporal_schedule_id:
        try:
            with store._conn() as conn:
                store._exec(
                    conn,
                    "UPDATE workflow_schedules SET temporal_schedule_id = ? WHERE id = ?",
                    (temporal_schedule_id, sched_id),
                )
        except Exception:
            logger.warning(
                "Failed to persist temporal_schedule_id for schedule %s", sched_id, exc_info=True
            )

    logger.info(
        "Workflow %s activated: cron=%s, next_run=%s, temporal=%s",
        workflow_id,
        cron,
        next_run,
        temporal_schedule_id,
    )

    return {
        "ok": True,
        "data": {
            "workflow_id": workflow_id,
            "status": "active",
            "cron": cron,
            "next_run": next_run,
            "department_scope": department_scope,
            "supervisor": supervisor,
            "temporal_schedule_id": temporal_schedule_id,
            "schedule_mode": schedule_mode,
            # I-trust (R-9): flow determinism + whether an LLM-HITL gate is recommended.
            # None for legacy bare-graph activations (no skill_specs).
            "trust": trust_summary,
        },
    }


def get_activated_workflow(workflow_id: str, store=None) -> dict | None:
    """Retrieve an activated workflow by ID — read path through the store.

    ``store`` is injected in tests; when absent it falls back to the app store,
    mirroring the write path. No direct psycopg connection is opened here.
    """
    try:
        if store is None:
            from services.api.app import _store as store  # type: ignore[import]
        with store._conn() as conn:
            row = store._fetchone(
                conn,
                "SELECT * FROM workflows WHERE id = ? AND status = 'published'",
                (workflow_id,),
            )
        if not row:
            return None
        # JSONB comes back parsed on Postgres; the SQLite test store returns the
        # raw TEXT, so decode when needed to keep the return shape identical.
        definition = row["definition_json"]
        if isinstance(definition, str):
            definition = json.loads(definition)
        return {
            "workflow_id": row["id"],
            "status": row["status"],
            "graph": definition,
            "supervisor": row["owner_role"],
            "domain": row["domain"],
        }
    except Exception as e:
        logger.warning("Failed to get workflow %s: %s", workflow_id, e)
        return None


def _reset_activated_workflows() -> None:
    """Backward-compat no-op (in-memory store removed)."""
    pass
