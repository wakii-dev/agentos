"""Skill tests of the teaching loop (spec teach-compose-v2 R-18, R-19, D-21, D-22).

Harness mapping (rules §0): **Validation**. The whole IR is compiled once
(``compile_dag.compile_ir``, the one compiler) and each skill's node runs through the executor
(``trial_runner._run_contract_trial``, the dry-run path) on its input frames: a source's sample
rows, else the upstream skill's test output (R-18). The VERDICT comes from the run on the plain
frames — production semantics. The reasons come from a second run on frames carrying the
hidden ``__row`` (:mod:`.explain`); the hidden column must be transparent (the same visible
output) and the reasons must reproduce the executor, else ``explain_mismatch`` (fail-loud,
not lockable). This is e6 Q2 decided at the root: a hidden explanation column may never
change a verdict, and a step it would change is never explained (R-19) — whatever the op
(``dedupe`` without keys, a join of > 3 inputs, any later one).

Digests (D-22): ``input_digest`` = sha256 of the plain input frames; ``test_digest`` =
sha256(element_digest ‖ input_digest ‖ run_clock). Source = the sample rows (``source_row``),
Output = the upstream test output as its report writes it (the person's column labels,
``output_row``), Notification = nothing sent, its ``Kênh | Người nhận`` after policy (D-21). Split from :mod:`.skill_loop` for the 500-LOC budget (AD-L7-1). No
model, no I/O, no metric (the door that runs a test records it).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from typing import Any, Mapping

import pandas as pd

from services.notifications.channels import CHANNEL_PHRASES
from ...operations.base import OperationError
from ..teach_rule_check import RULE_KINDS, _affected
from ..trial_graph import is_pending_node
from ..trial_runner import _run_contract_trial
from . import explain, lesson_state, verbalize
from .assemble import skill_order, upgrade_ir
from .compile_dag import compile_ir, notification_recipients, report_frame
from .derive import derive_ir
from .enums import SKILL_SECTIONS, SkillTestResult
from .ground_columns import source_frames

@dataclass
class SkillRun:
    result: str
    test_digest: str
    rows_before: int = 0
    rows_after: int = 0
    table: explain.Explained | None = None
    plain: pd.DataFrame | None = None       # output on the plain frames (verdict)
    marked: pd.DataFrame | None = None      # output on the __row frames (reasons)
    cut: bool = False                       # ran on the first rows of a longer sample

    def view(self) -> dict[str, Any]:
        table = self.table or explain.Explained([], [], False)
        return {"result": self.result, "test_digest": self.test_digest,
                "rows_before": self.rows_before, "rows_after": self.rows_after,
                "truncated": table.truncated or self.cut, "table": table.table()}


def _sha(*parts: Any) -> str:
    blob = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _grid(frame: pd.DataFrame) -> list[Any]:
    cols = [c for c in frame.columns if not str(c).startswith(explain.ROW)]
    body = frame[cols].astype(object).where(frame[cols].notna(), None)
    return [list(map(str, cols)), body.values.tolist()]


def _frame(data: Mapping[str, Any] | None) -> pd.DataFrame | None:
    cols = [str(c) for c in (data or {}).get("columns") or []]
    rows = [list(r)[:len(cols)] + [None] * (len(cols) - len(r)) for r in
            (data or {}).get("rows") or [] if isinstance(r, (list, tuple))]
    return pd.DataFrame(rows, columns=cols) if cols and rows else None


class _Bench:
    def __init__(self, ir: Mapping[str, Any], samples: list[dict[str, Any]], clock: dict) -> None:
        completed = derive_ir(ir, samples).ir  # the same completion compose compiles
        self.ir, self.clock, self.lesson = upgrade_ir(completed), clock, skills_of(ir)
        self.frames = source_frames(completed, samples)
        self.samples = {str(s.get("file")): s for s in samples if isinstance(s, Mapping)}
        dag = self.dag = compile_ir(completed, self.frames)
        self.specs = {str(s["skill_id"]): s for s in dag.skill_specs}
        self.nodes = {str(n["id"]): n for n in dag.nodes}
        self.done: dict[str, SkillRun] = {}

    def digest(self, eid: str, el: Mapping[str, Any], inputs: list[pd.DataFrame]) -> str:
        """test_digest over the LESSON element (the one a lock pins), D-22."""
        own = self.lesson.get(eid, ("", el))[1]
        return _sha(lesson_state.element_digest(own), [_grid(f) for f in inputs], self.clock)

    def run(self, eid: str) -> SkillRun:
        if eid not in self.done:
            section, el = skills_of(self.ir)[eid]
            self.done[eid] = getattr(self, section)(eid, el)
        return self.done[eid]

    def _held(self, eid: str, el: Mapping[str, Any], deps: list[str]) -> SkillRun | None:
        """Upstream without a frame ⇒ this skill cannot run: pending, else no rows."""
        ups = [self.run(d) for d in deps if d in skills_of(self.ir)]
        if all(u.plain is not None for u in ups):
            return None
        held = any(u.result == SkillTestResult.PENDING.value for u in ups)
        return SkillRun(SkillTestResult.PENDING.value if held else SkillTestResult.NO_ROWS.value,
                        self.digest(eid, el, []), cut=any(u.cut for u in ups))

    def sources(self, eid: str, el: Mapping[str, Any]) -> SkillRun:
        """The sample as tested: ``rows_before`` = rows of the uploaded file, ``rows_after`` =
        rows the lesson runs on; a cut sample is ``truncated`` (AD-ORCH-4, never silent)."""
        frame = _frame(self.frames.get(eid))
        if frame is None:
            return SkillRun(SkillTestResult.NO_ROWS.value, self.digest(eid, el, []))
        sample = self.samples.get(str(el.get("sample_file") or "")) or {}
        total = sample.get("total_rows")
        marked = explain.attach_row_ids(frame)
        return SkillRun(SkillTestResult.PASS.value, self.digest(eid, el, [frame]),
                        total if isinstance(total, int) else len(frame), len(frame),
                        explain.explain_rows(marked, "source_row"), frame, marked,
                        bool(sample.get("truncated")))

    def steps(self, eid: str, el: Mapping[str, Any]) -> SkillRun:
        deps = [str(d) for d in el.get("inputs") or []]
        if (unit := self.dag.folded.get(eid)) is not None:  # its node IS the unit's (K1)
            up = self.run(unit)
            return replace(up, test_digest=self.digest(eid, el, [] if up.plain is None
                                                       else [up.plain]))
        node, spec = self.nodes.get(eid), self.specs.get(eid)
        if node is None or spec is None or is_pending_node(node):
            return SkillRun(SkillTestResult.PENDING.value, self.digest(eid, el, []))
        if (held := self._held(eid, el, deps)) is not None:
            return held
        names = [str(i["name"]) for i in spec.get("inputs") or []]
        plain = {n: self.run(d).plain for n, d in zip(names, deps)}
        marked = {n: explain.row_input(self.run(d).marked) for n, d in zip(names, deps)}
        run = SkillRun(SkillTestResult.FAIL.value, self.digest(eid, el, list(plain.values())),
                       sum(len(f) for f in plain.values()),
                       cut=any(self.run(d).cut for d in deps if d in skills_of(self.ir)))
        out_name = str((spec.get("outputs") or [{}])[0].get("name") or "")
        sim = _run_contract_trial(dict(spec), dict(plain), run_clock=self.clock)
        out = (sim.get("outputs") or {}).get(out_name)
        if sim.get("status") not in ("pass", "fail") or not isinstance(out, pd.DataFrame):
            return run
        run.plain, run.rows_after = out, len(out)
        rule_step = len(plain) == 1 and all(str(op.get("kind")) in RULE_KINDS
                                            for op in spec.get("operations") or [])
        if sim.get("status") == "fail" or (rule_step and out.empty):
            verdict = SkillTestResult.FAIL.value
        elif rule_step and not _affected(next(iter(plain.values())), out)[1]:
            verdict = SkillTestResult.NO_EFFECT.value
        else:
            verdict = SkillTestResult.PASS.value
        sim2 = _run_contract_trial(dict(spec), dict(marked), run_clock=self.clock)
        run.marked = (sim2.get("outputs") or {}).get(out_name)
        labels = {n: verbalize.skill_name(*skills_of(self.ir)[d]) for n, d in zip(names, deps)}
        if isinstance(run.marked, pd.DataFrame):
            run.table = explain.explain_step(el, spec, marked, run.marked, run_clock=self.clock,
                                             labels=labels)
        clear = run.table is not None and not run.table.mismatch \
            and _grid(run.marked) == _grid(out)
        if not clear:  # reasons withheld: the table is the REAL output by position (R-19)
            detail = run.table.detail if run.table is not None and run.table.mismatch \
                else "the hidden row column changed the executor's result"
            run.marked = explain.row_input(out)
            base = explain.explain_rows(run.marked, "output_row")
            run.table = explain.Explained(base.columns, [{**r, "reasons": []} for r in base.rows],
                                          base.truncated, True, detail)
        run.result = verdict if clear or verdict == SkillTestResult.FAIL.value \
            else SkillTestResult.EXPLAIN_MISMATCH.value
        return run

    def outputs(self, eid: str, el: Mapping[str, Any]) -> SkillRun:
        dep = str(el.get("input") or "")
        if (held := self._held(eid, el, [dep])) is not None:
            return held
        up = self.run(dep)
        try:
            plain = report_frame(self.dag, eid, up.plain)  # the report's own projection
        except OperationError:  # the report would fail on this frame too: fail, named
            return SkillRun(SkillTestResult.FAIL.value, self.digest(eid, el, [up.plain]),
                            len(up.plain), cut=up.cut)
        marked = plain.assign(**{explain.ROW: explain.row_input(up.marked)[explain.ROW].values})
        return SkillRun(SkillTestResult.PASS.value if len(up.plain) else
                        SkillTestResult.NO_ROWS.value, self.digest(eid, el, [up.plain]),
                        len(up.plain), len(up.plain), explain.explain_rows(marked, "output_row"),
                        plain, marked, up.cut)

    def notifications(self, eid: str, el: Mapping[str, Any]) -> SkillRun:
        """Nothing is sent (D-21): the table lists channel + recipients after policy, the
        same reading the compiled notify sends to (AD-ORCH-2)."""
        dep = str(el.get("after") or "")
        up = self.run(dep).plain if dep in skills_of(self.ir) else None
        channel = str(el.get("channel") or "")
        table = explain.explain_notification(
            (CHANNEL_PHRASES.get(channel) or (channel,))[0], notification_recipients(el))
        return SkillRun(SkillTestResult.PASS.value,
                        self.digest(eid, el, [up] if up is not None else []), 0,
                        len(table.rows), table)


def skills_of(ir: Mapping[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
    return {el["id"]: (section, el) for section in SKILL_SECTIONS for el in ir.get(section) or []
            if isinstance(el, dict) and isinstance(el.get("id"), str)}


def run_tests(ir: Mapping[str, Any], samples: list[dict[str, Any]], clock: dict
              ) -> dict[str, SkillRun]:
    """The skill test of every skill of ``ir`` (read as 2.1), in proposal order."""
    ir = upgrade_ir(ir)
    bench = _Bench(ir, samples, clock)
    return {eid: bench.run(eid) for eid in skill_order(ir)}


__all__ = ["SkillRun", "run_tests", "skills_of"]
