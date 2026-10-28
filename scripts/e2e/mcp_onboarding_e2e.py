#!/usr/bin/env python3
"""mcp_onboarding_e2e.py — "Onboarding nhân sự mới" taught by chat, run on the MCP mocks.

Spec ``docs/specs/mcp-enablement.html`` T-8 (§Design "Ví dụ HR — Onboarding nhân sự
mới", §Verification rows 2–3). The shape under test is generic (rules §3.2): *a tool
READ from a company system, a step recorded on the person's machine that fills a web
form and reads the result back, a human approval, a tool WRITE, a notify* — HR
onboarding is only the fixture.

| id   | What it proves |
|------|----------------|
| A-1  | admin refreshes the ONE catalog from the gateway (R-2/R-12): the new Inside tools appear |
| A-2  | admin allows the new tools for tenant ``fptshop`` (R-12 allow-list) |
| A-3  | mock counters reset (``/__reset``) so the golden counts only this run |
| T-1  | chat (Portal ``/kb/chat``, label ``teach``) opens a Dạy việc session |
| T-2  | propose: fetch(mcp) → approval → action(device recording) → action(tool_call) → notify (R-1, R-4) |
| T-3  | a Cowork-style save binds the PPX recording (fill + ``read_text``, R-8) to the action step |
| N-1  | the same proposal WITHOUT the approval cannot activate: 422 naming ERR_MCP_APPROVAL_REQUIRED (R-5) |
| T-4  | activate; the published definition compiles mcp_call ×2 + ONE edge_dispatch replay_web (level 3, expect result) |
| R-1  | a run with the run-form inputs reads mock Inside ``new_hires`` once, then parks on the approval |
| R-2  | the approver approves; ONE ``replay_web`` job reaches the machine with the new hire's values |
| R-3  | the machine uploads ``{account_id}`` JSON to the presigned key and reports it |
| C-1  | (R-13) the job is L3 over the pack's L2: the machine fills, pauses and asks; the owner sees the summary (API + browser) and confirms; a verified manual reference lets it submit |
| R-4  | ``onboarding_update`` is called exactly once for that employee; notify runs; run succeeded |
| G-1  | the run report equals ``fixtures/mcp_onboarding/golden.json`` field by field |
| X/S/I/V | (R-13, runs 2–6) cancel · standing approval · form edit re-asks · revoke re-asks — ``mcp_onboarding_confirm.py`` |

What is simulated: the **analysis** (``fixtures/mcp_onboarding/analysis.json`` is written
into the session in place of the model's analysis — a deterministic double, exactly as
``device_recon_e2e.py`` does) and the **Cowork host** (lease, upload, report — as
``device_e2e_lib``, which ENFORCES its signed policy pack: ``device_e2e_policy``). Everything else is real: the ingress, Keycloak, the admin catalog
routes, propose, the R-5 gate, the recording routes, activate + compile, Temporal,
``mcp_call`` through agentgateway (JWT + CEL RBAC + BYOT passthrough) to the in-cluster
mocks, ``edge_dispatch``, the gateway channel, MinIO, the approval inbox.

    python3 scripts/e2e/mcp_onboarding_e2e.py [--only N --only R]

``A`` and ``T`` always run (everything else needs their session and catalog). Every row
this creates is named ``e2e-onb-*``; published workflows are retired and the machine
revoked at the end (shared teardown, TD-0613). The tenant allow-list is left WIDENED on
purpose: the two tools are additive, the Playwright half of the lane needs them, and a
refresh + allow is idempotent on the next run.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import device_e2e_lib as L  # noqa: E402
import device_recon_e2e as R  # noqa: E402
import e2e_teardown as T  # noqa: E402
import mcp_onboarding_confirm as W  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "mcp_onboarding"
PREFIX = "e2e-onb-"
TENANT = "fptshop"
WORKER_ID = "wk_device_sample_v1"   # a tenant worker any runs.trigger holder may assign
#: finance.tax_lead, NO other linked machine (``replay_web`` is a default capability, so
#: a real Cowork paired to the same person would lease the job too — see device_recon).
#: Its role passes the gateway's Inside read AND onboarding-write rules.
USER = os.environ.get("E2E_ONB_USER", "e2e-api-peer")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
PASSWORD = os.environ.get("E2E_ONB_PASSWORD", "demo")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
APPROVER = os.environ.get("E2E_ONB_APPROVER", "finance.approver")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
ADMIN = os.environ.get("E2E_ONB_ADMIN", "admin.platform")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
NEW_TOOLS = ("new_hires", "onboarding_update")
APPROVAL_ERROR = "ERR_MCP_APPROVAL_REQUIRED"


def fixture(name: str) -> dict:
    data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    data.pop("_comment", None)
    return data


GOLDEN = fixture("golden.json")


# ── cluster-side helpers ─────────────────────────────────────────────────────

def seed_analysis(session_id: str) -> None:
    """The analysis double — the one write that does not go through the API."""
    blob = json.dumps(fixture("analysis.json"), ensure_ascii=False).replace("'", "''")
    L.sql(f"UPDATE team_sessions SET data = data || jsonb_build_object('analysis', "
          f"'{blob}'::jsonb), updated_at = NOW() WHERE id = '{session_id}' "
          f"AND tenant_id = '{TENANT}'")


_MOCK_PY = ("import sys, urllib.request\n"
            "req = urllib.request.Request(sys.argv[1], data=None if sys.argv[2] == 'GET' "
            "else b'{}', method=sys.argv[2], headers={'Content-Type': 'application/json'})\n"
            "print(urllib.request.urlopen(req, timeout=10).read().decode())\n")


def mock(server: str, path: str, method: str = "GET") -> dict:
    """A mock's control route, called FROM the worker pod: the mocks are ClusterIP-only
    and only the worker may egress to them (same reason as golden2-leave.sh)."""
    url = f"http://mcp-mock-{server}.agentos.svc.cluster.local:8000{path}"
    out = subprocess.run(
        ["kubectl", "--context", "kind-agentos", "exec", "deploy/agentos-worker", "-n",
         "agentos", "-c", "worker", "--", "python", "-c", _MOCK_PY, url, method],
        capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"mock {server}{path}: {out.stderr.strip()[:300]}")
    return json.loads(out.stdout)


def teach_session(ctx: dict, tag: str) -> str:
    """Chat → a Dạy việc session carrying the analysis double → propose."""
    http, s, report = ctx["http"], ctx["token"], ctx["report"]
    done = R.kb_chat_done(http, s, "dạy em quy trình onboarding nhân sự mới: lấy danh sách "
                          "từ Inside, tạo tài khoản PPX, HR lead duyệt rồi cập nhật trạng "
                          "thái onboarding", intent_label="teach")
    links = [o["id"] for c in done.get("cards", []) for o in c.get("options", [])
             if o.get("kind") == "link"]
    sid = links[0].rsplit("/", 1)[-1] if links else ""
    report.record(f"{tag} chat 'dạy em …' ⇒ thẻ mở phiên Dạy việc",
                  done.get("intent") == "teach" and sid.startswith("ts_"),
                  f"intent={done.get('intent')} session={sid}")
    seed_analysis(sid)
    return sid


def spec_of(ctx: dict, sid: str, skill_id: str) -> dict:
    body = R.must(ctx["http"].get(f"/teach/{sid}/skills/{skill_id}/spec",
                                  headers=ctx["token"].headers), f"spec {skill_id}")["data"]
    return body.get("spec", body)


def first_op(spec: dict) -> dict:
    return (spec.get("operations") or [{}])[0]


def activate(ctx: dict, sid: str, tag: str):
    return ctx["http"].post(f"/teach/{sid}/activate", headers=ctx["token"].headers, json={
        "worker_id": WORKER_ID, "schedule_mode": "manual",
        "workflow_name": f"{PREFIX}{tag}-{int(time.time())}"})


# ── scenarios ────────────────────────────────────────────────────────────────

async def scenario_admin(ctx: dict, report: L.Report) -> None:
    L.step("A — admin: làm mới danh mục từ cổng MCP, cho phép công cụ mới, reset mock")
    http, admin = ctx["http"], ctx["admin"]
    refreshed = R.must(http.post("/admin/mcp/refresh", headers=admin.headers,
                                 json={"tenant_id": TENANT}), "admin refresh")
    upserted = set(refreshed.get("upserted") or [])
    report.record("A-1 làm mới danh mục ⇒ mcp:inside.new_hires + onboarding_update có mặt",
                  {f"mcp:inside.{t}" for t in NEW_TOOLS} <= upserted,
                  f"seen={refreshed.get('seen')} skipped={refreshed.get('skipped')}")
    servers = R.must(http.get(f"/admin/mcp/servers?tenant_id={TENANT}",
                              headers=admin.headers), "list servers")["servers"]
    inside = next(s for s in servers if s["server_key"] == "inside")
    labels = {t["tool_name"]: (t["effects"], t["delegation_level"]) for t in inside["tools"]}
    current = inside.get("allow_tools")
    known = [t["tool_name"] for t in inside["tools"] if t.get("enabled", True)]
    wanted = sorted(set(known if current is None else current) | set(NEW_TOOLS))
    allowed = R.must(http.put("/admin/mcp/servers/inside/allow-tools", headers=admin.headers,
                              json={"tenant_id": TENANT, "tools": wanted,
                                    "reason": f"{PREFIX}lane: cho phép công cụ onboarding"}),
                     "allow tools")
    report.record("A-2 cho phép new_hires + onboarding_update cho fptshop (đọc L0 · ghi L3)",
                  set(NEW_TOOLS) <= set(allowed.get("allow_tools") or [])
                  and labels.get("new_hires", ("",))[0] == "read"
                  and labels.get("onboarding_update") == ("write", "L3"),
                  f"allow={allowed.get('allow_tools')} labels={labels}")
    for server in ("inside", "ssc"):
        mock(server, "/__reset", "POST")
    stats = mock("inside", "/__stats")
    report.record("A-3 reset mock ⇒ bộ đếm về 0, không chế độ fixture nào",
                  not stats.get("calls") and not stats.get("modes"), json.dumps(stats))


async def scenario_teach(ctx: dict, report: L.Report) -> None:
    L.step("T — dạy bằng chat, đề xuất, gắn bản ghi PPX, (N) chặn khi thiếu duyệt, kích hoạt")
    http, s = ctx["http"], ctx["token"]
    sid = teach_session(ctx, "T-1")
    ctx["session"] = sid
    cards = R.must(http.post(f"/teach/{sid}/propose", headers=s.headers),
                   "propose")["data"]["skills"]
    ids = [c["id"] for c in cards]
    by_id = {c["id"]: c for c in cards}
    read = [c for c in cards if c.get("skill_type") == "fetch"
            and (c.get("config_draft") or {}).get("tool") == "mcp:inside.new_hires"]
    act = [c for c in cards if (c.get("config_draft") or {}).get("access_method")
           == "device_recording"]
    write = [c for c in cards if (c.get("config_draft") or {}).get("tool")
             == "mcp:inside.onboarding_update"]
    ok = len(read) == 1 and len(act) == 1 and len(write) == 1 \
        and "gate_0_approval" in by_id and "notify_0" in by_id
    report.record("T-2 đề xuất: đọc (mcp) + duyệt + bước máy PPX + ghi (mcp) + báo", ok,
                  " → ".join(ids))
    if not ok:
        raise RuntimeError("proposal shape wrong — nothing downstream can be graded")
    read_id, act_id, write_id = read[0]["id"], act[0]["id"], write[0]["id"]
    ctx["steps"] = {"read": read_id, "approval": "gate_0_approval", "act": act_id,
                    "write": write_id, "notify": "notify_0"}
    order = [ids.index(i) for i in (read_id, "gate_0_approval", act_id, write_id, "notify_0")]
    report.record("T-2 thứ tự: đọc → duyệt → ghi → báo", order == sorted(order), str(order))

    read_op = first_op(spec_of(ctx, sid, read_id))
    rp = read_op.get("params") or {}
    report.record("T-2 bước đọc: op fetch(source=mcp, server=inside, tool=new_hires), "
                  "from/to là đầu vào lúc chạy",
                  read_op.get("kind") == "fetch" and rp.get("source") == "mcp"
                  and rp.get("server") == "inside" and rp.get("tool") == "new_hires"
                  and (rp.get("arguments") or {}).get("from") == "{{runtime.from}}"
                  and (rp.get("arguments") or {}).get("to") == "{{runtime.to}}",
                  json.dumps(read_op, ensure_ascii=False)[:300])
    act_op = first_op(spec_of(ctx, sid, act_id))
    ap = act_op.get("params") or {}
    report.record("T-2 bước PPX: action/tool_call(source=recording, device_recording, "
                  "rec_pending_<skill_id>), tham số động từ bước đọc",
                  act_id.startswith("act_") and act[0].get("skill_type") == "action"
                  and act_op.get("kind") == "tool_call" and ap.get("source") == "recording"
                  and ap.get("access_method") == "device_recording"
                  and ap.get("recording_id") == f"rec_pending_{act_id}"
                  and (ap.get("dynamic_params") or {}).get("full_name")
                  == f"${{{read_id}.next.full_name}}"
                  and act[0]["config_draft"].get("step_key") == act_id,
                  json.dumps(act_op, ensure_ascii=False)[:300])
    write_op = first_op(spec_of(ctx, sid, write_id))
    wp = write_op.get("params") or {}
    report.record("T-2 bước ghi: action/tool_call(server=inside, tool=onboarding_update), "
                  "thẻ 'ghi'; employee_id là đầu vào lúc chạy, status cố định",
                  write_id.startswith("write_onboarding_update_")
                  and write_op.get("kind") == "tool_call" and wp.get("server") == "inside"
                  and wp.get("tool") == "onboarding_update"
                  and (wp.get("arguments") or {}).get("employee_id")
                  == "{{runtime.employee_id}}"
                  and (wp.get("arguments") or {}).get("status") == "account_created"
                  and write[0]["config_draft"].get("tool_effects") == "write",
                  json.dumps(write_op, ensure_ascii=False)[:300])

    rec = fixture("recording.json")
    saved = R.must(http.post("/devices/recordings", headers=s.headers, json={
        "steps": rec["steps"], "teach_session_id": sid, "step_key": act_id,
        "name": rec["name"], "target_url": rec["target_url"], "effect": rec["effect"]}),
        "save PPX recording")
    bound = R.must(http.get(f"/devices/recordings/sessions/{sid}", headers=s.headers),
                   "list bindings")["steps"]
    binding = {b["step_key"]: b["recording_id"] for b in bound}
    effects = {b["step_key"]: b.get("effect") for b in bound}
    report.record("T-3 bản ghi PPX (điền form + read_text account_id) gắn vào bước máy, "
                  "phân loại 'ghi' (TD-0674)",
                  binding.get(act_id) == saved.get("recording_id")
                  and effects.get(act_id) == "write", json.dumps([binding, effects]))
    ctx["recording_id"] = saved.get("recording_id")

    if "N" in ctx["chosen"]:
        await scenario_negative(ctx, report)

    # TD-1925: activate needs a fresh passing "Chạy thử bước này" of the machine step — the
    # test stops before the submit (write recording), so nothing is created on PPX.
    machine = L.Machine(display_name=f"{PREFIX}may")
    machine.link(http, s, username=USER)
    await machine.connect()
    ctx["machine"] = machine
    tested = await L.step_test(http, s, machine, teach_session_id=sid, step_key=act_id,
                               recording_id=ctx["recording_id"],
                               sample={"full_name": "Nguyễn Văn E2E", "department": "IT"})
    report.record("T-3 chạy thử bước PPX trên máy ⇒ đạt, dừng trước nút gửi",
                  tested.get("verdict") == "pass",
                  f"verdict={tested.get('verdict')} reason={tested.get('fail_reason')}")

    answer = activate(ctx, sid, "run")
    body = answer.json() if answer.headers.get("content-type", "").startswith(
        "application/json") else {}
    workflow_id = str((body.get("data") or {}).get("workflow_id") or "")
    report.record("T-4 kích hoạt ⇒ quy trình published", answer.status_code == 200
                  and workflow_id.startswith("wf_"),
                  f"HTTP {answer.status_code} {workflow_id or answer.text[:300]}")
    if not workflow_id:
        raise RuntimeError("activation refused — nothing to run")
    ctx["published"].add(workflow_id)
    ctx["workflow_id"] = workflow_id
    ctx["workflow_name"] = L.sql(f"SELECT name FROM workflows WHERE id = '{workflow_id}'")
    definition = json.loads(L.sql(
        f"SELECT definition_json FROM workflows WHERE id = '{workflow_id}'") or "{}")
    steps = {st["id"]: st for st in definition.get("steps", [])}
    machine = steps.get(act_id) or {}
    # The name the R-13 summary gives this step: the node's task ("Tạo tài khoản PPX"),
    # then the worker's name (the step title) — devices/write_approvals.step_display_name.
    task = next((str((n.get("data") or {}).get("desc") or "").strip()
                 for n in definition.get("nodes", []) if n.get("id") == act_id), "")
    who = str(machine.get("title") or "").strip()
    ctx["step_name"] = f"{task} · {who}" if task and who and who != task else (task or who)
    inputs = machine.get("inputs") or {}
    report.record("T-4 bước PPX biên dịch thành edge_dispatch replay_web (level 3, "
                  "expect result, result.json), KHÔNG chép bước ghi vào định nghĩa",
                  machine.get("activity") == "edge_dispatch"
                  and inputs.get("kind") == "replay_web" and inputs.get("level") == 3
                  and inputs.get("expect") == "result"
                  and inputs.get("filename") == "result.json"
                  and inputs.get("content_type") == "application/json"
                  and inputs.get("recording_id") == ctx["recording_id"]
                  and "steps" not in inputs
                  and (machine.get("device_for") or {}).get("op_kind") == "tool_call"
                  and (machine.get("device_for") or {}).get("skill_type") == "action",
                  json.dumps(machine, ensure_ascii=False)[:400])
    tools = sorted((st.get("inputs") or {}).get("tool", "") for st in steps.values()
                   if st.get("activity") == "mcp_call")
    report.record("T-4 hai bước mcp_call: new_hires (đọc) + onboarding_update (ghi)",
                  tools == sorted(NEW_TOOLS), str(tools))


async def scenario_negative(ctx: dict, report: L.Report) -> None:
    L.step("N — cùng đề xuất nhưng bỏ bước duyệt ⇒ kích hoạt bị chặn (R-5)")
    http, s = ctx["http"], ctx["token"]
    sid = teach_session(ctx, "N-1")
    R.must(http.post(f"/teach/{sid}/propose", headers=s.headers), "propose (copy)")
    removed = http.post(f"/teach/{sid}/graph/operations", headers=s.headers, json={
        "operations": [{"type": "remove_skill", "skill_id": "gate_0_approval",
                        "reconnect": True}]})
    report.record("N-1 bỏ bước duyệt khỏi bản sao đề xuất", removed.status_code == 200,
                  f"HTTP {removed.status_code} {removed.text[:200]}")
    answer = activate(ctx, sid, "no-approval")
    report.record("N-1 kích hoạt bản thiếu duyệt ⇒ 422 nêu ERR_MCP_APPROVAL_REQUIRED",
                  answer.status_code == 422 and APPROVAL_ERROR in answer.text,
                  f"HTTP {answer.status_code} {answer.text[:300]}")
    if answer.status_code == 200:   # a gate regression must not leave a live workflow
        ctx["published"].add(str((answer.json().get("data") or {}).get("workflow_id") or ""))


async def scenario_run(ctx: dict, report: L.Report) -> None:
    L.step("R — chạy trên mock: đọc → chờ duyệt → máy điền PPX → ghi Inside → báo → golden")
    http, s = ctx["http"], ctx["token"]
    machine = ctx["machine"]   # linked in T (the step test ran on it)
    started = R.must(http.post("/runs", headers=s.headers, json={
        "workflow_id": ctx["workflow_id"], "inputs": GOLDEN["run_inputs"]}), "POST /runs")
    run_id = str(started.get("run_id") or started.get("id")
                 or (started.get("data") or {}).get("run_id") or "")
    ctx["published"].add_run(run_id)
    print(f"    {L.DIM}run_id={run_id}{L.RESET}")
    status = await asyncio.to_thread(L.wait_for, lambda: (lambda st: st if st in {
        "awaiting_approval", "failed", "succeeded", "degraded"} else None)(
            L.run_status(run_id)), timeout=180, what="run parks", interval=2)
    calls = mock("inside", "/__stats").get("calls") or {}
    report.record("R-1 đọc new_hires đúng 1 lần, chưa ghi gì, run dừng chờ duyệt",
                  status == "awaiting_approval" and calls == {"inside.new_hires": 1},
                  f"status={status} calls={calls}")

    approver = L.Session(APPROVER, PASSWORD)
    pending = R.must(http.get("/approvals?status=pending", headers=approver.headers),
                     "approvals")
    rows = pending if isinstance(pending, list) else pending.get("items", [])
    approval_id = next((r.get("approval_id") or r.get("id") for r in rows
                        if r.get("run_id") == run_id), None)
    if not approval_id:
        raise RuntimeError(f"no pending approval of {run_id} in {APPROVER}'s inbox")
    decided = http.post(f"/approvals/{approval_id}/decide", headers=approver.headers,
                        json={"status": "approved", "comment": f"{PREFIX}duyệt"})
    report.record(f"R-2 {APPROVER} duyệt phiếu của run", decided.status_code == 200,
                  f"{approval_id} HTTP {decided.status_code} {decided.text[:200]}")

    job = None
    while job is None:
        frame = (await machine.expect("job", timeout=240))["job"]
        job = frame if frame.get("run_id") == run_id else None
    payload = job["payload"]
    want = GOLDEN["device_payload"]
    dyn = payload.get("dynamic_params") or {}
    values = [re.sub(r"\$\{(\w+)\}", lambda m: str(dyn.get(m.group(1), m.group(0))),
                     str(st.get("value") or ""))
              for st in payload.get("steps") or [] if st.get("action") == "input"]
    ctx["report_data"]["device_payload"] = {
        "kind": payload.get("kind"), "level": payload.get("level"),
        "result_fields": payload.get("result_fields"), "input_values": values}
    report.record("R-2 MỘT job replay_web: level 3, result_fields=[account_id], ô nhập "
                  "điền họ tên + phòng ban của nhân sự mới từ bước đọc",
                  ctx["report_data"]["device_payload"] == want,
                  json.dumps(ctx["report_data"]["device_payload"], ensure_ascii=False))
    if not await W.confirm_first_run(ctx, report, run_id, job):
        raise RuntimeError("C-1: the form was not submitted — nothing downstream to grade")
    report.record("R-3 máy tải JSON kết quả lên khoá đã ký và báo succeeded", True,
                  payload["upload"]["object_key"])

    final = await asyncio.to_thread(R.wait_terminal, run_id, 240)
    calls = mock("inside", "/__stats").get("calls") or {}
    report.record("R-4 onboarding_update đúng 1 lần, run kết thúc succeeded",
                  final == "succeeded" and calls.get("inside.onboarding_update") == 1,
                  f"status={final} calls={calls}")
    await asyncio.to_thread(golden_check, ctx, report, run_id)


def golden_check(ctx: dict, report: L.Report, run_id: str) -> None:
    """G-1: the run report, field by field, against the golden."""
    steps, data = ctx["steps"], ctx["report_data"]
    rows = L.sql(f"SELECT step_id||'|'||status FROM run_steps WHERE run_id='{run_id}'")
    statuses = dict(line.split("|", 1) for line in rows.splitlines() if "|" in line)

    def out(step: str, key: str) -> str:
        return L.sql(f"SELECT coalesce(outputs_json->>'{key}','') FROM run_steps "
                     f"WHERE run_id='{run_id}' AND step_id='{step}'")

    write_req = json.loads(L.sql(
        "SELECT coalesce(request_redacted::text,'{}') FROM tool_invocations WHERE "
        f"run_id='{run_id}' AND tool_name='onboarding_update' LIMIT 1") or "{}")
    data.update({
        "run_status": L.run_status(run_id),
        "steps": {sid: statuses.get(sid, "<missing>") for sid in GOLDEN["steps"]},
        "mock_calls": {srv: mock(srv, "/__stats").get("calls") or {}
                       for srv in ("inside", "ssc")},
        "edge_jobs": int(L.sql(f"SELECT count(*) FROM edge_jobs WHERE run_id='{run_id}'")
                         or 0),
        "action_output": {"account_id": out(steps["act"], "account_id")},
        "onboarding_update": {
            "request": {k: write_req.get(k) for k in GOLDEN["onboarding_update"]["request"]},
            "output": {"updated": out(steps["write"], "updated") == "true",
                       "employee_id": out(steps["write"], "employee_id"),
                       "status": out(steps["write"], "status")}},
    })
    for key, want in GOLDEN.items():
        if key.startswith("_") or key in {"run_inputs", "uploaded_result"}:
            continue
        got = data.get(key)
        if key == "steps":
            ok = all(got.get(k) in (v if isinstance(v, list) else [v]) for k, v in want.items())
        elif key == "onboarding_update":
            ok = got == {k: want[k] for k in ("request", "output")}
        else:
            ok = got == want
        report.record(f"G-1 golden · {key}", ok,
                      f"got={json.dumps(got, ensure_ascii=False)} "
                      f"want={json.dumps(want, ensure_ascii=False)}"[:400])


SCENARIOS = [("A", scenario_admin), ("T", scenario_teach), ("R", scenario_run),
             *W.SCENARIOS]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", default=[],
                        help="N (missing-approval gate), R (run 1 + C-1 + golden), and "
                             "the R-13 runs X, S, I, V (each needs R; I needs S, V needs I); "
                             "A and T always run")
    args = parser.parse_args()
    L._assert_sandbox()
    print(f"{L.DIM}ingress {L.BASE} · realm {L.REALM} · user {USER} · "
          f"approver {APPROVER} · admin {ADMIN}{L.RESET}")
    report = L.Report()
    ctx: dict = {"http": L._client(), "token": L.Session(USER, PASSWORD),
                 "admin": L.Session(ADMIN, PASSWORD), "report": report, "report_data": {},
                 "chosen": set(args.only) if args.only else {"N", "R", "X", "S", "I", "V"},
                 "user": USER, "password": PASSWORD,
                 "approver": L.Session(APPROVER, PASSWORD), "mock": mock, "golden": GOLDEN,
                 "fixtures": {"recording": fixture("recording.json")}, "evidence": {}}
    ctx["published"] = T.Published(ctx["http"], ctx["token"], reason=f"{PREFIX}lane artefact")
    swept, errors = T.retire_leftovers(ctx["http"], ctx["token"], USER, q=PREFIX,
                                       match=lambda name: name.startswith(PREFIX),
                                       reason=f"{PREFIX}leftover")
    print(f"{L.DIM}teardown sweep: retired {len(swept)} leftover(s){L.RESET}"
          + (f" {L.RED}errors: {errors}{L.RESET}" if errors else ""))
    chosen = [(n, f) for n, f in SCENARIOS if n in {"A", "T"} or n in ctx["chosen"]]
    try:
        for name, scenario in chosen:
            try:
                await scenario(ctx, report)
            except Exception as exc:  # noqa: BLE001 — one scenario must not hide the rest
                report.record(f"{name} chạy tới cuối", False, f"{type(exc).__name__}: {exc}")
                if name in {"A", "T"}:
                    break
    finally:
        errors = ctx["published"].retire_all()
        report.record("teardown: mọi quy trình lane đã publish đều được thu hồi",
                      not errors, f"{len(ctx['published'].ids)} id; {errors or 'ok'}")
        machine = ctx.get("machine")
        if machine is not None:
            await machine.close()
            ctx["http"].patch(f"/devices/{machine.device_id}", headers=ctx["token"].headers,
                              json={"status": "revoked", "reason": f"{PREFIX}xong"})
    print(f"\n{'─' * 70}")
    for tag, ids in ctx["evidence"].items():
        print(f"{L.DIM}evidence {tag}: {json.dumps(ids)}{L.RESET}")
    failed = report.failed
    colour = L.RED if failed else L.GREEN
    print(f"{colour}{len(report.rows) - len(failed)}/{len(report.rows)} checks passed{L.RESET}")
    for row in failed:
        print(f"  {L.RED}FAIL{L.RESET} {row.name} — {row.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
