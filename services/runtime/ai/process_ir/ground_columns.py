"""Deterministic column grounding of the two-stream steps (spec teach-compose-v2 R-7, D-2, D-6;
stage-3 groups G-R2 reconcile and G-A N-way join).

Harness mapping (rules §0): **Context**. A reconcile / join step names its key and compared
columns in the person's words, or as they are spelled on ONE side only ("khớp theo số hoá
đơn, lệch tiền": the ledger says ``Số tiền``, the VAT list ``Doanh thu chưa thuế``). The
executor needs a column of the same meaning on BOTH streams. Which column of the other side
that is, is a fact of the uploaded SAMPLE rows, never of the model:

* a named column present in both stream headers pairs with itself;
* present on one side only ⇒ the other side's column whose values OVERLAP it most (a key —
  compared under the executor's own key normalizers, :mod:`operations._key_normalize`, the
  first stage that clears the bar is the one the op then applies) or AGREE with it most on
  the key-matched rows (a compared column of the same value kind); the best must reach
  :data:`MIN_SHARE` and be strictly better than the runner-up;
* written in neither header ⇒ the ONE column per side whose words contain / are contained in
  the name (``_op_grounding.fold``);
* anything else ⇒ a typed question naming the candidates (never a guess).

The same plan is computed by the compiler (it emits the bridging ``rename`` and the join
keys) and by the business checks (they ask only what the plan could not ground), from the
same inputs — the SOURCE sample frames (:func:`source_frames`) walked back through the
single-input steps — so the two never disagree. Pure, deterministic, no LLM, no I/O.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from services.runtime.operations._key_normalize import normalize_key_value

from .._op_grounding import fold
from .enums import PendingReason
from .validate import ADJUSTED, IrIssue, nfc, question

#: A counterpart needs at least this share of the smaller distinct-value set (keys) / of the
#: key-matched rows (compared columns) — below it a pairing is coincidence, so it is asked.
MIN_SHARE = 0.5
#: Executor key normalizers tried in order for a key whose two columns only match once
#: normalised (zero-padding, case, separators); the first stage that pairs is applied.
KEY_STAGES: tuple[tuple[str, ...], ...] = (
    (), ("trim", "upper"), ("trim", "upper", "strip_leading_zeros"),
    ("strip_apostrophe", "trim", "upper", "alnum", "strip_leading_zeros"))
_NUMBER_RE = re.compile(r"\s*-?\d+(?:[.,]\d+)?\s*\Z")

Rows = list[dict[str, Any]]


@dataclass(frozen=True)
class Side:
    """One input stream of a two-stream step: its element id, header and sample rows."""

    element: str
    columns: list[str]
    rows: Rows


@dataclass
class Pairing:
    """Grounded columns of one two-stream link: ``(left name, right name)`` pairs."""

    keys: list[tuple[str, str]] = field(default_factory=list)
    compare: list[tuple[str, str]] = field(default_factory=list)
    key_normalize: list[str] = field(default_factory=list)
    issues: list[IrIssue] = field(default_factory=list)

    @property
    def questions(self) -> list[IrIssue]:
        return [i for i in self.issues if i.action != ADJUSTED]

    def right_renames(self) -> dict[str, str]:
        """``{right name: left name}`` making every paired right column carry the left name."""
        return {r: lft for lft, r in [*self.keys, *self.compare] if lft != r}


# ── sample frames ────────────────────────────────────────────────────────────────────

def source_frames(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]]
                  ) -> dict[str, dict[str, Any]]:
    """``{source id: {columns, rows}}`` — each source bound to its ``sample_file`` (written by
    :func:`.derive.derive_ir` from the session's upload records, D-F15-1); a source with only
    ``columns`` gets an empty frame."""
    by_file = {str(s.get("file")): s for s in samples if isinstance(s, Mapping)}
    out: dict[str, dict[str, Any]] = {}
    for src in ir.get("sources") or []:
        if not isinstance(src, Mapping):
            continue
        sample = by_file.get(str(src.get("sample_file") or ""))
        if sample is not None:
            out[str(src["id"])] = {"columns": list(sample.get("columns") or []),
                                   "rows": list(sample.get("rows") or [])}
        elif src.get("columns"):
            out[str(src["id"])] = {"columns": list(src["columns"]), "rows": []}
    return out


def stream_rows(element: str, ir: Mapping[str, Any],
                frames: Mapping[str, Mapping[str, Any]]) -> tuple[list[str], Rows] | None:
    """Header + rows behind ``element``: a source's frame; a clean / aggregate step reads its
    first input's rows; a concat merge stacks its inputs. A join / reconcile reshapes rows
    (``None`` — not knowable here)."""
    steps = {str(s.get("id")): s for s in ir.get("steps") or [] if isinstance(s, Mapping)}
    seen: set[str] = set()

    def walk(eid: str) -> tuple[list[str], Rows] | None:
        if eid in seen:
            return None
        seen.add(eid)
        frame = frames.get(eid)
        if frame is not None:
            cols = [nfc(c) for c in frame.get("columns") or []]
            return cols, [dict(zip(cols, r)) for r in frame.get("rows") or []
                          if isinstance(r, (list, tuple))]
        st = steps.get(eid)
        ins = [str(i) for i in (st or {}).get("inputs") or []]
        if not st or not ins:
            return None
        if st.get("kind") in ("clean", "aggregate"):
            return walk(ins[0])
        if st.get("kind") == "merge_concat":
            parts = [p for p in (walk(i) for i in ins) if p]
            if parts:
                return list(dict.fromkeys(c for cols, _ in parts for c in cols)), \
                    [r for _, rows in parts for r in rows]
        return None
    return walk(element)


def side(element: str, columns: Sequence[str] | None, ir: Mapping[str, Any],
         frames: Mapping[str, Mapping[str, Any]]) -> Side | None:
    """The :class:`Side` of a stream — its known header (``columns``) else the header of the
    rows behind it; ``None`` when neither is known (nothing to ground on)."""
    behind = stream_rows(element, ir, frames)
    cols = [nfc(c) for c in columns] if columns is not None else (behind[0] if behind else None)
    if not cols:
        return None
    return Side(element, cols, behind[1] if behind else [])


# ── value helpers ────────────────────────────────────────────────────────────────────

def _present(v: Any) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v)) and str(v).strip() != ""


def _number(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return float(str(v).replace(",", ".")) if _NUMBER_RE.match(str(v)) else None


def value_kind(values: Sequence[Any]) -> str | None:
    """``number`` / ``text`` when every present value is one kind, else ``None``."""
    vals = [v for v in values if _present(v)]
    if not vals:
        return None
    kinds = {_number(v) is not None for v in vals}
    return None if len(kinds) > 1 else ("number" if kinds.pop() else "text")


def _keyset(values: Sequence[Any], stage: Sequence[str]) -> set[str]:
    out = {str(normalize_key_value(v, list(stage))) for v in values if _present(v)}
    return out - {""}


def _key_of(row: Mapping[str, Any], cols: Sequence[str], stage: Sequence[str]) -> tuple | None:
    vals = [row.get(c) for c in cols]
    if not all(_present(v) for v in vals):
        return None
    return tuple(str(normalize_key_value(v, list(stage))) for v in vals)


def resolve(name: Any, columns: Sequence[str]) -> str | None:
    """The column ``name`` IS (exact, else the one with the same folded spelling)."""
    n = nfc(name)
    if n in columns:
        return n
    same = [c for c in columns if fold(c) == fold(n)]
    return same[0] if len(same) == 1 else None


def by_words(name: Any, columns: Sequence[str]) -> list[str]:
    """Columns whose words contain, or are contained in, the words of ``name``."""
    nt = set(fold(name).split())
    return [c for c in columns if nt and (ct := set(fold(c).split())) and (nt <= ct or ct <= nt)]


def _best(scored: list[tuple[float, str, Any]]) -> tuple[str | None, Any, list[str]]:
    """``(winner, payload, candidates)`` — the winner clears :data:`MIN_SHARE` and beats the
    runner-up; otherwise no winner and the candidates are every column at the top share."""
    scored = sorted((s for s in scored if s[0] >= MIN_SHARE), key=lambda s: -s[0])
    if not scored:
        return None, None, []
    if len(scored) == 1 or scored[0][0] > scored[1][0]:
        return scored[0][1], scored[0][2], [scored[0][1]]
    return None, None, [c for s, c, _ in scored if s == scored[0][0]]


def key_counterpart(values: Sequence[Any], other: Side, exclude: set[str]
                    ) -> tuple[str | None, tuple[str, ...], list[str]]:
    """The column of ``other`` whose values overlap ``values`` most (first normalizer stage
    that reaches :data:`MIN_SHARE`) → ``(column, normalizers, candidates)``."""
    scored: list[tuple[float, str, Any]] = []
    for col in other.columns:
        if col in exclude:
            continue
        theirs = [r.get(col) for r in other.rows]
        for stage in KEY_STAGES:
            a, b = _keyset(values, stage), _keyset(theirs, stage)
            share = len(a & b) / min(len(a), len(b)) if a and b else 0.0
            if share >= MIN_SHARE:
                scored.append((share, col, stage))
                break
    col, stage, cands = _best(scored)
    return col, tuple(stage or ()), cands


def _keyed(rows: Rows, keys: Sequence[str], stage: Sequence[str], col: str) -> dict:
    out: dict = {}
    for r in rows:
        k = _key_of(r, keys, stage)
        if k is not None and k not in out:
            out[k] = r.get(col)
    return out


def _agree(a: Any, b: Any, kind: str, tolerance: float) -> bool:
    if kind == "number":
        x, y = _number(a), _number(b)
        return x is not None and y is not None and abs(x - y) <= tolerance + 1e-9
    return fold(a) == fold(b)


def compare_counterpart(col: str, mine: Side, my_keys: Sequence[str], other: Side,
                        other_keys: Sequence[str], stage: Sequence[str], tolerance: float,
                        exclude: set[str]) -> tuple[str | None, list[str]]:
    """The column of ``other`` (same value kind as ``col``) that agrees with ``col`` on most
    key-matched sample rows → ``(column, candidates)``."""
    kind = value_kind([r.get(col) for r in mine.rows])
    same_kind = [c for c in other.columns if c not in exclude and kind
                 and value_kind([r.get(c) for r in other.rows]) == kind]
    mine_by_key = _keyed(mine.rows, my_keys, stage, col)
    scored: list[tuple[float, str, Any]] = []
    for cand in same_kind:
        theirs = _keyed(other.rows, other_keys, stage, cand)
        shared = mine_by_key.keys() & theirs.keys()
        if shared:
            hits = sum(_agree(mine_by_key[k], theirs[k], kind or "text", tolerance) for k in shared)
            scored.append((hits / len(shared), cand, None))
    winner, _, cands = _best(scored)
    return winner, cands or same_kind


# ── plans ────────────────────────────────────────────────────────────────────────────

def _pair_key(name: Any, left: Side, right: Side, used: tuple[set[str], set[str]]
              ) -> tuple[tuple[str, str] | None, tuple[str, ...], list[str], str]:
    """``(pair, normalizers, candidates, side lacking it)`` for one named key."""
    lft, rgt = resolve(name, left.columns), resolve(name, right.columns)
    if lft is None and rgt is None:  # written in neither header: by its words, one per side
        lw, rw = by_words(name, left.columns), by_words(name, right.columns)
        lft = lw[0] if len(lw) == 1 else None
        rgt = rw[0] if len(rw) == 1 else None
    if lft and rgt:
        return (lft, rgt), _stage_needed(left, lft, right, rgt), [], ""
    if lft:
        col, stage, cands = key_counterpart([r.get(lft) for r in left.rows], right, used[1])
        return ((lft, col) if col else None), stage, cands, right.element
    if rgt:
        col, stage, cands = key_counterpart([r.get(rgt) for r in right.rows], left, used[0])
        return ((col, rgt) if col else None), stage, cands, left.element
    return None, (), [], left.element


def _stage_needed(left: Side, lcol: str, right: Side, rcol: str) -> tuple[str, ...]:
    """Normalizers a same-meaning key pair needs: none when the raw values overlap (or no
    rows are known), else the first stage under which they do."""
    lv, rv = [r.get(lcol) for r in left.rows], [r.get(rcol) for r in right.rows]
    for stage in KEY_STAGES:
        a, b = _keyset(lv, stage), _keyset(rv, stage)
        if not a or not b:
            return ()
        if len(a & b) / min(len(a), len(b)) >= MIN_SHARE:
            return stage
    return ()


def _norms(*stages: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(n for s in stages for n in s))


def pair_keys(sid: str, names: Sequence[tuple[Any, Any]], left: Side, right: Side,
              missing_code: str) -> Pairing:
    """Pair each named key ``(left words, right words)`` of one link (module docstring)."""
    plan = Pairing()
    used: tuple[set[str], set[str]] = (set(), set())
    stages: list[tuple[str, ...]] = []
    for lname, rname in names:
        pair, stage, cands, lacking = _pair_key(lname, left, right, used)
        if pair is None and rname != lname:
            pair, stage, cands, lacking = _pair_key(rname, left, right, used)
        if pair is None:
            plan.issues.append(question(missing_code, sid, PendingReason.COLUMN_MISSING,
                                        side=lacking, columns=[str(lname)], candidates=cands))
            continue
        plan.keys.append(pair)
        used[0].add(pair[0])
        used[1].add(pair[1])
        stages.append(stage)
        if pair[0] != pair[1] or pair[0] != nfc(lname):
            plan.issues.append(IrIssue("key_column_grounded", sid, None, ADJUSTED,
                                       {"named": str(lname), "left": pair[0], "right": pair[1]}))
    plan.key_normalize = _norms(*stages)
    return plan


def plan_reconcile(step: Mapping[str, Any], left: Side | None, right: Side | None) -> Pairing | None:
    """Grounded keys + compared columns of a reconcile step (``None`` = a side's header is
    unknown or the step has no spec: nothing to ground — the names stay as written)."""
    spec = step.get("reconcile")
    if not isinstance(spec, Mapping) or left is None or right is None:
        return None
    sid = str(step.get("id") or "")
    plan = pair_keys(sid, [(k, k) for k in spec.get("keys") or []], left, right,
                     "reconcile_key_missing")
    stage = plan.key_normalize
    tolerance = float(spec.get("tolerance") or 0)
    lkeys, rkeys = [k for k, _ in plan.keys], [k for _, k in plan.keys]
    used = (set(lkeys), set(rkeys))
    for name in spec.get("compare_fields") or []:
        lft, rgt = resolve(name, left.columns), resolve(name, right.columns)
        if lft is None and rgt is None:
            lw, rw = by_words(name, left.columns), by_words(name, right.columns)
            lft, rgt = (lw[0] if len(lw) == 1 else None), (rw[0] if len(rw) == 1 else None)
        cands: list[str] = []
        keyed = len(plan.keys) == len(spec.get("keys") or [])
        if lft and not rgt and keyed:
            rgt, cands = compare_counterpart(lft, left, lkeys, right, rkeys, stage, tolerance,
                                             used[1] | set(left.columns))
        elif rgt and not lft and keyed:
            lft, cands = compare_counterpart(rgt, right, rkeys, left, lkeys, stage, tolerance,
                                             used[0] | set(right.columns))
        if lft and rgt and (lft in lkeys or rgt in rkeys):  # the key itself: nothing to compare
            plan.issues.append(question("reconcile_compare_is_key", sid,
                                        PendingReason.BUSINESS_CHECK_FAILED, columns=[str(name)]))
            continue
        if not (lft and rgt) or lft in used[0] or rgt in used[1]:
            plan.issues.append(question(
                "column_missing", sid, PendingReason.COLUMN_MISSING, columns=[str(name)],
                side=right.element if lft else left.element, candidates=cands))
            continue
        plan.compare.append((lft, rgt))
        used[0].add(lft)
        used[1].add(rgt)
    clash = [lft for lft, r in [*plan.keys, *plan.compare]
             if lft != r and lft in right.columns]
    if clash:  # the bridging rename would collapse two right columns into one name
        plan.issues.append(question("reconcile_key_missing", sid, PendingReason.COLUMN_MISSING,
                                    side=right.element, columns=clash, candidates=[]))
    return plan


def plan_join(step: Mapping[str, Any], sides: Sequence[Side | None]) -> list[Pairing] | None:
    """One :class:`Pairing` per link of a join read in IR order: input 0 ⋈ input 1, then the
    running result ⋈ input 2, … (``None`` = no spec or an unknown header). Each later link
    re-uses the keys of the running result (its left columns) and grounds them on the new
    input."""
    spec = step.get("join")
    if not isinstance(spec, Mapping) or len(sides) < 2 or any(s is None for s in sides):
        return None
    sid = str(step.get("id") or "")
    names = list(zip(spec.get("left_on") or [], spec.get("right_on") or []))
    acc = sides[0]
    links: list[Pairing] = []
    for nxt in sides[1:]:
        link = pair_keys(sid, names, acc, nxt, "join_key_missing")
        links.append(link)
        if link.questions:
            break
        names = [(lft, lft) for lft, _ in link.keys]
        acc = Side(acc.element, list(dict.fromkeys([*acc.columns, *nxt.columns])), acc.rows)
    return links


def plan_step(step: Mapping[str, Any], ir: Mapping[str, Any],
              frames: Mapping[str, Mapping[str, Any]],
              columns: Callable[[str], Sequence[str] | None]
              ) -> Pairing | list[Pairing] | None:
    """The plan of a reconcile / join step from ``frames`` + the stream ``columns`` getter."""
    sides = [side(str(i), columns(str(i)), ir, frames) for i in step.get("inputs") or []]
    if step.get("kind") == "reconcile" and len(sides) == 2:
        return plan_reconcile(step, sides[0], sides[1])
    if step.get("kind") == "join":
        return plan_join(step, sides)
    return None


__all__ = ["KEY_STAGES", "MIN_SHARE", "Pairing", "Side", "by_words", "compare_counterpart",
           "key_counterpart", "pair_keys", "plan_join", "plan_reconcile", "plan_step",
           "resolve", "side", "source_frames", "stream_rows", "value_kind"]
