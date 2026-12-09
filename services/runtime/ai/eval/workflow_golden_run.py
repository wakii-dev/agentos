"""Per-workflow golden runner — drives the REAL platform through the ingress (factory T-4, R-8).

    python -m services.runtime.ai.eval.workflow_golden_run \
        --golden services/tests/fixtures/workflow_golden/wf_leave_request.jsonl \
        --out tmp/workflow-golden/<ts>/
    python -m services.runtime.ai.eval.workflow_golden_score --golden <same> --run <out>
    python -m services.runtime.ai.eval.workflow_golden_report --run <out>   # | --compare A B

Why the ingress and never ``TestClient``/``uvicorn`` (rules.md §5.8 / §7.1): those bypass
the ingress rewrite, Keycloak, Temporal, the MCP gateway and the mocks — every one of
which has broken a workflow before. Every platform call here is HTTP to
``https://agentos.test:8443/api`` with a real login.

Per case, strictly one at a time (the mocks keep ONE in-memory counter per server, so two
cases in flight would read each other's calls):

1. ``/__reset`` every mock server of the golden, then ``/__fixture`` the case's modes;
2. log in as the case's ``as_user`` and ``POST /runs`` (an ``ho_shared`` pack's workflow
   runs as its tenant instance ``<id>.<tenant>``: ``--tenant``);
3. poll ``GET /runs/{id}`` until it parks (``awaiting_approval``) or ends;
4. on a park: snapshot ``/__stats`` (writes BEFORE any human approval), then decide the
   scripted approval as its approver via ``POST /approvals/{id}/decide`` and poll again;
5. snapshot ``/__stats`` again and append the observation to ``results.jsonl``.

The mocks are ClusterIP-only on purpose (``infra/kind/mcp-mocks.yaml``: never give an
unauthenticated write endpoint an Ingress), so they are driven the way Golden 2 drives
them: from inside the worker pod (:class:`KubectlExecMockControl`). Tests inject a fake.

Credentials: ``--password`` → ``KB_CHECK_PASSWORD`` → ``demo`` for a LOCAL dev host only —
the ONE rule in :mod:`.kb_eval_auth` (R-11), shared with the KB runners.

Resume: ``results.jsonl`` is append-only and read back on start. Budget guard:
``--max-minutes`` stops STARTING cases after the deadline (``stopped_on_budget``); the
worst case (pending × ``--case-timeout``) is printed before the first request.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

import httpx

from services.api.config_tunables import get_kb_eval_auth_env
from services.runtime.ai.chat_card_run_result import CHAT_RESULT_MAX_COLUMNS
from services.runtime.run_summary import SUMMARY_STATUSES

from .kb_eval_auth import (
    PASSWORD_ENV,
    is_local_dev_host,
    load_password_file,
    local_ingress_transport,
    login_with_retry,
    resolve_password,
    tls_verify_for,
)
from .workflow_golden_data import GoldenSet, load_golden, resolve_inputs, target_workflow_id
from .workflow_golden_files import handoff_children, upload_file_inputs

DEFAULT_BASE = "https://agentos.test:8443/api"
TERMINAL = frozenset({"succeeded", "failed", "cancelled", "degraded"})
PARKED = frozenset({"awaiting_approval"})
#: Parked on something a golden cannot script (a login) — recorded as a case error.
STUCK = frozenset({"awaiting_login"})
#: v2 runs live on this machine; any kube target carrying its name is refused.
_V2_MARKER = "agentops"  # naming-ignore: the guard has to name the v2 target to refuse it


class MockControlError(RuntimeError):
    """A mock control call failed — the case cannot be trusted and is recorded as an error."""


class MockControl(Protocol):
    def call(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict: ...


#: Runs INSIDE the worker pod: values arrive as argv, never pasted into program text.
_POD_PY = """
import json, sys, urllib.request
method, url, body = sys.argv[1], sys.argv[2], sys.argv[3]
req = urllib.request.Request(url, method=method, data=(body.encode() if method == "POST" else None),
                             headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=10).read().decode())
"""


class KubectlExecMockControl:
    """Mock control through ``kubectl exec`` into the worker pod (the pod whose
    NetworkPolicy may reach the mocks — the api's deliberately may not)."""

    def __init__(self, *, context: str, namespace: str, deployment: str = "agentos-worker",
                 container: str = "worker", runner: Callable[..., Any] = subprocess.run):
        if _V2_MARKER in f"{context}{namespace}":
            raise ValueError(f"refusing a v2 ({_V2_MARKER}) target — v2 is live here")
        self._prefix = ["kubectl", "--context", context, "exec", f"deploy/{deployment}",
                        "-n", namespace, "-c", container, "--", "python", "-c", _POD_PY]
        self._runner = runner

    def call(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict:
        argv = [*self._prefix, method, url, json.dumps(body or {})]
        done = self._runner(argv, capture_output=True, text=True, timeout=45, check=False)
        if done.returncode != 0:
            raise MockControlError(f"{method} {url}: exit {done.returncode}: "
                                   f"{(done.stderr or '').strip()[-300:]}")
        try:
            return json.loads(done.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise MockControlError(f"{method} {url}: non-JSON reply") from exc


class PlatformClient:
    """``/auth/login`` + run/approval calls; counts every 5xx it sees for the case."""

    def __init__(self, http: httpx.AsyncClient, base_url: str,
                 password: str | Mapping[str, str]):
        """``password``: one for every account, or ``{username: password}``
        (``--password-file``: a shared sandbox where each account has its own)."""
        self._http, self._base, self._password = http, base_url.rstrip("/"), password
        self._tokens: dict[str, str] = {}
        self.http_5xx: list[str] = []

    async def _login(self, username: str) -> str:
        password = self._password
        if not isinstance(password, str):
            if username not in password:
                raise RuntimeError(f"--password-file has no account {username!r}")
            password = password[username]
        response = await login_with_retry(self._http.post, f"{self._base}/auth/login",
                                          {"username": username, "password": password})
        self._note(response, "POST /auth/login")
        response.raise_for_status()
        body = response.json()
        token = body.get("access_token") or body.get("token")
        if not token:
            raise RuntimeError(f"login for {username} returned no token")
        self._tokens[username] = token
        return token

    def _note(self, response: httpx.Response, label: str) -> None:
        if response.status_code >= 500:
            self.http_5xx.append(f"{label} → {response.status_code}")

    async def request(self, method: str, path: str, username: str, *,
                      json_body: dict[str, Any] | None = None,
                      files: dict[str, Any] | None = None) -> httpx.Response:
        """One call as ``username``; a 401 re-logs in ONCE (tokens outlive no run).
        ``files`` = a multipart upload (D-5: the Portal's file door)."""
        for attempt in (0, 1):
            token = self._tokens.get(username) or await self._login(username)
            response = await self._http.request(method, f"{self._base}{path}", json=json_body,
                                                files=files,
                                                headers={"Authorization": f"Bearer {token}"})
            self._note(response, f"{method} {path.split('?')[0]}")
            if response.status_code == 401 and attempt == 0:
                self._tokens.pop(username, None)
                continue
            return response
        raise AssertionError("unreachable")  # pragma: no cover


def _trim_run(run: dict[str, Any]) -> dict[str, Any]:
    """Keep only what the scorer reads — the recording is evidence, not a DB dump."""
    return {
        "status": run.get("status"),
        "error": run.get("error"),
        "outcome": run.get("outcome"),  # AD-S5-4: completed | rejected
        "outcome_detail": run.get("outcome_detail"),
        "outputs": run.get("outputs") if run.get("outputs") is not None
        else run.get("outputs_json"),
        "steps": [{"step_id": s.get("step_id"), "status": s.get("status"),
                   "outputs": s.get("outputs")} for s in run.get("steps") or []],
        "approvals": [{"approval_id": a.get("approval_id"), "step_id": a.get("step_id"),
                       "status": a.get("status"), "decided_by": a.get("decided_by")}
                      for a in run.get("approvals") or []],
    }


def _new_pending(run: dict[str, Any], decided: frozenset[str]) -> bool:
    return any(a.get("status") == "pending" and a.get("approval_id") not in decided
               for a in run.get("approvals") or [])


class CaseRunner:
    def __init__(self, golden: GoldenSet, client: PlatformClient, mocks: MockControl, *,
                 users: dict[str, str], case_timeout_s: float, poll_s: float,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 workflow_id: str | None = None, tenant: str | None = None):
        self.golden, self.client, self.mocks = golden, client, mocks
        #: the tenant the case runs in (``--tenant``) — the score maps canonical ids to
        #: this tenant's instances even when the run target itself is not suffixed
        self.tenant = tenant
        #: the run target — the tenant instance of a shared pack (target_workflow_id)
        self.workflow_id = workflow_id or str(golden.config["workflow_id"])
        self.users, self.case_timeout_s, self.poll_s, self._sleep = (
            users, case_timeout_s, poll_s, sleep)

    async def _mock(self, method: str, server: str, suffix: str,
                    body: dict[str, Any] | None = None) -> dict:
        base = str(self.golden.config["mock_servers"][server]).rstrip("/")
        return await asyncio.to_thread(self.mocks.call, method, f"{base}{suffix}", body)

    async def _snapshot(self) -> dict[str, Any]:
        return {key: await self._mock("GET", key, "/__stats")
                for key in sorted(self.golden.config["mock_servers"])}

    async def reset_mocks(self) -> None:
        for key in sorted(self.golden.config["mock_servers"]):
            await self._mock("POST", key, "/__reset")

    async def _poll(self, run_id: str, user: str, deadline: float,
                    trace: list[str], decided: frozenset[str] = frozenset()) -> dict[str, Any]:
        """Poll until the run ends or parks. ``decided`` = approval ids already
        answered: the engine applies a decision asynchronously (Temporal signal), so a
        run still ``awaiting_approval`` with NO pending approval outside ``decided`` is
        the old park, not a new one — keep polling instead of reading it as unscripted."""
        while True:
            response = await self.client.request("GET", f"/runs/{run_id}", user)
            response.raise_for_status()
            run = response.json()
            status = run.get("status")
            if not trace or trace[-1] != status:
                trace.append(status)
            if status in PARKED and decided and not _new_pending(run, decided):
                status = None  # the decision has not landed yet
            if status in TERMINAL or status in PARKED or status in STUCK:
                return run
            if time.monotonic() >= deadline:
                raise TimeoutError(f"run {run_id} still {status!r} after "
                                   f"{self.case_timeout_s:.0f}s")
            await self._sleep(self.poll_s)

    async def run_case(self, case: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        deadline = started + self.case_timeout_s
        self.client.http_5xx = []
        record: dict[str, Any] = {"id": case["id"], "kind": case["kind"], "run_id": None,
                                  "workflow_id": self.workflow_id, "tenant": self.tenant,
                                  "status_trace": [], "decided": [], "run": None,
                                  "mock": {"before_approval": None, "final": None},
                                  "error": None}
        try:
            await self.reset_mocks()
            for server, modes in sorted(((case.get("mock") or {}).get("fixtures")
                                         or {}).items()):
                await self._mock("POST", server, "/__fixture", dict(modes))
            # the objects the case's tools read (e.g. the ticket a get_issue names) — the
            # canned default answers every key the same way (E2E-3: W1-01 classified the
            # mock's AMS-101 text, never the case's ticket)
            for server, records in sorted(((case.get("mock") or {}).get("records")
                                           or {}).items()):
                await self._mock("POST", server, "/__records", {"records": records})
            requester = self.users[case["as_user"]]
            inputs = resolve_inputs(case["trigger"]["inputs"], self.golden.config["timezone"])
            # D-5: a file input goes through the Portal's upload door, never inline rows
            inputs = await upload_file_inputs(self.client.request, self.workflow_id,
                                              requester, inputs,
                                              files_dir=self.golden.path.parent / "files")
            response = await self.client.request(
                "POST", "/runs", requester,
                json_body={"workflow_id": self.workflow_id, "inputs": inputs})
            if response.status_code >= 300:
                raise RuntimeError(f"POST /runs → {response.status_code}: "
                                   f"{response.text[:300]}")
            run_id = response.json()["run_id"]
            record["run_id"] = run_id
            record["runs"] = {"case": run_id, "children": []}  # D-4: calls per run
            pending = list(case.get("approvals") or [])
            run = await self._poll(run_id, requester, deadline, record["status_trace"])
            decided: set[str] = set()
            while run.get("status") in PARKED:
                if record["mock"]["before_approval"] is None:
                    record["mock"]["before_approval"] = await self._snapshot()
                if not pending:
                    raise RuntimeError("run parked for an approval the case does not script")
                decided.add(await self._decide(run, pending.pop(0), record))
                run = await self._poll(run_id, requester, deadline, record["status_trace"],
                                       frozenset(decided))
            if run.get("status") in STUCK:
                raise RuntimeError(f"run parked on {run.get('status')!r}")
            record["run"] = _trim_run(run)
            # D-4: wait for the detached hand-off children, so their calls are in the
            # final snapshot under THEIR run (attributed apart, never to the next case)
            record["runs"]["children"] = await handoff_children(
                self.client.request, run, requester,
                settle=lambda child: self._settle(child, requester, deadline, record))
            if run.get("status") in SUMMARY_STATUSES:
                await self._check_first_result_width(run_id, requester)
        except (httpx.HTTPError, MockControlError, RuntimeError, TimeoutError, KeyError,
                ValueError) as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
        try:
            record["mock"]["final"] = await self._snapshot()
        except MockControlError as exc:
            record["error"] = record["error"] or f"MockControlError: {exc}"
        record["http_5xx"] = list(self.client.http_5xx)
        record["elapsed_s"] = round(time.monotonic() - started, 2)
        return record

    async def _check_first_result_width(self, run_id: str, requester: str) -> None:
        response = await self.client.request("GET", f"/runs/{run_id}/summary", requester)
        if response.status_code == 404:  # summary unavailable for this run
            return
        response.raise_for_status()
        tables = response.json().get("results") or []
        if tables and len(columns := tables[0].get("columns") or []) > CHAT_RESULT_MAX_COLUMNS:
            raise RuntimeError(f"first result table {tables[0].get('step_id')!r} has "
                               f"{len(columns)} columns, chat limit is {CHAT_RESULT_MAX_COLUMNS}")

    async def _settle(self, run_id: str, user: str, deadline: float,
                      record: dict[str, Any]) -> dict[str, Any] | None:
        """A hand-off child, once it ends or parks; ``None`` when the requester may not
        read it or it is still running at the case deadline (noted, not an error)."""
        try:
            return await self._poll(run_id, user, deadline, [])
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (403, 404):
                raise
        except TimeoutError:
            pass
        record.setdefault("children_unsettled", []).append(run_id)
        return None

    async def _decide(self, run: dict[str, Any], step: dict[str, Any],
                      record: dict[str, Any]) -> str:
        target = next((a for a in run.get("approvals") or []
                       if a.get("step_id") == step["step_id"] and a.get("status") == "pending"),
                      None)
        if target is None:
            raise RuntimeError(f"no pending approval for step {step['step_id']!r}")
        approver = self.users[step["as_user"]]
        response = await self.client.request(
            "POST", f"/approvals/{target['approval_id']}/decide", approver,
            json_body={"status": step["decision"], "comment": None,
                       **{k: step[k] for k in ("reason_category", "reason_note") if step.get(k)},
                       **({"amendments": step["amendments"]} if isinstance(step.get("amendments"), dict) else {})})
        if response.status_code >= 300:
            raise RuntimeError(f"decide {step['step_id']} → {response.status_code}: "
                               f"{response.text[:300]}")
        record["decided"].append({"step_id": step["step_id"], "decision": step["decision"]})
        return str(target["approval_id"])


def done_ids(results_path: Path) -> set[str]:
    if not results_path.is_file():
        return set()
    found: set[str] = set()
    for line in results_path.read_text(encoding="utf-8").splitlines():
        try:
            found.add(json.loads(line)["id"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue  # a torn last line from a killed run — that case re-runs
    return found


async def execute(golden: GoldenSet, cases: list[dict[str, Any]], *, base_url: str,
                  password: str | Mapping[str, str], mocks: MockControl,
                  users: dict[str, str],
                  results_path: Path, case_timeout_s: float, poll_s: float,
                  max_minutes: float, http: httpx.AsyncClient | None = None,
                  sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                  clock: Callable[[], float] = time.monotonic,
                  workflow_id: str | None = None, tenant: str | None = None,
                  insecure_tls: bool = False) -> dict[str, Any]:
    started = clock()
    budget_s = max_minutes * 60 if max_minutes > 0 else 0
    owned = http is None
    if http is None:  # a local self-signed ingress is dialled on loopback (no hosts entry)
        transport = local_ingress_transport() if is_local_dev_host(base_url) else None
        http = httpx.AsyncClient(verify=tls_verify_for(base_url) and not insecure_tls,
                                 timeout=60.0,
                                 transport=transport)
    completed, stopped = 0, False
    try:
        runner = CaseRunner(golden, PlatformClient(http, base_url, password), mocks,
                            users=users, case_timeout_s=case_timeout_s, poll_s=poll_s,
                            sleep=sleep, workflow_id=workflow_id, tenant=tenant)
        with results_path.open("a", encoding="utf-8") as sink:
            for case in cases:
                if budget_s and clock() - started >= budget_s:
                    stopped = True
                    break
                record = await runner.run_case(case)
                sink.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                sink.flush()
                completed += 1
                print(f"[run] {record['id']}: {record['status_trace']} "
                      f"{record['error'] or ''}", file=sys.stderr)
        await runner.reset_mocks()  # never leave a negative fixture on for the next lane
    finally:
        if owned:
            await http.aclose()
    return {"completed": completed, "stopped_on_budget": stopped,
            "elapsed_s": round(clock() - started, 1)}


def _parse_user_for(raw: str) -> tuple[str, str]:
    role, _, username = raw.partition("=")
    if not role.strip() or not username.strip():
        raise argparse.ArgumentTypeError(f"--user-for must be 'role=username', got {raw!r}")
    return role.strip(), username.strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a workflow golden set via the ingress")
    parser.add_argument("--golden", required=True)
    parser.add_argument("--out", required=True, help="run dir for results.jsonl")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--password", default=None,
                        help=f"prefer {PASSWORD_ENV} (argv is ps-readable); 'demo' is "
                             "defaulted for a LOCAL dev host only (R-11)")
    parser.add_argument("--password-file", type=Path, default=None,
                        help="owner-only {user: password} file — a shared sandbox where "
                             "each account has its own password (dev EKS E2E_PASSWORD_FILE)")
    parser.add_argument("--insecure-tls", action="store_true",
                        help="sandbox E2E only: the ingress serves a non-public certificate "
                             "(dev EKS until the Cloudflare edge — e2e_target.insecure_tls)")
    parser.add_argument("--user-for", action="append", default=[], type=_parse_user_for,
                        metavar="ROLE=USERNAME", help="override a golden role's account")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--case-timeout", type=float, default=180.0)
    parser.add_argument("--poll-s", type=float, default=3.0)
    parser.add_argument("--max-minutes", type=float, default=30.0,
                        help="stop starting new cases after this wall time (0 = off)")
    parser.add_argument("--tenant", default=None,
                        help="tenant instance to run for an ho_shared pack (<id>.<tenant>)")
    parser.add_argument("--kube-context", default="eks-agentos-dev",
                        help="cluster of the mcp-mock control calls (rules G13: the shared EKS)")
    parser.add_argument("--namespace", default="agentos")
    parser.add_argument("--container", default="worker",
                        help="worker container to exec into (CI names it 'python')")
    parser.add_argument("--no-resume", action="store_true")
    return parser


def main(argv: list[str] | None = None, *, mocks: MockControl | None = None,
         http: httpx.AsyncClient | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:  # BEFORE any side effect: no invented password against a shared host
        password: str | dict[str, str] = (
            load_password_file(args.password_file) if args.password_file
            else resolve_password(args.base_url, args.password, get_kb_eval_auth_env()))
        golden = load_golden(Path(args.golden))
        workflow_id = target_workflow_id(golden.config, args.tenant)
    except (ValueError, OSError) as exc:  # GoldenError is a ValueError
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    users = {**golden.config["users"], **dict(args.user_for)}
    unknown = sorted(set(dict(args.user_for)) - set(golden.config["users"]))
    if unknown:
        print(f"ERROR: --user-for roles {unknown} are not in the golden users", file=sys.stderr)
        return 2
    try:
        mocks = mocks or KubectlExecMockControl(context=args.kube_context,
                                                namespace=args.namespace,
                                                container=args.container)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    selected = golden.cases[: args.limit] if args.limit else golden.cases
    already = set() if args.no_resume else done_ids(results_path)
    pending = [c for c in selected if c["id"] not in already]
    print(f"[run] workflow={workflow_id} cases={len(golden.cases)} "
          f"selected={len(selected)} resumed={len(selected) - len(pending)} "
          f"pending={len(pending)}; worst case ≈ {len(pending) * args.case_timeout / 60:.1f} "
          f"min, budget {args.max_minutes} min", file=sys.stderr)
    summary: dict[str, Any] = {"completed": 0, "stopped_on_budget": False, "elapsed_s": 0.0}
    if pending:
        summary = asyncio.run(execute(
            golden, pending, base_url=args.base_url, password=password, mocks=mocks,
            users=users, results_path=results_path, case_timeout_s=args.case_timeout,
            poll_s=args.poll_s, max_minutes=args.max_minutes, http=http,
            workflow_id=workflow_id, tenant=args.tenant, insecure_tls=args.insecure_tls))
    summary.update({"golden_file": str(golden.path), "golden_sha256": golden.sha256,
                    "workflow_id": workflow_id, "base_url": args.base_url,
                    "users": users, "limit": args.limit})
    (out_dir / "run.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
