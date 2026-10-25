"""sheet_row_enrich_sr5.py — SR-5 of the ``sheet_row_enrich`` lane (spec cowork-sheet-row-enrich
R-14 + R-15/R-16, T-24): TikTok videos read by the ``tiktok-video`` profile — data only, the
same generic flow as SR-1.

A SYNTHETIC xlsx built in code (no customer data): ``Link · Tiêu đề · Lượt xem · Lượt thích ·
Bình luận · Chia sẻ`` (no note column — the plan creates one), 3 rows with the public video
links B authorised. Attachment turn ⇒ plan (3 rows, host www.tiktok.com, reader
``tiktok-video``) ⇒ grant https://www.tiktok.com ⇒ confirm ⇒ run in a REAL Chromium, logged out
⇒ the copy:

* every count cell is an int, or kept with a row note saying why;
* row …0292 (likes 17000, rounded by the site) has the approx number format and the note says
  the count is rounded (R-15);
* every «Tiêu đề» cell is a non-empty string that is never an unescaped formula (R-16);
* the Link column (values + hyperlinks) and the header are untouched;
* ``/runs/{id}/summary`` has summary + diff, the title cells' ``new`` is a string.

Needs a network that reaches tiktok.com (the company VPN blocks it — T-20 note).
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import device_e2e_lib as L
import sheet_row_enrich_lib as X
import sheet_row_enrich_scenarios as S

TT_ORIGIN = "https://www.tiktok.com"
READER = "tiktok-video"
TEXT = "cập nhật tiêu đề, lượt xem, thích, bình luận, chia sẻ cho các video TikTok trong file"
HEADERS = ["Link", "Tiêu đề", "Lượt xem", "Lượt thích", "Bình luận", "Chia sẻ"]
NUMBERS = ("Lượt xem", "Lượt thích", "Bình luận", "Chia sẻ")
TITLE = "Tiêu đề"
NOTE = "Ghi chú cập nhật"
#: Public videos B authorised for this lane (2026-10-25). Data row 2 (…0292) shows "17K" likes.
LINKS = ("https://www.tiktok.com/@fptshop.official/video/7699753561281793281",
         "https://www.tiktok.com/@vutruthienhaa/video/7678887833779670292",
         "https://www.tiktok.com/@fptshop.official/video/7699814831536229633")
ROUNDED_ROW = 2          # data row (sheet row 3) whose likes the site rounds
#: First characters a spreadsheet reads as a formula (template_update.FORMULA_TRIGGERS).
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


async def scenario_tiktok(ctx: dict, report: L.Report) -> None:
    L.step("SR-5 — 3 video TikTok công khai THẬT: kế hoạch → cho phép → chạy → bản sao "
           "(tiêu đề = chữ, số làm tròn ⇒ ~)")
    data = X.workbook([{"Link": link} for link in LINKS], HEADERS)
    (Path(ctx["workdir"]) / "tiktok-3.xlsx").write_bytes(data)
    turn = await S.plan_turn(ctx, "tiktok-3.xlsx", data, TEXT)
    reply, shape = turn["reply"], S.plan_shape(turn["plan"])
    report.record("SR-5.1 lượt đính kèm ⇒ sheet_preview, work_plan, confirm, permission_request",
                  {"sheet_preview", "work_plan", "confirm", "permission_request"}
                  <= set(X.kinds(reply)), f"{reply['status']} {X.kinds(reply)} "
                  f"{reply.get('error_body') or reply['text'][:160]}")
    report.record("SR-5.2 kế hoạch: 3 dòng, cột «Link», hồ sơ tiktok-video, origin "
                  "https://www.tiktok.com",
                  shape["rows"] == 3 and shape["link_column"] == "Link"
                  and shape["device"].get("origin") == TT_ORIGIN
                  and shape["device"].get("reader") == READER
                  and shape["hosts"] == [{"host": "www.tiktok.com", "count": 3}],
                  json.dumps(shape, ensure_ascii=False)[:300])
    await S.grant_and_wait(ctx, report, TT_ORIGIN, "SR-5.3")
    t0 = time.monotonic()
    ran = await S.send_confirm(ctx, turn)
    run_id = S.run_of(ran)
    report.record("SR-5.4 Chạy ⇒ lượt chạy bắt đầu", run_id is not None,
                  f"{ran['status']} {X.kinds(ran)} {ran['text'][:120]}")
    if not run_id:
        return
    status = await S.wait_run(run_id, timeout=900)
    elapsed = time.monotonic() - t0
    handled = [h for h in ctx["runner"].handled if h.get("run_id") == run_id]
    report.record("SR-5.5 máy nhận 3 việc, mở video trong Chromium (chưa đăng nhập), lưu trang",
                  len(handled) == 3
                  and all(h.get("outcome") == "ok" and h.get("bytes", 0) > 0 for h in handled),
                  json.dumps([(h.get("outcome"), h.get("bytes"),
                               (h.get("dynamic_params") or {}).get("url")) for h in handled])[:400])
    jobs = X.run_rows(run_id)
    report.record("SR-5.6 lượt kết thúc succeeded / partially_failed",
                  status in ("succeeded", "partially_failed"),
                  f"{status} in {elapsed:.0f}s jobs={[(j['status'], j['degrade_reason']) for j in jobs]}")
    summary = S.summary_of(ctx, run_id)
    copy, art = await asyncio.to_thread(S.copy_of, ctx, run_id)
    (Path(ctx["workdir"]) / f"copy-{run_id}.xlsx").write_bytes(copy)
    check_tiktok_copy(ctx, report, data, copy, summary)
    ctx["numbers"]["SR-5"] = {"run_id": run_id, "status": status, "seconds": round(elapsed),
                              "summary": summary.get("summary"), "artifact": art.get("name")}


def check_tiktok_copy(ctx: dict, report: L.Report, original: bytes, copy: bytes,
                      summary: dict) -> None:
    before, after = X.sheet_cells(original), X.sheet_cells(copy)
    header = [c["v"] for c in after[0]]
    col = {name: header.index(name) for name in header if name}
    if NOTE not in col:
        report.record("SR-5.7 bản sao có cột «Ghi chú cập nhật» (tạo ở cuối)", False, f"{header}")
        return
    rows, ok = {}, True
    for r in range(1, len(LINKS) + 1):
        note = after[r][col[NOTE]]["v"] or ""
        got = {f: {"new": after[r][col[f]]["v"], "fmt": after[r][col[f]]["fmt"]}
               for f in (*NUMBERS, TITLE)}
        for f in NUMBERS:
            new, old = got[f]["new"], before[r][col[f]]["v"]
            ok = ok and (_int(new) or (new == old and bool(note)))
        rows[f"r{r + 1}"] = {**got, "note": note}
    report.record("SR-5.7 mọi ô số là số nguyên mới đọc được, hoặc giữ nguyên kèm ghi chú", ok,
                  json.dumps(rows, ensure_ascii=False, default=str)[:600])
    rounded = rows[f"r{ROUNDED_ROW + 1}"]
    likes = rounded["Lượt thích"]
    report.record("SR-5.8 dòng …0292: «Lượt thích» là số + định dạng xấp xỉ (~), ghi chú nói "
                  "«làm tròn»", _int(likes["new"]) and '"~"' in str(likes["fmt"])
                  and "làm tròn" in rounded["note"],
                  f"likes={likes} note={rounded['note']!r}")
    titles = [rows[f"r{r + 1}"][TITLE]["new"] for r in range(1, len(LINKS) + 1)]
    report.record("SR-5.9 «Tiêu đề» mỗi dòng là chuỗi không rỗng, không bao giờ là công thức "
                  "chưa thoát", all(isinstance(t, str) and t.strip()
                                    and not t.startswith(FORMULA_START) for t in titles),
                  json.dumps(titles, ensure_ascii=False)[:400])
    link = col["Link"]
    drift = [r for r in range(len(before)) if before[r][link] != after[r][link]]
    report.record("SR-5.10 cột Link (giá trị + hyperlink) và tiêu đề cột giữ nguyên",
                  not drift and len(after) == len(before)
                  and header[:len(HEADERS)] == HEADERS and header[len(HEADERS):] == [NOTE],
                  f"drift={drift} header={header}")
    diff = summary.get("diff") if isinstance(summary.get("diff"), list) else []
    title_cells = [d for d in diff if d.get("field") == "title"]
    report.record("SR-5.11 GET /runs/{id}/summary có summary + diff; ô tiêu đề có `new` là chuỗi",
                  isinstance(summary.get("summary"), dict) and len(title_cells) == len(LINKS)
                  and all(isinstance(d.get("new"), str) for d in title_cells),
                  f"summary={summary.get('summary')} title_diff="
                  f"{json.dumps(title_cells, ensure_ascii=False, default=str)[:300]}")
    ctx["numbers"]["SR-5 rows"] = {k: {f: v[f]["new"] for f in (*NUMBERS, TITLE)}
                                   | {"note": v["note"]} for k, v in rows.items()}
