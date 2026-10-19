"""Per-FRAME column flow — which columns exist at EACH step of an op-chain (TD-0568).

THE HOLE this closes: the column gate threaded ONE accumulating UNION over the whole
chain (``intake_column_thread._thread_known_after_op``: ``known |= produced_columns(op)``).
A union only ever GROWS, so a name a reshape DROPPED mid-chain stayed "known" forever and a
predicate still naming it was reported CLEAN. The live ``ts_45bb979435d7`` shape:

    transform rename {so_tien_ghi → so_tien}  →  reconcile key=[ref] compare=[so_tien]
                                              →  detect "abs(so_tien - so_tien_ghi) > 1000"

After the rename + the reconcile's outer-join suffixing the frame carries ``so_tien_left`` /
``so_tien_right`` / ``_match`` — NEITHER ``so_tien`` nor ``so_tien_ghi`` survives — yet the
union still held both, so the gate gave 0 issues and the flow only failed at trial.

This module walks the SAME chain per FRAME instead: each op's available columns come from
the frames it really READS (its ``input_ref`` / ``left_ref`` / ``right_ref``, i.e. the DAG
edges), stepped through the op with ``_synth_params.columns_after_op`` — the deterministic
"exact columns out" model the generation lane already uses. Two invariants make it safe to
NARROW a gate with it:

* **Superset, never subset.** Every frame this module reports is a SUPERSET of the real
  header, so a column it does not list genuinely does not exist ⇒ no false block. The
  sampled header is a UNION across upload slots, hence a plain root frame is marked
  ``exact=False`` and a reshape that DROPS a name (reconcile suffixing) is NOT modelled for
  it — only an ``exact`` frame (a single-root chain, or a per-source header supplied by the
  caller) may lose a name.
* **Fail-open per BRANCH.** An op whose output ``columns_after_op`` cannot state
  (``None`` — aggregate / pivot / detect / fetch / an intake-verb shape) yields an UNKNOWN
  frame; any consumer of an unknown frame falls back to the caller's union set, i.e. exactly
  today's behaviour, for THAT branch only. A sibling branch keeps its own columns.

Pure + deterministic, no I/O, no LLM. A leaf: imports only stdlib + the stdlib-only
``_synth_params`` (no pandas, no op registration), so it can never cycle with
``intake_column_check`` / ``intake_column_thread``.
"""
from __future__ import annotations

from typing import Any, Iterable, NamedTuple

from ._synth_params import columns_after_op

#: Declared-input ``type`` values that carry a DATA FRAME (so the input is a chain ROOT
#: whose header is the sampled one). A scalar run parameter (``string`` / ``number`` /
#: ``date``) is NOT a frame: counting it as a root would both mis-root a ref and inflate the
#: root count that decides exactness. An unknown type string is left out → fail-open.
_FRAME_INPUT_TYPES = frozenset({"table", "file", "file[]", "document", "records"})

#: Declared-input ``source`` values the USER supplies on the run form — the chain's roots.
#: ``skill`` is an upstream output (resolved through the wiring), ``fetch``/``const`` carry
#: columns the sample says nothing about (fail-open).
_ROOT_INPUT_SOURCES = frozenset({"user", "upload"})


class Frame(NamedTuple):
    """The columns ONE data frame carries at ONE point in the chain.

    ``exact`` — the columns are EXACTLY that frame's header, so a reshape that DROPS a name
    may be modelled faithfully. When False the tuple is a SUPERSET of the real header (the
    sampled header is a union across upload slots), so a DROP must not be modelled — see
    :meth:`ColumnFlow._model_output`."""

    columns: tuple[str, ...]
    exact: bool


def dedupe(columns: Iterable[Any] | None) -> tuple[str, ...]:
    """Non-empty string members, first-appearance order, deduped."""
    out: dict[str, None] = {}
    for c in columns or ():
        if isinstance(c, str) and c.strip():
            out.setdefault(c, None)
    return tuple(out)


def op_kind(op: Any) -> str:
    """The op's kind — the lowered ``kind`` or the intake ``op`` verb, normalised."""
    if not isinstance(op, dict):
        return ""
    return str(op.get("op") or op.get("kind") or "").strip().lower()


def ref_token(value: Any) -> str | None:
    """A ref string stripped of its ``${...}`` wrapper; ``None`` for a non-ref value."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if s.startswith("${") and s.endswith("}"):
        s = s[2:-1].strip()
    return s or None


def op_data_refs(op: Any) -> list[str]:
    """The data refs ONE op READS, in OPERAND ORDER.

    Operand order matters: ``columns_after_op`` models a ``reconcile`` as
    ``left.merge(right, …)``, so swapping the two would mis-assign the ``_left``/``_right``
    suffixes. ``reconcile`` carries its operands in ``params`` (what
    ``interpreter._resolve_data`` reads); the ``left``/``right`` and op-level spellings are
    tolerated because draft/test shapes carry them there. Every other op reads
    ``input_ref`` (string OR list — a ``merge`` fan-in), with the intake-verb
    ``params.input_ref`` / ``params.from`` as the fallback (``_intake_build_wiring.
    _multi_input_refs`` reads the same two). Pure; never raises."""
    if not isinstance(op, dict):
        return []
    params = op.get("params") if isinstance(op.get("params"), dict) else {}
    if op_kind(op) == "reconcile":
        sides = []
        for keys in (("left_ref", "left"), ("right_ref", "right")):
            token = None
            for key in keys:
                token = ref_token(params.get(key)) or ref_token(op.get(key))
                if token:
                    break
            if token:
                sides.append(token)
        return sides
    raw = op.get("input_ref")
    if raw is None:
        raw = params.get("input_ref")
    if raw is None:
        raw = params.get("from")
    refs = raw if isinstance(raw, list) else [raw]
    return [t for t in (ref_token(r) for r in refs) if t]


def op_output_keys(op: Any) -> list[str]:
    """The namespace names an op's output is reachable by — ``op_id`` and
    ``op_id.output`` (both are bound by ``interpreter._run_operations``)."""
    oid = op.get("id") if isinstance(op, dict) else None
    if not isinstance(oid, str) or not oid.strip():
        return []
    oid = oid.strip()
    return [oid, f"{oid}.output"]


def declared_root_refs(steps: Iterable[Any] | None) -> list[str]:
    """Every declared skill input that is a USER-SUPPLIED DATA FRAME across ``steps``, in
    step order — the chain's ROOT frames, whose header is the sampled one (``source:
    user|upload`` + a frame ``type``). A ``skill`` input is an upstream output (resolved
    through the step wiring); a scalar run parameter is not a frame at all.

    A LIST, duplicates KEPT: one workbook split per chosen sheet declares the SAME
    ``<file>_upload`` name in SEVERAL ingest skills (``_intake_build_parts.
    build_ingest_skill``), and each of those frames is a DIFFERENT sheet header while the
    sampled header is their union — so the count of DECLARATIONS, not of distinct names, is
    what tells :class:`ColumnFlow` whether a bare root frame may be treated as exact. Pure."""
    roots: list[str] = []
    for step in steps or ():
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        for inp in spec.get("inputs") or ():
            if not isinstance(inp, dict):
                continue
            name = inp.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            if str(inp.get("source") or "").strip().lower() not in _ROOT_INPUT_SOURCES:
                continue
            if str(inp.get("type") or "").strip().lower() in _FRAME_INPUT_TYPES:
                roots.append(name.strip())
    return roots


class ColumnFlow:
    """Walks an op-chain tracking the columns of EVERY frame it produces.

    Usage (both gate lanes do exactly this, so they judge identically)::

        flow = ColumnFlow(known_columns, root_refs=declared_root_refs(steps))
        for step in steps:              # omit the step calls for a FLAT op list
            flow.enter_step(step)
            for op in ops:
                available = flow.input_columns(op, fallback=union)   # judge refs here
                flow.record(op)
                union = _thread_known_after_op(union, op)            # caller owns the union
            flow.leave_step(step)

    ``fallback`` (the caller's accumulating union) is passed IN rather than tracked here so
    this module stays a leaf — the union needs ``produced_columns`` from
    ``intake_column_check``, which re-exports the threading module.

    ``source_columns`` maps a ROOT ref name → that source's REAL header; a root it covers
    becomes ``exact`` (the sampled union cannot be split per source from inside the gate).
    Without it a root is exact ONLY when the chain declares exactly ONE root frame — then the
    sampled union IS that frame's header, and no two differently-shaped sources can meet in a
    reconcile. Pure + deterministic; never raises."""

    def __init__(
        self,
        known_columns: Iterable[Any] | None,
        *,
        source_columns: dict[str, Iterable[Any]] | None = None,
        root_refs: Iterable[str] | None = None,
    ) -> None:
        self._known = dedupe(known_columns)
        self._source_columns = {
            str(name): cols
            for name, raw in (source_columns or {}).items()
            if (cols := dedupe(raw))
        }
        roots = [str(r) for r in (root_refs or ()) if str(r).strip()]
        self._roots = set(roots)
        #: A bare root frame is EXACT only when the chain declares exactly ONE root (see the
        #: class doc + :func:`declared_root_refs`: two declarations of the SAME upload name
        #: are two different sheet headers whose union is what was sampled).
        self._root_exact = len(roots) == 1
        self._frames: dict[str, Frame | None] = {}
        self._aliases: dict[str, str] = {}
        self._step_op_keys: set[str] = set()

    # ── step scope ───────────────────────────────────────────────────────────────────
    def enter_step(self, step: Any) -> None:
        """Register ONE step's input wiring (``step.inputs = {name: "${upstream}"}``, what
        ``spec_workflow._wire_inputs`` emits) so an op ref naming a declared input resolves
        to the upstream frame."""
        self._step_op_keys = set()
        self._aliases = {}
        wiring = step.get("inputs") if isinstance(step, dict) else None
        if not isinstance(wiring, dict):
            return
        for name, ref in wiring.items():
            token = ref_token(ref)
            if token and isinstance(name, str) and token != name:
                self._aliases[name] = token

    def leave_step(self, step: Any) -> None:
        """Bind the step's declared OUTPUT names (and the step id) to the frames a
        downstream step's refs will name — mirroring ``interpreter._map_outputs``: an output
        whose name matches an op id takes that op's frame, else ``outputs[0]`` takes the LAST
        op's frame and any further output is UNKNOWN (fail-open)."""
        spec = (step.get("config") or {}).get("skill_spec") if isinstance(step, dict) else None
        spec = spec if isinstance(spec, dict) else {}
        last_key = next(
            (
                keys[0]
                for op in reversed([o for o in spec.get("operations") or () if isinstance(o, dict)])
                if (keys := op_output_keys(op))
            ),
            None,
        )
        last = self._frames.get(last_key) if last_key else None
        for index, out in enumerate(spec.get("outputs") or ()):
            name = out.get("name") if isinstance(out, dict) else None
            if not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            if name in self._step_op_keys:
                continue  # already bound by the op itself (the output IS that op)
            self._frames[name] = last if index == 0 else None
        sid = step.get("id") if isinstance(step, dict) else None
        if isinstance(sid, str) and sid.strip() and sid.strip() not in self._step_op_keys:
            self._frames[sid.strip()] = last
        self._aliases = {}
        self._step_op_keys = set()

    # ── op walk ──────────────────────────────────────────────────────────────────────
    def input_columns(self, op: Any, *, fallback: Iterable[Any]) -> set[str]:
        """The columns the op may reference: the UNION of the frames it really reads, or
        ``fallback`` (the caller's chain-wide union = today's behaviour) when any of those
        frames is unknown — fail-open for THIS op only."""
        frames = self._input_frames(op)
        if frames is None:
            return {c for c in fallback if isinstance(c, str)}
        return {c for frame in frames for c in frame.columns}

    def record(self, op: Any) -> None:
        """Record the frame ``op`` produces (``None`` = unmodelled ⇒ consumers fail open)."""
        produced = self._model_output(op)
        for key in op_output_keys(op):
            self._frames[key] = produced
            self._step_op_keys.add(key)

    def frame_of(self, ref: str) -> Frame | None:
        """The frame a ref names, or ``None`` when it names no modelled producer."""
        return self._frame_for(ref)

    # ── internals ────────────────────────────────────────────────────────────────────
    def _input_frames(self, op: Any) -> list[Frame] | None:
        """The op's input frames in operand order, or ``None`` when the chain cannot state
        them exactly enough to NARROW the gate (no refs / an unknown producer / a reconcile
        missing an operand — a one-sided reconcile would hide the other side's columns)."""
        refs = op_data_refs(op)
        if not refs:
            return None
        frames = [self._frame_for(ref) for ref in refs]
        if any(frame is None for frame in frames):
            return None
        if op_kind(op) == "reconcile" and len(frames) < 2:
            return None
        return [frame for frame in frames if frame is not None]

    def _model_output(self, op: Any) -> Frame | None:
        frames = self._input_frames(op)
        if frames is None:
            return None
        modelled = columns_after_op(op, [list(frame.columns) for frame in frames])
        if modelled is None:
            return None
        exact = all(frame.exact for frame in frames)
        columns = list(modelled)
        if op_kind(op) == "reconcile" and not exact:
            # SUPERSET guard: with an approximate input header we cannot tell which columns
            # are really SHARED by both sides, so the ``_left``/``_right`` suffix model may
            # drop a bare name that really survives. Keep both spellings available — the
            # frame stays narrower than the chain-wide union, but never narrower than truth.
            columns += [c for frame in frames for c in frame.columns]
        return Frame(dedupe(columns), exact)

    def _frame_for(self, ref: str) -> Frame | None:
        """Resolve ONE ref to a frame: a producer op/step output (possibly through this
        step's input wiring), a per-source header, or the sampled root. ``None`` ⇒ the ref
        names nothing this module models (fail-open)."""
        key: str | None = ref
        seen: set[str] = set()
        while key and key not in seen:
            seen.add(key)
            head = key.split(".", 1)[0]
            for candidate in (key, head):
                if candidate in self._frames:
                    return self._frames[candidate]
                if candidate in self._source_columns:
                    return Frame(self._source_columns[candidate], True)
                if candidate in self._roots:
                    return Frame(self._known, self._root_exact)
            key = self._aliases.get(key) or self._aliases.get(head)
        return None


__all__ = [
    "ColumnFlow",
    "Frame",
    "declared_root_refs",
    "dedupe",
    "op_data_refs",
    "op_kind",
    "op_output_keys",
    "ref_token",
]
