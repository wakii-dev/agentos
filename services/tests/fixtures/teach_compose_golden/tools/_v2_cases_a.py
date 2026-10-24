"""v2 rows/answers/executable for tc01–tc11 (see build_cases_v2.py)."""

from __future__ import annotations

from _v2_helpers import aggregate, as_dicts, dedupe_first, device, norm_key, reconcile, step

# ── per-case data + expected outcome ─────────────────────────────────────────
# Each builder returns (rows_per_sample: list[list[list]], answers, executable).
# Map / union convention on the sample (README §v2): the sample file stands for ONE
# item of the map; the union of one part equals that part, so counts pass through.


def tc01(c):
    inv_cols, bi_cols = c["samples"][0]["columns"], c["samples"][1]["columns"]
    inv = [
        [
            1,
            "1",
            "C25TAA",
            "0000123",
            "2025-09-03",
            "MSTA01",
            "Công ty Mẫu A",
            1000000,
            100000,
            1100000,
            "Hóa đơn mới",
        ],
        [
            2,
            "1",
            " c25taa ",
            "0000124",
            "2025-09-04",
            "MSTA02",
            "Công ty Mẫu B",
            2000000,
            200000,
            2200000,
            "Hóa đơn mới",
        ],
        [
            3,
            "1",
            "C25TAA",
            "0000125",
            "2025-09-05",
            "MSTA03",
            "Công ty Mẫu C",
            500000,
            50000,
            550000,
            "Đã hủy",
        ],
        [
            4,
            "1",
            "C25TAA",
            "0000126",
            "2025-09-08",
            "MSTA04",
            "Công ty Mẫu D",
            3000000,
            300000,
            3300000,
            "Hóa đơn mới",
        ],
        [
            5,
            "1",
            "C25TAA",
            " 0000127",
            "2025-09-09",
            "MSTA05",
            "Công ty Mẫu E",
            400000,
            40000,
            440000,
            "Hóa đơn mới",
        ],
        [
            6,
            "1",
            "C25TAA",
            "0000124",
            "2025-09-04",
            "MSTA02",
            "Công ty Mẫu B",
            2000000,
            200000,
            2200000,
            "Hóa đơn mới",
        ],
        [
            7,
            "1",
            "C25TAA",
            "0000128",
            "2025-09-10",
            "MSTA06",
            "Công ty Mẫu F",
            600000,
            60000,
            660000,
            "Hóa đơn mới",
        ],
    ]
    bi = [
        ["Hà Nội", "C25TAA", "123", "DH001", "2025-09-03", "Bán lẻ", 1000000, 100000, 1100000],
        ["Hà Nội", "C25TAA", "124", "DH002", "2025-09-04", "Bán lẻ", 1090909, 109091, 1200000],
        ["Hà Nội", "c25taa", "0124", "DH002", "2025-09-04", "Bán lẻ", 909091, 90909, 1000000],
        ["Đà Nẵng", "C25TAA", "126", "DH003", "2025-09-08", "Bán lẻ", 3004545, 300455, 3305000],
        ["HCM", "C25TAA", "127", "DH004", "2025-09-09", "Bán lẻ", 400455, 40045, 440500],
        ["HCM", "C25TAA", "129", "DH005", "2025-09-09", "Bán sỉ", 818182, 81818, 900000],
        ["HCM", "C25TAA", "130", "DH006", "2025-09-10", "Bán lẻ", 700000, 70000, 770000],
    ]
    inv_d, B = as_dicts(inv_cols, inv), as_dicts(bi_cols, bi)
    i1 = [r for r in inv_d if r["Trạng thái hóa đơn"] != "Đã hủy"]

    def ik(r):
        return (norm_key(r["Ký hiệu hóa đơn"]), norm_key(r["Số hóa đơn"], True))

    i2 = dedupe_first(i1, ik)
    b1 = [r for r in B if r["Loại Đơn Hàng"] == "Bán lẻ"]

    def bk(r):
        return (norm_key(r["Ký hiệu HĐ"]), norm_key(r["Số Hóa Đơn Đỏ"], True))

    b2 = aggregate(b1, bk, ["Thành Tiền"])
    rec = reconcile(
        {ik(r): r["Tổng tiền thanh toán"] for r in i2},
        {k: v["Thành Tiền"] for k, v in b2.items()},
        lambda a, b: abs(a - b) <= 1000,
    )
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "huỷ"},
            "text": "Hoá đơn đã huỷ là dòng có cột Trạng thái hóa đơn = 'Đã hủy'.",
        },
        {
            "match": {"reason": "rule_needs_values", "about": "Bán lẻ"},
            "text": "Đơn Bán lẻ là dòng có cột Loại Đơn Hàng = 'Bán lẻ'.",
        },
        {
            "match": {"reason": "business_check_failed", "about": "tổng tiền"},
            "text": "So cột Tổng tiền thanh toán bên hoá đơn với tổng Thành Tiền bên BI; chênh lệch tuyệt đối lớn hơn 1.000đ là lệch, bằng 1.000đ vẫn là khớp.",
        },
        {
            "match": {"reason": "rule_not_expressible", "about": "số 0"},
            "text": "Khoá là Ký hiệu hóa đơn + Số hóa đơn bên hoá đơn và Ký hiệu HĐ + Số Hóa Đơn Đỏ bên BI; với cả hai: bỏ mọi khoảng trắng, viết hoa, bỏ các số 0 ở đầu số hoá đơn.",
        },
    ]
    exe = {
        "steps": [
            device("portal", len(inv)),
            step("union", len(inv), len(inv), "concat of the parts (1 part on the sample)"),
            step(
                "clean_inv",
                len(inv),
                len(i2),
                "drop 'Đã hủy' (-1), normalise keys, dedupe keep-first on key (-1)",
            ),
            device("bi", len(bi)),
            step(
                "clean_bi",
                len(bi),
                len(b2),
                "keep 'Bán lẻ' (-1), normalise keys, sum Thành Tiền per key (2 rows of 124 → 1)",
            ),
        ],
        "reconcile": {
            "slot": "match",
            "keys": [["Ký hiệu hóa đơn", "Số hóa đơn"], ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ"]],
            "compare": ["Tổng tiền thanh toán", "Thành Tiền"],
            "tolerance": 1000,
            **rec,
        },
    }
    return [inv, bi], answers, exe


def tc02(c):
    s_cols, l_cols = c["samples"][0]["columns"], c["samples"][1]["columns"]
    stock = [
        ["KB", "SP01", "Bút bi", "Cái", "A1", 100, "Đang kinh doanh"],
        ["KB", " sp01 ", "Bút bi", "Cái", "A2", 20, "Đang kinh doanh"],
        ["KB", "SP02", "Giấy A4", "Ram", "A1", 50, "Đang kinh doanh"],
        ["KB", "SP03", "Kẹp giấy", "Hộp", "B1", 30, "Ngừng kinh doanh"],
        ["KB", "SP04", "Bìa hồ sơ", "Cái", "B2", 40, "Đang kinh doanh"],
        ["KB", "SP05", "Băng dính", "Cuộn", "B3", 15, "Đang kinh doanh"],
    ]
    ledger = [
        ["KB", "SP01", "Bút bi", 120],
        ["KB", "SP02", "Giấy A4", 48],
        ["KB", "SP03", "Kẹp giấy", 30],
        ["KB", "SP04", "Bìa hồ sơ", 40],
        ["KB", "SP06", "Thước kẻ", 10],
    ]
    S, L = as_dicts(s_cols, stock), as_dicts(l_cols, ledger)
    s1 = [r for r in S if r["Trạng thái"] != "Ngừng kinh doanh"]

    def key(r):
        return (norm_key(r["Mã kho"]), norm_key(r["Mã hàng"]))

    s2 = aggregate(s1, key, ["Số lượng tồn"])
    rec = reconcile(
        {k: v["Số lượng tồn"] for k, v in s2.items()},
        {key(r): r["Tồn sổ sách"] for r in L},
        lambda a, b: a == b,
    )
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "Ngừng kinh doanh"},
            "text": "Mặt hàng ngừng kinh doanh là dòng có cột Trạng thái = 'Ngừng kinh doanh'.",
        },
        {
            "match": {"reason": "business_check_failed", "about": "số lượng"},
            "text": "So tổng Số lượng tồn (thực tế, đã cộng theo kho + mã hàng) với Số lượng (đổi tên từ Tồn sổ sách); khác nhau bất kỳ là lệch.",
        },
    ]
    exe = {
        "steps": [
            device("wms", len(stock)),
            step("union", len(stock), len(stock), "concat (1 part on the sample)"),
            step(
                "clean_stock",
                len(stock),
                len(s2),
                "drop 'Ngừng kinh doanh' (-1), normalise Mã hàng, sum Số lượng tồn per Mã kho + Mã hàng (SP01 A1+A2 → 1)",
            ),
            device("erp", len(ledger)),
            step(
                "clean_ledger",
                len(ledger),
                len(ledger),
                "rename Tồn sổ sách → Số lượng (row count unchanged, columns change)",
            ),
        ],
        "reconcile": {
            "slot": "match",
            "keys": [["Mã kho", "Mã hàng"], ["Mã kho", "Mã hàng"]],
            "compare": ["Số lượng tồn", "Số lượng"],
            "tolerance": 0,
            **rec,
        },
    }
    return [stock, ledger], answers, exe


def tc03(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["NV001", "Nhân viên Một", "Sản xuất", "2025-10-13", "07:30", "18:30", 2],
        ["NV001", "Nhân viên Một", "Sản xuất", "2025-10-14", "07:30", "18:00", 1.5],
        ["NV002", "Nhân viên Hai", "Kho", "2025-10-13", "08:00", "17:00", 0],
        ["NV002", "Nhân viên Hai", "Kho", "2025-10-15", "08:00", "20:00", 3],
        ["NV003", "Nhân viên Ba", "Bảo trì", "2025-10-13", "07:00", "17:00", 1],
        ["NV003", "Nhân viên Ba", "Bảo trì", "2025-10-16", "07:00", "18:30", 2.5],
        ["NV001", "Nhân viên Một", "Sản xuất", "2025-10-17", "07:30", "17:00", 0.5],
    ]
    agg = aggregate(as_dicts(cols, rows), lambda r: r["Mã NV"], ["Giờ tăng ca"])
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "tăng ca"},
            "text": "Cộng cột Giờ tăng ca theo Mã NV; kết quả mỗi nhân viên một dòng gồm Mã NV và tổng Giờ tăng ca.",
        },
    ]
    exe = {
        "steps": [
            device("portal", len(rows)),
            step("union", len(rows), len(rows), "concat (1 part on the sample)"),
            step("sum", len(rows), len(agg), "sum Giờ tăng ca per Mã NV"),
        ],
        "aggregate_values": {k: v["Giờ tăng ca"] for k, v in agg.items()},
    }
    return [rows], answers, exe


def tc04(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["GH1-0001", "2025-09-02", "SKU-A", "Sản phẩm A", 2, 200000, "Đã giao"],
        ["GH1-0002", "2025-09-03", "SKU-B", "Sản phẩm B", 1, 150000, "Đã giao"],
        ["GH1-0003", "2025-09-05", "SKU-A", "Sản phẩm A", 1, 100000, "Đã giao"],
        ["GH1-0004", "2025-09-06", "SKU-C", "Sản phẩm C", 3, 90000, "Đã hủy"],
        ["GH1-0005", "2025-09-10", "SKU-C", "Sản phẩm C", 1, 30000, "Đã giao"],
        ["GH1-0006", "2025-09-12", "SKU-B", "Sản phẩm B", 2, 300000, "Đang giao"],
        ["GH1-0007", "2025-09-15", "SKU-B", "Sản phẩm B", 1, 150000, "Đã giao"],
    ]
    kept = [r for r in as_dicts(cols, rows) if r["Trạng thái"] == "Đã giao"]
    agg = aggregate(kept, lambda r: r["Mã SKU"], ["Doanh thu"])
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "Đã giao"},
            "text": "Chỉ giữ dòng có cột Trạng thái = 'Đã giao' (bỏ 'Đã hủy', 'Đang giao').",
        },
    ]
    exe = {
        "steps": [
            device("shops", len(rows)),
            step("union", len(rows), len(rows), "concat (1 part on the sample)"),
            step(
                "clean",
                len(rows),
                len(agg),
                f"keep 'Đã giao' ({len(kept)}), sum Doanh thu per Mã SKU",
            ),
        ],
        "aggregate_values": {k: v["Doanh thu"] for k, v in agg.items()},
    }
    return [rows], answers, exe


def tc05(c):
    b_cols, l_cols = c["samples"][0]["columns"], c["samples"][1]["columns"]
    bank = [
        ["2025-10-21", "FT0001", "Thu tiền khách hàng A", 0, 5000000, 15000000, "Chuyển khoản"],
        ["2025-10-21", "FT0002", "Trả nhà cung cấp B", 2000000, 0, 13000000, "Chuyển khoản"],
        ["2025-10-21", "FT0003", "Phí chuyển khoản", 11000, 0, 12989000, "Phí dịch vụ"],
        ["2025-10-21", "FT0004", "Thu tiền khách hàng C", 0, 3000000, 15989000, "Chuyển khoản"],
        ["2025-10-21", "FT0005", "Phí quản lý tài khoản", 22000, 0, 15967000, "Phí dịch vụ"],
        ["2025-10-21", "FT0006", "Thu tiền khách hàng D", 0, 1500000, 17467000, "Chuyển khoản"],
    ]
    ledger = [
        ["2025-10-21", "BC01", "FT0001", "Thu tiền khách hàng A", 5000000, "Đã ghi sổ"],
        ["2025-10-21", "UNC01", "FT0002", "Trả nhà cung cấp B", 2000000, "Đã ghi sổ"],
        ["2025-10-21", "BC02", "FT0004", "Thu tiền khách hàng C", 2900000, "Đã ghi sổ"],
        ["2025-10-21", "BC03", "FT0006", "Thu tiền khách hàng D", 1500000, "Chưa ghi sổ"],
        ["2025-10-21", "BC04", "FT0007", "Thu tiền khách hàng E", 800000, "Đã ghi sổ"],
    ]
    B, L = as_dicts(b_cols, bank), as_dicts(l_cols, ledger)
    b1 = [r for r in B if r["Loại giao dịch"] != "Phí dịch vụ"]
    l1 = [r for r in L if r["Trạng thái ghi sổ"] == "Đã ghi sổ"]

    def amt(r):
        return r["Phát sinh có"] or r["Phát sinh nợ"]

    rec = reconcile(
        {r["Số tham chiếu"]: amt(r) for r in b1},
        {r["Số tham chiếu"]: r["Số tiền"] for r in l1},
        lambda a, b: a == b,
    )
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "phí"},
            "text": "Dòng phí dịch vụ là dòng có cột Loại giao dịch = 'Phí dịch vụ'.",
        },
        {
            "match": {"reason": "rule_needs_values", "about": "ghi sổ"},
            "text": "Chứng từ đã ghi sổ là dòng có cột Trạng thái ghi sổ = 'Đã ghi sổ'.",
        },
        {
            "match": {"reason": "business_check_failed", "about": "số tiền"},
            "text": "Số tiền bên sao kê = Phát sinh có nếu khác 0, ngược lại = Phát sinh nợ; so với cột Số tiền bên sổ phụ; khác nhau bất kỳ là lệch.",
        },
    ]
    exe = {
        "steps": [
            device("bank", len(bank)),
            step("union", len(bank), len(bank), "concat (1 part on the sample)"),
            step("clean_bank", len(bank), len(b1), "drop 'Phí dịch vụ' (-2)"),
            device("acct", len(ledger)),
            step("clean_acct", len(ledger), len(l1), "keep 'Đã ghi sổ' (-1)"),
        ],
        "reconcile": {
            "slot": "match",
            "keys": [["Số tham chiếu"], ["Số tham chiếu"]],
            "compare": ["Phát sinh có|Phát sinh nợ", "Số tiền"],
            "tolerance": 0,
            **rec,
        },
    }
    return [bank, ledger], answers, exe


def tc06(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["Người dùng A", "user.a@example.test", "Gói Cơ bản", "2025-06-01", 120, "Hoạt động"],
        ["Người dùng B", "user.b@example.test", "Gói Cơ bản", "2025-08-30", 30, "Hoạt động"],
        ["Người dùng C", "user.c@example.test", "Gói Nâng cao", "2025-07-01", 91, "Hoạt động"],
        ["Người dùng D", "user.d@example.test", "Gói Cơ bản", "2025-07-02", 90, "Hoạt động"],
        ["Người dùng E", "user.e@example.test", "Gói Nâng cao", "2025-03-15", 200, "Hoạt động"],
        ["Người dùng F", "user.f@example.test", "Gói Cơ bản", "2025-09-24", 5, "Hoạt động"],
    ]
    kept = [r for r in as_dicts(cols, rows) if r["Số ngày chưa đăng nhập"] > 90]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "90"},
            "text": "Giữ dòng có cột Số ngày chưa đăng nhập lớn hơn 90 (đúng 90 thì bỏ).",
        },
    ]
    exe = {
        "steps": [
            device("tenants", len(rows)),
            step("union", len(rows), len(rows), "concat (1 part on the sample)"),
            step(
                "clean", len(rows), len(kept), "keep Số ngày chưa đăng nhập > 90 (90 is excluded)"
            ),
        ]
    }
    return [rows], answers, exe


def tc07(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["TK-0001", "2025-09-02", "CN01", "8471.30", 1200000, "Đỏ", "Đã thông quan"],
        ["TK-0002", "2025-09-04", "CN01", "8517.62", 850000, "Xanh", "Đã thông quan"],
        ["TK-0003", "2025-09-09", "CN01", "3926.90", 4500000, "Vàng", "Đang kiểm tra"],
        ["TK-0004", "2025-09-15", "CN01", "8471.50", 2300000, "Đỏ", "Đang kiểm tra"],
        ["TK-0005", "2025-09-20", "CN01", "4819.10", 760000, "Xanh", "Đã thông quan"],
        ["TK-0006", "2025-09-28", "CN01", "9403.20", 3100000, "Xanh", "Đã thông quan"],
    ]
    kept = [r for r in as_dicts(cols, rows) if r["Luồng"] == "Đỏ"]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "luồng đỏ"},
            "text": "Tờ khai luồng đỏ là dòng có cột Luồng = 'Đỏ'.",
        },
    ]
    exe = {
        "steps": [
            device("portal", len(rows)),
            step("union", len(rows), len(rows), "concat (1 part on the sample)"),
            step("clean", len(rows), len(kept), "keep Luồng = 'Đỏ'"),
        ]
    }
    return [rows], answers, exe


def tc08(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["01/2025", "CH01", "Cửa hàng Một", 52000000, 410],
        ["01/2025", "CH02", "Cửa hàng Hai", 31000000, 260],
        ["01/2025", "CH02", "Cửa hàng Hai", 4000000, 35],
        ["01/2025", "CH03", "Cửa hàng Ba", 47500000, 390],
        ["01/2025", "CH04", "Cửa hàng Bốn", 28000000, 220],
        ["01/2025", "CH05", "Cửa hàng Năm", 61000000, 505],
    ]
    agg = aggregate(as_dicts(cols, rows), lambda r: r["Mã cửa hàng"], ["Doanh thu"])
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "doanh thu"},
            "text": "Cộng cột Doanh thu theo Mã cửa hàng; mỗi cửa hàng một dòng.",
        },
    ]
    exe = {
        "steps": [
            device("months", len(rows)),
            step("union", len(rows), len(rows), "concat (1 part on the sample)"),
            step("sum", len(rows), len(agg), "sum Doanh thu per Mã cửa hàng (CH02 twice → 1)"),
        ],
        "aggregate_values": {k: v["Doanh thu"] for k, v in agg.items()},
    }
    return [rows], answers, exe


def tc09(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["CH01", "Cửa hàng Một", "Miền Bắc", 52000000, 50000000, 1.04],
        ["CH02", "Cửa hàng Hai", "Miền Bắc", 31000000, 40000000, 0.775],
        ["CH03", "Cửa hàng Ba", "Miền Trung", 47500000, 45000000, 1.0556],
        ["CH04", "Cửa hàng Bốn", "Miền Nam", 28000000, 35000000, 0.8],
        ["CH05", "Cửa hàng Năm", "Miền Nam", 60000000, 60000000, 1.0],
        ["CH06", "Cửa hàng Sáu", "Miền Trung", 39000000, 30000000, 1.3],
    ]
    kept = [r for r in as_dicts(cols, rows) if r["Doanh thu"] < r["Chỉ tiêu"]]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "chỉ tiêu"},
            "text": "Giữ dòng có Doanh thu nhỏ hơn Chỉ tiêu (bằng thì bỏ).",
        },
    ]
    exe = {
        "steps": [
            device("bi", len(rows)),
            step(
                "clean", len(rows), len(kept), "keep Doanh thu < Chỉ tiêu (CH05 equal is excluded)"
            ),
        ]
    }
    return [rows], answers, exe


def tc10(c):
    cols = c["samples"][0]["columns"]
    rows = [
        ["Hà Nội", "KH001", "Khách hàng Một", 5000000, 2000000, 7000000, "2025-11-15"],
        ["Hà Nội", "KH002", "Khách hàng Hai", 3000000, -3000000, 0, "2025-11-20"],
        ["Đà Nẵng", "KH003", "Khách hàng Ba", 0, 4500000, 4500000, "2025-11-30"],
        ["Đà Nẵng", "KH004", "Khách hàng Bốn", 1200000, -200000, 1000000, "2025-12-05"],
        ["HCM", "KH005", "Khách hàng Năm", 0, 0, 0, "2025-12-10"],
        ["HCM", "KH006", "Khách hàng Sáu", 8000000, -1000000, 7000000, "2025-12-15"],
        ["HCM", "KH007", "Khách hàng Bảy", 2500000, 500000, 3000000, "2025-12-20"],
    ]
    kept = [r for r in as_dicts(cols, rows) if r["Số dư cuối kỳ"] != 0]
    answers = [
        {
            "match": {"reason": "rule_needs_values", "about": "số dư"},
            "text": "Số dư ở đây là cột Số dư cuối kỳ: bỏ dòng có Số dư cuối kỳ = 0.",
        },
    ]
    exe = {
        "steps": [
            device("dl", len(rows)),
            step("clean", len(rows), len(kept), "drop Số dư cuối kỳ = 0 (-2)"),
        ]
    }
    return [rows], answers, exe


def tc11(c):
    oc, ic, xc = (s["columns"] for s in c["samples"])
    opening = [
        ["SP01", "Bút bi", 100],
        ["SP02", "Giấy A4", 50],
        ["SP03", "Kẹp giấy", 20],
        ["SP04", "Bìa hồ sơ", 0],
        ["SP05", "Băng dính", 10],
    ]
    inbound = [["SP01", 30], ["SP02", 0], ["SP03", 10], ["SP05", 5], ["SP06", 40]]
    outbound = [["SP01", 50], ["SP02", 20], ["SP03", 5], ["SP04", 0], ["SP05", 15]]
    opn = {r["Mã hàng"]: r["Tồn đầu kỳ"] for r in as_dicts(oc, opening)}
    N = {r["Mã hàng"]: r["Nhập"] for r in as_dicts(ic, inbound)}
    X = {r["Mã hàng"]: r["Xuất"] for r in as_dicts(xc, outbound)}
    keys = list(dict.fromkeys([*opn, *N, *X]))
    closing = {k: opn.get(k, 0) + N.get(k, 0) - X.get(k, 0) for k in keys}
    answers = [
        {
            "match": {"reason": "business_check_failed", "about": "ghép"},
            "text": "Ghép (join) 3 bảng theo Mã hàng, giữ mọi mã có ở bất kỳ bảng nào (outer join); thiếu số ở bảng nào thì coi là 0.",
        },
        {
            "match": {"reason": "rule_needs_values", "about": "Tồn cuối kỳ"},
            "text": "Tồn cuối kỳ = Tồn đầu kỳ + Nhập - Xuất, ô trống tính là 0.",
        },
    ]
    exe = {
        "steps": [
            device("opening", len(opening), "one download, no map"),
            device("inbound", len(inbound), "one download, no map"),
            device("outbound", len(outbound), "one download, no map"),
            step(
                "join",
                len(opening),
                len(keys),
                "outer join on Mã hàng (SP06 only in Nhập kho → +1)",
            ),
            step("derive", len(keys), len(keys), "add column Tồn cuối kỳ (row count unchanged)"),
        ],
        "derived_values": {"Tồn cuối kỳ": closing},
    }
    return [opening, inbound, outbound], answers, exe
