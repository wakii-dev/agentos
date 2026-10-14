"""Round-2 re-score of the human-analyzed cases → side-by-side Excel (F0 baseline /
F1 round-1 / human verdict / F2 round-2) for verifying the generic auto-pass fix.

Round-1 over-penalised the 4 "late/omission" criteria (address/delivery/payment/
summary) and under-weighted "out-of-stock no substitute". Round-2 adds the generic
conversation-structure auto-pass gating + no_substitute=-3. This tool re-scores the
SAME cases the human annotated (from ai_vs_baseline_analyzed_full.xlsx) with the new
engine and lays round-2 columns next to round-1 + the human's Bot_Right/Insight, so
you can measure whether round-2 fixed the round-1 disagreements.

  run:   python -m services.runtime.ai.eval.qa_round2_compare \
           --analyzed docs/requirements/ecom/ai_vs_baseline_analyzed_full.xlsx \
           --out      docs/requirements/ecom/ai_vs_baseline_round2.csv --tier standard
  xlsx:  python -m services.runtime.ai.eval.qa_round2_compare --to-xlsx \
           --analyzed docs/requirements/ecom/ai_vs_baseline_analyzed_full.xlsx \
           --out      docs/requirements/ecom/ai_vs_baseline_round2.csv
Output stays in the gitignored docs/requirements/ecom/ (PII).
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
import time

logging.getLogger("services.runtime.ai.audit").setLevel(logging.CRITICAL)

from services.runtime.scoring import pharma_chat_ai_v2  # noqa: E402
from services.runtime.scoring.evaluate import score_conversation  # noqa: E402
from services.runtime.ai.eval.qa_golden_compare import _reason, score_to_grade  # noqa: E402

_STEPS = ["chao_dau", "xac_dinh_nhu_cau", "xac_nhan_dia_chi", "pt_giao_hang",
          "pt_thanh_toan", "tong_hop_don", "chao_ket", "thai_do"]
_R2_COLS = ["sender_id", "ai2_total", "ai2_grade"] + [f"ai2_{s}" for s in _STEPS] + ["reason2"]


def _read_analyzed(path: str) -> tuple[list[str], list[dict]]:
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True, read_only=True)
    ws = wb.active
    it = ws.iter_rows(values_only=True)
    hdr = [("" if c is None else str(c)).strip() for c in next(it)]
    rows = []
    for r in it:
        d = {hdr[i]: ("" if i >= len(r) or r[i] is None else r[i]) for i in range(len(hdr))}
        if str(d.get("sender_id") or "").strip():
            rows.append(d)
    return hdr, rows


def _done_ids(out_csv: str) -> set[str]:
    if not os.path.exists(out_csv):
        return set()
    with open(out_csv, encoding="utf-8", errors="replace") as f:
        return {row["sender_id"] for row in csv.DictReader(f) if row.get("sender_id")}


def run(analyzed_path: str, out_csv: str, tier: str) -> None:
    rubric = pharma_chat_ai_v2()
    _, rows = _read_analyzed(analyzed_path)
    done = _done_ids(out_csv)
    fresh = not os.path.exists(out_csv)
    out = open(out_csv, "a", newline="", encoding="utf-8")
    w = csv.writer(out)
    if fresh:
        w.writerow(_R2_COLS); out.flush()
    todo = [r for r in rows if str(r.get("sender_id")).strip() not in done
            and len(str(r.get("Nội dung chat") or "")) > 80]
    print(f"[qa-r2] analyzed={len(rows)} done={len(done)} todo={len(todo)} tier={tier} rubric={rubric.id}", flush=True)

    t0 = time.time(); n = 0; agree2 = 0; fixed = 0
    for r in todo:
        sid = str(r.get("sender_id")).strip()
        conv = str(r.get("Nội dung chat") or "")[:6000]
        base_grade = str(r.get("base_grade") or "").strip()
        r1_grade = str(r.get("ai_grade") or "").strip()
        try:
            res = score_conversation(conv, rubric, tier=tier)
            ai2 = res.total; g2 = score_to_grade(ai2)
            by = {s.step_id: s.score for s in res.steps}
            w.writerow([sid, ai2, g2] + [by.get(s, "") for s in _STEPS] + [_reason(res)])
            if g2 == base_grade:
                agree2 += 1
            if r1_grade and r1_grade != base_grade and g2 == base_grade:
                fixed += 1  # round-1 disagreed with baseline, round-2 now agrees
        except Exception as e:  # noqa: BLE001 - never abort batch on one row
            w.writerow([sid, "", ""] + ["" for _ in _STEPS] + [f"ERR: {e}"])
        out.flush(); n += 1
        if n % 5 == 0:
            rate = (time.time() - t0) / n
            print(f"[qa-r2] scored={n} agree2={agree2}/{n} ({agree2*100//max(n,1)}%) "
                  f"r1->base_fixed={fixed} avg={rate:.1f}s/ca total={len(done)+n}", flush=True)
    out.close()
    print(f"[qa-r2] DONE this run: scored={n}, total_in_file={len(done)+n}", flush=True)


def to_xlsx(analyzed_path: str, out_csv: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    GREEN = PatternFill("solid", fgColor="C6EFCE"); RED = PatternFill("solid", fgColor="FFC7CE")
    BLUE = PatternFill("solid", fgColor="BDD7EE"); HEAD = Font(bold=True)

    hdr, rows = _read_analyzed(analyzed_path)
    r2: dict[str, dict] = {}
    if os.path.exists(out_csv):
        with open(out_csv, encoding="utf-8", errors="replace") as f:
            for d in csv.DictReader(f):
                if d.get("sender_id"):
                    r2[d["sender_id"]] = d
    added = (["ai2_total", "ai2_grade"] + [f"ai2_{s}" for s in _STEPS]
             + ["reason2", "delta2", "match2", "R2_vs_R1", "R2_direction"])
    out_hdr = hdr + added
    wb = Workbook(); ws = wb.active; ws.title = "R2_compare"; ws.append(out_hdr)
    for c in ws[1]:
        c.font = HEAD
    conv_i = out_hdr.index("Nội dung chat") if "Nội dung chat" in out_hdr else -1
    m2_i = out_hdr.index("match2"); vs_i = out_hdr.index("R2_vs_R1")
    scored = 0
    for r in rows:
        sid = str(r.get("sender_id")).strip()
        d = r2.get(sid, {})
        base_grade = str(r.get("base_grade") or "").strip()
        r1_grade = str(r.get("ai_grade") or "").strip()
        try:
            base_score = float(r.get("base_score")) if str(r.get("base_score") or "").strip() else None
        except ValueError:
            base_score = None
        ai2 = d.get("ai2_total", ""); g2 = d.get("ai2_grade", "")
        if g2:
            scored += 1
        delta2 = ""
        try:
            if ai2 != "" and base_score is not None:
                delta2 = round(float(ai2) - base_score, 2)
        except ValueError:
            pass
        match2 = ("Khớp" if g2 == base_grade else "LỆCH") if g2 else ""
        vs_r1 = "" if not g2 else ("Giữ" if g2 == r1_grade else "Đổi")
        direction = ""
        if g2 and r1_grade and g2 != r1_grade:
            if r1_grade != base_grade and g2 == base_grade:
                direction = "-> khớp baseline (fix)"
            elif r1_grade == base_grade and g2 != base_grade:
                direction = "-> lệch baseline (regress)"
            else:
                direction = "-> đổi"
        row_vals = [r.get(h, "") for h in hdr] + [ai2, g2] + [d.get(f"ai2_{s}", "") for s in _STEPS] + [
            d.get("reason2", ""), delta2, match2, vs_r1, direction]
        ws.append(row_vals); rn = ws.max_row
        if conv_i >= 0:
            ws.cell(rn, conv_i + 1).alignment = Alignment(wrap_text=True, vertical="top")
        if match2 == "Khớp":
            ws.cell(rn, m2_i + 1).fill = GREEN
        elif match2 == "LỆCH":
            ws.cell(rn, m2_i + 1).fill = RED
        if vs_r1 == "Đổi":
            ws.cell(rn, vs_i + 1).fill = BLUE
    ws.freeze_panes = "A2"
    if conv_i >= 0:
        ws.column_dimensions[get_column_letter(conv_i + 1)].width = 90
    xlsx = out_csv.rsplit(".", 1)[0] + ".xlsx"
    wb.save(xlsx)
    print(f"xlsx written: {xlsx} ({len(rows)} rows, round-2 scored={scored})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyzed", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tier", default="standard")
    ap.add_argument("--to-xlsx", action="store_true")
    a = ap.parse_args()
    if not os.path.exists(a.analyzed):
        print(f"analyzed file not found: {a.analyzed}", file=sys.stderr); sys.exit(2)
    if a.to_xlsx:
        to_xlsx(a.analyzed, a.out)
    else:
        run(a.analyzed, a.out, a.tier)


if __name__ == "__main__":
    main()
