"""INC-09.1 1.15.0 — chạy biểu thức của PACK THÀNH PHẨM qua engine thật (derive_column, detect = rule_table_decision,
pandas) trên dữ liệu dựng của ``_inc091_oracle``. Không chép biểu thức nào: mọi derivation / luật đọc từ
``packs/ams-w4-channel-integration-check.json`` (hoặc từ một bản pack truyền vào — test lỗi cố ý). Glue Python ở
đây chỉ làm việc của nền tảng: trả lời lời đọc (vai trò for_each + mock), tách mỗi gói một dòng (table_unnest),
gắn bảng (bind_tables). Không test nào ở file này."""
from __future__ import annotations

import asyncio
import copy
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json"
WF = "wf_ams_inc_09_1"
_REF = re.compile(r"^\$\{([a-z0-9_]+)\.rows_derived\.0\.([a-z0-9_]+)\??\}$")


def load_pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def steps(pack: dict) -> dict[str, dict]:
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def table(pack: dict, name: str) -> list[dict]:
    return next(t for t in pack["tables"] if t["name"] == name)["rows"]


def _derivations(step: dict) -> list[dict]:
    spec = (step.get("config") or {}).get("skill_spec")
    if spec:  # a compiled definition (not used here, kept for a compiled pack)
        return spec["operations"][0]["params"]["derivations"]
    return step["params"]["derivations"]


def _run(coro):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def derive(step: dict, rows: list[dict]) -> list[dict]:
    """``column_derive`` of ``step`` (its derivations from the pack) on ``rows`` — the real op, None via pandas."""
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.derive_column import execute
    from services.runtime.specs.expr_engine import ExprEngine

    want = set((step.get("inputs") or {}).get("rows", [{}])[0]) if isinstance(
        (step.get("inputs") or {}).get("rows"), list) else None
    if want is not None:
        for r in rows:
            extra = set(r) - want
            assert not extra, f"{step['id']}: glue gives columns the pack step does not bind: {sorted(extra)}"
    frame = _run(execute({"derivations": _derivations(step), "column_formats": {}}, pd.DataFrame(rows),
                         OpContext(expr=ExprEngine())))
    return [{k: _py(v) for k, v in r.items()} for r in frame.to_dict(orient="records")]


def detect(step: dict, facts: list[dict]) -> list[dict]:
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.detect import execute
    from services.runtime.specs.expr_engine import ExprEngine

    out = _run(execute({"emit": "exceptions", "checks": step["params"]["rules"], "check_form": "conditions"},
                       pd.DataFrame(facts), OpContext(expr=ExprEngine())))
    out = out.get("exceptions") if isinstance(out, dict) else out
    return [{k: _py(v) for k, v in r.items()} for r in out.to_dict(orient="records")]


def _py(v: Any) -> Any:
    if isinstance(v, float) and v != v:
        return None
    if hasattr(v, "item") and not isinstance(v, (list, dict, str)):
        try:
            return v.item()
        except (ValueError, AttributeError):
            return v
    return v


def consts(pack: dict) -> dict:
    """The constants row through the pack's own s00d_constants (the table bound by name, as install does)."""
    st = steps(pack)
    return derive(st["s00d_constants"], [{"consts": copy.deepcopy(table(pack, "ams_w4_inc_09_1_constants")),
                                        "status_map": copy.deepcopy(table(pack, "ams_w4_status_map"))}])[0]


def answer(out: Any) -> list:
    """A for_each read's ``items`` for one item: the answer, or None when the item failed (error)."""
    return [None] if out is None or (isinstance(out, dict) and "$error" in out) else [out]


class Pipeline:
    """The order-level stages of the pack on a scenario of ``_inc091_oracle.scenarios`` / F-1."""

    def __init__(self, pack: dict | None = None):
        self.pack = pack or load_pack()
        self.st = steps(self.pack)
        self.k = consts(self.pack)

    def trace(self, a: Any, b: Any, b_read: str) -> dict:
        """s01b_trace → (a read B only when the pack asks) → s01d_origin. ``b_read``: ok / empty / notfound
        (an answer) or biz / sys (a failed item)."""
        k = self.k
        r1 = derive(self.st["s01b_trace"], [{"go": 1, "a_items": answer(a if a is not None else {}),
                                             "a_report": [], "monitor": "monitor.mau@mock.example",
                                             "k_split": k["k_split"]}])[0]
        need_b = r1["need_b"]
        b_items = [] if need_b != 1 else (answer({"$error": 1}) if b_read in ("biz", "sys") else answer(b or {}))
        row = {"gate_a": "", "go": 1, "a": a if a else None, "b_items": b_items, "b_report": [],
               "source": "ticket", "in_ticket": 0, "from_w1": 0, "monitor": "monitor.mau@mock.example",
               "k_split": k["k_split"], "k_order_done": k["k_order_done"],
               "status_map": copy.deepcopy(table(self.pack, "ams_w4_status_map")),
               **{x: r1[x] for x in ("a_read", "a_err", "a_code", "a_kind", "a_base_kind", "need_b", "b_code")}}
        r2 = derive(self.st["s01d_origin"], [row])[0]
        r2["need_b"] = need_b
        r2["orig"] = (a if r2["trace"] == "single" or (r2["trace"] == "pair" and r1["a_kind"] != "split")
                      else (b if r2["trace"] == "pair" else None))
        return r2

    def contracts(self, origin: dict, warranty: Any) -> dict:
        row = {"gate0": origin["gate"], "orig": origin["orig"], "lookup": origin["orig_code"],
               "w_items": answer(warranty), "w_report": [], "monitor": "monitor.mau@mock.example",
               "k_trans": self.k["k_trans"]}
        return derive(self.st["s03b_contracts"], [row])[0]

    def package_rows(self, gate: str, pkgs: list[dict], lookup: str, returns: Any, w_read: str = "ok") -> list[dict]:
        k = self.k
        row = {"gate1": gate, "pkgs": pkgs, "lookup": lookup, "r_items": answer(returns), "w_read": w_read,
               **{c: k[c] for c in ("k_split", "k_trans", "k_active", "k_cancel", "k_done", "k_ret_cancel",
                                    "k_pending")}}
        return derive(self.st["s05b_package_rows"], [row])[0]["pkg_rows"]

    def cells(self, rows: list[dict]) -> list[dict]:
        return derive(self.st["s05d_cells"], [dict(r) for r in rows])

    def decide(self, cells: list[dict]) -> list[dict]:
        return detect(self.st["s06a_detect"], cells)

    def pick(self, decisions: list[dict], **extra) -> dict:
        row = {"decisions": decisions, "guide": copy.deepcopy(table(self.pack, "ams_w4_inc_09_1_guidance")),
               "project_key": "FADS",
               "pl_in": None, "order_code": "000000000000000000000011", "codes_text": "", "orig_code": "",
               "split_code": "", "err1": "", "err2": "", "err3": "", "foreign_w": 0, "foreign_r": 0,
               "origin_status": "Hoàn tất", **extra}
        return derive(self.st["s06b_pick"], [row])[0]

    def run_packages(self, pkg_rows: list[dict]) -> dict:
        return self.pick(self.decide(self.cells(pkg_rows)))


def pkg_row(k: dict, rs_values: tuple, hd, hpc, tt="3", code="00925035") -> dict:
    """One package row as s05b_package_rows emits it, from a return state tuple of ``_inc091_oracle.RET``."""
    rf, tr, inc, dm, tot, found, pst, p13, a13 = rs_values
    return {"code": code, "name": "BH", "gate": "", "hd": hd, "status_name": "", "tt": tt, "hpc": hpc,
            "read_failed": rf, "truncated": tr, "incomplete": inc, "details_missing": dm, "total_raw": tot,
            "pkg_found": found, "pkg_status": pst, "pkg_13": p13, "all_13": a13, "return_text": "", "unread": 0,
            **{c: k[c] for c in ("k_trans", "k_active", "k_cancel", "k_done", "k_pending")}}


def warranty_answer(order_code: str, contracts: list[dict], state: str = "ok") -> dict:
    """aegis passthrough (nháp 12): ``{items: dòng thô 10 khoá}`` — KHÔNG envelope/cờ. ``contractNumberProvider``
    mang giá trị nguồn mà s03b đổi thành hpc: True → chuỗi khác rỗng, False → khoảng trắng, None → vắng khoá,
    kiểu khác ⇒ hpc null. ``state``: foreign thêm một dòng mã khác; truncated = 100 dòng."""
    items = []
    for c in contracts:
        row = {"orderCode": order_code, "warrantyItemName": "BH", "statusName": "x", "providerName": "Boltech",
               "startDate": None, "endDate": None,
               **{k: c[k] for k in ("warrantyItemCode", "statusCode", "transType") if k in c}}
        hpc = c.get("hasProviderContract")
        if hpc is True:
            row["contractNumberProvider"] = "CNP-MOCK-9201"
        elif hpc is False:
            row["contractNumberProvider"] = "  "
        elif hpc is not None:
            row["contractNumberProvider"] = hpc if not isinstance(hpc, str) else 0
        items.append(row)
    if state == "foreign":
        proto = dict(items[0]) if items else {"orderCode": order_code, "warrantyItemCode": "00925035",
                                              "transType": "3"}
        proto["orderCode"] = "999900000000000000000999"
        items.append(proto)
    if state == "truncated":
        proto = dict(items[0]) if items else {"orderCode": order_code, "warrantyItemCode": "00925035",
                                              "transType": "3"}
        items += [dict(proto) for _ in range(100 - len(items))]
    return {"items": items}


def return_answer(order_code: str, docs: list[dict], state: str = "ok") -> dict:
    """aegis passthrough: ``{items: bản ghi PHẲNG theo response.select}`` (orderCode, orderReturnId,
    orderReturnCode, status, orderReturnStatusName, createdDate, shopName, details) — KHÔNG envelope/cờ.
    ``docs``: mỗi phần tử là phần phiếu trả của một bản ghi ({} = đơn chưa có phiếu trả).
    ``state``: foreign thêm một bản ghi mã khác; truncated = 51 dòng đúng mã (sau lọc > 50)."""
    items = [{"orderCode": order_code, **r} for r in docs]
    if state == "foreign":
        items.append({**(items[0] if items else {"status": 4}), "orderCode": "999900000000000000000999"})
    if state == "truncated":
        proto = items[0] if items else {"orderCode": order_code, "status": 4}
        items += [dict(proto) for _ in range(51 - len(items))]
    return {"items": items}
