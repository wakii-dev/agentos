"""Chained per-op execution engine for the intake sample dry-run (R-06).

Split out of ``_intake_dry_run.py`` to hold both files under the 500-LOC file
guardrail: this is the EXECUTION lane (run the op-chain agent-by-agent in topo
order, capture every op's intermediate frame), while ``_intake_dry_run.py`` is the
data-prep + orchestration lane (read samples, shape the definition, reconcile the
verdict). ``run_dry_run`` imports ``run_chained_preview`` from here lazily, so there
is no import cycle (this module imports only the prep helpers + constants, which are
defined before the orchestrator that calls back here).

HONEST contract (R-06): an op that errors records its PRECISE message and the chain
CONTINUES to the next agent (a downstream agent that needed the missing output then
fail-closes on its unresolved ref — also honest). A fetch op with no sample/recording
fail-closes to ``simulated`` (logic ⟂ fetch); an uploaded sample named after the
producer output stands in for that fetched table. BOUNDED by ``DRY_RUN_WALL_CLOCK_S``
(OQ-3 — protect the API pod).
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any

# Module reference (NOT a from-import of the constants): the bounds are read at CALL
# time via ``_prep.DRY_RUN_*`` so a config/monkeypatch override on the prep module is
# effective here too — a from-import would freeze the values at first import (the
# wall-clock test then becomes import-order dependent and the bound un-tunable).
from . import _intake_dry_run as _prep
from ._intake_dry_run import (
    definition_to_proposal_and_graph,
    norm_name as _norm_name,
)

logger = logging.getLogger("agentops.api.routes_intake")


def run_chained_preview(
    definition: dict[str, Any], fixtures: dict[str, dict],
    frames: dict[str, "Any"] | None = None,
    wall_clock_s: float | None = None,
    template_files: dict[str, bytes] | None = None,
    row_cap: int | None = None,
    standin_outputs: dict[str, Any] | None = None,
    *, resolution_hints: bool = False,
) -> dict[str, Any]:
    """Run the op-chain agent-by-agent in topo order, threading each agent's real
    outputs into downstream agents' inputs, and capture every op's intermediate
    DataFrame — the per-op preview R-06 needs.

    Returns ``{per_op: [{op_id, agent_id, kind, status, rows, columns, sample_rows,
    error?}], final: {rows, columns, sample_rows} | None, final_frame: DataFrame | None,
    truncated: bool, note?}``. ``final_frame`` is the RAW terminal DataFrame (an internal
    handle the golden-diff R-10 consumes — the caller strips it before returning to the FE).
    HONEST: an op that errors records its PRECISE message (e.g. the merge op's
    "join_key … missing in an input") — never a silent pass; the chain CONTINUES to
    the next agent so a parallel branch is still previewed (a downstream agent that
    depended on the errored output then fail-closes on its unresolved ref, also
    honest). A fetch op with no sample/recording fail-closes to ``simulated`` (logic ⟂
    fetch); the user can stand in for the fetched table by UPLOADING a sample named
    after the producer output (``frames`` seeds the blackboard under produced names).

    BOUNDED by ``DRY_RUN_WALL_CLOCK_S``: a pass that exceeds the deadline returns the
    ops completed so far + ``truncated=True`` + a note (protect the API pod, OQ-3).
    """
    import asyncio

    proposal, graph = definition_to_proposal_and_graph(definition)
    order = _topo_order(graph)
    agent_map = {a["id"]: a for a in proposal["agents"]}

    # The blackboard: produced output name → real value, threaded across agents.
    blackboard: dict[str, Any] = {}
    # Seed the blackboard with the uploaded sample frames under their run-input names
    # (so a downstream agent whose input is a run-input still resolves).
    for fx in fixtures.values():
        for name, frame in (fx.get("inputs") or {}).items():
            blackboard.setdefault(name, frame)
    # Logic ⟂ fetch: an uploaded sample whose stem matches a PRODUCED output name (a
    # fetched/upstream table) stands in for that source, so the downstream transform
    # logic runs on the sample even with no fetch taught. P0-D additionally auto-binds a
    # LONE sample to a LONE fetch-producer output (a natural filename never matches the
    # machine producer name). The bound mappings are surfaced so the bind is not silent.
    if standin_outputs is None:
        auto_bound = _seed_source_standins(definition, frames or {}, blackboard)
    else:
        # Persisted samples are already bound by source identity. The legacy
        # filename heuristic must never get a second chance to reassign them.
        blackboard.update(standin_outputs)
        auto_bound = [
            {"sample": next((name for name, frame in (frames or {}).items()
                             if frame is value), output), "output": output}
            for output, value in standin_outputs.items()
        ]

    per_op: list[dict[str, Any]] = []
    final_frame: Any = None
    truncated = False
    note: str | None = None
    if _seed_retention_preview(definition, blackboard):
        note = "Bản chạy thử dùng tệp mẫu đi xuyên qua bước lưu/đọc mà không ghi vào kho dữ liệu thật."
    # Deadline seam (TD-0038): ``wall_clock_s`` is injectable so a test controls the budget
    # deterministically (default None → the module constant, read at CALL time via ``_prep``
    # so a config/monkeypatch override still applies). The guard below uses ``>=`` (NOT ``>``)
    # so a 0.0 (or already-elapsed) budget truncates BEFORE the first agent DETERMINISTICALLY:
    # ``time.monotonic()`` is non-decreasing, so ``now >= deadline`` is guaranteed True even
    # when the clock has coarse granularity and two back-to-back reads return the same value
    # (the Windows case that made ``>`` non-deterministic). A normal 20s budget is unaffected
    # (the deadline sits far in the future, so ``>=`` and ``>`` behave identically there).
    budget = _prep.DRY_RUN_WALL_CLOCK_S if wall_clock_s is None else wall_clock_s
    deadline = time.monotonic() + budget

    for agent_id in order:
        agent = agent_map.get(agent_id)
        if not agent:
            continue
        if time.monotonic() >= deadline:
            truncated = True
            note = "Chạy thử vượt thời gian cho phép — chỉ hiển thị các bước đã chạy."
            break
        spec = agent["agent_spec"]
        agent_inputs = _resolve_agent_inputs(spec, blackboard, fixtures.get(agent_id))
        result = asyncio.run(_run_one_agent_ops(
            spec, agent_id, agent_inputs, template_files, resolution_hints=resolution_hints,
        ))
        per_op.extend(result["per_op"])
        if result.get("note"):
            note = result["note"]
        if result["status"] != "ok":
            # An error/simulated agent produced no output to thread — CONTINUE so the
            # next (possibly independent) agent is still previewed. A downstream agent
            # that needed this output fail-closes on its unresolved ref (honest).
            continue
        # Thread this agent's real outputs (and op outputs) into the blackboard so the
        # NEXT agent's inputs resolve from the actual upstream frame. Frames are
        # row-capped BEFORE threading (OQ-3): an op that EXPANDED rows (a many-to-many
        # join on duplicate keys) must not cascade an exploded frame into every
        # downstream op — the dry-run is a logic check on a bounded slice.
        for name, value in (result.get("outputs") or {}).items():
            blackboard[name] = _cap_rows(value, row_cap)
        # Re-check AFTER threading this agent's outputs into the blackboard: the
        # producer output the write→read stand-in needs only becomes available here
        # (the first check, before any agent ran, is a no-op for the real case).
        if _seed_retention_preview(definition, blackboard):
            note = "Bản chạy thử dùng tệp mẫu đi xuyên qua bước lưu/đọc mà không ghi vào kho dữ liệu thật."
        # Track the terminal frame for the final preview (last produced DataFrame).
        last_frame = result.get("last_frame")
        if last_frame is not None:
            final_frame = last_frame

    final = _frame_preview(final_frame) if final_frame is not None else None
    # ``final_frame`` is an INTERNAL handle for the golden-diff (R-10); the orchestrator
    # (run_dry_run) consumes then STRIPS it before the payload reaches the FE/store
    # (a raw DataFrame is not JSON-safe — only the ``final`` preview goes over the wire).
    # Alongside it we surface the terminal frame's live Excel formulas (+ value-only
    # warnings) rendered read-only from the interpreter's ColumnLineage — computed HERE
    # because the raw frame (with its ``attrs`` lineage) only lives in this lane; they land
    # under ``preview`` next to ``golden`` (added later by run_dry_run on the same dict).
    out: dict[str, Any] = {
        "per_op": per_op, "final": final, "final_frame": final_frame,
        "truncated": truncated,
        **_render_output_formula_fields(final_frame),
    }
    if auto_bound:
        # Surface which upload stood in for which fetch/produced table (P0-D — not silent).
        out["bound_sources"] = auto_bound
    if note:
        out["note"] = note
    return out


def _seed_retention_preview(
    definition: dict[str, Any], blackboard: dict[str, Any],
) -> bool:
    """Pass the fetched sample across write→read in dry-run without calling storage."""
    steps = {str(step.get("id")): step for step in definition.get("steps") or []}
    seeded = False
    for source in steps.values():
        if source.get("activity") != "dataset_read":
            continue
        source_deps = source.get("depends_on") or []
        sink = steps.get(str(source_deps[0])) if len(source_deps) == 1 else None
        if not sink or sink.get("activity") != "dataset_store":
            continue
        sink_deps = sink.get("depends_on") or []
        producer = steps.get(str(sink_deps[0])) if len(sink_deps) == 1 else None
        spec = (producer or {}).get("config", {}).get("agent_spec", {})
        outputs = spec.get("outputs") or []
        output_name = outputs[0].get("name") if len(outputs) == 1 else None
        if output_name in blackboard and blackboard.get("frame") is not blackboard[output_name]:
            blackboard["frame"] = blackboard[output_name]
            seeded = True
    return seeded


def _seed_source_standins(
    definition: dict[str, Any], frames: dict[str, "Any"], blackboard: dict[str, Any]
) -> list[dict[str, str]]:
    """Seed the blackboard with uploaded sample frames that STAND IN for a produced source
    (logic ⟂ fetch), returning the bound ``[{sample, output}, …]`` so the dry-run can
    SURFACE which upload stood in for which fetch table (never a silent bind).

    Two binds, in priority order:

      1. NAME-MATCH: an upload whose stem matches a producer output name (``bi_data.csv``
         ↔ the fetch agent's ``bi_data`` output). The historical path.

      2. P0-D AUTO-BIND: a fetch/portal source's producer output (an output of an agent
         whose ops include a ``fetch`` — it has NO run-input upload) almost NEVER shares a
         natural filename with the invisible machine producer name (e.g.
         ``he_thong_bi_fptshop_data``), so name-match #1 cannot fire and every downstream
         op errors ``unresolved input_ref``. When there is EXACTLY ONE such unbound
         fetch-producer output AND EXACTLY ONE uploaded sample, bind that lone sample as the
         stand-in (mirrors the single-file run-input convenience in ``build_sample_fixtures.
         _match_frame``). Conservative: only the 1-fetch-source × 1-sample case auto-binds;
         ≥2 of either needs the explicit name-match so a sample is never bound to the WRONG
         fetch table.

    Only seeds NAMES not already on the blackboard (a run-input upload wins) and never
    clobbers a real output."""
    produced: set[str] = set()
    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("agent_spec") or {}
        for out in spec.get("outputs") or []:
            if out.get("name"):
                produced.add(out["name"])
    bound: list[dict[str, str]] = []
    if not produced:
        return bound

    # 1. Name-match stand-in (historical).
    for stem, frame in frames.items():
        norm_stem = _norm_name(stem)
        for name in produced:
            if name in blackboard:
                continue
            if _norm_name(name) == norm_stem:
                blackboard[name] = frame
                bound.append({"sample": stem, "output": name})

    # 2. P0-D auto-bind: 1 unbound fetch-producer output × 1 uploaded sample → bind it.
    fetch_outputs = [
        name for name in _fetch_producer_outputs(definition) if name not in blackboard
    ]
    if len(fetch_outputs) == 1 and len(frames) == 1:
        output = fetch_outputs[0]
        stem, frame = next(iter(frames.items()))
        blackboard[output] = frame
        bound.append({"sample": stem, "output": output})
    return bound


def _fetch_producer_outputs(definition: dict[str, Any]) -> list[str]:
    """The output names produced by FETCH/portal agents (an agent whose ops include a
    ``fetch`` kind — it has no run-input upload, so its table is 'simulated' in a dry-run
    unless a sample stands in). Order-stable, deduped. These are the outputs P0-D may
    auto-bind a lone uploaded sample to."""
    out: list[str] = []
    seen: set[str] = set()
    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("agent_spec") or {}
        ops = spec.get("operations") or []
        if not any(isinstance(op, dict) and op.get("kind") == "fetch" for op in ops):
            continue
        for o in spec.get("outputs") or []:
            name = o.get("name")
            if name and name not in seen:
                seen.add(name)
                out.append(name)
    return out


def _resolve_agent_inputs(
    spec: dict[str, Any], blackboard: dict[str, Any], fixture: dict | None
) -> dict[str, Any]:
    """Resolve ONE agent's declared inputs from the threaded blackboard (real upstream
    outputs) + its uploaded sample fixture. A fixture frame wins (the user's sample);
    else the blackboard value (an upstream agent's real output). A missing input is
    left absent — the interpreter fail-closes on the unresolved ref (honest)."""
    resolved: dict[str, Any] = {}
    supplied = (fixture or {}).get("inputs") or {}
    for inp in spec.get("inputs") or []:
        name = inp.get("name")
        if not name:
            continue
        if name in supplied:
            resolved[name] = supplied[name]
        elif name in blackboard:
            resolved[name] = blackboard[name]
    return resolved


async def _run_one_agent_ops(
    spec: dict[str, Any], agent_id: str, inputs: dict[str, Any],
    template_files: dict[str, bytes] | None = None,
    *, resolution_hints: bool = False,
) -> dict[str, Any]:
    """Run ONE agent's op-chain through the REAL interpreter and capture every op's
    intermediate frame. Returns ``{status, per_op:[…], outputs, last_frame, note?}``.

    status is ``ok`` (ran), ``error`` (an op raised — the offending op carries its
    PRECISE message), or ``simulated`` (a fetch/llm op had no data). The interpreter is
    run as a TRIAL (``extra.trial=True``) so cost/non-deterministic ops fail-closed to a
    mock rather than hitting a real provider (parity with ``contract_trial_runner``)."""
    from services.runtime.operations import FetchNotAvailable, OperationError
    from services.runtime.specs.interpreter import (
        CodeGenNotApproved, Interpreter, InterpreterError,
    )

    interp = Interpreter()
    try:
        # spec excel-multi-sheet-selection R-9: a template report fills the uploaded sample.
        run = await interp.run_agent_spec(
            spec, inputs, extra={"trial": True, "template_files": dict(template_files or {})},
        )
    except FetchNotAvailable as exc:
        # A fetch op with no recording/session/sample → simulated for THIS agent. The
        # op-chain after the fetch cannot run on the sample (no fetched frame), but
        # this is HONEST (logic ⟂ fetch), not an error.
        return {
            "status": "simulated",
            "per_op": [_op_row(spec, agent_id, op_id=_first_fetch_op_id(spec),
                               kind="fetch", status="simulated",
                               detail=f"Mô phỏng (chưa có dữ liệu fetch): {exc}")],
            "outputs": {},
            "last_frame": None,
        }
    except (OperationError, InterpreterError, CodeGenNotApproved) as exc:
        # A hard op error — surface the PRECISE message on the offending op (the
        # interpreter wraps it as "operation <id> (<kind>) crashed: …" for an op bug,
        # or the OperationError carries the op kind).
        op_id, kind = _error_op(spec, exc)
        from services.runtime.specs.trial import _error_meta  # shared display-only envelope
        meta = _error_meta(exc, include_resolution_hints=resolution_hints)
        missing = [str(item.get("name")) for item in spec.get("inputs") or []
                   if isinstance(item, dict) and item.get("name") not in inputs]
        if resolution_hints and isinstance(exc, InterpreterError) and missing:
            meta.update({"error_code": "UNRESOLVED_INPUT", "input_ref": missing[0]})
        return {
            "status": "error",
            "per_op": [_op_row(spec, agent_id, op_id=op_id, kind=kind,
                               status="error", detail=str(exc),
                               error_meta=meta)],
            "outputs": {},
            "last_frame": None,
        }

    # Success: surface a preview row per op (op_outputs is op_id → value, in order).
    per_op: list[dict[str, Any]] = []
    last_frame: Any = None
    op_meta = {op["id"]: op.get("kind") for op in spec.get("operations") or []}
    for op_id, value in run.op_outputs.items():
        frame = _as_frame(value)
        if frame is not None:
            last_frame = frame
        per_op.append(_op_row(spec, agent_id, op_id=op_id, kind=op_meta.get(op_id, ""),
                              status="ok", frame=frame, value=value))
    return {
        "status": "ok",
        "per_op": per_op,
        "outputs": run.outputs,
        "last_frame": last_frame,
    }


def _op_row(
    spec: dict, agent_id: str, *, op_id: str | None, kind: str, status: str,
    detail: str | None = None, frame: "Any | None" = None, value: Any = None,
    error_meta: "dict | None" = None,
) -> dict[str, Any]:
    """One per-op preview row: identity + status + (for a frame) rows/cols/sample.

    Carries the ADDITIVE R-5 org facet (Tổ = ``archetype``, Phòng = ``category``) drawn
    from this step's ``agent_spec`` so the preview shows persona · Tổ · Phòng per op."""
    row: dict[str, Any] = {
        "agent_id": agent_id,
        "agent_name": spec.get("name") or spec.get("agent_id") or agent_id,
        "op_id": op_id,
        "kind": kind,
        "status": status,
        **_prep.archetype_and_category(spec),
    }
    if detail:
        row["error" if status == "error" else "detail"] = detail
    if error_meta:  # display-only friendly-error envelope (FE renders friendly text + CTA)
        row["error_meta"] = error_meta
    if frame is not None:
        preview = _frame_preview(frame)
        row.update({"rows": preview["rows"], "columns": preview["columns"],
                    "sample_rows": preview["sample_rows"]})
    elif value is not None and status == "ok":
        # A non-frame op output (a dict/str report) — surface a light shape note.
        row["detail"] = _describe_value(value)
    return row


def _cap_rows(value: Any, row_cap: int | None = None) -> Any:
    """Truncate a bare-DataFrame value to ``row_cap`` rows (default ``DRY_RUN_ROW_CAP``)
    before it is threaded downstream (OQ-3 cascade guard). Only a PLAIN DataFrame is
    capped — a wrapper value (``.frame``) passes through unchanged so its type survives.

    ``row_cap`` is the SAME cap the read layer used, so a RECONCILIATION threads its full
    (still 200k-bounded) inputs instead of a 5k slice. That matters for correctness, not
    just size: on a 5k slice of each side almost every row has no counterpart, so the
    chain reports thousands of one-side-only "discrepancies" that are pure truncation
    artefacts — and it is this dry-run verdict that satisfies the publish gate. The guard
    itself is unchanged in kind (a many-to-many join still cannot cascade unbounded)."""
    import pandas as pd

    cap = _prep.DRY_RUN_ROW_CAP if row_cap is None else row_cap
    if isinstance(value, pd.DataFrame) and len(value) > cap:
        return value.head(cap)
    return value


def _frame_preview(frame: "Any") -> dict[str, Any]:
    """Row count + columns + a JSON-safe sample (≤ ``DRY_RUN_PREVIEW_ROWS`` rows).
    Reuses ``preview._clean_record`` so NaN/NaT/numpy scalars are coerced JSON-safe
    (a NaN float breaks json on the store/Postgres — the recurring gotcha)."""
    from services.runtime.preview import _clean_record

    sample = frame.head(_prep.DRY_RUN_PREVIEW_ROWS)
    return {
        "rows": int(len(frame)),
        "columns": [str(c) for c in frame.columns],
        "sample_rows": [_clean_record(r) for r in sample.to_dict(orient="records")],
    }


def _render_output_formula_fields(frame: "Any | None") -> dict[str, Any]:
    """The read-only Excel-formula preview for the terminal frame: reuse the interpreter's
    ColumnLineage carried on ``frame.attrs`` (never re-derived) + the writer's parity gate
    to render each live formula column to ``=...`` (value-only columns → null, never
    fabricated). Empty maps when there is no terminal frame (all-simulated / no-op chain)."""
    if frame is None:
        return {"column_formulas_out": {}, "formula_warnings": []}
    from services.runtime.perf.formula_preview import render_output_formulas
    from services.runtime.specs.formula_lineage import lineage_from_value

    return render_output_formulas(frame, lineage_from_value(frame))


def _as_frame(value: Any) -> "Any | None":
    """Return ``value`` as a DataFrame when it is one (or wraps one via ``.frame``),
    else ``None`` (a non-tabular op output — a dict/string report)."""
    import pandas as pd

    if isinstance(value, pd.DataFrame):
        return value
    inner = getattr(value, "frame", None)
    return inner if isinstance(inner, pd.DataFrame) else None


def _describe_value(value: Any) -> str:
    """A short shape note for a non-frame op output (report dict / string)."""
    if isinstance(value, dict):
        return f"{len(value)} khoá"
    if isinstance(value, (list, tuple)):
        return f"{len(value)} mục"
    if isinstance(value, str):
        return f"{len(value)} ký tự"
    return type(value).__name__


def _first_fetch_op_id(spec: dict) -> str | None:
    for op in spec.get("operations") or []:
        if op.get("kind") == "fetch":
            return op.get("id")
    return None


def _error_op(spec: dict, exc: Exception) -> tuple[str | None, str]:
    """Best-effort: identify WHICH op an error belongs to. An ``OperationError`` carries
    its ``kind``; an ``InterpreterError`` message embeds ``operation <id> (<kind>)``."""
    kind = getattr(exc, "kind", "") or ""
    msg = str(exc)
    # InterpreterError wraps an op-bug as: operation 'op_x' (merge) crashed: …
    m = re.search(r"operation '([^']+)' \(([^)]+)\)", msg)
    if m:
        return m.group(1), m.group(2)
    # Else match the OperationError's kind back to its op id in the spec.
    if kind:
        for op in spec.get("operations") or []:
            if op.get("kind") == kind:
                return op.get("id"), kind
    return None, kind


def _topo_order(graph: dict) -> list[str]:
    """Kahn topo order over the proposal graph (reuses the trial runner's order so the
    chained preview executes agents in the SAME sequence the runner verdicts them)."""
    from services.runtime.ai.trial_runner import _topological_order

    return _topological_order(graph)
