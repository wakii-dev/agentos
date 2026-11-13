"""Build the ``v3_lesson`` scripts of the ``teach_recorded`` lane variants (spec teach-compose-v2,
R-24, D-27; handoff ``teach-compose-v2-rf1`` request R-RF1-1).

    python scripts/e2e/mock_sites/build_v3_lessons.py          # (re)write the lesson files
    python scripts/e2e/mock_sites/build_v3_lessons.py --check  # exit 1 if stale or invalid

Written by an independent author (rules §7.3): every expected table is computed HERE, with plain
stdlib Python and no repo code, from the two sample files the lane uploads for a variant
(``teach_recorded_v2.sample_files``: the first portal account's file + the report download) and
the business rules of the variant's ``rules.md``. The format is the golden ``cases_v3`` dialect
(``services/tests/fixtures/teach_compose_golden/README.md``). ``--check`` rebuilds in memory,
validates the dialect and cross-checks every reconcile row against the fixture's own
``expected/reconcile_result.csv`` (built by a different author with pandas).
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CONFIG = HERE / "sites_config.json"
FIX = REPO / "services/tests/fixtures/teach_recorded"
OUT = {"einvoice": HERE / "v3_lesson_einvoice.json", "warehouse": HERE / "v3_lesson_warehouse.json"}
KINDS = {"source", "clean", "merge_concat", "join", "aggregate", "reconcile", "output",
         "notification"}
WHENS = {"rows_extra", "rows_missing", "values_wrong", "columns_wrong", "kind_wrong", "pending"}
COMPARES = {"ordered", "unordered", "key_outcome"}
LABEL = {"match": "khớp", "mismatch": "lệch", "missing_right": "thiếu bên phải",
         "missing_left": "thiếu bên trái"}
TEACHER = "(người dạy)"
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


# ── readers (stdlib only) ────────────────────────────────────────────────────


def read_xlsx(path: Path) -> list[dict]:
    """Rows of the first sheet as dicts, the header being the first row with ≥ 3 cells."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    grid: list[list] = []
    for row in sheet.iter(f"{{{_NS['m']}}}row"):
        cells: dict[int, object] = {}
        for c in row.findall("m:c", _NS):
            col = 0
            for ch in re.match(r"[A-Z]+", c.get("r")).group(0):
                col = col * 26 + ord(ch) - 64
            v = c.find("m:v", _NS)
            t = c.get("t")
            if t == "inlineStr":
                cells[col - 1] = "".join(x.text or "" for x in c.iter(f"{{{_NS['m']}}}t"))
            elif v is not None:
                cells[col - 1] = shared[int(v.text)] if t == "s" else v.text if t == "str" \
                    else num(float(v.text))
        grid.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
    start = next(i for i, r in enumerate(grid) if sum(x is not None for x in r) >= 3)
    header = grid[start]
    return [dict(zip(header, r + [None] * (len(header) - len(r)))) for r in grid[start + 1:]
            if any(x is not None for x in r)]


def read_csv(path: Path) -> list[dict]:
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
    sep = "\t" if text.split("\n", 1)[0].count("\t") else ","
    return [dict(r) for r in csv.DictReader(io.StringIO(text), delimiter=sep)]


# ── tiny helpers ──────────────────────────────────────────────────────────────


def num(x) -> int | float | None:
    """A whole number when the cell holds one (``"0000003 "`` → 3), else None."""
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return int(x) if float(x).is_integer() else x
    s = "" if x is None else str(x).strip()
    return int(s) if re.fullmatch(r"-?\d+", s) else None


def cell(x):
    """A cell as the expected table states it: numbers by value, text stripped, empty ⇒ None."""
    n = num(x)
    if n is not None:
        return n
    s = "" if x is None else str(x).strip()
    return s or None


def strip_upper(x) -> str:
    return str(x if x is not None else "").strip().upper()


def strip_zeros(x) -> str:
    return str(x if x is not None else "").strip().lstrip("0")


def fold(text: str) -> str:
    raw = unicodedata.normalize("NFD", str(text)).replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in raw if unicodedata.category(ch) != "Mn").lower()


def table(rows: list[dict], columns: list[str], compare: str) -> dict:
    return {"columns": columns, "rows": [[cell(r.get(c)) for c in columns] for r in rows],
            "compare": compare}


def group_sum(rows: list[dict], keys: list[str], field: str, as_: str) -> list[dict]:
    out: dict[tuple, dict] = {}
    for r in rows:
        k = tuple(r[c] for c in keys)
        g = out.setdefault(k, {**{c: r[c] for c in keys}, as_: 0})
        g[as_] += num(r[field])
    return [out[k] for k in sorted(out, key=sort_key)]


def sort_key(k: tuple) -> tuple:
    return tuple((0, num(v), "") if num(v) is not None else (1, 0, str(v)) for v in k)


def reconcile(left: list[dict], right: list[dict], lkeys: list[str], rkeys: list[str],
              lval: str, rval: str, tol: float, labels: list[str]) -> list[dict]:
    """Outer 1-1 match; the key sits under ``labels[:len(lkeys)]`` filled from either side,
    then the left amount, the right amount and ``Kết quả``."""
    lmap = {tuple(r[c] for c in lkeys): r for r in left}
    rmap = {tuple(r[c] for c in rkeys): r for r in right}
    out = []
    for k in sorted(set(lmap) | set(rmap), key=sort_key):
        lv = num(lmap[k][lval]) if k in lmap else None
        rv = num(rmap[k][rval]) if k in rmap else None
        status = ("missing_right" if k not in rmap else
                  "missing_left" if k not in lmap else
                  "mismatch" if abs(lv - rv) > tol else "match")
        out.append({**dict(zip(labels, k)), labels[-3]: lv, labels[-2]: rv,
                    labels[-1]: LABEL[status], "_status": status})
    return out


def key_outcome(rows: list[dict], keys: list[str]) -> dict:
    return {"columns": ["Khoá", "Kết quả"], "compare": "key_outcome",
            "rows": [["|".join(str(cell(r[k])) for k in keys), r["Kết quả"]] for r in rows]}


def notification(channel: str) -> dict:
    return {"columns": ["Kênh", "Người nhận"], "rows": [[channel, TEACHER]],
            "compare": "unordered"}


def sample_paths(variant: dict) -> tuple[Path, Path]:
    """The two files the lane uploads (``teach_recorded_v2.sample_files``)."""
    return (REPO / variant["portal"]["accounts"][0]["file"],
            REPO / variant["report"]["account"]["file"])


def skill(ref: str, kind, keywords: list[str], expected: dict, fallback: str,
          **corrections: str) -> dict:
    return {"ref": ref, "slot": ref, "match": {"kind": kind, "keywords": keywords},
            "expected_output": expected,
            "corrections": [{"when": w, "text": t} for w, t in corrections.items()],
            "fallback": fallback}


# ── variant 1: e-invoice (branch A sample) × BI sales detail ─────────────────


def einvoice(variant: dict) -> dict:
    portal, report = sample_paths(variant)
    inv, bi = read_xlsx(portal), read_csv(report)
    # E2 drop cancelled · E3 normalise keys · E4 first of a duplicate · E5 Ký hiệu HĐ
    kept, seen = [], set()
    for r in inv:
        if "hủy" in str(r["Trạng thái hóa đơn"] or "").casefold():
            continue
        r = {**r, "Ký hiệu hóa đơn": strip_upper(r["Ký hiệu hóa đơn"]),
             "Số hóa đơn": strip_zeros(r["Số hóa đơn"])}
        k = (str(r["Ký hiệu mẫu số"]).strip(), r["Ký hiệu hóa đơn"], r["Số hóa đơn"])
        if k in seen:
            continue
        seen.add(k)
        kept.append({**r, "Ký hiệu HĐ": str(r["Ký hiệu mẫu số"]).strip() + r["Ký hiệu hóa đơn"]})
    # B1 keep retail · B2 normalise keys · B3 one row per invoice, Thành Tiền summed
    retail = [{**r, "Ký hiệu HĐ": strip_upper(r["Ký hiệu HĐ"]),
               "Số Hóa Đơn Đỏ": strip_zeros(r["Số Hóa Đơn Đỏ"])}
              for r in bi if r["Loại Đơn Hàng"] == "Bán lẻ"]
    summed = group_sum(retail, ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ"], "Thành Tiền", "Thành Tiền")
    keys = ["Ký hiệu HĐ", "Số hóa đơn"]
    labels = keys + ["Tổng tiền thanh toán", "Thành Tiền", "Kết quả"]
    rec = reconcile(kept, summed, keys, ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ"],
                    "Tổng tiền thanh toán", "Thành Tiền", 1000, labels)
    report_table = table(rec, labels, "unordered")
    say_keys = ("Đối soát theo hai cột khoá: Ký hiệu HĐ và Số hóa đơn bên hoá đơn, Ký hiệu HĐ "
                "và Số Hóa Đơn Đỏ bên BI. So Tổng tiền thanh toán (hoá đơn) với Thành Tiền (BI): "
                "chênh lệch tuyệt đối quá 1.000 đồng là lệch, từ 1.000 đồng trở xuống là khớp. "
                "Có hoá đơn mà BI không có là thiếu bên phải, BI có mà hoá đơn không có là thiếu "
                "bên trái.")
    say_report = ("Xuất file kết quả đối soát gồm đúng các cột: Ký hiệu HĐ, Số hóa đơn, Tổng tiền "
                  "thanh toán (bên hoá đơn), Thành Tiền (bên BI), Kết quả (khớp / lệch / thiếu bên "
                  "phải / thiếu bên trái). Mỗi hoá đơn một dòng, kể cả dòng chỉ có ở một bên.")
    say_notify = "Gửi tóm tắt kết quả đối soát cho em qua FPT Chat sau khi xuất file."
    say_inv = ("Làm sạch file hoá đơn: bỏ các dòng có cột Trạng thái hóa đơn chứa chữ hủy (không "
               "phân biệt hoa thường); cột Ký hiệu hóa đơn bỏ khoảng trắng và viết hoa; cột Số hóa "
               "đơn bỏ khoảng trắng và bỏ các số 0 ở đầu; hoá đơn trùng (cùng Ký hiệu mẫu số, Ký "
               "hiệu hóa đơn, Số hóa đơn) chỉ giữ dòng đầu; rồi thêm cột Ký hiệu HĐ = Ký hiệu mẫu "
               "số ghép liền Ký hiệu hóa đơn (vd 1C26TAA) để khớp cách BI ghi.")
    say_bi = ("Làm sạch báo cáo BI: chỉ giữ các dòng có Loại Đơn Hàng là Bán lẻ; cột Ký hiệu HĐ bỏ "
              "khoảng trắng và viết hoa; cột Số Hóa Đơn Đỏ bỏ khoảng trắng và bỏ các số 0 ở đầu; "
              "rồi một hoá đơn bị tách nhiều dòng thì cộng Thành Tiền theo Ký hiệu HĐ và Số Hóa Đơn "
              "Đỏ, mỗi hoá đơn còn một dòng, cột tổng vẫn tên Thành Tiền.")
    skills = [
        skill("S1", "source", ["hoá đơn", "hóa đơn", "cổng", "chi nhánh"],
              table(inv, ["Ký hiệu hóa đơn", "Số hóa đơn", "Tổng tiền thanh toán",
                          "Trạng thái hóa đơn"], "ordered"),
              "Đây là file hoá đơn em tải từ cổng hoá đơn điện tử của từng chi nhánh, đọc "
              "nguyên các dòng hoá đơn, tiêu đề cột nằm ở dòng 6.",
              pending=variant_answer(variant, "danh sach")),
        skill("S2", "source", ["BI", "báo cáo", "bán hàng"],
              table(bi, ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ", "Loại Đơn Hàng", "Thành Tiền"],
                    "ordered"),
              "Đây là báo cáo bán hàng chi tiết em tải từ hệ thống BI, đọc nguyên các dòng."),
        skill("S3", "merge_concat", ["gộp", "chi nhánh", "hoá đơn", "hóa đơn"],
              table(inv, ["Ký hiệu hóa đơn", "Số hóa đơn", "Tổng tiền thanh toán"], "ordered"),
              "Gộp file hoá đơn của cả 3 chi nhánh thành một bảng, nối các dòng lại, không bỏ "
              "dòng nào."),
        skill("S4", "clean", ["huỷ", "hủy", "làm sạch", "chuẩn hoá", "trùng", "hoá đơn"],
              table(kept, ["Ký hiệu HĐ", "Ký hiệu hóa đơn", "Số hóa đơn",
                           "Tổng tiền thanh toán"], "ordered"),
              say_inv, rows_extra=say_inv,
              columns_wrong="Thêm cột Ký hiệu HĐ = Ký hiệu mẫu số ghép liền Ký hiệu hóa đơn, "
                            "giữ các cột Ký hiệu hóa đơn, Số hóa đơn, Tổng tiền thanh toán.",
              pending=variant_answer(variant, "huy")),
        skill("S5", ["clean", "aggregate"], ["bán lẻ", "BI", "cộng", "làm sạch", "báo cáo"],
              table(summed, ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ", "Thành Tiền"], "unordered"),
              say_bi, rows_extra=say_bi,
              pending=variant_answer(variant, "ban le")),
        skill("S6", "reconcile", ["đối soát", "đối chiếu", "khớp", "lệch"],
              key_outcome(rec, keys), say_keys, values_wrong=say_keys,
              pending=say_keys),
        skill("S7", "output", ["xuất", "kết quả", "file"], report_table, say_report,
              columns_wrong=say_report),
        skill("S8", "notification", ["gửi", "tóm tắt", "FPT Chat", "nhắn"],
              notification("FPT Chat"), say_notify, pending=say_notify),
    ]
    return lesson(
        variant, skills, keys, report_table, "ket-qua-doi-soat.csv",
        wiring="{S1} rồi {S3}; {S3} rồi {S4}; {S2} rồi {S5}; khi có {S4} và {S5} thì {S6} "
               "đối soát; {S6} rồi {S7}; {S7} rồi {S8}",
        edges=[["S1", "S3"], ["S3", "S4"], ["S2", "S5"], ["S4", "S6"], ["S5", "S6"],
               ["S6", "S7"], {"any_of": [["S7", "S8"], ["S6", "S8"]]}],
        add={"S1": "Thêm bước đọc file hoá đơn em tải từ cổng hoá đơn điện tử của từng chi nhánh.",
             "S2": "Thêm bước đọc báo cáo bán hàng em tải từ hệ thống BI.",
             "S3": "Thêm bước gộp file hoá đơn của 3 chi nhánh thành một bảng.",
             "S4": "Thêm bước: " + say_inv, "S5": "Thêm bước: " + say_bi,
             "S6": "Thêm bước đối soát hoá đơn với BI. " + say_keys,
             "S7": "Thêm bước: " + say_report, "S8": "Thêm bước: " + say_notify},
        exam_fallback="Kết quả chưa đúng. " + say_keys + " " + say_report)


# ── variant 2: warehouse stock (north sample) × stock ledger ─────────────────


def warehouse(variant: dict) -> dict:
    portal, report = sample_paths(variant)
    stock, ledger = read_xlsx(portal), read_csv(report)
    keys = ["Mã kho", "Mã hàng"]
    # W2 drop stopped items · W3 normalise item code · W4 sum per warehouse + item
    active = [{**r, "Mã kho": strip_upper(r["Mã kho"]), "Mã hàng": strip_upper(r["Mã hàng"])}
              for r in stock if "ngừng" not in str(r["Trạng thái"] or "").casefold()]
    summed = group_sum(active, keys, "Số lượng tồn", "Số lượng")
    # L1 rename to match + the same item-code normalisation
    led = [{**r, "Mã kho": strip_upper(r["Mã kho"]), "Mã hàng": strip_upper(r["Mã hàng"]),
            "Số lượng": num(r["Tồn sổ sách"])} for r in ledger]
    labels = keys + ["Tồn thực tế", "Tồn sổ sách", "Kết quả"]
    rec = reconcile(summed, led, keys, keys, "Số lượng", "Số lượng", 0, labels)
    report_table = table(rec, labels, "unordered")
    say_stock = ("Làm sạch file tồn kho: bỏ các mặt hàng có cột Trạng thái là Ngừng kinh doanh; "
                 "cột Mã hàng bỏ khoảng trắng và viết hoa; rồi một mặt hàng nằm ở nhiều vị trí "
                 "thì cộng Số lượng tồn theo Mã kho và Mã hàng, đặt tên cột tổng là Số lượng; mỗi "
                 "kho + mã hàng còn một dòng.")
    say_ledger = ("Sổ kho: đổi tên cột Tồn sổ sách thành Số lượng cho khớp bên tồn kho, và cột "
                  "Mã hàng bỏ khoảng trắng, viết hoa như bên tồn kho. Không bỏ dòng nào.")
    say_keys = ("Đối chiếu theo hai cột Mã kho và Mã hàng ở cả hai bên; so cột Số lượng bên tồn "
                "kho với cột Số lượng bên sổ kho: lệch bất kỳ số lượng nào là lệch. Có ở tồn kho "
                "mà sổ không có là thiếu bên phải, sổ có mà tồn kho không có là thiếu bên trái.")
    say_report = ("Xuất file chênh lệch gồm đúng các cột: Mã kho, Mã hàng, Tồn thực tế (Số lượng "
                  "bên tồn kho), Tồn sổ sách (Số lượng bên sổ kho), Kết quả (khớp / lệch / thiếu "
                  "bên phải / thiếu bên trái). Mỗi mã hàng một dòng, kể cả dòng chỉ có ở một bên.")
    say_notify = "Nhắn kết quả cho tôi qua FPT Chat sau khi xuất file."
    skills = [
        skill("S1", "source", ["tồn kho", "kho", "phần mềm kho"],
              table(stock, ["Mã kho", "Mã hàng", "Số lượng tồn", "Trạng thái"], "ordered"),
              "Đây là file tồn kho tôi xuất từ phần mềm kho của từng kho, đọc nguyên các dòng.",
              pending=variant_answer(variant, "danh sach")),
        skill("S2", "source", ["sổ kho", "sổ", "kế toán"],
              table(ledger, ["Mã kho", "Mã hàng", "Tồn sổ sách"], "ordered"),
              "Đây là sổ kho tôi tải từ hệ thống kế toán nội bộ, đọc nguyên các dòng."),
        skill("S3", "merge_concat", ["gộp", "kho", "tồn kho"],
              table(stock, ["Mã kho", "Mã hàng", "Số lượng tồn"], "ordered"),
              "Gộp file tồn kho của cả 3 kho thành một bảng, nối các dòng lại, không bỏ dòng nào."),
        skill("S4", ["clean", "aggregate"], ["ngừng kinh doanh", "cộng", "làm sạch", "tồn kho"],
              table(summed, keys + ["Số lượng"], "unordered"),
              say_stock, rows_extra=say_stock, rows_missing=say_stock,
              pending=variant_answer(variant, "ngung kinh doanh")),
        skill("S5", "clean", ["đổi tên", "sổ kho", "sổ", "làm sạch"],
              table(led, keys + ["Số lượng"], "ordered"),
              say_ledger, columns_wrong=say_ledger, pending=say_ledger),
        skill("S6", "reconcile", ["đối chiếu", "đối soát", "khớp", "lệch", "chênh lệch"],
              key_outcome(rec, keys), say_keys, values_wrong=say_keys, pending=say_keys),
        skill("S7", "output", ["xuất", "chênh lệch", "file", "kết quả"], report_table,
              say_report, columns_wrong=say_report),
        skill("S8", "notification", ["nhắn", "gửi", "kết quả", "FPT Chat"],
              notification("FPT Chat"), say_notify, pending=say_notify),
    ]
    return lesson(
        variant, skills, keys, report_table, "chenh-lech-ton-kho.csv",
        wiring="{S1} rồi {S3}; {S3} rồi {S4}; {S2} rồi {S5}; khi có {S4} và {S5} thì {S6} "
               "đối chiếu; {S6} rồi {S7}; {S7} rồi {S8}",
        edges=[["S1", "S3"], ["S3", "S4"], ["S2", "S5"], ["S4", "S6"], ["S5", "S6"],
               ["S6", "S7"], {"any_of": [["S7", "S8"], ["S6", "S8"]]}],
        add={"S1": "Thêm bước đọc file tồn kho tôi xuất từ phần mềm kho của từng kho.",
             "S2": "Thêm bước đọc sổ kho tải từ hệ thống kế toán nội bộ.",
             "S3": "Thêm bước gộp file tồn kho của 3 kho thành một bảng.",
             "S4": "Thêm bước: " + say_stock, "S5": "Thêm bước: " + say_ledger,
             "S6": "Thêm bước đối chiếu tồn thực tế với sổ kho. " + say_keys,
             "S7": "Thêm bước: " + say_report, "S8": "Thêm bước: " + say_notify},
        exam_fallback="Kết quả chưa đúng. " + say_keys + " " + say_report)


# ── assembly ──────────────────────────────────────────────────────────────────


def variant_answer(variant: dict, about: str) -> str:
    """The variant's own scripted v2 answer on ``about`` (one wording per business fact)."""
    hit = [a["text"] for a in variant.get("v2_answers") or []
           if a.get("match", {}).get("about") == about]
    if len(hit) != 1:
        raise SystemExit(f"{variant['name']}: expected one v2 answer about {about!r}")
    return hit[0]


def lesson(variant: dict, skills: list[dict], keys: list[str], report_table: dict, file: str,
           *, wiring: str, edges: list, add: dict[str, str], exam_fallback: str) -> dict:
    kind_of = {s["ref"]: s["match"]["kind"] for s in skills}
    return {
        "_comment": ("Lesson script (cases_v3 dialect) of the teach_recorded lane variant "
                     f"{variant['name']!r}; GENERATED by scripts/e2e/mock_sites/"
                     "build_v3_lessons.py from the two sample files the lane uploads — "
                     "do not edit by hand. Synthetic data."),
        "expected_result": {"file": file, "columns": report_table["columns"],
                            "rows": report_table["rows"], "keys": keys},
        "skills": skills,
        "add_missing": [{"ref": r, "kind": k if isinstance(k, str) else k[0], "text": add[r]}
                        for r, k in kind_of.items()],
        "wiring": wiring,
        "wiring_edges": edges,
        "exam_fallback": exam_fallback,
        "answers": list(variant.get("v2_answers") or []),
        "budget": {"k": len(skills)},
    }


BUILDERS = {"einvoice": einvoice, "warehouse": warehouse}


def build(config: dict) -> dict[str, dict]:
    return {name: fn({**config[name], "name": name}) for name, fn in BUILDERS.items()}


def dumps(case: dict) -> str:
    return json.dumps(case, ensure_ascii=False, indent=1) + "\n"


# ── --check: dialect + independent cross-check ───────────────────────────────


def validate(name: str, case: dict) -> list[str]:
    """The cases_v3 dialect (golden README §v3) — one message per violation."""
    errs: list[str] = []
    skills = case.get("skills") or []
    refs = [s.get("ref") for s in skills]
    if refs != [f"S{i + 1}" for i in range(len(skills))]:
        errs.append(f"refs must be S1…Sk in order: {refs}")
    for s in skills:
        kinds = s["match"]["kind"]
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not kinds or not set(kinds) <= KINDS:
            errs.append(f"{s['ref']}: match.kind {kinds} outside {sorted(KINDS)}")
        if not [k for k in s["match"].get("keywords") or [] if fold(k).strip()]:
            errs.append(f"{s['ref']}: no keyword")
        exp = s["expected_output"]
        if exp.get("compare") not in COMPARES:
            errs.append(f"{s['ref']}: compare {exp.get('compare')!r}")
        if not exp["rows"] or any(len(r) != len(exp["columns"]) for r in exp["rows"]):
            errs.append(f"{s['ref']}: expected_output empty or not rectangular")
        if (exp.get("compare") == "key_outcome") != (kinds == ["reconcile"]):
            errs.append(f"{s['ref']}: key_outcome is exactly the reconcile test")
        bad = [c["when"] for c in s.get("corrections") or [] if c["when"] not in WHENS]
        if bad or not all(c.get("text") for c in s.get("corrections") or []):
            errs.append(f"{s['ref']}: correction when/text invalid {bad}")
        if not s.get("fallback"):
            errs.append(f"{s['ref']}: no fallback")
    if sorted(a["ref"] for a in case.get("add_missing") or []) != sorted(refs):
        errs.append("add_missing must hold one entry per skill")
    named = set(re.findall(r"\{(S\d+)\}", case.get("wiring") or ""))
    if named != set(refs):
        errs.append(f"wiring names {sorted(named)} ≠ skills {refs}")
    for e in case.get("wiring_edges") or []:
        for a, b in (e["any_of"] if isinstance(e, dict) else [e]):
            if a not in refs or b not in refs:
                errs.append(f"wiring edge {a}->{b} names an unknown skill")
    er = case["expected_result"]
    if not set(er["keys"]) <= set(er["columns"]):
        errs.append("exam keys not among the expected columns")
    ki = [er["columns"].index(k) for k in er["keys"]]
    ids = [tuple(r[i] for i in ki) for r in er["rows"]]
    if len(set(ids)) != len(ids) or any(v is None for t in ids for v in t):
        errs.append("exam keys are not unique / complete")
    if case["budget"]["k"] != len(skills):
        errs.append("budget.k ≠ number of skills")
    return [f"{name}: {e}" for e in errs]


def cross_check(name: str, case: dict, variant: dict) -> list[str]:
    """Every exam row against the fixture's own reconcile (pandas, other author): a key whose
    left side is in the uploaded sample must carry the fixture's outcome and amounts; any
    other key is right-only here and carries the fixture's right amount."""
    fixture = read_csv(REPO / variant["expected"] / "reconcile_result.csv")
    cols = list(fixture[0])
    k1, k2, lcol, rcol = cols[0], cols[1], cols[2], cols[3]
    truth = {(r[k1], strip_zeros(r[k2])): r for r in fixture}
    er = case["expected_result"]
    c = er["columns"]
    errs = []
    left_keys = {(r[c.index(er["keys"][0])], str(r[c.index(er["keys"][1])]))
                 for r in er["rows"] if r[2] is not None}
    for row in er["rows"]:
        key = (row[0], str(row[1]))
        t = truth.get(key)
        if t is None:
            errs.append(f"{key} unknown to the fixture reconcile")
            continue
        if key in left_keys:
            want = (num(t[lcol]), num(t[rcol]), LABEL[t["_match"]])
        else:
            want = (None, num(t[rcol]), LABEL["missing_left"])
        if (row[2], row[3], row[4]) != want:
            errs.append(f"{key}: {row[2:]} ≠ fixture {want}")
    sample_left = {k for k, r in truth.items() if r["_match"] != "missing_left"
                   and k in left_keys}
    if len(left_keys) != len(sample_left):
        errs.append("a sample-side key is missing from the fixture's left side")
    recon = next(s for s in case["skills"] if s["match"]["kind"] == "reconcile")
    pairs = sorted(recon["expected_output"]["rows"])
    exam_pairs = sorted([f"{r[0]}|{r[1]}", r[4]] for r in er["rows"])
    if pairs != exam_pairs:
        errs.append("reconcile skill test ≠ the exam's key/outcome pairs")
    out = next(s for s in case["skills"] if s["match"]["kind"] == "output")
    if out["expected_output"]["rows"] != er["rows"]:
        errs.append("output skill test ≠ expected_result")
    if case.get("answers") != variant.get("v2_answers"):
        errs.append("answers drifted from sites_config v2_answers")
    if variant.get("v3_lesson") != str(OUT[name].relative_to(REPO)):
        errs.append(f"sites_config {name}.v3_lesson ≠ {OUT[name].relative_to(REPO)}")
    return [f"{name}: {e}" for e in errs]


def main(argv: list[str]) -> int:
    check = "--check" in argv
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    built = build(config)
    errs: list[str] = []
    for name, case in built.items():
        errs += validate(name, case) + cross_check(name, case, config[name])
        if check:
            if not OUT[name].is_file() or OUT[name].read_text(encoding="utf-8") != dumps(case):
                errs.append(f"{name}: {OUT[name].relative_to(REPO)} is stale — rerun the builder")
        else:
            OUT[name].write_text(dumps(case), encoding="utf-8")
    for e in errs:
        print(f"FAIL {e}")
    for name, case in built.items():
        rows = case["expected_result"]["rows"]
        print(f"{name}: k={case['budget']['k']} exam rows={len(rows)} "
              f"outcomes={dict(sorted(Counter(r[-1] for r in rows).items()))}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
