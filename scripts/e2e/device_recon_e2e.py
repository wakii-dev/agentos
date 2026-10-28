#!/usr/bin/env python3
"""device_recon_e2e.py — "several machine downloads → union → reconcile", on kind-agentos.

Spec ``docs/specs/tax-reconciliation-onboarding.html`` T-5 (R-4, R-5, R-6, R-7, R-8).
The lane name is generic on purpose (rules §3.2): the shape under test is *N machine
downloads that replay ONE recording with different fixed params, plus one more download,
merged and reconciled* — the tax-portal case is only the fixture.

| id   | What it proves |
|------|----------------|
| T-1  | chat (Portal ``/kb/chat``, label ``teach``) opens a Dạy việc session |
| T-2  | propose composes 4 device steps + merge + reconcile from the analysis |
| T-3  | Cowork-style save binds a recording to a step; ONE recording is attached to 3 steps |
| T-4  | the reconcile rule (key + tolerance) is edited in the spec form, then activate |
| R-1  | a run dispatches 4 ``replay_web`` jobs whose steps come from the recording (R-5) |
| R-2  | one job parks on login (``awaiting_login``), is resumed, nothing re-runs (R-6) |
| R-3  | each machine "downloads" a synthetic xlsx/csv to its presigned key → table (R-7) |
| R-4  | the run report: matched / mismatched / one-side-only counts (R-8) |
| C-1  | a corrupt file fails the run AT that step, nothing downstream runs (R-7) |
| M-1  | a step whose recording does not exist fails with ``recording_missing`` (R-5) |

What is simulated: the Cowork host (download + upload + report) — exactly as
``device_e2e.py`` — and the **analysis** (``fixtures/device_recon/analysis.json`` is
written into the session in place of the model's analysis, a deterministic double so
the lane grades the harness, not a model sample). Everything after that is real: the
ingress, Keycloak, propose, the recording routes, activate + compile, Temporal,
``edge_dispatch``, the gateway channel, MinIO, ``load_download_frame``, merge,
reconcile and the projection read.

    python3 scripts/e2e/device_recon_e2e.py [--only T --only R --only C --only M]

Every row this creates is named ``e2e-recon-*``.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import device_e2e_lib as L  # noqa: E402
import e2e_teardown as T  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "device_recon"
PREFIX = "e2e-recon-"
WORKER_ID = "wk_device_sample_v1"   # a tenant worker any runs.trigger holder may assign
#: A user with NO other linked machine: ``replay_web`` is a default capability, so a
#: real Cowork app paired to the same person (e.g. finance.lead's own Mac on this
#: machine) would lease these jobs too and refuse them (``allowlist_miss``).
USER = os.environ.get("E2E_RECON_USER", "e2e-api-peer")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
PASSWORD = os.environ.get("E2E_RECON_PASSWORD", "demo")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
TENANT = "fptshop"
#: Hand-computed from the fixtures (tolerance 1 000 on ``tien_thue``, key
#: ``so_hoa_don`` trimmed/upper-cased): HD-001…006 match (006 differs by 500, inside
#: the tolerance; " hd-003 " only differs in case/space), HD-007/008 differ by
#: 5 000/2 000, HD-009/010 exist only in the portal files, HD-011/012 only in B.
EXPECTED = {"match": 6, "mismatch": 2, "missing_left": 2, "missing_right": 2}
#: Which fixture a job "downloads", by its fixed param (None = the second system).
FILES = {"MST-E2E-01": ("portal_mst_01.csv", "xlsx"),
         "MST-E2E-02": ("portal_mst_02.csv", "xlsx"),
         "MST-E2E-03": ("portal_mst_03.csv", "csv"),
         None: ("system_b_report.csv", "csv")}
PORTAL_STEPS = [
    {"seq": 0, "action": "navigate", "url": "https://portal.example.test/login"},
    {"seq": 1, "action": "input", "value": "${mst}",
     "selectors": [{"strategy": "aria-label", "value": "Mã số thuế"}]},
    {"seq": 2, "action": "__login_phase_end"},
    {"seq": 3, "action": "click", "selectors": [{"strategy": "text", "value": "Tải về"}]},
]
SYSTEM_B_STEPS = [
    {"seq": 0, "action": "navigate", "url": "https://system-b.example.test/report"},
    {"seq": 1, "action": "click", "selectors": [{"strategy": "text", "value": "Xuất Excel"}]},
]


# ── fixtures ─────────────────────────────────────────────────────────────────

def file_bytes(mst: str | None) -> bytes:
    """The synthetic file a machine 'downloads' for this step (xlsx built from csv)."""
    name, fmt = FILES[mst]
    text = (FIXTURES / name).read_text(encoding="utf-8")
    if fmt == "csv":
        return text.encode("utf-8")
    import csv
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    for row in csv.reader(io.StringIO(text)):
        sheet.append([int(c) if c.isdigit() else c for c in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


#: A workbook signature followed by garbage — what a truncated download looks like.
CORRUPT = b"PK\x03\x04" + b"\x00garbage-not-a-workbook" * 40


def analysis() -> dict:
    data = json.loads((FIXTURES / "analysis.json").read_text(encoding="utf-8"))
    data.pop("_comment", None)
    return data


# ── HTTP helpers ─────────────────────────────────────────────────────────────

def must(answer, what: str) -> dict:
    if answer.status_code >= 400:
        raise RuntimeError(f"{what}: HTTP {answer.status_code} {answer.text[:400]}")
    return answer.json()


def kb_chat_done(http, session: L.Session, message: str, **extra) -> dict:
    """One Portal chat turn (SSE) → the ``done`` frame's data."""
    with http.stream("POST", "/kb/chat", headers=session.headers, timeout=180,
                     json={"message": message, **extra}) as answer:
        if answer.status_code != 200:
            raise RuntimeError(f"/kb/chat HTTP {answer.status_code}")
        event = ""
        for line in answer.iter_lines():
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and event == "done":
                return json.loads(line.split(":", 1)[1])
    raise RuntimeError("/kb/chat ended without a done frame")


def seed_analysis(session_id: str) -> None:
    """The analysis double — the one write that does not go through the API."""
    blob = json.dumps(analysis(), ensure_ascii=False).replace("'", "''")
    L.sql(f"UPDATE team_sessions SET data = data || jsonb_build_object('analysis', "
          f"'{blob}'::jsonb), updated_at = NOW() WHERE id = '{session_id}' "
          f"AND tenant_id = '{TENANT}'")


async def teach_workflow(ctx: dict, report: L.Report, *, record: bool, tag: str,
                         workflow_name: str = "") -> str:
    """Chat → session → propose → (record + attach) → rule edit → activate."""
    http, s = ctx["http"], ctx["token"]
    done = kb_chat_done(http, s, "dạy em quy trình gộp 3 tệp cổng thuế rồi đối soát "
                        "với báo cáo hệ thống B", intent_label="teach")
    links = [o["id"] for c in done.get("cards", []) for o in c.get("options", [])
             if o.get("kind") == "link"]
    sid = links[0].rsplit("/", 1)[-1] if links else ""
    report.record(f"{tag} chat 'dạy em …' ⇒ thẻ mở phiên Dạy việc",
                  done.get("intent") == "teach" and sid.startswith("ts_"),
                  f"intent={done.get('intent')} session={sid}")
    seed_analysis(sid)
    proposal = must(http.post(f"/teach/{sid}/propose", headers=s.headers), "propose")["data"]
    cards = proposal["skills"]
    device = [c for c in cards
              if (c.get("config_draft") or {}).get("access_method") == "device_recording"]
    report.record(f"{tag} propose ⇒ 4 bước máy + gộp + đối soát",
                  len(device) == 4 and any(c["id"].endswith("premerge") for c in cards)
                  and any(c["id"].endswith("reconcile") for c in cards),
                  ", ".join(c["id"] for c in cards))
    keys = {c["config_draft"]["step_key"]: c for c in device}
    portal = sorted(k for k in keys if "mst" in k)
    other = next(k for k in keys if "mst" not in k)

    if record:
        saved = must(http.post("/devices/recordings", headers=s.headers, json={
            "steps": PORTAL_STEPS, "teach_session_id": sid, "step_key": portal[0],
            "name": f"{PREFIX}cong", "target_url": "https://portal.example.test/login",
            # TD-0674: saved already classified `read` (a lookup that fetches a file).
            # Synthetic steps: they carry no `download` step, so the recorder's C-3
            # rule would say `write` — the lane pins the POST body path, not C-3.
            "effect": "read",
        }), "save portal recording")
        for key in portal[1:]:
            must(http.post(f"/devices/recordings/{saved['recording_id']}/attach",
                           headers=s.headers,
                           json={"teach_session_id": sid, "step_key": key}), "attach")
        system_b = must(http.post("/devices/recordings", headers=s.headers, json={
            "steps": SYSTEM_B_STEPS, "teach_session_id": sid, "step_key": other,
            "name": f"{PREFIX}he-thong-b",
            "target_url": "https://system-b.example.test/report"}), "save system-b recording")
        # TD-0674: saved unclassified (⇒ write, would pause); the teacher marks it
        # "Chỉ đọc" in the Teach form (PUT …/effect), so the run never pauses.
        before = {b["recording_id"]: b.get("effect") for b in must(
            http.get(f"/devices/recordings/sessions/{sid}", headers=s.headers),
            "list bindings")["steps"]}
        marked = must(http.put(f"/devices/recordings/{system_b['recording_id']}/effect",
                               headers=s.headers, json={"effect": "read"}), "mark read")
        bound = must(http.get(f"/devices/recordings/sessions/{sid}", headers=s.headers),
                     "list bindings")["steps"]
        report.record(f"{tag} phân loại bản ghi: cổng=read, hệ thống B null → read qua form",
                      before.get(saved["recording_id"]) == "read"
                      and before.get(system_b["recording_id"]) is None
                      and marked.get("effect") == "read"
                      and all(b.get("effect") == "read" for b in bound),
                      json.dumps(before))
        ids = {b["step_key"]: b["recording_id"] for b in bound}
        report.record(f"{tag} 4 bước có bản ghi, 3 bước MST dùng CHUNG 1 bản ghi",
                      len(ids) == 4 and len({ids[k] for k in portal}) == 1
                      and ids[other] != ids[portal[0]],
                      json.dumps(ids))
        ctx["recordings"] = {"portal": saved["recording_id"], "other": ids[other]}

    reconcile_id = next(c["id"] for c in cards if c["id"].endswith("reconcile"))
    spec = must(http.get(f"/teach/{sid}/skills/{reconcile_id}/spec", headers=s.headers),
                "get reconcile spec")["data"]
    spec = spec.get("spec", spec)
    params = spec["operations"][0]["params"]
    params.update({"key": ["so_hoa_don"], "compare_fields": ["tien_thue"], "tolerance": 1000})
    edited = http.patch(f"/teach/{sid}/skills/{reconcile_id}/spec", headers=s.headers,
                        json={"spec": spec})
    report.record(f"{tag} sửa quy tắc đối soát (khoá + dung sai) qua form Đặc tả",
                  edited.status_code == 200, f"HTTP {edited.status_code}")

    if record:   # TD-1925: activate needs a passing "Chạy thử bước này" of every step
        verdicts = {}
        for key in [*portal, other]:
            view = await L.step_test(
                http, s, ctx["machine"], teach_session_id=sid, step_key=key,
                recording_id=ids[key], sample={"mst": "MST-E2E-01"} if key in portal else {},
                body_for=lambda job: file_bytes((job["payload"].get("dynamic_params")
                                                 or {}).get("mst")))
            verdicts[key] = view.get("verdict")
        report.record(f"{tag} chạy thử từng bước máy trên máy mô phỏng ⇒ đạt cả 4",
                      set(verdicts.values()) == {"pass"}, json.dumps(verdicts))

    activated = http.post(f"/teach/{sid}/activate", headers=s.headers, json={
        "worker_id": WORKER_ID, "schedule_mode": "manual",
        "workflow_name": workflow_name or f"{PREFIX}{tag}-{int(time.time())}"})
    body = activated.json() if "json" in activated.headers.get("content-type", "") else {}
    workflow_id = str((body.get("data") or {}).get("workflow_id") or "")
    if not record:   # TD-1925: an untaught machine step is refused AT activate (problem+json)
        refused = {str(e.get("pointer", "")).rsplit(".", 1)[-1] for e in body.get("errors") or []
                   if e.get("code") == "DEVICE_STEP_NOT_RECORDED"}
        report.record(f"{tag} kích hoạt bị chặn: 4 bước máy DEVICE_STEP_NOT_RECORDED",
                      activated.status_code == 422 and not workflow_id
                      and refused == set(keys), f"HTTP {activated.status_code} {sorted(refused)}")
        return workflow_id
    report.record(f"{tag} kích hoạt ⇒ quy trình published có chủ",
                  activated.status_code == 200 and workflow_id.startswith("wf_"),
                  f"HTTP {activated.status_code} {workflow_id or activated.text[:300]}")
    if workflow_id:
        if "published" in ctx:
            ctx["published"].add(workflow_id)
        definition = json.loads(L.sql(
            f"SELECT definition_json FROM workflows WHERE id = '{workflow_id}'") or "{}")
        machine = [st for st in definition.get("steps", [])
                   if st.get("activity") == "edge_dispatch"]
        report.record(f"{tag} định nghĩa có 4 bước máy, KHÔNG chép bước ghi vào định nghĩa",
                      len(machine) == 4 and all("steps" not in st["inputs"] for st in machine)
                      and all(st["inputs"].get("kind") == "replay_web" for st in machine),
                      " · ".join(f"{st['id']}→{st['inputs'].get('recording_id')}"
                                 for st in machine))
    return workflow_id


def start_run(ctx: dict, workflow_id: str) -> str:
    body = must(ctx["http"].post("/runs", headers=ctx["token"].headers, json={
        "workflow_id": workflow_id, "inputs": {},
        "execution_options": {"reconciliation_projection": True}}), "POST /runs")
    run_id = str(body.get("run_id") or body.get("id") or (body.get("data") or {}).get("run_id"))
    print(f"    {L.DIM}run_id={run_id}{L.RESET}")
    if "published" in ctx:
        ctx["published"].add_run(run_id)     # cancelled at teardown if still live
    return run_id


def wait_terminal(run_id: str, timeout: float = 300) -> str:
    return L.wait_for(lambda: (L.run_status(run_id)
                               if L.run_status(run_id) in {"succeeded", "failed"} else None),
                      timeout=timeout, what="run terminal", interval=2)


async def serve_jobs(ctx: dict, report: L.Report, run_id: str, *, park: str | None = None,
                     corrupt: str | None = None, tag: str = "") -> list[dict]:
    """Act as the Cowork host for every job of this run; returns the jobs served."""
    machine, http, s = ctx["machine"], ctx["http"], ctx["token"]
    served: dict[str, dict] = {}
    parked = False
    while len(served) < 4:
        job = (await machine.expect("job", timeout=240))["job"]
        if job.get("run_id") != run_id:
            continue
        mst = (job["payload"].get("dynamic_params") or {}).get("mst")
        if park and mst == park and not parked:
            parked = True
            await L.report_job(machine, job, status="degraded", degrade_reason="login_required")
            row = L.wait_for(lambda: (L.sql(
                f"SELECT status||'|'||coalesce(degrade_reason,'') FROM edge_jobs "
                f"WHERE job_id='{job['job_id']}'") == "degraded|login_required"),
                timeout=60, what="job degraded")
            waiting = must(http.get("/devices/jobs/waiting", headers=s.headers), "waiting")
            report.record(f"{tag} bước {mst} dừng chờ đăng nhập, run KHÔNG fail",
                          bool(row) and L.run_status(run_id) not in {"failed", "succeeded"}
                          and any(i["job_id"] == job["job_id"] for i in waiting["items"]),
                          f"run={L.run_status(run_id)} waiting={len(waiting['items'])}")
            retried = http.post(f"/devices/jobs/{job['job_id']}/retry", headers=s.headers)
            report.record(f"{tag} 'Tôi đã đăng nhập' ⇒ job về hàng đợi",
                          retried.status_code == 200, f"HTTP {retried.status_code}")
            continue
        body = CORRUPT if corrupt and mst == corrupt else file_bytes(mst)
        await L.report_job(machine, job, status="succeeded", result_ref=L.upload(job, body))
        served[job["job_id"]] = job
    return list(served.values())


# ── scenarios ────────────────────────────────────────────────────────────────

async def scenario_teach(ctx: dict, report: L.Report) -> None:
    L.step("T — dạy bằng chat, ghi 2 bản (1 bản dùng cho 3 bước), sửa quy tắc, kích hoạt")
    machine = L.Machine(display_name=f"{PREFIX}may")
    machine.link(ctx["http"], ctx["token"], username=USER)
    await machine.connect()
    ctx["machine"] = machine
    report.record("T máy mô phỏng liên kết + kênh lên", machine.socket is not None,
                  machine.device_id)
    ctx["workflow_id"] = await teach_workflow(ctx, report, record=True, tag="T")


async def scenario_run(ctx: dict, report: L.Report) -> None:
    L.step("R — chạy: 4 job máy (1 lần chờ đăng nhập) → gộp → đối soát → báo cáo")
    run_id = start_run(ctx, ctx["workflow_id"])
    jobs = await serve_jobs(ctx, report, run_id, park="MST-E2E-02", tag="R")
    payloads = [j["payload"] for j in jobs]
    rec = ctx["recordings"]
    msts = sorted((p.get("dynamic_params") or {}).get("mst", "-") for p in payloads)
    report.record("R 4 job replay_web, bước lấy từ bản ghi (không từ định nghĩa)",
                  all(p["kind"] == "replay_web" and p.get("steps") for p in payloads)
                  and sorted(p["recording_id"] for p in payloads)
                  == sorted([rec["portal"]] * 3 + [rec["other"]]),
                  f"mst={msts}")
    report.record("R MST là tham số cố định từng bước; không còn {{runtime.*}} trong payload",
                  msts == ["-", "MST-E2E-01", "MST-E2E-02", "MST-E2E-03"]
                  and "{{runtime" not in json.dumps(payloads), "")
    count = L.sql(f"SELECT count(*) FROM edge_jobs WHERE run_id='{run_id}'")
    report.record("R đúng 4 dòng edge_jobs (job chờ đăng nhập được dùng lại)",
                  count == "4", f"rows={count}")
    final = wait_terminal(run_id)
    report.record("R run succeeded", final == "succeeded", f"status={final}")
    projection = L.wait_for(lambda: (lambda b: b if b.get("projection_status") == "ready"
                                     else None)(ctx["http"].get(
                                         f"/runs/{run_id}/reconciliation?page_size=50",
                                         headers=ctx["token"].headers).json()),
                            timeout=60, what="projection ready", interval=2)
    counts = {k: 0 for k in EXPECTED}
    for row in projection["rows"]:
        counts[row["status"]] += 1
    report.record("R báo cáo: khớp / lệch / chỉ một bên đúng số tính tay",
                  counts == EXPECTED, f"got={counts} want={EXPECTED}")


async def scenario_corrupt(ctx: dict, report: L.Report) -> None:
    L.step("C — một tệp hỏng: run fail ĐÚNG ở bước đó, không chạy tiếp với bảng rỗng")
    run_id = start_run(ctx, ctx["workflow_id"])
    await serve_jobs(ctx, report, run_id, corrupt="MST-E2E-03", tag="C")
    final = wait_terminal(run_id)
    rows = L.sql(f"SELECT step_id||'|'||status||'|'||left(coalesce(error,''),160) "
                 f"FROM run_steps WHERE run_id='{run_id}' ORDER BY id").splitlines()
    failed = [r for r in rows if r.split("|")[1] == "failed"]
    report.record("C run failed", final == "failed", f"status={final}")
    report.record("C lỗi nằm ở bước nạp tệp MST 03 (không phải bước khác)",
                  len(failed) == 1 and failed[0].startswith("tep_cong_thue_mst_03|"),
                  " ; ".join(failed)[:300])
    report.record("C gộp/đối soát KHÔNG chạy",
                  not any(r.split("|")[0].endswith(("premerge", "reconcile"))
                          and r.split("|")[1] == "succeeded" for r in rows), "")


async def scenario_missing(ctx: dict, report: L.Report) -> None:
    L.step("M — bước máy không có bản ghi ⇒ kích hoạt bị chặn, không quy trình nào chạy được")
    before = L.sql("SELECT count(*) FROM edge_jobs")
    await teach_workflow(ctx, report, record=False, tag="M")
    jobs = L.sql("SELECT count(*) FROM edge_jobs")
    report.record("M không có job nào được xếp hàng cho máy", jobs == before,
                  f"rows {before}→{jobs}")


SCENARIOS = [("T", scenario_teach), ("R", scenario_run), ("C", scenario_corrupt),
             ("M", scenario_missing)]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", default=[])
    args = parser.parse_args()
    L._assert_sandbox()
    print(f"{L.DIM}ingress {L.BASE} · realm {L.REALM} · user {USER}{L.RESET}")
    report = L.Report()
    ctx: dict = {"http": L._client(), "token": L.Session(USER, PASSWORD)}
    ctx["published"] = T.Published(ctx["http"], ctx["token"], reason=f"{PREFIX}lane artefact")
    # TD-0613: retire what a CRASHED earlier run of this lane left published.
    swept, errors = T.retire_leftovers(ctx["http"], ctx["token"], USER, q=PREFIX,
                                       match=lambda name: name.startswith(PREFIX),
                                       reason=f"{PREFIX}leftover")
    print(f"{L.DIM}teardown sweep: retired {len(swept)} leftover(s){L.RESET}"
          + (f" {L.RED}errors: {errors}{L.RESET}" if errors else ""))
    chosen = [(n, f) for n, f in SCENARIOS if not args.only or n in args.only or n == "T"]
    try:
        for name, scenario in chosen:
            try:
                await scenario(ctx, report)
            except Exception as exc:  # noqa: BLE001 — one scenario must not hide the rest
                report.record(f"{name} chạy tới cuối", False, f"{type(exc).__name__}: {exc}")
                if name == "T":
                    break
    finally:
        # Retire what this run published (shared teardown, TD-0613), so the lane's
        # workflows never join the user's intent candidates (they did once and stole
        # routes from the intent golden). A failed retire is a failed check.
        errors = ctx["published"].retire_all()
        report.record("teardown: mọi quy trình lane đã publish đều được thu hồi",
                      not errors, f"{len(ctx['published'].ids)} id; {errors or 'ok'}")
        machine = ctx.get("machine")
        if machine is not None:
            await machine.close()
            ctx["http"].patch(f"/devices/{machine.device_id}", headers=ctx["token"].headers,
                              json={"status": "revoked", "reason": f"{PREFIX}xong"})
    print(f"\n{'─' * 70}")
    failed = report.failed
    colour = L.RED if failed else L.GREEN
    print(f"{colour}{len(report.rows) - len(failed)}/{len(report.rows)} checks passed{L.RESET}")
    for row in failed:
        print(f"  {L.RED}FAIL{L.RESET} {row.name} — {row.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
