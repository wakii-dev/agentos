"""INC-09.1 1.6.0 (spec ams-inc-09-1-aegis 11.B / 11.H / 11.N, #2176; spec CHƯA được duyệt) — bảng chân trị chạy
BIỂU THỨC CỦA PACK THÀNH PHẨM qua engine thật (derive_column, rule_table_decision, pandas — None đi qua pandas), so với
kỳ vọng VIẾT TAY của mô phỏng nháp 11 (``_inc091_oracle``): 316 kịch bản cả đơn, 375 tổ hợp gói, 43 + 6 ca sai kiểu
qua cổng output thật của hub (contract_view + drop_undeclared + validate_schema) với output_schema của fixture. Mỗi
lỗi cố ý (19 loại của 11b, 11 loại của 11d/11e + 4 loại thêm) áp lên BẢN SAO TRONG BỘ NHỚ của pack thật và phải làm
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
    w = P.warranty_answer(origin["orig_code"], s["contracts_by"].get(origin["orig_code"], []), state)
    k = pl.contracts(origin, w)
    if k["gate"]:
        out["final"] = k["gate"]
        return out
    pkgs = k["pkgs"]
    rows = []
    for p in pkgs:
        rows.append(P.pkg_row(pl.k, O.RET[s["returns"].get(p["code"], "pending_1")], p["hd"], p["hpc"], p["tt"],
                              p["code"]))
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
        exp = O.oracle_pkg(rs, hd, hpc)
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
    ws = warranty_schema or _schema("ict-warranty-read", "getTransactionsByOrderCode")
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
            bad.append(f"{name}: hub chặn bảo hành ({w})")
            continue
        for blob in (a, b, w):
            if "BC-SECRET" in repr(blob):
                bad.append(f"{name}: barcode lọt qua hub")
        ks = [{k: it.get(k) for k in ("warrantyItemCode", "statusCode", "transType", "hasProviderContract")}
              for it in w["items"]]
        s = O.sc(name, a, "ok" if b is not None else "none", b, contracts_by={O.A: ks, O.B: ks})
        got = run_order(pl, s)["final"]
        if got != want:
            bad.append(f"{name}: {got} != {want}")
    return bad


# ── base truth tables ────────────────────────────────────────────────────────────────────────────────────────
def test_the_316_order_scenarios_match_the_hand_written_oracle():
    assert len(_scen()) == 316
    assert check_orders() == []


def test_the_375_package_combinations_match_the_hand_written_oracle():
    assert len(O.pkg_combos()) == 375
    assert check_packages() == []


def test_43_wrong_types_go_through_the_hub_gate_to_b7_b8_b9_and_no_barcode_leaks():
    assert len(O.f1_cases()) == 43
    assert check_f1() == []
    assert check_f1(select=O.passthrough_select) == []  # aegis passing an object through: closed object drops it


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


ORDERS, PACKAGES, F1 = check_orders, check_packages, check_f1
MUTATIONS = {
    # nháp 11 (a)–(g) + 502 business (11b)
    "(a) HĐ1 + đơn trả chưa xong ⇒ AMS": (patch("s05d_cells", "cell",
        "'none_active' if col['r_state'] == 'only_13' else 'active_other'",
        "'none_active' if col['r_state'] in ['only_13', 'pending'] else 'active_other'"), PACKAGES),
    "(b) mọi đơn trả 13 + HĐ1 ⇒ không ra C17": (rule_values("contract_active_returns_cancelled", ["nobody"]),
                                                PACKAGES),
    "(c) thiếu đơn trả ⇒ ICT5": (patch("s05d_cells", "cell", "'q1_ams' if col['rri'] == 1 else ", ""), PACKAGES),
    "(g) C14 trước mã ICT5": (set_prio("return_data_incomplete", 0), ORDERS),
    # e2627
    "bỏ kiểm hai chiều": (patch("s01d_origin", "trace", " or col['b_base'] != col['a_code']", ""), ORDERS),
    "tra hợp đồng bằng mã đơn tách": (patch("s01d_origin", "orig",
        "(col['trace'] == 'pair' and col['a_kind'] != 'split')", "(col['trace'] == 'pair')"), ORDERS),
    "bỏ transType": (many(patch("s03b_contracts", "trans_ok", "map_value('transType', k, None) != col['k_trans']",
                                "False"),
                          patch("s05d_cells", "cell", " and col['tt'] == col['k_trans']", ""),
                          patch("s03b_contracts", "k_ok", "cell_text(map_value('transType', k, None)) == "
                                "map_value('transType', k, None) and ", "")), ORDERS),
    "bỏ hasProviderContract": (patch("s05d_cells", "hpc_true",
        "1 if col['hpc'] == True and cell_text(col['hpc']) == 'True' else 0", "1"), PACKAGES),
    "warrantyDetails thiếu = không có Boltech": (patch("s03b_contracts", "wd",
        "map_value('warrantyDetails', col['orig'], None)",
        "map_value('warrantyDetails', col['orig'], None) or [{'itemCode': cell_text(map_value('warrantyItemCode', k, "
        "''))} for k in col['contracts']]"), ORDERS),
    "một gói đạt thay vì mọi gói": (set_prio("resolved", 1), ORDERS),
    "đi tiếp sang đơn thứ ba": (patch("s01b_trace", "need_b", "col['a_base_kind'] == 'ok'",
                                      "col['a_base_kind'] in ['ok', 'bad']"), ORDERS),
    "bỏ kiểm dòng hàng": (many(patch("s03b_contracts", "gate", "col['w_set'] == col['k_set'] == col['l_set']",
                                     "col['w_set'] == col['k_set']"),
                               patch("s03b_contracts", "counts_ok", " and col['w_cnt'][c] == col['q_sum'][c]", "")),
                          ORDERS),
    "bỏ kiểm warrantyDetails": (many(patch("s03b_contracts", "gate", "col['w_set'] == col['k_set'] == col['l_set']",
                                           "col['k_set'] == col['l_set']"),
                                     patch("s03b_contracts", "gate", "len(col['wl']) == 0 or ", ""),
                                     patch("s03b_contracts", "w_set",
                                           "sorted(set([map_value('itemCode', d, '') for d in col['wl']])) if "
                                           "col['wd_ok'] == 1 else []",
                                           "sorted(set([cell_text(map_value('warrantyItemCode', k, '')) for k in "
                                           "col['contracts']]))")), ORDERS),
    "ghép theo tên": (patch("s03b_contracts", "k_set", "map_value('warrantyItemCode', k, '')",
                            "map_value('warrantyItemName', k, '')"), ORDERS),
    "bỏ phép so trùng mã khác kết quả (C18)": (patch("s06b_pick", "dup", "> 1]) > 0 else 0", "> 99]) > 0 else 0"),
                                               ORDERS),
    "C6 / C7 hợp đồng 2 thành 1": (set_const("contract_cancelled", 1), PACKAGES),
    "đơn trả xong 4 thành 3": (set_const("return_done", 3), PACKAGES),
    "bỏ cổng B5 (100 dòng)": (patch("s03b_contracts", "w_state", "'truncated' if", "'ok' if"), ORDERS),
    "bỏ cổng B6 (bảo hành rỗng)": (patch("s03b_contracts", "gate", "'B6' if len(col['contracts']) == 0 else",
                                         "'B6' if False else"), ORDERS),
    # 11d / 11e (kiểu + hằng)
    "bảng hằng split_order_type = 7 (số)": (set_const("split_order_type", 7), None),
    "bảng hằng boltech_trans_type = 3 (số)": (set_const("boltech_trans_type", 3), None),
    "bảng hằng boltech_trans_type = «1»": (set_const("boltech_trans_type", "1"), ORDERS),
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
    return bool(suite(pack))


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
    ws = copy.deepcopy(_schema("ict-warranty-read", "getTransactionsByOrderCode"))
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


def test_a_service_passing_a_float_trans_type_through_is_a_held_schema_fault():
    from services.runtime import run_faults as rf
    ws = _schema("ict-warranty-read", "getTransactionsByOrderCode")
    # 3.0 is an integer for JSON Schema (11.N) — it passes the gate and the rule makes it B8; 3.5 does not pass
    for raw in (3.5, {"v": "3"}, ["3"]):
        st, cls = hub_gate(P.warranty_answer(O.A, [O.contract(tt=raw)]), ws)
        assert (st, cls) == ("fault", rf.SYSTEM), raw
        assert hub_gate(P.warranty_answer(O.A, [O.contract(tt=O.service_trans(raw))]), ws)[0] == "ok"
    assert hub_gate(P.warranty_answer(O.A, [O.contract(tt=3.0)]), ws)[0] == "ok"
