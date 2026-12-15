"""INC-09.1 1.15.0 (#3215: chạy theo sheet «Bước mới») — kỳ vọng VIẾT TAY + dữ liệu dựng của các bảng chân trị (spec ams-inc-09-1-aegis 12.B / 12.C /
11.B / 11.H / 11.N, đã duyệt 10/12, #3039). Chép từ mô phỏng nháp 11 (tmp/inc091-ctx/out/sim-nhap11, -11b, -11d, -11e:
``oracle11``, ``oracle_order``, ``scenarios``, ``F1_CASES``, ``HELD``) — Python thuần, KHÔNG có biểu thức nào của
pack: test chạy biểu thức lấy từ pack thành phẩm (``_inc091_pipeline``) rồi so với các hàm ở đây. Nháp 12: aegis
passthrough — ``contract()`` vẫn mang ``hasProviderContract`` như MÔ HÌNH oracle; ``_inc091_pipeline.warranty_answer``
đổi nó thành ``contractNumberProvider`` thô đúng quy tắc hpc của s03b. Không test nào ở file này."""
from __future__ import annotations

import re

A = "000000000000000000000011"
B = "000000000000000000000022"
C3 = "000000000000000000000033"
PHONE = "SKU-PHONE-01"
P1, P2 = "00925035", "00925036"

# ── Kết luận theo TỪNG GÓI (#3215): chỉ nhìn đơn trả chứa gói; hợp đồng bảo hành không quyết ────────────────────
#: return state of a package → (read_failed, truncated, incomplete, details_missing, total_raw, pkg_found,
#: pkg_status, pkg_13, all_13) — the per-package facts s05b_package_rows derives (None goes through pandas).
RET = {
    "done_4": (0, False, False, False, 2, True, 4, False, False),
    "pending_1": (0, False, False, False, 1, True, 1, False, False),
    "pending_2": (0, False, False, False, 1, True, 2, False, False),
    "pending_3": (0, False, False, False, 1, True, 3, False, False),
    "only_13": (0, False, False, False, 2, False, None, True, True),
    "cancelled_other_live": (0, False, False, False, 2, False, None, True, False),
    "true_empty": (0, False, False, False, 0, False, None, False, False),
    "odd_status_5": (0, False, False, False, 1, True, 5, False, False),
    "odd_status_null": (0, False, False, False, 1, True, None, False, False),
    "active_no_pkg": (0, False, False, False, 1, False, None, False, False),
    "read_error": (1, None, None, None, None, False, None, None, None),
    "truncated_done": (0, True, False, False, 5000, True, 4, False, False),
    "truncated_pending": (0, True, False, False, 5000, True, 1, False, False),
    "truncated_only13": (0, True, False, False, 5000, False, None, True, True),
    "incomplete_data": (0, False, True, False, 1, False, None, False, False),
    "details_missing": (0, False, False, True, 1, False, None, False, False),
}
RRI = {"read_error", "truncated_done", "truncated_pending", "truncated_only13", "incomplete_data", "details_missing"}
HDS = [1, 2, 0, None, 3]
HPCS = (True, False, None, "true", 1)
#: conclusion → code of the sheet / spec; Monitor codes (priority 1–10) < C30 < C31 < C32 < C33
CODE = {"return_data_incomplete": "C14", "return_status_unknown": "C22", "return_open_handoff": "C30",
        "return_done": "C31", "return_cancelled": "C32", "return_not_found": "C33",
        "package_duplicate_conflict": "C18"}
PRIORITY = {"return_data_incomplete": 8, "return_status_unknown": 9, "package_duplicate_conflict": 10,
            "return_open_handoff": 20, "return_done": 30, "return_cancelled": 31, "return_not_found": 32}
#: route of each code the pack can end with (#3215): C30 → team (Bước 5); the other C/N → Bước 8 or Monitor
ROUTE = {"C14": "monitor", "C22": "monitor", "C18": "monitor", "C30": "team", "C31": "requester",
         "C32": "requester", "C33": "requester", "N1": "requester", "N2": "requester", "B10": "monitor"}


def oracle_pkg(rs: str) -> str:
    """Kết luận một gói, viết tay: chỉ đơn trả quyết; hợp đồng (hd / hpc / transType) không có mặt ở đây."""
    if rs in RRI:
        return "return_data_incomplete"
    if rs.startswith("pending"):
        return "return_open_handoff"
    if rs == "done_4":
        return "return_done"
    if rs in ("only_13", "cancelled_other_live"):
        return "return_cancelled"
    if rs in ("true_empty", "active_no_pkg"):
        return "return_not_found"
    return "return_status_unknown"  # odd_status_5 / odd_status_null: a live return of a status nobody knows


def pkg_combos() -> list[tuple]:
    """400 = 16 đơn trả × 5 HĐ × 5 hasProviderContract — hợp đồng thay đổi cũng không đổi kết luận gói."""
    return [(rs, hd, hpc) for rs in RET for hd in HDS for hpc in HPCS]


# ── cả đơn (sim-nhap11b) ───────────────────────────────────────────────────────────────────────────────────────
def order(code, otype="1", base="", lines=None, wd=None, **extra):
    o = {"orderCode": code, "orderStatus": 4, "orderStatusName": "Completed", "orderType": otype,
         "orderIdBase": base, "payments": [{"methods": [{"name": "Tiền mặt"}]}]}
    o["details"] = [{"itemCode": PHONE, "itemName": "Điện thoại mẫu", "quantity": 1},
                    {"itemCode": P1, "itemName": "Bảo hành mẫu 12 tháng", "quantity": 1}] if lines is None else lines
    o["warrantyDetails"] = [{"itemCode": P1, "itemName": "Bảo hành mẫu 12 tháng", "itemCodeRoot": PHONE}] \
        if wd is None else wd
    for k, v in extra.items():
        if v == "__del__":
            o.pop(k, None)
        else:
            o[k] = v
    return o


def contract(code=P1, st=2, tt="3", hpc=True, name="Bảo hành mẫu 12 tháng"):
    return {"warrantyItemCode": code, "warrantyItemName": name, "statusCode": st, "transType": tt,
            "hasProviderContract": hpc}


def sc(name, a, b_read="none", b=None, contracts_by=None, returns=None, w_state="ok", r_foreign=False,
       exp_need_b=0, exp_lookup=None, exp=None):
    return {"name": name, "a": a, "b_read": b_read, "b": b,
            "contracts_by": {A: [contract()]} if contracts_by is None else contracts_by,
            "returns": {P1: "done_4"} if returns is None else returns, "w_state": w_state,
            "r_foreign": r_foreign, "exp_need_b": exp_need_b, "exp_lookup": exp_lookup, "exp": exp}


#: Bước 4.1 — đúng mã «Hoàn tất» (một ô hằng ở bảng riêng của INC-09.1) và tập mã đã biết của bảng status_map (side order)
ORDER_DONE = "4"
STATUS_KNOWN = {"1", "2", "3", "4", "5", "6"}


def status_code(v) -> str:
    """Mã trạng thái đơn như người đọc: số nguyên (kể cả 4.0) và chuỗi chữ số đi nguyên; thiếu / bool / object ⇒ rác."""
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v == v and v.is_integer() else str(v)
    return v if isinstance(v, str) else "x"


def oracle_order(s) -> tuple[str, str]:
    """(mã kết quả, mã đơn tra hợp đồng) viết tay. «held» (lỗi hệ thống khi đọc đơn B) = B2 + nền tảng giữ."""
    def kind(v):
        if isinstance(v, str) and v == "7":
            return "split"
        if isinstance(v, str) and v != "" and v == v.strip() and v.lstrip("0") != "7":
            return "normal"
        return "bad"
    a = s["a"] or {}
    a_code = a.get("orderCode") or ""
    if not isinstance(a_code, str) or a_code == "":
        return "B3", ""
    ak, base = kind(a.get("orderType")), a.get("orderIdBase")
    if ak == "bad":
        return "B7", ""
    if base is None or base == "":
        if ak == "split":
            return "B7", ""
        orig = a
    else:
        if not (isinstance(base, str) and re.fullmatch(r"[0-9]{20,25}", base) and base != a_code):
            return "B7", ""
        if s["b_read"] == "biz":
            return "B2", ""
        if s["b_read"] == "sys":
            return "held", ""
        b = s["b"] or {}
        if s["b_read"] != "ok" or b.get("orderCode") != base or b.get("orderIdBase") != a_code:
            return "B7", ""
        bk = kind(b.get("orderType"))
        if bk == "bad" or (ak == "split") == (bk == "split"):
            return "B7", ""
        split = a if ak == "split" else b
        if split.get("warrantyDetails") != [] or not isinstance(split.get("warrantyDetails"), list):
            return "B7", ""
        orig = b if ak == "split" else a
    oc = orig["orderCode"]
    # Bước 4.1 (#3215, chủ UC 15/12): chỉ đơn GỐC ở trạng thái Hoàn tất; mã đọc từ đơn gốc, không từ đơn trên ticket
    st = status_code(orig.get("orderStatus"))
    if not re.fullmatch(r"[0-9]{1,3}", st) or st not in STATUS_KNOWN:
        return "B10", oc
    if st != ORDER_DONE:
        return "N1", oc
    w_ok = s["w_state"] != "unread"
    ks = s["contracts_by"].get(oc, []) if w_ok else []
    if s["w_state"] == "foreign":
        return "B4a", oc
    if s["w_state"] == "truncated":
        return "B5", oc
    lines, wd = orig.get("details"), orig.get("warrantyDetails")

    def items_ok(x):
        return isinstance(x, list) and all(isinstance(d, dict) and isinstance(d.get("itemCode"), str)
                                           and d.get("itemCode") != "" for d in x)
    if items_ok(wd) and items_ok(lines) and wd == [] and (not w_ok or not ks):
        return "N2", oc  # đơn gốc Hoàn tất mà không có dòng Bảo hành Boltech
    if w_ok and not ks:
        return "B6", oc
    if not items_ok(lines) or not items_ok(wd) or not all(isinstance(k.get("transType"), str)
                                                         and k.get("warrantyItemCode") for k in ks):
        return "B8", oc
    wset = {d["itemCode"] for d in wd}
    kset = {k["warrantyItemCode"] for k in ks}
    pk = wset | kset
    for d in lines:
        if d["itemCode"] in pk:
            q = d.get("quantity")
            if isinstance(q, bool) or not isinstance(q, (int, float)) or q < 1 or q != int(q):
                return "B8", oc
    lset = {d["itemCode"] for d in lines if d["itemCode"] in pk}
    if wset != lset or (w_ok and wset != kset):
        return "B9", oc
    for c in wset:
        nw = sum(1 for d in wd if d["itemCode"] == c)
        nk = sum(1 for k in ks if k["warrantyItemCode"] == c)
        nq = sum(d["quantity"] for d in lines if d["itemCode"] == c)
        if not (nw == nq and (not w_ok or nw == nk)):
            return "B9", oc
    if any(k["transType"] != "3" for k in ks):
        return "B9", oc
    if s["r_foreign"]:
        return "B4b", oc
    codes = [k["warrantyItemCode"] for k in ks] if w_ok else sorted(wset)
    concl = [(c, oracle_pkg(s["returns"].get(c, "pending_1"))) for c in codes]
    for code in {c for c, _ in concl}:
        if len({x for cc, x in concl if cc == code}) > 1:
            return "C18", oc
    best = min(concl, key=lambda x: PRIORITY[x[1]])[1]
    return CODE[best], oc


def scenarios() -> list[dict]:
    """Kịch bản cả đơn (sim-nhap11b ``scenarios``, viết lại #3215: Bước 4.1 theo đơn gốc, kết luận theo đơn trả)."""
    L = []
    add = L.append
    km = [{"itemCode": "KM-1", "itemName": "Quà", "quantity": 1}]
    add(sc("A không liên kết, đủ điều kiện", order(A), exp_lookup=A, exp="C31"))
    add(sc("A gốc / B tách", order(A, base=B), "ok", order(B, otype="7", base=A, wd=[], lines=km), exp_need_b=1,
           exp_lookup=A, exp="C31"))
    add(sc("A tách / B gốc (cùng kết luận)", order(A, otype="7", base=B, wd=[], lines=km), "ok", order(B, base=A),
           contracts_by={B: [contract()]}, exp_need_b=1, exp_lookup=B, exp="C31"))
    add(sc("B không trỏ về A", order(A, base=B), "ok", order(B, otype="7", base=C3, wd=[]), exp_need_b=1, exp="B7"))
    add(sc("B trỏ đơn thứ ba (không đọc tiếp)", order(A, base=B), "ok", order(B, otype="7", base=C3, wd=[]),
           exp_need_b=1, exp="B7"))
    add(sc("A = B (orderIdBase = chính A)", order(A, base=A), exp="B7"))
    add(sc("cả hai là đơn tách", order(A, otype="7", base=B, wd=[]), "ok", order(B, otype="7", base=A, wd=[]),
           exp_need_b=1, exp="B7"))
    add(sc("không đơn nào là đơn tách", order(A, base=B), "ok", order(B, base=A), exp_need_b=1, exp="B7"))
    add(sc("B rỗng", order(A, base=B), "empty", {}, exp_need_b=1, exp="B7"))
    add(sc("B không tìm thấy", order(A, base=B), "notfound", {}, exp_need_b=1, exp="B7"))
    add(sc("B lỗi nghiệp vụ (403/422)", order(A, base=B), "biz", None, exp_need_b=1, exp="B2"))
    add(sc("B lỗi hệ thống / hết phiên", order(A, base=B), "sys", None, exp_need_b=1, exp="held"))
    add(sc("A tách nhưng thiếu orderIdBase", order(A, otype="7", base=""), exp="B7"))
    add(sc("A tách, orderIdBase null", order(A, otype="7", base=None), exp="B7"))
    add(sc("đơn tách có gói", order(A, base=B), "ok", order(B, otype="7", base=A), exp_need_b=1, exp="B7"))
    add(sc("orderIdBase sai định dạng", order(A, base="12345"), exp="B7"))
    add(sc("orderIdBase là số", order(A, base=22), exp="B7"))
    add(sc("B.orderCode khác mã đã đọc", order(A, base=B), "ok", order(C3, otype="7", base=A, wd=[]),
           exp_need_b=1, exp="B7"))
    add(sc("A không tồn tại", {}, exp="B3"))
    for ot, exp in (("7", "B7"), (7, "B7"), ("07", "B7"), (None, "B7"), ("", "B7"), ("1", "C31")):
        add(sc(f"orderType A = {ot!r} (không liên kết)", order(A, otype=ot), exp_lookup=A if exp == "C31" else None,
               exp=exp))
    for ot, exp in (("7", "C31"), (7, "B7"), ("07", "B7"), (None, "B7")):
        add(sc(f"orderType B = {ot!r} (A gốc)", order(A, base=B), "ok", order(B, otype=ot, base=A, wd=[]),
               exp_need_b=1, exp=exp))
    add(sc("warrantyDetails thiếu", order(A, warrantyDetails="__del__"), exp="B8"))
    add(sc("warrantyDetails null", order(A) | {"warrantyDetails": None}, exp="B8"))
    add(sc("warrantyDetails là object", order(A) | {"warrantyDetails": {"itemCode": P1}}, exp="B8"))
    add(sc("warrantyDetails rỗng", order(A, wd=[]), exp="B9"))
    add(sc("details thiếu", order(A, details="__del__"), exp="B8"))
    add(sc("details phần tử thiếu itemCode", order(A, lines=[{"itemName": "x", "quantity": 1}]), exp="B8"))
    add(sc("gói chỉ có ở dòng hàng", order(A, wd=[]), exp="B9"))
    add(sc("gói chỉ có ở warrantyDetails", order(A, lines=[{"itemCode": PHONE, "itemName": "Máy", "quantity": 1}]),
           exp="B9"))
    add(sc("đơn sau khi trả mất dòng gói (rủi ro, AMS)",
           order(A, lines=[{"itemCode": PHONE, "itemName": "Máy", "quantity": 1}]), exp="B9"))
    add(sc("có ở dòng hàng + hợp đồng, thiếu ở warrantyDetails", order(A, lines=[
        {"itemCode": P1, "itemName": "BH", "quantity": 1}, {"itemCode": P2, "itemName": "BH2", "quantity": 1}],
        wd=[{"itemCode": P1}]), contracts_by={A: [contract(), contract(code=P2)]},
        returns={P1: "done_4", P2: "done_4"}, exp="B9"))
    add(sc("có ở hai nơi nhưng không có hợp đồng", order(A, lines=[
        {"itemCode": PHONE, "itemName": "Máy", "quantity": 1}, {"itemCode": P1, "itemName": "BH", "quantity": 1},
        {"itemCode": P2, "itemName": "BH2", "quantity": 1}], wd=[{"itemCode": P1, "itemName": "BH"},
                                                              {"itemCode": P2, "itemName": "BH2"}]), exp="B9"))
    add(sc("gói không khớp hợp đồng", order(A), contracts_by={A: [contract(code=P2)]}, exp="B9"))
    add(sc("cùng tên khác mã (không ghép theo tên)", order(A), contracts_by={A: [contract(code=P2)]}, exp="B9"))
    add(sc("cùng mã khác tên (ghép theo mã)", order(A), contracts_by={A: [contract(name="Tên khác")]}, exp="C31"))
    two_lines = [{"itemCode": PHONE, "itemName": "Máy", "quantity": 2}, {"itemCode": P1, "itemName": "BH", "quantity": 2}]
    two_wd = [{"itemCode": P1, "itemName": "BH"}, {"itemCode": P1, "itemName": "BH"}]
    add(sc("trùng mã gói, cùng kết quả", order(A, lines=two_lines, wd=two_wd),
           contracts_by={A: [contract(), contract()]}, exp="C31"))
    add(sc("trùng mã gói, hợp đồng khác nhau (cùng đơn trả ⇒ cùng kết luận)", order(A, lines=two_lines, wd=two_wd),
           contracts_by={A: [contract(), contract(hpc=False)]}, exp="C31"))
    add(sc("trùng mã gói, số lượng lệch", order(A, lines=two_lines, wd=two_wd), contracts_by={A: [contract()]},
           exp="B9"))
    add(sc("quantity là chuỗi", order(A, lines=[{"itemCode": P1, "itemName": "BH", "quantity": "1"}]), exp="B8"))
    add(sc("quantity = 0", order(A, lines=[{"itemCode": P1, "itemName": "BH", "quantity": 0}]), exp="B8"))
    add(sc("vừa gói «3» vừa gói khác (owner chưa quyết, AMS)", order(A, lines=[
        {"itemCode": P1, "itemName": "BH", "quantity": 1}, {"itemCode": P2, "itemName": "BH2", "quantity": 1}],
        wd=[{"itemCode": P1}, {"itemCode": P2}]), contracts_by={A: [contract(), contract(code=P2, tt="1")]},
        exp="B9"))
    add(sc("bảo hành lẫn đơn khác", order(A), w_state="foreign", exp="B4a"))
    add(sc("bảo hành 100 dòng", order(A), w_state="truncated", exp="B5"))
    add(sc("bảo hành rỗng", order(A), contracts_by={A: []}, exp="B6"))
    add(sc("đơn trả lẫn đơn khác", order(A), r_foreign=True, exp="B4b"))
    add(sc("warrantyDetails thiếu + bảo hành rỗng ⇒ B6 trước", order(A, warrantyDetails="__del__"),
           contracts_by={A: []}, exp="B6"))
    for tt, exp in (("3", "C31"), (3, "B8"), (None, "B8"), ("1", "B9"), ("", "B9")):
        add(sc(f"transType = {tt!r}", order(A), contracts_by={A: [contract(tt=tt)]}, exp=exp))
    for hpc, exp in ((True, "C31"), (False, "C31"), (None, "C31"), ("true", "C31"), ("True", "C31"), (1, "C31")):
        add(sc(f"hasProviderContract = {hpc!r}", order(A), contracts_by={A: [contract(hpc=hpc)]}, exp=exp))
    ml = [{"itemCode": P1, "itemName": "BH", "quantity": 1}, {"itemCode": P2, "itemName": "BH2", "quantity": 1}]
    mw = [{"itemCode": P1}, {"itemCode": P2}]
    add(sc("2 gói: hợp đồng một gói thiếu hasProviderContract (không quyết)", order(A, lines=ml, wd=mw),
           contracts_by={A: [contract(), contract(code=P2, hpc=None)]}, returns={P1: "done_4", P2: "done_4"},
           exp="C31"))
    add(sc("2 gói: đều đạt", order(A, lines=ml, wd=mw), contracts_by={A: [contract(), contract(code=P2)]},
           returns={P1: "done_4", P2: "done_4"}, exp="C31"))
    add(sc("2 gói: một gói đơn trả chưa xong + HĐ2", order(A, lines=ml, wd=mw),
           contracts_by={A: [contract(), contract(code=P2)]}, returns={P1: "done_4", P2: "pending_1"}, exp="C30"))
    add(sc("2 gói: một gói thiếu dữ liệu đơn trả", order(A, lines=ml, wd=mw),
           contracts_by={A: [contract(), contract(code=P2, st=1)]}, returns={P1: "read_error", P2: "pending_1"},
           exp="C14"))
    add(sc("C30 qua cổng mới (đơn trả chưa xong)", order(A), returns={P1: "pending_1"}, exp="C30"))
    add(sc("C32 qua cổng mới (chỉ đơn trả hủy)", order(A), returns={P1: "only_13"}, exp="C32"))
    add(sc("C33 qua cổng mới (rỗng thật)", order(A), returns={P1: "true_empty"}, exp="C33"))
    add(sc("C30 hợp đồng còn hiệu lực", order(A), contracts_by={A: [contract(st=1)]}, returns={P1: "pending_1"}, exp="C30"))
    add(sc("C32 hợp đồng còn hiệu lực", order(A), contracts_by={A: [contract(st=1)]}, returns={P1: "only_13"}, exp="C32"))
    add(sc("C31 hợp đồng còn hiệu lực", order(A), contracts_by={A: [contract(st=1)]}, exp="C31"))
    add(sc("C14 qua cổng mới", order(A), returns={P1: "read_error"}, exp="C14"))
    # ── Bước 4.1: trạng thái đơn GỐC (chủ UC 15/12) ───────────────────────────────────────────────────────────
    for st, exp in ((4, "C31"), ("4", "C31"), (4.0, "C31"), (1, "N1"), (2, "N1"), (3, "N1"), (5, "N1"), (6, "N1"),
                    (99, "B10"), (7, "B10"), (0, "B10"), ("4.0", "B10"), ("x", "B10"), ("", "B10"), (True, "B10"),
                    (None, "B10"), (4.5, "B10"), ("__del__", "B10"), (1000, "B10"), ({"v": 4}, "B10")):
        add(sc(f"orderStatus của đơn gốc = {st!r}", order(A, orderStatus=st), exp=exp))
    add(sc("mã trạng thái nhìn đơn GỐC (A tách = 3, B gốc = 4 ⇒ đi tiếp)", order(A, otype="7", base=B, wd=[], lines=km,
                                                                                   orderStatus=3), "ok",
           order(B, base=A, orderStatus=4), contracts_by={B: [contract()]}, exp_need_b=1, exp_lookup=B, exp="C31"))
    add(sc("mã trạng thái nhìn đơn GỐC (A gốc = 3, B tách = 4 ⇒ N1)", order(A, base=B, orderStatus=3), "ok",
           order(B, otype="7", base=A, wd=[], lines=km, orderStatus=4), exp_need_b=1, exp_lookup=A, exp="N1"))
    add(sc("đơn gốc = 3 mà đang có đơn trả chờ vẫn N1 (Q1: chỉ mã 4)", order(A, orderStatus=3),
           returns={P1: "pending_1"}, exp="N1"))
    add(sc("đơn gốc không Hoàn tất thắng cả gói không có dòng Boltech", order(A, orderStatus=3, wd=[]),
           contracts_by={A: []}, exp="N1"))
    # ── Q2 / P2-1: không có dòng Bảo hành Boltech ⇒ N2; «rỗng + hợp đồng có bản ghi» ⇒ B9 ────────────────────
    add(sc("N2: warrantyDetails rỗng + bảo hành đọc được nhưng rỗng", order(A, wd=[]), contracts_by={A: []},
           exp="N2"))
    add(sc("N2: warrantyDetails rỗng + không đọc được hợp đồng", order(A, wd=[]), w_state="unread", exp="N2"))
    add(sc("B9 (không phải N2): warrantyDetails rỗng + hợp đồng đọc được có bản ghi", order(A, wd=[]), exp="B9"))
    add(sc("B6 (không phải N2): có line + bảo hành rỗng", order(A), contracts_by={A: []}, exp="B6"))
    add(sc("B8 (không phải N2): warrantyDetails rỗng + details thiếu + không đọc được hợp đồng",
           order(A, wd=[], details="__del__"), w_state="unread", exp="B8"))
    add(sc("B6: warrantyDetails rỗng + details thiếu + bảo hành rỗng", order(A, wd=[], details="__del__"),
           contracts_by={A: []}, exp="B6"))
    add(sc("B4a thắng N2", order(A, wd=[]), contracts_by={A: []}, w_state="foreign", exp="B4a"))
    add(sc("B5 thắng N2", order(A, wd=[]), contracts_by={A: []}, w_state="truncated", exp="B5"))
    # ── hợp đồng không đọc được: không biết nhà cung cấp ⇒ đơn trả chờ vẫn Bước 5 (quyết định ghi ở spec) ───────
    add(sc("không đọc được hợp đồng + đơn trả chờ ⇒ C30", order(A), w_state="unread", returns={P1: "pending_2"},
           exp="C30"))
    add(sc("không đọc được hợp đồng + đơn trả xong ⇒ C31", order(A), w_state="unread", exp="C31"))
    # ── từng gói: nhiều gói, priority nhỏ thắng ───────────────────────────────────────────────────────────────
    two_c = {A: [contract(), contract(code=P2)]}
    for name, r1, r2, exp in (("chờ + xong", "pending_1", "done_4", "C30"), ("xong + huỷ", "done_4", "only_13", "C31"),
                              ("huỷ + không thấy", "only_13", "true_empty", "C32"),
                              ("chờ + trạng thái lạ", "pending_3", "odd_status_5", "C22"),
                              ("đọc lỗi + chờ", "read_error", "pending_1", "C14"),
                              ("huỷ + đơn khác còn live", "cancelled_other_live", "active_no_pkg", "C32"),
                              ("xong + trạng thái lạ (null)", "done_4", "odd_status_null", "C22")):
        add(sc(f"2 gói: {name}", order(A, lines=ml, wd=mw), contracts_by=two_c, returns={P1: r1, P2: r2}, exp=exp))
    for tt in ("3", 3, None, "1"):
        for hpc in (True, False, None, "true", 1):
            for rs in ("done_4", "pending_1", "only_13", "read_error"):
                for st in (1, 2, 0):
                    add(sc(f"lưới tt={tt!r} hpc={hpc!r} {rs} HĐ{st}", order(A),
                           contracts_by={A: [contract(st=st, tt=tt, hpc=hpc)]}, returns={P1: rs}, exp=None))
    for s in L:
        if s["exp"] is None:
            s["exp"] = oracle_order(s)[0]
        if s["exp_lookup"] is None and s["exp"] not in ("B3", "B7", "B2", "held"):
            s["exp_lookup"] = oracle_order(s)[1]
    return L


# ── F-1: sai kiểu qua cổng hub (sim-nhap11c / 11d / 11e) ─────────────────────────────────────────────────────
def service_trans(v):
    """Ánh xạ transType của service ict-return-warranty CŨ (nháp 11): chuỗi / số nguyên / bool / null đi nguyên;
    số thực, object, mảng ⇒ null. Nháp 12: aegis passthrough — giá trị thô đi thẳng; float/object/mảng là lỗi
    schema do NỀN TẢNG giữ (test cổng riêng), không còn service nào đổi về null. Giữ hàm để so sánh hai mô hình."""
    if v is None or isinstance(v, (str, bool)) or (isinstance(v, int) and not isinstance(v, bool)):
        return v
    return None


def service_hpc(present, v):
    """Quy tắc ``hpc`` mà s03b áp trên ``contractNumberProvider`` thô (nháp 12): vắng khoá ⇒ null, null / chuỗi
    khoảng trắng ⇒ False, chuỗi khác rỗng ⇒ True, kiểu khác (số, object, mảng) ⇒ null. Không bao giờ trả số."""
    if not present:
        return None
    if v is None:
        return False
    if isinstance(v, str):
        return v.strip() != ""
    return None


def f1_cases() -> list[tuple]:
    """(tên, đơn A thô, đơn B thô | None, hợp đồng | None, kỳ vọng) — 43 ca."""
    o, c = order, contract
    secret = "BC-SECRET"
    return [
        ("orderType số 7 (A, không liên kết)", o(A, otype=7), None, None, "B7"),
        ("orderType bool (A)", o(A, otype=True), None, None, "B7"),
        ("orderType số 7 (B, A gốc)", o(A, base=B), o(B, otype=7, base=A, wd=[]), None, "B7"),
        ("orderIdBase là số", o(A, base=22), None, None, "B7"),
        ("orderIdBase bool", o(A, base=True), None, None, "B7"),
        ("quantity chuỗi", o(A, lines=[{"itemCode": P1, "itemName": "BH", "quantity": "1"}]), None, None, "B8"),
        ("quantity bool", o(A, lines=[{"itemCode": P1, "itemName": "BH", "quantity": True}]), None, None, "B8"),
        ("quantity null", o(A, lines=[{"itemCode": P1, "itemName": "BH", "quantity": None}]), None, None, "B8"),
        ("details là object (kèm barcode)", o(A) | {"details": {"itemCode": P1, "barcode": secret}}, None, None, "B8"),
        ("details null", o(A) | {"details": None}, None, None, "B8"),
        ("details là chuỗi", o(A) | {"details": "x"}, None, None, "B8"),
        ("warrantyDetails là object (kèm barcode)", o(A) | {"warrantyDetails": {"itemCode": P1, "barcode": secret}},
         None, None, "B8"),
        ("warrantyDetails null", o(A) | {"warrantyDetails": None}, None, None, "B8"),
        ("warrantyDetails vắng", o(A, warrantyDetails="__del__"), None, None, "B8"),
        ("warrantyDetails [] thật", o(A, wd=[]), None, None, "B9"),
        ("warrantyDetails danh sách có barcode (bị lọc)",
         o(A, wd=[{"itemCode": P1, "itemName": "BH", "barcode": secret}]), None, None, "C31"),
        ("đơn tách warrantyDetails object", o(A, base=B), o(B, otype="7", base=A) | {"warrantyDetails": {"x": 1}},
         None, "B7"),
        ("transType số 3", o(A), None, [c(tt=3)], "B8"),
        ("transType bool", o(A), None, [c(tt=True)], "B8"),
        ("transType null", o(A), None, [c(tt=None)], "B8"),
        ("transType \"3\"", o(A), None, [c(tt="3")], "C31"),
        ("transType \"1\"", o(A), None, [c(tt="1")], "B9"),
        ("transType số thực 3.0 (nguyên JSON ⇒ B8)", o(A), None, [c(tt=3.0)], "B8"),
        ("transType số thực 3.5 (thô ⇒ cổng giữ)", o(A), None, [c(tt=3.5)], "held"),
        ("transType object (thô ⇒ cổng giữ)", o(A), None, [c(tt={"v": "3"})], "held"),
        ("transType mảng (thô ⇒ cổng giữ)", o(A), None, [c(tt=["3"])], "held"),
        ("số hợp đồng vắng (hpc null)", o(A), None, [c(hpc=service_hpc(False, None))], "C31"),
        ("số hợp đồng null (hpc false)", o(A), None, [c(hpc=service_hpc(True, None))], "C31"),
        ("số hợp đồng khoảng trắng (hpc false)", o(A), None, [c(hpc=service_hpc(True, "   "))], "C31"),
        ("số hợp đồng là số (hpc null)", o(A), None, [c(hpc=service_hpc(True, 123))], "C31"),
        ("số hợp đồng có giá trị (hpc true)", o(A), None, [c(hpc=service_hpc(True, "X1"))], "C31"),
        ("đủ kiểu đúng", o(A), None, [c()], "C31"),
        ("details {} (object rỗng)", o(A) | {"details": {}}, None, None, "B8"),
        ("warrantyDetails {} (object rỗng)", o(A) | {"warrantyDetails": {}}, None, None, "B8"),
        ("details [{}] (phần tử thiếu khoá)", o(A) | {"details": [{}]}, None, None, "B8"),
        ("warrantyDetails [{}]", o(A) | {"warrantyDetails": [{}]}, None, None, "B8"),
        ("warrantyDetails danh sách phần tử vô hướng", o(A) | {"warrantyDetails": ["x", 1]}, None, None, "B8"),
        ("details danh sách phần tử vô hướng", o(A) | {"details": ["x"]}, None, None, "B8"),
        ("orderType 7.0 (số thực)", o(A, otype=7.0), None, None, "B7"),
        ("orderType 7.5 (số thực)", o(A, otype=7.5), None, None, "B7"),
        ("orderIdBase 22.0 (số thực)", o(A, base=22.0), None, None, "B7"),
        ("orderIdBase 22.5 (số thực)", o(A, base=22.5), None, None, "B7"),
        ("quantity 1.0 (số thực)", o(A, lines=[{"itemCode": P1, "itemName": "BH", "quantity": 1.0}]), None, None,
         "C31"),
        ("quantity 1.5 (số thực)", o(A, lines=[{"itemCode": P1, "itemName": "BH", "quantity": 1.5}]), None, None,
         "B8"),
    ]


#: object / mảng ở trường vô hướng: aegis select đường dẫn đơn trả NGUYÊN giá trị ⇒ lỗi schema, lượt bị giữ.
HELD = [("orderType object", {"orderType": {"v": "7", "secret": "X"}}),
        ("orderType mảng", {"orderType": ["7", "SECRET"]}),
        ("orderIdBase object", {"orderIdBase": {"id": B, "secret": "X"}}),
        ("orderIdBase mảng", {"orderIdBase": [B]}),
        ("quantity object", {"details": [{"itemCode": P1, "quantity": {"n": 1, "secret": "X"}}]}),
        ("quantity mảng", {"details": [{"itemCode": P1, "quantity": [1]}]})]


def gjson_select(raw: dict) -> dict:
    """aegis response.select ``X.#.{…}`` như gjson 1.18.0 đã kiểm trên máy (11.N): danh sách ⇒ chỉ khoá allowlist,
    phần tử không phải object ⇒ {}; object ⇒ {}; null / chuỗi / vắng ⇒ vắng khoá; vô hướng giữ nguyên."""
    out = {k: raw[k] for k in ("orderCode", "orderStatus", "orderStatusName", "orderType", "orderIdBase")
           if k in raw}
    if isinstance(raw.get("payments"), list):
        out["payments"] = [{"methods": [{"name": m.get("name")} if isinstance(m, dict) else {}
                                        for m in (p.get("methods") or [])]} if isinstance(p, dict) else {}
                           for p in raw["payments"]]
    for k, keys in (("details", ("itemCode", "itemName", "quantity")),
                    ("warrantyDetails", ("itemCode", "itemName", "itemCodeRoot"))):
        v = raw.get(k)
        if isinstance(v, list):
            out[k] = [{kk: e[kk] for kk in keys if kk in e} if isinstance(e, dict) else {} for e in v]
        elif isinstance(v, dict):
            out[k] = {}
    return out


def passthrough_select(raw: dict) -> dict:
    """Biến thể «aegis để nguyên giá trị không phải danh sách» (CẤM ở aegis) — chỉ để chứng minh lớp bảo vệ thứ hai."""
    out = gjson_select(raw)
    for k in ("details", "warrantyDetails"):
        if k in raw and not isinstance(raw[k], list):
            out[k] = raw[k]
    return out
