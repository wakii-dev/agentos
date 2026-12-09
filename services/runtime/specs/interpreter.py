"""Worker-spec interpreter (skill-fidelity spec, R-03).

Runs an ``skill_spec``'s ordered operations end-to-end on concrete input tables,
resolving each operation's ``input_ref`` and dispatching to the operation
registry by ``kind``. The SAME interpreter is used by the live executor and by
the pre-activation trial runner — there is exactly one execution path.

Fail-closed by construction:

- the spec is validated first (``validate_skill_spec``); an invalid spec raises;
- an unknown operation ``kind`` raises (``UnknownOperationKind``) — it never
  falls back to the legacy ``activities/tax.py`` domain code;
- an unresolved ``input_ref`` raises;
- a ``fetch`` with no concrete data raises ``FetchNotAvailable`` (the trial
  surfaces "Mô phỏng", never a silent green).

Code-gen escape hatch (``code_gen.escape_hatch=true``) is **execution-gated**:
the interpreter refuses to run generated Python until a hardened sandbox is wired
and approved (see ``run_skill_spec``).
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from services.runtime.operations import (
    FetchNotAvailable,
    OpContext,
    OperationError,
    ReportArtifact,
    get as get_operation,
)
from .expr_engine import ExprEngine
from .sandbox import SandboxRejected, SandboxRunner, get_sandbox
from .validator import validate_skill_spec
from .content_input_bindings import bind_declared_upload_inputs, require_accepted_content
from .empty_passthrough import (
    EMPTY_INPUT_NOTE, EMPTY_INPUT_WARNING, empty_output, op_trace_summary as _op_trace_summary,
    plan_empty_passthrough,
)

def _ground_operations(operations: list, namespace: dict[str, Any]) -> list:
    """Resolve op COLUMN refs against the REAL input columns before the ops execute.

    A portal/recording team's op-chain column names are produced by the LLM intake at BUILD
    time, when there is NO uploaded sample to bind against — so an op can reference an
    abbreviated/letter name (``Số HĐ Đỏ``, Excel ``A``/``C``) that does NOT match the real
    export header (``Số Hóa Đơn Đỏ``, …). Here, with the real input frame(s) in hand, resolve
    those refs ONCE against the actual columns: positional Excel-letter + UNIQUE fuzzy name; a
    column an upstream op PRODUCED is threaded forward, never remapped (RC-1/RC-2). This is the
    SAME resolver the upload dry-run uses, applied at the SHARED interpreter seam so the
    pre-activation TRIAL and the production RUN ground IDENTICALLY (no trial↔run divergence —
    the bug where a Mode-B trial crashed on ``'Số HĐ Đỏ' is not defined`` once the real fetch
    replaced the simulated stand-in). An AMBIGUOUS ref fails LOUD with a friendly VI issue —
    never a silent wrong-column pick; a no-confident match is left unchanged so the op's own
    NameNotDefined still surfaces a truly-absent column honestly.
    """
    if not operations:
        return operations
    # A TableRef input carries its schema in a ``columns`` KEY (not a ``.columns``
    # attribute), so read both — else a chunkable-ref input would ground against an
    # empty header and a fuzzy column ref could not resolve.
    from services.runtime.perf import table_transport

    header: list[str] = []
    seen: set[str] = set()
    for value in namespace.values():
        cols = getattr(value, "columns", None)
        if cols is None and table_transport.is_table_ref(value):
            cols = value.get("columns")
        if cols is None:
            continue
        for col in cols:
            name = str(col)
            if name not in seen:
                seen.add(name)
                header.append(name)
    if not header:
        return operations
    # Lazy import keeps the specs→ai edge off module load (no circular: ai imports specs).
    from services.runtime.ai.intake_column_resolve import resolve_column_refs_in_transforms

    # resolve_expr_names=True: at run-time a no-expression {concat,left,right} derive has been
    # COMPILED to ``expr: cell_text(col["…"])`` so the column name lives inside the expr — the
    # confirm-time grounding (structured params) can't reach it. This is the run-time seam.
    grounded, issues = resolve_column_refs_in_transforms(
        operations, header, resolve_expr_names=True
    )
    if issues:
        raise OperationError("; ".join(issues), kind="transform")
    return grounded


# ── B1: user-parameter scalar substitution ──────────────────────────────────────
# A whole-token ``"${name}"`` (the entire param value) vs an EMBEDDED ``…${name}…``.
_SCALAR_PARAM_REF = re.compile(r"\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}")
_WHOLE_PARAM_REF = re.compile(r"^\s*\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\s*$")
#: Param keys that carry a DATA (frame) ref, resolved by ``_resolve_data`` — NEVER a
#: scalar user-param, so the substituter must never rewrite them.
_DATA_REF_KEYS = frozenset({"input_ref", "left_ref", "right_ref"})


def _coerce_param_value(name: str, value: Any, ptype: str) -> Any:
    """Coerce a run value to its DECLARED param type (fail-loud): int/decimal/bool from the
    form's string, ``array`` stays a list (a bound upstream list, never ``str(list)``),
    date/enum/string as text. An uncoercible value raises — never compares wrong."""
    t = (ptype or "string").lower()
    if t in ("array", "list"):
        if isinstance(value, (list, tuple)):
            return list(value)
        raise InterpreterError(f"giá trị tham số {name!r} phải là danh sách: {value!r}")
    try:
        if t in ("int", "integer"):
            return int(str(value).strip())
        if t in ("decimal", "number", "float"):
            return float(str(value).strip())
        if t in ("bool", "boolean"):
            s = str(value).strip().lower()
            if s in ("true", "1", "yes", "y", "có"):
                return True
            if s in ("false", "0", "no", "n", "không"):
                return False
            raise ValueError(f"not a boolean: {value!r}")
        return str(value)
    except (ValueError, TypeError) as exc:
        raise InterpreterError(
            f"giá trị tham số {name!r} không hợp lệ cho kiểu {t}: {value!r}"
        ) from exc


def _substitute_scalar_params(
    operations: list, namespace: dict[str, Any], declared_inputs: list | None
) -> list:
    """Substitute a user-supplied run-input (B1) into op params: a declared ``source: "user"``
    non-table input referenced as ``${name}`` in ``params`` gets the run value, coerced by
    ``_coerce_param_value``, fail-loud on a missing / uncoercible value — at the SAME seam
    as ``_ground_operations`` so the trial and the run substitute IDENTICALLY.

    Contract: ONLY declared non-table user-params are substituted (an unrelated ``${x}``
    stays; none declared ⇒ identity); the DATA-ref keys (``input_ref``/``left_ref``/
    ``right_ref``) are never rewritten; a WHOLE-token ``"${name}"`` becomes the coerced
    NATIVE value (number, list), an EMBEDDED ``"Năm ${name}"`` is string-replaced (never a
    list). A whole-token slot of an absent OPTIONAL (``required: false``) param is left out
    of the call, like ``skill_library.apply_params`` does for an unbound optional input.
    """
    decls = [i for i in (declared_inputs or []) if isinstance(i, dict) and i.get("name")
             and i.get("source") == "user"
             and str(i.get("type") or "string").lower() not in ("table", "file", "file[]")]
    param_types = {i["name"]: (i.get("type") or "string") for i in decls}
    if not param_types:
        return operations
    absent = {i["name"] for i in decls if i.get("required") is False
              and namespace.get(i["name"]) is None}

    def _value_for(name: str) -> Any:
        if name not in namespace or name in absent:
            raise InterpreterError(
                f"tham số bắt buộc {name!r} chưa có giá trị (chưa nhập trên form chạy)")
        return namespace[name]

    def _gone(v: Any) -> bool:
        m = _WHOLE_PARAM_REF.match(v) if isinstance(v, str) else None
        return bool(m and m.group(1) in absent)

    def _sub(v: Any) -> Any:
        if isinstance(v, str):
            m = _WHOLE_PARAM_REF.match(v)
            if m and m.group(1) in param_types:
                nm = m.group(1)
                return _coerce_param_value(nm, _value_for(nm), param_types[nm])

            def _rep(mo: "re.Match[str]") -> str:
                nm = mo.group(1)
                if nm in param_types:
                    val = _coerce_param_value(nm, _value_for(nm), param_types[nm])
                    if isinstance(val, list):
                        raise InterpreterError(f"tham số danh sách {nm!r} nằm giữa chữ: {v!r}")
                    return str(val)
                return mo.group(0)

            return _SCALAR_PARAM_REF.sub(_rep, v)
        if isinstance(v, dict):
            return {k: (val if k in _DATA_REF_KEYS else _sub(val)) for k, val in v.items()
                    if k in _DATA_REF_KEYS or not _gone(val)}
        if isinstance(v, list):
            return [_sub(x) for x in v if not _gone(x)]
        return v

    out: list = []
    for op in operations:
        params = op.get("params") if isinstance(op, dict) else None
        if isinstance(params, dict):
            op = {**op, "params": _sub(params)}
        out.append(op)
    return out


class InterpreterError(Exception):
    """The interpreter could not run the spec (validation or resolution)."""


class CodeGenNotApproved(InterpreterError):
    """A spec requested code-gen execution but no approved sandbox exists."""


def is_table_ref_value(value: Any) -> bool:
    """True iff ``value`` is a SPILLED TableRef handle (perf.table_transport).
    A thin module-local wrapper so the interpreter's per-op resolve seam never
    has to import boto/heavy deps just to TEST a value (``is_table_ref`` is pure)."""
    from services.runtime.perf import table_transport
    return table_transport.is_table_ref(value)


#: Ops that can process a LARGE spilled Parquet ``TableRef`` in row-group CHUNKS without
#: materializing the full frame (``operations/_chunked_ops.py``). For these, a large
#: chunkable ref is passed through the resolve seam UNRESOLVED so the op streams it; every
#: other op resolves the ref to a full frame as before (parity).
_CHUNKABLE_KINDS = frozenset({"transform", "derive_column", "aggregate"})


def is_chunkable_ref_value(value: Any) -> bool:
    """True iff ``value`` is a Parquet ``TableRef`` big enough for row-group chunked op
    processing (``perf.table_io.is_chunkable_ref``). Light (dict + settings only) so the
    per-op resolve seam can call it without importing heavy deps."""
    from services.runtime.perf import table_io
    return table_io.is_chunkable_ref(value)


def _maybe_resolve_ref(value: Any) -> Any:
    """Resolve a leaf to a DataFrame iff it is a spilled TableRef, else pass it
    through unchanged — the single per-leaf resolve door for the merge/join and
    explicit multi-ref fan-in paths (which keep a LIST and so don't pass through
    ``_records_to_frame``/``_collapse_to_frame``). The S3 read runs activity-side."""
    from services.runtime.perf import table_transport
    return table_transport.maybe_resolve(value)


def _records_to_frame(value: Any) -> Any:
    """Coerce a JSON ``list[dict]`` (records) into a pandas ``DataFrame``.

    Returns the value unchanged when it is already a DataFrame, or when it is not
    a list-of-dicts (we never guess — a malformed value is left for the operation
    to fail-close on). An empty list becomes an empty DataFrame (a real, if empty,
    table — not None).

    A ``TableRef`` (a large upstream frame the producer SPILLED to a columnar
    artifact instead of inlining as records — perf.table_transport) is resolved
    back to a DataFrame HERE, the one shared records→frame seam, so both engines
    feed the ops an equivalent frame (dev keeps the live frame; Temporal
    spills+resolves). The S3 read runs activity-side (this interpreter executes
    inside run_skill_spec), never in the deterministic workflow body."""
    from services.runtime.perf import table_transport
    if table_transport.is_table_ref(value):
        return table_transport.resolve_ref(value)
    if table_transport.is_frame_envelope(value):
        # A 0-row upstream frame crossed inline as a column-preserving envelope (a
        # bare ``[]`` would have dropped its schema); rebuild WITH columns so a
        # downstream op never sees a 0-column frame ("column X not found").
        return table_transport.frame_from_envelope(value)

    import pandas as pd

    if isinstance(value, pd.DataFrame):
        return value
    if isinstance(value, list):
        if not value:
            return pd.DataFrame()
        if all(isinstance(row, dict) for row in value):
            return pd.DataFrame(table_transport.inline_cell_tables(value))
    return value


def _collapse_to_frame(value: Any) -> Any:
    """Collapse a ``list[DataFrame]`` (or ``list[dict]`` records) into ONE DataFrame
    for a single-frame operation. A ``file[]`` input / fan-in resolves to a list (one
    per file); single-frame ops (transform / detect / report / aggregate / derive /
    pivot / filter / narrative) take exactly one DataFrame. Concatenate the frames;
    unwrap a single-element list; pass a records list through ``_records_to_frame``. A
    ``None`` part (a map row that produced nothing) is ``PartsMissing``, named (MAP-6).
    Any other shape passes through (the op still fail-closes on a genuinely bad value)."""
    from services.runtime.operations.merge import PartsMissing
    from services.runtime.perf import table_transport
    if table_transport.is_table_ref(value):
        return table_transport.resolve_ref(value)
    if table_transport.is_frame_envelope(value):
        return table_transport.frame_from_envelope(value)

    import pandas as pd

    if isinstance(value, pd.DataFrame) or not isinstance(value, list) or not value:
        return value
    if any(v is None for v in value):  # never collapse around a hole: fail closed
        raise PartsMissing(len(value), sum(v is not None for v in value))
    # Resolve any spilled/enveloped leaves FIRST so a list of refs/envelopes becomes
    # frames — never let the ``all(dict)`` branch below mis-read a ref/envelope dict
    # as a records row (which would build a frame whose COLUMNS are the dict's
    # metadata keys: silent corruption). The guard is a no-op for plain records.
    if any(table_transport.is_table_ref(v) or table_transport.is_frame_envelope(v)
           for v in value):
        value = [_maybe_resolve_ref(v) for v in value]
    frames = [v for v in value if isinstance(v, pd.DataFrame)]
    if frames and len(frames) == len(value):
        return frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    if all(isinstance(r, dict) for r in value):
        return _records_to_frame(value)
    return value


def _coerce_table_inputs(spec: dict, inputs: dict[str, Any]) -> dict[str, Any]:
    """Coerce declared ``table`` / ``file[]`` inputs from their JSON-serialized
    form (records) into the DataFrame(s) the operations expect — the boundary
    bridge between the Temporal data converter (JSON only) and the interpreter
    (DataFrames). A no-op when the inputs are already DataFrames (the in-process
    engine), so both engines feed the ops identical data.

    * ``type: table``  → a single ``list[dict]`` becomes one DataFrame.
    * ``type: file[]`` → a ``list`` of records-tables (``list[list[dict]]``)
      becomes a ``list[DataFrame]``; a flat ``list[dict]`` becomes ``[DataFrame]``.

    Inputs not declared as a table/file type, or values that don't match the
    JSON-records shape, pass through untouched (fail-closed stays with the ops)."""
    declared = spec.get("inputs", []) or []
    if not declared:
        return inputs
    import pandas as pd

    out = dict(inputs)
    for decl in declared:
        name = decl.get("name")
        if not name or name not in out:
            continue
        itype = (decl.get("type") or "").lower()
        val = out[name]
        # A single SPILLED frame (TableRef) can land as a file[]/table input value
        # (an upstream large output the producer spilled). Resolve it to a frame at
        # the SAME records→frame seam BEFORE the shape checks below, else a TableRef
        # dict would be mis-read as a records row (a list of TableRefs would build a
        # frame of ref-metadata COLUMNS — silent corruption). _records_to_frame
        # resolves the ref; a bare TableRef becomes a single-frame file[].
        from services.runtime.perf import table_transport
        if itype.startswith("file") or itype.endswith("[]"):
            # A list of tables. Already a list of DataFrames → leave as-is. A list
            # of records-tables (or SPILLED TableRefs) → coerce each. A single
            # records-table / TableRef → wrap.
            if table_transport.is_table_ref(val) or table_transport.is_frame_envelope(val):
                out[name] = [_records_to_frame(val)]
            elif isinstance(val, list):
                if val and all(isinstance(t, pd.DataFrame) for t in val):
                    continue
                # Resolve any spilled TableRef OR enveloped-empty-frame leaves first
                # so the shape checks below see frames, not opaque ref/envelope dicts
                # (the latter would otherwise be mis-read as a records row).
                if val and any(table_transport.is_table_ref(t)
                               or table_transport.is_frame_envelope(t) for t in val):
                    out[name] = [_records_to_frame(t) for t in val]
                elif val and all(isinstance(t, list) for t in val):
                    out[name] = [_records_to_frame(t) for t in val]
                elif val and all(isinstance(r, dict) for r in val):
                    out[name] = [_records_to_frame(val)]
        elif itype in ("table", "dataframe", "frame"):
            # A LARGE spilled Parquet ref is left UNRESOLVED so a chunkable consumer op
            # (transform/derive/aggregate) can stream it in row-group batches; the per-op
            # resolve seam (``_resolve_data``) makes the final chunk-vs-materialize call.
            # A small ref / records / envelope coerces to a frame as before (parity).
            if is_chunkable_ref_value(val):
                out[name] = val
            else:
                out[name] = _records_to_frame(val)
    return out


@dataclass
class RunResult:
    """Outcome of executing a skill spec."""

    outputs: dict[str, Any]  # spec output name -> value (primary outputs)
    op_outputs: dict[str, Any]  # op_id -> value (every operation's result)
    warnings: list[str] = field(default_factory=list)
    # Per-operation execution trace (op_id, kind, result summary) — surfaced as the
    # run-detail per-skill "Log" tab so a user can see WHAT each skill step did.
    trace: list[dict[str, Any]] = field(default_factory=list)


class Interpreter:
    def __init__(self, expr: ExprEngine | None = None, sandbox: SandboxRunner | None = None) -> None:
        self.expr = expr or ExprEngine()
        # Fail-closed by default: get_sandbox() returns a RejectingSandbox unless
        # code-gen is explicitly enabled in settings (post-pen-test).
        self.sandbox: SandboxRunner = sandbox or get_sandbox()

    async def run_skill_spec(
        self,
        spec: dict,
        inputs: dict[str, Any],
        *,
        extra: dict[str, Any] | None = None,
        workspace: Path | None = None,
        validate: bool = True,
    ) -> RunResult:
        if validate:
            result = validate_skill_spec(spec)
            if not result.ok:
                raise InterpreterError(
                    "invalid skill_spec: " + "; ".join(str(e) for e in result.errors)
                )

        # Wave 2: a skill with an `iteration` block runs its operations once per
        # item (e.g. per entity), fanning out `<output>__<item>` and reporting
        # per-item status. Validated once above; inner runs skip re-validation.
        if spec.get("iteration"):
            return await self._run_iterated(spec, spec["iteration"], inputs,
                                            extra=extra, workspace=workspace)
        return await self._run_once(spec, inputs, extra=extra, workspace=workspace)

    async def _run_once(
        self, spec: dict, inputs: dict[str, Any], *,
        extra: dict[str, Any] | None = None, workspace: Path | None = None,
    ) -> RunResult:
        cg = spec.get("code_gen") or {}
        if cg.get("escape_hatch") and cg.get("custom_python"):
            # Route through the configured sandbox. The default RejectingSandbox
            # fails closed; only an enabled + pen-tested gVisor sandbox executes.
            try:
                await self.sandbox.run(cg["custom_python"], {"inputs": inputs}, timeout_s=None)
            except SandboxRejected as exc:
                raise CodeGenNotApproved(str(exc)) from exc

        ctx_extra = dict(extra or {})
        ctx_extra.setdefault("warnings", [])
        ctx = OpContext(expr=self.expr, workspace=workspace, extra=ctx_extra)

        # namespace: ref -> value. Seed with declared inputs by name.
        # Boundary coercion (MR-A): on the Temporal engine a table/file input
        # crosses the workflow→activity boundary as JSON (list-of-records), because
        # a pandas DataFrame is not serializable by the data converter. The
        # operations work on DataFrames, so coerce the JSON form back to
        # DataFrame(s) HERE, driven by each input's declared type. On the in-process
        # engine the inputs are already DataFrames → this is a no-op, so the two
        # engines feed the operations IDENTICAL data (parity).
        namespace: dict[str, Any] = _coerce_table_inputs(spec, dict(inputs))

        bind_declared_upload_inputs(spec, namespace, ctx.extra)
        # Bind op column refs to the REAL input columns before executing (RC-1/RC-2): a portal
        # team's column names were guessed by the intake LLM with no sample to ground against,
        # so resolve them here — the ONE shared interpreter seam, so trial == run.
        # AD-13: an op whose primary table input is untyped-empty (0 rows, 0 columns) is not run
        # nor grounded — "no data in, no data out" (specs/empty_passthrough.py).
        all_ops = spec.get("operations", [])
        passthrough = plan_empty_passthrough(spec, all_ops, namespace)
        grounded = iter(_ground_operations([o for o in all_ops if o["id"] not in passthrough],
                                           namespace))
        operations = [o if o["id"] in passthrough else next(grounded) for o in all_ops]
        # B1: substitute user-supplied SCALAR run-params (${name}) into op params, at the
        # SAME seam as column grounding so trial == run. Identity no-op for a spec with no
        # declared scalar user-params (every existing workflow today).
        operations = _substitute_scalar_params(operations, namespace, spec.get("inputs"))

        op_outputs: dict[str, Any] = {}
        # Formula provenance follows the SAME refs as values. A map keyed only by
        # column name would cross-talk when two DAG branches produce the same header.
        from .formula_lineage import (
            ColumnLineage, attach_lineage, detach_lineage, lineage_from_value,
            transfer_lineage,
        )
        lineage_by_ref: dict[str, ColumnLineage] = {
            str(ref): lineage_from_value(value) for ref, value in namespace.items()
        }
        op_trace: list[dict[str, Any]] = []
        for op in operations:
            op_id = op["id"]
            kind = op["kind"]
            ctx.extra["_current_op_id"] = op_id

            if op_id in passthrough:
                if EMPTY_INPUT_WARNING not in ctx.extra["warnings"]:
                    ctx.extra["warnings"].append(EMPTY_INPUT_WARNING)
                output = empty_output()
                op_outputs[op_id] = namespace[op_id] = namespace[f"{op_id}.output"] = output
                lineage_by_ref[op_id] = lineage_by_ref[f"{op_id}.output"] = ColumnLineage()
                op_trace.append({"op_id": op_id, "kind": kind, "input_ref": op.get("input_ref"),
                                 "result": _op_trace_summary(output), "note": EMPTY_INPUT_NOTE})
                continue
            data = self._resolve_data(op, namespace)
            require_accepted_content(kind, data, op_id=op_id)
            # Expose the live blackboard (declared inputs + every prior op output,
            # keyed by op_id / op_id.output) so prompt-templating ops (llm_generate)
            # can resolve ``${ref}`` placeholders against upstream values. Read-only
            # by contract; ops must not mutate it.
            ctx.extra["_blackboard"] = namespace
            executor = get_operation(kind)  # fail-closed on unknown kind
            try:
                output = await executor(op.get("params", {}), data, ctx)
            except OperationError as exc:
                exc.stamp_op(op_id, kind)
                # Attach the FAILING op's actual input columns (display-only) so the trial
                # UI can render a friendly "column not found — available: …" + a CTA. Does
                # NOT change the failure: we still re-raise. The engine stays fail-loud.
                try:
                    cols = getattr(data, "columns", None)
                    if cols is not None and getattr(exc, "available_columns", None) is None:
                        exc.available_columns = [str(c) for c in cols]
                except Exception:  # noqa: BLE001 - enrichment is best-effort, never fatal
                    pass
                raise
            except Exception as exc:  # operation bug — surface, don't swallow
                raise InterpreterError(f"operation {op_id!r} ({kind}) crashed: {exc}") from exc

            op_outputs[op_id] = output
            namespace[op_id] = output
            namespace[f"{op_id}.output"] = output
            refs: list[str] = []
            input_ref = op.get("input_ref")
            if isinstance(input_ref, list):
                refs.extend(str(ref) for ref in input_ref)
            elif input_ref is not None:
                refs.append(str(input_ref))
            if kind == "reconcile":
                refs.extend(
                    str(op.get("params", {}).get(key))
                    for key in ("left_ref", "right_ref")
                    if op.get("params", {}).get(key) is not None
                )
            input_lineages = [lineage_by_ref.get(ref, ColumnLineage()) for ref in refs]
            output_lineage = transfer_lineage(
                kind, op.get("params", {}), input_lineages, output
            )
            lineage_by_ref[op_id] = output_lineage
            lineage_by_ref[f"{op_id}.output"] = output_lineage
            attach_lineage(output, output_lineage)
            if isinstance(output, ReportArtifact):
                output.column_lineage = output_lineage
                # Report is TERMINAL by contract (spec OQ-1), and its materializer
                # reads the field just set. The generic transport carrier that rode in
                # on the frame's ``attrs`` would therefore only be dead metadata in
                # the persisted public JSON — drop it at the seam that owns lineage.
                detach_lineage(output.frame)
            # Per-op trace line for the run-detail Log tab (cheap summary, no dump).
            op_trace.append({
                "op_id": op_id, "kind": kind,
                "input_ref": op.get("input_ref"),
                "result": _op_trace_summary(output),
            })

        outputs = self._map_outputs(spec, op_outputs)
        # Never-silent: a declared output that bound to nothing (a multi-output spec
        # whose 2nd+ output name matches no op id) is dropped from outputs — surface
        # it as a warning instead of a silent product loss.
        for out in spec.get("outputs", []) or []:
            name = out.get("name")
            if name and name not in outputs:
                ctx.extra.setdefault("warnings", []).append(
                    f"declared output {name!r} produced no value (no matching operation id)")
        return RunResult(
            outputs=outputs,
            op_outputs=op_outputs,
            warnings=list(ctx.extra.get("warnings", [])),
            trace=op_trace,
        )

    async def _run_iterated(
        self, spec: dict, iteration: dict, inputs: dict[str, Any], *,
        extra: dict[str, Any] | None = None, workspace: Path | None = None,
    ) -> RunResult:
        items = self._iteration_items(iteration, inputs)
        as_var = iteration.get("as") or "item"
        bind_by = iteration.get("bind_session_by")
        suffix_tmpl = iteration.get("output_suffix")

        # Fail-closed on collisions: two items that fan out to the SAME output key
        # would silently clobber each other (data loss masked as success — the
        # report would claim N succeeded while only one survived). Reject up-front.
        # str(item) is the suffix token AND the report/op-output key, so collision
        # is detected on that canonical form (covers 1 vs "1", repeated entities).
        seen_tokens: dict[str, Any] = {}
        for item in items:
            token = str(item)
            if token in seen_tokens:
                raise InterpreterError(
                    f"iteration.over has items that collapse to the same output "
                    f"suffix {token!r} (e.g. {seen_tokens[token]!r} and {item!r}); "
                    "items must be distinct after stringification"
                )
            seen_tokens[token] = item

        collected: dict[str, Any] = {}
        op_collected: dict[str, Any] = {}
        warnings: list[str] = []
        report: list[dict[str, Any]] = []
        simulated = 0

        for item in items:
            iter_inputs = dict(inputs)
            iter_inputs[as_var] = item
            iter_extra = dict(extra or {})
            iter_extra[as_var] = item
            if bind_by == "entity":
                # The downstream fetch (live) resolves the per-entity captured
                # session from this; pre-activation it stays simulated.
                iter_extra["session_entity"] = item
            try:
                r = await self._run_once(spec, iter_inputs, extra=iter_extra, workspace=workspace)
            except FetchNotAvailable as exc:
                report.append({"item": item, "status": "simulated", "detail": str(exc)})
                simulated += 1
                continue
            except (OperationError, InterpreterError, CodeGenNotApproved) as exc:
                # Decision: run ALL items, report per-item failures (partial results) —
                # one bad entity (e.g. expired session) must not lose the others.
                report.append({"item": item, "status": "failed", "error": str(exc)})
                continue
            suffix = self._iteration_suffix(suffix_tmpl, item)
            for name, value in r.outputs.items():
                collected[f"{name}{suffix}"] = value
            op_collected[str(item)] = r.op_outputs
            warnings.extend(r.warnings)
            report.append({"item": item, "status": "succeeded"})

        succeeded = sum(1 for x in report if x["status"] == "succeeded")
        # Pre-activation: if every item only lacked live fetch, surface as the
        # single FetchNotAvailable the trial maps to "simulated" (not a failure).
        if succeeded == 0 and simulated == len(items) and items:
            raise FetchNotAvailable(
                f"iteration over {len(items)} item(s) all require live fetch (pre-activation)",
                op_id=None, kind="fetch",
            )

        collected["_iteration_report"] = report
        collected["_iteration_summary"] = {
            "total": len(items), "succeeded": succeeded,
            "failed": sum(1 for x in report if x["status"] == "failed"),
            "simulated": simulated,
        }
        return RunResult(outputs=collected, op_outputs=op_collected, warnings=warnings)

    def _iteration_items(self, iteration: dict, inputs: dict[str, Any]) -> list:
        over = iteration.get("over")
        if isinstance(over, list):
            items = list(over)
        elif isinstance(over, str):
            val = inputs.get(over)
            if not isinstance(val, list):
                raise InterpreterError(
                    f"iteration.over references input {over!r} which is not a list"
                )
            items = list(val)
        else:
            raise InterpreterError("iteration.over must be a list or an input name")
        # An iteration over zero items is a misconfiguration, not a success: the
        # schema's minItems guards the inline-array form, but a list-typed INPUT
        # can resolve to []. Fail-closed so the trial never reports a green run
        # that did no work (the "never silent-green" contract).
        if not items:
            raise InterpreterError(
                "iteration.over resolved to an empty list — nothing to iterate"
            )
        return items

    @staticmethod
    def _iteration_suffix(template: str | None, item: Any) -> str:
        """Per-item output suffix. Default ``__<item>``. A custom ``output_suffix``
        template may use ``{item}`` as the placeholder; if it omits the placeholder
        the item is appended so the key stays unique (no silent collisions)."""
        token = str(item)
        if not template:
            return f"__{token}"
        if "{item}" in template:
            return template.replace("{item}", token)
        return f"{template}{token}"

    # ---- internals ---------------------------------------------------------
    def _resolve_ref(self, ref: str, namespace: dict[str, Any]) -> Any:
        if ref in namespace:
            return namespace[ref]
        raise InterpreterError(f"unresolved input_ref {ref!r}")

    def _resolve_data(self, op: dict, namespace: dict[str, Any]) -> Any:
        kind = op["kind"]
        params = op.get("params", {})

        if kind == "reconcile":
            # reconcile takes two SINGLE frames; either side may resolve to a
            # list[DataFrame] (a synthesized file[] fixture / fan-in) → collapse each.
            left = _collapse_to_frame(self._resolve_ref(params["left_ref"], namespace))
            right = _collapse_to_frame(self._resolve_ref(params["right_ref"], namespace))
            return {"left": left, "right": right}

        ref = op.get("input_ref")
        if ref is None:
            return None
        if isinstance(ref, list):
            # An explicit multi-ref fan-in. A leaf may be a SPILLED TableRef (an
            # upstream large output) — resolve each so the op never sees an opaque
            # ref dict (the merge/file[] consumers expect frames).
            return [_maybe_resolve_ref(self._resolve_ref(r, namespace)) for r in ref]
        val = self._resolve_ref(ref, namespace)
        # ``merge``/``join`` consume a LIST of frames (the multi-part / file[] input,
        # e.g. merge expected_parts=6) — leave the list intact. Every OTHER op is
        # single-frame: a file[]-typed input or an upstream that produced
        # list[DataFrame] must be collapsed to ONE frame here, else the op fails
        # "expects a DataFrame, got list" (detect/report/transform/aggregate/…).
        if kind in ("merge", "join"):
            # A spilled upstream output crosses as a TableRef; merge/join's _as_frames
            # rejects a non-DataFrame leaf (and a bare ref dict would be mis-read as a
            # frame of metadata). Resolve a single ref, and any ref LEAVES inside a
            # list, to frames at this shared seam BEFORE the op runs.
            if is_table_ref_value(val):
                return _maybe_resolve_ref(val)
            if isinstance(val, list):
                return [_maybe_resolve_ref(v) for v in val]
            return val
        # A LARGE spilled Parquet TableRef destined for a CHUNKABLE op (transform /
        # derive_column / aggregate) is passed through UNRESOLVED so the op can stream it
        # in row-group batches (the 516MB-report fix — no full materialization). Every
        # other case collapses/resolves to a concrete frame exactly as before (parity):
        # a small ref, a non-chunkable op, a pickle-format ref, records, or a frame list.
        if kind in _CHUNKABLE_KINDS and is_chunkable_ref_value(val):
            return val
        return _collapse_to_frame(val)

    def _map_outputs(self, spec: dict, op_outputs: dict[str, Any]) -> dict[str, Any]:
        """Map declared spec outputs to produced values.

        The primary output is the LAST operation's result (the skill's terminal
        product). If a declared output name matches an operation id, that op's
        output is used; otherwise outputs[0] maps to the last op.
        """
        declared = spec.get("outputs", []) or []
        if not declared or not op_outputs:
            return {}
        last_value = op_outputs[list(op_outputs)[-1]]
        mapped: dict[str, Any] = {}
        for i, out in enumerate(declared):
            name = out.get("name")
            if name in op_outputs:
                mapped[name] = op_outputs[name]
            elif i == 0:
                mapped[name] = last_value
        return mapped


__all__ = [
    "Interpreter",
    "InterpreterError",
    "CodeGenNotApproved",
    "RunResult",
    "ReportArtifact",
]
