"""Final exam of a taught process (spec teach-compose-v2 R-23, D-27, D-29; T-21).

Harness mapping (rules §0): **Validation** — the teacher's expected result is the oracle. The
whole IR is compiled (``compile_dag.compile_ir``, the one compiler) and dry-run end to end on
the sample rows through the SAME executor path as every skill test (``dryrun``); the terminal
frame is compared with the expected table by the platform's keyed-tolerant diff
(``services.api._intake_golden.compute_golden_diff``, imported lazily like
``_intake_from_example_verify``). Nothing here calls a model, reads a chat or does I/O.

Verdict (``TeachSkillLoopExamResult``):

* ``pass`` ⇔ 100 % match, no missing / extra row, no differing cell, every expected column
  present in the actual result, no key error.
* ``key_error`` ⇔ the two tables cannot be keyed: no key named (the question
  :data:`KEY_QUESTION`), a key column absent on a side, or a key that does not identify one
  row (duplicates) — never a silent 0 / 100 %.
* ``fail`` otherwise. An expected column the actual result does not carry is a named failure
  (``missing_columns`` of the result), not a skipped column: the diff only compares shared
  columns, so the actual frame is padded with empty cells for those columns (each expected
  value then shows as a differing cell) and the verdict is ``fail`` whatever the match %.

Suspects (deterministic lineage on the dry-run frames, by skill letter): a differing cell ⇒
the nearest skill upstream of the terminal frame where that value first appears in that
column; an expected column missing ⇒ the skill producing the terminal frame (or the Output
when its column projection dropped it); a missing row ⇒ the skill whose input still had the
key and whose output lost it; an extra row ⇒ the nearest row rule (``clean``) on the key's
path that removed rows, else the skill that introduced the key.

Refusals (:class:`ExamRefused`, mapped to HTTP by the caller): ``IR_UNGROUNDED`` (a value leaf
without evidence — D-34, the caller's ``field_grounding.audit`` count), a DAG that does not
run end to end (pending node, failing / row-less node), more than one terminal output.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import pandas as pd

from ...text_utils import alnum_key_vi
from ..trial_graph import is_pending_node
from . import metrics as ir_metrics
from .assemble import upgrade_ir
from .compile_dag import CompiledDag, compile_ir, report_frame
from .derive import derive_ir
from .dryrun import FullDryRun, dry_run_full
from .enums import SKILL_SECTIONS, ExamVerdict, LessonErrorCode
from .ground_columns import source_frames

#: Exact comparison (D-27: tolerance 0 unless declared); the epsilon only absorbs float
#: representation (``0.1 + 0.2``), never a business tolerance.
EXACT_TOLERANCE = 1e-9
#: Asked when the teacher named no key column, or the key does not identify one row (R-23).
KEY_QUESTION = "Cột nào xác định một dòng?"
#: Asked when an expected column is a label of the Output no column of the last step answers
#: while that step still carries columns the reconcile named (AD-ORCH-3) — never a guess.
COLUMN_QUESTION = ("Cột {labels} trong kết quả mong đợi ứng với cột nào của bước cuối? "
                   "(bước cuối có: {columns})")
#: Refusal codes (Python-side; the caller maps them to its HTTP problem).
DAG_NOT_RUNNABLE = "EXAM_DAG_NOT_RUNNABLE"
OUTPUT_AMBIGUOUS = "EXAM_OUTPUT_AMBIGUOUS"


class ExamRefused(Exception):
    """The exam cannot be graded (no verdict, no metric)."""

    def __init__(self, code: str, detail: str, element_ids: Sequence[str] = ()) -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail, self.element_ids = code, detail, tuple(element_ids)


@dataclass(frozen=True)
class ExamOutcome:
    """``result`` = the contract ``TeachSkillLoopExamResult``; the rest is for the caller."""

    result: dict[str, Any]
    missing_columns: tuple[str, ...]
    question: str | None
    terminal: str


# ── digest ──────────────────────────────────────────────────────────────────────────────

def ir_digest(ir: Mapping[str, Any]) -> str:
    """``sha256`` of the canonical JSON of the IR (read as 2.1) without ``review`` (D-22)."""
    doc = upgrade_ir(ir)
    for section in SKILL_SECTIONS:
        for el in doc.get(section) or []:
            if isinstance(el, dict):
                el.pop("review", None)
    blob = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _golden() -> Any:
    from services.api import _intake_golden  # lazy runtime → api (as _intake_full_validate)

    return _intake_golden


# ── the run ─────────────────────────────────────────────────────────────────────────────

class _Lineage:
    """Element frames of one full dry run + the IR reference graph between elements."""

    def __init__(self, ir: Mapping[str, Any], run: FullDryRun) -> None:
        self.ir, self.frames = ir, run.frames
        self.deps: dict[str, list[str]] = {}
        self.letters: dict[str, str] = {}
        self.kinds: dict[str, str] = {}
        for section in SKILL_SECTIONS:
            for el in ir.get(section) or []:
                if isinstance(el, Mapping) and isinstance(el.get("id"), str):
                    deps = el.get("inputs") if section == "steps" else [el.get("input")] \
                        if section == "outputs" else []
                    self.deps[el["id"]] = [str(d) for d in deps or [] if d]
                    self.kinds[el["id"]] = str(el.get("kind") or section)
                    if isinstance(el.get("letter"), str):
                        self.letters[el["id"]] = el["letter"]

    def inputs(self, eid: str) -> list[str]:
        return [i for i in self.deps.get(eid, []) if i in self.frames]

    # value-level helpers
    def _values(self, eid: str, col: str) -> set[Any] | None:
        frame = self.frames.get(eid)
        real = _resolve(col, frame)
        return None if real is None else {_cell(v) for v in frame[real].tolist()}

    def _keys(self, eid: str, keys: Sequence[str]) -> set[tuple] | None:
        frame = self.frames.get(eid)
        real = [_resolve(k, frame) for k in keys]
        if frame is None or any(r is None for r in real):
            return None
        return {tuple(_cell(v) for v in row) for row in frame[real].itertuples(index=False)}

    def value_writer(self, eid: str, col: str, value: Any) -> str:
        """The nearest element (from ``eid`` upward) where ``value`` first appears in ``col``."""
        for i in self.inputs(eid):
            vals = self._values(i, col)
            if vals is not None and value in vals:
                return self.value_writer(i, col, value)
        return eid

    def dropper(self, eid: str, keys: Sequence[str], key: tuple) -> str | None:
        """The element whose input had ``key`` and whose output lost it (``eid`` lacks it)."""
        ins = self.inputs(eid)
        if any(key in (self._keys(i, keys) or ()) for i in ins):
            return eid
        for i in ins:
            found = self.dropper(i, keys, key)
            if found:
                return found
        return None

    def key_path(self, eid: str, keys: Sequence[str], key: tuple) -> list[str]:
        """``eid`` → … → the element that introduced ``key`` (each member holds it)."""
        for i in self.inputs(eid):
            if key in (self._keys(i, keys) or ()):
                return [eid, *self.key_path(i, keys, key)]
        return [eid]

    def drops_rows(self, eid: str) -> bool:
        """A row rule (``clean``) that removed rows on the sample — the skill that should
        have removed an extra row (an aggregate / join reshapes rows, it does not filter)."""
        ins = self.inputs(eid)
        return self.kinds.get(eid) == "clean" and bool(ins) and \
            len(self.frames[eid]) < sum(len(self.frames[i]) for i in ins)


def _cell(value: Any) -> Any:
    norm = _golden()._norm_cell(value)
    return round(norm, 9) if isinstance(norm, float) else norm


def _resolve(col: str, frame: pd.DataFrame | None) -> str | None:
    if frame is None:
        return None
    return _golden()._resolve_keys([col], [str(c) for c in frame.columns])[0]


def _full_run(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]],
              run_clock: dict) -> tuple[dict[str, Any], FullDryRun, CompiledDag]:
    completed = derive_ir(ir, samples).ir
    frames = source_frames(completed, samples)
    dag = compile_ir(completed, frames)
    pending = [str(n.get("ir_element") or (n.get("data") or {}).get("ir_element") or n["id"])
               for n in dag.nodes if is_pending_node(n)]
    if pending:
        raise ExamRefused(DAG_NOT_RUNNABLE, "pending skills", list(dict.fromkeys(pending)))
    run = dry_run_full(dag, completed, frames, run_clock=run_clock)
    checks = run.run.checks
    bad = [nid for nid, c in checks.items() if c.result != "pass"]
    if bad:
        detail = "; ".join(f"{nid}: {checks[nid].result}" for nid in bad)
        raise ExamRefused(DAG_NOT_RUNNABLE, detail,
                          [run.node_elements.get(n) or n for n in bad])
    return completed, run, dag


def _terminal(ir: Mapping[str, Any], lineage: _Lineage, output_id: str | None
              ) -> tuple[str, Mapping[str, Any] | None]:
    """``(element whose frame is graded, the Output element or None)`` (D-27)."""
    outs = [o for o in ir.get("outputs") or [] if isinstance(o, Mapping)]
    if output_id is not None:
        outs = [o for o in outs if o.get("id") == output_id]
        if not outs:
            raise ExamRefused(OUTPUT_AMBIGUOUS, f"unknown output {output_id!r}")
    if len(outs) > 1:
        raise ExamRefused(OUTPUT_AMBIGUOUS, "several outputs; name the one to grade",
                          [str(o["id"]) for o in outs])
    if outs:
        return str(outs[0].get("input")), outs[0]
    used = {d for ds in lineage.deps.values() for d in ds}
    ends = [e for e in lineage.frames if e not in used]
    if len(ends) != 1:
        raise ExamRefused(OUTPUT_AMBIGUOUS, "the process has no single last step", ends)
    return ends[0], None


# ── grading ─────────────────────────────────────────────────────────────────────────────

def _expected_frame(expected: Mapping[str, Any] | pd.DataFrame | None) -> pd.DataFrame | None:
    if isinstance(expected, pd.DataFrame):
        return expected
    if not isinstance(expected, Mapping) or not expected.get("columns"):
        return None
    cols = [str(c) for c in expected["columns"]]
    rows = [list(r)[:len(cols)] + [None] * (len(cols) - len(r)) for r in expected.get("rows") or []]
    return pd.DataFrame(rows, columns=cols)


def _grounding(grounding: Mapping[str, Any]) -> dict[str, int]:
    value_leaves, ungrounded = grounding.get("value_leaves"), grounding.get("ungrounded")
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0
               for v in (value_leaves, ungrounded)):
        raise ValueError("grounding must be {value_leaves: int>=0, ungrounded: int>=0}")
    if ungrounded:
        raise ExamRefused(LessonErrorCode.IR_UNGROUNDED.value,
                          f"{ungrounded} value leaf(s) without evidence")
    return {"value_leaves": value_leaves, "ungrounded": 0}


def _base(digest: str, grounding: dict[str, int], keys: list[str]) -> dict[str, Any]:
    return {"result": ExamVerdict.KEY_ERROR.value, "ir_digest": digest, "match_pct": None,
            "missing": [], "extra": [], "value_differs": [], "suspects": [], "keys": keys,
            "truncated": False, "grounding": grounding}


def _suspects(lineage: _Lineage, terminal: str, output: Mapping[str, Any] | None,
              actual: pd.DataFrame, diff: Mapping[str, Any], keys: list[str],
              missing_cols: Sequence[str]) -> list[str]:
    eids: list[str] = []
    for col in missing_cols:
        in_stream = _resolve(col, lineage.frames.get(terminal)) is not None
        eids.append(str(output["id"]) if output is not None and in_stream else terminal)
    missing_norm = {alnum_key_vi(c) for c in missing_cols}
    real_keys = [_resolve(k, actual) for k in keys]
    by_key = {tuple(_cell(v) for v in row[real_keys]): row for _, row in actual.iterrows()}
    for item in diff.get("value_differs") or []:
        if alnum_key_vi(item["col"]) in missing_norm:
            continue
        row = by_key.get(tuple(_cell(item["key"].get(k)) for k in keys))
        real = _resolve(item["col"], actual)
        value = _cell(row[real]) if row is not None and real is not None else None
        eids.append(lineage.value_writer(terminal, item["col"], value))
    for item in diff.get("missing") or []:
        key = tuple(_cell(item.get(k)) for k in keys)
        found = lineage.dropper(terminal, keys, key)
        eids.append(found or lineage.value_writer(terminal, keys[0], key[0]))
    for item in diff.get("extra") or []:
        path = lineage.key_path(terminal, keys, tuple(_cell(item.get(k)) for k in keys))
        dropping = [e for e in path if lineage.drops_rows(e)]
        eids.append(dropping[0] if dropping else path[-1])
    order = {eid: i for i, eid in enumerate(lineage.letters)}
    picked = sorted({e for e in eids if e in lineage.letters}, key=lambda e: order[e])
    return [lineage.letters[e] for e in picked]


def grade(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]],
          expected: Mapping[str, Any] | pd.DataFrame | None, *, keys: Sequence[str] | None,
          grounding: Mapping[str, Any], run_clock: dict, output_id: str | None = None,
          tolerance: float | None = None) -> ExamOutcome:
    """Run the final exam of ``ir`` on the session ``samples`` (``[{file, columns, rows}]``)
    against ``expected`` (``{columns, rows}`` read from the teacher's upload) keyed by the
    teacher's ``keys``. ``grounding`` = ``field_grounding.audit`` counts of this IR (D-34);
    ``tolerance`` = a numeric tolerance the IR declares (default exact). Raises
    :class:`ExamRefused` when the exam cannot be graded."""
    ir = upgrade_ir(ir)
    digest, ground = ir_digest(ir), _grounding(grounding)
    completed, run, dag = _full_run(ir, samples, run_clock)
    lineage = _Lineage(completed, run)
    terminal, output = _terminal(completed, lineage, output_id)
    key_list = [str(k).strip() for k in keys or [] if str(k).strip()]
    result = _base(digest, ground, key_list)
    actual = lineage.frames.get(terminal)
    stream_cols = [] if actual is None else [str(c) for c in actual.columns]
    if actual is not None and output is not None:  # what the report writes (AD-ORCH-3)
        actual = report_frame(dag, str(output["id"]), actual)
    if not key_list:
        result["key_error"] = KEY_QUESTION
        return _done(result, (), KEY_QUESTION, terminal)
    exp = _expected_frame(expected)
    missing_cols: list[str] = []
    if actual is not None and exp is not None:
        have = {alnum_key_vi(str(c)) for c in actual.columns}
        key_norm = {alnum_key_vi(k) for k in key_list}
        missing_cols = [str(c) for c in exp.columns
                        if alnum_key_vi(str(c)) not in have | key_norm]
        unmapped = {alnum_key_vi(c) for c in dag.unmapped_columns.get(
            str((output or {}).get("id")), [])}
        asked = [c for c in missing_cols if alnum_key_vi(c) in unmapped]
        if asked:  # which executor column is which: asked, graded only once answered
            question = COLUMN_QUESTION.format(labels=", ".join(f"«{c}»" for c in asked),
                                              columns=", ".join(stream_cols))
            result.update(result=ExamVerdict.FAIL.value, suspects=[
                lineage.letters[e] for e in (str(output["id"]),) if e in lineage.letters])
            return _done(result, tuple(missing_cols), question, terminal)
        actual = actual.assign(**{c: None for c in missing_cols})
    diff = _golden().compute_golden_diff(
        actual, exp, keys=key_list,
        tolerance=EXACT_TOLERANCE if tolerance is None else max(float(tolerance), 0.0))
    if diff.get("key_error") or diff.get("key_warning"):
        result["key_error"] = str(diff.get("key_error") or diff["key_warning"])
        question = None if diff.get("key_error") else KEY_QUESTION
        return _done(result, tuple(missing_cols), question, terminal)
    # a sample the lesson ran on only in part (sample_rows.SAMPLE_MAX_ROWS) cannot prove the
    # whole expected table: stated as truncated and never a pass (AD-ORCH-4)
    cut = any(isinstance(s, Mapping) and s.get("truncated") for s in samples)
    passed = (diff["match_pct"] == 100.0 and not missing_cols and not diff["truncated"]
              and not cut and not (diff["missing"] or diff["extra"] or diff["value_differs"]))
    result.update(
        result=(ExamVerdict.PASS if passed else ExamVerdict.FAIL).value,
        match_pct=diff["match_pct"], missing=diff["missing"], extra=diff["extra"],
        value_differs=diff["value_differs"], truncated=bool(diff["truncated"]) or cut,
        suspects=[] if passed else _suspects(lineage, terminal, output, actual, diff,
                                             key_list, missing_cols))
    return _done(result, tuple(missing_cols), None, terminal)


def _done(result: dict[str, Any], missing_cols: tuple[str, ...], question: str | None,
          terminal: str) -> ExamOutcome:
    result["missing_columns"] = list(missing_cols)  # named in the result too (AD-X6-1)
    ir_metrics.record_exam(result["result"])
    return ExamOutcome(result, missing_cols, question, terminal)


__all__ = ["COLUMN_QUESTION", "DAG_NOT_RUNNABLE", "EXACT_TOLERANCE", "KEY_QUESTION",
           "OUTPUT_AMBIGUOUS", "ExamOutcome", "ExamRefused", "grade", "ir_digest"]
