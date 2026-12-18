"""INC-09.1 1.15.0 (spec ams-inc-09-1-aegis 12.B / 12.C / 11.B / 11.H / 11.N, #2176 / #3039 / #3215) — bảng chân trị chạy
BIỂU THỨC CỦA PACK THÀNH PHẨM qua engine thật (derive_column, rule_table_decision, pandas — None đi qua pandas), so với
kỳ vọng VIẾT TAY (``_inc091_oracle``): 357 kịch bản cả đơn, 400 tổ hợp gói, 44 + 6 ca sai kiểu
qua cổng output thật của hub (contract_view + drop_undeclared + validate_schema) với output_schema của fixture. Mỗi
lỗi cố ý (nhóm 11b / 11d / 11e + nhóm #3215) áp lên BẢN SAO TRONG BỘ NHỚ của pack thật và phải làm
bảng chân trị đỏ. Thuần (không PG, không conftest): ``pytest --noconftest``."""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from types import SimpleNamespace

import pytest

from services.tests import _inc091_oracle as O
from services.tests import _inc091_pipeline as P

ROOT = P.ROOT
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"


# ── the runner: one scenario through the pack's stages ────────────────────────────────────────────────────────
def run_order(pl: P.Pipeline, s: dict) -> dict:
    """Pack stages s01b → s01d → s03b → s05b → s05d → s06a → s06b on scenario ``s`` (oracle shape)."""
    origin = pl.trace(s["a"] or None, s["b"], s["b_read"])
    out = {"need_b": origin["need_b"], "lookup": origin["orig_code"], "trace": origin["trace"]}
    if origin["gate"]:
        gate = origin["gate"][:2] if origin["gate"].startswith("B3") else origin["gate"]  # B3a/B3m/B3w = B3
        out["final"] = "held" if s["b_read"] == "sys" and gate == "B2" else gate
        return out
    state = s["w_state"] if s["w_state"] in ("foreign", "truncated") else "ok"
    w = None if s["w_state"] == "unread" else P.warranty_answer(  # None = the soft warranty read failed
        origin["orig_code"], s["contracts_by"].get(origin["orig_code"], []), state)
    k = pl.contracts(origin, w)
    if k["gate"]:
        out["final"] = k["gate"]
        return out
    pkgs = k["pkgs"]
    rows = []
    for p in pkgs:
        rows.append({**P.pkg_row(pl.k, O.RET[s["returns"].get(p["code"], "pending_1")], p["hd"], p["hpc"], p["tt"],
                                 p["code"]), "unread": p["unread"]})
    if s["r_foreign"]:
        rows = [{**rows[0], "gate": "B4b"}]
    pick = pl.run_packages(rows)
    out["final"] = O.CODE.get(pick["final"], pick["final"]) if pick["final"] in O.CODE else pick["code"]
    return out


@lru_cache(maxsize=1)
def _scen():
    return O.scenarios()


def check_orders(pack: dict | None = None) -> list[str]:
    pl = P.Pipeline(copy.deepcopy(pack) if pack else None)
    bad = []
    for s in _scen():
        got = run_order(pl, s)
        if got["final"] != s["exp"]:
            bad.append(f"{s['name']}: {got['final']} != {s['exp']}")
        if got["need_b"] != s["exp_need_b"]:
            bad.append(f"{s['name']}: need_b {got['need_b']} != {s['exp_need_b']}")
        if s["exp_lookup"] and got["lookup"] != s["exp_lookup"]:
            bad.append(f"{s['name']}: tra hợp đồng theo {got['lookup']} != {s['exp_lookup']}")
    return bad


# ── s05b on RAW OrderReturnIndex docs (nháp 12: no envelope — flags computed in the expression) ────────────────
def ret_doc(code="RT-1", status=4, created="2026-11-17T12:00:00", shop="Shop mẫu", pkgs=("00925035",), **kw):
    """Phần phiếu trả của một bản ghi (phẳng, camelCase — response.select của aegis ict-return-read)."""
    doc = {"orderReturnId": "796f2e57-0000-0000-0000-000000000001", "orderReturnCode": code, "status": status,
           "orderReturnStatusName": kw.get("status_name", "Hoàn thành"), "createdDate": created, "shopName": shop,
           "details": [{"warrantyDetails": [{"itemCode": c, "itemCodeRoot": "SKU-X"} for c in pkgs]}]}
    for k, v in kw.items():
        if k != "status_name":
            if v == "__del__":
                doc.pop(k, None)
            else:
                doc[k] = v
    return doc


def _s05b(pl: P.Pipeline, returns, pkgs=None, gate="") -> dict:
    k = pl.k
    row = {"gate1": gate, "w_read": "ok", "pkgs": pkgs if pkgs is not None
           else [{"code": "00925035", "name": "BH", "hd": 2, "status_name": "", "tt": "3", "hpc": True,
                  "unread": 0}],
           "lookup": O.A, "r_items": P.answer(returns),
           **{c: k[c] for c in ("k_split", "k_trans", "k_active", "k_cancel", "k_done", "k_ret_cancel",
                                "k_pending")}}
    return P.derive(pl.st["s05b_package_rows"], [row])[0]


def check_s05b(pack: dict | None = None) -> list[str]:
    pl = P.Pipeline(copy.deepcopy(pack) if pack else None)
    bad = []

    def want(name, cond, got):
        if not cond:
            bad.append(f"{name}: {got}")

    r = _s05b(pl, P.return_answer(O.A, [ret_doc()]))
    want("bình thường", r["r_failed"] == 0 and r["total_raw"] == 1 and len(r["rets"]) == 1
         and r["foreign_n"] == 0 and r["r_trunc"] is False and r["r_incomplete"] == 0
         and r["r_missing"] == 0 and r["all_13"] is False, r["pkg_rows"][0]["pkg_found"])
    want("pkg_found", r["pkg_rows"][0]["pkg_found"] is True
         and r["pkg_rows"][0]["pkg_status"] == 4, r["pkg_rows"][0])
    want("return_text", "RT-1" in r["pkg_rows"][0]["return_text"], r["pkg_rows"][0]["return_text"])

    r = _s05b(pl, P.return_answer(O.A, [ret_doc()], state="foreign"))
    want("foreign: cờ + đếm", r["r_foreign"] == 1 and r["foreign_n"] == 1 and len(r["rets"]) == 1
         and r["total_raw"] == 2, (r["r_foreign"], r["foreign_n"]))
    want("foreign: B4b", r["pkg_rows"][0]["gate"] == "B4b", r["pkg_rows"][0]["gate"])

    r = _s05b(pl, P.return_answer(O.A, [ret_doc()], state="truncated"))
    want("truncated >50 sau lọc", r["r_trunc"] is True and r["total_raw"] == 51
         and len(r["rets50"]) == 50, (r["r_trunc"], r["total_raw"], len(r["rets50"])))

    r = _s05b(pl, {"tool_error": "call failed, status: 504"})
    want("tool_error: read_failed", r["r_failed"] == 1 and r["pkg_rows"][0]["read_failed"] == 1
         and "đọc đơn trả" in r["r_err"], r["r_err"])

    r = _s05b(pl, P.return_answer(O.A, [{}]))
    want("không khoá phiếu trả = chưa có phiếu", r["r_incomplete"] == 0 and r["r_missing"] == 0
         and r["r_foreign"] == 0 and r["all_13"] is False and r["pkg_rows"][0]["pkg_found"] is False,
         r["pkg_rows"][0])

    for key in ("status", "orderReturnCode"):
        doc = ret_doc()
        del doc[key]
        r = _s05b(pl, P.return_answer(O.A, [doc]))
        want(f"có phiếu mà thiếu {key}: incomplete", r["r_incomplete"] == 1
             and r["pkg_rows"][0]["incomplete"] is True, r["pkg_rows"][0])

    doc = ret_doc()
    del doc["details"]
    r = _s05b(pl, P.return_answer(O.A, [doc]))
    want("vắng Details: details_missing", r["r_missing"] == 1
         and r["pkg_rows"][0]["details_missing"] is True, r["pkg_rows"][0])

    r = _s05b(pl, P.return_answer(O.A, [ret_doc(code="RT-Cũ", created="2026-11-10T09:00:00", status=1),
                                        ret_doc(code="RT-Mới", created="2026-11-20T09:00:00", status=4)]))
    want("sắp mới nhất trước", "RT-Mới" in r["pkg_rows"][0]["return_text"], r["pkg_rows"][0]["return_text"])

    r = _s05b(pl, P.return_answer(O.A, [ret_doc(status=13)]))
    want("chỉ đơn hủy: all_13", r["all_13"] is True and r["pkg_rows"][0]["pkg_found"] is False, r["all_13"])

    r = _s05b(pl, P.return_answer(O.A, []))
    want("rỗng: không lỗi, không gói", r["r_failed"] == 0 and r["total_raw"] == 0
         and r["pkg_rows"][0]["pkg_found"] is False, r["pkg_rows"][0])

    # #3215: «gói nằm trong đơn trả huỷ» là cờ THEO GÓI (không còn «mọi đơn trả đã huỷ»)
    live_other = ret_doc(code="RT-L", status=1, created="2026-11-20T09:00:00", pkgs=("00925036",))
    r = _s05b(pl, P.return_answer(O.A, [ret_doc(code="RT-13", status=13, status_name="Đã hủy"), live_other]))
    row = r["pkg_rows"][0]
    want("gói chỉ ở đơn 13, đơn khác còn live: pkg_13", row["pkg_13"] is True and row["pkg_found"] is False
         and r["all_13"] is False, row)
    want("gói chỉ ở đơn 13: chữ cho người đọc nêu mã + tên trạng thái", "RT-13" in row["return_text"]
         and "Đã hủy" in row["return_text"], row["return_text"])
    r = _s05b(pl, P.return_answer(O.A, [ret_doc(code="RT-13", status=13, created="2026-11-10T09:00:00"),
                                        ret_doc(code="RT-L", status=1, created="2026-11-20T09:00:00")]))
    row = r["pkg_rows"][0]
    want("gói ở cả đơn 13 và đơn live: live thắng", row["pkg_found"] is True and row["pkg_status"] == 1
         and row["pkg_13"] is True and "RT-L" in row["return_text"], row)
    r = _s05b(pl, P.return_answer(O.A, [live_other]))
    want("đơn live không chứa gói: không found, không pkg_13", r["pkg_rows"][0]["pkg_found"] is False
         and r["pkg_rows"][0]["pkg_13"] is False, r["pkg_rows"][0])
    r = _s05b(pl, P.return_answer(O.A, [ret_doc(status=13, pkgs=("00925036",))]))
    want("đơn 13 chứa gói KHÁC: pkg_13 false", r["pkg_rows"][0]["pkg_13"] is False, r["pkg_rows"][0])
    return bad


def check_dup(pack: dict | None = None) -> list[str]:
    """C18 vẫn là lưới an toàn: cùng mã gói mà hai kết luận khác nhau ⇒ Monitor (dữ liệu thật không còn tới đây, nên dựng tay)."""
    pl = P.Pipeline(copy.deepcopy(pack) if pack else None)
    got = pl.pick([{"code": "00925035", "check_id": "return_done"}, {"code": "00925035", "check_id": "return_cancelled"}])
    return [] if (got["final"], got["route"]) == ("package_duplicate_conflict", "monitor") else [got["final"]]


def check_egress(pack: dict | None = None) -> list[str]:
    """12.G-2: contractNumberProvider / số hợp đồng KHÔNG BAO GIỜ tới output — s03b rows_derived không chứa."""
    pl = P.Pipeline(copy.deepcopy(pack) if pack else None)
    origin = pl.trace(O.order(O.A), None, "none")
    got = pl.contracts(origin, P.warranty_answer(O.A, [O.contract()]))
    blob = json.dumps(got, ensure_ascii=False, default=str)
    bad = []
    for leak in ("CNP-MOCK-9201", "contractNumberProvider"):
        if leak in blob:
            bad.append(f"s03b rows_derived chứa {leak}")
    for c in got["contracts"]:
        if "contractNumberProvider" in c:
            bad.append("dòng contracts còn mang contractNumberProvider")
    return bad


def check_packages(pack: dict | None = None) -> list[str]:
    pl = P.Pipeline(copy.deepcopy(pack) if pack else None)
    combos = O.pkg_combos()
    rows = [P.pkg_row(pl.k, O.RET[rs], hd, hpc, code=f"P{i:04d}") for i, (rs, hd, hpc) in enumerate(combos)]
    cells = pl.cells(rows)
    decided = pl.decide(cells)
    by = {}
    for d in decided:
        by.setdefault(d["code"], []).append(d["check_id"])
    bad = []
    for i, (rs, hd, hpc) in enumerate(combos):
        exp = O.oracle_pkg(rs)  # the contract (hd / hpc) is evidence only — it never decides a package (Q4)
        got = by.get(f"P{i:04d}", [])
        if got != [exp]:
            bad.append(f"{rs}/HĐ{hd}/hpc={hpc!r}: {got} != [{exp}]")
    return bad


# ── F-1: through the hub's real output gate with the FIXTURE's output_schema ───────────────────────────────────
def _schema(server: str, tool: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == tool)["output_schema"]


def hub_gate(output: dict, schema: dict) -> tuple[str, object]:
    from services.runtime import run_faults as rf
    from services.runtime.tools.mcp_arg_validate import drop_undeclared, validate_schema
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_wire import contract_view

    policy = SimpleNamespace(is_write=False, output_schema=schema, server_key="srv", tool_name="t")
    try:
        out = drop_undeclared(contract_view(output, schema), policy)
        validate_schema(out, schema, what="Kết quả trả về")
        return "ok", out
    except McpCallError as exc:
        return "fault", rf.classify(exc.reason, exc.code)


def check_f1(pack: dict | None = None, order_schema: dict | None = None, warranty_schema: dict | None = None,
             select=O.gjson_select) -> list[str]:
    os_ = order_schema or _schema("ict-order-read", "getOrderTraceByOrderCode")
    ws = warranty_schema or _schema("ict-warranty-read", "getWarrantyTransactionsByOrderCode")
    pl = P.Pipeline(copy.deepcopy(pack) if pack else None)
    bad = []
    for name, a_raw, b_raw, contracts, want in O.f1_cases():
        st, a = hub_gate(select(a_raw), os_)
        if st == "fault":
            bad.append(f"{name}: hub chặn đơn A ({a})")
            continue
        b = None
        if b_raw is not None:
            st, b = hub_gate(select(b_raw), os_)
            if st == "fault":
                bad.append(f"{name}: hub chặn đơn B ({b})")
                continue
        st, w = hub_gate(P.warranty_answer(O.A, contracts or [O.contract()]), ws)
        if st == "fault":
            if want != "held":  # nháp 12: giá trị thô sai kiểu = lỗi schema nền tảng giữ — kỳ vọng «held»
                bad.append(f"{name}: hub chặn bảo hành ({w})")
            continue
        if want == "held":
            bad.append(f"{name}: lẽ ra cổng giữ (sai kiểu thô) nhưng qua được")
            continue
        for blob in (a, b, w):
            if "BC-SECRET" in repr(blob):
                bad.append(f"{name}: barcode lọt qua hub")
        ks = [{"warrantyItemCode": it.get("warrantyItemCode"), "statusCode": it.get("statusCode"),
               "transType": it.get("transType"),
               "hasProviderContract": O.service_hpc("contractNumberProvider" in it,
                                                  it.get("contractNumberProvider"))}
              for it in w["items"]]
        s = O.sc(name, a, "ok" if b is not None else "none", b, contracts_by={O.A: ks, O.B: ks})
        got = run_order(pl, s)["final"]
        if got != want:
            bad.append(f"{name}: {got} != {want}")
    return bad


# ── base truth tables ────────────────────────────────────────────────────────────────────────────────────────
def test_the_357_order_scenarios_match_the_hand_written_oracle():
    assert len(_scen()) == 357
    assert check_orders() == []


def test_the_400_package_combinations_match_the_hand_written_oracle():
    assert len(O.pkg_combos()) == 400
    assert check_packages() == []


def test_44_wrong_types_go_through_the_hub_gate_to_b7_b8_b9_held_and_no_barcode_leaks():
    assert len(O.f1_cases()) == 44
    assert check_f1() == []
    assert check_f1(select=O.passthrough_select) == []  # aegis passing an object through: closed object drops it


def test_s05b_computes_every_flag_on_raw_order_return_index_docs():
    assert check_s05b() == []


def test_the_contract_number_never_reaches_the_output_of_s03b():
    assert check_egress() == []


def test_an_object_or_array_in_a_scalar_field_is_a_schema_fault_the_platform_holds():
    from services.runtime import run_faults as rf
    schema = _schema("ict-order-read", "getOrderTraceByOrderCode")
    base = O.order(O.A)
    for name, patch in O.HELD:
        st, cls = hub_gate({**base, **patch}, schema)
        assert (st, cls) == ("fault", rf.SYSTEM), name
    for patch in ({"orderType": 7.0}, {"orderType": 7.5}, {"orderIdBase": 22.5},
                  {"details": [{"itemCode": O.P1, "quantity": 1.5}]}):
        assert hub_gate({**base, **patch}, schema)[0] == "ok", patch


def test_the_constants_stay_strings_through_the_table_and_pandas():
    k = P.consts(P.load_pack())
    assert (k["k_split"], k["k_trans"]) == ("7", "3") and isinstance(k["k_split"], str)
    assert (k["k_active"], k["k_cancel"], k["k_done"], k["k_ret_cancel"], k["k_pending"]) == (1, 2, 4, 13, [1, 2, 3])
    assert k["k_order_done"] == "4" and isinstance(k["k_order_done"], str)  # #3215: the one cell of «đạt Bước 4.1»
    assert k["k_ok"] == 1


# ── deliberate errors on an in-memory copy of the REAL pack ───────────────────────────────────────────────────
def _expr(pack: dict, sid: str, name: str) -> dict:
    step = P.steps(pack)[sid]
    return next(d for d in step["params"]["derivations"] if d["as"] == name)


def patch(sid: str, name: str, old: str, new: str):
    def apply(pack: dict) -> None:
        d = _expr(pack, sid, name)
        assert old in d["expr"], (sid, name, old)
        d["expr"] = d["expr"].replace(old, new)
    return apply


def set_const(col: str, value):
    def apply(pack: dict) -> None:
        P.table(pack, "ams_w4_inc_09_1_constants")[0][col] = value
    return apply


def set_prio(concl: str, prio: int):
    def apply(pack: dict) -> None:
        row = next(r for r in P.table(pack, "ams_w4_inc_09_1_guidance") if r["conclusion"] == concl)
        row["priority"] = prio
    return apply


def rule_values(rule: str, values: list):
    def apply(pack: dict) -> None:
        r = next(x for x in P.steps(pack)["s06a_detect"]["params"]["rules"] if x["id"] == rule)
        r["conditions"][0]["value"] = values
    return apply


def many(*fns):
    def apply(pack: dict) -> None:
        for f in fns:
            f(pack)
    return apply


def check_order_status_text(pack: dict | None = None) -> list[str]:
    """#3215 (review P2-1): the order status the ticket note and the evidence image show is the VIETNAMESE name read
    from the status table by the CODE, whatever name (English on the real system) upstream sends."""
    pl = P.Pipeline(copy.deepcopy(pack) if pack else None)
    bad = []
    for code, upstream, vi in ((4, "Completed", "Hoàn tất"), (3, "FullReturn", "Trả hàng toàn phần"),
                               (5, "PartialReturn", "Trả hàng một phần"), (2, "Cancelled", "Hủy")):
        got = pl.trace(O.order(O.A, orderStatus=code, orderStatusName=upstream), None, "ok")["order_status"]
        if got != vi:
            bad.append(f"mã {code} ({upstream}): hiện «{got}», cần «{vi}»")
    got = pl.trace(O.order(O.A, orderStatus=99, orderStatusName="Whatever"), None, "ok")["order_status"]
    if got != "không rõ":
        bad.append(f"mã lạ: hiện «{got}»")
    return bad


def check_order_done_known(pack: dict | None = None) -> list[str]:
    """#3215 (review P3-7): an order_done that is not a code of the status table stops the run (fail-loud) instead
    of turning every known order into N1."""
    pack = copy.deepcopy(pack) if pack else P.load_pack()
    P.table(pack, "ams_w4_inc_09_1_constants")[0]["order_done"] = "77"
    try:
        P.consts(pack)
    except Exception:  # noqa: BLE001 - the OperationError of the pack's own check
        return []
    return ["order_done «77» (không có trong bảng trạng thái đơn) không dừng lượt chạy"]


ORDERS, PACKAGES, F1 = check_orders, check_packages, check_f1
STATUS_TEXT, DONE_KNOWN = check_order_status_text, check_order_done_known
S05B, EGRESS, DUP = check_s05b, check_egress, check_dup
MUTATIONS = {
    # #3215 — kết luận theo ĐƠN TRẢ của từng gói (mỗi dòng: bỏ bản sửa ⇒ bảng đỏ)
    "đơn trả chờ coi như không có": (patch("s05d_cells", "r_state", "col['pkg_status'] in col['k_pending']", "False"),
                                      PACKAGES),
    "gói chỉ ở đơn 13 coi như không tìm thấy": (patch("s05d_cells", "r_state", "col['pkg_13'] == True", "False"),
                                                 PACKAGES),
    "trạng thái lạ coi như đã xong": (patch("s05d_cells", "r_state", "('unknown' if col['pkg_found'] == True",
                                             "('done' if col['pkg_found'] == True"), PACKAGES),
    "bỏ cờ đọc lỗi / cắt đơn trả (C14)": (patch("s05d_cells", "cell", "'q1_ams' if col['rri'] == 1 else ", ""),
                                          PACKAGES),
    "hợp đồng quyết kết luận gói": (patch("s05d_cells", "cell", "'return_' + col['r_state']",
        "('return_' + col['r_state']) if col['hd'] in [col['k_active'], col['k_cancel']] else 'q1_ams'"), PACKAGES),
    "luật đơn trả huỷ không khớp": (rule_values("return_cancelled", ["nobody"]), PACKAGES),
    "luật đơn trả chờ không khớp": (rule_values("return_open_handoff", ["nobody"]), PACKAGES),
    "luật trạng thái lạ không khớp": (rule_values("return_status_unknown", ["nobody"]), PACKAGES),
    "bỏ cờ pkg_13 ở s05b": (patch("s05b_package_rows", "pkg_rows", "'pkg_13': h13 != None", "'pkg_13': False"),
                            S05B),
    "đơn trả huỷ chỉ xét đơn live": (patch("s05b_package_rows", "dead",
        "== col['k_ret_cancel']]", "== col['k_ret_cancel'] and False]"), S05B),
    "C14 sau Bước 5": (set_prio("return_data_incomplete", 21), ORDERS),
    "Bước 5 trước Monitor": (set_prio("return_open_handoff", 7), ORDERS),
    "đã xong thắng đang chờ": (set_prio("return_done", 19), ORDERS),
    "đã huỷ thắng đã xong": (set_prio("return_cancelled", 29), ORDERS),
    "không tìm thấy thắng đã huỷ": (set_prio("return_not_found", 29), ORDERS),
    "bỏ phép so trùng mã khác kết quả (C18)": (patch("s06b_pick", "dup", "> 1]) > 0 else 0", "> 99]) > 0 else 0"),
                                               DUP),
    # #3215 — Bước 4.1 (đơn gốc Hoàn tất) và N2 (không có dòng Bảo hành Boltech)
    "bỏ cổng N1 (mọi mã đều đạt)": (patch("s01d_origin", "gate", "col['st_raw'] != col['k_order_done']", "False"),
                                    ORDERS),
    "bỏ cổng B10 (mã lạ đi tiếp)": (patch("s01d_origin", "gate", "'B10' if col['st_ok'] == 0", "'B10' if False"),
                                    ORDERS),
    "mã trạng thái đọc từ đơn trên ticket, không từ đơn gốc": (patch("s01d_origin", "st_raw",
        "map_value('orderStatus', col['orig'], '')", "map_value('orderStatus', col['a'], '')"), ORDERS),
    "tập mã đạt viết cứng trong biểu thức": (patch("s01d_origin", "gate", "col['st_raw'] != col['k_order_done']",
                                                    "col['st_raw'] not in ['3', '4', '5']"), ORDERS),
    "mã ngoài bảng status_map vẫn đạt": (patch("s01d_origin", "st_ok", " and col['st_name'] != ''", ""), ORDERS),
    "N2 che B9 (bỏ vế hợp đồng đọc được)": (patch("s03b_contracts", "gate",
        "(col['w_read'] != 'ok' or len(col['contracts']) == 0)", "True"), ORDERS),
    "N2 không xét dòng hàng": (patch("s03b_contracts", "gate", "col['wd_ok'] == 1 and col['lines_ok'] == 1 and len(col['wl']) == 0",
                                     "col['wd_ok'] == 1 and len(col['wl']) == 0"), ORDERS),
    "bỏ cổng N2": (patch("s03b_contracts", "gate", "'N2' if col['wd_ok'] == 1", "'N2' if False and col['wd_ok'] == 1"),
                   ORDERS),
    # e2627 / nháp 11
    "bỏ kiểm hai chiều": (patch("s01d_origin", "trace", " or col['b_base'] != col['a_code']", ""), ORDERS),
    "tra hợp đồng bằng mã đơn tách": (patch("s01d_origin", "orig",
        "(col['trace'] == 'pair' and col['a_kind'] != 'split')", "(col['trace'] == 'pair')"), ORDERS),
    "bỏ transType": (many(patch("s03b_contracts", "trans_ok", "map_value('transType', k, None) != col['k_trans']",
                                "False"),
                          patch("s03b_contracts", "k_ok", "cell_text(map_value('transType', k, None)) == "
                                "map_value('transType', k, None) and ", "")), ORDERS),
    "warrantyDetails thiếu = không có Boltech": (patch("s03b_contracts", "wd",
        "map_value('warrantyDetails', col['orig'], None)",
        "map_value('warrantyDetails', col['orig'], None) or [{'itemCode': cell_text(map_value('warrantyItemCode', k, "
        "''))} for k in col['contracts']]"), ORDERS),
    "đi tiếp sang đơn thứ ba": (patch("s01b_trace", "need_b", "col['a_base_kind'] == 'ok'",
                                      "col['a_base_kind'] in ['ok', 'bad']"), ORDERS),
    "bỏ kiểm dòng hàng": (many(patch("s03b_contracts", "gate", "col['w_set'] != col['l_set'] or ", ""),
                               patch("s03b_contracts", "counts_ok", " and col['w_cnt'][c] == col['q_sum'][c]", "")),
                          ORDERS),
    "bỏ kiểm warrantyDetails": (many(patch("s03b_contracts", "gate", "col['w_set'] != col['l_set'] or (col['w_read'] == 'ok' and col['w_set'] != col['k_set'])",
                                           "col['k_set'] != col['l_set']"),
                                     patch("s03b_contracts", "w_set",
                                           "sorted(set([map_value('itemCode', d, '') for d in col['wl']])) if "
                                           "col['wd_ok'] == 1 else []",
                                           "sorted(set([cell_text(map_value('warrantyItemCode', k, '')) for k in "
                                           "col['contracts']]))")), ORDERS),
    "ghép theo tên": (patch("s03b_contracts", "k_set", "map_value('warrantyItemCode', k, '')",
                            "map_value('warrantyItemName', k, '')"), ORDERS),
    "đơn trả xong 4 thành 3": (set_const("return_done", 3), PACKAGES),
    "bỏ cổng B5 (100 dòng)": (patch("s03b_contracts", "w_state", "'truncated' if", "'ok' if"), ORDERS),
    "bỏ cổng B6 (bảo hành rỗng)": (patch("s03b_contracts", "gate", "'B6' if col['w_read'] == 'ok' and len(col['contracts']) == 0 else",
                                         "'B6' if False else"), ORDERS),
    # nháp 12 / R-51: cờ tính trên dòng thô trong biểu thức (không envelope)
    "bỏ lọc khớp khít orderCode (bảo hành)": (patch("s03b_contracts", "contracts",
        "cell_text(map_value('orderCode', x, '')) == cell_text(col['lookup'])", "True"), ORDERS),
    "đo truncated sai ngưỡng (bảo hành)": (patch("s03b_contracts", "w_state",
        "col['total_raw'] >= 100", "col['total_raw'] > 100"), ORDERS),
    "bỏ lọc khớp khít orderCode (đơn trả)": (patch("s05b_package_rows", "rets",
        "cell_text(map_value('orderCode', x, '')) == cell_text(col['lookup'])", "True"), S05B),
    "đo truncated trên 50 dòng đã cắt": (patch("s05b_package_rows", "r_trunc",
        "len(col['docs']) > 50", "len(col['rets50']) > 50"), S05B),
    "bỏ cờ thiếu Return (incomplete)": (patch("s05b_package_rows", "r_incomplete",
        "1 if len(", "0 if len("), S05B),
    # 11d / 11e (kiểu + hằng)
    "bảng hằng split_order_type = 7 (số)": (set_const("split_order_type", 7), None),
    "bảng hằng boltech_trans_type = 3 (số)": (set_const("boltech_trans_type", 3), None),
    "bảng hằng order_done = 4 (số)": (set_const("order_done", 4), None),
    "bảng hằng order_done rỗng": (set_const("order_done", ""), None),
    "order_done ngoài bảng trạng thái vẫn chạy": (patch("s00d_constants", "k_ok",
        " and len([r for r in (col['status_map'] or []) if r and cell_text(map_value('side', r, '')) == 'order' and "
        "cell_text(map_value('raw', r, '')) == col['k_order_done']]) == 1", ""), DONE_KNOWN),
    "tên trạng thái đơn lấy từ tên upstream": (patch("s01d_origin", "order_status",
        "([cell_text(map_value('name', r, '')) for r in (col['status_map'] or []) if r and cell_text(map_value('side', r, '')) == 'order' and cell_text(map_value('raw', r, '')) == cell_text(map_value('orderStatus', col['a'], ''))] + ['không rõ'])[0]",
        "cell_text(map_value('orderStatusName', col['a'], ''))[:60]"), STATUS_TEXT),
    "bảng hằng boltech_trans_type = «1»": (set_const("boltech_trans_type", "1"), ORDERS),
    "bảng hằng order_done = «3»": (set_const("order_done", "3"), ORDERS),
    "orderType so «07» như đơn tách": (patch("s01b_trace", "a_kind", "and not regex_match(col['a_type'], '^0*' + "
                                             "col['k_split'] + '$')", ""), ORDERS),
    "quantity chuỗi được nhận": (patch("s03b_contracts", "qty_ok", "cell_text(map_value('quantity', d, None)) != "
                                       "map_value('quantity', d, None) and ", ""), ORDERS),
    "quantity 1.5 được nhận": (patch("s03b_contracts", "qty_ok", " and num(map_value('quantity', d, 0)) == "
                                     "int(num(map_value('quantity', d, 0)))", ""), F1),
}


def _red(name: str) -> bool:
    fn, suite = MUTATIONS[name]
    pack = copy.deepcopy(P.load_pack())
    fn(pack)
    if suite is None:  # a constant of the wrong type: the constants step itself stops the run
        try:
            P.consts(pack)
        except Exception:  # noqa: BLE001 - the OperationError of the pack's own type check
            return True
        return False
    try:
        return bool(suite(pack))
    except Exception:  # noqa: BLE001 - a mutation that crashes the engine is caught loudly too (e.g. no package rows)
        return True


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_every_deliberate_error_on_the_real_pack_turns_a_truth_table_red(name):
    assert _red(name), f"lỗi cố ý «{name}» không làm bảng chân trị đỏ"


SCHEMA_MUTATIONS = {
    "khai chặt orderType string|null": ("o", "orderType", {"type": ["string", "null"]}),
    "khai chặt orderIdBase string|null": ("o", "orderIdBase", {"type": ["string", "null"]}),
    "khai chặt warrantyDetails array|null": ("o", "warrantyDetails", "strict_wd"),
    "khai chặt details array|null": ("o", "details", "strict_details"),
    "khai chặt transType string|null": ("w", "transType", {"type": ["string", "null"]}),
    "khai chặt quantity number|null": ("q", "quantity", {"type": ["number", "null"]}),
    "nhánh object không đóng (barcode lọt)": ("open", "warrantyDetails", None),
}


@pytest.mark.parametrize("name", sorted(SCHEMA_MUTATIONS))
def test_a_strict_or_open_tool_contract_turns_the_f1_table_red(name):
    kind, field, value = SCHEMA_MUTATIONS[name]
    os_ = copy.deepcopy(_schema("ict-order-read", "getOrderTraceByOrderCode"))
    ws = copy.deepcopy(_schema("ict-warranty-read", "getWarrantyTransactionsByOrderCode"))
    if kind == "o":
        if value in ("strict_wd", "strict_details"):
            item = os_["properties"][field]["anyOf"][0]["items"]
            value = {"type": ["array", "null"], "items": item}
        os_["properties"][field] = value
    elif kind == "w":
        ws["properties"]["items"]["items"]["properties"][field] = value
    elif kind == "q":
        os_["properties"]["details"]["anyOf"][0]["items"]["properties"][field] = value
        os_["properties"]["details"]["anyOf"][1]["properties"][field] = value
    else:
        os_["properties"][field]["anyOf"][1]["additionalProperties"] = True
        assert check_f1(order_schema=os_, warranty_schema=ws, select=O.passthrough_select)
        return
    assert check_f1(order_schema=os_, warranty_schema=ws)


def test_aegis_turning_an_object_into_an_empty_list_turns_the_f1_table_red():
    def bad_select(raw):
        out = O.gjson_select(raw)
        for k in ("details", "warrantyDetails"):
            if k in raw and not isinstance(raw[k], list):
                out[k] = []
        return out
    assert check_f1(select=bad_select)


def test_a_raw_float_or_object_trans_type_is_a_held_schema_fault():
    from services.runtime import run_faults as rf
    ws = _schema("ict-warranty-read", "getWarrantyTransactionsByOrderCode")
    # nháp 12 (passthrough): 3.0 is an integer for JSON Schema (11.N) — it passes the gate and the pack's own
    # rule makes it B8; 3.5 / object / array are schema faults the platform holds (the OLD service hid them
    # as null — `service_trans` documents the difference)
    for raw in (3.5, {"v": "3"}, ["3"]):
        st, cls = hub_gate(P.warranty_answer(O.A, [O.contract(tt=raw)]), ws)
        assert (st, cls) == ("fault", rf.SYSTEM), raw
        assert hub_gate(P.warranty_answer(O.A, [O.contract(tt=O.service_trans(raw))]), ws)[0] == "ok"
    assert hub_gate(P.warranty_answer(O.A, [O.contract(tt=3.0)]), ws)[0] == "ok"


def test_the_order_status_in_the_texts_is_vietnamese_from_the_code_not_the_upstream_name():
    assert check_order_status_text() == []


def test_an_order_done_that_is_not_a_status_code_stops_the_run():
    assert check_order_done_known() == []
