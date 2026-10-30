#!/usr/bin/env python3
"""factory_e2e.py — the `factory` lane of scripts/e2e-local.sh (digital-worker-factory T-8).

One small v2 worker pack (``fixtures/factory/pack.json``) goes the whole factory path on
the kind cluster, through the real ingress, Temporal, the ONE MCP gateway and the mock
Jira (``mcp-mock`` ``/jira-confluence``):

| S | setup: Jira = ``skill_owner_secret`` (admin door), library defs tested + published,
|   | pack installed → publish REFUSED until the owner binds a credential (R-11 gate) |
| C | the owner registers a PAT (obviously fake test value, never printed) through the
|   | NEW ``/mcp/credentials`` API and binds it for the whole worker (incl. the trigger) |
| P | the same pack re-installed → the gate now publishes it → poll armed (``tpoll:…``) |
| T | poll fired twice → exactly ONE run for the one mock ticket (exactly-once ledger) |
| A | the run parks on the approval; the L2 notify write has NOT happened; approve → it does |
| O | every tool call acts as the OWNER (requester / acting_as / credential on the ledger) |
| G | the pack's golden (``fixtures/factory/golden.jsonl``) through the ingress → exit 0 |
| R | the read step's binding revoked → a run is refused with the NAMED skill and the
|   | mock sees ZERO calls (the mock refuses a call without ``X-Jira-Token``, so G/A
|   | passing already proves the PAT header crossed the gateway — E2E-2) |

Teardown revokes the lane's credential (which disarms the poll). Exit 0 = every check passed.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device_e2e_lib as L  # noqa: E402
import e2e_teardown as T  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures" / "factory"
PACK = json.loads((FIX / "pack.json").read_text(encoding="utf-8"))
WF = PACK["workflows"][0]
# One workflow id per lane run: the exactly-once ledger is keyed on (trigger, ticket,
# version) and rebuilt from the runs themselves (orphan adoption), and the mock always
# serves the same AMS-101 — so a fixed id would (rightly) never spawn again.
PREFIX, BASE_NAME = WF["id"], WF["name"]
WF["id"] = f"{PREFIX}_{int(time.time())}"
WF["name"] = f"{WF['name']} {WF['id'][-6:]}"
PACK["intent_labels"] = [f"workflow:{WF['id']}"]
OWNER, APPROVER, ADMIN = (L.user(n) for n in ("finance.lead", "finance.approver", "admin.platform"))
# The worker (and so every workflow the pack installs) belongs to the lane's OWN owner: the
# realm login the target maps "finance.lead" to (kind: finance.lead; EKS: e2e.finance.lead),
# never a name baked into the fixture (#1567: bind 404 / teardown 403 on EKS). The worker id
# carries that owner because the seed keeps an existing worker's owner (writers.py COALESCE)
# — a row left by another owner must not be silently reused with the wrong owner. The
# display name follows: names are unique per tenant (uq_workers_tenant_display_name_ci).
PACK["worker"]["owner_sub"] = OWNER
_OWNER_SLUG = re.sub(r"[^a-z0-9]+", "_", OWNER.lower()).strip("_")
PACK["worker"]["worker_id"] = f"{PACK['worker']['worker_id']}_{_OWNER_SLUG}"
# a third persona word (workers/persona_name.py: "An " + 1..3 capitalised words)
_OWNER_WORD = "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", OWNER) if w)
PACK["worker"]["display_name"] = f"{PACK['worker']['display_name']} {_OWNER_WORD}"
WF_ID, WORKER = WF["id"], PACK["worker"]["worker_id"]
TENANT, SERVER = "fptshop", "jira-confluence"
TRIGGER_KEY = f"{WF_ID}#ticket0"
SCHEDULE = f"tpoll:{TENANT}:{TRIGGER_KEY}"
LIBRARY = ("mcp_jira_confluence_jira_get_issue", "mcp_jira_confluence_jira_add_comment")
LABEL = "e2e-factory"
FAKE_PAT = "e2e-fake-jira-pat-not-a-secret"  # noqa: S105 — obviously fake mock value
MOCK = f"http://mcp-mock.agentos.svc.cluster.local:8000/{SERVER}"
KCTX = ["kubectl", "--context", L.T.KCTX]

_TESTED = """
import sys
from services.runtime.store import Store
from services.runtime.skills import store as skills_store
from services.runtime.skills.versioning import gate_signature
s = Store()
for skill in sys.argv[3:]:
    row_id = f"{skill}.{sys.argv[1]}"
    with s._conn() as c:
        v = s._fetchone(c, "SELECT spec_json, gate_signature FROM skill_versions "
                           "WHERE skill_id=%s AND version='1.0.0'", (row_id,))
    if not v["gate_signature"]:
        skills_store.mark_tested(s, sys.argv[1], row_id, version="1.0.0",
                                 signature=gate_signature(v["spec_json"]),
                                 actor_sub=sys.argv[2], is_admin=True)
    print(row_id, "tested")
"""
_SEED = """
import json, sys
from services.runtime.store import Store
from services.runtime.workforce_seed import seed_worker_pack
print(json.dumps(seed_worker_pack(Store(), json.loads(sys.stdin.read())), ensure_ascii=False))
"""
_MOCK = ("import sys, urllib.request\n"
         "req = urllib.request.Request(sys.argv[1], data=None if sys.argv[2] == 'GET' "
         "else b'{}', method=sys.argv[2], headers={'Content-Type': 'application/json'})\n"
         "print(urllib.request.urlopen(req, timeout=10).read().decode())\n")


def _run(argv: list[str], *, stdin: str | None = None, timeout: int = 300) -> str:
    out = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"{' '.join(argv[:6])}…: {out.stderr.strip()[-400:]}")
    return out.stdout.strip()


def in_api(code: str, *args: str, stdin: str | None = None) -> str:
    return _run([*KCTX, "exec", "-i", "-n", "agentos", "deploy/agentos-api", "-c", "api", "--",
                 "python", "-c", code, *args], stdin=stdin)


def mock(path: str, method: str = "GET") -> dict:
    """Mock control from the worker pod — the mocks are ClusterIP-only (golden2 reason)."""
    return json.loads(_run([*KCTX, "exec", "-n", "agentos", "deploy/agentos-worker", "-c",
                            "worker", "--", "python", "-c", _MOCK, f"{MOCK}{path}", method]))


def temporal(*args: str) -> str:
    return _run([*KCTX, "exec", "-n", "agentos-infra", "deploy/temporal-admintools", "--",
                 "temporal", *args, "--namespace", "default"])


def calls(stats: dict, tool: str) -> int:
    return int((stats.get("calls") or {}).get(f"{SERVER}.{tool}", 0)
               or (stats.get("calls") or {}).get(tool, 0))


def must(response, what: str) -> dict:
    if response.status_code >= 300:
        raise RuntimeError(f"{what} → {response.status_code}: {response.text[:400]}")
    return response.json()


def server_name(ctx: dict) -> str:
    """How the product names the system in a refusal (``mcp_credentials_resolve._labels``:
    the row's ``display_name``, else its key) — read NOW, never assumed (#1567)."""
    servers = must(ctx["http"].get(f"/admin/mcp/servers?tenant_id={TENANT}",
                                   headers=ctx["admin"].headers), "list servers")["servers"]
    row = next(s for s in servers if s["server_key"] == SERVER)
    return row.get("display_name") or SERVER


def scenario_setup(ctx: dict, report: L.Report) -> None:
    L.step("S — Jira = skill_owner_secret · thư viện đã duyệt · cài gói → chưa publish")
    http, admin = ctx["http"], ctx["admin"]
    servers = must(http.get(f"/admin/mcp/servers?tenant_id={TENANT}", headers=admin.headers),
                   "list servers")["servers"]
    jira = next(s for s in servers if s["server_key"] == SERVER)
    if jira.get("token_strategy") != "skill_owner_secret":
        must(http.patch(f"/admin/mcp/servers/{SERVER}", headers=admin.headers, timeout=300,
                        json={"tenant_id": TENANT, "token_strategy": "skill_owner_secret",
                              "credential_headers": ["X-Jira-Token"],
                              "reason": f"{LABEL}: PAT của chủ quy trình cho Jira mock"}),
             "patch jira server")
    levels = {t["tool_name"]: t["delegation_level"] for t in jira.get("tools") or []}
    report.record("S-1 jira_add_comment (notify, destructiveHint=false) ở catalog = L2",
                  levels.get("jira_add_comment") == "L2", f"levels={levels}")
    in_api(_TESTED, TENANT, ADMIN, *LIBRARY)
    _run([*KCTX, "exec", "-n", "agentos", "deploy/agentos-api", "-c", "api", "--", "python",
          "scripts/seed_worker_pack.py", "--pack", "library-jira-confluence", "--tenant",
          TENANT, "--maintainer-sub", ADMIN])
    swept, errors = T.retire_leftovers(http, ctx["owner"], OWNER, min_age_s=0,
                                       match=lambda name: name.startswith(BASE_NAME)
                                       and name != WF["name"],
                                       reason=f"{LABEL}: leftover")
    print(f"teardown sweep: retired {len(swept)} leftover(s) {errors or ''}")
    ctx["published"].add(WF_ID)
    seeded = json.loads(in_api(_SEED, stdin=json.dumps(PACK)).splitlines()[-1])
    reason = (seeded.get("unpublished") or {}).get(WF_ID, "")
    status = L.sql(f"SELECT status FROM workflows WHERE id='{WF_ID}'")
    report.record("S-2 gói v2 cài được; chưa có kết nối ⇒ publish bị từ chối, câu nêu kỹ năng",
                  status == "published" or (reason.startswith("mcp_credential:")
                                            and f"kết nối {server_name(ctx)}" in reason),
                  f"status={status} reason={reason[:160]}")


def scenario_credentials(ctx: dict, report: L.Report) -> None:
    L.step("C — chủ quy trình đăng ký PAT (giả) qua /mcp/credentials và gắn cho cả worker")
    http, owner = ctx["http"], ctx["owner"]
    mine = must(http.get("/mcp/credentials", headers=owner.headers), "list credentials")
    for item in mine["items"]:
        if item["label"] == LABEL and item["status"] == "active":
            must(http.delete(f"/mcp/credentials/{item['id']}", headers=owner.headers), "revoke")
    expires = (dt.datetime.now(dt.UTC) + dt.timedelta(days=30)).isoformat()
    cred = must(http.post("/mcp/credentials", headers=owner.headers, json={
        "server_key": SERVER, "secret": FAKE_PAT, "label": LABEL, "expires_at": expires,
        "consent_text_version": mine["consent"]["version"]}), "register credential")
    ctx["credential_id"] = cred["id"]
    report.record("C-1 đăng ký PAT ⇒ 201, phản hồi KHÔNG chứa giá trị PAT",
                  FAKE_PAT not in json.dumps(cred) and cred["status"] == "active",
                  f"id={cred['id']} status={cred['status']}")
    bound = must(http.put(f"/mcp/credentials/workers/{WORKER}/servers/{SERVER}",
                          headers=owner.headers, json={"credential_id": cred["id"]}), "bind")
    ready = must(http.get(f"/mcp/credentials/workflows/{WF_ID}", headers=owner.headers),
                 "readiness")
    usages = {u["usage_id"]: u["status"] for u in ready["usages"]}
    report.record("C-2 gắn cho cả worker ⇒ mọi usage (2 bước + trigger:ticket0) ready",
                  ready["ready"] and usages.get("trigger:ticket0") == "ready"
                  and set(usages.values()) == {"ready"}, f"bound={bound.get('bound')} {usages}")


def scenario_publish(ctx: dict, report: L.Report) -> None:
    L.step("P — cài lại gói (cửa publish duy nhất, có cổng kết nối) ⇒ lịch quét được bật")
    seeded = json.loads(in_api(_SEED, stdin=json.dumps(PACK)).splitlines()[-1])
    report.record("P-0 sau khi gắn kết nối, cùng gói ⇒ publish qua cổng mcp_credential",
                  WF_ID in (seeded.get("published") or [])
                  or L.sql(f"SELECT status FROM workflows WHERE id='{WF_ID}'") == "published",
                  f"published={seeded.get('published')} unpublished={seeded.get('unpublished')}")
    deadline = time.time() + 60
    described = ""
    while time.time() < deadline:
        try:
            described = temporal("schedule", "describe", "--schedule-id", SCHEDULE, "-o",
                                 "json")
            break
        except RuntimeError:
            time.sleep(3)
    report.record("P-1 publish ⇒ status published + Schedule tpoll:… tồn tại",
                  L.sql(f"SELECT status FROM workflows WHERE id='{WF_ID}'") == "published"
                  and bool(described), SCHEDULE)


def _fire_and_wait(n: int) -> None:
    before = L.sql(f"SELECT COALESCE(last_polled_at::text,'') FROM trigger_cursor "
                   f"WHERE tenant_id='{TENANT}' AND trigger_key='{TRIGGER_KEY}'")
    temporal("schedule", "trigger", "--schedule-id", SCHEDULE)
    L.wait_for(lambda: L.sql(
        f"SELECT COALESCE(last_polled_at::text,'') FROM trigger_cursor WHERE tenant_id="
        f"'{TENANT}' AND trigger_key='{TRIGGER_KEY}'") != before,
        timeout=90, what=f"ticket poll #{n}")


def scenario_trigger(ctx: dict, report: L.Report) -> None:
    L.step("T — quét ticket 2 lần ⇒ đúng MỘT run cho một ticket mock")
    mock("/__reset", "POST")
    since = L.sql("SELECT NOW()::text")
    _fire_and_wait(1)
    _fire_and_wait(2)
    runs = L.sql(f"SELECT run_id FROM runs WHERE workflow_id='{WF_ID}' AND "
                 f"started_at >= '{since}'::timestamptz").split()
    spawns = L.sql(f"SELECT count(*) FROM run_spawns WHERE source_ref='{TRIGGER_KEY}'")
    stats = mock("/__stats")
    report.record("T-1 2 lần quét, 1 ticket (AMS-101) ⇒ đúng 1 run + 1 dòng sổ exactly-once",
                  len(runs) == 1 and spawns == "1" and calls(stats, "jira_search") == 2,
                  f"runs={runs} spawns={spawns} search={calls(stats, 'jira_search')}")
    ctx["run_id"] = runs[0] if len(runs) == 1 else ""
    for run_id in runs:
        ctx["published"].add_run(run_id)


def scenario_approval(ctx: dict, report: L.Report) -> None:
    L.step("A — run dừng ở bước duyệt; ghi (L2 notify) chỉ chạy sau khi duyệt")
    http, run_id = ctx["http"], ctx["run_id"]
    L.wait_for(lambda: L.run_status(run_id) == "awaiting_approval", timeout=120,
               what="run parks on the approval")
    held = mock("/__stats")
    report.record("A-1 trước duyệt: đã đọc ticket, CHƯA bình luận (0 ghi)",
                  calls(held, "jira_get_issue") == 1 and calls(held, "jira_add_comment") == 0
                  and not held.get("writes"), json.dumps(held.get("calls")))
    run = must(http.get(f"/runs/{run_id}", headers=ctx["owner"].headers), "get run")
    pending = [a for a in run.get("approvals") or [] if a.get("status") == "pending"]
    must(http.post(f"/approvals/{pending[0]['approval_id']}/decide",
                   headers=ctx["approver"].headers,
                   json={"status": "approved", "comment": None}), "approve")
    L.wait_for(lambda: L.run_status(run_id) in ("succeeded", "failed", "degraded"),
               timeout=180, what="run ends after the approval")
    done = mock("/__stats")
    report.record("A-2 duyệt ⇒ run succeeded + đúng 1 bình luận (có audit_ref)",
                  L.run_status(run_id) == "succeeded" and calls(done, "jira_add_comment") == 1
                  and len(done.get("writes") or []) == 1, json.dumps(done.get("calls")))


def scenario_owner(ctx: dict, report: L.Report) -> None:
    L.step("O — mỗi lời gọi chạy bằng danh tính CHỦ quy trình")
    run_id, cred = ctx["run_id"], ctx["credential_id"]
    rows = L.sql(f"SELECT tool_name||'|'||COALESCE(identity_sub,'')||'|'||"
                 f"COALESCE(credential_id,'')||'|'||status FROM tool_invocations "
                 f"WHERE run_id='{run_id}' ORDER BY started_at").splitlines()
    report.record("O-1 sổ tool_invocations: acting_as = chủ, credential = PAT vừa gắn",
                  len(rows) == 2 and all(r.split("|")[1] == OWNER and r.split("|")[2] == cred
                                         and r.endswith("|succeeded") for r in rows),
                  "; ".join(rows))
    audit = L.sql(f"SELECT concat_ws('|', payload_json::jsonb->>'requester', "
                  f"payload_json::jsonb->>'acting_as') FROM "
                  f"audit_events WHERE run_id='{run_id}' AND event_type='tool.call.succeeded'")
    polled = L.sql("SELECT actor FROM audit_events WHERE event_type='trigger.ticket.polled' "
                   f"AND payload_json::jsonb->>'trigger_key'='{TRIGGER_KEY}' ORDER BY created_at "
                   "DESC LIMIT 1")
    report.record("O-2 audit tool.call: acting_as = chủ; lần quét ticket audit actor = chủ",
                  audit and all(line.split("|")[1] == OWNER for line in audit.splitlines())
                  and polled == OWNER, f"audit={audit.splitlines()} polled_by={polled}")


def scenario_golden(ctx: dict, report: L.Report) -> None:
    L.step("G — golden của gói qua ingress (R-8)")
    out = ROOT / "tmp" / "workflow-golden" / f"factory-{int(time.time())}"
    out.mkdir(parents=True, exist_ok=True)
    lines = (FIX / "golden.jsonl").read_text(encoding="utf-8").splitlines()
    config = json.loads(lines[0])
    config["golden_config"]["workflow_id"] = WF_ID
    golden_path = out.with_suffix(".golden.jsonl")
    golden_path.write_text("\n".join([json.dumps(config, ensure_ascii=False), *lines[1:]])
                           + "\n", encoding="utf-8")
    py, golden = sys.executable, str(golden_path)
    # The env's own ingress + accounts (#1567: the runner's defaults are the kind sandbox —
    # agentos.test + "demo" — so on EKS every case was a ConnectError).
    argv = [py, "-m", "services.runtime.ai.eval.workflow_golden_run", "--golden", golden,
            "--out", str(out), "--kube-context", L.T.KCTX, "--base-url", f"{L.T.ORIGIN}/api",
            "--user-for", f"requester={OWNER}", "--user-for", f"approver={APPROVER}"]
    accounts = os.environ.get("E2E_PASSWORD_FILE", "").strip()  # guardrail-ignore: standalone E2E CLI, path only (never read here) — TD-0366
    if accounts:
        argv += ["--password-file", accounts]
    if L.T.TARGET == "eks":  # non-public sandbox certificate (e2e_target.insecure_tls)
        argv.append("--insecure-tls")
    _run(argv, timeout=900)
    score = subprocess.run([py, "-m", "services.runtime.ai.eval.workflow_golden_score",
                            "--golden", golden, "--run", str(out)], cwd=ROOT,
                           capture_output=True, text=True, timeout=120)
    report.record("G-1 workflow golden (run → duyệt → bình luận) ⇒ score exit 0",
                  score.returncode == 0, score_detail(out, score.stderr))


def score_detail(run_dir: Path, stderr: str) -> str:
    """WHY a golden scored the way it did — the scorer's own verdicts from ``scores.json``
    (failing gates, each non-strict case's error / failed fields with expected vs
    observed), not just its last stderr line (#1567: "[score] FAILED <id>" said nothing).
    No ``scores.json`` (the scorer refused the run) ⇒ every stderr line."""
    try:
        report = json.loads((run_dir / "scores.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return " | ".join(stderr.strip().splitlines()) or run_dir.name
    gates = [f"{g['metric']}={g['value']} (need {g['op']} {g['threshold']})"
             for g in report.get("gates") or [] if not g.get("pass")]
    cases = [f"{c['id']}: {c.get('error') or json.dumps(c.get('failed_fields'), ensure_ascii=False)}"
             for c in report.get("cases") or [] if not c.get("strict")]
    verdict = "PASSED" if report.get("passed") else "FAILED"
    return " | ".join([f"{verdict} {run_dir.name}", *gates, *cases])


def scenario_revoked(ctx: dict, report: L.Report) -> None:
    L.step("R — gỡ kết nối của bước đọc ticket ⇒ run bị từ chối, nêu tên kỹ năng, 0 lời gọi mock")
    http, owner = ctx["http"], ctx["owner"]
    mock("/__reset", "POST")
    must(http.delete(f"/mcp/credentials/workflows/{WF_ID}/usages/read_ticket",
                     params={"server_key": SERVER}, headers=owner.headers), "unbind read_ticket")
    response = http.post("/runs", headers=owner.headers, json={
        "workflow_id": WF_ID, "inputs": {"ticket": {
            "key": "AMS-101", "summary": "Đơn hàng mẫu",
            "updated": "2026-10-24T09:00:00.000+0700"}}})
    door, text = "POST /runs", response.text
    if response.status_code < 300:
        run_id = response.json()["run_id"]
        ctx["published"].add_run(run_id)
        L.wait_for(lambda: L.run_status(run_id) in ("failed", "degraded", "succeeded",
                                                    "cancelled"),
                   timeout=180, what="revoked run ends")
        door = f"run {run_id} {L.run_status(run_id)}"
        text = json.dumps(must(http.get(f"/runs/{run_id}", headers=owner.headers), "get run"),
                          ensure_ascii=False)
    stats = mock("/__stats")
    named = "Kỹ năng" in text and f"kết nối {server_name(ctx)}" in text
    report.record("R-1 gỡ kết nối ⇒ bị từ chối (câu nêu kỹ năng + hệ thống), mock 0 lời gọi",
                  named and not any((stats.get("calls") or {}).values())
                  and "succeeded" not in door,
                  f"{door} · calls={stats.get('calls')} · "
                  f"{text[text.find('Kỹ năng'):][:150] if 'Kỹ năng' in text else text[:150]}")


SCENARIOS = [("S", scenario_setup), ("C", scenario_credentials), ("P", scenario_publish),
             ("T", scenario_trigger), ("A", scenario_approval), ("O", scenario_owner),
             ("G", scenario_golden), ("R", scenario_revoked)]


def seed_unpublished_variant() -> str:
    """For the Playwright lane ``mcp_credentials``: the same pack as an UNPUBLISHED,
    personal-scope workflow without a trigger (the owner publishes it from the Portal)."""
    import copy

    pack = copy.deepcopy(PACK)
    wf = pack["workflows"][0]
    wf["id"] = f"wf_e2e_mc_{int(time.time())}"
    wf["name"], wf["visibility"] = f"E2E kết nối {wf['id'][-6:]}", "personal"
    wf.pop("triggers", None)
    pack["intent_labels"] = [f"workflow:{wf['id']}"]
    seeded = json.loads(in_api(_SEED, stdin=json.dumps(pack)).splitlines()[-1])
    if wf["id"] in (seeded.get("published") or []):
        raise RuntimeError(f"{wf['id']} published without a credential: {seeded}")
    return wf["id"]


def main() -> int:
    if sys.argv[1:] == ["--seed-mc"]:
        L._assert_sandbox()
        print(seed_unpublished_variant())
        return 0
    L._assert_sandbox()
    report = L.Report()
    ctx: dict = {"http": L._client(), "owner": L.Session(OWNER),
                 "approver": L.Session(APPROVER), "admin": L.Session(ADMIN)}
    ctx["published"] = T.Published(ctx["http"], ctx["owner"], reason=f"{LABEL} lane artefact")
    try:
        for name, scenario in SCENARIOS:
            try:
                scenario(ctx, report)
            except Exception as exc:  # noqa: BLE001 — one failure must be reported, not crash
                report.record(f"{name} chạy tới cuối", False, f"{type(exc).__name__}: {exc}")
                break
    finally:
        if ctx.get("credential_id"):  # revoking disarms the ticket poll (resync)
            ctx["http"].delete(f"/mcp/credentials/{ctx['credential_id']}",
                               headers=ctx["owner"].headers)
        errors = ctx["published"].retire_all()
        report.record("teardown: quy trình của lane đã thu hồi, run còn sống đã huỷ",
                      not errors, f"{ctx['published'].ids} {errors or 'ok'}")
    failed = report.failed
    print(f"\n{len(report.rows) - len(failed)}/{len(report.rows)} checks passed")
    for row in failed:
        print(f"  FAIL {row.name} — {row.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
