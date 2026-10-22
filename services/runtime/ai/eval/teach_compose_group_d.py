"""Group D rule of the teach-compose golden (spec teach-compose-v2 D-11, B decision #3).

An upload card often carries an internal ``merge{mode: concat}`` op (it ingests the file).
That op is read as the golden's **merge** stage ONLY when both hold:

1. the case expects a merge stage on exactly the files of that card — a ``merge`` slot whose
   upstream slots (``edges``) all name a sample ``file`` and those files are the card's
   files; and
2. on the fixture's sample rows, the card's concat gives the same frame as
   ``merge{mode: concat}`` run independently through the real executor on the same parts
   (frames compared after a stable sort over every column).

Anything not provable (no sample rows, no file on the slot, no match, executor error) ⇒ the
upload node keeps the role ``upload`` only. Deterministic, offline, no LLM. It applies to
both protocols; a v1 case has no sample rows, so the concat is never a merge there.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import re
import unicodedata
from pathlib import PurePath
from typing import Any

_MIN_CONTAIN = 6  # shortest slug that may match by containment (avoid "data" ⊂ everything)


def _slug(text: Any) -> str:
    raw = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    raw = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", "_", raw).strip("_")


def _ops(*sources: Any) -> list[dict]:
    found: list[dict] = []
    stack = list(sources)
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for key, value in cur.items():
                if key == "operations" and isinstance(value, list):
                    found += [op for op in value if isinstance(op, dict)]
                else:
                    stack.append(value)
        elif isinstance(cur, list):
            stack.extend(cur)
    return found


def concat_ops(card: dict, spec: Any = None) -> list[dict]:
    """The card's ``merge`` ops in concat mode (the default mode of the executor)."""
    seen: dict[str, dict] = {}
    for op in _ops(card, spec):
        if op.get("kind") == "merge" and (op.get("params") or {}).get("mode", "concat") == "concat":
            seen.setdefault(repr(sorted((op.get("params") or {}).items())), op)
    return list(seen.values())


def card_files(card: dict, samples: list[dict]) -> list[dict]:
    """Sample entries this card ingests — matched by slug of the file stem against the
    card id, its sources, its input names and its ops' ``input_ref``."""
    idents = {_slug(card.get("id"))} | {_slug(s) for s in card.get("sources") or []}
    for key, value in _walk_pairs(card):
        if key in ("input_ref",) or (key == "name" and isinstance(value, str)):
            idents.add(_slug(value))
    idents.discard("")
    out = []
    for sample in samples:
        stem = _slug(PurePath(str(sample.get("file") or "")).stem)
        if stem and any(stem == i or (min(len(stem), len(i)) >= _MIN_CONTAIN
                                      and (stem in i or i in stem)) for i in idents):
            out.append(sample)
    return out


def _walk_pairs(obj: Any):
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                yield k, v
                stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)


def _edge_pairs(edges: list) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for spec in edges or []:
        alts = spec.get("any_of", []) if isinstance(spec, dict) else [spec]
        pairs += [tuple(e) for e in alts if isinstance(e, (list, tuple)) and len(e) == 2]
    return pairs


def merge_expected_on(case: dict, files: set[str]) -> bool:
    """Does the case expect a merge stage whose inputs are exactly ``files``?"""
    exp = case.get("expect") or {}
    slots = exp.get("nodes") or exp.get("slots") or []
    by_slot = {s.get("slot"): s for s in slots if isinstance(s, dict)}
    edges = _edge_pairs(exp.get("edges") or [])
    for slot in slots:
        if slot.get("role") != "merge":
            continue
        ups = [by_slot.get(a) for a, b in edges if b == slot.get("slot")]
        named: set[str] = set()
        for up in ups:
            got = (up or {}).get("files") or ([up["file"]] if (up or {}).get("file") else [])
            if not got:
                named = set()
                break
            named |= {str(f) for f in got}
        if named and named == files:
            return True
    return False


def _run_merge(params: dict, frames: list) -> Any:
    from services.runtime import operations
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    fn = operations.get("merge")

    def _call() -> Any:
        return asyncio.run(fn(dict(params), [f.copy() for f in frames], OpContext(expr=ExprEngine())))

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _call()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:  # inside a loop
        return pool.submit(_call).result()


def _canonical(frame: Any) -> Any:
    out = frame.astype(str)
    return out.sort_values(list(out.columns), kind="mergesort").reset_index(drop=True)


def same_as_independent_concat(op: dict, parts: list[dict]) -> bool:
    """Card concat vs ``merge{mode: concat}`` through the executor, on the sample rows."""
    import pandas as pd

    frames = [pd.DataFrame(p["rows"], columns=p["columns"]) for p in parts]
    try:
        got = _run_merge(op.get("params") or {}, frames)
        ref = _run_merge({"mode": "concat"}, frames)
    except Exception:  # noqa: BLE001 - an executor failure means "not provable" (upload role)
        return False
    if list(got.columns) != list(ref.columns) or len(got) != len(ref):
        return False
    return _canonical(got).equals(_canonical(ref))


def concat_reads_as_merge(card: dict, spec: Any, case: dict | None) -> bool:
    """Group D verdict for one upload card (see the module docstring)."""
    samples = [s for s in (case or {}).get("samples") or []
               if isinstance(s, dict) and s.get("rows") and s.get("columns")]
    ops = concat_ops(card, spec)
    if not samples or not ops:
        return False
    parts = card_files(card, samples)
    if not parts or not merge_expected_on(case or {}, {str(p["file"]) for p in parts}):
        return False
    return all(same_as_independent_concat(op, parts) for op in ops)


__all__ = ["card_files", "concat_ops", "concat_reads_as_merge", "merge_expected_on",
           "same_as_independent_concat"]
