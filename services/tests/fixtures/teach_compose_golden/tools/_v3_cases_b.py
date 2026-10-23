"""Golden v3 additions for tc12–tc23 (spec teach-compose-v2 T-17a, D-27). Plain Python."""

from __future__ import annotations

from _v3_cases_a import RECON_SIDES, _filter_case, _map_sum
from _v3_helpers import (
    case_v3, fold, frame, key_outcome, notify, output, recon_rows, reconcile, result, skill,
    source, table,
)


def _recon_case(case, src, k_l, k_r, lval, rval, tol, kfn, lcols, rcols, file, match_say,
                match_kw, values_wrong, pending, out_say, pre_clean=None, extras=None, send=False):
    """Shared shape: two sources (→ optional clean on the left) → reconcile → report (→ notify).

    ``src`` = [(slot, sample_index, keywords, say), (…)] — first is the LEFT side.
    """
    (ls, li, lkw, lsay), (rs, ri, rkw, rsay) = src
    _, left = frame(case, li)
    _, right = frame(case, ri)
    skills = [source("S1", ls, case, li, lkw, lsay), source("S2", rs, case, ri, rkw, rsay)]
    left_ref = "S1"
    if pre_clean:
        keep, clean_skill_args = pre_clean
        left = [d for d in left if keep(d)]
        lc = case["samples"][li]["columns"]
        slot, kw, say, corr = clean_skill_args
        skills.append(skill("S3", slot, "clean", kw, table(lc, left), say, **corr))
        left_ref = "S3"
    recs = reconcile(left, right, k_l, k_r, lval, rval, tol=tol, kfn=kfn)
    cols, rows = recon_rows(recs, k_l, k_r, lcols, rcols)
    res = result(file, cols, rows, k_l)
    m = f"S{len(skills) + 1}"
    o = f"S{len(skills) + 2}"
    skills.append(skill(m, "match", "reconcile", match_kw, key_outcome(recs), match_say,
                        values_wrong=values_wrong,
                        kind_wrong="Bước này là đối soát hai bảng theo khoá, không phải gộp nối tiếp.",
                        pending=pending))
    skills.append(output(o, res, ["xuất", "file kết quả"], out_say))
    edges = ([["S1", "S3"]] if pre_clean else []) + [[left_ref, m], ["S2", m], [m, o]]
    wiring = ("{S1} rồi {S3}; " if pre_clean else "") + \
        "khi có {%s} và {S2} thì {%s} đối soát; {%s} rồi {%s}" % (left_ref, m, m, o)
    if send:
        s = f"S{len(skills) + 1}"
        skills.append(notify(s, extras or ()))
        edges.append({"any_of": [[o, s], [m, s]]})
        wiring += " rồi {%s}" % s
    return case_v3(skills, wiring, edges, res, out_say)


def tc12(case):
    k = ["Mã số BHXH"]
    pend = ("Khớp theo Mã số BHXH, bỏ mọi khoảng trắng khi so. Kết quả liệt kê đủ ba nhóm: khớp cả "
            "hai bên, chỉ có trên cổng BHXH, chỉ có trong danh sách nhân sự.")
    out_say = ("File kết quả mỗi Mã số BHXH một dòng với cột Kết quả: khớp, thiếu bên phải (chỉ có "
               "trên cổng BHXH) hoặc thiếu bên trái (chỉ có trong danh sách nhân sự).")
    return _recon_case(
        case,
        [("portal", 0, ["bảo hiểm xã hội", "BHXH", "tham gia"],
          "Đọc danh sách lao động đang tham gia bảo hiểm tải từ cổng bảo hiểm xã hội."),
         ("upload", 1, ["nhân sự", "tải lên", "ds_nhan_su"],
          "Đọc file danh sách nhân sự đang làm việc em tự tải lên.")],
        k, k, None, None, 0, fold, (), (), "ket_qua_doi_chieu_bhxh.xlsx",
        "Đối soát danh sách BHXH với danh sách nhân sự theo Mã số BHXH (bỏ khoảng trắng khi so); "
        "không so cột nào khác.",
        ["khớp", "đối soát", "BHXH"],
        "TS01 0001 và TS010001 là cùng một mã: bỏ mọi khoảng trắng trước khi so. "
        + RECON_SIDES.format(l="cổng BHXH", r="danh sách nhân sự"),
        pend, out_say,
    )


def tc13(case):
    k = ["Số hoá đơn"]
    corr = {"rows_extra": "Bỏ dòng có Diễn giải = 'Tổng cộng' ở cuối sổ cái.",
            "rows_missing": "Chỉ bỏ dòng Tổng cộng; các dòng doanh thu giữ hết.",
            "pending": "Dòng Tổng cộng là dòng có cột Diễn giải = 'Tổng cộng' (các cột Ngày, Số "
                       "chứng từ, Số hoá đơn để trống)."}
    amount = ("So cột Số tiền bên sổ cái với Doanh thu chưa thuế bên bảng kê; khác nhau bất kỳ "
              "(dù 1đ) là lệch.")
    out_say = ("File kết quả mỗi Số hoá đơn một dòng: Số tiền, Doanh thu chưa thuế và cột Kết quả "
               "(khớp / lệch / thiếu bên phải / thiếu bên trái).")
    return _recon_case(
        case,
        [("up_ledger", 0, ["sổ cái", "so_cai"], "Đọc file sổ cái doanh thu em tự tải lên."),
         ("up_vat", 1, ["bảng kê", "GTGT"], "Đọc file bảng kê hoá đơn GTGT em tự tải lên.")],
        k, k, lambda d: d["Số tiền"], lambda d: d["Doanh thu chưa thuế"], 0, lambda v: v,
        ["Số tiền"], ["Doanh thu chưa thuế"], "ket_qua_doi_chieu_so_cai_gtgt.xlsx",
        "Đối soát sổ cái với bảng kê theo Số hoá đơn. " + amount, ["khớp", "đối soát", "hoá đơn"],
        amount + " " + RECON_SIDES.format(l="sổ cái", r="bảng kê"), amount, out_say,
        pre_clean=(lambda d: d["Diễn giải"] != "Tổng cộng",
                   ("clean", ["Tổng cộng", "sổ cái"], "Bên sổ cái: bỏ dòng Tổng cộng ở cuối file "
                    "(Diễn giải = 'Tổng cộng').", corr)),
    )


def tc14(case):
    return _filter_case(
        case, ("web",), ["đơn hàng", "website"],
        "Đọc danh sách đơn hàng xuất từ trang quản trị website bán hàng.",
        lambda d: d["Trạng thái giao"] != "Đã giao" and d["Số ngày từ lúc đặt"] > 3,
        "Chỉ giữ đơn có Trạng thái giao khác 'Đã giao' (Chưa giao hoặc Đang giao) và Số ngày từ "
        "lúc đặt lớn hơn 3 (đúng 3 thì chưa tính).",
        ["chưa giao", "3 ngày", "Trạng thái giao"], ["Mã đơn"], "don_hang_tre.csv",
        "File danh sách đơn chưa giao đã đặt quá 3 ngày, giữ đủ các cột.",
        "Bỏ đơn 'Đã giao' và đơn có Số ngày từ lúc đặt từ 3 trở xuống.",
        "Đơn 'Đang giao' cũng là chưa giao; giữ cả 'Chưa giao' và 'Đang giao' nếu quá 3 ngày.",
        "Đơn chưa giao là đơn có Trạng thái giao khác 'Đã giao'; quá 3 ngày nghĩa là Số ngày từ lúc "
        "đặt lớn hơn 3.",
    )


def tc15(case):
    k = ["Mã hàng"]
    amount = "So cột Đơn giá hai bên theo Mã hàng; khác nhau bất kỳ là lệch, không có dung sai."
    out_say = ("File kết quả mỗi Mã hàng một dòng với cột Kết quả (khớp / lệch / thiếu bên phải / "
               "thiếu bên trái).")
    return _recon_case(
        case,
        [("supplier", 0, ["nhà cung cấp", "bảng giá mới", "bang_gia_ncc"],
          "Đọc bảng giá mới tải từ cổng nhà cung cấp."),
         ("erp", 1, ["ERP", "bảng giá đang dùng", "bang_gia_erp"],
          "Đọc bảng giá đang dùng tải từ ERP.")],
        k, k, lambda d: d["Đơn giá"], lambda d: d["Đơn giá"], 0, lambda v: v, (), (),
        "ket_qua_so_bang_gia.xlsx", "Đối soát bảng giá nhà cung cấp với ERP theo Mã hàng. " + amount,
        ["khớp", "đối soát", "đơn giá"],
        amount + " " + RECON_SIDES.format(l="bảng giá nhà cung cấp", r="bảng giá ERP"),
        amount, out_say, extras=["muahang.lead@example.test"], send=True,
    )


def tc16(case):
    tc, time = frame(case, 0)
    _, rate = frame(case, 1)
    price = {d["Cấp bậc"]: d["Đơn giá"] for d in rate}
    joined = [{**d, "Đơn giá": price.get(d["Cấp bậc"])} for d in time]
    for d in joined:
        d["Tiền tăng ca"] = d["Giờ tăng ca"] * d["Đơn giá"]
    cols = tc + ["Đơn giá", "Tiền tăng ca"]
    res = result("luong_tang_ca.xlsx", cols, joined, ["Mã NV"])
    join_rule = ("Ghép bảng chấm công với bảng đơn giá theo Cấp bậc; giữ mọi dòng của bảng chấm "
                 "công (left join).")
    formula = "Tạo cột Tiền tăng ca = Giờ tăng ca × Đơn giá."
    out_say = ("Bảng lương tăng ca mỗi nhân viên một dòng: Mã NV, Họ tên, Cấp bậc, Giờ tăng ca, "
               "Đơn giá, Tiền tăng ca.")
    skills = [
        source("S1", "up_time", case, 0, ["chấm công", "cham_cong"],
               "Đọc file bảng chấm công tháng em tự tải lên."),
        source("S2", "up_rate", case, 1, ["đơn giá", "don_gia"],
               "Đọc file bảng đơn giá tăng ca theo cấp bậc em tự tải lên."),
        skill("S3", "join", "join", ["ghép", "Cấp bậc"],
              table(["Mã NV", "Cấp bậc", "Giờ tăng ca", "Đơn giá"], joined), join_rule,
              rows_extra="Mỗi nhân viên chỉ một dòng; cấp bậc L4, L5 không có ai thì không thêm dòng.",
              rows_missing="Giữ mọi dòng của bảng chấm công, kể cả người có 0 giờ tăng ca.",
              kind_wrong="Bước này là ghép (join) hai bảng khác nhau theo Cấp bậc, không phải gộp "
                         "nối tiếp.",
              pending=join_rule),
        skill("S4", "derive", "clean", ["Tiền tăng ca", "tạo cột"],
              table(["Mã NV", "Tiền tăng ca"], joined), formula,
              values_wrong=formula, columns_wrong="Thêm cột Tiền tăng ca, giữ Mã NV.",
              pending=formula),
        output("S5", res, ["xuất", "bảng lương"], out_say),
    ]
    edges = [["S1", "S3"], ["S2", "S3"], ["S3", "S4"], ["S4", "S5"]]
    return case_v3(skills, "khi có {S1} và {S2} thì {S3} ghép; {S3} rồi {S4} rồi {S5}",
                   edges, res, out_say)


def tc17(case):
    k = ["Email công ty"]
    pend = ("Khớp hai danh sách theo Email công ty. Kết quả cần nhất là người đã nghỉ việc mà tài "
            "khoản vẫn đang hoạt động (khớp cả hai bên); file kết quả vẫn ghi đủ ba nhóm.")
    out_say = ("File kết quả mỗi Email công ty một dòng với cột Kết quả: khớp (đã nghỉ mà tài khoản "
               "còn hoạt động), thiếu bên phải (đã nghỉ, không còn tài khoản) hoặc thiếu bên trái "
               "(tài khoản hoạt động, không nghỉ việc).")
    return _recon_case(
        case,
        [("upload", 0, ["nghỉ việc", "nghi_viec"],
          "Đọc file danh sách nhân viên đã nghỉ việc em tự tải lên."),
         ("dir", 1, ["danh bạ", "tài khoản đang hoạt động"],
          "Đọc danh sách tài khoản đang hoạt động xuất từ trang quản trị danh bạ.")],
        k, k, None, None, 0, lambda v: v, (), (), "ket_qua_tai_khoan_nghi_viec.xlsx",
        "Đối soát danh sách nghỉ việc với tài khoản đang hoạt động theo Email công ty.",
        ["khớp", "đối soát", "email"],
        RECON_SIDES.format(l="danh sách nghỉ việc", r="danh sách tài khoản đang hoạt động"),
        pend, out_say, extras=["lan.it@example.test"], send=True,
    )


def tc18(case):
    return _filter_case(
        case, ("bi",), ["chi phí", "phòng ban", "BI"],
        "Đọc báo cáo chi phí theo phòng ban tải từ trang BI.",
        lambda d: d["Phòng ban"] != "Tổng cộng" and d["Ghi chú"] != "Bút toán thử",
        "Bỏ dòng có Phòng ban = 'Tổng cộng' và dòng có Ghi chú = 'Bút toán thử', giữ phần còn lại.",
        ["dòng lạ", "Tổng cộng", "Bút toán thử"], ["Phòng ban", "Khoản mục"],
        "chi_phi_phong_ban_sach.xlsx",
        "File chi phí theo phòng ban đã bỏ dòng Tổng cộng và dòng Bút toán thử, giữ đủ các cột.",
        "Còn sót dòng lạ: bỏ dòng Phòng ban = 'Tổng cộng' và dòng Ghi chú = 'Bút toán thử'.",
        "Chỉ bỏ hai loại dòng đó; các khoản chi thật giữ hết.",
        "Dòng lạ là: dòng có Phòng ban = 'Tổng cộng', và dòng có Ghi chú = 'Bút toán thử'. Bỏ hai "
        "loại dòng đó, giữ phần còn lại.", send=False,
    )


def tc19(case):
    return _filter_case(
        case, ("up_customers",), ["khách hàng", "tải lên"],
        "Đọc file danh sách khách hàng em tự tải lên mỗi tuần.",
        lambda d: d["Doanh số 12 tháng"] >= 50000000,
        "Khách hàng quan trọng là khách có Doanh số 12 tháng từ 50.000.000 trở lên (bằng 50.000.000 "
        "vẫn tính).", ["quan trọng", "Doanh số 12 tháng"], ["Mã KH"], "khach_hang_quan_trong.xlsx",
        "File danh sách khách hàng quan trọng, giữ đủ các cột.",
        "Bỏ khách có Doanh số 12 tháng dưới 50.000.000 (49.999.000 cũng bỏ).",
        "Khách có Doanh số 12 tháng đúng 50.000.000 vẫn giữ.",
        "Khách hàng quan trọng là khách có Doanh số 12 tháng từ 50.000.000 trở lên (bằng 50.000.000 "
        "vẫn tính).", send=False,
    )


def tc20(case):
    k = ["Mã khách hàng"]
    amount = ("Lệch nhiều là chênh lệch tuyệt đối giữa Số dư và Số dư xác nhận lớn hơn 100.000đ; "
              "bằng 100.000đ thì chưa đánh dấu. Đánh dấu chứ không bỏ dòng.")
    out_say = ("File kết quả mỗi Mã khách hàng một dòng: Số dư, Số dư xác nhận và cột Kết quả "
               "(khớp / lệch / thiếu bên phải / thiếu bên trái).")
    return _recon_case(
        case,
        [("up_acct", 0, ["kế toán", "phải thu", "cong_no_ke_toan"],
          "Đọc file công nợ phải thu theo phần mềm kế toán em tự tải lên."),
         ("up_conf", 1, ["xác nhận", "xac_nhan"],
          "Đọc file xác nhận công nợ khách hàng gửi về em tự tải lên.")],
        k, k, lambda d: d["Số dư"], lambda d: d["Số dư xác nhận"], 100000, lambda v: v,
        ["Số dư"], ["Số dư xác nhận"], "ket_qua_xac_nhan_cong_no.xlsx",
        "Đối soát công nợ kế toán với xác nhận của khách theo Mã khách hàng. " + amount,
        ["khớp", "đối soát", "lệch nhiều"],
        amount + " " + RECON_SIDES.format(l="sổ kế toán", r="xác nhận của khách"), amount, out_say,
    )


def tc21(case):
    bad = ("Đã hủy", "Bị thay thế")
    return _filter_case(
        case, ("portal",), ["hoá đơn đầu vào", "mua vào"],
        "Đọc danh sách hoá đơn mua vào tháng trước tải từ cổng hoá đơn đầu vào.",
        lambda d: d["Trạng thái hóa đơn"] not in bad and d["Tổng tiền thanh toán"] != 0,
        "Loại hoá đơn đáng ngờ: Trạng thái hóa đơn = 'Đã hủy' hoặc 'Bị thay thế', hoặc Tổng tiền "
        "thanh toán bằng 0; giữ phần còn lại.", ["đáng ngờ", "Trạng thái hóa đơn"],
        ["Ký hiệu", "Số hóa đơn"], "hoa_don_dau_vao_hop_le.xlsx",
        "File hoá đơn mua vào đã loại hoá đơn đáng ngờ, giữ đủ các cột.",
        "Còn sót hoá đơn đáng ngờ: loại 'Đã hủy', 'Bị thay thế' và hoá đơn có Tổng tiền thanh toán "
        "bằng 0.",
        "Hoá đơn 'Hóa đơn điều chỉnh' không đáng ngờ, giữ lại.",
        "Hoá đơn đáng ngờ là hoá đơn có Trạng thái hóa đơn = 'Đã hủy' hoặc 'Bị thay thế', hoặc có "
        "Tổng tiền thanh toán bằng 0. Loại các hoá đơn đó, giữ phần còn lại.", send=False,
    )


def tc22(case):
    return _filter_case(
        case, ("admin",), ["máy chủ", "quản trị"],
        "Đọc danh sách máy chủ xuất từ trang quản trị máy chủ.",
        lambda d: d["Dung lượng trống (%)"] < 10,
        "Chỉ giữ máy có Dung lượng trống (%) nhỏ hơn 10 (đúng 10 thì bỏ).",
        ["10%", "Dung lượng trống"], ["Tên máy"], "may_chu_sap_day.csv",
        "File danh sách máy chủ có Dung lượng trống (%) dưới 10, giữ đủ các cột. Không gửi dữ liệu "
        "cho ai.",
        "Máy có Dung lượng trống (%) đúng 10 hoặc lớn hơn thì bỏ.",
        "Giữ mọi máy có Dung lượng trống (%) nhỏ hơn 10, kể cả 9,5.",
        "Dùng cột Dung lượng trống (%): giữ máy có giá trị nhỏ hơn 10 (đúng 10 thì bỏ).", send=False,
    )


def tc23(case):
    return _map_sum(
        case, ("card", "sum"), ["nhiên liệu", "đổ xăng", "thẻ"],
        "Đọc lịch sử đổ xăng tháng trước tải từ cổng thẻ nhiên liệu, mỗi vùng Miền Bắc, Miền Nam "
        "một file.",
        "Gộp 2 file lịch sử đổ xăng của 2 vùng thành một bảng, giữ mọi dòng.",
        ["Biển số xe"], ["Số lít", "Thành tiền"], ["Biển số xe", "Số lít", "Thành tiền"],
        "Cộng Số lít và Thành tiền theo Biển số xe; mỗi xe một dòng gồm Biển số xe, tổng Số lít, "
        "tổng Thành tiền.",
        "nhien_lieu_theo_xe.xlsx",
        "File kết quả mỗi xe một dòng: Biển số xe, tổng Số lít, tổng Thành tiền.",
        sum_pending="Số tiền là cột Thành tiền. Cộng Số lít và Thành tiền theo Biển số xe; mỗi xe "
                    "một dòng.",
    )
