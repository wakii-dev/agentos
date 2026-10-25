"""sheet_row_enrich_scenarios.py — SR-1 / SR-2 / SR-3 of the ``sheet_row_enrich`` lane.

Split from ``sheet_row_enrich_e2e.py`` (setup, teardown, CLI) for the size budget; the
module doc there says what each scenario proves. Every check reads the PRODUCT's answer
through the ingress (cards, run status, ``/runs/{id}/summary``, the downloaded copy) or the
cluster's own rows (read-only SQL); the mock site's request log is only used to prove what
the browser did NOT open.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import shutil
import time
import uuid
from pathlib import Path

import device_e2e_lib as L
import sheet_row_enrich_lib as X
from mock_sites import posts as POSTS

FB_ORIGIN = "https://www.facebook.com"
POSTS_ORIGIN = f"https://{POSTS.HOST}"
SAMPLE = "tmp/uc01-spike/user-machine/List - Social post.xlsx"
TERMINAL = {"succeeded", "partially_failed", "failed", "cancelled", "degraded"}
#: Spike / S0 reference for the 3 sample links (measured 2026-10-25, logged out).
REFERENCE = {"r2": "2346 / 4 / 19", "r3": "4718 / — / 171", "r4": "45480 / 472 / ~1600"}
SR1_TEXT = "cập nhật lượt reaction, comment, share cho các link trong file"
SYNTH_TEXT = "cập nhật lượt thích, lượt trả lời cho các link trong file"
SYNTH_HEADERS = ["STT", "Link", "Tiêu đề", "Lượt thích", "Lượt trả lời", "Thời gian cập nhật",
                 "Ghi chú cập nhật"]


# ── shared flow ──────────────────────────────────────────────────────────────

async def plan_turn(ctx: dict, filename: str, data: bytes, text: str) -> dict:
    """Upload as a chat attachment + the attachment turn ⇒ ``{conversation, attachment,
    reply, plan, confirm}`` (``confirm`` = the message the client sends for "Chạy")."""
    http, s = ctx["http"], ctx["token"]
    # The real client's thread id shape (apps/cowork/src/api.ts newConversationId), so the
    # lane's turns are stored like a person's (spec cowork-chat-sessions R-5).
    conversation = f"conv_{uuid.uuid4().hex[:12]}"
    up = await asyncio.to_thread(X.upload, http, s, conversation, filename, data)
    up.raise_for_status()
    attachment = up.json()
    reply = await asyncio.to_thread(
        X.chat, http, s, conversation, {"kind": "attachment",
                                        "attachment_id": attachment["attachment_id"],
                                        "text": text}, turn=f"turn_{uuid.uuid4().hex[:10]}")
    plan = X.card(reply, "work_plan")
    confirm = {"kind": "confirm", "of_turn": plan.get("plan_id"),
               "plan_hash": plan.get("plan_hash"), "decision": "approve"}
    return {"conversation": conversation, "attachment": attachment, "reply": reply,
            "plan": plan, "confirm": confirm, "key": f"{conversation}.run"}


async def send_confirm(ctx: dict, turn: dict) -> dict:
    """The client's "Chạy" (same Idempotency-Key every time, like ``useCoworkChat``)."""
    return await asyncio.to_thread(X.chat, ctx["http"], ctx["token"], turn["conversation"],
                                   turn["confirm"], key=turn["key"], timeout=400)


def run_of(reply: dict) -> str | None:
    return X.card(reply, "run_status").get("run_id")


async def wait_run(run_id: str, timeout: float) -> str:
    return await asyncio.to_thread(L.wait_for, lambda: (lambda st: st if st in TERMINAL
                                                        else None)(L.run_status(run_id)),
                                   timeout=timeout, what=f"run {run_id} terminal", interval=2)


def copy_of(ctx: dict, run_id: str) -> tuple[bytes, dict]:
    """The run's xlsx copy (artifact list → presigned GET) and its artifact row."""
    http, s = ctx["http"], ctx["token"]
    arts = L.wait_for(lambda: [a for a in http.get(f"/runs/{run_id}/artifacts",
                                                   headers=s.headers).json()
                               if str(a.get("name", "")).endswith(".xlsx")],
                      timeout=60, what="xlsx artifact")
    return X.download_artifact(http, s, arts[-1]["id"]), arts[-1]


def summary_of(ctx: dict, run_id: str) -> dict:
    answer = ctx["http"].get(f"/runs/{run_id}/summary", headers=ctx["token"].headers)
    return answer.json() if answer.status_code == 200 else {"_status": answer.status_code,
                                                            "_body": answer.text[:300]}


async def grant_and_wait(ctx: dict, report: L.Report, origin: str, label: str) -> None:
    """``POST /devices/site-grants`` (what the approval window posts) + the re-signed pack
    reaching the machine on its channel (measured: the person presses Chạy right after)."""
    t0 = time.monotonic()
    answer = ctx["http"].post("/devices/site-grants", headers=ctx["token"].headers,
                              json={"origin": origin})
    report.record(f"{label} POST /devices/site-grants {{origin}} ⇒ 201",
                  answer.status_code == 201, f"{answer.status_code} {answer.text[:160]}")
    pushed = await X.wait_pack(ctx["machine"], lambda p: origin in X.read_origins(p),
                               timeout=90)
    ctx["numbers"][f"pack_push_s:{origin}"] = round(time.monotonic() - t0, 1)
    report.record(f"{label} gói ký lại có read_origins ∋ {origin} tới máy qua kênh "
                  "(không cần kết nối lại)", pushed,
                  f"{time.monotonic() - t0:.1f}s read_origins={X.read_origins(ctx['machine'].pack)}")


def plan_shape(plan: dict) -> dict:
    device = next((st for st in plan.get("steps") or [] if st.get("origin")), {})
    return {"rows": (plan.get("file") or {}).get("rows"),
            "link_column": (plan.get("file") or {}).get("link_column"),
            "hosts": (plan.get("file") or {}).get("hosts"), "device": device,
            "missing": [m.get("step_key") for m in (plan.get("readiness") or {}).get("missing") or []]}


# ── SR-1: the sample file, 3 real public links ───────────────────────────────

async def scenario_sample(ctx: dict, report: L.Report) -> None:
    L.step("SR-1 — file mẫu + 3 link công khai THẬT: kế hoạch → cho phép → chạy → bản sao")
    source = ctx["repo"] / SAMPLE
    if not source.exists():
        report.record("SR-1 có file mẫu", False, f"missing {SAMPLE}")
        return
    work = Path(ctx["workdir"]) / source.name
    shutil.copyfile(source, work)          # the original is never opened for writing
    original = work.read_bytes()
    turn = await plan_turn(ctx, source.name, original, SR1_TEXT)
    reply, plan = turn["reply"], turn["plan"]
    shape = plan_shape(plan)
    report.record("SR-1.1 lượt đính kèm ⇒ sheet_preview, work_plan, confirm, permission_request",
                  {"sheet_preview", "work_plan", "confirm", "permission_request"}
                  <= set(X.kinds(reply)), f"{reply['status']} {X.kinds(reply)} "
                  f"{reply.get('error_body') or reply['text'][:160]}")
    report.record("SR-1.2 kế hoạch: 3 dòng, cột link «Link», origin https://www.facebook.com",
                  shape["rows"] == 3 and shape["link_column"] == "Link"
                  and shape["device"].get("origin") == FB_ORIGIN
                  and shape["hosts"] == [{"host": "www.facebook.com", "count": 3}],
                  json.dumps(shape, ensure_ascii=False)[:300])
    refused = await send_confirm(ctx, turn)
    report.record("SR-1.3 bấm Chạy khi chưa cho phép ⇒ chỉ permission_request, KHÔNG có lượt chạy",
                  X.kinds(refused) == ["permission_request"] and run_of(refused) is None,
                  f"{refused['status']} {X.kinds(refused)} {refused['text'][:120]}")
    await grant_and_wait(ctx, report, FB_ORIGIN, "SR-1.4")
    t0 = time.monotonic()
    ran = await send_confirm(ctx, turn)
    run_id = run_of(ran)
    report.record("SR-1.5 cùng confirm (cùng Idempotency-Key) ⇒ lượt chạy bắt đầu",
                  run_id is not None, f"{ran['status']} {X.kinds(ran)} {ran['text'][:120]}")
    if not run_id:
        return
    status = await wait_run(run_id, timeout=900)
    elapsed = time.monotonic() - t0
    jobs = X.run_rows(run_id)
    handled = [h for h in ctx["runner"].handled if h.get("run_id") == run_id]
    report.record("SR-1.6 máy nhận 3 việc, mở link trong Chromium (chưa đăng nhập), lưu trang, "
                  "tải lên presigned PUT", len(handled) == 3
                  and all(h.get("outcome") == "ok" and h.get("bytes", 0) > 0 for h in handled),
                  json.dumps([(h.get("outcome"), h.get("bytes"),
                               (h.get("dynamic_params") or {}).get("url")) for h in handled])[:400])
    report.record("SR-1.7 lượt kết thúc succeeded / partially_failed",
                  status in ("succeeded", "partially_failed"),
                  f"{status} in {elapsed:.0f}s jobs={[(j['status'], j['degrade_reason']) for j in jobs]}")
    summary = summary_of(ctx, run_id)
    report.record("SR-1.8 GET /runs/{id}/summary có summary + diff",
                  isinstance(summary.get("summary"), dict) and isinstance(summary.get("diff"), list),
                  f"summary={summary.get('summary')} diff={len(summary.get('diff') or [])}")
    copy, art = await asyncio.to_thread(copy_of, ctx, run_id)
    (Path(ctx["workdir"]) / f"copy-{run_id}.xlsx").write_bytes(copy)
    check_sample_copy(ctx, report, original, copy, summary)
    ctx["numbers"]["SR-1"] = {"run_id": run_id, "status": status, "seconds": round(elapsed),
                              "summary": summary.get("summary"), "artifact": art.get("name")}
    if (work.read_bytes() != original) or ((ctx["repo"] / SAMPLE).read_bytes() != original):
        report.record("SR-1 file gốc không đổi", False, "the original changed")


def check_sample_copy(ctx: dict, report: L.Report, original: bytes, copy: bytes,
                      summary: dict) -> None:
    before, after = X.sheet_cells(original), X.sheet_cells(copy)
    header = [c["v"] for c in after[0]]
    col = {name: header.index(name) for name in header if name}
    fields = ("Lượt reaction", "Lượt comment", "Lượt chia sẻ")
    rows, ok = {}, True
    for r in (1, 2, 3):
        got = {}
        note = after[r][col["Ghi chú cập nhật"]]["v"] or ""
        for f in fields:
            old, new = before[r][col[f]]["v"], after[r][col[f]]["v"]
            written = isinstance(new, int) and not isinstance(new, bool) and new != old
            kept_with_note = new == old and bool(note)
            got[f] = {"old": old, "new": new, "fmt": after[r][col[f]]["fmt"]}
            ok = ok and (written or kept_with_note or (new == old and isinstance(new, int)))
        rows[f"r{r + 1}"] = {**got, "note": note}
    report.record("SR-1.9 dòng 2–4: Reaction/Comment/Share là số mới đọc được, hoặc giữ nguyên "
                  "kèm ghi chú", ok, json.dumps(rows, ensure_ascii=False, default=str)[:600])
    r3 = rows["r3"]
    report.record("SR-1.10 dòng 3: comment giữ nguyên + ghi chú «giới hạn bình luận»",
                  r3["Lượt comment"]["new"] == r3["Lượt comment"]["old"]
                  and "giới hạn bình luận" in r3["note"], r3["note"])
    stamp = col["Thời gian cập nhật thông tin"]
    stamped = [after[r][stamp]["v"] for r in (1, 2, 3)]
    report.record("SR-1.11 «Thời gian cập nhật thông tin» được đóng dấu (khác lần trước, giữ định dạng)",
                  all(isinstance(v, datetime.datetime) and v != before[r + 1][stamp]["v"]
                      for r, v in enumerate(stamped))
                  and all(after[r][stamp]["fmt"] == before[r][stamp]["fmt"] for r in (1, 2, 3)),
                  f"{[str(v) for v in stamped]} fmt={after[1][stamp]['fmt']}")
    untouched = [i for i, name in enumerate(header)
                 if name not in (*fields, "Thời gian cập nhật thông tin", "Ghi chú cập nhật")]
    drift = [(r, i) for r in range(len(before)) for i in untouched
             if before[r][i] != after[r][i]]
    report.record("SR-1.12 cột khác + hyperlink giữ nguyên so với bản gốc",
                  not drift and len(after) == len(before)
                  and [c["v"] for c in before[0]] == header, f"drift={drift[:6]}")
    ctx["numbers"]["SR-1 rows"] = {k: {f: v[f]["new"] for f in fields} | {"note": v["note"]}
                                   for k, v in rows.items()}
    ctx["numbers"]["SR-1 diff"] = summary.get("diff")


# ── SR-2: 200 synthetic rows ─────────────────────────────────────────────────

NODATA_ROW, OTHER_ROW, HIDDEN_ROW, LABEL_ROW = 50, 100, 150, 175


def synthetic(count: int, base: int) -> tuple[list[dict], dict[int, POSTS.Item]]:
    rows, items = [], {}
    for i in range(1, count + 1):
        item_id = base + i
        kind = {NODATA_ROW: "nodata", HIDDEN_ROW: "hidden", LABEL_ROW: "label"}.get(i, "ok")
        items[item_id] = POSTS.Item(item_id, likes=(i * 37) % 900 + 10,
                                    replies=(i * 13) % 300, kind=kind, label="1,2K")
        host = "other.example.test" if i == OTHER_ROW else POSTS.HOST
        rows.append({"STT": i, "Link": f"https://{host}/p/{item_id}", "Tiêu đề": f"Bài {i}",
                     "Thời gian cập nhật": datetime.datetime(2026, 10, 1, 8, 0)})
    return rows, items


async def scenario_many(ctx: dict, report: L.Report) -> None:
    L.step("SR-2 — 200 dòng tổng hợp: 1 trang không dữ liệu, 1 link khác trang ⇒ partially_failed")
    base = 50000 + int(time.time()) % 10000 * 10
    rows, items = synthetic(200, base)
    ctx["site"].items.update(items)
    data = X.workbook(rows, SYNTH_HEADERS)
    if POSTS_ORIGIN not in X.read_origins(ctx["machine"].pack):
        X.revoke_origin(ctx["http"], ctx["token"], POSTS_ORIGIN)
    turn = await plan_turn(ctx, "bai-viet-200.xlsx", data, SYNTH_TEXT)
    shape = plan_shape(turn["plan"])
    report.record("SR-2.1 kế hoạch 200 dòng, hồ sơ đọc sample-post, origin https://posts.example.test",
                  shape["rows"] == 200 and shape["device"].get("origin") == POSTS_ORIGIN
                  and shape["device"].get("reader") == "sample-post",
                  json.dumps(shape, ensure_ascii=False)[:300])
    if POSTS_ORIGIN not in X.read_origins(ctx["machine"].pack):
        await grant_and_wait(ctx, report, POSTS_ORIGIN, "SR-2.2")
    t0 = time.monotonic()
    ran = await send_confirm(ctx, turn)
    run_id = run_of(ran)
    report.record("SR-2.3 Chạy ⇒ lượt chạy bắt đầu", run_id is not None,
                  f"{ran['status']} {X.kinds(ran)} {ran['text'][:120]}")
    if not run_id:
        return
    status = await wait_run(run_id, timeout=2400)
    elapsed = time.monotonic() - t0
    handled = sorted((h for h in ctx["runner"].handled if h.get("run_id") == run_id),
                     key=lambda h: h["at"])
    summary = summary_of(ctx, run_id)
    want = {"ok": 197, "partial": 1, "failed": 2, "total": 200}
    report.record("SR-2.4 lượt partially_failed, summary đúng {ok 197, partial 1, failed 2, total 200}",
                  status == "partially_failed" and summary.get("summary") == want,
                  f"{status} summary={summary.get('summary')}")
    other = ctx["site"].seen(host="other.example.test")
    jobs = X.run_rows(run_id)
    report.record("SR-2.5 link khác trang: dòng lỗi, KHÔNG có việc nào mở nó (log site + edge_jobs)",
                  other == [] and not [j for j in jobs if "other.example.test" in (j["url"] or "")],
                  f"site_requests={other} jobs={len(jobs)}")
    copy, _art = await asyncio.to_thread(copy_of, ctx, run_id)
    check_synthetic_copy(report, copy, rows, items)
    per_row = elapsed / 200
    host_span = (handled[-1]["at"] - handled[0]["at"]) if len(handled) > 1 else 0
    ctx["numbers"]["SR-2"] = {"run_id": run_id, "status": status, "total_s": round(elapsed),
                              "per_row_s": round(per_row, 2), "host_jobs": len(handled),
                              "host_span_s": round(host_span), "summary": summary.get("summary")}
    report.record("SR-2.7 thời gian đo được (tổng / trung bình mỗi dòng)", True,
                  f"total={elapsed:.0f}s per_row={per_row:.2f}s host_jobs={len(handled)}")


def check_synthetic_copy(report: L.Report, copy: bytes, rows: list[dict],
                         items: dict[int, POSTS.Item]) -> None:
    after = X.cells(copy)
    header = after[0]
    likes, replies = header.index("Lượt thích"), header.index("Lượt trả lời")
    note = header.index("Ghi chú cập nhật")
    wrong = []
    for i, row in enumerate(rows, start=1):
        item = items[int(row["Link"].rsplit("/", 1)[1])]
        got = after[i]
        if i in (NODATA_ROW, OTHER_ROW):
            want = (None, None)
        elif i == HIDDEN_ROW:
            want = (item.likes, None)
        elif i == LABEL_ROW:
            want = (item.likes, 1200)
        else:
            want = (item.likes, item.replies)
        if (got[likes], got[replies]) != want or (i in (NODATA_ROW, OTHER_ROW, HIDDEN_ROW)
                                                  and not got[note]):
            wrong.append({"row": i + 1, "got": [got[likes], got[replies], got[note]],
                          "want": want})
    report.record("SR-2.6 bản sao: mọi ô khớp dữ liệu site giả lập (lỗi ⇒ giữ trống + ghi chú)",
                  not wrong, json.dumps(wrong[:5], ensure_ascii=False, default=str)
                  + f" notes: r{NODATA_ROW + 1}={after[NODATA_ROW][note]!r} "
                  f"r{OTHER_ROW + 1}={after[OTHER_ROW][note]!r} r{HIDDEN_ROW + 1}={after[HIDDEN_ROW][note]!r}")


# ── SR-3: safety ─────────────────────────────────────────────────────────────

async def scenario_safety(ctx: dict, report: L.Report) -> None:
    L.step("SR-3 — an toàn: chưa cho phép ⇒ hỏi; thu hồi khi việc đang chờ ⇒ máy từ chối")
    http, s, machine, runner = ctx["http"], ctx["token"], ctx["machine"], ctx["runner"]
    X.revoke_origin(http, s, POSTS_ORIGIN)
    await X.wait_pack(machine, lambda p: POSTS_ORIGIN not in X.read_origins(p), timeout=90)
    base = 70000 + int(time.time()) % 10000 * 10
    rows, items = synthetic(3, base)
    ctx["site"].items.update(items)
    data = X.workbook(rows, SYNTH_HEADERS)
    turn = await plan_turn(ctx, "bai-viet-3.xlsx", data, SYNTH_TEXT)
    shape = plan_shape(turn["plan"])
    report.record("SR-3.1 trang chưa cho phép ⇒ bước đọc trang mang badge permission + "
                  "permission_request + readiness thiếu bước đó",
                  shape["device"].get("badge") == "permission"
                  and "permission_request" in X.kinds(turn["reply"])
                  and shape["device"].get("step_key") in shape["missing"],
                  json.dumps(shape, ensure_ascii=False)[:300])
    refused = await send_confirm(ctx, turn)
    report.record("SR-3.2 Chạy khi chưa cho phép ⇒ không có lượt chạy",
                  run_of(refused) is None and X.kinds(refused) == ["permission_request"],
                  f"{X.kinds(refused)}")
    await grant_and_wait(ctx, report, POSTS_ORIGIN, "SR-3.3")
    await runner.stop()
    await machine.close()                              # the laptop goes offline
    ran = await send_confirm(ctx, turn)
    run_id = run_of(ran)
    report.record("SR-3.4 có quyền ⇒ lượt chạy bắt đầu (máy đang ngoại tuyến, việc chờ trong hàng)",
                  run_id is not None, f"{X.kinds(ran)}")
    if not run_id:
        await machine.connect()
        runner.start()
        return
    # the map hands the machine one row at a time: the first row's job waits in the queue
    queued = await asyncio.to_thread(L.wait_for, lambda: len(X.run_rows(run_id)) >= 1,
                                     timeout=180, what="a queued job")
    revoked = X.revoke_origin(http, s, POSTS_ORIGIN)
    report.record("SR-3.5 thu hồi quyền khi việc đang chờ ⇒ gói ký lại (bỏ read_origins)",
                  bool(revoked) and all(r.get("changed") for r in revoked),
                  json.dumps(revoked, default=str)[:200] + f" queued={queued}")
    await machine.connect()                             # hello carries the re-signed pack
    runner.start()
    status = await wait_run(run_id, timeout=600)
    denied = [d for d in ctx["denials"] if d["run_id"] == run_id]
    opened = [r for r in ctx["site"].seen() if int(r["path"][3:] or 0) in items]
    report.record("SR-3.6 máy từ chối cả 3 việc allowlist_miss TRƯỚC khi mở trang; lượt failed",
                  len(denied) == 3 and all(d["reason"] == "allowlist_miss" for d in denied)
                  and opened == [] and status == "failed",
                  f"status={status} denied={[d['reason'] for d in denied]} opened={opened} "
                  f"jobs={[(j['status'], j['degrade_reason']) for j in X.run_rows(run_id)]}")
    again = await plan_turn(ctx, "bai-viet-3.xlsx", data, SYNTH_TEXT)
    report.record("SR-3.7 sau khi thu hồi, lượt sau HỎI LẠI quyền đọc trang",
                  "permission_request" in X.kinds(again["reply"])
                  and plan_shape(again["plan"])["device"].get("badge") == "permission",
                  f"{X.kinds(again['reply'])}")
    ctx["numbers"]["SR-3"] = {"run_id": run_id, "status": status,
                              "denied": [d["reason"] for d in denied]}


def print_numbers(ctx: dict) -> None:
    if not ctx.get("numbers"):
        return
    print(f"\n{L.YELLOW}── số đo{L.RESET}")
    for key, value in ctx["numbers"].items():
        print(f"  {key}: {json.dumps(value, ensure_ascii=False, default=str)}")
    print(f"  reference (spike 2026-10-25, logged out): {REFERENCE}")
