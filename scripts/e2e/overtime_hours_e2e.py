#!/usr/bin/env python3
"""E2E: tạo đội cho quy trình "Ghi nhận giờ công tăng ca" qua API đã deploy.

Quy trình (theo ``sample_data/Quy_trinh_ghi_nhan_gio_cong_tang_ca.requirements.txt``):
  • 1 workbook "Tăng ca tháng [X]_[Năm].xlsx", 3 sheet:
      Danh bạ          — tham chiếu NV (Mail ngắn gọn = khoá, Inside Thuốc = mã NV, Tình trạng)
      Tăng ca Tháng [X] — wide: cột A-C định danh, từ D mỗi cột 1 ngày;
                          DÒNG 1 = thứ (T2..CN), DÒNG 2 = ngày dương lịch → header HAI tầng
      Biểu mẫu         — ĐÍCH (không phải đầu vào)
  → lọc Đang làm · unpivot · parse "15h-19h30" → 4.5 · join theo Mail · sinh Biểu mẫu,
    ngoại lệ E1–E5 phải liệt kê cho người xác nhận, KHÔNG bỏ qua im lặng.

Ba lane live trên CÙNG một session:
  A. nguyên trạng — đúng những gì LLM intake đề xuất (cái UI đang dựng)
  B. có chỉnh     — sửa tối thiểu như một người dùng hiểu nghiệp vụ (2 sheet đầu vào, nối lại
                    nhánh tính giờ, Note lý do = hằng) → đo nền tảng đi được bao xa.
  C. cấu hình chuẩn — intake đầy đủ dùng năng lực harness: header 2 tầng, chuẩn hoá ngày,
                    clock_span_hours, join mark_unmatched, checks (tách + duyệt), cột đầu ra
                    column_map → phải khớp oracle (cũng chạy offline qua build + dry-run).
Mỗi check mã hoá MỘT yêu cầu nghiệp vụ, nên check FAIL = một gap cần cải tiến.

Chạy:
    python3 scripts/e2e/overtime_hours_e2e.py --base-url https://ci-agent.frt.vn
    python3 scripts/e2e/overtime_hours_e2e.py --offline   # chỉ oracle + dò header

Exit code != 0 nếu bất kỳ check nào fail (CI-friendly).
"""
from __future__ import annotations

import argparse
import collections
import copy
import fnmatch
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SAMPLES = REPO / "sample_data"
DATA_SHEET = "Tăng ca Tháng 9"
REF_SHEET = "Danh bạ"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _find(pattern: str, label: str) -> Path:
    """Tìm file mẫu theo pattern, so tên đã chuẩn hoá NFC (macOS lưu tên dạng NFD)."""
    want = unicodedata.normalize("NFC", pattern)
    hits = sorted(f for f in SAMPLES.iterdir()
                  if fnmatch.fnmatch(unicodedata.normalize("NFC", f.name), want))
    if not hits:
        raise SystemExit(f"thiếu {label}: không thấy '{pattern}' trong {SAMPLES}")
    return hits[0]


WORKBOOK = _find("Tăng ca tháng *.xlsx", "workbook tăng ca")
REQ_DOC = _find("Quy_trinh_ghi_nhan_gio_cong_tang_ca.requirements.txt", "tài liệu yêu cầu")

_SPAN = re.compile(r"^(\d{1,2})h(\d{2})?-(\d{1,2})h(\d{2})?$")


class Phases:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool, str]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.rows.append((name, bool(ok), detail))
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))
        return bool(ok)

    def summary(self) -> bool:
        bad = [r[0] for r in self.rows if not r[1]]
        print(f"\n── {len(self.rows) - len(bad)}/{len(self.rows)} check pass ──")
        for name in bad:
            print("  fail:", name)
        return not bad


# ── oracle: tính kết quả đúng ĐỘC LẬP với nền tảng (openpyxl thuần) ─────────────
def oracle() -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(WORKBOOK)
    ws, db = wb[DATA_SHEET], wb[REF_SHEET]
    hdr = [c.value for c in db[1]]
    ref = {r[hdr.index("Mail ngắn gọn")]: r for r in db.iter_rows(min_row=2, values_only=True)}
    dates = [c.value for c in ws[2]][3:]  # DÒNG 2 = ngày dương lịch (header tầng 2)
    cells = [(r[1], d, str(v).strip())
             for r in ws.iter_rows(min_row=3, values_only=True)
             for d, v in zip(dates, r[3:]) if v not in (None, "")]
    out = collections.Counter()
    for mail, _d, span in cells:
        row, m = ref.get(mail), _SPAN.match(span)
        if row is None:
            out["E1"] += 1
        elif row[hdr.index("Tình trạng")] != "Đang làm":
            out["E5"] += 1
        elif not m:
            out["V9"] += 1
        elif (int(m[3]) + int(m[4] or 0) / 60) - (int(m[1]) + int(m[2] or 0) / 60) <= 0:
            out["E3"] += 1
        else:
            out["valid"] += 1
    return {"cells": len(cells), "days": sum(1 for d in dates if d), **out}


def run_offline(ph: Phases) -> dict:
    sys.path.insert(0, str(REPO))
    from services.api._intake_sampling import detect_columns_from_bytes

    print("\n── OFFLINE: oracle + dò header ──")
    exp = oracle()
    print(f"     oracle = {json.dumps(exp)}")
    ph.check("oracle: tháng 9 đủ 30 ngày (V8)", exp["days"] == 30, str(exp["days"]))

    det = detect_columns_from_bytes(WORKBOOK.name, WORKBOOK.read_bytes(), DATA_SHEET)
    day_cols = (det.get("columns") or [])[3:]
    ph.check("dò header: cột ngày mang NGÀY (dòng 2), không phải thứ (dòng 1)",
             bool(day_cols) and all(re.search(r"\d{1,2}/\d{1,2}", c) for c in day_cols),
             f"cột ngày = {day_cols[:4]}…")
    return exp


def standard_intake(name: str = "File tăng ca tháng") -> dict:
    """Lane C: the process configured the way the requirement reads (no LLM involved)."""
    return {
        "goal": "Ghi nhận giờ công tăng ca", "schedule": {"mode": "manual"},
        "sources": [{"name": name, "kind": "file", "auth": "none", "role": "input",
                     "description": "Workbook tăng ca tháng", "match": "Tăng ca tháng *.xlsx",
                     "sheets": [REF_SHEET, DATA_SHEET],
                     "sheet_patterns": {DATA_SHEET: "Tăng ca Tháng *"}}],
        "transforms": [
            {"op": "unpivot", "from_ref": f"{name} · {DATA_SHEET}", "description": "B2 unpivot",
             "params": {"id_vars": ["Tên Nhân Viên", "Mail", "Nhóm"], "var_name": "Ngày",
                        "value_name": "Khung giờ", "dropna": True}},
            {"op": "normalize", "description": "Ngày → dd/MM/yyyy",
             "params": {"field": "Ngày", "ops": ["date"], "date_format": "dd/MM/yyyy"}},
            {"op": "derive", "description": "B3 số giờ",
             "params": {"field": "Số giờ đi làm", "expr": "clock_span_hours(col['Khung giờ'])"}},
            {"op": "join", "left_ref": "T3", "right_ref": f"{name} · {REF_SHEET}",
             "description": "B4 join Danh bạ",
             "params": {"left_on": ["Mail"], "right_on": ["Mail ngắn gọn"], "how": "left",
                        "mark_unmatched": True}},
        ],
        # B5/B6: ghi VÀO sheet Biểu mẫu của chính workbook (giữ đủ 3 sheet) — dòng mẫu của
        # template quy định kiểu cột (Ngày = date, Mã NV = text) cho V6 (TD-0241).
        "output": [{"name": "Biểu mẫu", "format": "xlsx", "description": "Biểu mẫu",
                    "template": {"sheet": "Biểu mẫu", "source": name}, "columns": [
            {"name": "STT", "row_number": 1}, "Mail", {"name": "Mã nhân viên", "from": "Inside Thuốc"},
            {"name": "Tên Nhân Viên", "from": "Họ và tên"}, "Ngày", "Số giờ đi làm",
            {"name": "Note lý do", "value": "Phụ cấp giờ công tăng ca"}]}],
        "checks": [
            {"id": "E1", "reason": "Mail không có trong Danh bạ",
             "conditions": [{"column": "_join_status", "op": "==", "value": "left_only"}]},
            {"id": "E3", "reason": "Khung giờ sai định dạng hoặc giờ kết thúc ≤ giờ bắt đầu",
             "conditions": [{"column": "Số giờ đi làm", "op": "==", "value": "null"}]},
            {"id": "E5", "reason": "Nhân viên đã nghỉ việc",
             "conditions": [{"column": "Tình trạng", "op": "==", "value": "Đã nghỉ việc"}]},
        ],
        "checks_approver": "Leader",
    }


_BIEU_MAU = ["STT", "Mail", "Mã nhân viên", "Tên Nhân Viên", "Ngày", "Số giờ đi làm", "Note lý do"]


def check_standard_result(ph: Phases, label: str, dry: dict, exp: dict) -> None:
    """Lane C verdict on a dry-run result (offline or live) against the oracle."""
    per = {p.get("agent_id"): p for p in (dry.get("preview") or {}).get("per_op") or []}
    bad = [(a.get("agent_id"), (a.get("error") or "")[:100])
           for a in dry.get("per_agent") or [] if a.get("status") not in ("pass", "ok", "warning")]
    ph.check(f"[{label}] dry-run: mọi agent đạt", not bad, str(bad[:2]))
    unp = next((v for k, v in per.items() if "unpivot" in str(k)), {})
    ph.check(f"[{label}] unpivot == số ô có khung giờ (V1)", unp.get("rows") == exp["cells"],
             f"{unp.get('rows')} vs {exp['cells']}")
    rep, exc = per.get("report_output") or {}, per.get("report_exceptions") or {}
    ph.check(f"[{label}] Biểu mẫu = số dòng hợp lệ, đúng 7 cột theo thứ tự",
             rep.get("rows") == exp["valid"] and rep.get("columns") == _BIEU_MAU,
             f"{rep.get('rows')} dòng vs {exp['valid']}; cột={rep.get('columns')}")
    ph.check(f"[{label}] file ngoại lệ liệt kê đủ E1+E3+E5 (không bỏ im lặng)",
             exc.get("rows") == exp["E1"] + exp["E3"] + exp["E5"],
             f"{exc.get('rows')} vs {exp['E1'] + exp['E3'] + exp['E5']}")
    row = (rep.get("sample_rows") or [{}])[0]
    ph.check(f"[{label}] STT từ 1, Mã NV là số nguyên, Ngày dd/MM/2026, Số giờ là số",
             row.get("STT") == 1 and isinstance(row.get("Mã nhân viên"), int)
             and str(row.get("Ngày", "")).endswith("/09/2026")
             and isinstance(row.get("Số giờ đi làm"), (int, float)), str(row)[:160])


def run_offline_standard(ph: Phases, exp: dict) -> None:
    import os

    os.environ.setdefault("AGENTOPS_DB_URL", "postgresql://127.0.0.1:9/offline")  # import-only, never connects
    from services.api._intake_dry_run import run_dry_run
    from services.runtime.ai.intake_builder import build_from_mapped

    print("\n── OFFLINE lane C: build + dry-run cấu hình chuẩn ──")
    intake = standard_intake()
    refs = ["sources[0]"] + [f"transforms[{i}]" for i in range(len(intake["transforms"]))]
    inv = [{"name": n, "index": i, "visible": True} for i, n in enumerate([REF_SHEET, DATA_SHEET, "Biểu mẫu"])]
    res = build_from_mapped(intake, {"mapped": [{"element_ref": r, "unknown": False} for r in refs]},
                            tenant_id="fptshop", name="Tăng ca", source_sheets={intake["sources"][0]["name"]: inv})
    if not ph.check("[C offline] dựng được đội", bool(res.get("ok")), str(res.get("issues"))[:200]):
        return
    steps = {s["id"]: s for s in res["definition"]["steps"]}
    gate = steps.get("gate_exceptions") or {}
    ph.check("[C offline] có bước duyệt ngoại lệ chặn trước báo cáo chính",
             gate.get("type") == "approval" and "gate_exceptions" in (steps.get("report_output", {}).get("depends_on") or []),
             str(gate.get("guard")))
    check_standard_result(ph, "C offline", run_dry_run(res["definition"], [(WORKBOOK.name, WORKBOOK.read_bytes())]), exp)


# ── live ─────────────────────────────────────────────────────────────────────
def _edit_like_a_human(intake: dict) -> dict:
    """Lane B: sửa tối thiểu như một người dùng hiểu nghiệp vụ, KHÔNG sửa biểu thức LLM
    (để đo chúng trên dữ liệu thật). Dò theo op/from_ref thay vì vị trí cứng khi có thể."""
    it = copy.deepcopy(intake)
    src = next(s for s in it["sources"] if s.get("role") != "output")
    name = src["name"]
    src["sheets"] = [REF_SHEET, DATA_SHEET]
    src["sheet_patterns"] = {DATA_SHEET: "Tăng ca Tháng *"}
    tr = it["transforms"]
    for i, t in enumerate(tr):
        if t.get("op") == "filter" and i == 0:
            t["from_ref"] = f"{name} · {REF_SHEET}"
        elif t.get("op") == "unpivot":
            t["from_ref"] = f"{name} · {DATA_SHEET}"
            t["params"].pop("value_vars", None)  # placeholder "<tất cả cột…>" → mặc định
        elif t.get("op") == "join":
            t["left_ref"] = f"T{i}"  # nối bước NGAY TRƯỚC (bước tính số giờ), không bỏ qua nó
        elif t.get("op") == "derive" and "Note" in json.dumps(t["params"], ensure_ascii=False):
            t["params"] = {"field": "Note lý do", "expr": "'Phụ cấp giờ công tăng ca'"}
    return it


def run_live(ph: Phases, args, exp: dict) -> None:
    import requests

    base = args.base_url.rstrip("/")
    s = requests.Session()

    def api(method, path, **kw):
        kw.setdefault("timeout", 900)
        return s.request(method, f"{base}{path}", **kw)

    def data(r):
        try:
            j = r.json()
        except ValueError:
            return {"_raw": r.text[:400]}
        return j.get("data", j) if isinstance(j, dict) else {}

    print(f"\n── LIVE: {base} ──")
    r = api("POST", "/api/auth/login", json={"username": args.user, "password": args.pw})
    tok = r.json().get("access_token") if r.ok else None
    if not ph.check("login", bool(tok), f"status={r.status_code}"):
        return
    s.headers.update({"Authorization": f"Bearer {tok}", "accept-language": "vi"})

    # 1. phân tích — thử lại tối đa 3 lần (lỗi INVALID_ANALYSIS_OUTPUT không ổn định)
    sid, attempts, g = None, 0, {}
    for attempts in range(1, 4):
        with open(REQ_DOC, "rb") as f:
            r = api("POST", "/api/v1/teams/from-requirement",
                    files={"file": (REQ_DOC.name, f, "text/plain")},
                    data={"name": f"E2E tăng ca {int(time.time())}"})
        sid = data(r).get("session_id")
        for _ in range(120):
            g = data(api("GET", f"/api/v1/teams/{sid}"))
            if g.get("analyze_status") not in ("analyzing", "pending", None):
                break
            time.sleep(3)
        if g.get("analysis"):
            break
        print(f"     lần {attempts}: {g.get('analyze_status')} {g.get('analysis_error')}")
    if not ph.check("phân tích yêu cầu", bool(g.get("analysis")), f"session={sid}"):
        return
    ph.check("phân tích thành công ngay lần đầu", attempts == 1, f"{attempts} lần")

    r = api("POST", f"/api/v1/teams/{sid}/intake", json={"locale": "vi"})
    intake = (data(r).get("intake") or {})
    srcs = [x for x in intake.get("sources") or [] if x.get("role") != "output"]
    sheets = [sh for x in srcs for sh in x.get("sheets") or []]
    ph.check("intake: sheet đầu vào có Danh bạ, không lẫn sheet đích Biểu mẫu",
             REF_SHEET in sheets and "Biểu mẫu" not in sheets, f"sheets={sheets}")
    tr = intake.get("transforms") or []
    join_i = next((i for i, t in enumerate(tr) if t.get("op") == "join"), None)
    ph.check("intake: join nhận output của bước tính số giờ (không nhánh cụt)",
             join_i is not None and tr[join_i].get("left_ref") == f"T{join_i}",
             f"join.left_ref={tr[join_i].get('left_ref') if join_i is not None else None}")
    ph.check("intake: có bước người duyệt cho ngoại lệ E1–E5",
             any(t.get("op") in ("approval", "review") for t in tr)
             or bool(intake.get("human_gates")), "")

    with open(WORKBOOK, "rb") as f:
        slot = srcs[0]["name"] if srcs else WORKBOOK.name
        api("POST", f"/api/v1/teams/{sid}/intake/sample-columns",
            files={"file": (WORKBOOK.name, f, XLSX_MIME)},
            data={"input_name": slot, "slot_id": slot})

    def confirm_and_dry_run(label: str, edited: dict | None) -> dict:
        body = {"name": f"E2E tăng ca ({label})", **({"intake": edited} if edited else {})}
        c = data(api("POST", f"/api/v1/teams/{sid}/intake/confirm", json=body))
        rd = c.get("readiness") or {}
        ph.check(f"[{label}] confirm → readiness ok", bool(c.get("built")) and rd.get("ok"),
                 "; ".join(i.get("detail", "")[:140] for i in rd.get("issues") or [])
                 + (f" unresolved={[u.get('kind') for u in c.get('unresolved') or []]}"
                    if c.get("unresolved") else ""))
        with open(WORKBOOK, "rb") as f:
            d = data(api("POST", f"/api/v1/teams/{sid}/intake/dry-run",
                         files=[("files", (WORKBOOK.name, f, XLSX_MIME))]))
        per_op = {x.get("agent_id"): x for x in (d.get("preview") or {}).get("per_op") or []}
        bad = [(a.get("agent_id"), (a.get("error") or "")[:120])
               for a in d.get("per_agent") or [] if a.get("status") not in ("pass", "ok", "warning")]
        ph.check(f"[{label}] dry-run: không agent nào lỗi", not bad, str(bad[:2]))
        return per_op

    print("\n  · lane A — nguyên trạng")
    confirm_and_dry_run("A nguyên trạng", None)

    print("\n  · lane B — có chỉnh như người dùng")
    per_op = confirm_and_dry_run("B có chỉnh", _edit_like_a_human(intake))
    unpivot = next((v for k, v in per_op.items() if "unpivot" in k), {})
    ph.check("[B] unpivot: số dòng == số ô có khung giờ (V1)",
             unpivot.get("rows") == exp["cells"], f"{unpivot.get('rows')} vs oracle {exp['cells']}")
    norm = next((v for k, v in per_op.items() if "normalize" in k), {})
    days = {str(r.get("Ngày")) for r in norm.get("sample_rows") or []}
    ph.check("[B] cột Ngày là ngày thật của tháng 9/2026 (V6/V8)",
             bool(days) and all(d.endswith("2026") or d.startswith("2026") for d in days),
             f"mẫu Ngày = {sorted(days)[:3]}")

    print("\n  · lane C — cấu hình chuẩn")
    c = data(api("POST", f"/api/v1/teams/{sid}/intake/confirm",
                 json={"name": "E2E tăng ca (C cấu hình chuẩn)", "intake": standard_intake(srcs[0]["name"] if srcs else "File tăng ca tháng")}))
    ph.check("[C live] confirm → readiness ok", bool(c.get("built")) and (c.get("readiness") or {}).get("ok"),
             "; ".join(i.get("detail", "")[:140] for i in (c.get("readiness") or {}).get("issues") or []))
    with open(WORKBOOK, "rb") as f:
        dry = data(api("POST", f"/api/v1/teams/{sid}/intake/dry-run",
                       files=[("files", (WORKBOOK.name, f, XLSX_MIME))]))
    check_standard_result(ph, "C live", dry, exp)
    print(f"\n  session_id = {sid}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="https://ci-agent.frt.vn")
    ap.add_argument("--user", default="finance.lead")
    ap.add_argument("--pass", dest="pw", default="demo")
    ap.add_argument("--offline", action="store_true", help="chỉ oracle + dò header")
    args = ap.parse_args()

    ph = Phases()
    exp = run_offline(ph)
    run_offline_standard(ph, exp)
    if not args.offline:
        run_live(ph, args, exp)
    return 0 if ph.summary() else 1


if __name__ == "__main__":
    raise SystemExit(main())
