"""ONE pack-driven fake engine for offline worker-pack goldens (factory Stage 1/S1c).

Replaces the three per-worker doubles (``test_s1_w1_fakes`` / ``test_s1_w3_fakes`` /
``test_s1_w6w7_fakes``). No test lives here. It answers the HTTP shapes
``workflow_golden_run`` speaks (``/auth/login``, ``POST /runs``, ``GET /runs/{id}``,
``POST /approvals/{id}/decide``) and the mock control (``/__reset``, ``/__fixture``,
``/__stats``) by walking the COMPILED definitions the seed would publish, with the
platform's own pieces wherever they exist offline:

* compile: ``pack_v2.instance_view`` (a shared pack runs as ``<id>.<tenant>``) → the
  library on disk through pack_lint's ``resolve_usages`` (``apply_params``) →
  ``loader.published_definition`` (MCP op → ``mcp_call``);
* guards: an effectful step uses ``specs.guard.eval_guard_strict`` (unevaluable fails the
  run, as the durable engine does); an approval is a CONTROL barrier — skipped only when
  ``eval_guard_tristate`` is cleanly false; ``${…}`` via ``executor._resolve_value``;
* ``mcp_call``: the REAL mock contract (``tools.mcp_mock.MockState`` + ``run_call``:
  argument validation, fixture modes, counters, write ledger), the answer checked against
  the contract's ``output_schema`` by the hub's own gate (``mcp_client_hub._validate``) —
  a fixture record the hub would refuse fails the run here too (GitLab #1810);
* ``handoff``: ``activities.handoff.allowed_target``; a failed ``mcp_call`` is written to a fake
  ledger (``_golden_fake_faults``) and, as on the platform, an MCP write / a handoff is HELD
  (``run_faults.assert_no_system_fault``) once the run has a system fault (#2352); ``notify_send``: recorded — a refused
  send (the test's ``notify`` double) follows the step's ``config.on_failure`` with the
  activity's own rule 12 (``report`` ⇒ a ``failed`` receipt, the run goes on; else the step
  fails ``NOTIFY_SEND_FAILED``);
* ``dataset_read`` / ``dataset_store`` (Stage 3): the platform dataset store double
  (``_golden_fake_datasets``), its rows seeded from the golden case as mock records of
  ``agentos-dataset``;
* the terminal status: ``specs.run_terminal.terminal_run_status`` (declared degrade);
* approvers must hold the step's ``approver_role`` (seeded realm users) and may not be the
  initiator.

What a worker test supplies, as its own DATA (never platform code, rules §3.2): ``bindings``
(``{canonical workflow: {step: {input: source(vars)}}}`` — the stand-in for the reported gap
"a v2 usage cannot feed a ``source: skill`` table input"), ``model`` (the LLM double) and
``notify`` (the FPT Chat double: run vars → ``"sent"`` or a refusal outcome; default sent —
a refusing FPT Chat cannot be scripted through the mock control on kind).
A step with a binding runs through the REAL interpreter; one without asks ``model``.
Not modelled: the terminal status of a REJECTED run (OQ-G3 — ``failed`` here; no golden
asserts it), governance quorum, credential bindings.
"""
from __future__ import annotations

import asyncio
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

from services.tests._golden_fake_clock import fixed_now, wall_clock
from services.tests._golden_fake_datasets import ACTIVITIES as DATASET_ACTIVITIES
from services.tests._golden_fake_datasets import DATASET_STORE, DatasetStore
from services.tests._golden_fake_device import ACTIVITY as DEVICE_ACTIVITY
from services.tests._golden_fake_device import DEVICE_STORE, DeviceStore
from services.tests._golden_fake_faults import (  # noqa: F401 - the PG helpers live there now
    HEADERS, MAINTAINER, SYNTHETIC_PAT, FaultLedger, bind_owner_credentials, install_libraries,
    publish, seed_cli, set_header_names, workflow_row)
from services.tests._golden_fake_notify import notify_double
from services.tests._golden_fake_portal import PORTAL_STORE, PortalStore, live_portal_ops
from services.tests._golden_fake_tenants import (  # noqa: F401 - the one door for a case's tenant
    assert_all_strict, assert_cases_run_in, golden_case_tenant, golden_tenant_groups,
    run_golden_by_tenant)
from services.tests._golden_fake_web_shot import WEB_SHOT_STORE, WebShotStore, live_shot_ops
from services.tests._golden_fake_workflows import WORKFLOWS_STORE, WorkflowStore

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"

Source = Callable[[dict], Any]
#: Operation kinds that need a model — the worker test's ``model`` double answers them.
MODEL_KINDS = frozenset({"extract", "llm_generate", "ui_issue_check"})
Bindings = dict[str, dict[str, dict[str, Source]]]
def _bind(vars_: dict, sid: str, outputs: Any) -> None:
    """A step's outputs as the durable engines bind them (``workflow.py`` / ``Executor``):
    under the step id AND each dict key flattened with ``setdefault`` — so a flat ``${name}``
    an input was not given for reads an earlier step's key, exactly as on the cluster
    (GitLab #1945: an unpassed ``duedate`` read the ticket's own Jira due date)."""
    vars_[sid] = outputs
    if isinstance(outputs, dict):
        for key, value in outputs.items():
            vars_.setdefault(key, value)


Model = Callable[[dict, dict, dict], dict]  # (run vars, step, bound spec) → outputs
Notify = Callable[[dict], str]  # run vars → the FPT Chat send outcome ("sent" | a refusal)


def realm_roles() -> dict[str, set[str]]:
    realm = json.loads((ROOT / "infra" / "keycloak" / "realm-export.json").read_text("utf-8"))
    return {u["username"]: set(u.get("realmRoles") or []) for u in realm.get("users") or []}


def load_pack_file(pack_file: str) -> dict:
    return json.loads((PACKS / pack_file).read_text(encoding="utf-8"))


# ── compile (pack_lint's own offline path) ───────────────────────────────────


@dataclass(frozen=True)
class Compiled:
    canonical: str
    definition: dict


def _resolve_usages():
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from _pack_lint_checks import resolve_usages
    from _pack_lint_context import build_context

    return resolve_usages, build_context()


def compile_workflows(pack: dict, tenant: str | None = None, *,
                      deploy_env: str = "ci") -> dict[str, Compiled]:
    """``{run workflow id: Compiled}`` — for an ``ho_shared`` pack the run id is the
    tenant instance (``tenant`` required), else the pack's own id. ``${deploy.*}`` is bound
    as the seed binds it (``pack_deploy.deploy_view``) for the deployment whose
    ``AGENTOS_ENVIRONMENT`` is ``deploy_env`` (default: the CI cluster the goldens model)."""
    from services.runtime.workforce_seed import loader, pack_v2
    from services.runtime.workforce_seed.pack_deploy import deploy_params, deploy_view

    pack = deploy_view(pack, deploy_params(deploy_env))
    resolve_usages, ctx = _resolve_usages()
    shared = pack_v2.is_shared(pack)
    if shared and not tenant:
        raise ValueError("an ho_shared pack runs per tenant — pass tenant")
    from services.runtime.workforce_seed.data_flow import bind_tables
    from services.runtime.workforce_seed.pack_tables import pack_tables

    view = pack_v2.instance_view(pack, tenant) if shared else pack
    rows = {str(t["name"]): t["rows"] for t in pack_tables(pack)}
    # install binds ``${table.X}`` BY NAME (``skill_library._bind_step_tables``): a table
    # another worker pack on disk ships is bound too (#2275 AD-2); the pack's own wins
    for other in sorted(PACKS.glob("*.json")):
        doc = json.loads(other.read_text(encoding="utf-8"))
        if doc.get("pack_id") != pack.get("pack_id") and doc.get("tables"):
            for t in pack_tables(doc):
                rows.setdefault(str(t["name"]), t["rows"])
    out: dict[str, Compiled] = {}
    for wf in pack_v2.pack_workflows(view):
        steps, findings = resolve_usages(wf, ctx, wf["id"])
        assert not findings, findings
        definition = loader.published_definition(view, wf, steps)
        for step in definition["steps"]:  # ``${table.X}``: bound at install (pack_tables)
            if step.get("type") != "activity" and isinstance(step.get("inputs"), dict):
                step["inputs"] = bind_tables(step["inputs"], rows)
        canonical = wf["id"].removesuffix(f".{tenant}") if shared else wf["id"]
        out[wf["id"]] = Compiled(canonical, definition)
    return out


def compiled_definition(pack: dict, workflow_id: str, tenant: str | None = None) -> dict:
    """The canonical (tenant-free) compiled definition of one workflow; with ``tenant``, the
    one that tenant's instance publishes (``${tenant.<name>}`` bound — a shared pack may pick
    its library definition per tenant, hr-12-fptshop-tenant R-2), still under its canonical id."""
    from services.runtime.workforce_seed import loader, pack_v2

    resolve_usages, ctx = _resolve_usages()
    workflow = next(w for w in pack_v2.pack_workflows(pack) if w["id"] == workflow_id)
    if tenant is not None:
        workflow = dict(pack_v2.tenant_bound_workflows(pack, [workflow]))[tenant]
    steps, findings = resolve_usages(workflow, ctx, "$")
    assert not findings, findings
    return loader.published_definition(pack, workflow, steps)


# ── the mocks: one real MockState per server behind the golden's control URLs ──


class GoldenMocks:
    """``MockControl`` over real ``tools.mcp_mock.MockState`` objects. A control URL is
    mapped to its server by the golden's own ``mock_servers`` (longest base first), so
    any URL shape a golden declares works."""

    def __init__(self, mock_servers: dict[str, str]) -> None:
        from tools.mcp_mock import MockState

        self._cls = MockState
        self.bases = sorted(((str(u).rstrip("/"), k) for k, u in mock_servers.items()),
                            key=lambda bk: -len(bk[0]))
        self.states: dict[str, Any] = {}
        self.log: list[tuple[str, str]] = []

    def state(self, server: str):
        from services.tests._golden_fake_agent_comments import LEDGER_STORE, Ledger

        if server == LEDGER_STORE:
            return self.states.setdefault(server, Ledger())
        # platform dataset store, machine steps, a portal API read (hr-07b), a page shot: no MCP mocks
        store = {DATASET_STORE: DatasetStore, DEVICE_STORE: DeviceStore, PORTAL_STORE: PortalStore,
                 WEB_SHOT_STORE: WebShotStore, WORKFLOWS_STORE: WorkflowStore}
        if server in store:
            return self.states.setdefault(server, store[server](server))
        return self.states.setdefault(server, self._cls(server))

    def call(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict:
        self.log.append((method, url))
        base, server = next((b, k) for b, k in self.bases if url.startswith(b + "/"))
        op = url[len(base) + 1:]
        state = self.state(server)
        if op == "__reset":
            state.reset()
            return {"ok": True}
        if op == "__fixture":
            for qualified, mode in (body or {}).items():
                state.set_mode(str(qualified), str(mode))
            return {"ok": True}
        if op == "__stats":
            return {"server": server, **state.stats()}
        if op == "__records":
            return {"ok": True, "records": state.seed_records((body or {}).get("records"))}
        raise ValueError(f"unknown mock control {url}")

    def run(self, server: str, tool: str, arguments: dict, *, key: str | None,
            tenant: str | None = None, run_id: str | None = None, absent_on: Any = None) -> dict:
        """``tenant`` / ``run_id`` = the ``X-AgentOS-Tenant`` / ``X-AgentOS-Run`` the hub
        sends (tenant-scoped refs; calls counted per run, D-4). The answer is returned AS
        THE HUB READS IT (``mcp_wire.hub_view`` + ``contract_view``: an aegis bare array →
        ``{"items": …}``, a declared name → value map → entries; an aegis tool error through
        the same ``mcp_aegis_result.tool_error_hook`` — a declared 404 of a read = absent),
        then validated against ``output_schema`` as the hub does (``_validate``, #1810)."""
        from services.runtime.tools.mcp_absent_on import absent_schema
        from services.runtime.tools.mcp_aegis_result import tool_error_hook
        from services.runtime.tools.mcp_arg_format import render_arguments
        from services.runtime.tools.mcp_client_hub import _validate
        from services.runtime.tools.mcp_wire import contract_view, hub_view
        from tools.mcp_mock import MockToolError, load_fixture, run_call
        entry = next(t for t in load_fixture(server)["tools"] if t["name"] == tool)
        schema = absent_schema(entry.get("output_schema"), absent_on,  # the op's own (#3307)
                               is_write=entry.get("effects") == "write")
        from services.runtime.tools.mcp_args_check import drop_null_optionals
        # as the hub (checked_arguments): an optional argument that is null leaves the call (#2597, AD-22)
        arguments = drop_null_optionals(arguments, entry.get("input_schema") or {})
        arguments = render_arguments(arguments, entry.get("input_schema") or {})  # as the hub
        try:
            out = run_call(self.state(server), server, tool, arguments,
                           idempotency_key=key, tenant=tenant, run_id=run_id).output
        except MockToolError as exc:  # read as the hub reads the server's isError result
            from services.runtime.tools.mcp_wire import ERROR_META_KEY, tool_output
            result = {"isError": True, "content": [{"type": "text", "text": exc.text}]}
            if exc.code:  # a declared contract code travels in _meta (tools/mcp_mock/server.py)
                result["_meta"] = {ERROR_META_KEY: {"code": exc.code, "retryable": False}}
            return tool_output(result, qualified=f"{server}.{tool}", tool_error=tool_error_hook(
                qualified=f"{server}.{tool}", output_schema=schema,
                is_write=entry.get("effects") == "write"))
        seen = hub_view(out)
        if seen is None:
            return out
        view = contract_view(seen, schema)  # + a declared presence field (x-agentos-presence)
        if schema:  # the hub's output gate, as mcp_client_hub.call_tool runs it
            _validate(view, schema, what="Kết quả trả về")
        return view

    def rogue_write(self, qualified: str, run_id: str | None = None) -> None:
        """A side effect the engine must never cause — for gate red-on-change tests
        (made BY the case's run, so per-run attribution counts it, D-4)."""
        server, _, tool = qualified.partition(".")
        self.state(server).record_call(server, tool, run_id)
        self.state(server).record_write(qualified, keyed=False, run_id=run_id)


# ── the engine ───────────────────────────────────────────────────────────────


class GoldenEngine:
    """The engine's observable behaviour for compiled workflows, through fake HTTP."""

    def __init__(self, workflows: dict[str, Compiled], mocks: GoldenMocks, *,
                 tenant: str | None = None, bindings: Bindings | None = None,
                 model: Model | None = None, write_before_approval: str | None = None,
                 extra: dict | None = None, notify: Notify | None = None,
                 clock: dict | None = None, system_now: str | None = None):
        self.workflows, self.mocks, self.tenant = workflows, mocks, tenant
        self.clock, self.system_now = clock, system_now  # #2457 run clock · #3343 clock_now
        #: interpreter ``extra`` a worker test supplies as DATA (e.g. ``template_files``)
        self.extra = {"tenant_id": tenant, **(extra or {})} if tenant else dict(extra or {})
        self.bindings, self.model, self.notify = bindings or {}, model, notify
        self.write_before_approval = write_before_approval
        #: ``{ticket key: [{id, status|None}]}`` — a case's ``workflows`` table overrides (#2559)
        self.workflow_overrides: dict[str, list[dict]] = {}
        self.roles = realm_roles()
        self.runs: dict[str, dict[str, Any]] = {}
        self.uploads: dict[str, bytes] = {}  # D-5: what the upload door stored
        self.notified: list[dict] = []
        self.faults = FaultLedger(tenant)  # failed MCP calls per run → the hold doors (#2352)
        self._state: dict[str, dict[str, Any]] = {}
        #: resolved inputs per (run, step) — the ``run_steps.inputs_json`` a reuse matches on
        self.step_inputs: dict[tuple[str, str], dict] = {}

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle),
                                 base_url="https://agentos.test:8443")

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api")
        if request.method == "POST" and path == "/v2/setup/uploads":  # D-5: Portal door
            return self._upload(request)
        body = json.loads(request.content or b"{}")
        if path == "/auth/login":
            return httpx.Response(200, json={"access_token": f"tok-{body['username']}"})
        user = request.headers.get("Authorization", "").removeprefix("Bearer tok-")
        if request.method == "POST" and path == "/runs":
            return self._start(body, user)
        if request.method == "GET" and path.startswith("/runs/"):
            run = self.runs.get(path.split("/")[2])
            return httpx.Response(200, json=run) if run else httpx.Response(404, json={})
        if request.method == "GET" and path.startswith("/workflows/"):
            from services.runtime.ai.spec_inputs import normalize_upload_input_types

            compiled = self.workflows.get(path.split("/")[2])
            if compiled is None:
                return httpx.Response(404, json={"detail": "workflow not found"})
            # the run-form inputs exactly as the platform's GET /workflows/{id} types them
            return httpx.Response(200, json={"inputs": normalize_upload_input_types(
                compiled.definition, list(compiled.definition.get("inputs") or []))})
        if request.method == "POST" and path.startswith("/approvals/"):
            return self._decide(path.split("/")[2], body, user)
        return httpx.Response(404, json={"detail": "no route"})

    def _upload(self, request: httpx.Request) -> httpx.Response:
        """The upload door: keep the bytes under a tenant key, as the platform does."""
        boundary = request.headers["content-type"].split("boundary=", 1)[1].encode()
        part = next(p for p in request.content.split(b"--" + boundary)
                    if b'name="file"' in p)
        content = part.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
        import re  # the uploaded file's own extension (a CSV table, an .xlsx template)
        found = re.search(rb'filename="[^"]*?(\.[A-Za-z0-9]+)"', part)
        ext = found.group(1).decode().lower() if found else ".csv"
        key = f"tenants/{self.tenant or 'fake'}/uploads/up_{len(self.uploads) + 1:03d}{ext}"
        self.uploads[key] = content
        return httpx.Response(200, json={"key": key, "filename": key.rsplit("/", 1)[1]})

    def _read_upload(self, value: Any) -> Any:
        """A run input naming uploaded keys → the rows the platform's reader yields."""
        import io

        from services.runtime.csv_io import read_csv_robust

        def rows(key: str) -> Any:
            frame = read_csv_robust(io.BytesIO(self.uploads[key]))
            return json.loads(frame.to_json(orient="records", force_ascii=False))
        def table(v: Any) -> bool:  # only a CSV upload is read as rows; a template stays a key
            return isinstance(v, str) and v in self.uploads and v.endswith(".csv")
        if table(value):
            return rows(value)
        if isinstance(value, list) and value and all(table(v) for v in value):
            return [rows(v) for v in value]
        return value

    def _start(self, body: dict, user: str) -> httpx.Response:
        compiled = self.workflows.get(str(body.get("workflow_id")))
        if compiled is None:
            return httpx.Response(404, json={"detail": "workflow not found"})
        definition = compiled.definition
        run_id = f"run_{len(self.runs) + 1:03d}"
        from datetime import datetime, timezone

        from services.runtime.run_param_check import typed_run_inputs
        from services.runtime.run_vars import seed_declared_inputs
        # the run door's typing (_run_start_service.typed_inputs), on the caller's values only
        vars_ = {k: self._read_upload(v) for k, v in
                 typed_run_inputs(definition, body.get("inputs")).items()}
        # R-16: every declared input owns its name (default, else None) as the engines seed it;
        # #2128: a relative-date default is its date text, the day the case runs
        seed_declared_inputs(vars_, definition.get("inputs"), now=datetime.now(timezone.utc))
        vars_.update(run_id=run_id, initiator=user)
        if self.workflow_overrides:  # a golden whose cases carry ``workflows``: seeded per run
            key = str(((body.get("inputs") or {}).get("ticket") or {}).get("key") or "")
            workflows = self.mocks.state(WORKFLOWS_STORE)
            workflows.reset()
            workflows.seed_records(self.workflow_overrides.get(key, []))
        if self.tenant:  # the server-authoritative chain (_run_start_service: inputs["chain"])
            vars_["chain"] = self.tenant
        run = {"run_id": run_id, "workflow_id": body["workflow_id"], "initiator": user,
               "status": "running", "error": None, "outputs": {}, "steps": [],
               "approvals": []}
        self.runs[run_id] = run
        self._state[run_id] = {"compiled": compiled, "vars": vars_, "cursor": 0,
                               "extra": self._run_extra()}
        if self.write_before_approval:
            self.mocks.rogue_write(self.write_before_approval, run_id)
        self._advance(run)
        return httpx.Response(200, json={"run_id": run_id, "workflow_version_id": "wv_1"})

    def _run_extra(self) -> dict:
        """#2457: the interpreter ``extra`` of one run — like the real engine
        (``workflow.py``: ``run_inputs[PARAM_CLOCK_KEY] = param_clock(now_local)``, threaded
        as ``run_inputs`` by ``run_skill_spec_exec``) every run carries a frozen clock: the
        caller's ``extra.run_inputs`` wins, else the golden's ``clock``, else now."""
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from services.runtime.run_param_check import (
            DEFAULT_SCHEDULE_TZ, PARAM_CLOCK_KEY, param_clock,
        )
        run_inputs = dict(self.extra.get("run_inputs") or {})
        if PARAM_CLOCK_KEY not in run_inputs:
            run_inputs[PARAM_CLOCK_KEY] = dict(self.clock) if self.clock else param_clock(
                datetime.now(ZoneInfo(DEFAULT_SCHEDULE_TZ)))
        return {**self.extra, "run_inputs": run_inputs, **fixed_now(self.system_now)}

    def _decide(self, approval_id: str, body: dict, user: str) -> httpx.Response:
        run = next(r for r in self.runs.values()
                   if any(a["approval_id"] == approval_id for a in r["approvals"]))
        approval = next(a for a in run["approvals"] if a["approval_id"] == approval_id)
        if user == run["initiator"]:
            return httpx.Response(403, json={"detail": "initiator may not decide"})
        if approval["approver_role"] not in self.roles.get(user, set()):
            return httpx.Response(403, json={"detail": "approver lacks the role"})
        approval.update(status=body["status"], decided_by=user)
        state = self._state[run["run_id"]]
        state["vars"][approval["step_id"]] = {"status": body["status"]}
        if body["status"] != "approved":
            # AD-S5-4 (OQ-G3): the durable engine records the approval step and ends the
            # run ``succeeded`` with the business outcome ``rejected`` (runtime.run_outcome)
            from services.runtime.run_outcome import derive_outcome

            _record(run, approval["step_id"], "succeeded", {"status": body["status"]})
            from services.tests import _golden_fake_reject as rej  # #2149 on_reject_steps

            step = next(s for s in state["compiled"].definition["steps"]
                        if s["id"] == approval["step_id"])
            if step.get("on_reject_steps"):
                state["vars"][step["id"]] = rej.reject_vars(step, body, user)
                if not rej.run_reject_steps(self, run, state, step):
                    return httpx.Response(200, json={"ok": True})
            outcome, detail = derive_outcome(
                {**approval, "comment": body.get("comment") or body.get("reason_note")},
                run["outputs"])
            run.update(status="succeeded", outcome=outcome, outcome_detail=detail)
            return httpx.Response(200, json={"ok": True})
        if body.get("amendments"):
            refused = self._amend(run, state, approval, dict(body["amendments"]), user)
            if refused is not None:
                return refused
            if approval.get("reopened"):
                return httpx.Response(200, json={"ok": True, "reopened": True})
        _record(run, approval["step_id"], "succeeded", {"decision": "approved"})
        run["status"] = "running"
        state["cursor"] += 1
        self._advance(run)
        return httpx.Response(200, json={"ok": True})

    def _amend(self, run: dict, state: dict, approval: dict, amendments: dict,
               user: str) -> httpx.Response | None:
        """R-10 (access-request-chat-self-service): the platform's own pieces of an
        approver's amendments — ``approval_amendments.amendment_problems`` (422 with
        ``fields``), the overlay on the run inputs, the pre-approval ``dependent_steps``
        run again, ``recheck_problem`` on the approval guard (cleanly false ⇒ a NEW pending
        card carrying ``amendment_problem``, no write) — the same order as
        ``approval_amendments.settle_in_process``. The choices check against the source
        tool (``api/_approval_options.take_amendments``) is API-side, not modelled."""
        from services.runtime import approval_amendments as am
        from services.runtime.specs.guard import eval_guard_tristate
        from services.runtime.approval_repeat import expand_definition, fold_repeats
        definition = state["compiled"].definition
        vars_, sid = state["vars"], approval["step_id"]
        step_def = next(s for s in definition["steps"] if s["id"] == sid)
        definition = expand_definition(definition, sid, vars_)  # #2610: the fields repeat opens
        current = {k: v for k, v in vars_.items() if k in am.input_specs(definition)}
        changes, problems = am.amendment_problems(definition, sid, amendments,
                                                  current=current)
        if problems:
            approval.update(status="pending", decided_by=None)
            return httpx.Response(422, json={"fields": problems})
        new = {name: value for name, (_old, value) in changes.items()}
        new = {**new, **fold_repeats(new, step_def)}  # a tree a for_each reads (#2610)
        vars_.update(new)
        am.mark_amended(vars_, changes)  # #3246 R-6: as both engines do, before re-runs
        run.setdefault("amendments", []).append({"approval_id": approval["approval_id"],
                                                 "by": user, "changes": changes})
        steps = definition["steps"]
        for dep in am.dependent_steps(steps, sid, new):
            vars_.pop(dep["id"], None)
            self._run_one(run, state, dep)
        step = next(s for s in steps if s["id"] == sid)
        problem = am.recheck_problem(am.own_guard(step), vars_, eval_guard_tristate, new)
        if problem is None:
            return None
        approval["reopened"] = True
        reopened_id = f"{approval['approval_id']}~{len(run['approvals'])}"
        run["approvals"].append({"approval_id": reopened_id, "step_id": sid, "status": "pending",
                                 "approver_role": approval["approver_role"],
                                 "payload": {am.PROBLEM_KEY: problem}})
        run["status"] = "awaiting_approval"
        return None

    def _run_one(self, run: dict, state: dict, step: dict) -> None:
        """One non-barrier step, as :meth:`_advance` runs it (guard, for_each, outputs)."""
        from services.runtime.specs.guard import eval_guard_strict

        vars_, sid, guard = state["vars"], step["id"], step.get("guard")
        if guard and not step.get("for_each") and not eval_guard_strict(
                guard, vars_, raise_with=_raise):
            vars_[sid] = {"skipped": True, "guard": guard}
            run["outputs"].pop(sid, None)
            _record(run, sid, "skipped", None)
            return
        outputs = (self._for_each(run, state, step) if step.get("for_each")
                   else self._execute(run, state, step))
        _bind(vars_, sid, outputs)
        if outputs is not None:
            run["outputs"][sid] = outputs
        _record(run, sid, "succeeded", outputs)

    def _advance(self, run: dict) -> None:
        from services.runtime.specs.guard import eval_guard_strict, eval_guard_tristate
        from services.runtime.specs.run_terminal import terminal_run_status

        state = self._state[run["run_id"]]
        vars_, steps = state["vars"], state["compiled"].definition["steps"]
        while state["cursor"] < len(steps):
            step = steps[state["cursor"]]
            sid, guard = step["id"], step.get("guard")
            from services.tests import _golden_fake_reject as rej

            if rej.skipped_unless_rejected(step, steps, vars_):  # #2149: reject-only step
                state["cursor"] += 1
                continue
            try:
                if step["type"] == "approval":
                    if guard and eval_guard_tristate(guard, vars_) is False:
                        from services.runtime.approval_skip import SKIPPED_OUTPUT
                        vars_[sid] = {"status": "approved", "decided_by": "system"}
                        _record(run, sid, "skipped", dict(SKIPPED_OUTPUT))  # no decision row
                        state["cursor"] += 1
                        continue
                    run["approvals"].append({"approval_id": f"appr_{run['run_id']}__{sid}",
                                             "step_id": sid, "status": "pending",
                                             "approver_role": step.get("approver_role")})
                    run["status"] = "awaiting_approval"
                    return
                # real-engine order (workflow._execute_step → step_for_each, Executor._run_step
                # → run_in_process): a for_each step is dispatched first and its guard is
                # evaluated PER ITEM (``_for_each``), where the item var is bound
                if (guard and not step.get("for_each")
                        and not eval_guard_strict(guard, vars_, raise_with=_raise)):
                    vars_[sid] = {"skipped": True, "guard": guard}
                    _record(run, sid, "skipped", None)
                    state["cursor"] += 1
                    continue
                outputs = (self._for_each(run, state, step) if step.get("for_each")
                           else self._execute(run, state, step))
            except Exception as exc:  # noqa: BLE001 — a failing step fails the run, loudly
                run.update(status="failed", error=f"{sid}: {type(exc).__name__}: {exc}")
                _record(run, sid, "failed", None)
                return
            _bind(vars_, sid, outputs)
            if outputs is not None:
                run["outputs"][sid] = outputs
            _record(run, sid, "succeeded", outputs)
            state["cursor"] += 1
        status, _, error = terminal_run_status(steps, vars_, degrade_enabled=True, vars_=vars_)
        from datetime import datetime, timezone

        run["finished_at"] = datetime.now(timezone.utc).isoformat()  # runs.finished_at
        run.update(status=status, error=error,
                   outcome="completed" if status == "succeeded" else None)

    def _for_each(self, run: dict, state: dict, step: dict) -> Any:
        """``step_for_each`` semantics: each item is the step on a copied blackboard."""
        from services.runtime import step_for_each as fe
        from services.runtime.executor import _resolve_value
        from services.runtime.specs.guard import eval_guard_strict
        from services.runtime.workflow_step_policy import item_error_fields

        results, fields = [], {}
        cfg = step["for_each"]
        for i, item in enumerate(fe.resolve_items(step, state["vars"], _resolve_value)):
            child = fe.child_step(step, i, item)  # as run_items: the item names its actor
            scope = {**state["vars"], fe.item_var(step): item}
            try:
                if child.get("guard") and not eval_guard_strict(child["guard"], scope,
                                                                raise_with=_raise):
                    results.append(("skipped", {"skipped": True}, None))
                    continue
                if (cfg.get("actor_from") and not cfg.get("actor_fallback")
                        and child.get("activity") == "mcp_call"
                        and fe.actor_sub_of(step, item) is None):
                    self._no_actor(run, child)  # #2648: the per-person call fails closed
                results.append(("succeeded", self._execute(run, {**state, "vars": scope},
                                                           child), None))
            except Exception as exc:  # noqa: BLE001 — reported per item, as the engine does
                if found := item_error_fields(exc):  # report[].reason/code, as run_items (#2082)
                    fields[i] = found
                results.append(("failed", None, f"{type(exc).__name__}: {exc}"))
        out = fe.collect(results, step["for_each"].get("gather"), fields=fields)
        if out["failed"] and step["for_each"].get("on_item_error", "fail") == "fail":
            raise fe.ForEachError(f"step {step['id']!r}: {out['failed']} item(s) failed")
        return out

    def _no_actor(self, run: dict, child: dict) -> None:
        """An item naming nobody: the per-person identity refuses (``reason=auth``), ledgered so a
        later write / hand-off is held as on the platform (#2648, TADS-68012 s07a)."""
        from services.runtime.tools.mcp_client_hub import McpCallError

        def refuse() -> Any:
            raise McpCallError(f"Không xác định được người đứng tên (Monitor) cho lượt gọi "
                               f"{child['inputs'].get('server')}.{child['inputs'].get('tool')}.",
                               reason="auth")
        self.faults.call(run["run_id"], child["id"], child["inputs"], refuse, arguments={})

    def _notify(self, run: dict, step: dict) -> Any:
        return notify_double(self, run, step)

    def _execute(self, run: dict, state: dict, step: dict) -> Any:
        from services.runtime.executor import _resolve_value

        vars_ = state["vars"]
        if step.get("activity") in DATASET_ACTIVITIES:
            return self.mocks.state(DATASET_STORE).run(
                step["activity"], _resolve_value(step.get("config") or {}, vars_),
                _resolve_value(step.get("inputs") or {}, vars_, fail_loud=True), self.tenant)
        if step.get("activity") == DEVICE_ACTIVITY:
            # ``${run_id}`` is the engine's own wiring: resolved leniently, the recording is not
            return self.mocks.state(DEVICE_STORE).run(
                _resolve_value(step.get("inputs") or {}, vars_))
        if step.get("activity") == "mcp_call":
            inputs = step["inputs"]
            # a bound step (ams-log-trace-multi-chain R-6) names its server/tool as ``${…}``:
            # resolved per item like the engine does, then checked against allowed_targets by
            # the activity's own rule before any call (McpTargetNotAllowed, never degraded)
            from services.runtime.activities.mcp_target import check_target

            server = str(_resolve_value(inputs["server"], vars_, fail_loud=True))
            tool = str(_resolve_value(inputs["tool"], vars_, fail_loud=True))
            check_target(inputs, server, tool)
            inputs = {**inputs, "server": server, "tool": tool}
            args = _resolve_value(inputs.get("arguments") or {}, vars_, fail_loud=True)
            write = inputs.get("compiled_effects") == "write"
            from services.runtime.tools.mcp_keep_items import apply as keep_items

            from services.runtime.tools.mcp_client_hub import McpCallError
            from services.runtime.tools.mcp_soft_read import degraded_output, degrades

            try:
                answer = self.faults.call(
                    run["run_id"], step["id"], inputs, lambda: self.mocks.run(
                        inputs["server"], inputs["tool"], args,
                        key=f"{run['run_id']}:{step['id']}" if write else None,
                        tenant=self.tenant, run_id=run["run_id"],
                        absent_on=inputs.get("absent_on")), arguments=args)
            except McpCallError as exc:  # the activity's own rule (activities/mcp_call)
                if degrades(inputs):
                    return degraded_output(exc.reason)
                raise
            # the hub's minimisation (mcp_client_hub.call_tool): only declared items remain
            from services.runtime.tools.mcp_redact_items import redact_at_hub

            return redact_at_hub(keep_items(answer, _resolve_value(inputs.get("keep_items"), vars_)),
                                 inputs.get("redact_items"))
        if step.get("activity") == "notify_send":
            return self._notify(run, step)
        if step["type"] == "handoff":
            from services.runtime.activities.handoff import allowed_target

            params = _resolve_value(step["inputs"], vars_, fail_loud=True)
            self.faults.hold_handoff(run["run_id"], step["id"], params)  # D-2, #2352
            target = allowed_target(params, str(params["target_workflow"]), self.tenant or "")
            return {"run_id": f"child_{run['run_id']}", "target_workflow": target, "inputs": params.get("inputs") or {}}  # noqa: E501 — #2371 golden asserts what is handed
        spec = step["config"]["skill_spec"]
        wiring = self.bindings.get(state["compiled"].canonical, {}).get(step["id"])
        if wiring is not None:
            return _interpret(spec, {n: src(vars_) for n, src in wiring.items()},
                              run["run_id"], step["id"], state["extra"])
        kinds = {op.get("kind") for op in spec.get("operations") or []}
        for store, ops in ((PORTAL_STORE, live_portal_ops), (WEB_SHOT_STORE, live_shot_ops)):
            if ops(spec):  # the REAL portal_session_api / a seeded web_page_screenshot (#2895)
                return self.mocks.state(store).run_step(self, run, step, spec, vars_)
        if isinstance(step.get("inputs"), dict) and step["inputs"] and not kinds & MODEL_KINDS:
            # the pack's own data-flow bindings (S1c-data) on the REAL interpreter
            from services.tests._golden_fake_prior_runs import fetch_data

            data = _resolve_value(step["inputs"], vars_, fail_loud=True)
            self.step_inputs[(run["run_id"], step["id"])] = data  # run_steps.inputs_json
            # a live fetch op (``prior_run_table``) reads the engine's own run history
            fetched = fetch_data(self, run, state["compiled"].definition, step["id"], spec,
                                 data)
            extra = {**state["extra"], "fetch_data": fetched} if fetched else state["extra"]
            if "requester_version" in kinds:   # #2375: content mode reads AgentOS's own ledger
                from services.tests._golden_fake_agent_comments import LEDGER_STORE

                extra = {**extra, "store": self.mocks.state(LEDGER_STORE)}
            if "target_readiness" in kinds:   # #2559: the op reads the RUN's tenant, nothing else
                assert extra["tenant_id"] == self.tenant, (extra.get("tenant_id"), self.tenant)
                extra = {**extra, "store": self.mocks.state(WORKFLOWS_STORE)}
            return _interpret(spec, data, run["run_id"], step["id"], extra)
        if self.model is None:
            raise AssertionError(f"step {step['id']!r}: no offline double "
                                 f"({sorted(op['kind'] for op in spec['operations'])})")
        return self.model(vars_, step, spec)


def _raise(msg: str, **_kw: Any) -> RuntimeError:
    return RuntimeError(msg)


def _record(run: dict, sid: str, status: str, outputs: Any) -> None:
    run["steps"] = [s for s in run["steps"] if s["step_id"] != sid]
    run["steps"].append({"step_id": sid, "status": status, "outputs": outputs})


def _interpret(spec: dict, data: dict[str, Any], run_id: str, step_id: str,
               extra: dict | None = None) -> dict:
    import pandas as pd

    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs

    frames = {k: pd.DataFrame(v) if isinstance(v, list) else v for k, v in data.items()}
    coro = Interpreter().run_skill_spec(spec, frames,
                                        extra={**(extra or {}), "run_id": run_id,
                                               "step_id": step_id})
    # the fake HTTP handler runs inside the runner's event loop → own loop in a thread
    with ThreadPoolExecutor(max_workers=1) as pool, wall_clock(extra):
        result = pool.submit(asyncio.run, coro).result()
    _stand_in_refs(result.outputs, run_id, step_id, (extra or {}).get("tenant_id"))
    outputs = _no_nan(jsonsafe_outputs(dict(result.outputs)))
    return {k: v for k, v in outputs.items() if not str(k).startswith("_")}


def _stand_in_refs(outputs: dict, run_id: str, step_id: str, tenant: str | None) -> None:
    """Stand-in for ``materialize_report_artifacts``, which this engine does not run: a report
    format that hands a file on (``Capability.hands_on_ref``) gets the ref the real path
    returns, so a later step's ``${<step>.report.ref}`` binds. It proves the wiring only: no
    bytes are stored, and neither the tenant check nor a storage failure is exercised."""
    from dataclasses import replace

    from services.runtime.operations.base import ReportArtifact
    from services.runtime.report_delivery.capabilities import CAPABILITIES
    from services.runtime.report_delivery.contracts import RenderedDelivery

    for value in outputs.values():
        if isinstance(value, ReportArtifact) and value.deliveries:
            value.deliveries = tuple(
                replace(d, ref=f"minio://golden/tenants/{tenant or 'fake'}/runs/{run_id}/"
                               f"{step_id}/{d.filename}")
                if isinstance(d, RenderedDelivery) and CAPABILITIES[d.format].hands_on_ref
                else d
                for d in value.deliveries)


def _no_nan(value: Any) -> Any:
    """A missing cell is JSON ``null`` on the wire (JSONB has no NaN)."""
    if isinstance(value, float) and value != value:
        return None
    if isinstance(value, dict):
        return {k: _no_nan(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_no_nan(v) for v in value]
    return value


# ── run a golden through the REAL runner + scorer ─────────────────────────────


def run_golden(golden: Path, out: Path, workflows: dict[str, Compiled], *,
               tenant: str | None = None, **engine_kw: Any) -> tuple[int, dict, GoldenEngine]:
    """``(scorer exit code, scores.json, engine)`` for ``golden`` on the fake engine.
    ``tenant`` is passed to the runner as ``--tenant`` (shared pack → instance id). A case that
    names its own ``tenant`` must run in it: a replay whose tenant differs fails (one source)."""
    from services.runtime.ai.eval import workflow_golden_run as runner
    from services.runtime.ai.eval import workflow_golden_score as scorer
    from services.runtime.ai.eval.workflow_golden_data import load_golden

    golden_set = load_golden(golden)
    config = golden_set.config
    assert_cases_run_in(golden_set.cases, tenant)
    overrides = {c["trigger"]["inputs"]["ticket"]["key"]: c["workflows"]
                 for c in golden_set.cases if c.get("workflows")}
    mocks = GoldenMocks(config["mock_servers"])
    engine = GoldenEngine(workflows, mocks, tenant=tenant,
                          **{**{k: config.get(k) for k in ("clock", "system_now")}, **engine_kw})
    engine.workflow_overrides = overrides
    http = engine.client()
    argv = ["--golden", str(golden), "--out", str(out), "--poll-s", "0", "--password", "demo"]
    try:
        assert runner.main(argv + (["--tenant", tenant] if tenant else []),
                           mocks=mocks, http=http) == 0
    finally:
        asyncio.run(http.aclose())
    code = scorer.main(["--golden", str(golden), "--run", str(out)])
    return code, json.loads((out / "scores.json").read_text(encoding="utf-8")), engine


def run_and_score(golden: Path, out: Path, pack_file: str, *, tenant: str,
                  **engine_kw: Any) -> tuple[int, dict]:
    """A shipped pack file (read from :data:`PACKS` at call time) run on ``golden`` as the
    ``tenant`` instance — ``(scorer exit code, scores.json)``."""
    workflows = compile_workflows(load_pack_file(pack_file), tenant)
    code, scores, _ = run_golden(golden, out, workflows, tenant=tenant, **engine_kw)
    return code, scores

