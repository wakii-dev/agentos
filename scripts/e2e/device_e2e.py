#!/usr/bin/env python3
"""device_e2e.py — E2E 1 for `v3-device-execution`, on the real `kind-agentos`.

Scenarios, each one an outcome from the spec (`docs/specs/v3-device-execution.html`):

| id    | What it proves |
|-------|----------------|
| O-1   | link a machine, the channel comes up, `GET /devices` says `online` |
| O-6g  | a folder grant re-signs and re-publishes the policy pack |
| O-3   | a run with a machine step: job → device → presigned PUT → server step → `succeeded` |
| O-4   | `login_required` parks the step, `/retry` resumes it, nothing finished re-runs |
| O-2d  | machine-off → `awaiting_device`; the machine comes back → it runs |
| O-6a  | reading outside the grant is refused (`grant_miss`), the run does not fail |
| O-6b  | someone else's machine is a 404; another machine's credential cannot open this channel |
| O-8k  | the app dies mid-job: reopening settles it with `host_restarted`, the run does not hang |
| O-8s  | one API restart: three machines come back spread out, revoking one still closes ≤5 s |
| O-1r  | revoke closes the socket within 5 s and a new job is refused |

Transport, identity and infrastructure are all real; see `device_e2e_lib.py` for
exactly what is and is not simulated. Exit code 0 only if every selected
scenario passed.

    python3 scripts/e2e/device_e2e.py [--only O-3 --only O-4] [--keep]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import device_e2e_lib as L  # noqa: E402
import device_e2e_runs as runs  # noqa: E402

CAPS = ["replay_web", "record_web", "file.read"]
GRANTED_DIR = "/tmp/e2e-dev-granted"
FILE_NAME = "e2e-dev-bang-ke.csv"
FILE_BODY = b"ma_hoa_don,so_tien\nHD-e2e-dev-1,1500000\n"


# ── helpers shared by scenarios ──────────────────────────────────────────────

async def drain_job(machine: L.Machine, *, timeout: float = 120.0) -> dict:
    """The next `job` frame of the run the current scenario started — a leased job
    of any other run is skipped (and settled) by `machine.accept_job`."""
    frame = await machine.expect("job", timeout=timeout)
    return frame["job"]


def grant_folder(http, token: str, device_id: str, *, roots: list[str]) -> dict:
    answer = http.put(f"/devices/{device_id}/grants", headers=token.headers,
                      json={"grants": [{"root": r, "mode": "read"} for r in roots],
                            "reason": "e2e-dev scenario"})
    answer.raise_for_status()
    return answer.json()


# ── O-1 ──────────────────────────────────────────────────────────────────────

async def scenario_link(ctx: dict, report: L.Report) -> None:
    L.step("O-1 — liên kết máy, kênh lên, Portal thấy online")
    http, token = ctx["http"], ctx["token"]
    machine = L.Machine(display_name=f"{L.PREFIX}may-1")
    body = machine.link(http, token, username=L.OWNER, requested_caps=CAPS)
    machine.accept_job = ctx["runs"].accept   # only this lane's current run
    ctx["machine"] = machine

    report.record("O-1 enrol trả credential + gateway_url + pubkey ký pack",
                  bool(body.get("device_credential")) and bool(body.get("gateway_url"))
                  and bool(body.get("server_signing_pubkey")),
                  f"device_id={machine.device_id}")
    report.record("O-1 enrol KHÔNG trả khoá riêng của máy",
                  "pubkey_ed25519" not in body and "private" not in json.dumps(body).lower())
    report.record("O-1 capability file.read được cấp",
                  "file.read" in body.get("approved_caps", []),
                  str(body.get("approved_caps")))

    hello = await machine.connect()
    report.record("O-1 handshake challenge→auth→hello qua ingress thật",
                  hello.get("t") == "hello" and bool(hello.get("lease_id")))
    pack = hello.get("policy_pack")
    report.record("O-1 hello mang policy pack ĐÃ KÝ (không có pack ⇒ máy deny mọi job)",
                  isinstance(pack, dict) and bool(pack.get("signature", {}).get("sig")),
                  f"policy_version={pack.get('policy_version') if pack else None}")

    def online() -> bool:
        listed = http.get("/devices", headers=token.headers).json()
        return any(d["device_id"] == machine.device_id and d["online"]
                   for d in listed["items"])

    ok = L.wait_for(online, timeout=30, what="GET /devices online=true")
    report.record("O-1 GET /devices báo online=true (derive từ heartbeat)", bool(ok))


# ── O-6 grant ────────────────────────────────────────────────────────────────

async def scenario_grant(ctx: dict, report: L.Report) -> None:
    L.step("O-6 — cấp quyền thư mục: pack được ký lại và tăng version")
    http, token, machine = ctx["http"], ctx["token"], ctx["machine"]
    before = (machine.pack or {}).get("policy_version")

    acked = grant_folder(http, token, machine.device_id, roots=[GRANTED_DIR])
    report.record("O-6 PUT /devices/{id}/grants trả policy_version mới",
                  acked["policy_version"] > (before or 0),
                  f"{before} → {acked['policy_version']}")
    report.record("O-6 grant có id suy ra từ (root, mode)",
                  bool(acked["grants"][0].get("id")) and
                  acked["grants"][0]["root"] == GRANTED_DIR)
    report.record("O-6 trả applies_on_reconnect (pack đi theo frame hello)",
                  acked["applies_on_reconnect"] is True)

    # Reconnect so this machine actually holds the new pack.
    await machine.close()
    hello = await machine.connect()
    pack = hello.get("policy_pack") or {}
    roots = [g.get("root") for g in pack.get("grants", [])]
    report.record("O-6 máy nhận pack mới sau khi nối lại, có đúng thư mục",
                  roots == [GRANTED_DIR], str(roots))
    ctx["policy_version"] = pack.get("policy_version")


# ── O-3 ──────────────────────────────────────────────────────────────────────

async def scenario_run(ctx: dict, report: L.Report) -> None:
    L.step("O-3 — chạy quy trình có bước máy, tệp lên MinIO, bước server chạy tiếp")
    machine = ctx["machine"]

    run_id = ctx["runs"].start(file_name=FILE_NAME)
    ctx["run_id"] = run_id
    print(f"    {L.DIM}run_id={run_id}{L.RESET}")

    job = await drain_job(machine, timeout=180)
    report.record("O-3 job xuống đúng máy, kind=file_read",
                  job["kind"] == "file_read" and job["device_id"] == machine.device_id,
                  f"job_id={job['job_id']}")
    payload = job["payload"]
    report.record("O-3 job mang grant upload presigned (bytes KHÔNG đi qua kênh)",
                  isinstance(payload.get("upload"), dict)
                  and payload["upload"]["method"] == "PUT",
                  payload.get("upload", {}).get("object_key", ""))
    report.record("O-3 path là TÊN tệp do input quyết định, không phải đường dẫn tuỳ ý",
                  payload.get("path") == FILE_NAME, str(payload.get("path")))

    # What a Cowork host does: read the file inside the granted folder, upload
    # it to the presigned URL, report the reference.
    result_ref = L.upload(job, FILE_BODY)
    await L.report_job(machine, job, status="succeeded", result_ref=result_ref)

    status = L.wait_for(lambda: (L.job_row(run_id).get("status") == "succeeded"
                                 and L.job_row(run_id)),
                        timeout=120, what="edge_jobs.status=succeeded")
    report.record("O-3 edge_jobs về succeeded", bool(status))

    final = L.wait_for(lambda: (L.run_status(run_id)
                                if L.run_status(run_id) in {"succeeded", "failed"}
                                else None),
                       timeout=180, what="run terminal")
    report.record("O-3 run succeeded (bước server đã nhận object_key)",
                  final == "succeeded", f"run status={final}")

    rows = L.sql(f"SELECT count(*) FROM edge_jobs WHERE run_id='{run_id}'")
    report.record("O-3 đúng MỘT dòng edge_jobs cho (run, step)", rows == "1", f"rows={rows}")


# ── O-4 ──────────────────────────────────────────────────────────────────────

async def scenario_login_required(ctx: dict, report: L.Report) -> None:
    L.step("O-4 — cần đăng nhập giữa chừng: chờ, rồi retry, rồi chạy tiếp")
    http, token, machine = ctx["http"], ctx["token"], ctx["machine"]

    run_id = ctx["runs"].start(file_name=FILE_NAME)
    print(f"    {L.DIM}run_id={run_id}{L.RESET}")
    job = await drain_job(machine, timeout=180)

    # The machine says the portal wants a sign-in. The run must NOT fail.
    await L.report_job(machine, job, status="degraded",
                       degrade_reason="login_required")

    parked = L.wait_for(lambda: (L.job_row(run_id).get("status") == "degraded"
                                 and L.job_row(run_id)),
                        timeout=120, what="edge_jobs.status=degraded")
    report.record("O-4 job về degraded/login_required",
                  parked.get("degrade_reason") == "login_required", str(parked))
    report.record("O-4 run KHÔNG fail khi chờ đăng nhập",
                  L.run_status(run_id) not in {"failed", "succeeded"},
                  f"run status={L.run_status(run_id)}")

    waiting = http.get("/devices/jobs/waiting", headers=token.headers).json()
    report.record("O-4 GET /devices/jobs/waiting liệt kê việc đang chờ chính mình",
                  any(item["job_id"] == job["job_id"] for item in waiting["items"]),
                  f"{len(waiting['items'])} item(s)")

    # "Tôi đã đăng nhập" → the same job goes back to the outbox.
    resumed = http.post(f"/devices/jobs/{job['job_id']}/retry",
                        headers=token.headers)
    report.record("O-4 POST /devices/jobs/{id}/retry trả job về queued",
                  resumed.status_code == 200
                  and resumed.json()["status"] in {"queued", "leased", "running"},
                  f"HTTP {resumed.status_code} status={resumed.json().get('status')}")

    again = await drain_job(machine, timeout=180)
    report.record("O-4 retry dùng LẠI đúng job cũ (không fork job thứ hai)",
                  again["job_id"] == job["job_id"],
                  f"{job['job_id']} vs {again['job_id']}")

    await L.report_job(machine, again, status="succeeded",
                       result_ref=L.upload(again, FILE_BODY))
    final = L.wait_for(lambda: (L.run_status(run_id)
                                if L.run_status(run_id) in {"succeeded", "failed"}
                                else None),
                       timeout=180, what="run terminal after retry")
    report.record("O-4 chạy tiếp tới succeeded sau khi đăng nhập lại",
                  final == "succeeded", f"run status={final}")
    rows = L.sql(f"SELECT count(*) FROM edge_jobs WHERE run_id='{run_id}'")
    report.record("O-4 vẫn đúng MỘT dòng edge_jobs cho (run, step) — "
                  "bước đã xong không chạy lại", rows == "1", f"rows={rows}")


# ── machine off ──────────────────────────────────────────────────────────────

async def scenario_machine_off(ctx: dict, report: L.Report) -> None:
    L.step("O-3/O-5 — máy tắt ⇒ awaiting_device; mở máy ⇒ job được lease và chạy")
    http, token, machine = ctx["http"], ctx["token"], ctx["machine"]

    await machine.close()
    L.wait_for(lambda: not any(
        d["device_id"] == machine.device_id and d["online"]
        for d in http.get("/devices", headers=token.headers).json()["items"]),
        timeout=120, what="device offline")

    run_id = ctx["runs"].start(file_name=FILE_NAME)
    print(f"    {L.DIM}run_id={run_id}{L.RESET}")
    queued = L.wait_for(lambda: L.job_row(run_id) or None,
                        timeout=180, what="edge_jobs row while machine is off")
    report.record("máy tắt: job vẫn được tạo và CHỜ (không fail)",
                  queued.get("status") in {"queued", "degraded"}, str(queued))
    report.record("máy tắt: run vẫn đang chạy, không fail",
                  L.run_status(run_id) not in {"failed"},
                  f"run status={L.run_status(run_id)}")

    await machine.connect()
    job = await drain_job(machine, timeout=240)
    report.record("mở máy: job được lease và giao xuống", job["run_id"] == run_id,
                  f"job_id={job['job_id']}")
    await L.report_job(machine, job, status="succeeded",
                       result_ref=L.upload(job, FILE_BODY))
    final = L.wait_for(lambda: (L.run_status(run_id)
                                if L.run_status(run_id) in {"succeeded", "failed"}
                                else None),
                       timeout=180, what="run terminal after device returns")
    report.record("mở máy: run chạy xong", final == "succeeded", f"run status={final}")


# ── O-6 refusals ─────────────────────────────────────────────────────────────

async def scenario_outside_grant(ctx: dict, report: L.Report) -> None:
    L.step("O-6 — đọc ngoài thư mục được cấp bị TỪ CHỐI, run không fail")
    machine = ctx["machine"]

    run_id = ctx["runs"].start(file_name="../../etc/passwd")
    print(f"    {L.DIM}run_id={run_id}{L.RESET}")
    job = await drain_job(machine, timeout=180)

    # The enforcement that matters is on the machine (`enforcer::resolve_in_grant`
    # over the signed pack); this simulated host reports what a real one would.
    await L.report_job(machine, job, status="degraded",
                       degrade_reason="grant_miss")
    parked = L.wait_for(lambda: (L.job_row(run_id).get("status") == "degraded"
                                 and L.job_row(run_id)),
                        timeout=120, what="edge_jobs degraded grant_miss")
    report.record("O-6 ngoài grant ⇒ degraded/grant_miss (không đọc được)",
                  parked.get("degrade_reason") == "grant_miss", str(parked))
    report.record("O-6 run không fail, chờ người xử lý",
                  L.run_status(run_id) not in {"failed", "succeeded"},
                  f"run status={L.run_status(run_id)}")
    # The server minted a key under the step, and the path it asked for was a
    # bare name — the traversal attempt never became a path.
    report.record("O-6 object_key đã được server khử đường dẫn",
                  ".." not in (job["payload"].get("upload", {}).get("object_key", "")),
                  job["payload"].get("upload", {}).get("object_key", ""))


async def scenario_other_person(ctx: dict, report: L.Report) -> None:
    L.step("O-6 — máy của người khác: 404; credential máy A trên máy B: 401")
    http, machine = ctx["http"], ctx["machine"]
    other = L.Session(L.OTHER, L.OTHER_PASSWORD)

    seen = http.get(f"/devices/{machine.device_id}", headers=other.headers)
    report.record("O-6 người khác GET /devices/{id} ⇒ 404 (không phải 403)",
                  seen.status_code == 404, f"HTTP {seen.status_code}")
    patched = http.patch(f"/devices/{machine.device_id}", headers=other.headers,
                         json={"display_name": "e2e-dev cướp máy"})
    report.record("O-6 người khác PATCH /devices/{id} ⇒ 404",
                  patched.status_code == 404, f"HTTP {patched.status_code}")

    # A credential that is validly signed but names another device must not open
    # this channel (`channel.rs:193`, before the upgrade).
    impostor = L.Machine(display_name=f"{L.PREFIX}may-gia-danh")
    impostor.credential = machine.credential          # machine A's credential…
    impostor.device_id = "dev_00000000deadbeef"       # …presented for machine B
    impostor.gateway_url = machine.gateway_url
    refused = ""
    try:
        await impostor.connect()
    except Exception as exc:  # noqa: BLE001 — any refusal is the pass condition
        refused = f"{type(exc).__name__}: {exc}"
    report.record("O-6 credential của máy A trên device_id khác ⇒ bị chặn trước upgrade",
                  impostor.socket is None, refused[:90])


# ── O-8: the fleet comes back spread out ─────────────────────────────────────

async def scenario_reconnect_storm(ctx: dict, report: L.Report) -> None:
    """O-8 (1) — one API restart must not bring every machine back at once.

    Three machines are linked and attached, the API deployment is restarted, and
    each machine waits the delay the Cowork client would wait (`L.jittered_wait`,
    read from `edge.rs`) before dialling again. What is being measured is the
    fleet: the instants they come back must span most of a backoff window rather
    than landing in the same second — and every one of them must get back in.

    The server side of the same promise is checked here too: revoking one machine
    still closes its socket within 5 s while the others stay attached, so the
    spread is not bought by loosening `presence` (the gateway keeps that branch
    fail-closed on purpose — `channel.rs::pump`).
    """
    L.step("O-8 — khởi động lại API: các máy nối lại giãn ra, thu hồi vẫn ≤5 s")
    http, token = ctx["http"], ctx["token"]
    base, ceiling = L.backoff_window()

    fleet = [L.Machine(display_name=f"{L.PREFIX}storm-{n}") for n in range(3)]
    for machine in fleet:
        machine.link(http, token, username=L.OWNER, requested_caps=CAPS)
        await machine.connect()
    report.record("O-8 ba máy giả lập đều gắn kênh trước khi restart",
                  all(m.socket is not None for m in fleet),
                  f"backoff window {base:.0f}–{ceiling:.0f}s")

    L.restart_core_api()

    # Every machine reconnects after its own jittered wait. The waits are
    # computed first so the sleeps overlap the way a real fleet's do.
    waits = [L.jittered_wait(attempt=5) for _ in fleet]
    started = time.monotonic()

    async def come_back(machine: L.Machine, wait: float) -> float:
        await machine.close()
        await asyncio.sleep(wait)
        await machine.connect()
        return time.monotonic() - started

    landed = await asyncio.gather(*(come_back(m, w) for m, w in zip(fleet, waits)))

    report.record("O-8 cả ba máy nối lại được sau khi API khởi động lại",
                  all(m.socket is not None for m in fleet),
                  " · ".join(f"{t:.2f}s" for t in landed))
    spread = max(landed) - min(landed)
    report.record("O-8 thời điểm nối lại KHÔNG cùng 1 giây (giãn theo backoff)",
                  spread > 1.0,
                  f"trải {spread:.2f}s trong cửa sổ {ceiling / 4:.1f}s")
    report.record("O-8 không máy nào quay lại muộn hơn trần backoff",
                  max(landed) <= ceiling + 5.0,
                  f"muộn nhất {max(landed):.2f}s ≤ {ceiling:.0f}s + dự phòng")

    # Revocation keeps its deadline for one machine without disturbing the rest.
    victim = fleet[0]
    revoke_started = time.monotonic()
    revoked = http.patch(f"/devices/{victim.device_id}", headers=token.headers,
                         json={"status": "revoked", "reason": "e2e-dev O-8"})
    closed_in = None
    try:
        while time.monotonic() - revoke_started < 10:
            try:
                await asyncio.wait_for(victim.socket.recv(), timeout=10)
            except asyncio.TimeoutError:
                break
    except Exception:  # noqa: BLE001 — a closed socket is the expected end
        closed_in = time.monotonic() - revoke_started
    if closed_in is None and victim.socket.state.name != "OPEN":
        closed_in = time.monotonic() - revoke_started
    report.record("O-8 thu hồi một máy vẫn đóng kênh ≤5 s (không nới fail-closed)",
                  revoked.status_code == 200 and closed_in is not None
                  and closed_in <= 5.0,
                  f"{closed_in:.2f}s" if closed_in else "không đóng")
    victim.socket = None
    report.record("O-8 hai máy còn lại không bị ảnh hưởng",
                  all(m.socket is not None for m in fleet[1:]))

    for machine in fleet[1:]:
        await machine.close()
        http.patch(f"/devices/{machine.device_id}", headers=token.headers,
                   json={"status": "revoked", "reason": "e2e-dev O-8 dọn dẹp"})


# ── O-8: the app dies mid-job ────────────────────────────────────────────────

async def scenario_crash_mid_job(ctx: dict, report: L.Report) -> None:
    """O-8 (2) — a shift interrupted by a kill ends with a report, not a wait.

    The machine takes a job, acks it, and then the socket disappears with no
    report — which is what killing the app looks like from the server's side.
    Reopening the app is simulated by reconnecting and sending exactly what the
    journal recovery sends (`jobs::aborted(job, HOST_RESTARTED)`): one terminal
    `failed` report naming `host_restarted`.

    This is the **server half** of the T-13 boundary: that the real core, through
    the real ingress, accepts that report for a job it still has `leased` and
    moves the row to a terminal state long before `timeout_at`. The host half —
    that the job really is on disk before the ack, and that reopening really
    sends this — is pinned by the Rust tests in `journal.rs`/`supervisor.rs`.
    """
    L.step("O-8 — app chết giữa job: mở lại ⇒ job có báo cáo cuối, run không treo")
    machine = ctx["machine"]
    if machine.socket is None:
        await machine.connect()

    run_id = ctx["runs"].start(file_name=FILE_NAME)
    frame = await machine.expect("job", timeout=120.0)
    job = frame["job"]
    report.record("O-8 job tới máy", job.get("job_id") is not None,
                  f"job_id={job.get('job_id')} run_id={run_id}")

    # Ack it the way the host does **once the job is on disk**, then vanish with
    # no report — which is what killing the app looks like from here.
    await machine.send({"v": 1, "t": "ack", "seq": frame["seq"],
                        "job_id": job["job_id"]})
    await machine.close()
    row = L.wait_for(lambda: L.job_row(run_id, "status,device_id") or None,
                     timeout=60, what="edge_jobs row after the crash")
    report.record("O-8 trước khi mở lại: job vẫn do máy giữ, chưa có kết quả",
                  row.get("status") in {"leased", "running"}, str(row))

    # "Reopen the app": attach again and send exactly what the journal recovery
    # sends for a job it still owes a report for.
    await machine.connect()
    await L.report_job(machine, job, status="failed", error="host_restarted")

    def terminal_job() -> dict | None:
        current = L.job_row(run_id, "status,error")
        return current if current.get("status") == "failed" else None

    settled = L.wait_for(terminal_job, timeout=60,
                         what="edge_jobs terminal after the recovery report")
    report.record("O-8 job có báo cáo cuối (failed) ngay sau khi mở lại",
                  settled.get("status") == "failed", str(settled))
    report.record("O-8 lý do đọc được là host_restarted, không phải hết giờ",
                  settled.get("error") == "host_restarted",
                  str(settled.get("error")))

    # And the shift itself stops waiting: it leaves `running` well inside the
    # job's own deadline rather than at `timeout_at`.
    def finished_run() -> str | None:
        status = L.run_status(run_id)
        return status if status and status not in {"running", "queued"} else None

    final = L.wait_for(finished_run, timeout=180,
                       what="the run leaving running")
    report.record("O-8 run không treo tới timeout_at", bool(final),
                  f"runs.status={final}")


# ── O-1 revoke ───────────────────────────────────────────────────────────────

async def scenario_revoke(ctx: dict, report: L.Report) -> None:
    L.step("O-1 — thu hồi: socket đóng ≤5 s, job mới bị từ chối")
    http, token, machine = ctx["http"], ctx["token"], ctx["machine"]
    if machine.socket is None:
        await machine.connect()

    started = time.monotonic()
    revoked = http.patch(f"/devices/{machine.device_id}", headers=token.headers,
                         json={"status": "revoked", "reason": "e2e-dev xong việc"})
    report.record("O-1 PATCH status=revoked ⇒ 200 revoked",
                  revoked.status_code == 200
                  and revoked.json()["status"] == "revoked",
                  f"HTTP {revoked.status_code}")

    closed_in = None
    try:
        while time.monotonic() - started < 15:
            try:
                await asyncio.wait_for(machine.socket.recv(), timeout=15)
            except asyncio.TimeoutError:
                break
    except Exception:  # noqa: BLE001 — a closed socket is the expected end
        closed_in = time.monotonic() - started
    if closed_in is None and machine.socket.state.name != "OPEN":
        closed_in = time.monotonic() - started
    report.record("O-1 kênh đóng trong ≤5 s sau thu hồi",
                  closed_in is not None and closed_in <= 5.0,
                  f"{closed_in:.2f}s" if closed_in else "không đóng")
    machine.socket = None

    reconnect_error = ""
    try:
        await machine.connect()
    except Exception as exc:  # noqa: BLE001
        reconnect_error = f"{type(exc).__name__}: {exc}"
    report.record("O-1 máy đã thu hồi không nối lại được",
                  machine.socket is None, reconnect_error[:90])

    run_id = ctx["runs"].start(file_name=FILE_NAME)
    parked = L.wait_for(lambda: L.job_row(run_id) or None,
                        timeout=180, what="edge_jobs row after revoke")
    report.record("O-1 job mới sau thu hồi KHÔNG được giao cho máy đã thu hồi",
                  parked.get("device_id") in {"", None} or parked.get("status") != "running",
                  str(parked))


# ── driver ───────────────────────────────────────────────────────────────────

SCENARIOS = [
    ("O-1", scenario_link),
    ("O-6g", scenario_grant),
    ("O-3", scenario_run),
    ("O-4", scenario_login_required),
    ("O-2d", scenario_machine_off),
    ("O-6a", scenario_outside_grant),
    ("O-6b", scenario_other_person),
    ("O-8k", scenario_crash_mid_job),
    ("O-8s", scenario_reconnect_storm),
    ("O-1r", scenario_revoke),
]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", default=[],
                        help="run just these scenario ids (repeatable)")
    parser.add_argument("--keep", action="store_true",
                        help="do not revoke the machine at the end")
    args = parser.parse_args()

    L._assert_sandbox()
    print(f"{L.DIM}ingress {L.BASE} (dial {L.DIAL}) · realm {L.REALM} · "
          f"user {L.OWNER}{L.RESET}")

    report = L.Report()
    ctx: dict = {"http": L._client(), "token": L.Session(L.OWNER, L.OWNER_PASSWORD)}
    ctx["runs"] = runs.RunLedger(ctx["http"], ctx["token"])
    # An interrupted earlier run leaves its job queued for this user, and the
    # outbox leases oldest-first to any of the user's machines: settle those runs
    # BEFORE the first machine attaches (public cancel route, no DB write).
    settled = ctx["runs"].settle()
    print(f"{L.DIM}lane start: cancelled {len(settled)} leftover run(s) of "
          f"{L.WORKFLOW_ID}{' ' + ', '.join(settled) if settled else ''}{L.RESET}")
    chosen = [(name, fn) for name, fn in SCENARIOS
              if not args.only or name in args.only]
    if args.keep:
        chosen = [(n, f) for n, f in chosen if n != "O-1r"]

    try:
        for name, scenario in chosen:
            try:
                await scenario(ctx, report)
            except Exception as exc:  # noqa: BLE001 — one scenario must not hide the rest
                report.record(f"{name} chạy tới cuối", False,
                              f"{type(exc).__name__}: {exc}")
    finally:
        machine = ctx.get("machine")
        if machine is not None:
            await machine.close()
        # Leave nothing queued for the next run of this lane (O-1r's job by design).
        try:
            left = ctx["runs"].settle()
            print(f"{L.DIM}lane teardown: cancelled {len(left)} live run(s){L.RESET}")
        except Exception as exc:  # noqa: BLE001 — reported as a failed check, not hidden
            report.record("teardown huỷ run còn sống của lane", False,
                          f"{type(exc).__name__}: {exc}")
        if ctx["runs"].skipped:
            print(f"{L.YELLOW}skipped {len(ctx['runs'].skipped)} job(s) not started "
                  f"by this lane: {', '.join(ctx['runs'].skipped)}{L.RESET}")

    print(f"\n{'─' * 70}")
    failed = report.failed
    passed = len(report.rows) - len(failed)
    colour = L.RED if failed else L.GREEN
    print(f"{colour}{passed}/{len(report.rows)} checks passed{L.RESET}")
    for row in failed:
        print(f"  {L.RED}FAIL{L.RESET} {row.name} — {row.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
