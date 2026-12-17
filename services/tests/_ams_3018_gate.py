"""The cross-order part of the INC-11.1 image gate (#3018): ``s00d1_gate_facts`` + ``s00d2_gate_all`` evaluated through the REAL expression engine on
the rows ``test_ams_2700_inc11_image_gate.run_gate`` returns (one row per order, as ``s00d0_gate_rows`` hands them to the unchanged 90-expression gate)."""
from __future__ import annotations

from services.runtime.specs.expr_engine import ExprEngine

from services.tests.test_ams_2700_inc11_image_gate import INC11, _steps, run_gate
from services.tests.test_s3_w2_golden import _pack

AGG = "s00d2_gate_all"
_ENGINE = ExprEngine()


def _run(step_id: str, row: dict, pack: dict | None = None) -> dict:
    col = dict(row)
    for d in _steps(pack or _pack())[step_id]["params"]["derivations"]:
        col[d["as"]] = _ENGINE.evaluate(d["expr"], {**col, "col": col})
    return col


def gate_rows(reads, orders: list[str], *, pack: dict | None = None, **kw) -> list[dict]:
    """The per-order gate rows: the same reads, one order code (and its look-up item) each."""
    return [run_gate(reads, pack=pack, order_code=c, original_lookup=[{"order_code": c}], original_lookup_code=[], **kw) for c in orders]


def aggregate(rows: list[dict], *, go: int = 1, pack: dict | None = None, new_files: list[str] | None = None) -> dict:
    """``s00d2_gate_all`` over the per-order rows (the look-up lists are the ones s00b hands the gate: every order, or none).
    ``new_files`` and the #3152 ask fields are optional ``${s00c…?}`` inputs: the runtime always passes the keys (None when absent)."""
    facts = [_run("s00d1_gate_facts", r, pack)["fact"] for r in rows]
    codes = [r["order_code"] for r in rows]
    label = ("đơn " + codes[0]) if len(codes) == 1 else "các đơn " + ", ".join(codes)
    return _run(AGG, {"go": go, "orders_label": label, "in_lookup": [{"order_code": c} for c in codes], "in_lookup_code": [], "facts": facts, "new_files": new_files,
                      "ask_at": None, "asked_body": None, "talk_after_ask": None, "fresh_ids": None,
                      "mismatch": 0, "mm_body": "", "mm_same": 0}, pack)  # #3352: the s00b title/description code check


__all__ = ["AGG", "INC11", "aggregate", "gate_rows"]
