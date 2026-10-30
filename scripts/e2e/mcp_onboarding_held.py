"""mcp_onboarding lane — T-4 on a ``skill_owner_secret`` server (GitLab #1585).

Split from ``mcp_onboarding_e2e.py`` (size budget). Since #1585, activating a taught workflow
whose MCP step calls an owner-secret server with no bound connection is NOT a dead end: the
workflow is kept at ``tested`` (owner set, schedule off) and ``POST /teach/{sid}/activate``
answers 409 with ``workflow_id`` + ``missing[]``. The lane then does what the owner does in
the Portal (``WorkflowConnectionsPanel``): register a (fake) PAT per system through
``/mcp/credentials``, bind every missing step of THAT workflow, publish it — and the rest of
the lane (R/C/G) runs on the published workflow. A server that is not owner-secret ⇒ the
activation answers 200 as before.

Binding needs an OWNER: ``skill_owner_secret`` resolves it from the worker (else the
workflow), so the lane assigns its workflow to a personal worker the lane user owns
(``POST /workers`` makes the caller the owner), reused by name across runs.
"""
from __future__ import annotations

import datetime as dt
import json
import traceback

import device_e2e_lib as L
import device_recon_e2e as R

PREFIX = "e2e-onb-"
LANE_WORKER = "An Nhận Việc"
#: Obviously fake, test-only PAT (the mocks never check it); never printed.
FAKE_PAT = "e2e-fake-onboarding-pat-not-a-secret"  # noqa: S105 — obviously fake mock value


def where(exc: BaseException) -> str:
    """``file:line in func`` of the innermost frames — an unexpected exception is
    reported with WHERE it happened (the lane log has no traceback)."""
    frames = traceback.extract_tb(exc.__traceback__)[-3:]
    return " ← ".join(f"{f.filename.rsplit('/', 1)[-1]}:{f.lineno} in {f.name}"
                      for f in reversed(frames)) or "?"


def lane_worker(ctx: dict, username: str) -> str:
    """The lane user's own personal worker — reused by name, created on first run."""
    http, s = ctx["http"], ctx["token"]
    items = R.must(http.get("/workers", headers=s.headers, params={
        "status": "active", "q": LANE_WORKER, "limit": 50}), "list workers")["items"]
    for item in items:
        if item.get("display_name") == LANE_WORKER and item.get("owner_sub") == username:
            return str(item["worker_id"])
    created = R.must(http.post("/workers", headers=s.headers,
                               json={"display_name": LANE_WORKER}), "create lane worker")
    return str(created["worker_id"])


def problem_of(answer) -> dict:
    try:
        body = answer.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def bind_owner_connections(ctx: dict, report: L.Report, workflow_id: str,
                           missing: list[dict]) -> bool:
    """Register one fake PAT per missing system and bind it to every missing step."""
    http, s = ctx["http"], ctx["token"]
    mine = R.must(http.get("/mcp/credentials", headers=s.headers), "list credentials")
    consent = {srv["server_key"]: (srv.get("consent") or mine.get("consent") or {})
               for srv in mine.get("servers") or []}
    for item in mine.get("items") or []:   # a previous run's lane PAT: revoke, start clean
        if str(item.get("label") or "").startswith(PREFIX) and item.get("status") == "active":
            R.must(http.delete(f"/mcp/credentials/{item['id']}", headers=s.headers), "revoke")
    expires = (dt.datetime.now(dt.UTC) + dt.timedelta(days=30)).isoformat()
    creds: dict[str, str] = {}
    answers: list[str] = []
    for server in sorted({m["server_key"] for m in missing}):
        cred = R.must(http.post("/mcp/credentials", headers=s.headers, json={
            "server_key": server, "secret": FAKE_PAT, "label": f"{PREFIX}{server}",
            "expires_at": expires,
            "consent_text_version": (consent.get(server) or {}).get("version", "")}),
            f"register credential {server}")
        creds[server] = str(cred["id"])
        answers.append(json.dumps(cred))
        ctx.setdefault("credentials", []).append(cred["id"])
    report.record("T-4 chủ sở hữu đăng ký PAT (giả) cho mỗi hệ thống thiếu, phản hồi "
                  "KHÔNG chứa giá trị PAT",
                  bool(creds) and not any(FAKE_PAT in a for a in answers),
                  f"servers={sorted(creds)}")
    for m in missing:
        R.must(http.put(f"/mcp/credentials/workflows/{workflow_id}/usages/{m['usage_id']}",
                        headers=s.headers, json={"server_key": m["server_key"],
                                                 "credential_id": creds[m["server_key"]]}),
               f"bind {m['usage_id']}")
    ready = R.must(http.get(f"/mcp/credentials/workflows/{workflow_id}", headers=s.headers),
                   "readiness")
    usages = {u["usage_id"]: u["status"] for u in ready.get("usages") or []}
    report.record("T-4 gắn kết nối cho từng bước thiếu ⇒ quy trình sẵn sàng",
                  bool(ready.get("ready")) and set(usages.values()) == {"ready"},
                  json.dumps(usages))
    return bool(ready.get("ready"))


def activate_to_published(ctx: dict, report: L.Report, answer) -> str:
    """The activation answer → the PUBLISHED workflow id (``""`` = nothing to run).

    409 + ``workflow_id`` ⇒ held (#1585): check the row, bind, publish. 200 ⇒ published."""
    http, s = ctx["http"], ctx["token"]
    body = problem_of(answer)
    if not (answer.status_code == 409 and body.get("workflow_id")):
        workflow_id = str((body.get("data") or {}).get("workflow_id") or "")
        report.record("T-4 kích hoạt ⇒ quy trình published", answer.status_code == 200
                      and workflow_id.startswith("wf_"),
                      f"HTTP {answer.status_code} {workflow_id or answer.text[:300]}")
        return workflow_id
    workflow_id = str(body["workflow_id"])
    missing = [m for m in body.get("missing") or [] if isinstance(m, dict)]
    row = L.sql(f"SELECT status || '|' || COALESCE(worker_id, '') FROM workflows "
                f"WHERE id = '{workflow_id}'")
    report.record("T-4 kích hoạt bước MCP chưa có kết nối ⇒ 409 giữ quy trình ở tested "
                  "(có chủ) kèm workflow_id + missing[]",
                  body.get("reason") == "mcp_credential" and bool(missing)
                  and row == f"tested|{ctx['worker_id']}"
                  and all(m.get("usage_id") and m.get("server_key") for m in missing),
                  f"row={row} missing={[m.get('usage_id') for m in missing]}")
    if not missing or not bind_owner_connections(ctx, report, workflow_id, missing):
        return ""
    published = http.post(f"/workflows/{workflow_id}/publish", headers=s.headers)
    status = L.sql(f"SELECT status FROM workflows WHERE id = '{workflow_id}'")
    report.record("T-4 gắn xong ⇒ phát hành 200, quy trình published",
                  published.status_code == 200 and status == "published",
                  f"HTTP {published.status_code} status={status} {published.text[:200]}")
    return workflow_id if status == "published" else ""
