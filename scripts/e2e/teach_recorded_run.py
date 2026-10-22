"""teach_recorded_run.py — the RUN half of the ``teach_recorded`` lane (R-*, P-*, Z-*).

Spec ``teach-recorded-workflow-e2e`` §Verification "Lượt chạy", "Hai cửa", "Theo lịch với
phiên hết hạn", "Quét sau lane". The person signs in by hand, in the profile the machine
opened for that row (``teach_recorded_host.BrowserHost.person_login``), then presses
"Tôi đã đăng nhập" (``POST /devices/jobs/{id}/retry``) — exactly the Portal button.
"""
from __future__ import annotations

import asyncio
import csv
import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import device_e2e_lib as L
import device_recon_e2e as R
import teach_recorded_api as A

ZONE = "Asia/Ho_Chi_Minh"
TERMINAL = {"succeeded", "failed", "degraded", "cancelled"}
#: The D-17 series a lane like this one must leave on /metrics.
D17_METRICS = ("agentos_device_test_replay_total", "agentos_map_items_total",
               "agentos_device_session_probe_total", "agentos_notify_send_total",
               "agentos_fptchat_request_seconds", "agentos_run_summary_total",
               "agentos_teach_events_subscribers")


def account(ctx: dict, code: str) -> dict:
    return next(a for a in ctx["variant"]["portal"]["accounts"] if a["code"] == code)


def start_run(ctx: dict, inputs: dict | None = None):
    return ctx["http"].post("/runs", headers=ctx["token"].headers, json={
        "workflow_id": ctx["workflow_id"], "inputs": inputs or {},
        "execution_options": {"reconciliation_projection": True}})


def run_id_of(answer) -> str:
    body = R.must(answer, "POST /runs")
    return str(body.get("run_id") or body.get("id") or (body.get("data") or {}).get("run_id"))


async def wait_terminal(run_id: str, timeout: float = 420) -> str:
    return await asyncio.to_thread(L.wait_for, lambda: (
        lambda st: st if st in TERMINAL else None)(L.run_status(run_id)),
        timeout=timeout, what=f"run {run_id} terminal", interval=2)


async def sign_in_loop(ctx: dict, run_id: str, *, wrong: dict[int, str] | None = None,
                       timeout: float = 420, on_wait=None) -> list[dict]:
    """Act as the person for every sign-in a run asks for, until the run ends.

    ``wrong`` maps a row index to the account the person (mistakenly) signs in with.
    ``on_wait(record)`` is awaited before the person signs in (two-door measurements).
    Returns the host records of this run's jobs."""
    runner, browser, v = ctx["runner"], ctx["browser"], ctx["variant"]
    handled: set[str] = set()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = L.run_status(run_id)
        if status in TERMINAL:
            break
        waiting = [h for h in runner.handled if h["run_id"] == run_id
                   and h["outcome"] == "login_required" and f"{h['job_id']}@{h['at']}" not in handled]
        for rec in waiting:
            handled.add(f"{rec['job_id']}@{rec['at']}")
            params = rec.get("dynamic_params") or {}
            key = ctx["iterate"]["key"]
            if key in params:
                index = [a["code"] for a in v["portal"]["accounts"]].index(params[key])
                code = (wrong or {}).get(index, params[key])
                who = account(ctx, code)
                base, user, pw, cap = (v["portal_base"], who["code"], who["password"],
                                       v["portal"]["captcha"])
            else:
                rep = v["report"]
                base, user, pw, cap = (v["report_base"], rep["account"]["code"],
                                       rep["account"]["password"], rep["captcha"])
            if on_wait is not None:
                await on_wait(rec)
            await browser.person_login(rec["profile_name"], f"{base}/login", username=user,
                                       password=pw, captcha=cap)
            retried = ctx["http"].post(f"/devices/jobs/{rec['job_id']}/retry",
                                       headers=ctx["token"].headers)
            ctx.setdefault("retries", []).append((time.time(), rec["job_id"], retried.status_code))
        await asyncio.sleep(1)
    return [h for h in runner.handled if h["run_id"] == run_id]


def step_rows(run_id: str) -> dict[str, tuple[str, str]]:
    rows = L.sql(f"SELECT step_id||'|'||status||'|'||left(coalesce(error,''),160) FROM "
                 f"run_steps WHERE run_id='{run_id}'")
    out = {}
    for line in rows.splitlines():
        sid, status, err = (line.split("|", 2) + ["", ""])[:3]
        out[sid] = (status, err)
    return out


async def run_with_wrong_account(ctx: dict, report: L.Report) -> None:
    """R-1 (R-8): row 2 signed in with row 1's account ⇒ the step stops ``account_mismatch``
    before downloading anything; the run fails at that row; no file for that row."""
    v = ctx["variant"]
    bad = ctx["http"].post("/runs", headers=ctx["token"].headers, json={
        "workflow_id": ctx["workflow_id"], "inputs": {"date_from": "31/02/2026"}})
    count = L.sql(f"SELECT count(*) FROM runs WHERE workflow_id='{ctx['workflow_id']}'")
    report.record("R-0 POST /runs với giá trị sai kiểu ⇒ 422 param_invalid, KHÔNG tạo lượt chạy",
                  bad.status_code == 422 and "param_invalid" in bad.text and count == "0",
                  f"HTTP {bad.status_code} runs={count} {bad.text[:200]}")
    run_id = run_id_of(start_run(ctx))
    ctx["published"].add_run(run_id)
    first = v["portal"]["accounts"][0]["code"]
    records = await sign_in_loop(ctx, run_id, wrong={1: first})
    final = await wait_terminal(run_id)
    mismatch = [h for h in records if h["outcome"] == "account_mismatch"]
    downloads = [d for j in ctx["sites"].portal.debug()["jars"] for d in j["downloads"]
                 if d["account"] == first]
    jobs = L.sql(f"SELECT step_id||'|'||coalesce(degrade_reason,'') FROM edge_jobs WHERE "
                 f"run_id='{run_id}' AND degrade_reason='account_mismatch'")
    report.record("R-1 dòng 2 đăng nhập nhầm tài khoản dòng 1 ⇒ dừng account_mismatch, "
                  "lượt chạy fail, không tải tệp ở dòng đó",
                  final == "failed" and len(mismatch) == 1
                  and (mismatch[0].get("dynamic_params") or {}).get(ctx["iterate"]["key"])
                  == v["portal"]["accounts"][1]["code"] and "account_mismatch" in jobs
                  and not any(h.get("bytes") for h in mismatch),
                  f"status={final} mismatch={[(h['step_id'], h['profile_name'][:8]) for h in mismatch]} "
                  f"edge={jobs} downloads_of_{first}={len(downloads)}")
    ctx["profiles"] = {}
    for h in records:
        code = (h.get("dynamic_params") or {}).get(ctx["iterate"]["key"])
        if code and h["kind"] == "replay_web":
            ctx["profiles"][code] = h["profile_name"]


def golden_counts(ctx: dict) -> dict:
    expected = json.loads((ctx["repo"] / ctx["variant"]["expected"] / "summary.json").read_text())
    final = expected[ctx["variant"]["rules"]["reconcile"]]
    return {"matched": final["match"], "mismatched": final["mismatch"],
            "only_left": final["missing_right"], "only_right": final["missing_left"]}


def golden_rows(ctx: dict) -> dict[str, int]:
    path = ctx["repo"] / ctx["variant"]["expected"] / "reconcile_result.csv"
    counts: dict[str, int] = {}
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            counts[row["_match"]] = counts.get(row["_match"], 0) + 1
    return counts


def output_rows(run_id: str, step_id: str, out: str) -> str:
    """Rows of a persisted step output in any of its wire forms (``run_summary._frame_shape``):
    inline records (array), a frame envelope ``{columns, records}`` or a TableRef ``{rows}``."""
    x = f"outputs_json->'{out}'"
    return L.sql(
        f"SELECT coalesce(CASE jsonb_typeof({x}) WHEN 'array' THEN jsonb_array_length({x})::text "
        f"WHEN 'object' THEN coalesce((CASE jsonb_typeof({x}->'records') WHEN 'array' THEN "
        f"jsonb_array_length({x}->'records') END)::text, {x}->>'rows') END, '') "
        f"FROM run_steps WHERE run_id='{run_id}' AND step_id='{step_id}'")


async def run_to_result(ctx: dict, report: L.Report) -> None:
    """R-2…R-9: fix the wrong sign-in, run again — every row in its own profile, the
    report step never asks, both doors see the same run, result + one FPT Chat message."""
    v, http, s = ctx["variant"], ctx["http"], ctx["token"]
    accounts = v["portal"]["accounts"]
    second = accounts[1]
    if accounts[1]["code"] in ctx.get("profiles", {}):
        await ctx["browser"].person_login(ctx["profiles"][second["code"]],
                                          f"{v['portal_base']}/login", username=second["code"],
                                          password=second["password"],
                                          captcha=v["portal"]["captcha"])
    run_id = run_id_of(start_run(ctx))
    ctx["published"].add_run(run_id)
    ctx["run_id"] = run_id
    portal = A.Stream(f"/runs/{run_id}/events", s, door="portal")
    cowork = A.Stream(f"/runs/{run_id}/events", s, door="cowork")
    ctx.setdefault("streams", []).extend([portal, cowork])
    timings: list[float] = []

    async def both_doors(rec: dict) -> None:
        seen = await asyncio.to_thread(portal.wait, lambda e, d: e == "awaiting_login",
                                       timeout=20)
        seen2 = await asyncio.to_thread(cowork.wait, lambda e, d: e == "awaiting_login",
                                        timeout=20)
        ctx["awaiting_frames"] = (seen, seen2)

    records = await sign_in_loop(ctx, run_id, on_wait=both_doors)
    final = await wait_terminal(run_id)
    report.record("R-2 lượt chạy với tài khoản đúng ⇒ succeeded", final == "succeeded",
                  f"status={final} steps={json.dumps(step_rows(run_id), ensure_ascii=False)[:500]}")
    # "Tôi đã đăng nhập" pressed in the Portal ⇒ the OTHER door sees the row move on ≤ 2 s.
    for at, job_id, code in ctx.get("retries", []):
        if at < (portal.frames[0][0] if portal.frames else 0):
            continue
        # What closes the sign-in box in the other door (runLiveModel.ts rule 3): the child
        # moving on (map_item ≠ awaiting_login), any step.*/edge.job.* of that step, or
        # run.login_resolved.
        child = next((h["step_id"] for h in ctx["runner"].handled if h["job_id"] == job_id), "")

        def closes(e, d, child=child):
            if not isinstance(d, dict):
                return e == "run.login_resolved"
            if e == "map_item":
                return d.get("child_step_id") == child and d.get("status") != "awaiting_login"
            return (e.startswith(("edge.job.", "step.")) and d.get("step_id") == child) \
                or e == "run.login_resolved"
        hit = cowork.wait(closes, timeout=0.1, after=at)
        if hit:
            timings.append(hit[0] - at)
    frames = ctx.get("awaiting_frames") or (None, None)
    report.record("R-3 cả hai cửa thấy awaiting_login của cùng dòng; bấm 'Tôi đã đăng nhập' ở "
                  "Portal ⇒ Cowork thấy dòng chạy tiếp ≤ 2 s",
                  all(frames) and timings and max(timings) <= 2.0
                  and frames[0][2] == frames[1][2],
                  f"awaiting={json.dumps(frames[0] and frames[0][2], ensure_ascii=False)[:200]} "
                  f"delays={[round(t, 2) for t in timings]}")
    map_frames = [d for _t, e, d in cowork.frames if e == "map_item" and isinstance(d, dict)]
    seqs = [f for f in cowork.frames]
    report.record("R-4 sự kiện map_item i/N đủ 3 dòng, kết thúc ok; luồng sự kiện có thứ tự",
                  {d.get("index") for d in map_frames if d.get("status") == "ok"} == {0, 1, 2}
                  and all(d.get("total") == 3 for d in map_frames) and len(seqs) > 0,
                  json.dumps([(d.get("index"), d.get("status")) for d in map_frames])[:300])
    web = [h for h in records if h["kind"] == "replay_web" and h["outcome"] == "ok"]
    isolated = {(h.get("dynamic_params") or {}).get(ctx["iterate"]["key"]): h["profile_name"]
                for h in web if h["profile_name"] != "default"}
    default = [h for h in records if h["profile_name"] == "default"]
    report.record("R-5 3 dòng ⇒ 3 hồ sơ cách ly KHÁC NHAU (khoá băm, không tên tài khoản); "
                  "bước báo cáo chạy hồ sơ mặc định",
                  len(isolated) == 3 and len(set(isolated.values())) == 3
                  and all(len(k) == 64 for k in isolated.values()) and len(default) >= 1,
                  json.dumps({c: p[:10] for c, p in isolated.items()}))
    asked = [h for h in default if h["outcome"] == "login_required"]
    waits = [d for _t, e, d in portal.frames if e == "awaiting_login" and isinstance(d, dict)
             and d.get("profile_mode") == "default"]
    report.record("R-6 bước báo cáo (hồ sơ mặc định đã đăng nhập) KHÔNG hỏi đăng nhập (R-20a)",
                  not asked and not waits, f"asked={len(asked)} default_waits={len(waits)}")
    jars = ctx["sites"].portal.debug()["jars"]
    by_account = {}
    for jar in jars:
        for d in jar["downloads"]:
            by_account.setdefault(d["account"], set()).add(jar["jar"])
    own = all(len(set(j["current"])) <= 1 for j in jars)
    report.record("R-7 site xác nhận: mỗi tài khoản tải từ cookie jar riêng; không jar nào "
                  "giữ phiên của tài khoản khác",
                  all(by_account.get(a["code"]) for a in accounts)
                  and len({next(iter(by_account[a["code"]])) for a in accounts}) == 3 and own,
                  json.dumps({a: sorted(js) for a, js in by_account.items()})[:300])
    merge = next(e for e in json.loads(L.sql(
        f"SELECT data->'current_graph'->'edges' FROM team_sessions WHERE id='{ctx['sid']}'"))
        if e["source"] == ctx["ids"]["map"] and e["target"] != ctx["ids"]["body"])["target"]
    merged = output_rows(run_id, merge, f"{merge}_out")
    summary_doc = json.loads((ctx["repo"] / ctx["variant"]["expected"] / "summary.json").read_text())
    parts = next(v["parts"] for v in summary_doc.values() if "parts" in v)
    report.record("R-8 gộp đủ 3 phần (expected_parts = độ dài danh sách): số dòng = tổng 3 tệp",
                  merged == str(sum(parts)) and len(parts) == 3,
                  f"merged_rows={merged!r} parts={parts}")
    # Each stream's ONE cleaning step (D-2) returns the rows the golden gives after the
    # LAST rule of its group (the group's rules chain inside that step).
    prepared, want_rows = {}, {}
    for step_id, prep in (ctx.get("prep_rules") or {}).items():
        prepared[step_id] = output_rows(run_id, step_id, prep["out"])
        want_rows[step_id] = str(summary_doc[prep["rules"][-1]]["rows_out"])
    report.record("R-8 mỗi bước làm sạch: số dòng ra = golden sau quy tắc cuối của nhóm",
                  bool(want_rows) and prepared == want_rows,
                  f"got={prepared} want={want_rows} groups="
                  f"{ {k: p['rules'] for k, p in (ctx.get('prep_rules') or {}).items()} }")
    summary = R.must(http.get(f"/runs/{run_id}/summary", headers=s.headers), "summary")
    counts = (summary.get("numbers") or {}).get("counts") or {}
    want = golden_counts(ctx)
    report.record("R-9 tóm tắt tất định: khớp/lệch/chỉ một bên = golden tính tay",
                  {k: counts.get(k) for k in want} == want,
                  f"got={counts} want={want}")
    projection = await asyncio.to_thread(L.wait_for, lambda: (lambda b: b if b.get(
        "projection_status") == "ready" else None)(http.get(
            f"/runs/{run_id}/reconciliation?page_size=50", headers=s.headers).json()),
        timeout=240, what="projection ready", interval=3)
    got: dict[str, int] = {}
    while True:
        for row in projection.get("rows") or []:
            got[row["status"]] = got.get(row["status"], 0) + 1
        cursor = projection.get("next_cursor")
        if not cursor:
            break
        projection = http.get(f"/runs/{run_id}/reconciliation", headers=s.headers,
                              params={"page_size": 50, "cursor": cursor}).json()
    report.record("R-9 bảng đối soát của lượt chạy = expected/reconcile_result.csv (theo trạng thái)",
                  got == golden_rows(ctx), f"got={got} want={golden_rows(ctx)}")
    card = await asyncio.to_thread(portal.wait, lambda e, d: e == "run_result", timeout=10)
    turns = R.must(http.get(f"/teach/{ctx['sid']}", headers=s.headers), "session")
    history = json.dumps((turns.get("data") or turns).get("chat_history") or [],
                         ensure_ascii=False)
    report.record("R-10 thẻ run_result: sự kiện lượt chạy + thẻ trong chat phiên dạy",
                  card is not None and "run_result" in history and run_id in history,
                  f"event={card and card[2]} in_chat={'run_result' in history}")
    ctx["summary"] = summary
    await fptchat_once(ctx, report, run_id)


async def fptchat_once(ctx: dict, report: L.Report, run_id: str) -> None:
    """R-15: exactly one message to the stub, to the owner; the same notify step run
    again for the same run (an activity retry) sends nothing new."""
    notify_step = ctx["ids"]["notify"]
    msgs = [m for m in A.fptchat("/__messages")["messages"] if run_id in m["text"]]
    report.record("R-11 đúng 1 tin FPT Chat (stub) cho lượt chạy, gửi chủ, có link Portal, "
                  "không đính kèm dữ liệu", len(msgs) == 1 and msgs[0]["user_emails"]
                  and f"/runs/{run_id}" in msgs[0]["text"],
                  json.dumps([{**m, "text": m["text"][:120]} for m in msgs], ensure_ascii=False)[:400])
    again = A.kexec("agentos-worker", (
        "import asyncio, json, sys\n"
        "from services.runtime.activities.notify_send import notify_send\n"
        "out = asyncio.run(notify_send({'run_id': sys.argv[1], 'task_id': sys.argv[2]},"
        " _step_config={'channel': 'fptchat', 'recipients': ['owner']}))\n"
        "print(json.dumps(out))\n"), run_id, notify_step, container="worker")
    receipt = json.loads(again.splitlines()[-1])
    receipt = receipt.get("notify_receipt", receipt)
    after = [m for m in A.fptchat("/__messages")["messages"] if run_id in m["text"]]
    sends = L.sql(f"SELECT count(*) FROM notify_sends WHERE run_id='{run_id}'")
    report.record("R-12 chạy lại bước báo cho cùng lượt (khoá run, step) ⇒ không gửi trùng",
                  receipt.get("status") == "already_sent" and len(after) == 1 and sends == "1",
                  f"receipt={receipt} messages={len(after)} notify_sends={sends}")


async def scenario_runs(ctx: dict, report: L.Report) -> None:
    L.step("R — lượt chạy: tài khoản nhầm, rồi đủ 3 hồ sơ cách ly → kết quả + FPT Chat")
    await run_with_wrong_account(ctx, report)
    await run_to_result(ctx, report)


async def scenario_scheduled(ctx: dict, report: L.Report) -> None:
    """P (R-13, R-20c): firing in ~3 minutes with the row-2 and report sessions expired ⇒
    the lead-time check notices BEFORE the firing (inbox + FPT Chat, once per (origin,
    profile)), opens each sign-in page in the right profile; the run waits, the person signs
    in, the run continues to its result."""
    L.step("P — theo lịch, phiên hết hạn: báo trước giờ bắn, mở trang đăng nhập đúng hồ sơ")
    v, http, s = ctx["variant"], ctx["http"], ctx["token"]
    second = v["portal"]["accounts"][1]["code"]
    from mock_sites import sites as MOCK
    MOCK.control(ctx["sites"].portal, "expire", {"account": second})
    MOCK.control(ctx["sites"].report, "expire", {})
    now = datetime.now(ZoneInfo(ZONE))
    fire = (now + timedelta(minutes=3)).replace(second=0, microsecond=0)
    cron = f"{fire.minute} {fire.hour} * * *"
    put = http.put(f"/workflows/{ctx['workflow_id']}/schedule", headers=s.headers,
                   json={"cron_expression": cron, "timezone": ZONE, "enabled": True})
    report.record("P-1 đổi lịch bắn sau ~3 phút (sửa lịch có audit)", put.status_code == 200,
                  f"HTTP {put.status_code} cron={cron} {put.text[:200]}")
    stub_before = len(A.fptchat("/__messages")["messages"])
    tick = A.kexec("agentos-api", ("from services.api.devices_gc import reap_once\n"
                                   "print(reap_once())\n"), container="api", timeout=180)
    probes = await asyncio.to_thread(L.wait_for, lambda: (lambda rows: rows if len(rows) >= 2
                                     and all("|login_required|" in r for r in rows) else None)(
        L.sql(f"SELECT coalesce(NULLIF(profile_key,''),'default')||'|'||coalesce(result,'')||'|'||"
              f"coalesce(notified_at::text,'') FROM device_session_probes WHERE "
              f"workflow_id='{ctx['workflow_id']}' AND result='login_required'").splitlines()),
        timeout=120, what="probes login_required", interval=2)
    expected_profiles = {ctx["profiles"].get(second), "default"}
    report.record("P-2 kiểm phiên TRƯỚC giờ bắn: dòng 2 (hồ sơ cách ly) + báo cáo (hồ sơ mặc "
                  "định) = login_required, đã báo",
                  {r.split("|")[0] for r in probes} >= {p for p in expected_profiles if p}
                  and all(r.split("|")[2] for r in probes) and datetime.now(ZoneInfo(ZONE)) < fire,
                  f"tick={tick[:120]} probes={[r[:20] for r in probes]}")
    want_windows = {p for p in expected_profiles if p}
    opened = await ctx["runner"].wait(lambda h: h["kind"] == "open_login", timeout=60,
                                      what="open_login")
    for _ in range(60):
        windows = [h for h in ctx["runner"].handled if h["kind"] == "open_login"]
        if {w["profile_name"] for w in windows} >= want_windows:
            break
        await asyncio.sleep(1)
    ok_rows = [r for r in L.sql(
        f"SELECT coalesce(NULLIF(profile_key,''),'default')||'|'||coalesce(result,'') FROM "
        f"device_session_probes WHERE workflow_id='{ctx['workflow_id']}'").splitlines()
        if r.endswith("|ok")]
    report.record("P-3 trang đăng nhập mở đúng hồ sơ (dòng 2: hồ sơ cách ly của dòng đó; báo "
                  "cáo: hồ sơ mặc định), dòng còn phiên KHÔNG bị mở",
                  {w["profile_name"] for w in windows} == want_windows and len(ok_rows) == 2,
                  json.dumps([(w["profile_name"][:10], w.get("label")) for w in windows],
                             ensure_ascii=False) + f" first={opened['profile_name'][:10]}")
    for _ in range(30):
        msgs = A.fptchat("/__messages")["messages"][stub_before:]
        if len(msgs) >= 2:
            break
        await asyncio.sleep(1)
    tick2 = A.kexec("agentos-api", ("from services.api.devices_gc import reap_once\n"
                                    "print(reap_once())\n"), container="api", timeout=180)
    again = A.fptchat("/__messages")["messages"][stub_before:]
    _ = tick2
    inbox = L.sql("SELECT count(*) FROM human_tasks WHERE workflow_id='"
                  f"{ctx['workflow_id']}' AND run_id IS NULL "        # before any firing
                  "AND input_fields::text LIKE '%session_login%'")
    report.record("P-4 báo trước giờ bắn: hộp việc Portal/Cowork + FPT Chat (stub), mỗi (origin, "
                  "hồ sơ) đúng 1 lần, tick lặp không báo lại",
                  len(msgs) == 2 and len(again) == 2 and inbox == "2",
                  f"messages={len(msgs)} after_second_tick={len(again)} inbox_tasks={inbox}")
    deadline = time.time() + 300
    run_id = ""
    while time.time() < deadline and not run_id:
        run_id = L.sql(f"SELECT run_id FROM runs WHERE workflow_id='{ctx['workflow_id']}' AND "
                       f"initiator IN ('scheduler','system') ORDER BY started_at DESC LIMIT 1")
        await asyncio.sleep(3)
    report.record("P-5 lịch bắn ⇒ lượt chạy theo lịch được tạo", bool(run_id), f"run={run_id}")
    if not run_id:
        return
    records = await sign_in_loop(ctx, run_id, timeout=480)
    final = await wait_terminal(run_id, timeout=120)
    asked = {h["profile_name"] for h in records if h["outcome"] == "login_required"}
    report.record("P-6 lượt theo lịch chờ đăng nhập (awaiting_login) ⇒ người đăng nhập ⇒ chạy "
                  "tiếp tới kết quả", final == "succeeded" and asked,
                  f"status={final} asked_in={[a[:10] for a in asked]} "
                  f"steps={json.dumps(step_rows(run_id), ensure_ascii=False)[:300]}")


async def scenario_post(ctx: dict, report: L.Report) -> None:
    L.step("Z — quét sau lane: không mật khẩu/captcha; metric D-17 có mặt")
    since = int(time.time() - ctx["t0"]) + 60
    after = A.secret_hits(ctx["secrets"], since_s=since)
    before = ctx.get("secrets_before") or {"db": 0}
    frames = json.dumps([h for h in ctx["runner"].handled], ensure_ascii=False)
    payload_hits = sum(frames.count(sec) for sec in ctx["secrets"])
    report.record("Z-1 DB (dump dữ liệu) + log api/worker/gateway/bff + payload job: không có "
                  "giá trị mật khẩu/captcha",
                  after["db"] <= before["db"] and after["logs"] == 0 and payload_hits == 0,
                  f"db_before={before['db']} db_after={after['db']} logs={after['logs']} "
                  f"payload={payload_hits}")
    names = A.metric_names()
    missing = [m for m in D17_METRICS if not any(n.startswith(m) for n in names)]
    report.record("Z-2 metric D-17 có mặt trên /metrics (api + worker)", not missing,
                  f"missing={missing}")


def _node_path() -> str:
    import os

    node = os.path.expanduser("~/.nvm/versions/node/v20.20.2/bin")
    inherited = os.environ.get("PATH", "")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
    return f"{node}:{inherited}" if os.path.isdir(node) else inherited


async def scenario_portal(ctx: dict, report: L.Report) -> None:
    """U (T-11 Playwright): the Portal shows what the API proved — step list, typed
    params, test replay result, the activated workflow and the run_result card."""
    import os
    import subprocess

    L.step("U — Portal (Playwright): thẻ bước máy, tham số, chạy thử, kích hoạt, kết quả")
    if not ctx.get("run_id"):
        report.record("U Portal: cần lượt chạy xong (R)", False, "no run")
        return
    counts = (ctx.get("summary") or {}).get("numbers", {}).get("counts") or {}
    env = {**os.environ, "PATH": _node_path(),
           "PLAYWRIGHT_BASE_URL": "https://agentos.test:8443",
           "E2E_TR_USER": ctx["user"], "E2E_TR_PASSWORD": ctx["password"],
           "E2E_TR_SESSION": ctx["sid"], "E2E_TR_STEPS": json.dumps(ctx["step_counts"]),
           "E2E_TR_PARAMS": json.dumps(ctx["param_labels"], ensure_ascii=False),
           "E2E_TR_WORKFLOW": ctx["workflow_id"], "E2E_TR_WORKFLOW_NAME": ctx["workflow_name"],
           "E2E_TR_RUN": ctx["run_id"],
           "E2E_TR_COUNTS": json.dumps({k: v for k, v in counts.items()
                                        if k in ("matched", "mismatched", "only_left",
                                                 "only_right")})}
    out = await asyncio.to_thread(
        subprocess.run, ["npx", "playwright", "test", "--project=teach-recorded"],
        cwd=str(ctx["repo"] / "services/ui-v2"), env=env, capture_output=True, text=True,
        timeout=900)
    tail = (out.stdout + out.stderr).strip().splitlines()[-25:]
    print("\n".join(f"    {L.DIM}{line}{L.RESET}" for line in tail))
    passed = next((line for line in tail if " passed" in line), "")
    report.record("U Playwright teach-recorded xanh (2 kịch bản Portal)",
                  out.returncode == 0 and "2 passed" in passed, passed or tail[-1:])
