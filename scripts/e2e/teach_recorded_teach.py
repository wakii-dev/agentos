"""teach_recorded_teach.py — the TEACH half of the ``teach_recorded`` lane (D-1, T-1…T-5).

Spec ``teach-recorded-workflow-e2e`` §Verification, first paragraph: chat ⇒ record ⇒ drop
3 noise steps ⇒ mark 2 date params + the list key ⇒ test replay PASS ⇒ break the site's
selector ⇒ FAIL at the right step ⇒ re-record ⇒ PASS ⇒ list of 3 rows ⇒ dry run of every
node ⇒ activate with a schedule. Every write goes through the product's routes on the
ingress; the person's actions on the machine are ``teach_recorded_host``.
"""
from __future__ import annotations

import asyncio
import json
import time

import device_e2e_lib as L
import device_recon_e2e as R
import teach_recorded_api as A
import teach_recorded_steps as STEPS
import teach_recorded_v2 as V2

WORKER_ID = "wk_device_sample_v1"
SAMPLE_FROM, SAMPLE_TO = "2026-09-01", "2026-09-30"
CRON = "0 8 3 * *"            # R-12: "mùng 3 hằng tháng 8 giờ"
ZONE = "Asia/Ho_Chi_Minh"


def must(answer, what: str) -> dict:
    return R.must(answer, what)


def seed_analysis(ctx: dict, sid: str) -> None:
    blob = json.dumps(ctx["variant"]["analysis_doc"], ensure_ascii=False).replace("'", "''")
    L.sql(f"UPDATE team_sessions SET data = data || jsonb_build_object('analysis', "
          f"'{blob}'::jsonb), updated_at = NOW() WHERE id = '{sid}' "
          f"AND tenant_id = '{ctx['tenant']}'")


def session(ctx: dict, sid: str) -> dict:
    body = must(ctx["http"].get(f"/teach/{sid}", headers=ctx["token"].headers), "GET teach")
    return body.get("data", body)


def _chat_turn(ctx: dict, sid: str, message: str, door: str) -> int:
    """POST one teach chat turn as ``door`` and read its SSE to the end."""
    headers = {**ctx["token"].headers, "X-AgentOS-Door": door}
    with ctx["http"].stream("POST", f"/teach/{sid}/chat", headers=headers, timeout=240,
                            json={"message": message}) as answer:
        for _ in answer.iter_lines():
            pass
        return answer.status_code


async def two_doors(ctx: dict, report: L.Report, sid: str) -> None:
    """D-1 (R-1): a turn typed in Cowork shows in the Portal ≤ 2 s; a Portal draft edit
    shows in Cowork ≤ 2 s — two independent subscribers of ``/teach/{id}/events``."""
    last = str(session(ctx, sid).get("last_event_seq") or 0)
    portal = A.Stream(f"/teach/{sid}/events", ctx["token"], door="portal", last_id=last)
    cowork = A.Stream(f"/teach/{sid}/events", ctx["token"], door="cowork", last_id=last)
    ctx.setdefault("streams", []).extend([portal, cowork])
    await asyncio.sleep(1.5)
    t0 = time.time()
    task = asyncio.create_task(asyncio.to_thread(
        _chat_turn, ctx, sid, "Chị đang dạy quy trình này từ Cowork nhé", "cowork"))
    seen = await asyncio.to_thread(portal.wait, lambda e, d: e == "chat_turn" and isinstance(
        d, dict) and (d.get("payload") or {}).get("role") == "user", timeout=10, after=t0)
    delay = (seen[0] - t0) if seen else None
    report.record("D-1 lượt chat gõ ở Cowork hiện ở Portal ≤ 2 s (door=cowork)",
                  seen is not None and delay <= 2.0 and seen[2].get("door") == "cowork",
                  f"delay={delay and round(delay, 2)}s frame={json.dumps(seen and seen[2], ensure_ascii=False)[:200]}")
    status = await task
    version = session(ctx, sid).get("draft_version")
    t1 = time.time()
    patched = ctx["http"].patch(f"/teach/{sid}", headers={
        **ctx["token"].headers, "X-AgentOS-Door": "portal"},
        json={"draft_version": version, "form_draft": {"timezone": ZONE}})
    hit = await asyncio.to_thread(cowork.wait, lambda e, d: e == "draft_patch", timeout=10,
                                  after=t1)
    delay = (hit[0] - t1) if hit else None
    report.record("D-1 sửa bản nháp ở Portal ⇒ Cowork thấy draft_patch ≤ 2 s",
                  patched.status_code == 200 and hit is not None and delay <= 2.0,
                  f"chat HTTP {status} · PATCH {patched.status_code} · delay={delay and round(delay, 2)}s")
    stale = ctx["http"].patch(f"/teach/{sid}", headers=ctx["token"].headers,
                              json={"draft_version": version, "form_draft": {"timezone": ZONE}})
    report.record("D-1 ghi bằng draft_version cũ ⇒ 409 draft_version_stale",
                  stale.status_code == 409 and "draft_version_stale" in stale.text,
                  f"HTTP {stale.status_code}")


def open_session(ctx: dict, report: L.Report, tag: str) -> str:
    """Portal chat (label ``teach``) ⇒ the card opening a Dạy việc session."""
    done = R.kb_chat_done(ctx["http"], ctx["token"], "dạy em quy trình: "
                          + ctx["variant"]["analysis_doc"]["summary"], intent_label="teach")
    links = [o["id"] for c in done.get("cards", []) for o in c.get("options", [])
             if o.get("kind") == "link"]
    sid = links[0].rsplit("/", 1)[-1] if links else ""
    report.record(f"{tag} chat 'dạy em …' ⇒ thẻ mở phiên Dạy việc",
                  done.get("intent") == "teach" and sid.startswith("ts_"),
                  f"intent={done.get('intent')} session={sid}")
    if not sid:
        raise RuntimeError("no teach session")
    return sid


def top_level_nodes(graph: dict) -> tuple[list[dict], dict]:
    nodes = graph.get("nodes") or []
    bodies = {(n.get("data") or {}).get("body") for n in nodes if n.get("type") == "map"}
    return [n for n in nodes if n.get("id") not in bodies], {
        n["id"]: (n.get("data") or {}).get("body") for n in nodes if n.get("type") == "map"}


async def compose(ctx: dict, report: L.Report) -> str:
    """T-1 (R-2): chat → session → analysis double (v1) / person's words (v2) → propose."""
    http, s = ctx["http"], ctx["token"]
    # D-1 on its OWN session: a real chat turn may start the model's analysis in the
    # background, which would race the analysis double of the graded session.
    d1 = open_session(ctx, report, "D-1")
    ctx["protocol"] = V2.protocol_of(ctx, d1)    # the composer the product stamped (R-14)
    await two_doors(ctx, report, d1)
    if ctx["protocol"] == V2.V2_PROTOCOL:       # the person's words + files (teach_recorded_v2)
        sid, cards = await V2.compose_graded(ctx, report)
    else:
        sid = ctx["sid"] = open_session(ctx, report, "T-1")
        seed_analysis(ctx, sid)
        cards = must(http.post(f"/teach/{sid}/propose", headers=s.headers), "propose")["data"]["skills"]
    graph = session(ctx, sid).get("current_graph") or {}
    top, maps = top_level_nodes(graph)
    device = [c for c in cards if (c.get("config_draft") or {}).get("access_method")
              == "device_recording"]
    body = [c for c in device if (c.get("config_draft") or {}).get("map_step_id")]
    single = [c for c in device if not (c.get("config_draft") or {}).get("map_step_id")]
    notify = [c for c in cards if c.get("skill_type") == "notify"]
    want = ctx["variant"]["expect"]["draft"]   # derived: sites_config.json draft_structure
    report.record(f"T-1 đề xuất {want['top']} node: {want['maps']} map(bọc bước máy) + "
                  f"{want['single']} bước máy đơn + {want['server']} node server (gộp, mỗi luồng "
                  "1 bước làm sạch, đối soát, báo cáo, báo)",
                  len(top) == want["top"] and len(maps) == want["maps"] and len(body) == 1
                  and len(single) == want["single"] and len(notify) == 1,
                  f"top={[n.get('id') for n in top]} maps={maps}")
    if not (body and single and notify):
        raise RuntimeError("proposal shape wrong — nothing downstream can be graded")
    b, o = body[0]["config_draft"], single[0]["config_draft"]
    ctx["ids"] = {"map": b["map_step_id"], "body": body[0]["id"], "body_key": b["step_key"],
                  "single": single[0]["id"], "single_key": o["step_key"],
                  "notify": notify[0]["id"]}
    clean_steps(ctx, report, graph, want["streams"])
    proposal = b.get("param_set_proposal") or {}
    ctx["proposal"] = proposal
    ctx["param_proposals"] = b.get("param_proposals") or []
    rows = proposal.get("rows") or []
    report.record("T-1 bước lặp: danh sách 3 dòng đề xuất (login: fresh) + tham số đề xuất có kiểu",
                  len(rows) == 3 and proposal.get("login_policy") == "fresh"
                  and {p.get("type") for p in ctx["param_proposals"]}
                  >= set(ctx["variant"]["expect"]["proposed_types"]),
                  json.dumps({"rows": rows, "params": [(p.get("key"), p.get("type"), p.get(
                      "mode")) for p in ctx["param_proposals"]]}, ensure_ascii=False)[:400])
    report.record("T-1 bước báo: FPT Chat, người nhận mặc định = chủ (owner)",
                  notify[0].get("config_draft") == {"channel": "fptchat", "recipients": ["owner"]},
                  json.dumps(notify[0].get("config_draft")))
    return sid


def stream_starts(ctx: dict, graph: dict) -> dict[str, str]:
    """Where each stream's preparation starts: the map's collector (merge) / the one-shot
    device step."""
    mid, body = ctx["ids"]["map"], ctx["ids"]["body"]
    merge = next(e["target"] for e in graph["edges"] if e["source"] == mid and e["target"] != body)
    return {"map": merge, "single": ctx["ids"]["single"]}


def clean_steps(ctx: dict, report: L.Report, graph: dict, streams: dict) -> None:
    """D-2: ONE cleaning step per stream, between its start and the reconcile; that step's
    operations are the stream's analysis ops in order, chained op → op by ``input_ref``."""
    got, ok = {}, True
    for name, start in stream_starts(ctx, graph).items():
        steps = []
        for skill_id in chain(graph, start):
            data = must(ctx["http"].get(f"/teach/{ctx['sid']}/skills/{skill_id}/spec",
                                        headers=ctx["token"].headers), f"spec {skill_id}")["data"]
            ops = (data.get("spec", data).get("operations") or [])
            ok = ok and all(op.get("input_ref") == prev.get("id")
                            for prev, op in zip(ops, ops[1:]))
            steps.append([op.get("kind") for op in ops])
        got[name] = steps
        ok = ok and V2.stream_steps_ok(ctx.get("protocol"), steps, streams[name])
    report.record("T-1 mỗi luồng 1 bước làm sạch (D-2): bước đó mang đủ op của luồng theo "
                  "thứ tự phân tích, nối op → op bằng input_ref", ok,
                  f"got={got} want={streams}")


def iterate_param(ctx: dict) -> dict:
    """The list key as the composer proposed it (``enum`` / ``iterate``)."""
    proposal = next((p for p in ctx["param_proposals"] if p.get("mode") == "iterate"), None)
    if proposal is None:
        raise RuntimeError(f"no iterate proposal in {ctx['param_proposals']}")
    accounts = [a["code"] for a in ctx["variant"]["portal"]["accounts"]]
    return {"key": proposal["key"], "label": proposal.get("label") or "Dòng",
            "values": proposal.get("enum_values") or accounts}


def save_recording(ctx: dict, step_key: str, steps: list[dict], name: str, url: str) -> str:
    saved = must(ctx["http"].post("/devices/recordings", headers=ctx["token"].headers, json={
        "steps": steps, "teach_session_id": ctx["sid"], "step_key": step_key, "name": name,
        "target_url": url, "effect": "read"}), f"save recording {name}")
    return str(saved["recording_id"])


def steps_view(ctx: dict, rid: str) -> dict:
    return must(ctx["http"].get(f"/recordings/{rid}/steps", headers=ctx["token"].headers),
                "GET steps")


def put_params(ctx: dict, rid: str, schema: dict):
    return ctx["http"].put(f"/recordings/{rid}/params", headers=ctx["token"].headers,
                           json=schema)


async def record(ctx: dict, report: L.Report) -> None:
    """T-2 / T-3 (R-3, R-5, R-8): record, drop the hinted noise, type the params."""
    v, ids = ctx["variant"], ctx["ids"]
    first = v["portal"]["accounts"][0]["code"]
    steps = STEPS.portal_steps(v["portal_base"], first)
    rid = save_recording(ctx, ids["body_key"], steps, f"{v['prefix']}cong", f"{v['portal_base']}/login")
    view = steps_view(ctx, rid)
    hints = STEPS.noise_of(view.get("suggestions"), steps)
    want = STEPS.expected_noise(steps)
    report.record("T-2 gợi ý nhiễu tất định = đúng 3 bước nhiễu (hover lặp, click đôi, sau tải)",
                  hints == want, f"got={hints} want={want}")
    before = view.get("version")
    saved = ctx["http"].put(f"/recordings/{rid}/steps", headers=ctx["token"].headers,
                            json={"steps": STEPS.kept_without_noise(view["steps"], set(hints))})
    body = saved.json() if saved.status_code == 200 else {}
    rid = str(body.get("recording_id") or body.get("id") or rid)
    view = steps_view(ctx, rid)
    report.record("T-2 bỏ 3 bước nhiễu ⇒ phiên bản bản ghi mới, không còn gợi ý",
                  saved.status_code == 200 and len(view["steps"]) == len(steps) - 3
                  and int(view.get("version") or 0) > int(before or 0)
                  and not view.get("suggestions"),
                  f"HTTP {saved.status_code} v{before}→v{view.get('version')} "
                  f"{len(view['steps'])} bước {saved.text[:200] if saved.status_code != 200 else ''}")
    it = iterate_param(ctx)
    ctx["iterate"] = it
    schema = STEPS.param_schema(view["steps"], iterate=it, expectations={
        "file_kind": "xlsx", "required_columns": v["portal_columns"],
        "row_range": {"min": 1, "max": 5000}, "account_check": True})
    bad = put_params(ctx, rid, {**schema, "params": [
        {**schema["params"][0], "default": {"relative": "M-1:SOM"}, "type": "enum"}]})
    report.record("T-3 tham số sai kiểu (enum không có danh sách) ⇒ 422 param_invalid có tên key",
                  bad.status_code == 422 and "date_from" in bad.text, f"HTTP {bad.status_code}")
    ok = put_params(ctx, rid, schema)
    report.record("T-3 lưu 2 tham số ngày (dd/MM/yyyy, tương đối = tháng trước) + khoá danh "
                  "sách enum/iterate có kiểm tài khoản",
                  ok.status_code == 200 and len((ok.json().get("param_schema") or {}).get(
                      "params") or []) == 3, f"HTTP {ok.status_code} {ok.text[:300]}")
    ctx["rec"] = {"portal": rid}
    # The one-shot report step (default profile): recorded, no noise to drop.
    rsteps = STEPS.report_steps(v["report_base"], v["report"]["account"]["code"])
    rrid = save_recording(ctx, ids["single_key"], rsteps, f"{v['prefix']}bao-cao",
                          f"{v['report_base']}/report")
    rschema = STEPS.param_schema(rsteps, iterate=None, expectations={
        "file_kind": "csv", "required_columns": [*v["report_columns"], "Cột không có"],
        "row_range": {"min": 1, "max": 5000}})
    rok = put_params(ctx, rrid, rschema)
    ctx["rec"]["report"] = rrid
    ctx["report_schema"] = rschema
    bound = must(ctx["http"].get(f"/devices/recordings/sessions/{ctx['sid']}",
                                 headers=ctx["token"].headers), "bindings")["steps"]
    binding = {b["step_key"]: b["recording_id"] for b in bound}
    report.record("T-2 hai bản ghi gắn đúng bước máy (lặp + đơn), cả hai 'read'",
                  rok.status_code == 200 and binding.get(ids["body_key"]) == rid
                  and binding.get(ids["single_key"]) == rrid
                  and all(b.get("effect") == "read" for b in bound), json.dumps(binding))


async def run_test(ctx: dict, step_key: str, rid: str, sample: dict, *, timeout: float = 120) -> dict:
    body = must(ctx["http"].post("/devices/test-replays", headers=ctx["token"].headers, json={
        "teach_session_id": ctx["sid"], "step_key": step_key, "recording_id": rid,
        "device_id": ctx["machine"].device_id, "sample": sample}), "POST test replay")
    tid = body["test_replay_id"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = must(ctx["http"].get(f"/devices/test-replays/{tid}", headers=ctx["token"].headers),
                    "GET test replay")
        if view.get("verdict") not in (None, "pending"):
            return view
        await asyncio.sleep(1)
    raise TimeoutError(f"test replay {tid} still pending after {timeout}s")


def run_count(ctx: dict) -> int:
    return int(L.sql(f"SELECT count(*) FROM runs WHERE initiator = '{ctx['user']}'") or 0)


async def test_replays(ctx: dict, report: L.Report) -> None:
    """T-4 (R-6, R-10): PASS → selector break FAIL at the step + screenshot → re-record PASS."""
    v, ids, it = ctx["variant"], ctx["ids"], ctx["iterate"]
    first = v["portal"]["accounts"][0]
    await ctx["browser"].person_login("default", f"{v['portal_base']}/login",
                                      username=first["code"], password=first["password"],
                                      captcha=v["portal"]["captcha"])
    sample = {it["key"]: first["code"], "date_from": SAMPLE_FROM, "date_to": SAMPLE_TO}
    runs_before = run_count(ctx)
    ok = await run_test(ctx, ids["body_key"], ctx["rec"]["portal"], sample)
    preview = ok.get("preview") or {}
    rows = preview.get("rows") if isinstance(preview, dict) else preview
    report.record("T-4 chạy thử bước lặp PASS: tệp + 5 dòng xem trước + diff kỳ vọng xanh, "
                  "KHÔNG tạo lượt chạy",
                  ok.get("verdict") == "pass" and ok.get("file") and len(rows or []) == 5
                  and run_count(ctx) == runs_before,
                  f"verdict={ok.get('verdict')} reason={ok.get('fail_reason')} "
                  f"diff={json.dumps(ok.get('diff'), ensure_ascii=False)[:200]}")
    downloads = [d for j in ctx["sites"].portal.debug()["jars"] for d in j["downloads"]]
    report.record("T-4 trang nhận đúng khoảng ngày đã gõ (dd/MM/yyyy từ tham số)",
                  {"account": first["code"], "from": "01/09/2026", "to": "30/09/2026"} in downloads,
                  json.dumps(downloads[-2:], ensure_ascii=False))
    ctx["sites"].portal.broken = True                  # the site renamed its download control
    view = steps_view(ctx, ctx["rec"]["portal"])
    click = STEPS.seq_of(view["steps"], "click", "#download-file")
    bad = await run_test(ctx, ids["body_key"], ctx["rec"]["portal"], sample)
    shot = ctx["http"].get(f"/devices/test-replays/{bad['test_replay_id']}/screenshot",
                           headers=ctx["token"].headers)
    report.record("T-4 đổi selector trên site ⇒ FAIL đúng bước tải (số bước), có ảnh chụp",
                  bad.get("verdict") == "fail" and bad.get("failed_step_seq") == click
                  and shot.status_code == 200
                  and shot.headers.get("content-type", "").startswith("image/jpeg"),
                  f"verdict={bad.get('verdict')} seq={bad.get('failed_step_seq')} want={click} "
                  f"shot={shot.status_code} {shot.headers.get('content-type')}")
    steps = STEPS.portal_steps(v["portal_base"], first["code"], download_selector="#export-file-v2")
    rid = save_recording(ctx, ids["body_key"], steps, f"{v['prefix']}cong-ghi-lai",
                         f"{v['portal_base']}/login")
    view = steps_view(ctx, rid)
    hints = set(STEPS.noise_of(view.get("suggestions"), steps))
    saved = must(ctx["http"].put(f"/recordings/{rid}/steps", headers=ctx["token"].headers,
                                 json={"steps": STEPS.kept_without_noise(view["steps"], hints)}),
                 "save re-recorded steps")
    rid = str(saved.get("recording_id") or saved.get("id") or rid)
    view = steps_view(ctx, rid)
    schema = STEPS.param_schema(view["steps"], iterate=it, expectations={
        "file_kind": "xlsx", "required_columns": v["portal_columns"],
        "row_range": {"min": 1, "max": 5000}, "account_check": True})
    must(put_params(ctx, rid, schema), "params on re-recording")
    ctx["rec"]["portal"] = rid
    again = await run_test(ctx, ids["body_key"], rid, sample)
    report.record("T-4 ghi lại theo site mới ⇒ chạy thử PASS", again.get("verdict") == "pass",
                  f"verdict={again.get('verdict')} reason={again.get('fail_reason')}")
    rid_r = ctx["rec"]["report"]
    sample_r = {"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO}
    miss = await run_test(ctx, ids["single_key"], rid_r, sample_r)
    missing = ((miss.get("diff") or {}).get("required_columns") or {}).get("missing")
    report.record("T-4 bước báo cáo thiếu cột kỳ vọng ⇒ diff đỏ nêu tên cột",
                  miss.get("verdict") == "fail" and missing == ["Cột không có"],
                  f"verdict={miss.get('verdict')} reason={miss.get('fail_reason')} missing={missing}")
    schema_r = {**ctx["report_schema"], "expectations": {
        **ctx["report_schema"]["expectations"], "required_columns": v["report_columns"]}}
    must(put_params(ctx, rid_r, schema_r), "report params")
    good = await run_test(ctx, ids["single_key"], rid_r, sample_r)
    report.record("T-4 bước báo cáo (hồ sơ mặc định, đã đăng nhập sẵn) chạy thử PASS",
                  good.get("verdict") == "pass", f"verdict={good.get('verdict')} "
                  f"reason={good.get('fail_reason')}")


async def activate(ctx: dict, report: L.Report) -> None:
    """T-5 (R-7, R-10, R-12): list of 3 rows, dry run, activation with schedule."""
    http, s, sid, ids, v = ctx["http"], ctx["token"], ctx["sid"], ctx["ids"], ctx["variant"]
    name = f"{v['prefix']}{int(time.time())}"
    early = http.post(f"/teach/{sid}/activate", headers=s.headers, json={
        "worker_id": WORKER_ID, "schedule_mode": "manual", "workflow_name": name + "-norows"})
    report.record("T-5 kích hoạt khi bước lặp CHƯA có danh sách ⇒ 422 nêu paramSets",
                  early.status_code == 422 and "paramSets" in early.text,
                  f"HTTP {early.status_code} {early.text[:200]}")
    rows = [{"label": a["label"], "values": {ctx["iterate"]["key"]: a["code"]}}
            for a in v["portal"]["accounts"]]
    put = {"map_step_id": ids["map"], "login_policy": "fresh", "rows": rows}
    put.pop("map_step_id")
    version = session(ctx, sid).get("draft_version")
    patched = http.patch(f"/teach/{sid}", headers=s.headers, json={
        "draft_version": version, "form_draft": {"paramSets": {ids["map"]: put},
                                                 "timezone": ZONE}})
    report.record("T-5 danh sách 3 dòng gõ TRƯỚC kích hoạt được lưu bền (form_draft)",
                  patched.status_code == 200 and ids["map"] in json.dumps(
                      session(ctx, sid).get("form_draft") or {}),
                  f"HTTP {patched.status_code} {patched.text[:200]}")
    preview = http.post("/v2/setup/schedule/preview-dates", headers=s.headers,
                        json={"cron_expression": CRON, "timezone": ZONE, "count": 3})
    firings = (preview.json() or {}).get("firings") if preview.status_code == 200 else None
    report.record("T-5 xem trước 3 lần bắn kế tiếp trước khi kích hoạt (mùng 3, 8 giờ)",
                  isinstance(firings, list) and len(firings) == 3,
                  f"HTTP {preview.status_code} {preview.text[:300]}")
    trial = http.post(f"/teach/{sid}/trial", headers=s.headers, json={"mode": "real"},
                      timeout=600)
    data = (trial.json() or {}).get("data", {}) if trial.status_code == 200 else {}
    results = data.get("results") or []
    report.record("T-5 chạy khô Mode B trên mọi node (node máy dùng bằng chứng chạy thử)",
                  trial.status_code == 200 and results
                  and all(r.get("status") in ("pass", "passed", "ok", "success") for r in results),
                  f"HTTP {trial.status_code} overall={data.get('overall_status')} "
                  + json.dumps([(r.get("skill_id"), r.get("status"), r.get("mode"))
                                for r in results], ensure_ascii=False)[:500])
    answer = http.post(f"/teach/{sid}/activate", headers=s.headers, json={
        "worker_id": WORKER_ID, "schedule_mode": "auto", "schedule": CRON, "timezone": ZONE,
        "workflow_name": name})
    body = answer.json() if answer.headers.get("content-type", "").startswith(
        "application/json") else {}
    data = body.get("data") or {}
    workflow_id = str(data.get("workflow_id") or "")
    if workflow_id:
        ctx["published"].add(workflow_id)
    ctx["workflow_id"] = workflow_id
    ctx["workflow_name"] = name
    ctx["step_counts"] = [len(steps_view(ctx, ctx["rec"]["portal"])["steps"]),
                          len(steps_view(ctx, ctx["rec"]["report"])["steps"])]
    ctx["param_labels"] = ["Từ ngày", "Đến ngày", ctx["iterate"]["label"]]
    report.record("T-5 kích hoạt có lịch (cron 0 8 3 * *, Asia/Ho_Chi_Minh) + danh sách bền",
                  answer.status_code == 200 and workflow_id.startswith("wf_")
                  and ids["map"] in (data.get("param_sets") or {}),
                  f"HTTP {answer.status_code} {json.dumps(data, ensure_ascii=False)[:300] or answer.text[:300]}")
    if not workflow_id:
        raise RuntimeError("activation refused — nothing to run")
    sets = must(http.get(f"/workflows/{workflow_id}/param-sets/{ids['map']}", headers=s.headers),
                "GET param set")
    ctx["rows"] = sets.get("rows") or []
    report.record("T-5 danh sách của bước lặp đọc lại được: 3 dòng có row_key",
                  len(ctx["rows"]) == 3 and all(r.get("row_key") for r in ctx["rows"]),
                  json.dumps([(r.get("label"), r.get("values")) for r in ctx["rows"]],
                             ensure_ascii=False))


def chain(graph: dict, start: str) -> list[str]:
    """Node ids after ``start`` up to (excluding) the reconcile node, following edges."""
    kinds = {n["id"]: n.get("type") for n in graph.get("nodes") or []}
    out_edges: dict[str, list[str]] = {}
    for e in graph.get("edges") or []:
        out_edges.setdefault(e.get("source"), []).append(e.get("target"))
    path, node = [], start
    for _ in range(10):
        nxt = [t for t in out_edges.get(node, []) if t in kinds]
        if len(nxt) != 1 or kinds[nxt[0]] == "reconcile":
            return path
        node = nxt[0]
        path.append(node)
    return path


async def apply_rules(ctx: dict, report: L.Report) -> None:
    """R-9: the rules the person confirmed (T-0 rule table) go into the prep skills and
    the reconcile skill through the spec form — the same door as any edit of a skill."""
    http, s, sid, v = ctx["http"], ctx["token"], ctx["sid"], ctx["variant"]
    rules = STEPS.load_rules(ctx["repo"] / v["rules"]["file"])
    graph = session(ctx, sid).get("current_graph") or {}
    starts = stream_starts(ctx, graph)
    reconcile = next(n["id"] for n in graph["nodes"] if n.get("type") == "reconcile")
    plan: dict[str, list[str]] = {}
    for start, groups in ((starts["map"], v["rules"]["portal"]),
                          (starts["single"], v["rules"]["report"])):
        preps = chain(graph, start)
        if len(preps) != len(groups):
            raise RuntimeError(f"prep chain after {start} = {preps}, rule groups = {groups}")
        plan.update(dict(zip(preps, groups)))
    preps = set(plan)               # the cleaning steps (reconcile added below)
    ctx["prep_rules"] = {}
    plan[reconcile] = [v["rules"]["reconcile"]]
    codes = []
    for skill_id, ids in plan.items():
        body = must(http.get(f"/teach/{sid}/skills/{skill_id}/spec", headers=s.headers),
                    f"spec {skill_id}")["data"]
        spec = body.get("spec", body)
        first = (spec.get("operations") or [{}])[0]
        if skill_id in preps:       # R-9 rows of this step are checked against the golden
            ctx["prep_rules"][skill_id] = {"rules": ids, "out": (spec.get("outputs") or [{}])[0]
                                           .get("name")}
        # Wiring the composer chose stays (input_ref / left_ref / right_ref); the rule's own
        # params replace the guessed ones; several rules chain op → op by ``input_ref``.
        wiring = {k: v for k, v in (first.get("params") or {}).items() if k.endswith("_ref")}
        ops, prev = [], first.get("input_ref")
        for n, r in enumerate(ids):
            op_id = first.get("id") if n == 0 else f"{first.get('id')}_{n}"
            op = {"id": op_id, "kind": rules[r]["kind"],
                  "params": {**rules[r]["params"], **wiring}, "description": rules[r]["sentence"]}
            if prev is not None:
                op["input_ref"] = prev
            if first.get("source_br"):
                op["source_br"] = first["source_br"]
            ops.append(op)
            prev = op_id
        spec["operations"] = ops
        answer = http.patch(f"/teach/{sid}/skills/{skill_id}/spec", headers=s.headers,
                            json={"spec": spec})
        codes.append((skill_id, ids, answer.status_code, answer.text[:160]
                      if answer.status_code != 200 else ""))
    report.record("T-5 quy tắc đã xác nhận (bảng quy tắc T-0) vào bước chuẩn bị + đối soát "
                  "qua form Đặc tả", all(c[2] == 200 for c in codes),
                  json.dumps(codes, ensure_ascii=False)[:500])


async def scenario_teach(ctx: dict, report: L.Report) -> None:
    L.step("T — dạy bằng chat, ghi, bỏ nhiễu, tham số có kiểu, chạy thử, danh sách, kích hoạt")
    await compose(ctx, report)
    await record(ctx, report)
    await test_replays(ctx, report)
    await apply_rules(ctx, report)
    await activate(ctx, report)
