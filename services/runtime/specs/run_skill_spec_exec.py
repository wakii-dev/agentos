"""Single execution path for an ``ai_generated`` workflow step (MR-A).

Both the in-process dev :class:`~services.runtime.executor.Executor` and the new
Temporal ``run_skill_spec`` activity call :func:`execute_skill_spec_step`, so the
two engines produce *identical* side-effects for an AI-authored step — parity is
**structural** (one implementation), not a fragile copy-paste between two code
paths.

Why this exists (P0-1)
----------------------
``spec_workflow.build_workflow_definition`` compiles each graph node that carries
a generated ``skill_spec`` into a ``{type: ai_generated, config.skill_spec: …}``
step. The dev executor runs that spec through ``Interpreter().run_skill_spec``.
The Temporal workflow body, however, fell through to the generic activity branch
and tried to dispatch an activity named after the bare node id (e.g. ``an_khoa``),
which is not registered → ``"Activity task failed"``. So **no AI-composed team
ran on the prod (Temporal) engine** — the root of the failed run the user hit.

Parity contract honoured here
------------------------------
The dev executor's ``ai_generated`` branch does **not** route through
``WorkerRuntime.invoke`` — it calls the ``Interpreter`` directly and persists a
``run_steps`` row (``step_started``/``step_finished``) plus a ``contributions``
row. ``WorkerRuntime.invoke`` is the path for the *registered-activity / capability*
workers (it adds idempotency, a policy gate keyed on ``risk_level``, input/output
schema validation and the adapter registry) — none of which the ``ai_generated``
interpreter path uses or wants. Routing ``ai_generated`` through ``invoke`` would
therefore *diverge* from the dev engine, not match it. So this shared function
reproduces the **Interpreter-direct** path exactly, and additionally writes the
``worker_invocations`` row (start + finish) so the run-page Worker Work diagram
(``GET /runs/{id}/skill-work``, which overlays live per-node status from
``worker_invocations`` keyed by ``task_id``/``skill_id``) lights the node up live.
That ``worker_invocations`` write is applied on **both** engines (it lives here),
so dev and prod stay equivalent in what they persist. The ``contributions`` row
and the ``run_steps`` ``step_started``/``step_finished`` lifecycle stay with each
engine's existing per-step mechanism (the dev executor and the Temporal activity
each write them identically) — see ``execute_skill_spec_step`` for the rationale.

Fail-closed by construction (inherited from the interpreter): a missing/invalid
spec, an unknown op kind, an unresolved input ref, or gated code-gen all raise —
never a silent green. On the Temporal side the raise becomes a real activity
failure, which the workflow body surfaces via ``_describe_failure``.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# TD-0154: the worker_invocations start/finish writes live in a bounded sibling module
# (this file is already over the 500-LOC code-health ceiling). Re-imported here so every
# caller + the Worker Work diagram keep the identical write contract; the start-write now
# records a dynamic-team node DECOUPLED from the registry FK (skill_id=NULL) instead of
# swallowing the FK rejection and dropping the invocation (observability loss).
from .worker_invocation_writes import (
    _record_invocation_finish,
    _record_invocation_start,
)
from .fetch_receipt_output import receipt_outputs
from .jsonsafe_outputs import jsonsafe_outputs  # re-exported for worker_activities + callers
from .report_artifact_output import (
    materialize_report_artifacts as _materialize_report_artifacts,
)

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class WorkerStepExecution:
    """Internal execution detail for revision-aware projection staging.

    ``op_outputs`` may contain live DataFrames and must stay inside the activity
    process; callers must never send this carrier through Temporal serialization.
    """

    outputs: dict[str, Any]
    operations: tuple[dict[str, Any], ...]
    op_outputs: dict[str, Any]


def _compute_invocation_id(run_id: str, task_id: str, attempt: int) -> str:
    """Deterministic invocation id — identical formula to the WorkerRuntime one
    (``sha256(run_id:task_id:attempt)[:32]``) so an ``ai_generated`` node's
    invocation key is consistent with the rest of the accountability chain."""
    raw = f"{run_id}:{task_id}:{attempt}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _resolve_display_name(skill_spec: dict, step_id: str) -> str:
    """Best display name for the invocation row: the spec's persona name if it
    declares one, else the skill id, else the step id. Never raises."""
    if isinstance(skill_spec, dict):
        for key in ("display_name", "name", "skill_id"):
            val = skill_spec.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return step_id


def _resolve_skill_id(skill_spec: dict, step_id: str) -> str:
    """The skill id recorded against the invocation/contribution. Prefer the
    spec's own ``skill_id`` (which the diagram matches by ``slug(node id)``);
    fall back to the step id so a spec without an id still binds to its node."""
    if isinstance(skill_spec, dict):
        aid = skill_spec.get("skill_id")
        if isinstance(aid, str) and aid.strip():
            return aid.strip()
    return step_id


def records_to_frame(records: Any) -> Any:
    """Build a pandas ``DataFrame`` from JSON records the SAME way on every path.

    A persisted workflow definition is JSON, so an embedded ``fetch`` snapshot is
    stored as ``list[dict]`` records (not a ``DataFrame``). Both the live run
    (:func:`_rehydrate_fetch_data` below) and the golden test (which injects the
    snapshot through the harness) call THIS function, so the frame the ``fetch`` op
    sees is byte-identical regardless of engine — there is exactly one records →
    frame construction. Pure; an empty/None block yields an empty frame.

    A 0-row frame that crossed the activity boundary as a column-preserving
    ``frame-envelope`` (perf.table_transport — its bare ``[]`` records would have
    dropped the schema) is rebuilt HERE WITH its columns, so this consumer seam and
    the interpreter's ``_records_to_frame`` converge on a frame WITH columns.
    """
    from services.runtime.perf import table_transport

    if table_transport.is_frame_envelope(records):
        return table_transport.frame_from_envelope(records)

    import pandas as pd

    return pd.DataFrame.from_records(records or [])


def _rehydrate_fetch_data(fetch: dict[str, Any] | None) -> dict[str, Any]:
    """Materialize JSON-stored ``fetch`` snapshots into the in-memory shape the
    interpreter's ``fetch`` op expects (``ctx.extra["fetch_data"][op_id]`` = a
    ``DataFrame`` — see ``operations/fetch.py``).

    A live workflow definition is persisted as JSON, so a one-click seeded team
    cannot embed a ``DataFrame``; it embeds ``config.fetch["fetch_data_records"]``
    (``{op_id: list[dict]}``). This rehydrates each records list into a frame (via
    the shared :func:`records_to_frame`) and merges it into ``fetch_data`` — so the
    seeded live run and the in-process golden (which injects real frames directly)
    converge on the SAME object at the op. Both engines call this through the one
    shared ``execute_skill_spec_step``, and it runs inside the activity/executor —
    NOT the deterministic workflow body — so there is no replay concern.

    Additive, never clobbering: an already-present ``DataFrame`` under an op_id (the
    in-process/trial path) wins over a records-derived one. Pure; never raises on a
    missing/empty block.
    """
    if not fetch:
        return {}
    records_block = fetch.get("fetch_data_records")
    if not isinstance(records_block, dict) or not records_block:
        # Nothing to rehydrate — but still drop the (empty/malformed) records key so
        # it never leaks into ctx.extra, consistent with the happy path below.
        return {k: v for k, v in fetch.items() if k != "fetch_data_records"}
    rehydrated: dict[str, Any] = dict(fetch.get("fetch_data") or {})
    for op_id, records in records_block.items():
        if op_id in rehydrated:
            continue  # a live-injected frame already won this op
        rehydrated[op_id] = records_to_frame(records)
    out = {k: v for k, v in fetch.items() if k != "fetch_data_records"}
    out["fetch_data"] = rehydrated
    return out


#: ``ctx.extra`` key of the step's external sources (spec cowork-untrusted-page-content
#: R-8): read by ``llm_generate`` / ``agentic_enrich``; never an input, never sent to a device.
UNTRUSTED_SOURCES_KEY = "_untrusted_sources"


def _untrusted_sources_of(store: Any, run_id: str, step_id: str,
                          tenant_id: str | None) -> tuple[str, ...]:
    """The external sources this step's values may come from, from the run's OWN pinned
    definition (``untrusted_step_lineage``, flat refs included). No ``run_id`` / no DB
    store ⇒ ``()`` (a trial: no flag). A definition without steps, a step it does not
    hold while it has sources, or a lookup error ⇒ ``("unknown",)`` (fail-closed: wrap)."""
    if store is None or not run_id or not hasattr(store, "_conn"):
        return ()
    from ..tools.mcp_external_call import UNKNOWN_SOURCE, run_definition, zones_by_cursor
    from ..tools.mcp_provenance import (
        base_untrusted_id, untrusted_sources, untrusted_step_lineage,
    )
    try:
        with store._conn() as conn:
            definition, _classes = run_definition(conn, run_id)
            if not definition.get("steps"):
                logger.warning("untrusted flag: run %s has no definition steps", run_id)
                return (UNKNOWN_SOURCE,)
            with conn.cursor() as cur:
                zone_of = zones_by_cursor(cur, tenant_id, probe=True)
        ids = {str(s.get("id")) for s in definition["steps"] if isinstance(s, dict)}
        base = base_untrusted_id(definition, step_id)
        if base not in ids and ":" in base:  # a correction re-run: ``<resolution>:<step>``
            base = base_untrusted_id(definition, base.rsplit(":", 1)[1])
        if base not in ids:
            return (UNKNOWN_SOURCE,) if untrusted_sources(definition, zone_of) else ()
        lineage = untrusted_step_lineage(definition, base, zone_of)
        # A skill child of a ``map`` whose body reads a page: its input row IS the map's
        # output, but ``untrusted_step_lineage`` drops the step itself (lint/egress rely
        # on that), so add the map back here (F-1).
        raw = str(step_id).split("[", 1)[0]
        if ":" in raw and raw not in ids:
            raw = raw.rsplit(":", 1)[1]
        if base != raw and base in untrusted_sources(definition, zone_of):
            return tuple(sorted({*lineage, base}))
        return lineage
    except Exception as exc:  # noqa: BLE001 - an unknown lineage wraps, never fails open
        logger.warning("untrusted flag: lineage lookup failed for run %s step %s: %s",
                       run_id, step_id, exc)
        return (UNKNOWN_SOURCE,)


async def execute_skill_spec_step_detailed(
    skill_spec: dict,
    inputs: dict[str, Any],
    *,
    run_id: str,
    step_id: str,
    store: Any,
    attempt: int = 1,
    workspace: str | Path | None = None,
    tenant_id: str | None = None,
    fetch: dict[str, Any] | None = None,
    persist: bool = True,
) -> WorkerStepExecution:
    """Run an ``ai_generated`` step's ``skill_spec`` through the interpreter and
    persist its side-effects — the ONE path shared by the dev Executor and the
    Temporal ``run_skill_spec`` activity.

    Parameters
    ----------
    skill_spec : the validated spec dict (from ``step.config.skill_spec``).
    inputs     : already-resolved step inputs (refs resolved against run vars).
    run_id, step_id : run + node identifiers (the node id IS the step/task id).
    store      : the :class:`~services.runtime.store.Store` for persistence.
    attempt    : invocation attempt (for the deterministic invocation id).
    workspace  : run workspace path (DataFrames stay in-memory; reports land here).
    tenant_id  : the run's tenant — stamped onto the invocation row.
    fetch      : optional ``config.fetch`` extras forwarded to the interpreter.
    persist    : when ``False`` (pure-interpreter unit tests / trial), skip the
                 ``worker_invocations`` writes — the dev executor and the Temporal
                 activity always pass ``True``.

    The ``contributions`` row is intentionally NOT written here: each engine keeps
    its own contribution write (the dev executor's generic ``_insert_contribution``
    runs for every step; the Temporal activity replicates that exact logic), so
    moving it here would double-write on the dev path.

    Returns the spec's primary outputs dict (plus ``_warnings`` if any). Raises
    on a missing spec / interpreter failure (fail-closed — never silent green).
    """
    from .interpreter import Interpreter

    if not skill_spec:
        raise ValueError(f"ai_generated step {step_id!r} missing config.skill_spec")

    # BUG-v2 run-path twin (senior-review [P1]): an ALREADY-STORED garbage spec keeps a
    # browser-recording fetch op whose ``input_ref`` names a user-upload input the
    # corrected run form no longer collects — the interpreter resolves ``input_ref``
    # BEFORE dispatch, so the dangling ref would crash the run even though the
    # recording download (``fetch_data[op_id]``) is the op's real data source. Strip
    # ONLY that dangling ref; every other spec passes through unchanged (same object).
    # Function-level import: ``ai`` already imports from ``specs`` (ids), so a module-
    # level back-import would risk a cycle (same pattern as kinds.py/recording_fetch.py).
    from ..ai.spec_inputs import strip_dangling_recording_input_refs
    skill_spec = strip_dangling_recording_input_refs(skill_spec, inputs)

    # Upload→DataFrame bridge (run-side twin of the browser-download bridge): a
    # ``source:"upload"`` input arrives as a MinIO object key / path (a str), which
    # would otherwise flow untouched into the ingest ``merge`` op and raise "merge
    # cannot interpret input of type str" (and the bytes are unreachable from the
    # worker pod). Read each uploaded file into the DataFrame(s) the ops expect
    # BEFORE the interpreter runs — mirroring _rehydrate_fetch_data. No-op unless the
    # spec declares an upload input; fail-loud if a declared upload can't be read.
    from .upload_data import materialize_upload_inputs
    inputs = materialize_upload_inputs(
        skill_spec, inputs, store=store, run_id=run_id, step_id=step_id, tenant_id=tenant_id)

    invocation_id = _compute_invocation_id(run_id, step_id, attempt)
    skill_id = _resolve_skill_id(skill_spec, step_id)

    do_persist = persist and store is not None
    if do_persist:
        # Biên node ↔ hàng sổ: giá trị là id NODE (``skill_id``) nhưng cột/tham số
        # là FK hàng sổ (``worker_invocations.worker_id``, bind khi node id trùng
        # một worker đã đăng ký, else NULL — TD-0154). Giữ nguyên hành vi v2.
        _record_invocation_start(
            store, invocation_id=invocation_id, worker_id=skill_id, run_id=run_id,
            step_id=step_id, attempt=attempt,
            display_name=_resolve_display_name(skill_spec, step_id), tenant_id=tenant_id,
        )

    ws = Path(workspace) if workspace is not None else None
    # Rehydrate any JSON-embedded fetch snapshots (seeded one-click teams) into the
    # DataFrame shape the fetch op needs — one shared step for both engines.
    # R-10 (Lane G1): thread ``step_id`` into ctx.extra so the report op scopes its
    # output object key by the STEP (the documented "open seam" in operations/report.py).
    # Without it the op falls back to the per-op ``_current_op_id``, which is NOT unique
    # across steps — two PARALLEL sibling workers whose synthesized report ops share the
    # same op id (e.g. ``op_0_report``) would scope to the SAME key and still race/clobber
    # under the frontier. ``step_id`` is the node id (run+step gives a globally-unique
    # prefix), so this makes the materialized key collision-free per parallel sibling.
    extra: dict[str, Any] = {
        "run_id": run_id,
        "step_id": step_id,
        # TD-0390: the node's worker identity (same value the worker_invocations write
        # receives above) — read by ops that attribute their own audit rows (extract).
        "worker_id": skill_id,
        **_rehydrate_fetch_data(fetch),
        # spec excel-multi-sheet-selection R-14: a report deliverable that fills a sheet of an
        # input workbook reads it from the run-level inputs (threaded as ``_inputs``) + store.
        "store": store,
        "tenant_id": tenant_id,  # TD-0198: a run-form template key is read only in this tenant
        "run_inputs": inputs.get("_inputs") if isinstance(inputs.get("_inputs"), dict) else inputs,
    }
    # R-8 (N-1): computed whenever the run is known, ALSO on a correction re-run
    # (persist=False, resolution_backend) — that path calls the real LLM too.
    sources = _untrusted_sources_of(store, run_id, step_id, tenant_id)
    if sources:
        extra[UNTRUSTED_SOURCES_KEY] = sources
    # GOV2: every LLM call of this step sees the run's declared data classes
    # (personal data ⇒ self-hosted tier only, ``ai.llm_data_class_guard``).
    from ..ai.llm_data_class_guard import run_scope
    try:
        with run_scope(store, run_id, tenant_id):  # also a correction re-run (persist=False)
            result = await Interpreter().run_skill_spec(
                skill_spec, inputs, workspace=ws, extra=extra,
            )
    except Exception as exc:
        if do_persist:
            _record_invocation_finish(
                store, invocation_id=invocation_id, status="failed", error=str(exc))
        raise

    outputs = {**result.outputs, **receipt_outputs(fetch, inputs)}
    if do_persist:
        # Portal-v2 ER-3 + ER-2 hooks (restored after the dieppnn-prioritized merge dropped
        # them): persist unverified questions + the reconciliation read-model projection while
        # ``result.op_outputs`` still holds the live per-op frames — BEFORE the caller's
        # jsonsafe_outputs() flattens them. Both are portal-v2 features (own migrations/specs);
        # dieppnn's branch had neither, so this is additive, not a conflict.
        from services.runtime.unverified_question_hook import persist_unverified_questions
        persist_unverified_questions(
            store=store, run_id=run_id, step_id=step_id, outputs=outputs,
            operations=list(skill_spec.get("operations") or []),
            op_outputs=result.op_outputs,
        )
        from services.runtime.reconciliation.hook import persist_step_reconciliation
        persist_step_reconciliation(
            store=store, run_id=run_id, execution_step_id=step_id,
            operations=list(skill_spec.get("operations") or []),
            op_outputs=result.op_outputs,
        )
    if result.warnings:
        outputs["_warnings"] = result.warnings
    # Per-op execution trace rides out under a private key (like _warnings); the
    # step_finished caller extracts it into run_steps.log_json for the Log tab.
    if result.trace:
        outputs["_trace"] = result.trace

    if do_persist:
        # Materialize any report output into a downloadable run artifact while the
        # ReportArtifact (with its live DataFrame) is still in `outputs` — BEFORE the
        # caller's jsonsafe_outputs() flattens the frame to records.
        materialize_warnings: list[str] = []
        if run_id:
            _materialize_report_artifacts(
                outputs, run_id=run_id, step_id=step_id, store=store,
                warnings_out=materialize_warnings, tenant_id=tenant_id,
            )
        if materialize_warnings:
            outputs.setdefault("_warnings", []).extend(materialize_warnings)
        _record_invocation_finish(
            store, invocation_id=invocation_id, status="succeeded", outputs=outputs)
    return WorkerStepExecution(
        outputs=outputs,
        operations=tuple(skill_spec.get("operations") or ()),
        op_outputs=dict(result.op_outputs),
    )


async def execute_skill_spec_step(*args, **kwargs) -> dict[str, Any]:
    """Backward-compatible public output contract for all existing engines."""
    detailed = await execute_skill_spec_step_detailed(*args, **kwargs)
    return detailed.outputs


__all__ = [
    "execute_skill_spec_step",
    "execute_skill_spec_step_detailed",
    "WorkerStepExecution",
    "jsonsafe_outputs",
    "_compute_invocation_id",
    "records_to_frame",
    "_rehydrate_fetch_data",
]
