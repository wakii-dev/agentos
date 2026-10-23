"""Dry run of a compiled Process-IR DAG on the uploaded sample rows (spec teach-compose-v2
R-6, D-7).

Harness mapping (rules §0): **Validation** — "it compiles" is not "it runs": every server
step node runs, in topological order, on frames built from the person's sample rows,
through the SAME execution path the trial uses (``trial_runner._run_contract_trial`` →
``specs.trial.contract_trial_runner`` → the interpreter and the real operation registry).

* A source node's outputs are its sample frame (no portal is visited, no file is fetched);
  a source without sample rows gives ``no_rows`` downstream (``unverified_no_rows`` — shown
  to the person, never a fake pass).
* A step node runs on the frames its inputs name; it gets ``rows_before`` (rows read),
  ``rows_after`` (rows of its first output) and up to ``teach_rule_check.AFFECTED_ROWS``
  affected rows. A single-input rule step (only rule kinds — ``teach_rule_check.RULE_KINDS``)
  that changes nothing on the sample, or leaves no row, FAILS with a named
  :class:`~.enums.PendingReason` (the same effect test as ``teach_rule_check.check_rule``);
  an executor error is typed by :func:`error_reason` (k9b K4): ``column_missing`` only when
  the error names a column the failing op's input lacks, ``rule_needs_values`` for a missing
  date format, else ``executor_error`` with the executor's message — never a guessed label.
* A map source's concat fan-in (``compile_dag.MAP_FAN_IN``) is a server data node: it
  runs on the sample part(s) the source has (one sample = one item's download), with
  ``expected_parts`` = those parts — the run itself collects one part per item.
* A pending node is not run: its single upstream frame passes through (D-6) and everything
  downstream is marked ``upstream_pending`` — its result is reported, never turned into a
  new question (the cause is upstream).
* ``run_date`` binds to the frozen clock passed in (``_param_clock``), so a re-run on the
  same clock gives the same answer.

Pure apart from executing ops on in-memory frames; no LLM, no I/O. The caller (``compose``)
turns each own failure into a pending node of that element and compiles again.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

import pandas as pd

from ..teach_rule_check import RULE_KINDS, _affected
from ..trial_graph import _topological_order, is_pending_node, single_upstream_frame
from ..trial_runner import _run_contract_trial
from ...specs.trial import _QUOTED_COL_RE  # the trial's own "names a column" reading
from . import metrics as ir_metrics
from .compile_dag import MAP_FAN_IN, CompiledDag
from .enums import DryrunResult, PendingReason

#: Sample rows kept per element frame for the sample-based business checks (D-8).
FRAME_ROWS = 50
#: ``dry_run_status`` on the graph node (Portal, T-11) per result.
NODE_STATUS = {"pass": "pass", "fail": "fail", "no_rows": "unverified_no_rows",
               "skipped": "skipped_upstream_pending"}
_METRIC = {"pass": DryrunResult.PASS, "fail": DryrunResult.FAIL, "no_rows": DryrunResult.NO_ROWS}


@dataclass
class NodeCheck:
    """The dry-run verdict of one server step node."""

    node_id: str
    result: str                       # pass | fail | no_rows | skipped
    reason: PendingReason | None = None
    detail: str = ""
    rows_before: int | None = None
    rows_after: int | None = None
    affected: list[dict[str, str]] = field(default_factory=list)
    upstream_pending: bool = False

    def node_fields(self) -> dict[str, Any]:
        """Fields stamped on the graph node: top-level for the Portal (T-11), the nested
        ``dry_run`` verdict for the golden scorer (T-7)."""
        verdict = {"result": self.result, "rows_before": self.rows_before,
                   "rows_after": self.rows_after, "affected": self.affected}
        if self.reason is not None:
            verdict["reason"] = self.reason.value
        if self.detail:
            verdict["detail"] = self.detail[:300]
        out: dict[str, Any] = {"dry_run_status": NODE_STATUS[self.result], "dry_run": verdict}
        if self.rows_before is not None and self.rows_after is not None:
            out.update(rows_before=self.rows_before, rows_after=self.rows_after)
        if self.upstream_pending:
            out["upstream_pending"] = True
        return out


@dataclass
class DryRun:
    checks: dict[str, NodeCheck] = field(default_factory=dict)
    frames: dict[str, dict[str, Any]] = field(default_factory=dict)  # element id → {columns, rows}

    def own_failures(self) -> list[NodeCheck]:
        """Failures caused by the node itself (a named reason, not downstream of a pending)."""
        return [c for c in self.checks.values()
                if c.result == "fail" and c.reason is not None and not c.upstream_pending]


def _frame(sample: Mapping[str, Any]) -> pd.DataFrame | None:
    cols = [str(c) for c in sample.get("columns") or []]
    rows = [list(r) for r in sample.get("rows") or [] if isinstance(r, (list, tuple))]
    if not cols or not rows:
        return None
    return pd.DataFrame([r[:len(cols)] + [None] * (len(cols) - len(r)) for r in rows],
                        columns=cols)


def _as_sample(frame: pd.DataFrame) -> dict[str, Any]:
    head = frame.head(FRAME_ROWS).astype(object).where(frame.head(FRAME_ROWS).notna(), None)
    return {"columns": [str(c) for c in frame.columns], "rows": head.values.tolist()}


def _input_names(spec: Mapping[str, Any]) -> list[str]:
    return [str(i["name"]) for i in spec.get("inputs") or [] if isinstance(i, dict) and i.get("name")]


def _output_names(spec: Mapping[str, Any]) -> list[str]:
    return [str(o["name"]) for o in spec.get("outputs") or [] if isinstance(o, dict) and o.get("name")]


#: Words of an executor message about a column (en op messages + vi copy).
_COLUMN_WORDS = ("column", "field", "key", "absent", "not found", "missing", "cột")


def error_reason(meta: Mapping[str, Any]) -> tuple[PendingReason, str]:
    """``(reason, detail)`` of a failed op from its trial ``error_meta`` (module docstring).
    ``column_missing``'s detail names the column and the columns the op's input has."""
    text = str(meta.get("detail") or "")
    have = [str(c) for c in meta.get("available_columns") or []]
    gone = [c for c in _QUOTED_COL_RE.findall(text) if c not in have] if have and any(
        w in text.lower() for w in _COLUMN_WORDS) else []
    if gone:
        return PendingReason.COLUMN_MISSING, f"cột '{gone[0]}' — bảng ở bước này có: " \
            + ", ".join(have)
    if meta.get("missing_date_formats"):
        return PendingReason.RULE_NEEDS_VALUES, "định dạng ngày của cột " \
            + ", ".join(map(str, meta["missing_date_formats"]))
    return PendingReason.EXECUTOR_ERROR, text


class _Run:
    def __init__(self, dag: CompiledDag, ir: Mapping[str, Any],
                 samples: Mapping[str, Mapping[str, Any]], run_clock: dict) -> None:
        self.graph = {"nodes": dag.nodes, "edges": dag.edges}
        self.specs = {str(s["skill_id"]): s for s in dag.skill_specs}
        self.nodes = {str(n["id"]): n for n in dag.nodes}
        self.sources = {str(s["id"]) for s in ir.get("sources") or [] if isinstance(s, Mapping)}
        self.steps = {str(s["id"]) for s in ir.get("steps") or [] if isinstance(s, Mapping)}
        self.samples, self.clock = samples, run_clock
        self.produced: dict[str, Any] = {}   # output name → frame; node id → {name: frame}
        self.no_rows: set[str] = set()       # output names with no sample rows behind them
        self.tainted: set[str] = set()       # output names fed by a pending node
        self.out = DryRun()

    @staticmethod
    def element(node: Mapping[str, Any]) -> str:
        return str(node.get("ir_element") or (node.get("data") or {}).get("ir_element") or "")

    def source(self, nid: str, eid: str, spec: Mapping[str, Any]) -> None:
        frame = _frame(self.samples.get(eid) or {})
        names = _output_names(spec)
        if frame is None:
            self.no_rows.update(names)
            return
        self.produced[nid] = {n: frame for n in names}
        self.produced.update({n: frame for n in names})
        self.out.frames.setdefault(eid, _as_sample(frame))

    def fan_in(self, nid: str, eid: str, spec: Mapping[str, Any]) -> NodeCheck | None:
        """Run a map's concat fan-in on the sample part(s) of its source."""
        names = _input_names(spec)
        parts = [self.produced[n] for n in names if n in self.produced]
        if not parts:
            self.no_rows.update(_output_names(spec))
            return NodeCheck(nid, "no_rows", detail=f"inputs without rows: {names}")
        ops = [dict(op) for op in spec.get("operations") or []]
        ops = [{**op, "params": {**(op.get("params") or {}), "expected_parts": len(parts)}}
               if op.get("kind") == "merge" else op for op in ops]
        sim = _run_contract_trial({**spec, "operations": ops}, {names[0]: parts},
                                  run_clock=self.clock)
        first = (sim.get("outputs") or {}).get(_output_names(spec)[0]) \
            if _output_names(spec) else None
        before = sum(len(f) for f in parts)
        if sim.get("status") not in ("pass", "fail") or not isinstance(first, pd.DataFrame):
            reason, why = error_reason(sim.get("error_meta") or {})
            return NodeCheck(nid, "fail", reason,
                             (why or str(sim.get("output_summary") or ""))[:300],
                             rows_before=before)
        self.produced[nid] = {k: v for k, v in (sim.get("outputs") or {}).items()
                              if isinstance(v, pd.DataFrame)}
        self.produced.update(self.produced[nid])
        self.out.frames[eid] = _as_sample(first)
        return NodeCheck(nid, "pass", rows_before=before, rows_after=len(first),
                         detail=f"{len(parts)} sample part(s); the run collects one per item")

    def pending(self, nid: str) -> None:
        out = f"{nid}_out"
        frame = single_upstream_frame(nid, self.graph, self.produced)
        if frame is not None:
            self.produced[out] = frame
        self.tainted.add(out)

    def step(self, nid: str, eid: str, spec: Mapping[str, Any]) -> NodeCheck:
        names = _input_names(spec)
        upstream = bool(set(names) & self.tainted)
        if upstream:
            self.tainted.update(_output_names(spec))
        missing = [n for n in names if n not in self.produced]
        if missing:
            result = "no_rows" if set(missing) <= self.no_rows else "skipped"
            self.no_rows.update(_output_names(spec) if result == "no_rows" else ())
            return NodeCheck(nid, result, detail=f"inputs without rows: {missing}",
                             upstream_pending=upstream)
        inputs = {n: self.produced[n] for n in names}
        sim = _run_contract_trial(dict(spec), inputs, run_clock=self.clock)
        before = sum(len(f) for f in inputs.values())
        if sim.get("status") not in ("pass", "fail"):
            reason, why = error_reason(sim.get("error_meta") or {})
            return NodeCheck(nid, "fail", reason,
                             (why or str(sim.get("output_summary") or ""))[:300],
                             rows_before=before, upstream_pending=upstream)
        outputs = sim.get("outputs") or {}
        first = outputs.get(_output_names(spec)[0]) if _output_names(spec) else None
        if not isinstance(first, pd.DataFrame):
            return NodeCheck(nid, "fail", PendingReason.RULE_NOT_EXPRESSIBLE,
                             "the step produced no table", rows_before=before,
                             upstream_pending=upstream)
        self.produced[nid] = {k: v for k, v in outputs.items() if isinstance(v, pd.DataFrame)}
        self.produced.update(self.produced[nid])
        self.out.frames[eid] = _as_sample(first)
        check = NodeCheck(nid, "pass", rows_before=before, rows_after=len(first),
                          upstream_pending=upstream)
        rule_step = len(inputs) == 1 and all(
            str(op.get("kind")) in RULE_KINDS for op in spec.get("operations") or [])
        affected, changed = _affected(next(iter(inputs.values())), first)
        check.affected = affected if changed else []
        if rule_step and first.empty:
            check.result, check.reason = "fail", PendingReason.RULE_NEEDS_VALUES
            check.detail = "no row is left after the rule on the sample"
        elif rule_step and not changed:
            check.result, check.reason = "fail", PendingReason.RULE_NO_EFFECT
            check.detail = "the rule changes no row of the sample"
        elif sim.get("status") == "fail":
            failed = [a.get("detail") for a in sim.get("acceptance") or [] if not a.get("passed")]
            check.result, check.reason = "fail", PendingReason.BUSINESS_CHECK_FAILED
            check.detail = "; ".join(str(d) for d in failed if d)[:300]
        return check

    def run(self) -> DryRun:
        for nid in _topological_order(self.graph):
            node = self.nodes.get(nid)
            if node is None:
                continue
            if is_pending_node(node):
                self.pending(nid)
                continue
            spec, eid = self.specs.get(nid), self.element(node)
            if spec is None:
                continue
            if eid in self.sources and (node.get("data") or {}).get(MAP_FAN_IN):
                check = self.fan_in(nid, eid, spec)
                self.out.checks[nid] = check
                if check.result in _METRIC:
                    ir_metrics.record_dryrun(_METRIC[check.result])
            elif eid in self.sources:
                self.source(nid, eid, spec)
            elif eid in self.steps:
                check = self.step(nid, eid, spec)
                self.out.checks[nid] = check
                if check.result in _METRIC:  # a skipped node (upstream pending) did not run
                    ir_metrics.record_dryrun(_METRIC[check.result])
        return self.out


def dry_run(dag: CompiledDag, ir: Mapping[str, Any], samples: Mapping[str, Mapping[str, Any]],
            *, run_clock: dict) -> DryRun:
    """Run the server step nodes of ``dag`` on ``samples`` (``{source id: {columns, rows}}``,
    the same mapping ``compile_ir`` typed the columns from) under ``run_clock``."""
    return _Run(dag, ir, samples, run_clock).run()


@dataclass
class FullDryRun:
    """A dry run with every element's FULL output frame (no :data:`FRAME_ROWS` cut) — for a
    grader that compares whole tables (the final exam, D-27)."""

    run: DryRun
    frames: dict[str, pd.DataFrame]   # element id → first output of its exit node
    node_elements: dict[str, str]     # node id → element id ("" when none)


def dry_run_full(dag: CompiledDag, ir: Mapping[str, Any],
                 samples: Mapping[str, Mapping[str, Any]], *, run_clock: dict) -> FullDryRun:
    """:func:`dry_run` plus the full element frames: an element's exit node is the node of
    that element no other node of the same element feeds; its frame is its first output."""
    runner = _Run(dag, ir, samples, run_clock)
    result = runner.run()
    by_el: dict[str, list[str]] = {}
    for nid, node in runner.nodes.items():
        if eid := _Run.element(node):
            by_el.setdefault(eid, []).append(nid)
    frames: dict[str, pd.DataFrame] = {}
    for eid, nids in by_el.items():
        fed = {e["target"] for e in runner.graph["edges"]
               if e["source"] in nids and e["target"] in nids}
        for nid in (n for n in nids if n not in fed):
            names = _output_names(runner.specs.get(nid) or {})
            frame = (runner.produced.get(nid) or {}).get(names[0]) if names else None
            if isinstance(frame, pd.DataFrame):
                frames[eid] = frame
    return FullDryRun(result, frames,
                      {nid: _Run.element(node) for nid, node in runner.nodes.items()})


__all__ = ["FRAME_ROWS", "NODE_STATUS", "DryRun", "FullDryRun", "NodeCheck", "dry_run",
           "dry_run_full", "error_reason"]
