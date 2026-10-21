#!/usr/bin/env python3
"""mcp_onboarding_confirm.py — R-13 scenarios of the ``mcp_onboarding`` lane.

Spec ``docs/specs/mcp-enablement.html`` R-13 / T-15 / §Verification "R-13". The machine
is the simulated Cowork host of ``device_e2e_lib`` that ENFORCES its pack
(``device_e2e_policy``): the PPX submit is L3 above the pack's L2, so it runs only in
confirm mode — fill, stop before "Tạo tài khoản", ask, and submit only on a reference
that verified on the machine.

| id  | run | What it proves |
|-----|-----|----------------|
| C-1 | 1 | the machine pauses and asks; the owner sees exactly the summary (API + a real browser on /approvals); Xác nhận ⇒ valid manual ref ⇒ submit ⇒ run succeeds (R/G rows still apply) |
| X-1 | 2 | Huỷ ⇒ ``rejected`` ⇒ job degraded ``write_not_confirmed`` ⇒ step stops, nothing uploaded, ``onboarding_update`` not called again |
| S-1 | 3 | Xác nhận with "Tự duyệt các lần sau" (browser) ⇒ submit; one active standing approval |
| S-2 | 4 | answered at once (no pending row), ref mode ``standing``; row ``auto_approved`` WITH the summary; the host rejects a tampered copy |
| I-1 | 5 | the bound recording's form is edited through the Portal's API ⇒ asked again; the standing row is ``invalidated``; confirmed with standing again |
| V-1 | 6 | the standing approval is revoked on /devices (browser) ⇒ asked again; cancelled |

Each run is approved at the HR-lead gate by the approver first, as in R.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import device_e2e_lib as L
import device_e2e_policy as P
import device_recon_e2e as R

UI_DIR = Path(__file__).resolve().parents[2] / "services" / "ui-v2"
PW_PROJECT = "mcp-write-confirm"
#: Where the e2e-local runner finds Node (same default as ``scripts/e2e-local.sh``).
NODE_BIN = os.environ.get("E2E_NODE_BIN", str(Path.home() / ".nvm/versions/node/v20.20.2/bin"))  # guardrail-ignore: standalone E2E CLI, runs outside the app (no Settings import) — TD-0366
PW_BASE_URL = os.environ.get("PLAYWRIGHT_BASE_URL", L.BASE)  # guardrail-ignore: standalone E2E CLI, runs outside the app (no Settings import) — TD-0366
#: A field relabelled through the Portal's recording edit (I-1): "sửa biểu mẫu".
EDITED_LABEL = "Họ và tên đầy đủ"


# ── what the person must be shown, derived from the FIXTURES (not the server) ──

def expected_summary(ctx: dict, *, first_label: str | None = None) -> dict:
    """Workflow name as activated, the step as the Portal titles it, the origin and
    field labels of the recording fixture, the new hire's values from the golden."""
    rec, golden = ctx["fixtures"]["recording"], ctx["golden"]
    parts = urlsplit(rec["target_url"])
    labels = [next(s["value"] for s in st["selectors"] if s["strategy"] == "aria-label")
              for st in rec["steps"] if st["action"] == "input"]
    if first_label:
        labels[0] = first_label
    values = golden["device_payload"]["input_values"]
    return {"workflow_name": ctx["workflow_name"], "step_name": ctx["step_name"],
            "origin": f"{parts.scheme}://{parts.netloc}",
            "fields": [{"label": lab, "value": val} for lab, val in zip(labels, values)]}


def shown(summary: dict) -> dict:
    """The part of a stored/sent summary the person reads (no seq / sensitive flags)."""
    return {"workflow_name": summary.get("workflow_name"),
            "step_name": summary.get("step_name"), "origin": summary.get("origin"),
            "fields": [{"label": f.get("label"), "value": f.get("value")}
                       for f in summary.get("fields") or []]}


def title(ctx: dict) -> str:
    return f"{ctx['workflow_name']} · {ctx['step_name']}"


# ── Portal (owner) through the API ───────────────────────────────────────────

def confirmations(ctx: dict, status: str = "pending") -> list[dict]:
    return R.must(ctx["http"].get(f"/devices/write-confirmations?status={status}",
                                  headers=ctx["token"].headers), "write-confirmations")["items"]


def confirmation_of(ctx: dict, job_id: str) -> dict:
    return next((c for c in confirmations(ctx, "all") if c.get("job_id") == job_id), {})


def standing(ctx: dict, status: str = "all") -> list[dict]:
    wf = ctx["workflow_id"]
    rows = R.must(ctx["http"].get(f"/devices/standing-approvals?status={status}",
                                  headers=ctx["token"].headers), "standing-approvals")["items"]
    return [s for s in rows if s.get("workflow_id") == wf]


def decide(ctx: dict, job_id: str, decision: str, *, standing_too: bool = False) -> dict:
    """Wait for this job's pending ask, then decide it through the Portal's API."""
    row = L.wait_for(lambda: next((c for c in confirmations(ctx) if c["job_id"] == job_id),
                                  None), timeout=60, what=f"pending ask of {job_id}")
    body = {"decision": decision, **({"standing": True} if standing_too else {})}
    return R.must(ctx["http"].post(f"/devices/write-confirmations/{row['confirmation_id']}"
                                   "/decide", headers=ctx["token"].headers, json=body),
                  f"decide {decision}")


def playwright(ctx: dict, action: str, **env: str) -> tuple[bool, str]:
    """The browser half, run while the machine waits (``mcp-write-confirm`` project)."""
    inherited = os.environ.get("PATH", "")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
    path = f"{NODE_BIN}:{inherited}" if Path(NODE_BIN).is_dir() else inherited
    out = subprocess.run(
        ["npx", "playwright", "test", f"--project={PW_PROJECT}", "--reporter=line"],
        cwd=UI_DIR, capture_output=True, text=True, timeout=300,
        env={**os.environ, "PATH": path, "PLAYWRIGHT_BASE_URL": PW_BASE_URL,
             "E2E_WC_ACTION": action, "E2E_WC_USER": ctx["user"],
             "E2E_WC_PASSWORD": ctx["password"], "E2E_WC_TITLE": title(ctx), **env})
    tail = (out.stdout + out.stderr).strip().splitlines()
    passed = out.returncode == 0 and any(" passed" in line for line in tail[-5:])
    return passed, " | ".join(tail[-4:])[:400]


# ── one run up to the machine's job ──────────────────────────────────────────

async def run_to_job(ctx: dict, report: L.Report, tag: str) -> tuple[str, dict]:
    """Start a run, approve the HR-lead gate, take the machine's job. The job must be
    admitted in CONFIRM mode (L3 over the pack's L2 with a valid confirm block)."""
    http, s = ctx["http"], ctx["token"]
    started = R.must(http.post("/runs", headers=s.headers, json={
        "workflow_id": ctx["workflow_id"], "inputs": ctx["golden"]["run_inputs"]}), "POST /runs")
    run_id = str(started.get("run_id") or started.get("id")
                 or (started.get("data") or {}).get("run_id") or "")
    ctx["published"].add_run(run_id)
    print(f"    {L.DIM}{tag} run_id={run_id}{L.RESET}")
    status = await asyncio.to_thread(L.wait_for, lambda: (lambda st: st if st in {
        "awaiting_approval", "failed", "succeeded", "degraded"} else None)(
            L.run_status(run_id)), timeout=180, what="run parks", interval=2)
    if status != "awaiting_approval":
        raise RuntimeError(f"{tag}: run {run_id} did not park on the approval ({status})")
    approver = ctx["approver"]
    rows = R.must(http.get("/approvals?status=pending", headers=approver.headers), "approvals")
    rows = rows if isinstance(rows, list) else rows.get("items", [])
    approval_id = next((r.get("approval_id") or r.get("id") for r in rows
                        if r.get("run_id") == run_id), None)
    if not approval_id:
        raise RuntimeError(f"{tag}: no pending approval of {run_id}")
    R.must(http.post(f"/approvals/{approval_id}/decide", headers=approver.headers,
                     json={"status": "approved", "comment": f"{tag} duyệt"}), "approve gate")
    machine, job = ctx["machine"], None
    while job is None:
        frame = (await machine.expect("job", timeout=240))["job"]
        job = frame if frame.get("run_id") == run_id else None
    return run_id, job


def confirm_of(ctx: dict, job: dict) -> P.Confirm | None:
    return ctx["machine"].confirm_jobs.get(job["job_id"])


async def submit(ctx: dict, job: dict) -> None:
    """Approved and verified: submit the form, read the account id back, report."""
    body = json.dumps(ctx["golden"]["uploaded_result"]).encode("utf-8")
    await L.report_job(ctx["machine"], job, status="succeeded",
                       result_ref=L.upload(job, body))


def stopped_on(run_id: str, step_id: str, reason: str) -> tuple[bool, str]:
    """Job degraded with the reason, nothing uploaded, the step not succeeded, the run
    terminal and not succeeded."""
    final = R.wait_terminal(run_id, timeout=240)
    row = L.sql(f"SELECT status||'|'||coalesce(degrade_reason,'')||'|'||"
                f"(result_ref IS NULL)::text FROM edge_jobs WHERE run_id='{run_id}'")
    step = L.sql(f"SELECT status||'|'||coalesce(error,'') FROM run_steps "
                 f"WHERE run_id='{run_id}' AND step_id='{step_id}'")
    ok = (row == f"degraded|{reason}|true" and final != "succeeded"
          and not step.startswith("succeeded") and reason in step)
    return ok, f"run={final} job={row} step={step[:200]}"


# ── C-1: run 1 (the R scenario's machine half) ───────────────────────────────

async def confirm_first_run(ctx: dict, report: L.Report, run_id: str, job: dict) -> bool:
    """C-1 on the run R started. Returns True when the form was submitted (the caller
    then grades R-3/R-4/G-1)."""
    want = expected_summary(ctx)
    confirm = confirm_of(ctx, job)
    report.record("C-1 máy nhận job L3 ở chế độ xác nhận (trần pack L2, khối confirm hợp lệ)",
                  confirm is not None and ctx["machine"].pack is not None
                  and ctx["machine"].pack.get("max_level") == 2
                  and job["payload"].get("level") == 3,
                  f"pack max_level={(ctx['machine'].pack or {}).get('max_level')} "
                  f"confirm={'yes' if confirm else 'no'}")
    if confirm is None:
        return False
    bare = {**job, "payload": {k: v for k, v in job["payload"].items() if k != "confirm"}}
    forged = {**job, "payload": {**job["payload"], "confirm": {
        **job["payload"]["confirm"], "summary": {**confirm.summary, "fields": []}}}}
    report.record("C-1 cùng job mà thiếu confirm, hoặc tóm tắt bị sửa ⇒ máy từ chối "
                  "level_exceeded",
                  P.decide(ctx["machine"].pack, bare).reason == P.LEVEL_EXCEEDED
                  and P.decide(ctx["machine"].pack, forged).reason == P.LEVEL_EXCEEDED)
    seen: dict = {}

    def owner_checks_and_confirms() -> None:
        rows = L.wait_for(lambda: [c for c in confirmations(ctx) if c["job_id"] == job["job_id"]],
                          timeout=60, what="pending ask")
        seen["api"] = rows
        seen["pw"] = playwright(ctx, "confirm", E2E_WC_ORIGIN=want["origin"],
                                E2E_WC_FIELDS=json.dumps([[f["label"], f["value"]]
                                                          for f in want["fields"]],
                                                         ensure_ascii=False))

    outcome = await P.run_confirm(ctx["machine"], job, confirm,
                                  while_waiting=owner_checks_and_confirms)
    rows = seen.get("api") or []
    report.record("C-1 máy dừng và hỏi: đúng 1 yêu cầu chờ của chủ máy, tóm tắt = quy trình · "
                  "bước · trang · nhãn ô + giá trị của nhân sự mới",
                  outcome.pending_seen and len(rows) == 1
                  and shown(rows[0].get("summary") or {}) == want,
                  json.dumps(shown((rows or [{}])[0].get("summary") or {}),
                             ensure_ascii=False)[:400])
    ok, detail = seen.get("pw") or (False, "playwright not run")
    report.record("C-1 trình duyệt thật (chủ máy) /approvals: thấy đủ tóm tắt, bấm Xác nhận "
                  "(không tự duyệt)", ok, detail)
    ref = (outcome.result or {}).get("approval_ref") or {}
    report.record("C-1 máy nhận tham chiếu manual, tự kiểm chữ ký + ràng buộc ⇒ được gửi",
                  outcome.status == "approved" and ref.get("mode") == "manual",
                  f"{outcome.status} {outcome.reason} {outcome.detail} "
                  f"approval_id={ref.get('approval_id')}")
    if outcome.status != "approved":
        return False
    await submit(ctx, job)
    row = confirmation_of(ctx, job["job_id"])
    ctx["evidence"]["C-1"] = {"run_id": run_id, "confirmation_id": row.get("confirmation_id")}
    report.record("C-1 dòng xác nhận = confirmed / manual, không tạo tự duyệt",
                  row.get("status") == "confirmed" and row.get("mode") == "manual"
                  and not standing(ctx, "active"),
                  f"{row.get('confirmation_id')} {row.get('status')}/{row.get('mode')}")
    return True


# ── X / S / I / V: runs 2–6 ──────────────────────────────────────────────────

async def scenario_cancel(ctx: dict, report: L.Report) -> None:
    L.step("X — Huỷ ⇒ máy không gửi, bước dừng write_not_confirmed")
    before = inside_calls(ctx)
    run_id, job = await run_to_job(ctx, report, "X-1")
    outcome = await P.run_confirm(ctx["machine"], job, confirm_of(ctx, job),
                                  while_waiting=lambda: decide(ctx, job["job_id"], "cancel"))
    report.record("X-1 Huỷ ⇒ approval_result rejected ⇒ máy báo degraded write_not_confirmed",
                  outcome.pending_seen and outcome.reason == P.WRITE_NOT_CONFIRMED
                  and (outcome.result or {}).get("decision") == "rejected",
                  f"{outcome.status} {outcome.reason} result={outcome.result}"[:300])
    ok, detail = await asyncio.to_thread(stopped_on, run_id, ctx["steps"]["act"],
                                         P.WRITE_NOT_CONFIRMED)
    after = inside_calls(ctx)
    report.record("X-1 bước dừng nêu write_not_confirmed, run không succeeded, không tải kết "
                  "quả, onboarding_update KHÔNG được gọi thêm",
                  ok and after.get("inside.onboarding_update") == before.get(
                      "inside.onboarding_update"), f"{detail} calls={after}")
    row = confirmation_of(ctx, job["job_id"])
    ctx["evidence"]["X-1"] = {"run_id": run_id, "confirmation_id": row.get("confirmation_id")}
    report.record("X-1 dòng xác nhận = cancelled", row.get("status") == "cancelled",
                  f"{row.get('confirmation_id')} {row.get('status')}")


async def confirmed_run(ctx: dict, report: L.Report, tag: str, *, browser: bool,
                        first_label: str | None = None) -> tuple[str, dict, P.ConfirmOutcome]:
    """A run whose ask is confirmed WITH "Tự duyệt các lần sau" (browser or API)."""
    run_id, job = await run_to_job(ctx, report, tag)
    want = expected_summary(ctx, first_label=first_label)
    seen: dict = {}

    def owner() -> None:
        if browser:
            seen["pw"] = playwright(ctx, "confirm", E2E_WC_STANDING="1",
                                    E2E_WC_ORIGIN=want["origin"],
                                    E2E_WC_FIELDS=json.dumps([[f["label"], f["value"]]
                                                              for f in want["fields"]],
                                                             ensure_ascii=False))
        else:
            seen["row"] = decide(ctx, job["job_id"], "confirm", standing_too=True)

    outcome = await P.run_confirm(ctx["machine"], job, confirm_of(ctx, job), while_waiting=owner)
    if browser:
        ok, detail = seen.get("pw") or (False, "playwright not run")
        report.record(f"{tag} trình duyệt thật: tick 'Tự duyệt các lần sau' + Xác nhận", ok,
                      detail)
    report.record(f"{tag} tóm tắt gửi lên = biểu mẫu máy điền",
                  shown(confirm_of(ctx, job).summary) == want,
                  json.dumps(shown(confirm_of(ctx, job).summary), ensure_ascii=False)[:300])
    if outcome.status == "approved":
        await submit(ctx, job)
    final = await asyncio.to_thread(R.wait_terminal, run_id, 240)
    active = standing(ctx, "active")
    report.record(f"{tag} hỏi (pending) ⇒ xác nhận + tự duyệt ⇒ gửi, run succeeded, đúng 1 tự "
                  "duyệt active", outcome.pending_seen and outcome.status == "approved"
                  and final == "succeeded" and len(active) == 1,
                  f"{outcome.status} {outcome.reason} run={final} active="
                  f"{[a['standing_id'] for a in active]}")
    row = confirmation_of(ctx, job["job_id"])
    ctx["evidence"][tag] = {"run_id": run_id, "confirmation_id": row.get("confirmation_id"),
                            "standing_id": (active or [{}])[0].get("standing_id")}
    return run_id, job, outcome


async def scenario_standing(ctx: dict, report: L.Report) -> None:
    L.step("S — tự duyệt: lần này xác nhận + tick, lần sau tự gửi, tóm tắt vẫn lưu")
    await confirmed_run(ctx, report, "S-1", browser=True)
    standing_id = ctx["evidence"]["S-1"]["standing_id"]
    run_id, job = await run_to_job(ctx, report, "S-2")
    outcome = await P.run_confirm(ctx["machine"], job, confirm_of(ctx, job))
    ref = (outcome.result or {}).get("approval_ref") or {}
    report.record("S-2 trả lời NGAY (không có phiếu chờ), approved, tham chiếu mode=standing "
                  "của đúng tự duyệt đó",
                  not outcome.pending_seen and outcome.status == "approved"
                  and ref.get("mode") == "standing" and ref.get("standing_id") == standing_id,
                  f"{outcome.status} {outcome.reason} {outcome.detail} mode={ref.get('mode')}")
    machine = ctx["machine"]
    binding = P.binding_for(job, machine.device_id, confirm_of(ctx, job))
    tampered = {**ref, "summary_hash": "0" * 64}
    other_job = {**binding, "job_id": "ej_" + "0" * 16}
    report.record("S-2 máy từ chối bản sao bị sửa (summary_hash đổi ⇒ sai chữ ký) và tham "
                  "chiếu đúng chữ ký nhưng gắn job khác",
                  P.verify_ref(ref, public_key_b64=machine.server_pubkey, binding=binding) is None
                  and P.verify_ref(tampered, public_key_b64=machine.server_pubkey,
                                   binding=binding) == "ref_signature"
                  and P.verify_ref(ref, public_key_b64=machine.server_pubkey,
                                   binding=other_job) == "ref_other_job")
    if outcome.status == "approved":
        await submit(ctx, job)
    final = await asyncio.to_thread(R.wait_terminal, run_id, 240)
    row = confirmation_of(ctx, job["job_id"])
    report.record("S-2 dòng auto_approved CÓ lưu tóm tắt, run succeeded",
                  row.get("status") == "auto_approved" and row.get("mode") == "standing"
                  and row.get("standing_id") == standing_id
                  and shown(row.get("summary") or {}) == expected_summary(ctx)
                  and final == "succeeded",
                  f"{row.get('confirmation_id')} {row.get('status')}/{row.get('mode')} run={final}")
    ctx["evidence"]["S-2"] = {"run_id": run_id, "confirmation_id": row.get("confirmation_id"),
                              "standing_id": standing_id}


def edit_form(ctx: dict) -> tuple[bool, str]:
    """"Sửa biểu mẫu" through the Portal's own recording edit
    (``PUT /v2/setup/skills/{key}/recordings/{id}``, ``api.ts::saveRecordingSteps``):
    relabel the first field. No re-publish."""
    rec_id = ctx["recording_id"]
    owner = L.sql(f"SELECT coalesce(skill_id, source_key) FROM skill_recordings "
                  f"WHERE id='{rec_id}'")
    steps = json.loads(L.sql(f"SELECT recorded_steps::text FROM skill_recordings "
                             f"WHERE id='{rec_id}'") or "[]")
    for step in steps:
        if step.get("action") == "input":
            step["description_user"] = EDITED_LABEL
            break
    answer = ctx["http"].put(f"/v2/setup/skills/{owner}/recordings/{rec_id}",
                             headers=ctx["token"].headers, json={"recorded_steps": steps})
    data = (answer.json().get("data") or {}) if answer.status_code == 200 else {}
    return (answer.status_code == 200 and data.get("recording_id") == rec_id,
            f"HTTP {answer.status_code} {answer.text[:200]}")


async def scenario_invalidate(ctx: dict, report: L.Report) -> None:
    L.step("I — sửa biểu mẫu ⇒ tự duyệt mất hiệu lực, máy hỏi lại")
    old = ctx["evidence"].get("S-1", {}).get("standing_id")
    ok, detail = edit_form(ctx)
    report.record("I-1 sửa biểu mẫu (đổi nhãn ô đầu) qua API sửa bản ghi của Portal", ok, detail)
    await confirmed_run(ctx, report, "I-1", browser=False, first_label=EDITED_LABEL)
    rows = {s["standing_id"]: s for s in standing(ctx)}
    report.record("I-1 tự duyệt cũ chuyển invalidated (workflow_changed), tự duyệt mới active",
                  (rows.get(old) or {}).get("status") == "invalidated"
                  and (rows.get(old) or {}).get("end_reason") == "workflow_changed"
                  and ctx["evidence"]["I-1"]["standing_id"] not in (None, old),
                  json.dumps({k: (v["status"], v.get("end_reason")) for k, v in rows.items()}))


async def scenario_revoke(ctx: dict, report: L.Report) -> None:
    L.step("V — thu hồi tự duyệt trên /devices ⇒ máy hỏi lại")
    standing_id = ctx["evidence"].get("I-1", {}).get("standing_id")
    ok, detail = await asyncio.to_thread(playwright, ctx, "revoke")
    row = next((s for s in standing(ctx) if s["standing_id"] == standing_id), {})
    report.record("V-1 trình duyệt thật /devices: Thu hồi kèm lý do ⇒ revoked",
                  ok and row.get("status") == "revoked", f"{detail} status={row.get('status')}")
    run_id, job = await run_to_job(ctx, report, "V-1")
    outcome = await P.run_confirm(ctx["machine"], job, confirm_of(ctx, job),
                                  while_waiting=lambda: decide(ctx, job["job_id"], "cancel"))
    ok, detail = await asyncio.to_thread(stopped_on, run_id, ctx["steps"]["act"],
                                         P.WRITE_NOT_CONFIRMED)
    report.record("V-1 lần chạy sau hỏi lại (pending), Huỷ ⇒ write_not_confirmed",
                  outcome.pending_seen and outcome.reason == P.WRITE_NOT_CONFIRMED and ok,
                  f"{outcome.reason} {detail}")
    ctx["evidence"]["V-1"] = {"run_id": run_id, "standing_id": standing_id,
                              "confirmation_id": confirmation_of(ctx, job["job_id"]).get(
                                  "confirmation_id")}


def inside_calls(ctx: dict) -> dict:
    return ctx["mock"]("inside", "/__stats").get("calls") or {}


SCENARIOS = [("X", scenario_cancel), ("S", scenario_standing), ("I", scenario_invalidate),
             ("V", scenario_revoke)]
