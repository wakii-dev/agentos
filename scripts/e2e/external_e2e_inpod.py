"""In-pod half of the `external` E2E lane (spec mcp-external-gateway T-12).

Runs INSIDE the ``agentos-worker`` pod (``python -c <this file> <phase>``, request JSON on
stdin, one JSON answer on stdout) so every check goes through the REAL code path of a
worker activity: ``activities.mcp_call`` → hub → external gateway → adapter → in-zone mock.
It never prints a token: the vendor token stays in the vault, the runtime JWT inside the
hub, and a caller-supplied JWT (``gateway_auth``) is only sent, never echoed.

Phases (``argv[1]``):
  setup     the lane's synthetic workflow (in-pod usages) + credential bindings
  new_run   one ``runs`` row of that workflow (status running)
  approve   an APPROVED approval of a run whose binding covers given write arguments
  call      one ``mcp_call`` activity → {ok, reason, code, message, keys, reused, ms}
  burst     N concurrent reads → {ok, failed, ms}
  fetch     ``http_gateway.fetch`` to a vendor host → {refused, error}
  tcp       TCP probes from this pod → {target: verdict}
  gateway_auth  tools/list on the external gateway without / with a given JWT → statuses
  metrics   which of the given metric names this worker's /metrics exposes
"""
import asyncio
import json
import socket
import sys
import time
import urllib.error
import urllib.request

REQ = json.loads(sys.stdin.read() or "{}")
PHASE = sys.argv[1]
GATEWAY = "http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp"


def out(doc):
    print("E2E-RESULT " + json.dumps(doc, ensure_ascii=False, default=str))


def _store():
    from services.runtime.store import Store

    return Store()


def setup():
    from services.runtime.session_vault import SessionVault
    from services.runtime.tools import mcp_credentials as mc

    store, vault = _store(), SessionVault()
    with store._conn() as c:
        c.cursor().execute(
            "INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, definition_json,"
            " data_classes) VALUES (%s,%s,%s,%s,%s,%s::jsonb,'[\"marketing_public\"]') ON CONFLICT"
            " (id) DO UPDATE SET definition_json = EXCLUDED.definition_json",
            (REQ["workflow_id"], REQ["tenant"], "E2E vùng ngoài (in-pod)", REQ["worker_id"],
             REQ["owner"], json.dumps(REQ["definition"])))
        c.commit()
        for usage, server in REQ["usages"].items():
            mc.bind_credential(c, vault, tenant_id=REQ["tenant"], workflow_id=REQ["workflow_id"],
                               usage_id=usage, server_key=server,
                               credential_id=REQ["credentials"][server], actor=REQ["owner"])
    out({"ok": True})


def new_run():
    store = _store()
    with store._conn() as c:
        c.cursor().execute(
            "INSERT INTO runs (run_id, tenant_id, workflow_id, worker_id, status, initiator) "
            "VALUES (%s,%s,%s,%s,'running',%s)", (REQ["run_id"], REQ["tenant"],
                                                  REQ["workflow_id"], REQ["worker_id"],
                                                  f"user:{REQ['owner']}"))
        c.commit()
    out({"ok": True})


def approve():
    from services.runtime.tools.mcp_egress_bindings import bound_account
    from services.runtime.tools.mcp_egress_guard import BINDINGS_KEY, approval_binding

    store = _store()
    with store._conn() as c:
        # T-13 A7: the hash binds the vendor connection the write is sent as.
        account = bound_account(c, tenant_id=REQ["tenant"], server_key=REQ["server"],
                                usage_id=REQ["step_id"], run_id=REQ["run_id"])
        binding = approval_binding(step_id=REQ["step_id"], server_key=REQ["server"],
                                   tool_name=REQ["tool"], arguments=REQ["arguments"],
                                   untrusted_sources=tuple(REQ.get("untrusted") or ()),
                                   account=account)
        c.cursor().execute(
            "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
            "payload_json, decided_by, decided_at, created_at, tenant_id) VALUES "
            "(%s,%s,'approve','finance.approver','approved',%s::jsonb,%s,NOW(),NOW(),%s)",
            (REQ["approval_id"], REQ["run_id"], json.dumps({BINDINGS_KEY: [binding]}),
             REQ["approver"], REQ["tenant"]))
        c.commit()
    out({"ok": True, "content_hash": binding["content_hash"]})


async def _call(store, vault, run_id, step_id, server, tool, arguments, effects):
    from services.runtime.activities import mcp_call as m

    ctx = {"store": store, "run_id": run_id, "vars": {"chain": REQ["tenant"]}, "vault": vault,
           "inputs": {"initiator": REQ["owner"], "worker_id": REQ["worker_id"]}}
    t0 = time.monotonic()
    try:
        r = await m.mcp_call(ctx, run_id=run_id, step_id=step_id, server=server, tool=tool,
                             arguments=arguments, compiled_effects=effects,
                             idempotency="run_step" if effects == "write" else "none")
        data = (r.get("output") or {}).get("data") or {}
        return {"ok": True, "keys": sorted(data), "provenance": r.get("provenance"),
                "reused": r.get("reused"), "ms": int((time.monotonic() - t0) * 1000)}
    except m.McpCallActivityError as exc:
        return {"ok": False, "reason": exc.reason, "code": getattr(exc, "code", None),
                "message": str(exc)[:300], "ms": int((time.monotonic() - t0) * 1000)}


def call():
    from services.runtime.session_vault import SessionVault

    out(asyncio.run(_call(_store(), SessionVault(), REQ["run_id"], REQ["step_id"],
                          REQ["server"], REQ["tool"], REQ.get("arguments") or {},
                          REQ["effects"])))


def burst():
    from services.runtime.session_vault import SessionVault

    store, vault = _store(), SessionVault()

    async def go():
        t0 = time.monotonic()
        args = REQ.get("arguments") or {}
        rs = await asyncio.gather(*[_call(store, vault, REQ["run_id"], REQ["step_id"],
                                          REQ["server"], REQ["tool"], args, "read")
                                    for _ in range(REQ["n"])])
        return rs, int((time.monotonic() - t0) * 1000)

    rs, ms = asyncio.run(go())
    out({"ok": sum(1 for r in rs if r["ok"]), "failed": [r for r in rs if not r["ok"]][:3],
         "ms": ms})


def fetch():
    from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch as gw_fetch
    import httpx

    async def go():
        async with httpx.AsyncClient(timeout=5.0) as client:
            return await gw_fetch(client, "GET", REQ["url"], cap=10_000,
                                  policy=HttpFetchPolicy(redirect="follow_public"))

    try:
        asyncio.run(go())
        out({"refused": False})
    except Exception as exc:  # noqa: BLE001 — the refusal type is reported, not judged here
        out({"refused": True, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})


def tcp():
    verdicts = {}
    for target in REQ["targets"]:
        host, port = target.rsplit(":", 1)
        try:
            socket.create_connection((host, int(port)), timeout=5).close()
            verdicts[target] = "CONNECTED"
        except socket.timeout:
            verdicts[target] = "BLOCKED (timeout)"
        except OSError as exc:
            verdicts[target] = f"BLOCKED ({type(exc).__name__})"
    out(verdicts)


def gateway_auth():
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
    statuses = {}
    for name, token in (("no_jwt", None), ("api_audience_jwt", REQ.get("jwt"))):
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with urllib.request.urlopen(urllib.request.Request(GATEWAY, data=body,
                                                               headers=headers), timeout=10) as r:
                statuses[name] = r.status
        except urllib.error.HTTPError as exc:
            statuses[name] = exc.code
        except OSError as exc:
            statuses[name] = f"{type(exc).__name__}"
    out(statuses)


def metrics():
    text = urllib.request.urlopen("http://127.0.0.1:9100/metrics", timeout=10).read().decode()
    out({name: (name in text) for name in REQ["names"]})


{"setup": setup, "new_run": new_run, "approve": approve, "call": call, "burst": burst,
 "fetch": fetch, "tcp": tcp, "gateway_auth": gateway_auth, "metrics": metrics}[PHASE]()
