"""Test doubles for the workflow golden runner — a fake ingress + fake in-cluster mocks.

NOT a second platform: the fake answers only the five HTTP shapes the runner speaks
(``/auth/login``, ``POST /runs``, ``GET /runs/{id}``, ``POST /approvals/{id}/decide``) with
the response shapes of ``services/api/routes_runs.py`` / ``routes_approvals.py``, and
the mock stats shape of ``tools/mcp_mock/__init__.py::MockState.stats``. The leave
behaviour (read balance → guard → approval → one ticket) lives HERE, in a test file,
because the runner must not know it (factory R-3).
"""
from __future__ import annotations

import json
from typing import Any

import httpx

BALANCE = {"default": 7, "__negative__": 0}


class FakeMocks:
    """``MockControl`` over in-memory per-server state shaped like ``/__stats``."""

    def __init__(self, *, fail_on: str | None = None):
        self.state: dict[str, dict[str, Any]] = {}
        self.log: list[tuple[str, str]] = []
        self.fail_on = fail_on

    def server(self, key: str) -> dict[str, Any]:
        return self.state.setdefault(key, {"calls": {}, "modes": {}, "writes": [],
                                           "idempotency_keys": []})

    def call(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict:
        from services.runtime.ai.eval.workflow_golden_run import MockControlError

        self.log.append((method, url))
        if self.fail_on and self.fail_on in url:
            raise MockControlError(f"{method} {url}: exit 1: boom")
        key = url.split("mcp-mock-")[1].split(".")[0]
        srv = self.server(key)
        if url.endswith("/__reset"):
            self.state[key] = {"calls": {}, "modes": {}, "writes": [], "idempotency_keys": []}
            return {"ok": True}
        if url.endswith("/__fixture"):
            srv["modes"].update(body or {})
            return {"ok": True, "modes": dict(srv["modes"])}
        return json.loads(json.dumps({"server": key, **srv}))

    def tool(self, server: str, qualified: str, *, write: bool = False) -> str:
        srv = self.server(server)
        srv["calls"][qualified] = srv["calls"].get(qualified, 0) + 1
        if write:
            srv["writes"].append({"tool": qualified, "audit_ref": "AUD-MOCK-1",
                                  "idempotency_key": True})
        return srv["modes"].get(qualified, "default")


class FakePlatform:
    """The engine's observable behaviour for the leave pack, through fake HTTP."""

    def __init__(self, mocks: FakeMocks, *, write_before_approval: bool = False,
                 fail_5xx_on_get: int = 0, running_polls: int = 0,
                 decide_lag_polls: int = 0):
        self.mocks = mocks
        self.runs: dict[str, dict[str, Any]] = {}
        self.logins: list[str] = []
        self.requests: list[tuple[str, str, str]] = []
        self.write_before_approval = write_before_approval
        self.fail_5xx_on_get = fail_5xx_on_get
        self.running_polls = running_polls
        self._polls: dict[str, int] = {}
        #: polls during which a decided run still reads ``awaiting_approval`` — the
        #: engine applies a decision asynchronously (Temporal signal), as on kind.
        self.decide_lag_polls = decide_lag_polls
        self._lag: dict[str, int] = {}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport(), base_url="https://agentos.test:8443")

    def _user(self, request: httpx.Request) -> str:
        return request.headers.get("Authorization", "").removeprefix("Bearer tok-")

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api")
        body = json.loads(request.content or b"{}")
        if path == "/auth/login":
            self.logins.append(body["username"])
            return httpx.Response(200, json={"access_token": f"tok-{body['username']}"})
        self.requests.append((request.method, path, self._user(request)))
        if request.method == "POST" and path == "/runs":
            return self._start(body, self._user(request))
        if request.method == "GET" and path.endswith("/summary"):
            return httpx.Response(404, json={"detail": "run has no summary yet"})
        if request.method == "GET" and path.startswith("/runs/"):
            if self.fail_5xx_on_get:
                self.fail_5xx_on_get -= 1
                return httpx.Response(503, json={"detail": "busy"})
            run_id = path.split("/")[2]
            seen = self._polls.get(run_id, 0)
            self._polls[run_id] = seen + 1
            if seen < self.running_polls:
                return httpx.Response(200, json={**self.runs[run_id], "status": "running"})
            if self._lag.get(run_id, 0) > 0:
                self._lag[run_id] -= 1
                return httpx.Response(200, json={**self.runs[run_id],
                                                 "status": "awaiting_approval"})
            return httpx.Response(200, json=self.runs[run_id])
        if request.method == "POST" and path.startswith("/approvals/"):
            return self._decide(path.split("/")[2], body, self._user(request))
        return httpx.Response(404, json={"detail": "no route"})

    def _start(self, body: dict[str, Any], user: str) -> httpx.Response:
        run_id = f"run_{len(self.runs) + 1:03d}"
        inputs = body["inputs"]
        mode = self.mocks.tool("inside", "inside.leave_balance")
        balance = BALANCE[mode]
        run: dict[str, Any] = {"run_id": run_id, "workflow_id": body["workflow_id"],
                               "initiator": user, "inputs": inputs, "error": None,
                               "outputs": {"check_balance": {"balance_days": balance}},
                               "steps": [{"step_id": "check_balance", "status": "succeeded",
                                          "outputs": {"balance_days": balance}}],
                               "approvals": []}
        if self.write_before_approval:
            self.mocks.tool("ssc", "ssc.ticket_create", write=True)
        if balance >= int(inputs["days"]):
            run["status"] = "awaiting_approval"
            run["approvals"].append({"approval_id": f"appr_{run_id}",
                                     "step_id": "manager_approval", "status": "pending",
                                     "payload_json": {"requester": user}})
        else:
            run["status"] = "degraded"
            run["error"] = "Số dư phép không đủ"
            run["approvals"].append({"approval_id": f"appr_{run_id}",
                                     "step_id": "manager_approval", "status": "approved",
                                     "decided_by": "system"})
        self.runs[run_id] = run
        return httpx.Response(200, json={"run_id": run_id, "workflow_version_id": "wv_1"})

    def _decide(self, approval_id: str, body: dict[str, Any], user: str) -> httpx.Response:
        run = self.runs[approval_id.removeprefix("appr_")]
        if user == run["initiator"]:
            return httpx.Response(403, json={"detail": "initiator may not decide"})
        run["approvals"][0].update(status=body["status"], decided_by=user)
        self._lag[run["run_id"]] = self.decide_lag_polls
        if body["status"] == "approved":
            self.mocks.tool("ssc", "ssc.ticket_create", write=True)
            run["outputs"]["create_ticket"] = {"ticket_id": "SSC-0001", "url": "https://x.test/1"}
            run["status"] = "succeeded"
        else:
            run["status"] = "failed"
        return httpx.Response(200, json={"ok": True})
