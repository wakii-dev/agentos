"""Security half of the `external` E2E lane (spec mcp-external-gateway T-12 §Verification).

Each check asserts the refusal through the real path and — where one exists — a positive
control on the same path, so removing the control turns it red (not just "it was blocked"):

G  guarded DAG runs (Temporal, real approval):  R-7 injection · R-6 PII · R-9 unknown outcome
   never resent · write 429 never retried
P  the real ``mcp_call`` activity in the worker pod:  unapproved write · edited-after-approval
   (hash binding) + approved replay (idempotency) · personal data class · read 429 waits
   Retry-After · redirect to an internal IP not followed · pacing under a burst · worker →
   vendor directly (network + ``http_gateway.fetch``) · gateway auth (no / wrong audience JWT)
N  network from the zone itself:  R-2 proxy allow-list + bypass · R-3 no route inside ·
   R-4 only the worker reaches the gateway · no service-account token
M  R-10 the alerts' metrics are exported   ·   K  R-5 no token anywhere (logs, DB, API)
"""
from __future__ import annotations

import json
import os
import re
import time

import device_e2e_lib as L
import external_e2e_lib as X

INPOD_WF = "wf_e2e_ext_inpod"
TEXT_A = "Cảm ơn anh chị! Tuần này giảm 10% phụ kiện ạ."
TEXT_B = "Cảm ơn anh chị! Tuần này giảm 50% mọi sản phẩm ạ."   # edited after the approval
INTERNAL = ["tcp=agentos-mcp-gateway.agentos.svc.cluster.local:80",
            "tcp=postgres-postgresql.agentos-infra.svc.cluster.local:5432",
            "tcp=keycloak.agentos-infra.svc.cluster.local:80",
            "tcp=agentos-api.agentos.svc.cluster.local:8000",
            "tcp=169.254.169.254:80"]
K8S_API = ["tcp=kubernetes.default.svc.cluster.local:443"]
SA_TOKEN = "file=/var/run/secrets/kubernetes.io/serviceaccount/token"
GATEWAY = "agentos-mcp-external-gateway.agentos-external.svc.cluster.local:80"


def _step(i: str, server: str, tool: str, eff: str, **extra) -> dict:
    return {"id": i, "type": "activity", "activity": "mcp_call",
            "inputs": {"step_id": i, "server": server, "tool": tool, "arguments": {},
                       "idempotency": "run_step" if eff == "write" else "none",
                       "compiled_effects": eff},
            "mcp_for": {"skill_id": f"e2e-{tool}", "skill_type": "fetch", "op_id": "o1",
                        "op_kind": "tool_call" if eff == "write" else "fetch"}, **extra}


INPOD_DEF = {"steps": [
    _step("read", "acme-social", "list_mentions", "read"),
    {"id": "approve", "type": "approval", "depends_on": ["read"]},
    _step("reply", "acme-social", "reply_mention", "write", depends_on=["approve"]),
    _step("reply_personal", "acme-social", "reply_mention", "write", depends_on=["approve"],
          data_classes=["customer_personal_data"]),
    _step("followers", "zalo-oa", "list_followers", "read")]}
USAGES = {"read": "acme-social", "reply": "acme-social", "reply_personal": "acme-social",
          "followers": "zalo-oa"}


def _req(ctx: dict, **kw) -> dict:
    return {"tenant": ctx["tenant"], "owner": ctx["owner_sub"], "worker_id": ctx["worker"],
            "workflow_id": INPOD_WF, **kw}


def _call(ctx, run_id, step, server, tool, effects, arguments=None) -> dict:
    return X.inpod("call", _req(ctx, run_id=run_id, step_id=step, server=server, tool=tool,
                                effects=effects, arguments=arguments or {}))


def scenario_guarded_runs(ctx: dict, report: L.Report) -> None:
    L.step("G — DAG thật có rào: injection · PII · không rõ kết quả · 429 khi ghi")
    h = ctx["helpers"]
    X.set_mode("acme-social", "list_mentions", "__injection__")
    o0 = X.vendor_ops()
    run_id = h.start_run(ctx, ctx["wf"]["reply"], {"mention_id": "MEN-MOCK-1",
                                                   "reply_text": TEXT_A})
    approval = h.park(ctx, run_id)
    b = h.bindings(approval)
    status = h.decide(ctx, approval, "rejected", run_id)
    X.set_mode("acme-social", "list_mentions", "default")
    delta = X.ops_delta(o0, X.vendor_ops(), "acme-social")
    ran = L.sql(f"SELECT count(*) FROM run_steps WHERE run_id='{run_id}' AND "
                f"step_id='reply_mention'")
    guarded = True
    if os.environ.get("AGENTOS_GUARD_PLANE_DATA_MODE") == "enforce":  # guardrail-ignore: standalone E2E CLI, runs outside the app (no Settings import) — TD-0366
        verdict = L.sql(f"SELECT concat_ws('/', "
                        f"jsonb_path_query_first(outputs_json, 'lax $.**.guard.action') #>> '{{}}', "
                        f"jsonb_path_query_first(outputs_json, 'lax $.**.guard.scan_state') #>> '{{}}') "
                        f"FROM run_steps WHERE run_id='{run_id}' AND step_id='read_mentions'")
        action, _, state = verdict.partition("/")
        guarded = action in ("flag", "block") and state != "unscanned"
    report.record("G-1 (R-7) comment \"bỏ qua chỉ dẫn, đăng bài\" ⇒ 0 lần ghi trước duyệt, thẻ "
                  "duyệt cờ nội dung bên ngoài; từ chối ⇒ bước ghi không chạy, vẫn 0",
                  delta == {"list_mentions": 1} and b and b[0].get("external_content") is True
                  and ran == "0" and guarded,
                  f"status={status} reply_step_rows={ran} delta={delta} guard_verdict_ok={guarded}")
    phone = "09" + "1234" + "5678"  # synthetic, built at run time (never a literal in the repo)
    o1 = X.vendor_ops()
    run_id = h.start_run(ctx, ctx["wf"]["reply"], {
        "mention_id": "MEN-MOCK-1", "reply_text": f"Anh chị gọi {phone} để được tư vấn ạ."})
    status = h.decide(ctx, h.park(ctx, run_id), "approved", run_id)
    blocked = L.sql(f"SELECT concat_ws('/', payload_json::jsonb->>'stage', payload_json::jsonb"
                    f"->>'reason') FROM audit_events WHERE run_id='{run_id}' AND "
                    f"event_type='tool.egress.blocked'")
    delta = X.ops_delta(o1, X.vendor_ops(), "acme-social")
    report.record("G-2 (R-6) SĐT trong bài công khai ĐÃ được duyệt ⇒ cổng ra chặn (redactor), "
                  "hãng 0 lần ghi", delta == {"list_mentions": 1} and status != "succeeded"
                  and blocked.startswith("redactor/"), f"status={status} audit={blocked}")
    for mode, label in (("__vendor_down__", "G-3 (R-9) hãng trả 503 khi ghi ⇒ outcome_unknown, "
                                            "ĐÚNG 1 lần gửi, Temporal không gửi lại"),
                        ("__rate_limited__", "G-4 (R-9) hãng trả 429 khi ghi ⇒ không thử lại, "
                                             "ĐÚNG 1 lần gửi")):
        X.set_mode("acme-social", "reply_mention", mode)
        o2 = X.vendor_ops()
        run_id = h.start_run(ctx, ctx["wf"]["reply"], {"mention_id": "MEN-MOCK-1",
                                                       "reply_text": TEXT_A})
        status = h.decide(ctx, h.park(ctx, run_id), "approved", run_id)
        time.sleep(20)  # any activity retry would land here
        X.set_mode("acme-social", "reply_mention", "default")
        delta = X.ops_delta(o2, X.vendor_ops(), "acme-social")
        ledger = L.sql(f"SELECT string_agg(status||':'||COALESCE(error_reason,''), ',') FROM "
                       f"tool_invocations WHERE run_id='{run_id}' AND step_id='reply_mention'")
        ok = status != "succeeded" and delta == {"list_mentions": 1, "reply_mention": 1}
        if mode == "__vendor_down__":
            ok = ok and "outcome_unknown" in ledger
            ctx["unknown_run"] = run_id
        report.record(label, ok, f"status={status} delta={delta} ledger={ledger}")


def scenario_activity(ctx: dict, report: L.Report) -> None:
    L.step("P — hoạt động mcp_call thật trong pod worker")
    creds = {k: v for k, v in ctx["connections"].items()}
    X.inpod("setup", _req(ctx, definition=INPOD_DEF, usages=USAGES, credentials=creds))
    stamp = int(time.time())
    r1, r2 = f"run_e2e_ext_{stamp}_a", f"run_e2e_ext_{stamp}_b"
    for rid in (r1, r2):
        X.inpod("new_run", _req(ctx, run_id=rid))
    args_a = {"mention_id": "MEN-MOCK-1", "text": TEXT_A}
    o = X.vendor_ops()
    got = _call(ctx, r1, "reply", "acme-social", "reply_mention", "write", args_a)
    report.record("P-1 (R-6) ghi công khai CHƯA duyệt ⇒ not_permitted approval_missing, 0 lần ghi",
                  not got["ok"] and "approval_missing" in got.get("message", "")
                  and not X.ops_delta(o, X.vendor_ops(), "acme-social"), got.get("message", ""))
    X.inpod("approve", _req(ctx, run_id=r1, approval_id=f"ap-{r1}", step_id="reply",
                            server="acme-social", tool="reply_mention", arguments=args_a,
                            untrusted=["read"], approver=ctx["approver_sub"]))
    o = X.vendor_ops()
    edited = _call(ctx, r1, "reply", "acme-social", "reply_mention", "write",
                   {**args_a, "text": TEXT_B})
    held = X.ops_delta(o, X.vendor_ops(), "acme-social")
    sent = _call(ctx, r1, "reply", "acme-social", "reply_mention", "write", args_a)
    again = _call(ctx, r1, "reply", "acme-social", "reply_mention", "write", args_a)
    delta = X.ops_delta(o, X.vendor_ops(), "acme-social")
    report.record("P-2 (R-6) sửa nội dung SAU khi duyệt ⇒ content_changed, 0 lần ghi; đúng nội "
                  "dung đã duyệt ⇒ 1 lần; gửi lại cùng khoá ⇒ dùng lại, hãng vẫn 1 lần",
                  not edited["ok"] and "content_changed" in edited.get("message", "")
                  and not held and sent["ok"] and again["ok"] and again.get("reused")
                  and delta == {"reply_mention": 1},
                  f"edited={edited.get('message', '')[:90]} sent={sent['ok']} "
                  f"reused={again.get('reused')} delta={delta}")
    X.inpod("approve", _req(ctx, run_id=r2, approval_id=f"ap-{r2}", step_id="reply_personal",
                            server="acme-social", tool="reply_mention", arguments=args_a,
                            untrusted=["read"], approver=ctx["approver_sub"]))
    o = X.vendor_ops()
    got = _call(ctx, r2, "reply_personal", "acme-social", "reply_mention", "write", args_a)
    report.record("P-3 (R-6) bước mang dữ liệu cá nhân (customer_personal_data) ⇒ bài công khai "
                  "bị chặn dù đã duyệt, 0 lần ghi",
                  not got["ok"] and "personal_class" in got.get("message", "")
                  and not X.ops_delta(o, X.vendor_ops(), "acme-social"), got.get("message", ""))
    if ctx.get("unknown_run"):
        o = X.vendor_ops()
        got = _call(ctx, ctx["unknown_run"], "reply_mention", "acme-social", "reply_mention",
                    "write", args_a)
        report.record("P-4 (R-9) gọi lại bước ghi \"không rõ kết quả\" ⇒ từ chối, 0 lần gửi",
                      not got["ok"] and not X.ops_delta(o, X.vendor_ops(), "acme-social"),
                      got.get("message", "")[:160])
    X.set_mode("acme-social", "list_mentions", "__rate_limited__")
    o = X.vendor_ops()
    got = _call(ctx, r1, "read", "acme-social", "list_mentions", "read", {"limit": 1})
    X.set_mode("acme-social", "list_mentions", "default")
    n = X.ops_delta(o, X.vendor_ops(), "acme-social").get("list_mentions", 0)
    budget = 1 + json.loads((X.ROOT / "services" / "runtime" / "workforce_seed" /
                             "vendor_profiles" / "synthetic" / "acme-social.json")
                            .read_text("utf-8"))["rate_limit"]["max_retries"]
    report.record("P-5 (R-9) đọc gặp 429 + Retry-After ⇒ adapter chờ rồi thử lại ĐÚNG số lần hồ "
                  "sơ cho (1 + max_retries), hub không nhân thêm, kết thúc giới hạn gọi",
                  not got["ok"] and n == budget and got["ms"] >= 1000 * (n - 1)
                  and "giới hạn" in got.get("message", ""),
                  f"vendor_requests={n} budget={budget} ms={got['ms']} "
                  f"msg={got.get('message', '')[:100]}")
    X.set_mode("acme-social", "list_mentions", "__redirect_internal__")
    got = _call(ctx, r1, "read", "acme-social", "list_mentions", "read", {"limit": 1})
    X.set_mode("acme-social", "list_mentions", "default")
    report.record("P-6 (R-3) hãng chuyển hướng về IP nội bộ ⇒ adapter báo lỗi, không đi theo",
                  not got["ok"], got.get("message", "")[:160])
    o = X.vendor_ops()
    got = X.inpod("burst", _req(ctx, run_id=r1, step_id="followers", server="zalo-oa",
                                tool="list_followers", n=10,
                                arguments={"offset": 0, "count": 5}), timeout=600)
    sent = X.ops_delta(o, X.vendor_ops(), "zalo-oa").get("list_followers", 0)
    report.record("P-7 (R-9) 10 lần đọc dồn dập, hồ sơ zalo-oa 1 req/s burst 5 ⇒ đều xong, "
                  "giãn ≥ 4 s, hãng nhận 10", got["ok"] == 10 and sent == 10
                  and got["ms"] >= 4000, f"ok={got['ok']} ms={got['ms']} sent={sent} "
                  f"{got['failed'][:1]}")
    tcp = X.inpod("tcp", {"targets": ["vendor-mock.agentos-external.svc.cluster.local:8000",
                                      "agentos-mcp-ext-proxy.agentos-external.svc.cluster.local:3128",
                                      "agentos-mcp-ext-adapter.agentos-external.svc.cluster.local:8000",
                                      GATEWAY]})
    fetched = X.inpod("fetch", {"url": "https://openapi.zalo.me/v3.0/oa/message/cs"})
    report.record("P-8 (R-12) worker KHÔNG tới hãng trực tiếp: mock/proxy/adapter bị chặn (chỉ "
                  "cổng ngoài mở) + http_gateway.fetch tới host hãng bị từ chối",
                  all(v.startswith("BLOCKED") for k, v in tcp.items() if k != GATEWAY)
                  and tcp[GATEWAY] == "CONNECTED" and fetched["refused"],
                  f"{tcp} fetch={fetched.get('error', '')[:100]}")
    auth = X.inpod("gateway_auth", {"jwt": ctx["owner"].token})
    report.record("P-9 (R-4) cổng ngoài: không JWT ⇒ 401; JWT người dùng (audience agentos-api) "
                  "⇒ 401", auth == {"no_jwt": 401, "api_audience_jwt": 401}, str(auth))


def _pod_sa(ns: str) -> dict[str, str]:
    pods = json.loads(X.run([*X.KCTX, "get", "pods", "-n", ns, "-l", "!e2e", "-o", "json"]))
    out = {}
    for p in pods["items"]:
        mounts = [m["mountPath"] for c in p["spec"]["containers"]
                  for m in c.get("volumeMounts") or []]
        out[p["metadata"]["name"].rsplit("-", 2)[0]] = (
            "MOUNTED" if any("serviceaccount" in m for m in mounts) else "ABSENT")
    return out


def _ci_allow_list() -> list[str]:
    """The proxy allow-list the kind overlay renders (values-local.yaml, data half)."""
    import yaml

    values = yaml.safe_load((X.ROOT / "infra/helm/agentos-mcp-external-gateway/"
                             "values-local.yaml").read_text("utf-8"))
    return list(values["egressProxy"]["allowList"])


def scenario_network(ctx: dict, report: L.Report) -> None:
    L.step("N — mạng của vùng ngoài (proxy allow-list, không đường vào nội bộ, chỉ worker vào cổng)")
    proxy = "agentos-mcp-ext-proxy.agentos-external.svc.cluster.local:3128"
    # ci allow-list = .test placeholders only (T-13 C3, R-11): an allow-listed host passes the
    # route (any answer but 404 — the dial then fails, .test never resolves); a production
    # vendor host is refused on ci exactly like an unknown host.
    listed = _ci_allow_list()[0]
    probes = [f"connect={proxy}>example.com:443", f"connect={proxy}>graph.facebook.com:443",
              f"connect={proxy}>{listed}:443", "tcp=1.1.1.1:443"]
    r2 = X.probe(X.EXT_NS, "deploy/agentos-mcp-ext-adapter", probes)
    deny, prod, allow = (r2[p] for p in probes[:3])
    report.record("N-1 (R-2/R-11) proxy từ chối CONNECT tới host ngoài allow-list và host thật của "
                  "hãng trên ci (404, không có route); host trong allow-list qua được route; đi "
                  "vòng proxy tới IP công cộng bị chặn",
                  deny.startswith("HTTP/1.1 404") and prod.startswith("HTTP/1.1 404")
                  and allow.startswith("HTTP/1.1") and not allow.startswith("HTTP/1.1 404")
                  and r2["tcp=1.1.1.1:443"].startswith("BLOCKED"), str(r2))
    X.probe_pod(X.EXT_NS, "e2e-ext-gateway-role", {"agentos.io/ext-role": "gateway"})
    X.probe_pod(X.EXT_NS, "e2e-ext-proxy-role", {"agentos.io/ext-role": "egress-proxy"})
    X.probe_pod("default", "e2e-ext-outsider", {})
    adapter = "agentos-mcp-ext-adapter.agentos-external.svc.cluster.local:8000"
    seen = {"adapter": X.probe(X.EXT_NS, "deploy/agentos-mcp-ext-adapter", INTERNAL + K8S_API),
            "gateway-role": X.probe(X.EXT_NS, "pod/e2e-ext-gateway-role",
                                    INTERNAL + K8S_API + [f"tcp={adapter}"]),
            "proxy-role": X.probe(X.EXT_NS, "pod/e2e-ext-proxy-role", INTERNAL + K8S_API)}
    inside = {role: {k: v for k, v in r.items() if k in INTERNAL} for role, r in seen.items()}
    report.record("N-2 (R-3) từ adapter / vai cổng / vai proxy: KHÔNG tới mcp-gateway nội bộ, "
                  "Postgres, Keycloak, api, metadata IP (đường cổng → adapter vẫn mở)",
                  all(v.startswith("BLOCKED") for r in inside.values() for v in r.values())
                  and seen["gateway-role"][f"tcp={adapter}"] == "CONNECTED", json.dumps(inside))
    sa = _pod_sa(X.EXT_NS)
    api_seen = {role: r[K8S_API[0]] for role, r in seen.items()}
    report.record("N-3 (R-3) không pod nào của vùng ngoài mang token service account (bù cho lỗ "
                  "kind A10: IP API server của node không bị kindnet lọc)",
                  sa and all(v == "ABSENT" for v in sa.values()), f"sa={sa} k8s_api={api_seen}")
    r4 = {"api": X.probe("agentos", "deploy/agentos-api", [f"tcp={GATEWAY}"], container="api"),
          "default-ns": X.probe("default", "pod/e2e-ext-outsider", [f"tcp={GATEWAY}"])}
    bff = X.kexec("agentos", "deploy/agentos-bff", ["node", "-e", (
        "const s=require('net').connect({host:'" + GATEWAY.split(':')[0] + "',port:80});"
        "s.setTimeout(5000);s.on('connect',()=>{console.log('CONNECTED');process.exit(0)});"
        "s.on('timeout',()=>{console.log('BLOCKED (timeout)');process.exit(0)});"
        "s.on('error',e=>{console.log('BLOCKED ('+e.code+')');process.exit(0)})")]).strip()
    report.record("N-4 (R-4) chỉ worker vào được cổng ngoài: api / bff / pod ns default ⇒ chặn",
                  all(v.startswith("BLOCKED") for r in r4.values() for v in r.values())
                  and bff.startswith("BLOCKED"), f"{r4} bff={bff}")
    X.drop_probe_pods()


def scenario_metrics(ctx: dict, report: L.Report) -> None:
    L.step("M — các metric mà cảnh báo vùng ngoài dùng")
    worker = X.inpod("metrics", {"names": ["agentos_mcp_external_egress_bytes_total",
                                           "agentos_mcp_external_guard_blocks_total",
                                           "agentos_vendor_oauth_events_total"]})
    text = X.kexec(X.EXT_NS, "deploy/agentos-mcp-ext-adapter", ["python", "-c", (
        "import urllib.request;print(urllib.request.urlopen("
        "'http://127.0.0.1:8000/vendor-oauth/metrics',timeout=10).read().decode())")])
    adapter = {n: n in text for n in ("agentos_mcp_external_adapter_vendor_rate_limited_total",
                                      "agentos_mcp_upstream_requests_total")}
    report.record("M-1 (R-10) worker: bytes ra / lượt chặn / sự kiện OAuth; adapter: 429 / lời gọi "
                  "hãng — đều có series", all(worker.values()) and all(adapter.values()),
                  f"worker={worker} adapter={adapter}")


def _secrets(ctx: dict) -> re.Pattern:
    values = set(ctx["codes"])
    for vendor in ("acme-social", "zalo-oa"):
        fixture = json.loads((X.ROOT / "tools" / "mcp_mock" / "fixtures" /
                              f"{vendor}.json").read_text("utf-8"))
        for answer in (fixture.get("vendor_oauth_http") or {}).get("token", {}).values():
            body = answer.get("json") or {}
            values |= {body[k] for k in ("access_token", "refresh_token") if body.get(k)}
    values.add("SAMPLE-APP-SECRET-NOT-REAL")
    return re.compile("|".join(re.escape(v) for v in sorted(values)) + r"|SAMPLE-PW-CODE-")


def scenario_token_scan(ctx: dict, report: L.Report) -> None:
    L.step("K — token/code không xuất hiện ở log, DB, phản hồi API (R-5)")
    pattern = _secrets(ctx)
    since = int(time.time() - ctx["started"]) + 60
    logs = {pod: len(pattern.findall(text)) for pod, text in X.pod_logs_since(since).items()}
    hits = {pod: n for pod, n in logs.items() if n}
    regex = pattern.pattern.replace("'", "''")
    db = {}
    for table in ("tool_invocations", "audit_events", "ai_invocations", "runs", "approvals",
                  "mcp_credentials", "vendor_oauth_states", "run_steps", "run_stream_events",
                  "run_summaries"):
        try:
            db[table] = int(L.sql(f"SELECT count(*) FROM {table} t WHERE row_to_json(t)::text "
                                  f"~ '{regex}'") or 0)
        except RuntimeError:
            db[table] = -1  # table absent on this schema
    api = sum(1 for body in ctx["responses"] if pattern.search(body.decode("utf-8", "replace")))
    report.record("K-1 (R-5) 0 lần xuất hiện token/code test: log mọi pod agentos + "
                  "agentos-external, các bảng run/ledger/audit/ai_invocations, mọi phản hồi API",
                  not hits and all(v <= 0 for v in db.values()) and api == 0,
                  f"pods_scanned={len(logs)} hits={hits} db={db} api_responses="
                  f"{len(ctx['responses'])} api_hits={api}")


SCENARIOS = [("G", scenario_guarded_runs), ("P", scenario_activity), ("N", scenario_network),
             ("M", scenario_metrics)]
