"""AI-vs-baseline QA comparison → incremental CSV + color-coded Excel for human verification.

The 30/06 "history" was itself AI-scored (Gemini) → a BASELINE, not a golden. This
tool re-scores each conversation with OUR engine (deduction rubric, per-criterion +
reasons), writes each result to an APPEND CSV immediately (flush per row) so the run
is cancel-safe (Ctrl-C anytime keeps everything scored so far), prints a heartbeat
count, and is RESUMABLE (skips sender_ids already in the CSV). A human QA then
adjudicates the side-by-side → a real golden dataset.

  run:    python -m services.runtime.ai.eval.qa_golden_compare \
            --golden "docs/requirements/ecom/Lich_Su_Danh_Gia_30.06.csv" \
            --out    "docs/requirements/ecom/ai_vs_baseline.csv" --tier standard
  xlsx:   python -m services.runtime.ai.eval.qa_golden_compare --to-xlsx \
            --out "docs/requirements/ecom/ai_vs_baseline.csv"
Output stays in the gitignored docs/requirements/ecom/ (PII).
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import random
import sys
import time

# Silence best-effort AI-audit DB writes (no local Postgres when running this tool).
logging.getLogger("services.runtime.ai.audit").setLevel(logging.CRITICAL)

from services.runtime.scoring import pharma_chat_ai_v2  # noqa: E402
from services.runtime.scoring.evaluate import score_conversation  # noqa: E402

GRADE_TOT, GRADE_KHA, GRADE_FAIL = "TỐT", "KHÁ", "KHÔNG ĐẠT"


def score_to_grade(total: float) -> str:
    if total >= 9.5:
        return GRADE_TOT
    if total >= 7.5:
        return GRADE_KHA
    return GRADE_FAIL


def _rubric():
    return pharma_chat_ai_v2()


def _reason(res) -> str:
    parts = []
    for s in res.steps:
        if s.applicable and s.score < s.max:
            parts.append(f"{s.step_id}: -{round(s.max - s.score, 1)} ({s.evidence[:70]})")
    if res.critical_pct:
        parts.append(f"ĐIỂM LIỆT -{res.critical_pct:.0f}%: {res.critical_reason[:80]}")
    return " | ".join(parts) or "đạt các tiêu chí"


def _done_ids(out_csv: str) -> set[str]:
    if not os.path.exists(out_csv):
        return set()
    seen = set()
    with open(out_csv, encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            if row.get("sender_id"):
                seen.add(row["sender_id"])
    return seen


def run(golden_path: str, out_csv: str, tier: str, seed: int = 42) -> None:
    rubric = _rubric()
    step_ids = rubric.step_ids()
    with open(golden_path, encoding="utf-8-sig", errors="replace") as f:
        rows = [r for r in csv.DictReader(f) if len((r.get("Nội dung chat") or "")) > 80]
    random.Random(seed).shuffle(rows)  # representative spread if cancelled early

    done = _done_ids(out_csv)
    fresh = not os.path.exists(out_csv)
    header = (["stt", "sender_id", "nv", "team", "kenh",
               "base_score", "base_grade", "base_comment", "ai_total", "ai_grade"]
              + [f"ai_{s}" for s in step_ids] + ["reason", "delta", "grade_match"])
    out = open(out_csv, "a", newline="", encoding="utf-8")
    w = csv.writer(out)
    if fresh:
        w.writerow(header); out.flush()
    todo = [r for r in rows if (r.get("Sender ID") or "") not in done]
    print(f"[qa-compare] golden={len(rows)} done={len(done)} todo={len(todo)} tier={tier} rubric={rubric.id}", flush=True)

    t0 = time.time(); n = 0; agree = 0
    for r in todo:
        sid = (r.get("Sender ID") or "").strip()
        conv = (r.get("Nội dung chat") or "")[:6000]
        base_score = (r.get("Điểm số") or "").strip()
        base_grade = (r.get("Xếp loại") or "").strip()
        try:
            res = score_conversation(conv, rubric, tier=tier)
            ai_total = res.total; ai_grade = score_to_grade(ai_total)
            by = {s.step_id: s.score for s in res.steps}; reason = _reason(res)
            delta = round(ai_total - float(base_score), 2) if base_score else ""
            match = "Khớp" if ai_grade == base_grade else "LỆCH"
            if ai_grade == base_grade:
                agree += 1
        except Exception as e:  # noqa: BLE001 - never abort the batch on one row
            ai_total = ""
            ai_grade = ""
            by = {}
            reason = f"ERR: {e}"
            delta = ""
            match = ""
        w.writerow([r.get("STT", ""), sid, r.get("Tài khoản NV", ""), r.get("Team", ""), r.get("Kênh", ""),
                    base_score, base_grade, (r.get("Đánh giá chung") or "")[:150], ai_total, ai_grade]
                   + [by.get(s, "") for s in step_ids] + [reason, delta, match])
        out.flush()  # durable per row → Ctrl-C safe
        n += 1
        if n % 5 == 0:
            rate = (time.time() - t0) / n
            print(f"[qa-compare] scored={n} agree={agree}/{n} ({agree*100//max(n,1)}%) "
                  f"avg={rate:.1f}s/ca  eta_1k={rate*1000/60:.0f}min  total_done={len(done)+n}", flush=True)
    out.close()
    print(f"[qa-compare] DONE this run: scored={n}, total_in_file={len(done)+n}", flush=True)


def to_xlsx(out_csv: str, golden_path: str = "") -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    GREEN = PatternFill("solid", fgColor="C6EFCE"); RED = PatternFill("solid", fgColor="FFC7CE")
    YEL = PatternFill("solid", fgColor="FFEB9C"); HEAD = Font(bold=True)
    conv_by_id = {}
    if golden_path and os.path.exists(golden_path):
        with open(golden_path, encoding="utf-8-sig", errors="replace") as gf:
            for gr in csv.DictReader(gf):
                sid = (gr.get("Sender ID") or "").strip()
                if sid and sid not in conv_by_id:
                    conv_by_id[sid] = (gr.get("Nội dung chat") or "")[:8000]
    with open(out_csv, encoding="utf-8", errors="replace") as f:
        rows = list(csv.reader(f))
    if not rows:
        print("empty csv"); return
    sid_i = rows[0].index("sender_id") if "sender_id" in rows[0] else 1
    hdr = rows[0] + ["Nội dung chat", "Verify (người)"]
    wb = Workbook(); ws = wb.active; ws.title = "AI_vs_Baseline"; ws.append(hdr)
    for c in ws[1]:
        c.font = HEAD
    gm_i = rows[0].index("grade_match"); ai_i = rows[0].index("ai_total"); d_i = rows[0].index("delta")
    from openpyxl.styles import Alignment
    for r in rows[1:]:
        conv = conv_by_id.get((r[sid_i] if len(r) > sid_i else ""), "")
        ws.append(r + [conv, ""])
        rn = ws.max_row
        ws.cell(rn, len(hdr) - 1).alignment = Alignment(wrap_text=True, vertical="top")
        gm = r[gm_i]
        if gm == "Khớp":
            ws.cell(rn, gm_i + 1).fill = GREEN
        elif gm == "LỆCH":
            ws.cell(rn, gm_i + 1).fill = RED
        try:
            if r[d_i] and abs(float(r[d_i])) >= 2:
                ws.cell(rn, ai_i + 1).fill = YEL
        except ValueError:
            pass
    ws.freeze_panes = "A2"
    ws.column_dimensions[chr(ord("A") + len(hdr) - 2)].width = 90  # Nội dung chat
    xlsx = out_csv.rsplit(".", 1)[0] + ".xlsx"
    wb.save(xlsx)
    print(f"xlsx written: {xlsx} ({len(rows)-1} rows)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tier", default="standard")
    ap.add_argument("--to-xlsx", action="store_true")
    a = ap.parse_args()
    if a.to_xlsx:
        to_xlsx(a.out, a.golden)
    else:
        if not a.golden:
            print("--golden required for a scoring run", file=sys.stderr); sys.exit(2)
        run(a.golden, a.out, a.tier)


if __name__ == "__main__":
    main()
