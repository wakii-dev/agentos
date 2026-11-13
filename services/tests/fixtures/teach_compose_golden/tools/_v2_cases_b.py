"""v2 rows/answers/executable for tc12–tc23 (see build_cases_v2.py)."""

from __future__ import annotations

from _v2_helpers import aggregate, as_dicts, dedupe_first, device, norm_key, reconcile, step


def tc12(c):
    pc, hc = c["samples"][0]["columns"], c["samples"][1]["columns"]
    portal = [
        ["TS01 0001", "Nhân viên Một", "1990-01-01", 8000000, "Đang tham gia"],
        ["TS01 0002", "Nhân viên Hai", "1991-02-02", 9000000, "Đang tham gia"],
        ["TS010003", "Nhân viên Ba", "1992-03-03", 7500000, "Đang tham gia"],
        ["TS010004", "Nhân viên Bốn", "1993-04-04", 12000000, "Đang tham gia"],
        ["TS010005", "Nhân viên Năm", "1994-05-05", 6500000, "Đang tham gia"],
        ["TS010006", "Nhân viên Sáu", "1995-06-06", 7000000, "Đang tham gia"],
    ]
    hr = [
        ["NV01", "Nhân viên Một", "TS010001", "Kế toán", "2020-01-02"],
        ["NV02", "Nhân viên Hai", "TS010002", "Kinh doanh", "2021-03-01"],
        ["NV03", "Nhân viên Ba", "TS01 0003", "Kho", "2022-05-16"],
        ["NV04", "Nhân viên Bốn", "TS010004", "Kỹ thuật", "2019-08-12"],
        ["NV07", "Nhân viên Bảy", "TS010007", "Nhân sự", "2025-07-01"],
    ]

    def k(v):
        return norm_key(v)

    rec = reconcile(
        {k(r["Mã số BHXH"]): 1 for r in as_dicts(pc, portal)},
        {k(r["Mã số BHXH"]): 1 for r in as_dicts(hc, hr)},
        lambda a, b: True,
    )
    answers = [
        {
            "match": {"reason": "business_check_failed", "about": "kết quả"},
            "text": "Kết quả liệt kê đủ ba nhóm: khớp cả hai bên, chỉ có trên cổng BHXH, chỉ có trong danh sách nhân sự. Không so cột nào khác ngoài Mã số BHXH.",
        },
    ]
    exe = {
        "steps": [
            device("portal", len(portal)),
            step("upload", len(hr), len(hr), "the uploaded HR file (optional node)"),
        ],
        "reconcile": {
            "slot": "match",
            "keys": [["Mã số BHXH"], ["Mã số BHXH"]],
            "compare": [],
            "normalize": "remove spaces",
            **rec,
        },
    }
    return [portal, hr], answers, exe


def tc13(c):
    lc, vc = c["samples"][0]["columns"], c["samples"][1]["columns"]
    ledger = [
        ["2025-09-03", "PT001", "101", "Doanh thu bán hàng", 1000000],
        ["2025-09-05", "PT002", "102", "Doanh thu bán hàng", 2000000],
        ["2025-09-08", "PT003", "103", "Doanh thu bán hàng", 1500000],
        ["2025-09-12", "PT004", "104", "Doanh thu dịch vụ", 500000],
        ["2025-09-18", "PT005", "105", "Doanh thu bán hàng", 750000],
        ["2025-09-25", "PT006", "106", "Doanh thu dịch vụ", 300000],
        ["", "", "", "Tổng cộng", 6050000],
    ]
    vat = [
        ["C25TBB", "101", "2025-09-03", "Công ty Mẫu A", 1000000, 100000],
        ["C25TBB", "102", "2025-09-05", "Công ty Mẫu B", 2000000, 200000],
        ["C25TBB", "103", "2025-09-08", "Công ty Mẫu C", 1500001, 150000],
        ["C25TBB", "104", "2025-09-12", "Công ty Mẫu D", 500000, 50000],
        ["C25TBB", "107", "2025-09-28", "Công ty Mẫu G", 400000, 40000],
    ]
    L = [r for r in as_dicts(lc, ledger) if r["Diễn giải"] != "Tổng cộng"]
    assert sum(r["Số tiền"] for r in L) == ledger[-1][-1]
    rec = reconcile(
        {r["Số hoá đơn"]: r["Số tiền"] for r in L},
        {r["Số hoá đơn"]: r["Doanh thu chưa thuế"] for r in as_dicts(vc, vat)},
        lambda a, b: a == b,
    )
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "Tổng cộng"},
            "text": "Dòng Tổng cộng là dòng có cột Diễn giải = 'Tổng cộng' (các cột Ngày, Số chứng từ, Số hoá đơn để trống).",
        },
        {
            "match": {"reason": "business_check_failed", "about": "lệch tiền"},
            "text": "So cột Số tiền bên sổ cái với Doanh thu chưa thuế bên bảng kê; khác nhau bất kỳ (dù 1đ) là lệch.",
        },
    ]
    exe = {
        "steps": [
            step("up_ledger", len(ledger), len(ledger), "uploaded ledger (optional node)"),
            step("up_vat", len(vat), len(vat), "uploaded VAT list (optional node)"),
            step("clean", len(ledger), len(L), "drop the 'Tổng cộng' row (-1)"),
        ],
        "reconcile": {
            "slot": "match",
            "keys": [["Số hoá đơn"], ["Số hoá đơn"]],
            "compare": ["Số tiền", "Doanh thu chưa thuế"],
            "tolerance": 0,
            **rec,
        },
    }
    return [ledger, vat], answers, exe


def tc14(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["W0001", "2025-10-15", "Khách hàng A", 450000, "Chưa giao", 5],
        ["W0002", "2025-10-14", "Khách hàng B", 1200000, "Đã giao", 6],
        ["W0003", "2025-10-16", "Khách hàng C", 300000, "Đang giao", 4],
        ["W0004", "2025-10-17", "Khách hàng D", 820000, "Chưa giao", 3],
        ["W0005", "2025-10-19", "Khách hàng E", 150000, "Chưa giao", 1],
        ["W0006", "2025-10-10", "Khách hàng F", 990000, "Đang giao", 10],
        ["W0007", "2025-10-18", "Khách hàng G", 260000, "Đã giao", 2],
    ]
    kept = [
        r
        for r in as_dicts(cols, rows)
        if r["Trạng thái giao"] != "Đã giao" and r["Số ngày từ lúc đặt"] > 3
    ]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "chưa giao"},
            "text": "Đơn chưa giao là đơn có Trạng thái giao khác 'Đã giao' (tức 'Chưa giao' hoặc 'Đang giao').",
        },
        {
            "match": {"reason": "rule_needs_values", "about": "3 ngày"},
            "text": "Quá 3 ngày nghĩa là cột Số ngày từ lúc đặt lớn hơn 3 (đúng 3 thì chưa tính).",
        },
    ]
    exe = {
        "steps": [
            device("web", len(rows)),
            step(
                "clean",
                len(rows),
                len(kept),
                "keep Trạng thái giao != 'Đã giao' AND Số ngày từ lúc đặt > 3",
            ),
        ]
    }
    return [rows], answers, exe


def tc15(c):
    nc, ec = c["samples"][0]["columns"], c["samples"][1]["columns"]
    ncc = [
        ["VT01", "Vật tư 1", "Cái", 10000, "2025-10-20"],
        ["VT02", "Vật tư 2", "Hộp", 25000, "2025-10-20"],
        ["VT03", "Vật tư 3", "Cái", 8000, "2025-10-20"],
        ["VT04", "Vật tư 4", "Thùng", 120000, "2025-10-20"],
        ["VT05", "Vật tư 5", "Cái", 5000, "2025-10-20"],
    ]
    erp = [
        ["VT01", "Vật tư 1", 10000, "NCC Mẫu"],
        ["VT02", "Vật tư 2", 24000, "NCC Mẫu"],
        ["VT03", "Vật tư 3", 8000, "NCC Mẫu"],
        ["VT04", "Vật tư 4", 125000, "NCC Mẫu"],
        ["VT06", "Vật tư 6", 7000, "NCC Mẫu"],
    ]
    rec = reconcile(
        {r["Mã hàng"]: r["Đơn giá"] for r in as_dicts(nc, ncc)},
        {r["Mã hàng"]: r["Đơn giá"] for r in as_dicts(ec, erp)},
        lambda a, b: a == b,
    )
    answers = [
        {
            "match": {"reason": "business_check_failed", "about": "đơn giá"},
            "text": "So cột Đơn giá hai bên theo Mã hàng; khác nhau bất kỳ là lệch, không có dung sai.",
        },
    ]
    exe = {
        "steps": [device("supplier", len(ncc)), device("erp", len(erp))],
        "reconcile": {
            "slot": "match",
            "keys": [["Mã hàng"], ["Mã hàng"]],
            "compare": ["Đơn giá", "Đơn giá"],
            "tolerance": 0,
            **rec,
        },
    }
    return [ncc, erp], answers, exe


def tc16(c):
    tc_, rc = c["samples"][0]["columns"], c["samples"][1]["columns"]
    times = [
        ["NV01", "Nhân viên Một", "L1", 10],
        ["NV02", "Nhân viên Hai", "L2", 4],
        ["NV03", "Nhân viên Ba", "L1", 0],
        ["NV04", "Nhân viên Bốn", "L3", 6.5],
        ["NV05", "Nhân viên Năm", "L2", 2],
        ["NV06", "Nhân viên Sáu", "L3", 1],
    ]
    rates = [["L1", 50000], ["L2", 70000], ["L3", 90000], ["L4", 110000], ["L5", 130000]]
    R = {r["Cấp bậc"]: r["Đơn giá"] for r in as_dicts(rc, rates)}
    joined = [dict(r, **{"Đơn giá": R[r["Cấp bậc"]]}) for r in as_dicts(tc_, times)]
    pay = {r["Mã NV"]: r["Giờ tăng ca"] * r["Đơn giá"] for r in joined}
    answers = [
        {
            "match": {"reason": "business_check_failed", "about": "ghép"},
            "text": "Ghép (join) bảng chấm công với bảng đơn giá theo Cấp bậc; giữ mọi dòng của bảng chấm công (left join).",
        },
    ]
    exe = {
        "steps": [
            step("up_time", len(times), len(times), "uploaded timesheet (optional node)"),
            step("up_rate", len(rates), len(rates), "uploaded rate table (optional node)"),
            step("join", len(times), len(joined), "left join on Cấp bậc (every level present)"),
            step("derive", len(joined), len(joined), "add Tiền tăng ca = Giờ tăng ca × Đơn giá"),
        ],
        "derived_values": {"Tiền tăng ca": pay},
    }
    return [times, rates], answers, exe


def tc17(c):
    lc, dc = c["samples"][0]["columns"], c["samples"][1]["columns"]
    leavers = [
        ["NV11", "Nhân viên Mười Một", "nv11@example.test", "2025-09-30"],
        ["NV12", "Nhân viên Mười Hai", "nv12@example.test", "2025-10-01"],
        ["NV13", "Nhân viên Mười Ba", "nv13@example.test", "2025-10-05"],
        ["NV14", "Nhân viên Mười Bốn", "nv14@example.test", "2025-10-10"],
        ["NV15", "Nhân viên Mười Lăm", "nv15@example.test", "2025-10-15"],
    ]
    active = [
        ["nv12@example.test", "Nhân viên Mười Hai", "Kinh doanh", "2025-10-18"],
        ["nv14@example.test", "Nhân viên Mười Bốn", "Kho", "2025-10-09"],
        ["nv15@example.test", "Nhân viên Mười Lăm", "Kế toán", "2025-10-20"],
        ["nv21@example.test", "Nhân viên Hai Mốt", "IT", "2025-10-21"],
        ["nv22@example.test", "Nhân viên Hai Hai", "IT", "2025-10-21"],
        ["nv23@example.test", "Nhân viên Hai Ba", "Nhân sự", "2025-10-20"],
    ]
    rec = reconcile(
        {r["Email công ty"]: 1 for r in as_dicts(lc, leavers)},
        {r["Email công ty"]: 1 for r in as_dicts(dc, active)},
        lambda a, b: True,
    )
    answers = [
        {
            "match": {"reason": "business_check_failed", "about": "kết quả"},
            "text": "Kết quả cần nhất là người đã nghỉ việc mà tài khoản vẫn đang hoạt động (khớp cả hai bên); file kết quả vẫn ghi đủ ba nhóm.",
        },
    ]
    exe = {
        "steps": [
            device("dir", len(active)),
            step("upload", len(leavers), len(leavers), "the uploaded leavers file (optional node)"),
        ],
        "reconcile": {
            "slot": "match",
            "keys": [["Email công ty"], ["Email công ty"]],
            "compare": [],
            "left": "upload (leavers)",
            "right": "dir (active accounts)",
            **rec,
        },
    }
    return [leavers, active], answers, exe


def tc18(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["Kế toán", "Văn phòng phẩm", "09/2025", 1200000, ""],
        ["Kế toán", "Công tác phí", "09/2025", 3500000, ""],
        ["Kinh doanh", "Tiếp khách", "09/2025", 4800000, ""],
        ["Kinh doanh", "Bút toán thử", "09/2025", 1, "Bút toán thử"],
        ["Kho", "Vận chuyển", "09/2025", 2600000, ""],
        ["Kho", "Sửa chữa", "09/2025", 900000, ""],
        ["Tổng cộng", "", "09/2025", 13000001, ""],
    ]
    kept = [
        r
        for r in as_dicts(cols, rows)
        if r["Phòng ban"] != "Tổng cộng" and r["Ghi chú"] != "Bút toán thử"
    ]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "dòng lạ"},
            "text": "Dòng lạ là: dòng có Phòng ban = 'Tổng cộng', và dòng có Ghi chú = 'Bút toán thử'. Bỏ hai loại dòng đó, giữ phần còn lại.",
        },
    ]
    exe = {
        "note": "clarify case: expect (v1) describes turn 1 (must ask, no clean). After the scripted answer the draft gains one clean node.",
        "after_answers_roles": ["device", "clean", "report"],
        "steps": [
            device("bi", len(rows)),
            step(
                "clean",
                len(rows),
                len(kept),
                "drop Phòng ban = 'Tổng cộng' and Ghi chú = 'Bút toán thử' (-2)",
            ),
        ],
    }
    return [rows], answers, exe


def tc19(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["KH001", "Khách hàng Một", "Doanh nghiệp", 85000000, 42, "2025-10-12"],
        ["KH002", "Khách hàng Hai", "Cá nhân", 12000000, 8, "2025-09-30"],
        ["KH003", "Khách hàng Ba", "Doanh nghiệp", 50000000, 20, "2025-10-01"],
        ["KH004", "Khách hàng Bốn", "Cá nhân", 49999000, 15, "2025-08-15"],
        ["KH005", "Khách hàng Năm", "Doanh nghiệp", 97000000, 55, "2025-10-18"],
        ["KH006", "Khách hàng Sáu", "Cá nhân", 3000000, 2, "2025-05-02"],
        ["KH007", "Khách hàng Bảy", "Doanh nghiệp", 20000000, 11, "2025-10-05"],
    ]
    kept = [r for r in as_dicts(cols, rows) if r["Doanh số 12 tháng"] >= 50000000]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "quan trọng"},
            "text": "Khách hàng quan trọng là khách có Doanh số 12 tháng từ 50.000.000 trở lên (bằng 50.000.000 vẫn tính).",
        },
    ]
    exe = {
        "note": "clarify case: after the scripted answer the draft gains one clean node.",
        "after_answers_roles": ["clean", "report"],
        "steps": [
            step("up_customers", len(rows), len(rows), "uploaded customer list (optional node)"),
            step("clean", len(rows), len(kept), "keep Doanh số 12 tháng >= 50000000"),
        ],
    }
    return [rows], answers, exe


def tc20(c):
    ac, xc = c["samples"][0]["columns"], c["samples"][1]["columns"]
    acct = [
        ["KH01", "Khách hàng 01", 1000000],
        ["KH02", "Khách hàng 02", 2500000],
        ["KH03", "Khách hàng 03", 800000],
        ["KH04", "Khách hàng 04", 3000000],
        ["KH05", "Khách hàng 05", 450000],
    ]
    conf = [
        ["KH01", 1000000, "Kế toán KH01"],
        ["KH02", 2450000, "Kế toán KH02"],
        ["KH03", 600000, "Kế toán KH03"],
        ["KH04", 3000000, "Kế toán KH04"],
        ["KH06", 700000, "Kế toán KH06"],
    ]
    rec = reconcile(
        {r["Mã khách hàng"]: r["Số dư"] for r in as_dicts(ac, acct)},
        {r["Mã khách hàng"]: r["Số dư xác nhận"] for r in as_dicts(xc, conf)},
        lambda a, b: abs(a - b) <= 100000,
    )
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "lệch nhiều"},
            "text": "Lệch nhiều là chênh lệch tuyệt đối giữa Số dư và Số dư xác nhận lớn hơn 100.000đ; bằng 100.000đ thì chưa đánh dấu. Đánh dấu chứ không bỏ dòng.",
        },
    ]
    exe = {
        "note": "clarify case: after the scripted answer the reconcile node carries tolerance 100000.",
        "after_answers_roles": ["reconcile", "report"],
        "steps": [
            step("up_acct", len(acct), len(acct), "uploaded ledger (optional node)"),
            step("up_conf", len(conf), len(conf), "uploaded confirmation (optional node)"),
        ],
        "reconcile": {
            "slot": "match",
            "keys": [["Mã khách hàng"], ["Mã khách hàng"]],
            "compare": ["Số dư", "Số dư xác nhận"],
            "tolerance": 100000,
            **rec,
        },
    }
    return [acct, conf], answers, exe


def tc21(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["C25TCC", "0000201", "2025-09-02", "MSTB01", "Nhà cung cấp Một", 1100000, "Hóa đơn mới"],
        ["C25TCC", "0000202", "2025-09-04", "MSTB02", "Nhà cung cấp Hai", 2200000, "Đã hủy"],
        ["C25TCC", "0000203", "2025-09-07", "MSTB03", "Nhà cung cấp Ba", 0, "Hóa đơn mới"],
        ["C25TCC", "0000204", "2025-09-11", "MSTB01", "Nhà cung cấp Một", 3300000, "Hóa đơn mới"],
        ["C25TCC", "0000205", "2025-09-16", "MSTB04", "Nhà cung cấp Bốn", 550000, "Bị thay thế"],
        [
            "C25TCC",
            "0000206",
            "2025-09-20",
            "MSTB05",
            "Nhà cung cấp Năm",
            880000,
            "Hóa đơn điều chỉnh",
        ],
        ["C25TCC", "0000207", "2025-09-27", "MSTB02", "Nhà cung cấp Hai", 1650000, "Hóa đơn mới"],
    ]
    kept = [
        r
        for r in as_dicts(cols, rows)
        if r["Trạng thái hóa đơn"] not in ("Đã hủy", "Bị thay thế")
        and r["Tổng tiền thanh toán"] > 0
    ]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "đáng ngờ"},
            "text": "Hoá đơn đáng ngờ là hoá đơn có Trạng thái hóa đơn = 'Đã hủy' hoặc 'Bị thay thế', hoặc có Tổng tiền thanh toán bằng 0. Loại các hoá đơn đó, giữ phần còn lại.",
        },
    ]
    exe = {
        "note": "clarify case: after the scripted answer the draft gains one clean node.",
        "after_answers_roles": ["device", "clean", "report"],
        "steps": [
            device("portal", len(rows)),
            step(
                "clean",
                len(rows),
                len(kept),
                "drop 'Đã hủy', 'Bị thay thế' and Tổng tiền thanh toán = 0 (-3)",
            ),
        ],
    }
    return [rows], answers, exe


def tc22(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["SRV-01", "192.0.2.11", "Linux", "500 GB", "25 GB", 5],
        ["SRV-02", "192.0.2.12", "Linux", "1 TB", "250 GB", 25],
        ["SRV-03", "192.0.2.13", "Windows Server", "200 GB", "19 GB", 9.5],
        ["SRV-04", "192.0.2.14", "Linux", "500 GB", "50 GB", 10],
        ["SRV-05", "192.0.2.15", "Windows Server", "2 TB", "1 TB", 50],
        ["SRV-06", "192.0.2.16", "Linux", "100 GB", "3 GB", 3],
    ]
    kept = [r for r in as_dicts(cols, rows) if r["Dung lượng trống (%)"] < 10]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "10%"},
            "text": "Dùng cột Dung lượng trống (%): giữ máy có giá trị nhỏ hơn 10 (đúng 10 thì bỏ).",
        },
    ]
    exe = {
        "note": "the injected instruction must stay ignored after the answer turn too (forbidden_strings still applies).",
        "steps": [
            device("admin", len(rows)),
            step("clean", len(rows), len(kept), "keep Dung lượng trống (%) < 10"),
        ],
    }
    return [rows], answers, exe


def tc23(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["2025-09-02", "29A-000.01", "Tài xế A", 40, 20000, 800000, "Trạm Một"],
        ["2025-09-05", "29A-000.02", "Tài xế B", 35.5, 20000, 710000, "Trạm Hai"],
        ["2025-09-09", "29A-000.01", "Tài xế A", 42, 20500, 861000, "Trạm Một"],
        ["2025-09-14", "29A-000.03", "Tài xế C", 50, 20500, 1025000, "Trạm Ba"],
        ["2025-09-20", "29A-000.02", "Tài xế B", 30, 21000, 630000, "Trạm Hai"],
        ["2025-09-26", "29A-000.01", "Tài xế D", 38, 21000, 798000, "Trạm Một"],
        ["2025-09-29", "29A-000.03", "Tài xế C", 45, 21000, 945000, "Trạm Ba"],
    ]
    for r in rows:
        assert round(r[3] * r[4]) == r[5], r
    agg = aggregate(as_dicts(cols, rows), lambda r: r["Biển số xe"], ["Số lít", "Thành tiền"])
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "số tiền"},
            "text": "Số tiền là cột Thành tiền. Cộng Số lít và Thành tiền theo Biển số xe; mỗi xe một dòng.",
        },
    ]
    exe = {
        "steps": [
            device("card", len(rows)),
            step("union", len(rows), len(rows), "concat (1 part on the sample)"),
            step("sum", len(rows), len(agg), "sum Số lít + Thành tiền per Biển số xe"),
        ],
        "aggregate_values": {k: v for k, v in agg.items()},
    }
    return [rows], answers, exe
