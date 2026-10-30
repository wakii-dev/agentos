#!/usr/bin/env python3
"""external_e2e.py — the `external` E2E lane (spec mcp-external-gateway T-12).

NOT wired into scripts/e2e-local.sh: the zone (agentos-external, vendor-rest, egress proxy)
is not installed on dev EKS yet (TD-2310, GitLab #1550 — re-add the lane when it lands).
Run by hand once it is: ``python -u scripts/e2e/external_e2e.py`` under the e2e-target env.

Real E2E of the EXTERNAL MCP zone, through the real ingress, Temporal, the external
gateway, the vendor-rest adapter and the in-zone vendor mock (no real vendor is ever called):

| S | admin door: vendor profiles (acme-social = synthetic, R-13 · zalo-oa), external catalog
|   | refresh, library + worker pack seeded → publish REFUSED until the owner connects |
| U | Portal "Kết nối" (Playwright project `external`): connect → active → disconnect |
| C | "Kết nối" through the API for both vendors (callback without bearer → complete as the
|   | owner), bind them to the worker, re-seed → published |
| R | OAuth refresh: a token near expiry + the refresh schedule tick → one vendor token call |
| F | full DAG runs: read → approval (hash binding, external_content) → ONE public reply;
|   | approval → ONE direct message |
| G/P/N/K/M | security (external_e2e_security.py): each check asserts the refusal AND, where it
|   | can, a positive control, so it goes red when the control is removed |
| T | teardown: disconnect both vendors (revoked at the vendor too) |

Exit 0 = every check passed. Prints evidence only — never a token.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device_e2e_lib as L  # noqa: E402
import external_e2e_lib as X  # noqa: E402
import external_e2e_security as SEC  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "external"
PROFILES = X.ROOT / "services" / "runtime" / "workforce_seed" / "vendor_profiles"
TENANT = "fptshop"
OWNER, APPROVER, ADMIN = (L.user(n) for n in ("finance.lead", "finance.approver", "admin.platform"))
VENDORS = {"acme-social": PROFILES / "synthetic" / "acme-social.json",
           "zalo-oa": PROFILES / "zalo-oa.json"}
#: extra callback parameters a vendor sends back (zalo-oa names the OA in the redirect)
CALLBACK_EXTRA = {"zalo-oa": {"oa_id": "OA-MOCK-1"}}
WORKER = "wk_e2e_external"
LIBRARY_SKILLS = ("mcp_acme_social_list_mentions", "mcp_acme_social_reply_mention",
                  "mcp_zalo_oa_send_cs_message")
_SEED = """
import json, sys
from services.runtime.store import Store
from services.runtime.workforce_seed import seed_worker_pack
kw = {"maintainer_sub": sys.argv[1]} if len(sys.argv) > 1 else {}
try:
    print(json.dumps(seed_worker_pack(Store(), json.loads(sys.stdin.read()), **kw), default=str))
except Exception as exc:
    print(json.dumps({"refused": type(exc).__name__, "message": str(exc)[:400]}))
"""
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
    if v and not v["gate_signature"]:
        skills_store.mark_tested(s, sys.argv[1], row_id, version="1.0.0",
                                 signature=gate_signature(v["spec_json"]),
                                 actor_sub=sys.argv[2], is_admin=True)
print("ok")
"""


def must(response, what: str) -> dict:
    if response.status_code >= 300:
        raise RuntimeError(f"{what} → {response.status_code}: {response.text[:400]}")
    return response.json()


def lane_pack(ctx: dict) -> dict:
    """The fixture pack with workflow ids of THIS lane run: a published workflow stays
    published when a connection is revoked later (runs are refused instead), so only a
    fresh id proves the publish gate (and two runs never share a ledger)."""
    pack = json.loads((FIX / "pack.json").read_text("utf-8"))
    for wf in pack["workflows"]:
        kind = wf["id"].rsplit("_", 1)[-1]
        wf["id"] = ctx["wf"][kind] = f"{wf['id']}_{ctx['stamp']}"
        wf["name"] = f"{wf['name']} {ctx['stamp'] % 1000000}"
    pack["intent_labels"] = [f"workflow:{wf['id']}" for wf in pack["workflows"]]
    return pack


def seed(document: dict, *maintainer: str) -> dict:
    out = X.in_api(_SEED, *maintainer, stdin=json.dumps(document))
    return json.loads([ln for ln in out.splitlines() if ln.startswith("{")][-1])


def scenario_setup(ctx: dict, report: L.Report) -> None:
    L.step("S — hồ sơ hãng (cửa quản trị) · làm mới danh mục vùng ngoài · cài gói")
    http, admin = ctx["http"], ctx["admin"]
    for key, path in VENDORS.items():
        must(http.put(f"/admin/vendor-profiles/{key}", headers=admin.headers, json={
            "profile": json.loads(path.read_text("utf-8")),
            "reason": "external E2E lane: hãng trên mock vùng ngoài"}), f"profile {key}")
    rows = {p["server_key"]: p["status"] for p in must(
        http.get("/admin/vendor-profiles", headers=admin.headers), "profiles")["items"]}
    report.record("S-1 hồ sơ acme-social (hãng giả, 0 dòng code) + zalo-oa đang bật",
                  all(rows.get(k) == "active" for k in VENDORS), str(rows))
    refreshed = must(http.post("/admin/mcp/refresh", headers=admin.headers, timeout=200,
                               json={"tenant_id": TENANT, "zone": "external"}), "refresh")
    zones = L.sql(f"SELECT string_agg(s.server_key||'='||s.zone||':'||(SELECT count(*) FROM "
                  f"mcp_server_tools t WHERE t.tenant_id=s.tenant_id AND t.server_key="
                  f"s.server_key), ',' ORDER BY s.server_key) FROM mcp_servers s WHERE "
                  f"s.tenant_id='{TENANT}' AND s.server_key IN ('acme-social','zalo-oa')")
    report.record("S-2 làm mới danh mục vùng ngoài (qua worker) ⇒ 2 hãng zone=external có tool",
                  zones.startswith("acme-social=external:") and ",zalo-oa=external:" in zones
                  and ":0" not in zones,
                  f"{zones} skipped_hidden={len(refreshed.get('skipped') or [])}")
    library = json.loads((FIX / "library.json").read_text("utf-8"))
    seed(library, ADMIN)
    X.in_api(_TESTED, TENANT, ADMIN, *LIBRARY_SKILLS)
    seed(library, ADMIN)
    published = L.sql(f"SELECT count(*) FROM skill_versions WHERE tenant_id='{TENANT}' AND "
                      f"published_at IS NOT NULL AND gate_signature IS NOT NULL AND skill_id IN "
                      f"({','.join(repr(f'{k}.{TENANT}') for k in LIBRARY_SKILLS)})")
    report.record("S-3 thư viện kỹ năng vùng ngoài đã duyệt + phát hành", published == "3",
                  f"published versions={published}")
    pack = lane_pack(ctx)
    mine = must(http.get("/integrations/vendor-oauth", headers=ctx["owner"].headers), "mine")
    for item in mine["items"]:  # a previous lane run's leftovers: start from "not connected"
        if item["server_key"] in VENDORS and item["status"] != "revoked":
            http.delete(f"/integrations/vendor-oauth/connections/{item['id']}",
                        headers=ctx["owner"].headers)
    result = seed(pack)
    unpublished = result.get("unpublished") or {}
    report.record("S-4 gói cài được; chưa kết nối hãng ⇒ phát hành bị từ chối (mcp_credential)",
                  not result.get("published") and len(unpublished) == 2
                  and all(str(r).startswith("mcp_credential:") for r in unpublished.values()),
                  f"published={result.get('published')} unpublished={list(unpublished)}")
    bad = copy.deepcopy(pack)
    wf = bad["workflows"][0]
    wf["id"], wf["name"] = "wf_e2e_ext_no_approval", "E2E vùng ngoài: thiếu duyệt"
    steps = [s for s in wf["definition"]["steps"] if s["type"] != "approval"]
    steps[-1]["depends_on"] = ["read_mentions"]
    wf["definition"]["steps"], bad["workflows"] = steps, [wf]
    bad["intent_labels"] = [f"workflow:{wf['id']}"]
    refused = seed(bad)
    report.record("S-5 (R-6/R-7) gói ghi công khai từ nội dung bên ngoài KHÔNG có bước duyệt "
                  "⇒ cài bị từ chối", refused.get("refused") == "PackValidationError",
                  f"{refused.get('refused')}: {str(refused.get('message'))[:200]}")


def scenario_portal(ctx: dict, report: L.Report) -> None:
    L.step("U — \"Kết nối\" hãng trên Portal (Playwright project external)")
    ui = X.ROOT / "services" / "ui-v2"
    env = dict(os.environ)  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
    env.setdefault("PLAYWRIGHT_BASE_URL", L.BASE)
    env["E2E_EXT_VENDOR"] = "acme-social"
    node = Path.home() / ".nvm" / "versions" / "node" / "v20.20.2" / "bin"
    if node.is_dir():
        env["PATH"] = f"{node}:{env.get('PATH', '')}"
    before = X.vendor_ops()
    import subprocess

    done = subprocess.run(["npx", "playwright", "test", "--project=external"], cwd=ui, env=env,
                          capture_output=True, text=True, timeout=600)
    tail = [ln for ln in done.stdout.splitlines() if "passed" in ln or "failed" in ln or "✘" in ln]
    delta = X.ops_delta(before, X.vendor_ops(), "acme-social")
    report.record("U-1 Portal: Kết nối → Đang dùng → Ngắt kết nối → Đã thu hồi (Playwright)",
                  done.returncode == 0, "; ".join(tail[-3:]) or done.stderr[-300:])
    report.record("U-2 hãng nhận đúng 1 lần đổi code + 1 lần thu hồi (qua worker → cổng ngoài)",
                  delta == {"oauth_token": 1, "oauth_revoke": 1}, str(delta))


def _connect(ctx: dict, key: str) -> dict:
    http, owner = ctx["http"], ctx["owner"]
    consent = must(http.get("/integrations/vendor-oauth", headers=owner.headers),
                   "vendors")["consent"]["version"]
    started = must(http.post(f"/integrations/vendor-oauth/{key}/start", headers=owner.headers,
                             json={"consent_text_version": consent, "label": f"e2e-ext {key}"}),
                   f"start {key}")
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(started["authorize_url"]).query))
    code = f"SAMPLE-T12-CODE-{key}-{int(time.time())}"
    ctx["codes"].append(code)
    back = http.get(f"/integrations/vendor-oauth/{key}/callback", follow_redirects=False,
                    params={"state": query["state"], "code": code, **CALLBACK_EXTRA.get(key, {})})
    done = must(http.post(f"/integrations/vendor-oauth/{key}/complete", headers=owner.headers,
                          json={"state": query["state"]}), f"complete {key}")
    return {"authorize": started["authorize_url"].split("?")[0], "callback": back.status_code,
            "location": (back.headers.get("location") or "").split("&state=")[0],
            "connected": done["connected"]}


def scenario_connect(ctx: dict, report: L.Report) -> None:
    L.step("C — \"Kết nối\" qua API (callback không bearer → hoàn tất bằng chính chủ) · gắn · phát hành")
    http, owner = ctx["http"], ctx["owner"]
    for key in VENDORS:
        before = X.vendor_ops()
        got = _connect(ctx, key)
        conn = got["connected"][0] if got["connected"] else {}
        ctx["connections"][key] = conn.get("id", "")
        report.record(f"C-1 {key}: trang cấp quyền ở mock vùng ngoài · callback 303 · "
                      "kết nối active (vendor_oauth)",
                      got["authorize"].startswith(X.MOCK) and got["callback"] == 303
                      and conn.get("status") == "active"
                      and conn.get("credential_kind") == "vendor_oauth"
                      and X.ops_delta(before, X.vendor_ops(), key) == {"oauth_token": 1},
                      f"{got['location']} account={conn.get('account_ref')}")
        bound = must(http.put(f"/mcp/credentials/workers/{WORKER}/servers/{key}",
                              headers=owner.headers, json={"credential_id": conn.get("id")}),
                     f"bind {key}")
        ctx["bound"][key] = bound.get("ready")
    reseeded = seed(lane_pack(ctx))
    report.record("C-2 gắn kết nối cho worker ⇒ cài lại gói phát hành cả 2 quy trình",
                  sorted(reseeded.get("published") or []) == sorted(ctx["wf"].values()),
                  f"published={reseeded.get('published')} {reseeded.get('unpublished') or ''}")


def scenario_refresh(ctx: dict, report: L.Report) -> None:
    L.step("R — làm mới token hãng: token sắp hết hạn + lịch job:vendor-oauth-refresh")
    cid = ctx["connections"]["acme-social"]
    L.sql(f"UPDATE mcp_credentials SET expires_at = NOW() + interval '5 minutes' "
          f"WHERE id = '{cid}'")  # simulated clock: the token is now inside the lead window
    before = X.vendor_ops()
    X.temporal("schedule", "trigger", "--schedule-id", "job:vendor-oauth-refresh")
    fresh = X.wait(lambda: L.sql(
        f"SELECT (expires_at > NOW() + interval '30 minutes' AND last_refreshed_at IS NOT NULL)"
        f"::text FROM mcp_credentials WHERE id = '{cid}'") == "true", timeout=180)
    report.record("R-1 tick làm mới ⇒ hạn mới, last_refreshed_at, đúng 1 lần gọi token ở hãng",
                  bool(fresh) and X.ops_delta(before, X.vendor_ops(), "acme-social")
                  == {"oauth_token": 1},
                  L.sql(f"SELECT status||' exp='||expires_at::text||' refreshed='||"
                        f"COALESCE(last_refreshed_at::text,'-') FROM mcp_credentials "
                        f"WHERE id = '{cid}'"))


def start_run(ctx: dict, workflow: str, inputs: dict) -> str:
    run_id = must(ctx["http"].post("/runs", headers=ctx["owner"].headers, json={
        "workflow_id": workflow, "inputs": inputs}), f"run {workflow}")["run_id"]
    ctx["runs"].append(run_id)
    return run_id


def park(ctx: dict, run_id: str) -> dict:
    L.wait_for(lambda: L.run_status(run_id) in ("awaiting_approval", "failed", "succeeded",
                                                "degraded"), timeout=240, what="park")
    run = must(ctx["http"].get(f"/runs/{run_id}", headers=ctx["owner"].headers), "run")
    pending = [a for a in run.get("approvals") or [] if a.get("status") == "pending"]
    return pending[0] if pending else {}


def decide(ctx: dict, approval: dict, status: str, run_id: str) -> str:
    must(ctx["http"].post(f"/approvals/{approval['approval_id']}/decide",
                          headers=ctx["approver"].headers,
                          json={"status": status, "comment": None}), "decide")
    L.wait_for(lambda: L.run_status(run_id) in ("failed", "succeeded", "degraded", "cancelled",
                                                "rejected"), timeout=240, what="run end")
    return L.run_status(run_id)


def bindings(approval: dict) -> list[dict]:
    return list((approval.get("payload") or approval.get("payload_json") or {})
                .get("egress_bindings") or [])


def scenario_flows(ctx: dict, report: L.Report) -> None:
    L.step("F — DAG thật: đọc → duyệt (gắn hash) → 1 lần trả lời công khai · duyệt → 1 tin trực tiếp")
    text = "Cảm ơn anh chị đã quan tâm! Shop giao trong ngày ạ."
    o0 = X.vendor_ops()
    run_id = start_run(ctx, ctx["wf"]["reply"], {"mention_id": "MEN-MOCK-1", "reply_text": text})
    approval = park(ctx, run_id)
    o1 = X.vendor_ops()
    b = bindings(approval)
    report.record("F-1 đọc qua cổng ngoài; dừng ở bước duyệt; 0 lần ghi; thẻ duyệt gắn hash + cờ "
                  "\"nội dung từ bên ngoài\"",
                  X.ops_delta(o0, o1, "acme-social") == {"list_mentions": 1} and len(b) == 1
                  and b[0].get("external_content") is True and b[0].get("tool") == "reply_mention",
                  f"{X.ops_delta(o0, o1, 'acme-social')} binding={b}")
    status = decide(ctx, approval, "approved", run_id)
    delta = X.ops_delta(o1, X.vendor_ops(), "acme-social")
    audit = L.sql(f"SELECT concat_ws('|', payload_json::jsonb->>'zone', payload_json::jsonb->>"
                  f"'approved_by', payload_json::jsonb->>'content_hash') FROM audit_events WHERE "
                  f"run_id='{run_id}' AND event_type='tool.call.succeeded' AND "
                  f"payload_json::jsonb->>'tool'='reply_mention'")
    report.record("F-2 người duyệt đồng ý ⇒ run succeeded, hãng nhận ĐÚNG 1 lần trả lời; audit "
                  "zone=external + người duyệt + hash khớp thẻ",
                  status == "succeeded" and delta == {"reply_mention": 1}
                  and audit == f"external|{APPROVER}|{b[0]['content_hash'] if b else ''}",
                  f"status={status} delta={delta} audit={audit}")
    who = L.sql(f"SELECT string_agg(DISTINCT identity_sub, ',') FROM tool_invocations "
                f"WHERE run_id='{run_id}'")
    report.record("F-3 mọi lời gọi chạy bằng kết nối của CHỦ quy trình", who == OWNER, who)
    o2 = X.vendor_ops()
    run_id = start_run(ctx, ctx["wf"]["dm"], {"user_id": "ZUSER-MOCK-1",
                                              "dm_text": "Đơn của anh chị đã sẵn sàng ạ."})
    approval = park(ctx, run_id)
    held = X.ops_delta(o2, X.vendor_ops(), "zalo-oa")
    status = decide(ctx, approval, "approved", run_id)
    delta = X.ops_delta(o2, X.vendor_ops(), "zalo-oa")
    report.record("F-4 tin trực tiếp (zalo-oa): 0 lần gửi trước duyệt, ĐÚNG 1 lần sau duyệt",
                  not held and status == "succeeded" and delta == {"send_cs_message": 1},
                  f"held={held} status={status} delta={delta} binding={bindings(approval)}")


def scenario_teardown(ctx: dict, report: L.Report) -> None:
    L.step("T — ngắt kết nối hãng (thu hồi ở hãng + gỡ khỏi mọi bước)")
    before = X.vendor_ops()
    results = {}
    for key, cid in list(ctx["connections"].items()):
        if cid:
            r = ctx["http"].delete(f"/integrations/vendor-oauth/connections/{cid}",
                                   headers=ctx["owner"].headers)
            results[key] = (r.status_code, (r.json() if r.status_code < 300 else {}).get(
                "vendor_revoke"))
    after = X.vendor_ops()
    report.record("T-1 ngắt kết nối ⇒ thu hồi ở hãng (acme-social có API thu hồi: 1 lần)",
                  results.get("acme-social") == (200, "revoked")
                  and X.ops_delta(before, after, "acme-social") == {"oauth_revoke": 1},
                  f"{results} acme={X.ops_delta(before, after, 'acme-social')}")
    ctx["connections"].clear()


SCENARIOS = [("S", scenario_setup), ("U", scenario_portal), ("C", scenario_connect),
             ("R", scenario_refresh), ("F", scenario_flows), *SEC.SCENARIOS]


def main() -> int:
    L._assert_sandbox()
    report = L.Report()
    ctx: dict = {"http": L._client(), "owner": L.Session(OWNER),
                 "approver": L.Session(APPROVER), "admin": L.Session(ADMIN),
                 "connections": {}, "bound": {}, "runs": [], "codes": [], "responses": [],
                 "started": time.time(), "stamp": int(time.time()), "wf": {}, "tenant": TENANT, "owner_sub": OWNER,
                 "approver_sub": APPROVER, "worker": WORKER, "helpers": sys.modules[__name__]}
    ctx["http"].timeout = 200
    ctx["http"].event_hooks["response"] = [lambda r: ctx["responses"].append(r.read())]
    try:
        for name, scenario in SCENARIOS:
            try:
                scenario(ctx, report)
            except Exception as exc:  # noqa: BLE001 — one failure is reported, the rest still run
                report.record(f"{name} chạy tới cuối", False, f"{type(exc).__name__}: {exc}")
                if name in ("S", "C"):
                    break
    finally:
        X.drop_probe_pods()
        for vendor, tool in (("acme-social", "list_mentions"), ("acme-social", "reply_mention")):
            try:
                X.set_mode(vendor, tool, "default")
            except RuntimeError:
                pass
        scenario_teardown(ctx, report)
        SEC.scenario_token_scan(ctx, report)  # after everything: the full corpus
    failed = report.failed
    print(f"\n{len(report.rows) - len(failed)}/{len(report.rows)} checks passed")
    for row in failed:
        print(f"  FAIL {row.name} — {row.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
