"""Per-row reasons of one skill test, from the executor's own evaluation (spec
teach-compose-v2 R-18, R-19, D-23).

Harness mapping (rules §0): **Validation**. Each condition leaf / expression of the Rule IR
is lowered by the SAME compiler (:mod:`.compile_rules`) and run through the SAME executor path
as the skill test (``_run_contract_trial`` → ``conditions_mask`` / ``expr_engine``), so every
operand value is one the executor computed. The reasons are RECONCILED with the executor
(``đối chiếu``): leaves combined keep exactly its rows; dedupe / group / join / reconcile
reproduce its rows and ``_match``; the step replayed row step by row step equals the real
output. Any difference ⇒ ``mismatch`` (``explain_mismatch``): no reason, not lockable.
Rows carry the hidden :data:`ROW` (1-based sample row); join / reconcile suffix it per side
(the row origins); a created row is numbered by its position. No LLM, no I/O, no metric
(the caller records the test result once); copy lives in :mod:`.explain_copy`.
"""
from __future__ import annotations

from typing import Any, Iterator, Mapping, Sequence

import pandas as pd

from ..trial_runner import _run_contract_trial
from . import explain_copy as copy
from .compile_rules import RuleNotCompilable, Schema, _cast_rules, _Lowerer, _lower_step, \
    _row_filter, schema_from_sample
from .explain_fanin import FanInMixin
from .explain_frame import _ADDED, _CHANGED, _DROPPED, _IN, _KEPT, _OUT, _TRACK, _VALUE, \
    EXPLAIN_MAX_ROWS, ROW, Explained, ExplainError, _canon, _cell, _Entry, _Mismatch, \
    _reason, _tracks, _visible, attach_row_ids, row_input



def _leaves(c: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    kids = c.get("and") or c.get("or") or ([c["not"]] if "not" in c else None)
    yield from ((x for k in kids for x in _leaves(k)) if kids else [c])


def _cols(e: Any) -> list[str]:
    if isinstance(e, list):
        return list(dict.fromkeys(c for x in e for c in _cols(x)))
    if not isinstance(e, Mapping):
        return []
    return list(dict.fromkeys(([str(e["col"])] if "col" in e else [])
                              + [c for v in e.values() for c in _cols(v)]))


class _Explainer(FanInMixin):
    def __init__(self, step: Mapping[str, Any], spec: Mapping[str, Any],
                 inputs: Mapping[str, pd.DataFrame], run_clock: dict,
                 labels: Mapping[str, str]) -> None:
        self.step, self.spec, self.inputs, self.clock, self.labels = \
            step, spec, inputs, run_clock, labels
        self.money = copy.currency_amounts(ev.get("quote") for ev in step.get("evidence") or []
                                           if isinstance(ev, Mapping))
        self.live: dict[int, _Entry] = {}
        self.gone: list[_Entry] = []
        self.rowno: dict[int, int] = {}  # stream id → teacher row number, before each step
        self.created, self._next = False, 0

    # ── executor ────────────────────────────────────────────────────────────────────
    def _run(self, ops: list[dict[str, Any]], inputs: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
        mini = {**{k: v for k, v in self.spec.items()
                   if k not in ("operations", "inputs", "outputs", "acceptance_criteria")},
                "inputs": [{"name": n, "type": "table", "source": "skill"} for n in inputs],
                "operations": ops, "outputs": [{"name": _OUT, "type": "table"}],
                "acceptance_criteria": []}
        sim = _run_contract_trial(mini, dict(inputs), run_clock=self.clock)
        out = (sim.get("outputs") or {}).get(_OUT)
        if sim.get("status") not in ("pass", "fail") or not isinstance(out, pd.DataFrame):
            raise _Mismatch(f"executor: {str(sim.get('output_summary') or '')[:200]}")
        return out.reset_index(drop=True)

    def _apply(self, ops: list[tuple[str, Any]], frame: pd.DataFrame) -> pd.DataFrame:
        chain = [{"id": f"op_explain_{i}", "kind": k, "params": p,
                  "input_ref": f"op_explain_{i - 1}" if i else _IN} for i, (k, p) in enumerate(ops)]
        return self._run(chain, {_IN: frame})

    def _ids(self, frame: pd.DataFrame) -> pd.DataFrame:
        self._next += len(frame)
        return frame.assign(**{_TRACK: range(self._next - len(frame), self._next)})

    def _drop(self, t: int, frame: pd.DataFrame) -> None:
        e = self.live.pop(t)
        at = _tracks(frame).index(t)
        e.outcome, e.cells = _DROPPED, {c: frame.iloc[at][c] for c in _visible(frame)}
        self.gone.append(e)

    def _rows(self, tracks: set[int]) -> list[int]:
        return sorted(self.rowno.get(t, -1) for t in tracks)

    # ── rule row steps ──────────────────────────────────────────────────────────────
    def _operand(self, e: Mapping[str, Any], schema: Schema, cur: pd.DataFrame) -> dict[int, Any]:
        if "col" in e:
            return dict(zip(_tracks(cur), cur[str(e["col"])]))
        if "lit" in e:
            return {t: e["lit"] for t in _tracks(cur)}
        low = _Lowerer(schema.copy())
        body = low.expr(e)
        rules = [*_cast_rules(low), {"type": "derive", "field": _VALUE, "value": f"expr: {body}"}]
        out = self._apply([("transform", {"rules": rules})], cur)
        return dict(zip(_tracks(out), out[_VALUE]))

    def _filter(self, kind: str, cond: Mapping[str, Any], schema: Schema, cur: pd.DataFrame,
                nxt: pd.DataFrame) -> None:
        leaves = list(_leaves(cond))
        idx = {id(leaf): i for i, leaf in enumerate(leaves)}
        truth, operands = [], []
        for leaf in leaves:  # each leaf alone, through the compiler + executor
            low = _Lowerer(schema.copy())
            rule = _row_filter("keep_rows", leaf, low)
            kept = set(_tracks(self._apply([("transform", {"rules": [*_cast_rules(low), rule]})],
                                           cur)))
            truth.append({t: t in kept for t in _tracks(cur)})
            operands.append({s: self._operand(leaf[s], schema, cur)
                             for s in (("left", "right") if "cmp" in leaf else ("arg",))})

        def value(n: Mapping[str, Any], t: int) -> bool:
            if "and" in n or "or" in n:
                return (all if "and" in n else any)(value(x, t) for x in n.get("and") or n["or"])
            return not value(n["not"], t) if "not" in n else truth[idx[id(n)]][t]

        def why(n: Mapping[str, Any], t: int) -> list[int]:
            if "not" in n:
                return why(n["not"], t)
            key = "and" if "and" in n else "or" if "or" in n else None
            if key is None:
                return [idx[id(n)]]
            v = value(n, t)
            parts = n[key] if v == (key == "and") else [x for x in n[key] if value(x, t) == v]
            return [i for x in (parts[:1] if key == "and" and not v else parts) for i in why(x, t)]

        expected = {t for t in _tracks(cur) if value(cond, t) == (kind == "keep_rows")}
        actual = set(_tracks(nxt))
        if expected != actual:
            raise _Mismatch(f"lọc: executor giữ dòng {self._rows(actual)}, các điều kiện cho "
                            f"{self._rows(expected)}")
        for t in _tracks(cur):
            for i in why(cond, t):
                self.live[t].reasons.append(self._leaf_reason(leaves[i], operands[i],
                                                              truth[i][t], t, t in actual))
            if t not in actual:
                self._drop(t, cur)

    def _leaf_reason(self, leaf: Mapping[str, Any], ops: Mapping[str, dict[int, Any]],
                     holds: bool, t: int, kept: bool) -> dict[str, Any]:
        base = {"row": self.rowno[t], "kept": kept, "holds": holds}
        if "test" in leaf:
            return _reason("filter_test", {**base, "test": leaf["test"], "arg": ops["arg"][t],
                                           "arg_name": copy.operand_label(leaf["arg"])})
        money = any(isinstance(x, (int, float)) and not isinstance(x, bool)
                    and float(x) in self.money
                    for x in (leaf[s]["lit"] for s in ("left", "right") if "lit" in leaf[s]))
        return _reason("filter_cmp", {
            **base, "op": leaf["cmp"], "left": ops["left"][t], "right": ops["right"][t],
            "left_name": copy.operand_label(leaf["left"]),
            "right_name": copy.operand_label(leaf["right"]),
            "unit": copy.CURRENCY_SUFFIX if money else None})

    def _rowwise(self, what: str, cur: pd.DataFrame, nxt: pd.DataFrame) -> list[int]:
        if _tracks(cur) != _tracks(nxt):
            raise _Mismatch(f"{what}: executor đổi tập dòng")
        return _tracks(nxt)

    def _derive(self, body: Mapping[str, Any], cur: pd.DataFrame, nxt: pd.DataFrame) -> None:
        target, expr = str(body["as"]), body["expr"]
        for i, t in enumerate(self._rowwise("tính cột", cur, nxt)):
            ins = {c: cur.iloc[i][c] for c in _cols(expr)}
            result = nxt.iloc[i][target]
            self.live[t].reasons.append(_reason("derived", {
                "row": self.rowno[t], "field": target, "result": result,
                "formula": copy.expr_text(expr, {c: _cell(v) for c, v in ins.items()}),
                **{f"in:{c}": v for c, v in ins.items()}}))
            if target not in cur.columns or _canon(cur.iloc[i][target]) != _canon(result):
                self.live[t].outcome = _CHANGED if self.live[t].outcome == _KEPT \
                    else self.live[t].outcome

    def _columns_step(self, kind: str, body: Any, cur: pd.DataFrame, nxt: pd.DataFrame) -> None:
        for i, t in enumerate(self._rowwise(kind, cur, nxt)):
            e, row = self.live[t], self.rowno[t]
            if kind == "rename":
                e.reasons.append(_reason("renamed", {"row": row, "from": [p["from"] for p in body],
                                                     "to": [p["to"] for p in body]}))
                continue
            column = str(body["column"])
            before, after = cur.iloc[i][column], nxt.iloc[i][str(body.get("as") or column)]
            same = _canon(before) == _canon(after)
            e.reasons.append(_reason("unchanged", {"row": row, "column": column, "value": before})
                             if same else _reason("normalized", {
                                 "row": row, "column": column, "before": before, "after": after}))
            e.outcome = _CHANGED if not same and e.outcome == _KEPT else e.outcome

    def _select(self, cols: list[str], cur: pd.DataFrame, nxt: pd.DataFrame) -> pd.DataFrame:
        if len(cur) != len(nxt):
            raise _Mismatch("chọn cột: executor đổi số dòng")
        nxt = nxt.assign(**{_TRACK: cur[_TRACK].to_numpy()})
        dropped = [c for c in _visible(cur) if c not in cols]
        for t in _tracks(nxt):
            self.live[t].reasons.append(_reason("columns_selected", {
                "row": self.rowno[t], "columns": cols, "dropped": dropped}))
        return nxt

    def _groups(self, cur: pd.DataFrame, keys: list[str]) -> dict[tuple, list[int]]:
        groups: dict[tuple, list[int]] = {}
        for i, t in enumerate(_tracks(cur)):
            groups.setdefault(tuple(_canon(cur.iloc[i][k]) for k in keys), []).append(t)
        return groups

    def _dedupe(self, params: Mapping[str, Any], cur: pd.DataFrame, nxt: pd.DataFrame) -> None:
        keys = list(params.get("key") or _visible(cur))
        groups = self._groups(cur, keys)
        keep = {k: ts[-1 if params.get("strategy") == "keep_last" else 0]
                for k, ts in groups.items()}
        if set(keep.values()) != set(_tracks(nxt)):
            raise _Mismatch(f"bỏ trùng: executor giữ dòng {self._rows(set(_tracks(nxt)))}, "
                            f"khoá cho {self._rows(set(keep.values()))}")
        for key, ts in groups.items():
            for t in ts:
                base = {"row": self.rowno[t], "keys": keys, "key": list(key)}
                if t != keep[key]:
                    self.live[t].reasons.append(_reason("duplicate_of", {
                        **base, "kept_row": self.rowno[keep[key]]}))
                    self._drop(t, cur)
                else:
                    dups = [self.rowno[x] for x in ts if x != t]
                    self.live[t].reasons.append(_reason("dedupe_kept", {**base, "duplicates": dups})
                                                if dups else _reason("dedupe_unique", base))

    def _aggregate(self, params: Mapping[str, Any], cur: pd.DataFrame,
                   nxt: pd.DataFrame) -> pd.DataFrame:
        by = [str(c) for c in params.get("group_by") or []]
        members = self._groups(cur, by)
        out_keys = [tuple(_canon(nxt.iloc[i][c]) for c in by) for i in range(len(nxt))]
        if sorted(map(repr, out_keys)) != sorted(map(repr, members)):
            raise _Mismatch("gộp nhóm: các nhóm của executor khác nhóm theo khoá")
        measures = [str(a["as"]) for a in params.get("aggregations") or []]
        nxt, self.live, self.created = self._ids(nxt), {}, True
        for i, (key, t) in enumerate(zip(out_keys, _tracks(nxt))):
            self.live[t] = _Entry(i + 1, _ADDED, [_reason("group", {
                "row": i + 1, "keys": by, "key": list(key), "measures": measures,
                "rows": [self.rowno[m] for m in members[key]],
                "results": [nxt.iloc[i][m] for m in measures]})])
        return nxt

    def _rule(self, rule: Mapping[str, Any], cur: pd.DataFrame) -> pd.DataFrame:
        body = cur[_visible(cur)]  # the stream's header: hidden row columns are not data
        schema = schema_from_sample(list(map(str, body.columns)),
                                    body.astype(object).values.tolist())
        for rs in rule.get("steps") or []:
            before, name = schema.copy(), next(iter(rs))
            try:
                kind, payload = _lower_step(rs, schema)
            except (RuleNotCompilable, KeyError, TypeError, ValueError) as exc:
                raise _Mismatch(f"quy tắc không dựng lại được: {exc}") from exc
            nxt = self._apply([(kind, {"rules": payload} if kind == "transform" else payload)], cur)
            self.rowno = {t: e.row for t, e in self.live.items()}
            if name in ("keep_rows", "drop_rows"):
                self._filter(name, rs[name], before, cur, nxt)
            elif name == "derive":
                self._derive(rs[name], cur, nxt)
            elif name in ("rename", "normalize"):
                self._columns_step(name, rs[name], cur, nxt)
            elif name == "select_columns":
                nxt = self._select([str(c) for c in rs[name]], cur, nxt)
            elif name == "dedupe":
                self._dedupe(payload[-1], cur, nxt)  # type: ignore[index]
            else:
                nxt = self._aggregate(payload, cur, nxt)  # type: ignore[arg-type]
            cur = nxt
        return cur

    # ── whole step ──────────────────────────────────────────────────────────────────
    def run(self, output: pd.DataFrame) -> Explained:
        kind, ops = str(self.step.get("kind")), list(self.spec.get("operations") or [])
        if kind in ("clean", "aggregate"):
            cur = next(iter(self.inputs.values()))
            if ROW not in cur.columns:
                raise _Mismatch(f"bảng vào thiếu cột ẩn {ROW!r} (row_input)")
            numbers = pd.to_numeric(cur[ROW], errors="coerce")
            if numbers.isna().any() or numbers.duplicated().any():
                raise _Mismatch(f"bảng vào có số dòng {ROW!r} trống hoặc trùng")
            cur = cur.assign(**{_TRACK: numbers.astype(int)})
            self.live = {t: _Entry(t, _KEPT) for t in _tracks(cur)}
        else:
            fan_in = [i for i, op in enumerate(ops) if op.get("kind") in ("merge", "reconcile")]
            if not fan_in:
                raise _Mismatch(f"bước {kind!r} không có thao tác ghép/đối soát")
            cur = self._structural(kind, ops[:fan_in[-1] + 1])
        if self.step.get("rule"):
            cur = self._rule(self.step["rule"], cur)
        replay = cur.drop(columns=[_TRACK])
        if _grid(replay) != _grid(output):
            raise _Mismatch("kết quả chạy lại từng bước khác kết quả thật của executor")
        live = [self.live[t] for t in _tracks(cur)]
        for i, e in enumerate(live):
            e.cells = {c: replay.iloc[i][c] for c in _visible(replay)}
        return _table(_visible(output), live + sorted(self.gone, key=lambda e: e.row)
                      if self.created else sorted(live + self.gone, key=lambda e: e.row))


def _grid(f: pd.DataFrame) -> list[list[Any]]:
    return [list(map(str, f.columns))] + [[_canon(v) for v in r]
                                          for r in f.astype(object).values.tolist()]


def _table(columns: list[str], entries: list[_Entry]) -> Explained:
    rows = [{"row": e.row, "outcome": e.outcome, "reasons": e.reasons,
             "cells": [_cell((e.cells or {}).get(c)) for c in columns]} for e in entries]
    return Explained(columns, rows[:EXPLAIN_MAX_ROWS], len(rows) > EXPLAIN_MAX_ROWS)


def _passthrough(frame: pd.DataFrame, code: str | None) -> Explained:
    columns = _visible(frame)
    numbers = [int(n) for n in frame[ROW]] if ROW in frame.columns else range(1, len(frame) + 1)
    return _table(columns, [_Entry(n, _KEPT, [_reason(code, {"row": n})] if code else [],
                                   {c: frame.iloc[i][c] for c in columns})
                            for i, n in enumerate(numbers)])


def explain_step(step: Mapping[str, Any], spec: Mapping[str, Any],
                 inputs: Mapping[str, pd.DataFrame], output: pd.DataFrame, *,
                 run_clock: dict, labels: Mapping[str, str] | None = None) -> Explained:
    """Reasons for one IR step's skill test. ``spec`` = the step's compiled skill spec,
    ``inputs`` = its input frames by spec input name (each carrying :data:`ROW`), ``output``
    = the executor's real first output of that test run (same ``run_clock``), ``labels`` =
    input name → skill name for the copy. Reasons that do not reproduce ``output`` come back
    ``mismatch=True`` with none shown (R-19)."""
    try:
        return _Explainer(step, spec, inputs, run_clock, labels or {}).run(output)
    # not reproducible ⇒ withheld, named. ValueError / TypeError too: an executor frame of a
    # shape the replay did not foresee is an explain_mismatch, never an HTTP 500 (k9 G4).
    except (_Mismatch, KeyError, IndexError, ValueError, TypeError) as exc:
        out = _passthrough(output.drop(columns=[ROW], errors="ignore"), None)
        out.mismatch, out.detail = True, f"{type(exc).__name__}: {exc}"[:300]
        return out


def explain_rows(frame: pd.DataFrame, code: str) -> Explained:
    """The table of a Source (``source_row``) or Output (``output_row``) skill test: each
    row passes through as read (D-21)."""
    if code not in ("source_row", "output_row"):
        raise ValueError(f"explain_rows code {code!r}")
    return _passthrough(frame, code)


def explain_notification(channel: str, recipients: Sequence[str]) -> Explained:
    """The table of a Notification skill test (D-21, AD-ORCH-2): nothing is sent; one row
    per recipient after policy — the person teaching (the run owner, always notified) first,
    then ``recipients`` — under ``Kênh | Người nhận``."""
    rows = [(copy.NOTIFY_OWNER, _reason("notify_owner", {"channel": channel}))] + [
        (r, _reason("notify_recipient", {"recipient": r})) for r in recipients]
    return _table(list(copy.NOTIFY_COLUMNS), [
        _Entry(i, _ADDED, [why], dict(zip(copy.NOTIFY_COLUMNS, (channel, who))))
        for i, (who, why) in enumerate(rows, start=1)])


__all__ = ["EXPLAIN_MAX_ROWS", "ROW", "ExplainError", "Explained", "attach_row_ids",
           "explain_notification", "explain_rows", "explain_step", "row_input"]
