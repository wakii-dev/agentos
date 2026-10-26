"""sheet_row_enrich_sr4.py — SR-4 of the ``sheet_row_enrich`` lane (spec cowork-sheet-row-enrich
R-6 / R-9): one read per link, the breaker, pacing, and «Thử lại các dòng lỗi».

A 12-row sheet on ``posts.example.test`` (data row i = sheet row i+1 = row key ``r{i+1}``):

| rows | page | expected in run 1 |
|------|------|-------------------|
| 1–3  | ok | numbers |
| 4, 5 | the SAME post (row 5 = row 4's link + ``#comments``) | ONE job, both rows the same numbers |
| 6–8  | ``checkpoint`` (no data) | three consecutive failed rows ⇒ the breaker (K = 3) trips |
| 9–12 | ok | never dispatched: ``paused_after_failures`` |

Then rows 6–8 are healed on the site and the retry chip (``sheet_read:retry:<run>``) is sent
TWICE CONCURRENTLY through ``POST /api/chat`` — once with the id of the chat run-end
``error_recovery`` card (same conversation, ``of_turn`` = the plan's turn), once with the id
``GET /runs/{id}/summary``.recovery offers (another conversation, like Cowork's run panel).
Expect ONE retry run over rows 6–12 only, input = run 1's result copy, a final copy with all
12 rows, rows 1–5 byte-identical to run 1's copy; a later chip returns the same run.

Every check reads the product's answer through the ingress (cards, ``/runs/{id}/summary``,
the downloaded copies) or the cluster's own rows (read-only SQL); the mock site's request
log proves what the browser did NOT open; the simulated host's record gives start times.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid

import device_e2e_lib as L
import sheet_row_enrich_lib as X
import sheet_row_enrich_scenarios as S
from mock_sites import posts as POSTS

ROWS = 12
DUP_OF = {5: 4}                       # data row → the row whose post it repeats
FAILING = (6, 7, 8)
PAUSED = (9, 10, 11, 12)
BREAKER_K = 3
PACE_S = 0.100                        # sample-post profile: min_interval_ms = 100
CHIP_BUDGET_S = 10.0


def sheet(base: int) -> tuple[list[dict], dict[int, POSTS.Item], dict[int, int]]:
    """``(rows, items, item_of_row)`` — see the module table."""
    rows, items, item_of = [], {}, {}
    for i in range(1, ROWS + 1):
        owner = DUP_OF.get(i, i)
        item_id = base + owner
        item_of[i] = item_id
        if owner == i:
            items[item_id] = POSTS.Item(item_id, likes=(i * 41) % 700 + 20,
                                        replies=(i * 17) % 200 + 1,
                                        kind="checkpoint" if i in FAILING else "ok")
        link = f"https://{POSTS.HOST}/p/{item_id}" + ("#comments" if owner != i else "")
        rows.append({"STT": i, "Link": link, "Tiêu đề": f"Bài {i}"})
    return rows, items, item_of


def key(i: int) -> str:
    return f"r{i + 1}"


def requests_for(site: POSTS.PostsSite, item_id: int) -> int:
    return len([r for r in site.seen(host=POSTS.HOST) if r["path"] == f"/p/{item_id}"])


def job_options(run_id: str) -> list[dict]:
    raw = L.sql("SELECT coalesce(json_agg(json_build_object('pace', payload->'pace', 'tab', "
                "payload->>'tab') ORDER BY created_at), '[]') FROM edge_jobs "
                f"WHERE run_id = '{run_id}'")
    return json.loads(raw or "[]")


def runs_of(workflow_id: str) -> list[dict]:
    raw = L.sql("SELECT coalesce(json_agg(json_build_object('run_id', run_id, 'status', status, "
                "'inputs', inputs_json) ORDER BY coalesce(started_at, now())), '[]') FROM runs "
                f"WHERE workflow_id = '{workflow_id}'")
    return json.loads(raw or "[]")


def start_gaps(handled: list[dict]) -> list[float]:
    starts = sorted(h["started_at"] for h in handled if h.get("started_at"))
    return [round(b - a, 3) for a, b in zip(starts, starts[1:])]


def chip_timed(session: L.Session, conversation: str, chip_id: str, of_turn: str) -> dict:
    """One chip turn on its own connection: answer status, seconds to the response head and
    to the first ``run_status`` card, the cards; the relay is read to its end."""
    body = {"surface": "cowork", "conversation_id": conversation,
            "message": {"kind": "chip", "of_turn": of_turn, "chip_id": chip_id}}
    t0 = time.monotonic()
    with L._client() as http, http.stream("POST", "/chat", headers=session.headers, json=body,
                                          timeout=400) as answer:
        head = time.monotonic() - t0
        if answer.status_code != 200:
            return {"status": answer.status_code, "head_s": round(head, 2), "first_s": None,
                    "cards": [], "error_body": answer.read().decode("utf-8", "replace")[:300]}
        cards, first = [], None
        for line in answer.iter_lines():
            if not line.startswith("data: ") or line[6:] == "[DONE]":
                continue
            try:
                part = json.loads(line[6:])
            except ValueError:
                continue
            if part.get("type") == "data-chat_card":
                cards.append(part.get("data") or {})
                if first is None and cards[-1].get("card") == "run_status":
                    first = time.monotonic() - t0
    return {"status": 200, "head_s": round(head, 2),
            "first_s": None if first is None else round(first, 2), "cards": cards,
            "total_s": round(time.monotonic() - t0, 1),
            "run_id": next((c.get("run_id") for c in cards if c.get("card") == "run_status"),
                           None)}


async def probe_health(stop: asyncio.Event, out: list[float]) -> None:
    """``GET /api/healthz`` every 0.5 s while the chips are in flight (seconds per answer)."""
    with L._client() as http:
        while not stop.is_set():
            t0 = time.monotonic()
            answer = await asyncio.to_thread(http.get, "/healthz", timeout=30)
            out.append(round(time.monotonic() - t0, 2) if answer.status_code == 200 else -1.0)
            await asyncio.sleep(0.5)


def retry_action(card: dict) -> dict:
    return next((a for a in card.get("actions") or [] if a.get("kind") == "retry_failed"), {})


def copy_rows(data: bytes) -> tuple[list, list[list]]:
    cells = X.cells(data)
    return cells[0], cells[1:]


async def scenario_retry(ctx: dict, report: L.Report) -> None:
    L.step("SR-4 — 1 link đọc 1 lần, ngắt sau 3 dòng lỗi, giãn cách, «Thử lại các dòng lỗi»")
    site, runner, s = ctx["site"], ctx["runner"], ctx["token"]
    base = 900000 + int(time.time()) % 10000 * 20     # disjoint from SR-2 / SR-3 ids
    rows, items, item_of = sheet(base)
    site.items.update(items)
    turn = await S.plan_turn(ctx, "bai-viet-12.xlsx", X.workbook(rows, S.SYNTH_HEADERS),
                             S.SYNTH_TEXT)
    shape = S.plan_shape(turn["plan"])
    report.record("SR-4.1 kế hoạch 12 dòng, hồ sơ sample-post, origin https://posts.example.test",
                  shape["rows"] == ROWS and shape["device"].get("origin") == S.POSTS_ORIGIN
                  and shape["device"].get("reader") == "sample-post",
                  json.dumps(shape, ensure_ascii=False)[:300])
    if S.POSTS_ORIGIN not in X.read_origins(ctx["machine"].pack):
        await S.grant_and_wait(ctx, report, S.POSTS_ORIGIN, "SR-4.2")
    t0 = time.monotonic()
    ran = await S.send_confirm(ctx, turn)
    run_id = S.run_of(ran)
    report.record("SR-4.3 Chạy ⇒ lượt chạy bắt đầu", run_id is not None,
                  f"{ran['status']} {X.kinds(ran)} {ran['text'][:120]}")
    if not run_id:
        return
    status = await S.wait_run(run_id, timeout=900)
    first_s = time.monotonic() - t0
    jobs = X.run_rows(run_id)
    urls = [j["url"] for j in jobs]
    want_urls = {rows[i - 1]["Link"] for i in range(1, ROWS + 1)
                 if i not in DUP_OF and i not in PAUSED}
    dup = item_of[4]
    report.record("SR-4.4 link trùng (dòng 4 = dòng 5) đọc MỘT lần: 7 việc cho 7 link khác nhau "
                  "(dòng 1–4, 6–8), site nhận đúng 1 lượt mở bài của dòng 4",
                  len(jobs) == 7 and set(urls) == want_urls and len(set(urls)) == 7
                  and requests_for(site, dup) == 1,
                  f"jobs={len(jobs)} urls_ok={set(urls) == want_urls} "
                  f"site_requests_row4={requests_for(site, dup)}")
    unopened = {i: requests_for(site, item_of[i]) for i in PAUSED}
    report.record("SR-4.5 ngắt sau 3 dòng lỗi liên tiếp: dòng 9–12 KHÔNG được giao cho máy "
                  "(edge_jobs + log site)", not any(unopened.values())
                  and not [u for u in urls if u in {rows[i - 1]["Link"] for i in PAUSED}],
                  f"site_requests={unopened} status={status} "
                  f"jobs={[(j['status'], j['degrade_reason']) for j in jobs]}")
    summary = S.summary_of(ctx, run_id)
    want = {"ok": 5, "partial": 0, "failed": 7, "total": ROWS}
    report.record("SR-4.6 lượt partially_failed, summary đúng {ok 5, partial 0, failed 7, total 12}",
                  status == "partially_failed" and summary.get("summary") == want,
                  f"{status} summary={summary.get('summary')} in {first_s:.0f}s")
    copy1, _art = await asyncio.to_thread(S.copy_of, ctx, run_id)
    header, got1 = copy_rows(copy1)
    likes, replies, note = (header.index(h) for h in ("Lượt thích", "Lượt trả lời",
                                                       "Ghi chú cập nhật"))
    numbers = {i: (got1[i - 1][likes], got1[i - 1][replies]) for i in range(1, ROWS + 1)}
    item = {i: items[item_of[i]] for i in range(1, ROWS + 1)}
    report.record("SR-4.7 bản sao 1: dòng 1–5 có số đúng; dòng 4 và 5 cùng số (từ một việc)",
                  all(numbers[i] == (item[i].likes, item[i].replies) for i in range(1, 6))
                  and numbers[4] == numbers[5],
                  json.dumps({i: numbers[i] for i in range(1, 6)}))
    notes = {i: str(got1[i - 1][note] or "") for i in range(1, ROWS + 1)}
    report.record("SR-4.8 dòng 6–8 lỗi (trống + ghi chú), dòng 9–12 «tạm dừng» "
                  "(paused_after_failures — trống + ghi chú)",
                  all(numbers[i] == (None, None) and notes[i] for i in FAILING)
                  and all(numbers[i] == (None, None) and "tạm dừng" in notes[i] for i in PAUSED),
                  json.dumps({i: notes[i] for i in (*FAILING, *PAUSED)}, ensure_ascii=False)[:500])
    end = X.card(ran, "error_recovery")
    rec = summary.get("recovery") or {}
    chat_chip, summary_chip = retry_action(end).get("id"), retry_action(rec).get("id")
    report.record("SR-4.9 thẻ error_recovery cuối lượt chat + summary.recovery cùng nút "
                  f"sheet_read:retry:{run_id}; tiêu đề nói «tạm dừng sau {BREAKER_K} dòng»",
                  chat_chip == summary_chip == f"sheet_read:retry:{run_id}"
                  and f"tạm dừng sau {BREAKER_K}" in str(end.get("title") or ""),
                  f"chat={chat_chip} summary={summary_chip} title={end.get('title')!r} "
                  f"failed_rows={rec.get('failed_rows')}")
    workflow = L.sql(f"SELECT workflow_id FROM runs WHERE run_id = '{run_id}'")
    wf = ctx["http"].get(f"/workflows/{workflow}", headers=s.headers)
    owner = (wf.json() if wf.status_code == 200 else {}).get("worker_id")
    report.record("SR-4.6b quy trình kích hoạt từ kế hoạch có nhân viên số sở hữu "
                  "(GET /workflows/{id}.worker_id khác rỗng)", bool(owner),
                  f"{workflow} {wf.status_code} worker_id={owner!r}")
    handled1 = [h for h in runner.handled if h.get("run_id") == run_id]
    options = job_options(run_id)
    gaps1 = start_gaps(handled1)
    report.record("SR-4.10 giãn cách: việc mang pace {100,100} + tab dedicated; máy mở từng "
                  f"việc cách nhau ≥ {PACE_S * 1000:.0f} ms",
                  len(handled1) == 7 and all(h.get("tab") == "dedicated" for h in handled1)
                  and all(o == {"pace": {"min_interval_ms": 100, "jitter_ms": 100},
                                "tab": "dedicated"} for o in options)
                  and all(g >= PACE_S for g in gaps1),
                  f"gaps_s={gaps1} options={options[:1]}")
    if not chat_chip and not summary_chip:
        return
    # ── heal rows 6–8, then the retry chip twice at once ────────────────────
    site.set_kind([item_of[i] for i in FAILING], "ok")
    before_retry = {i: requests_for(site, item_of[i]) for i in range(1, ROWS + 1)}
    stop, health = asyncio.Event(), []
    probe = asyncio.create_task(probe_health(stop, health))
    other = f"e2e-sre-{uuid.uuid4().hex[:10]}"
    a, b = await asyncio.gather(
        asyncio.to_thread(chip_timed, s, turn["conversation"], chat_chip or summary_chip,
                          turn["plan"].get("plan_id") or "turn"),
        asyncio.to_thread(chip_timed, s, other, summary_chip or chat_chip,
                          f"turn_{uuid.uuid4().hex[:10]}"))
    stop.set()
    await probe
    retry_id = a.get("run_id")
    report.record("SR-4.11 hai lần bấm «Thử lại» cùng lúc ⇒ cùng MỘT lượt chạy, cả hai trả lời "
                  f"< {CHIP_BUDGET_S:.0f} s, API vẫn trả lời healthz",
                  a["status"] == b["status"] == 200 and bool(retry_id)
                  and retry_id == b.get("run_id")
                  and retry_id != run_id
                  and all(x["first_s"] is not None and x["first_s"] < CHIP_BUDGET_S
                          for x in (a, b))
                  and bool(health) and min(health) >= 0 and max(health) < CHIP_BUDGET_S,
                  f"a={ {k: a.get(k) for k in ('status', 'head_s', 'first_s', 'run_id')} } "
                  f"b={ {k: b.get(k) for k in ('status', 'head_s', 'first_s', 'run_id')} } "
                  f"healthz_s max={max(health) if health else None} n={len(health)} "
                  f"{a.get('error_body') or ''}{b.get('error_body') or ''}")
    if not retry_id:
        return
    status2 = await S.wait_run(retry_id, timeout=900)
    all_runs = runs_of(workflow)
    retry_row = next((r for r in all_runs if r["run_id"] == retry_id), {})
    inputs = retry_row.get("inputs") or {}
    inputs = json.loads(inputs) if isinstance(inputs, str) else inputs
    only = (inputs.get("_map_only_rows") or {}) if isinstance(inputs, dict) else {}
    upload_keys = [v for v in (inputs.values() if isinstance(inputs, dict) else [])
                   if isinstance(v, str) and "/uploads/rty_" in v]
    report.record("SR-4.12 đúng MỘT lượt chạy mới của quy trình; đầu vào = bản sao kết quả lượt "
                  "trước (tenants/…/uploads/rty_…) + _map_only_rows = dòng 6–12",
                  [r["run_id"] for r in all_runs] == [run_id, retry_id]
                  and len(upload_keys) == 1
                  and [sorted(v) for v in only.values()] == [sorted(key(i) for i in
                                                                    (*FAILING, *PAUSED))],
                  f"runs={[(r['run_id'], r['status']) for r in all_runs]} "
                  f"upload={upload_keys} only={only}")
    jobs2 = X.run_rows(retry_id)
    retry_links = {rows[i - 1]["Link"] for i in (*FAILING, *PAUSED)}
    after_retry = {i: requests_for(site, item_of[i]) for i in range(1, ROWS + 1)}
    report.record("SR-4.13 lượt thử lại chỉ giao dòng 6–12 (7 việc); dòng 1–5 không mở lại",
                  len(jobs2) == 7 and {j["url"] for j in jobs2} == retry_links
                  and all(after_retry[i] == before_retry[i] for i in range(1, 6))
                  and all(after_retry[i] == before_retry[i] + 1 for i in (*FAILING, *PAUSED)),
                  f"status={status2} jobs={len(jobs2)} "
                  f"opened={ {i: after_retry[i] - before_retry[i] for i in after_retry} }")
    copy2, _art2 = await asyncio.to_thread(S.copy_of, ctx, retry_id)
    header2, got2 = copy_rows(copy2)
    final = {i: (got2[i - 1][likes], got2[i - 1][replies]) for i in range(1, ROWS + 1)}
    report.record("SR-4.14 lượt thử lại succeeded; bản sao cuối: CẢ 12 dòng có số đúng, dòng "
                  "6–12 ghi chú ✅",
                  status2 == "succeeded" and header2 == header and len(got2) == ROWS
                  and all(final[i] == (item[i].likes, item[i].replies) for i in final)
                  and all("✅" in str(got2[i - 1][note] or "") for i in (*FAILING, *PAUSED)),
                  json.dumps({"wrong": {i: final[i] for i in final
                                        if final[i] != (item[i].likes, item[i].replies)},
                              "summary": S.summary_of(ctx, retry_id).get("summary")}))
    changed = [i for i in range(1, 6) if got2[i - 1] != got1[i - 1]]
    report.record("SR-4.15 dòng đã đúng ở lượt 1 (1–5) giữ nguyên từng ô so với bản sao 1",
                  not changed, f"changed_rows={changed}")
    third = await asyncio.to_thread(chip_timed, s, turn["conversation"],
                                    chat_chip or summary_chip, turn["plan"].get("plan_id") or "t")
    report.record("SR-4.16 bấm «Thử lại» lần nữa sau khi xong ⇒ vẫn lượt đó, không có lượt mới",
                  third.get("run_id") == retry_id
                  and [r["run_id"] for r in runs_of(workflow)] == [run_id, retry_id],
                  f"{ {k: third.get(k) for k in ('status', 'head_s', 'first_s', 'run_id')} }")
    gaps2 = start_gaps([h for h in runner.handled if h.get("run_id") == retry_id])
    ctx["numbers"]["SR-4"] = {
        "run_id": run_id, "status": status, "first_run_s": round(first_s),
        "summary": summary.get("summary"), "retry_run_id": retry_id, "retry_status": status2,
        "chip_a": {k: a.get(k) for k in ("head_s", "first_s", "total_s")},
        "chip_b": {k: b.get(k) for k in ("head_s", "first_s", "total_s")},
        "healthz_max_s": max(health) if health else None,
        "start_gaps_s": {"run": gaps1, "retry": gaps2}}
