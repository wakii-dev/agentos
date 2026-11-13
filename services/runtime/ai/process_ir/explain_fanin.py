"""Fan-in steps of a skill test explanation — concat / join / reconcile (spec
teach-compose-v2 R-18, R-19, D-23). A mixin of :class:`.explain._Explainer`: the rows the
executor created are traced to their source rows (``__row`` origins) and reconciled with
its result; any difference ⇒ :class:`.explain_frame._Mismatch`. No LLM, no I/O."""
from __future__ import annotations

from typing import Any, Mapping

import pandas as pd

from services.runtime.operations._key_normalize import normalize_key_value

from . import explain_copy as copy
from .explain_frame import _ADDED, _DROPPED, _JOIN_ORIGINS, _KEPT, ROW, _canon, _Entry, \
    _Mismatch, _reason, _tracks, _visible


class FanInMixin:
    """concat / join / reconcile; needs ``_run``, ``_ids``, ``inputs``, ``labels``,
    ``live``, ``gone``, ``money``, ``created`` from the explainer."""

    inputs: Any
    labels: Any
    live: Any
    gone: Any
    money: Any
    created: bool

    def _structural(self, kind: str, ops: list[dict[str, Any]]) -> pd.DataFrame:
        s = self._ids(self._run(ops, self.inputs))
        self.created, label = True, (lambda n: self.labels.get(n, n))
        if kind == "merge_concat":
            src = [(r, int(n)) for r in ops[0]["input_ref"] for n in self.inputs[r][ROW]]
            if [_canon(v) for v in s[ROW]] != [n for _, n in src]:
                raise _Mismatch("nối bảng: thứ tự dòng của executor khác các bảng vào")
            for i, (t, (ref, n)) in enumerate(zip(_tracks(s), src)):
                self.live[t] = _Entry(i + 1, _KEPT, [_reason("concat_row", {
                    "row": i + 1, "input": label(ref), "source_row": n})])
        elif kind == "join":
            self._join(ops, s, label)
        else:
            self._reconcile(ops[-1]["params"], s)
        return s

    def _join(self, ops: list[dict[str, Any]], s: pd.DataFrame, label: Any) -> None:
        ids = {o["id"] for o in ops}
        refs = list(dict.fromkeys(r for op in ops for r in op["input_ref"] if r not in ids))
        if len(refs) > len(_JOIN_ORIGINS):
            raise _Mismatch(f"ghép {len(refs)} bảng: không lần được nguồn từng dòng")
        p0 = ops[0]["params"]
        keys = ([list(p0["join_key"])] * len(refs) if p0.get("join_key")  # one key, N frames
                else [list(p0["left_on"])] + [list(op["params"]["right_on"]) for op in ops])
        norms = list(p0.get("key_normalize") or [])
        frames = [self.inputs[r].set_index(ROW, drop=False) for r in refs]
        key_of = [{int(n): tuple(_canon(normalize_key_value(f.loc[n][k], norms) if norms
                                        else f.loc[n][k]) for k in keys[j]) for n in f.index}
                  for j, f in enumerate(frames)]
        seen: list[set[int]] = [set() for _ in refs]
        for i, t in enumerate(_tracks(s)):
            present = [(j, int(r)) for j, c in enumerate(_JOIN_ORIGINS[:len(refs)])
                       if c in s.columns and (r := _canon(s.iloc[i][c])) is not None]
            if any(r not in key_of[j] for j, r in present) \
                    or len({key_of[j][r] for j, r in present}) > 1:
                raise _Mismatch(f"ghép bảng: dòng {i + 1} không khớp khoá các dòng nguồn")
            for j, r in present:
                seen[j].add(r)
            (j0, r0), base = present[0], {"row": i + 1}
            base.update(keys=keys[j0], key=list(key_of[j0][r0]))
            self.live[t] = _Entry(i + 1, _ADDED, [
                _reason("joined", {**base, "rows": [r for _, r in present],
                                   "inputs": [label(refs[j]) for j, _ in present]})
                if len(present) == len(refs) else
                _reason("join_no_match", {**base, "source_row": r0, "side": label(refs[j0])})])
        for j, ref in enumerate(refs):  # rows the join left out (inner / one-sided)
            others = {k for jj in range(len(refs)) if jj != j for k in key_of[jj].values()}
            for r, k in key_of[j].items():
                if r in seen[j]:
                    continue
                if k in others and len(refs) == 2:
                    raise _Mismatch(f"ghép bảng: dòng {r} có khoá khớp nhưng bị bỏ")
                self.gone.append(_Entry(r, _DROPPED, [_reason("join_no_match", {
                    "row": r, "source_row": r, "side": label(ref), "keys": keys[j],
                    "key": list(k)})], {c: frames[j].loc[r][c] for c in _visible(frames[j])}))

    def _reconcile(self, params: Mapping[str, Any], s: pd.DataFrame) -> None:
        keys, fields = list(params["key"]), list(params.get("compare_fields") or [])
        tol = float(params.get("tolerance", 0) or 0)
        unit = copy.CURRENCY_SUFFIX if tol and tol in self.money else None
        for i, t in enumerate(_tracks(s)):
            r = s.iloc[i]
            left, right = _canon(r.get(f"{ROW}_left")), _canon(r.get(f"{ROW}_right"))
            base = {"row": i + 1, "keys": keys, "key": [r[k] for k in keys]}
            status, diffs = ("missing_left" if left is None else "missing_right" if right is None
                             else "match"), []
            for f in fields if status == "match" else []:  # the executor's rule, per field
                lv, rv = r.get(f"{f}_left"), r.get(f"{f}_right")
                if pd.isna(lv) and pd.isna(rv):
                    continue
                try:
                    gap = abs(float(lv) - float(rv))
                    differ = gap > tol
                except (TypeError, ValueError):
                    gap, differ = None, lv != rv
                if differ:
                    diffs.append(_reason("reconcile_diff", {
                        "row": i + 1, "field": f, "left": lv, "right": rv, "diff": gap,
                        "tolerance": tol, "unit": unit}))
            status = "mismatch" if diffs else status
            if status != r["_match"]:
                raise _Mismatch(f"đối soát: dòng {i + 1} executor ghi {r['_match']}, "
                                f"lý do cho {status}")
            only = "reconcile_only_right" if left is None else "reconcile_only_left"
            self.live[t] = _Entry(i + 1, status, diffs or [
                _reason("reconcile_match", {**base, "left_row": left, "right_row": right})
                if status == "match" else
                _reason(only, {**base, "source_row": right if left is None else left})])
