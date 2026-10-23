"""Golden v3 additions for tc01–tc11 (spec teach-compose-v2 T-17a, D-27). Plain Python."""

from __future__ import annotations

from _v3_helpers import (
    case_v3, dedupe_first, fold, frame, group_sum, key_outcome, notify, output, recon_rows,
    reconcile, remap, rename, result, skill, source, table, union,
)

RECON_SIDES = "Bên trái là {l}, bên phải là {r}; khoá chỉ có một bên thì ghi thiếu bên kia."


def tc01(case):
    ic, inv = frame(case, 0)
    bc, bi = frame(case, 1)
    inv2 = [d for d in inv if d["Trạng thái hóa đơn"] != "Đã hủy"]
    inv2 = remap(inv2, "Ký hiệu hóa đơn", fold)
    inv2 = remap(inv2, "Số hóa đơn", lambda v: fold(v, True))
    inv2 = dedupe_first(inv2, ["Ký hiệu hóa đơn", "Số hóa đơn"])
    bi2 = [d for d in bi if d["Loại Đơn Hàng"] == "Bán lẻ"]
    bi2 = remap(bi2, "Ký hiệu HĐ", fold)
    bi2 = remap(bi2, "Số Hóa Đơn Đỏ", lambda v: fold(v, True))
    lk, rk = ["Ký hiệu hóa đơn", "Số hóa đơn"], ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ"]
    bi2 = group_sum(bi2, rk, ["Thành Tiền"])
    recs = reconcile(inv2, bi2, lk, rk, lambda d: d["Tổng tiền thanh toán"],
                     lambda d: d["Thành Tiền"], tol=1000)
    cols, rows = recon_rows(recs, lk, rk, ["Tổng tiền thanh toán"], ["Thành Tiền"])
    res = result("ket_qua_doi_chieu_hoa_don_bi.xlsx", cols, rows, lk)
    key_rule = ("Khoá hoá đơn là Ký hiệu hóa đơn + Số hóa đơn: bỏ mọi khoảng trắng, viết hoa, "
                "bỏ các số 0 ở đầu số hoá đơn (0000123 thành 123).")
    out_say = ("File kết quả mỗi hoá đơn một dòng: Ký hiệu hóa đơn, Số hóa đơn, Tổng tiền thanh "
               "toán, Thành Tiền và cột Kết quả (khớp / lệch / thiếu bên phải / thiếu bên trái).")
    skills = [
        source("S1", "portal", case, 0, ["hoá đơn điện tử", "chi nhánh", "hoadon"],
               "Đọc file hoá đơn tải từ cổng hoá đơn điện tử, mỗi chi nhánh Hà Nội, Đà Nẵng, HCM "
               "một file, chọn cả tháng trước."),
        source("S2", "bi", case, 1, ["BI", "chi tiết bán hàng"],
               "Đọc báo cáo chi tiết bán hàng tháng trước tải từ trang BI công ty."),
        union("S3", "union", case, 0, ["gộp", "hoá đơn"],
              "Gộp 3 file hoá đơn của 3 chi nhánh thành một bảng, giữ mọi dòng."),
        skill("S4", "clean_inv", "clean", ["huỷ", "trùng", "Trạng thái hóa đơn"],
              table(ic, inv2),
              "Bên hoá đơn: bỏ hoá đơn có Trạng thái hóa đơn = 'Đã hủy'; " + key_rule
              + " Hoá đơn trùng khoá thì giữ dòng đầu.",
              rows_extra="Bỏ hoá đơn có Trạng thái hóa đơn = 'Đã hủy'; hoá đơn trùng Ký hiệu hóa đơn "
                         "+ Số hóa đơn sau khi chuẩn hoá thì chỉ giữ dòng đầu.",
              rows_missing="Chỉ bỏ hoá đơn 'Đã hủy' và dòng trùng khoá; các hoá đơn khác giữ hết.",
              values_wrong=key_rule,
              pending="Hoá đơn đã huỷ là dòng có cột Trạng thái hóa đơn = 'Đã hủy'. " + key_rule),
        skill("S5", "clean_bi", ["clean", "aggregate"], ["Bán lẻ", "Thành Tiền", "BI"],
              table(rk + ["Thành Tiền"], bi2, "unordered"),
              "Bên BI: chỉ giữ dòng Loại Đơn Hàng = 'Bán lẻ'; chuẩn hoá Ký hiệu HĐ và Số Hóa Đơn Đỏ "
              "như bên hoá đơn; một hoá đơn nhiều dòng thì cộng Thành Tiền, mỗi hoá đơn một dòng.",
              rows_extra="Chỉ giữ dòng Loại Đơn Hàng = 'Bán lẻ', bỏ 'Bán sỉ'; một hoá đơn tách nhiều "
                         "dòng thì gộp lại một dòng.",
              rows_missing="Giữ mọi dòng 'Bán lẻ'; 124 và 0124 là cùng một hoá đơn, cộng lại.",
              values_wrong="Thành Tiền là tổng Thành Tiền mọi dòng cùng Ký hiệu HĐ + Số Hóa Đơn Đỏ "
                           "(đã bỏ khoảng trắng, viết hoa, bỏ số 0 ở đầu).",
              columns_wrong="Kết quả bước này gồm Ký hiệu HĐ, Số Hóa Đơn Đỏ và tổng Thành Tiền.",
              pending="Đơn Bán lẻ là dòng có cột Loại Đơn Hàng = 'Bán lẻ'."),
        skill("S6", "match", "reconcile", ["đối chiếu", "khớp", "đối soát"], key_outcome(recs),
              "Đối soát 1-1 hoá đơn với BI theo Ký hiệu + Số hoá đơn; chênh Tổng tiền thanh toán "
              "với Thành Tiền quá 1.000đ là lệch, bằng 1.000đ vẫn là khớp.",
              values_wrong="Chênh lệch tuyệt đối lớn hơn 1.000đ mới là lệch; bằng hoặc dưới 1.000đ "
                           "là khớp. " + RECON_SIDES.format(l="hoá đơn", r="BI"),
              kind_wrong="Bước này là đối soát hai bảng theo khoá, không phải gộp nối tiếp.",
              pending="So cột Tổng tiền thanh toán bên hoá đơn với tổng Thành Tiền bên BI; chênh "
                      "lệch tuyệt đối lớn hơn 1.000đ là lệch, bằng 1.000đ vẫn là khớp."),
        output("S7", res, ["xuất", "file kết quả", "báo cáo"], out_say),
        notify("S8"),
    ]
    edges = [["S1", "S3"], ["S3", "S4"], ["S2", "S5"], ["S4", "S6"], ["S5", "S6"], ["S6", "S7"],
             {"any_of": [["S7", "S8"], ["S6", "S8"]]}]
    return case_v3(
        skills,
        "{S1} rồi {S3} rồi {S4}; {S2} rồi {S5}; khi có {S4} và {S5} thì {S6} đối soát; "
        "{S6} rồi {S7} rồi {S8}",
        edges, res,
        out_say + " Chênh quá 1.000đ là lệch; khoá đã bỏ khoảng trắng, viết hoa, bỏ số 0 ở đầu.",
    )


def tc02(case):
    sc, st = frame(case, 0)
    lc, led = frame(case, 1)
    st2 = [d for d in st if d["Trạng thái"] != "Ngừng kinh doanh"]
    st2 = remap(st2, "Mã hàng", fold)
    keys = ["Mã kho", "Mã hàng"]
    st2 = group_sum(st2, keys, ["Số lượng tồn"])
    led2 = rename(led, "Tồn sổ sách", "Số lượng")
    recs = reconcile(st2, led2, keys, keys, lambda d: d["Số lượng tồn"],
                     lambda d: d["Số lượng"], tol=0)
    cols, rows = recon_rows(recs, keys, keys, ["Số lượng tồn"], ["Số lượng"])
    res = result("ket_qua_kiem_ke.xlsx", cols, rows, keys)
    out_say = ("File kết quả mỗi Mã kho + Mã hàng một dòng: Số lượng tồn (thực tế), Số lượng (sổ "
               "sách) và cột Kết quả (khớp / lệch / thiếu bên phải / thiếu bên trái).")
    skills = [
        source("S1", "wms", case, 0, ["tồn kho", "kho Bắc", "quản lý kho"],
               "Đọc file Tồn kho xuất từ phần mềm quản lý kho, mỗi kho Bắc, Trung, Nam một file."),
        source("S2", "erp", case, 1, ["sổ kho", "ERP"], "Đọc sổ kho tải từ ERP."),
        union("S3", "union", case, 0, ["gộp", "tồn kho"],
              "Gộp 3 file tồn kho của 3 kho thành một bảng, giữ mọi dòng."),
        skill("S4", "clean_stock", ["clean", "aggregate"], ["Ngừng kinh doanh", "Số lượng tồn"],
              table(keys + ["Số lượng tồn"], st2, "unordered"),
              "Bỏ mặt hàng có Trạng thái = 'Ngừng kinh doanh'; chuẩn hoá Mã hàng (bỏ khoảng trắng, "
              "viết hoa); cộng Số lượng tồn theo Mã kho + Mã hàng, mỗi mặt hàng một dòng.",
              rows_extra="Bỏ dòng Trạng thái = 'Ngừng kinh doanh'; cùng Mã kho + Mã hàng ở nhiều vị "
                         "trí thì cộng lại thành một dòng.",
              rows_missing="Chỉ bỏ mặt hàng 'Ngừng kinh doanh'; SP01 và ' sp01 ' là cùng một mã.",
              values_wrong="Số lượng tồn là tổng mọi vị trí của cùng Mã kho + Mã hàng (mã đã bỏ "
                           "khoảng trắng, viết hoa).",
              columns_wrong="Kết quả bước này gồm Mã kho, Mã hàng và tổng Số lượng tồn.",
              pending="Mặt hàng ngừng kinh doanh là dòng có cột Trạng thái = 'Ngừng kinh doanh'."),
        skill("S5", "clean_ledger", "clean", ["Tồn sổ sách", "đổi tên", "sổ kho"],
              table(["Mã kho", "Mã hàng", "Tên hàng", "Số lượng"], led2),
              "Bên sổ kho: đổi tên cột Tồn sổ sách thành Số lượng, giữ nguyên mọi dòng.",
              columns_wrong="Chỉ đổi tên cột Tồn sổ sách thành Số lượng, các cột khác giữ nguyên.",
              rows_missing="Bước này không bỏ dòng nào, chỉ đổi tên cột.",
              rows_extra="Bước này không thêm dòng nào, chỉ đổi tên cột."),
        skill("S6", "match", "reconcile", ["khớp", "đối soát", "sổ kho"], key_outcome(recs),
              "Đối soát tồn thực tế với sổ kho theo Mã kho + Mã hàng; Số lượng tồn khác Số lượng "
              "bất kỳ là lệch.",
              values_wrong="Khác nhau bất kỳ là lệch, không có dung sai. "
                           + RECON_SIDES.format(l="tồn thực tế", r="sổ kho"),
              kind_wrong="Bước này là đối soát hai bảng theo khoá, không phải gộp nối tiếp.",
              pending="So tổng Số lượng tồn (thực tế, đã cộng theo kho + mã hàng) với Số lượng "
                      "(đổi tên từ Tồn sổ sách); khác nhau bất kỳ là lệch."),
        output("S7", res, ["xuất", "file kết quả"], out_say),
    ]
    edges = [["S1", "S3"], ["S3", "S4"], ["S2", "S5"], ["S4", "S6"], ["S5", "S6"], ["S6", "S7"]]
    return case_v3(
        skills,
        "{S1} rồi {S3} rồi {S4}; {S2} rồi {S5}; khi có {S4} và {S5} thì {S6} đối soát; {S6} rồi {S7}",
        edges, res, out_say + " Không cần gửi tin nhắn.",
    )


def _map_sum(case, slots, src_kw, src_say, union_say, keys, sums, sum_kw, sum_say, file,
             out_say, extras=None, sum_pending=None, notify_step=True):
    """Shared shape: map device → union → group-sum → report (→ notify)."""
    c, rows = frame(case, 0)
    agg = group_sum(rows, keys, sums)
    res = result(file, keys + sums, agg, keys)
    skills = [
        source("S1", slots[0], case, 0, src_kw, src_say),
        union("S2", "union", case, 0, ["gộp"], union_say),
        skill("S3", slots[1], ["aggregate", "clean"], sum_kw, table(keys + sums, agg, "unordered"),
              sum_say,
              rows_extra=f"Mỗi {' + '.join(keys)} chỉ một dòng, cộng dồn các dòng trùng.",
              rows_missing=f"Giữ mọi {' + '.join(keys)} có trong file, không bỏ dòng nào.",
              values_wrong=sum_say,
              columns_wrong=f"Kết quả bước này gồm {', '.join(keys + sums)}.",
              kind_wrong="Bước này là cộng theo nhóm trên một bảng, không ghép hai bảng.",
              pending=sum_pending or sum_say),
        output("S4", res, ["xuất", "tổng hợp", "file"], out_say),
    ]
    edges = [["S1", "S2"], ["S2", "S3"], ["S3", "S4"]]
    wiring = "{S1} rồi {S2} rồi {S3} rồi {S4}"
    if notify_step:
        skills.append(notify("S5", extras or ()))
        edges.append({"any_of": [["S4", "S5"], ["S3", "S5"]]})
        wiring += " rồi {S5}"
    return case_v3(skills, wiring, edges, res, out_say)


def tc03(case):
    return _map_sum(
        case, ("portal", "sum"), ["chấm công", "nhà máy"],
        "Đọc file chấm công tuần trước tải từ cổng chấm công, mỗi nhà máy NM1–NM4 một file.",
        "Gộp 4 file chấm công của 4 nhà máy thành một bảng, giữ mọi dòng.",
        ["Mã NV"], ["Giờ tăng ca"], ["tăng ca", "Mã NV", "cộng"],
        "Cộng cột Giờ tăng ca theo Mã NV; mỗi nhân viên một dòng gồm Mã NV và tổng Giờ tăng ca.",
        "tong_hop_tang_ca.xlsx",
        "Bảng tổng hợp mỗi nhân viên một dòng: Mã NV và tổng Giờ tăng ca.",
    )


def tc04(case):
    c, rows = frame(case, 0)
    kept = [d for d in rows if d["Trạng thái"] == "Đã giao"]
    agg = group_sum(kept, ["Mã SKU"], ["Doanh thu"])
    res = result("doanh_thu_theo_sku.xlsx", ["Mã SKU", "Doanh thu"], agg, ["Mã SKU"])
    rule = ("Chỉ giữ đơn có Trạng thái = 'Đã giao' (bỏ 'Đã hủy', 'Đang giao'), rồi cộng Doanh thu "
            "theo Mã SKU, mỗi SKU một dòng.")
    out_say = "File kết quả mỗi Mã SKU một dòng với tổng Doanh thu của đơn đã giao."
    skills = [
        source("S1", "shops", case, 0, ["gian hàng", "đơn hàng"],
               "Đọc Báo cáo đơn hàng tháng trước của từng gian hàng, 5 gian hàng 5 file."),
        union("S2", "union", case, 0, ["gộp"], "Gộp 5 file đơn hàng thành một bảng, giữ mọi dòng."),
        skill("S3", "clean", ["clean", "aggregate"], ["Đã giao", "Doanh thu", "SKU"],
              table(["Mã SKU", "Doanh thu"], agg, "unordered"), rule,
              rows_extra="Chỉ cộng đơn 'Đã giao'; mỗi Mã SKU chỉ một dòng.",
              values_wrong="Đơn 'Đã hủy' và 'Đang giao' không được cộng vào Doanh thu. " + rule,
              columns_wrong="Kết quả bước này gồm Mã SKU và tổng Doanh thu.",
              pending="Chỉ giữ dòng có cột Trạng thái = 'Đã giao' (bỏ 'Đã hủy', 'Đang giao')."),
        output("S4", res, ["xuất", "file"], out_say),
    ]
    edges = [["S1", "S2"], ["S2", "S3"], ["S3", "S4"]]
    return case_v3(skills, "{S1} rồi {S2} rồi {S3} rồi {S4}", edges, res, out_say)


def tc05(case):
    bc, bank = frame(case, 0)
    ac, acct = frame(case, 1)
    bank2 = [d for d in bank if d["Loại giao dịch"] != "Phí dịch vụ"]
    acct2 = [d for d in acct if d["Trạng thái ghi sổ"] == "Đã ghi sổ"]
    k = ["Số tham chiếu"]
    recs = reconcile(bank2, acct2, k, k,
                     lambda d: d["Phát sinh có"] if d["Phát sinh có"] != 0 else d["Phát sinh nợ"],
                     lambda d: d["Số tiền"], tol=0)
    cols, rows = recon_rows(recs, k, k, ["Phát sinh nợ", "Phát sinh có"], ["Số tiền"])
    res = result("ket_qua_doi_chieu_ngan_hang.xlsx", cols, rows, k)
    amount = ("Số tiền bên sao kê = Phát sinh có nếu khác 0, ngược lại = Phát sinh nợ; so với cột "
              "Số tiền bên sổ phụ; khác nhau bất kỳ là lệch.")
    out_say = ("File kết quả mỗi Số tham chiếu một dòng: Phát sinh nợ, Phát sinh có, Số tiền (sổ "
               "phụ) và cột Kết quả (khớp / lệch / thiếu bên phải / thiếu bên trái).")
    skills = [
        source("S1", "bank", case, 0, ["sao kê", "internet banking", "tài khoản"],
               "Đọc sao kê ngày hôm trước của từng tài khoản ngân hàng, 3 tài khoản 3 file."),
        source("S2", "acct", case, 1, ["sổ phụ", "kế toán"],
               "Đọc sổ phụ tiền gửi tải từ phần mềm kế toán."),
        union("S3", "union", case, 0, ["gộp", "sao kê"], "Gộp 3 sao kê thành một bảng, giữ mọi dòng."),
        skill("S4", "clean_bank", "clean", ["phí", "Loại giao dịch"], table(bc, bank2),
              "Bên sao kê: bỏ các dòng có Loại giao dịch = 'Phí dịch vụ'.",
              rows_extra="Bỏ mọi dòng có Loại giao dịch = 'Phí dịch vụ'.",
              rows_missing="Chỉ bỏ dòng 'Phí dịch vụ'; dòng 'Chuyển khoản' giữ hết.",
              pending="Dòng phí dịch vụ là dòng có cột Loại giao dịch = 'Phí dịch vụ'."),
        skill("S5", "clean_acct", "clean", ["ghi sổ", "sổ phụ"], table(ac, acct2),
              "Bên sổ phụ: chỉ giữ chứng từ có Trạng thái ghi sổ = 'Đã ghi sổ'.",
              rows_extra="Bỏ chứng từ 'Chưa ghi sổ'; chỉ giữ 'Đã ghi sổ'.",
              rows_missing="Giữ mọi chứng từ 'Đã ghi sổ'.",
              pending="Chứng từ đã ghi sổ là dòng có cột Trạng thái ghi sổ = 'Đã ghi sổ'."),
        skill("S6", "match", "reconcile", ["khớp", "đối soát", "tham chiếu"], key_outcome(recs),
              "Đối soát sao kê với sổ phụ theo Số tham chiếu. " + amount,
              values_wrong=amount + " " + RECON_SIDES.format(l="sao kê", r="sổ phụ"),
              kind_wrong="Bước này là đối soát hai bảng theo Số tham chiếu, không phải gộp.",
              pending=amount),
        output("S7", res, ["xuất", "file kết quả"], out_say),
        notify("S8"),
    ]
    edges = [["S1", "S3"], ["S3", "S4"], ["S2", "S5"], ["S4", "S6"], ["S5", "S6"], ["S6", "S7"],
             {"any_of": [["S7", "S8"], ["S6", "S8"]]}]
    return case_v3(
        skills,
        "{S1} rồi {S3} rồi {S4}; {S2} rồi {S5}; khi có {S4} và {S5} thì {S6} đối soát; "
        "{S6} rồi {S7} rồi {S8}",
        edges, res, out_say + " " + amount,
    )


def _filter_case(case, slots, src_kw, src_say, keep, rule, filt_kw, keys, file, out_say,
                 rows_extra, rows_missing, pending, map_union=None, extras=None, send=True):
    """Shared shape: source (→ union) → filter → report (→ notify)."""
    c, rows = frame(case, 0)
    kept = [d for d in rows if keep(d)]
    res = result(file, c, kept, keys)
    skills = [source("S1", slots[0], case, 0, src_kw, src_say)]
    if map_union:
        skills.append(union("S2", "union", case, 0, ["gộp"], map_union))
    n = len(skills)
    f, o = f"S{n + 1}", f"S{n + 2}"
    skills.append(skill(f, "clean", "clean", filt_kw, table(c, kept), rule,
                        rows_extra=rows_extra, rows_missing=rows_missing, pending=pending))
    skills.append(output(o, res, ["xuất", "file", "danh sách"], out_say))
    chain = [s["ref"] for s in skills]
    edges = [[a, b] for a, b in zip(chain, chain[1:])]
    wiring = " rồi ".join("{%s}" % r for r in chain)
    if send:
        s = f"S{n + 3}"
        skills.append(notify(s, extras or ()))
        edges.append({"any_of": [[o, s], [f, s]]})
        wiring += " rồi {%s}" % s
    return case_v3(skills, wiring, edges, res, out_say)


def tc06(case):
    rule = "Chỉ giữ người dùng có Số ngày chưa đăng nhập lớn hơn 90 (đúng 90 thì bỏ)."
    return _filter_case(
        case, ("tenants",), ["người dùng", "tenant"],
        "Đọc danh sách Người dùng xuất từ trang quản trị của từng tenant, 3 tenant 3 file.",
        lambda d: d["Số ngày chưa đăng nhập"] > 90, rule, ["90", "chưa đăng nhập"],
        ["Tên đăng nhập"], "nguoi_dung_khong_hoat_dong.csv",
        "File danh sách người dùng có Số ngày chưa đăng nhập lớn hơn 90, giữ đủ các cột.",
        "Người có đúng 90 ngày chưa đăng nhập thì bỏ; chỉ giữ lớn hơn 90.",
        "Giữ mọi người có Số ngày chưa đăng nhập từ 91 trở lên.",
        "Giữ dòng có cột Số ngày chưa đăng nhập lớn hơn 90 (đúng 90 thì bỏ).",
        map_union="Gộp 3 file người dùng của 3 tenant thành một bảng, giữ mọi dòng.",
    )


def tc07(case):
    return _filter_case(
        case, ("portal",), ["tờ khai", "chi nhánh", "hải quan"],
        "Đọc tờ khai tháng trước tải từ cổng hải quan, chọn lần lượt từng chi nhánh CN01–CN06.",
        lambda d: d["Luồng"] == "Đỏ", "Chỉ giữ tờ khai có Luồng = 'Đỏ'.", ["luồng đỏ", "Luồng"],
        ["Số tờ khai"], "to_khai_luong_do.xlsx",
        "File danh sách tờ khai luồng đỏ, giữ đủ các cột.",
        "Bỏ tờ khai luồng Xanh và Vàng; chỉ giữ Luồng = 'Đỏ'.",
        "Giữ mọi tờ khai có Luồng = 'Đỏ', kể cả đang kiểm tra.",
        "Tờ khai luồng đỏ là dòng có cột Luồng = 'Đỏ'.",
        map_union="Gộp 6 file tờ khai của 6 chi nhánh thành một bảng, giữ mọi dòng.", send=False,
    )


def tc08(case):
    return _map_sum(
        case, ("months", "sum"), ["doanh thu", "kỳ báo cáo", "tháng"],
        "Đọc báo cáo doanh thu từng tháng, từ tháng 01/2025 đến 12/2025, 12 file.",
        "Gộp 12 file doanh thu theo tháng thành một bảng, giữ mọi dòng.",
        ["Mã cửa hàng"], ["Doanh thu"], ["doanh thu", "cửa hàng", "cộng"],
        "Cộng cột Doanh thu theo Mã cửa hàng; mỗi cửa hàng một dòng gồm Mã cửa hàng và tổng "
        "Doanh thu.",
        "doanh_thu_ca_nam_2025.xlsx",
        "File kết quả mỗi cửa hàng một dòng: Mã cửa hàng và tổng Doanh thu cả năm.",
        notify_step=False,
    )


def tc09(case):
    return _filter_case(
        case, ("bi",), ["BI", "doanh thu theo cửa hàng"],
        "Đọc báo cáo doanh thu theo cửa hàng tháng trước tải từ trang BI.",
        lambda d: d["Doanh thu"] < d["Chỉ tiêu"],
        "Chỉ giữ cửa hàng có Doanh thu nhỏ hơn Chỉ tiêu (bằng thì bỏ).", ["chỉ tiêu", "Doanh thu"],
        ["Mã cửa hàng"], "cua_hang_chua_dat.csv",
        "File danh sách cửa hàng có Doanh thu nhỏ hơn Chỉ tiêu, giữ đủ các cột.",
        "Cửa hàng có Doanh thu bằng hoặc lớn hơn Chỉ tiêu thì bỏ.",
        "Giữ mọi cửa hàng có Doanh thu nhỏ hơn Chỉ tiêu.",
        "Giữ dòng có Doanh thu nhỏ hơn Chỉ tiêu (bằng thì bỏ).",
    )


def tc10(case):
    return _filter_case(
        case, ("dl",), ["công nợ"], "Đọc file công nợ xuất một lần từ phần mềm công nợ (đủ 3 chi nhánh).",
        lambda d: d["Số dư cuối kỳ"] != 0, "Bỏ dòng có Số dư cuối kỳ = 0, giữ phần còn lại.",
        ["số dư", "Số dư cuối kỳ"], ["Mã khách hàng"], "cong_no_con_so_du.xlsx",
        "File công nợ còn số dư (Số dư cuối kỳ khác 0), giữ đủ các cột.",
        "Bỏ mọi dòng có Số dư cuối kỳ = 0.",
        "Chỉ bỏ dòng Số dư cuối kỳ = 0; Số dư đầu kỳ bằng 0 vẫn giữ nếu cuối kỳ khác 0.",
        "Số dư ở đây là cột Số dư cuối kỳ: bỏ dòng có Số dư cuối kỳ = 0.", send=False,
    )


def tc11(case):
    _, op = frame(case, 0)
    _, inb = frame(case, 1)
    _, outb = frame(case, 2)
    codes = []
    for part in (op, inb, outb):
        for d in part:
            if d["Mã hàng"] not in codes:
                codes.append(d["Mã hàng"])
    by = lambda part, col: {d["Mã hàng"]: d[col] for d in part}  # noqa: E731
    o, i, x = by(op, "Tồn đầu kỳ"), by(inb, "Nhập"), by(outb, "Xuất")
    joined = [{"Mã hàng": c, "Tồn đầu kỳ": o.get(c, 0), "Nhập": i.get(c, 0), "Xuất": x.get(c, 0)}
              for c in codes]
    for d in joined:
        d["Tồn cuối kỳ"] = d["Tồn đầu kỳ"] + d["Nhập"] - d["Xuất"]
    cols = ["Mã hàng", "Tồn đầu kỳ", "Nhập", "Xuất", "Tồn cuối kỳ"]
    res = result("ton_cuoi_ky.xlsx", cols, joined, ["Mã hàng"])
    formula = "Tồn cuối kỳ = Tồn đầu kỳ + Nhập - Xuất, ô trống tính là 0."
    out_say = ("File kết quả mỗi Mã hàng một dòng: Tồn đầu kỳ, Nhập, Xuất (thiếu thì ghi 0) và "
               "Tồn cuối kỳ.")
    join_rule = ("Ghép 3 bảng Tồn đầu kỳ, Nhập kho, Xuất kho theo Mã hàng, giữ mọi mã có ở bất kỳ "
                 "bảng nào (outer join); thiếu số ở bảng nào thì coi là 0.")
    skills = [
        source("S1", "opening", case, 0, ["Tồn đầu kỳ", "ton_dau_ky"],
               "Đọc báo cáo Tồn đầu kỳ tải từ màn hình Tồn đầu kỳ trên ERP."),
        source("S2", "inbound", case, 1, ["Nhập kho", "nhap_kho"],
               "Đọc báo cáo Nhập kho trong kỳ tải từ màn hình Nhập kho trên ERP."),
        source("S3", "outbound", case, 2, ["Xuất kho", "xuat_kho"],
               "Đọc báo cáo Xuất kho trong kỳ tải từ màn hình Xuất kho trên ERP."),
        skill("S4", "join", "join", ["ghép", "Mã hàng"],
              table(["Mã hàng"], joined, "unordered"), join_rule,
              rows_missing="Giữ mọi Mã hàng có ở bất kỳ bảng nào (outer join), kể cả SP06 chỉ có "
                           "trong Nhập kho và SP04 không có trong Nhập kho.",
              rows_extra="Mỗi Mã hàng chỉ một dòng sau khi ghép.",
              kind_wrong="Bước này là ghép (join) 3 bảng khác nhau theo Mã hàng, không phải gộp "
                         "nối tiếp các file.",
              pending=join_rule),
        skill("S5", "derive", "clean", ["Tồn cuối kỳ", "tạo cột"],
              table(["Mã hàng", "Tồn cuối kỳ"], joined, "unordered"),
              "Tạo cột " + formula,
              values_wrong=formula, columns_wrong="Thêm cột Tồn cuối kỳ, giữ Mã hàng.",
              pending=formula),
        output("S6", res, ["xuất", "file"], out_say),
    ]
    edges = [["S1", "S4"], ["S2", "S4"], ["S3", "S4"], ["S4", "S5"], ["S5", "S6"]]
    return case_v3(skills, "khi có {S1}, {S2} và {S3} thì {S4} ghép; {S4} rồi {S5} rồi {S6}",
                   edges, res, out_say + " " + formula)
