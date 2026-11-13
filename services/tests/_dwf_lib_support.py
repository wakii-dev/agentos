"""Shared builders for the digital-worker-factory A-lib tests (test_dwf_lib_*.py).

Synthetic, generic data only (rules §3.2): a library definition that reads one MCP
tool, and v2 worker packs derived from the shipped ``hr-leave-request`` pack so the
MCP declarations the gate needs are real, not invented.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.skills.versioning import gate_signature
from services.runtime.tools.mcp_schema_ddl import apply_to
from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.tests._legacy_leave_pack import legacy_leave_pack

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
MAINTAINER = "maint.sub-0001"
LIB_SKILL = "sk_demo_read_balance"


def library_spec(*, extra_output: bool = False, inputs_type: str = "string") -> dict:
    outputs = [{"name": "balance_days", "type": "integer"}]
    if extra_output:
        outputs.append({"name": "as_of", "type": "string"})
    return {
        "skill_id": LIB_SKILL, "name": "Đọc số dư", "skill_type": "fetch",
        "mission": "Đọc một con số qua công cụ MCP (chỉ đọc).",
        "inputs": [{"name": "employee", "type": inputs_type, "required": True}],
        "outputs": outputs,
        "operations": [{
            "id": "read_balance", "kind": "fetch", "description": "Đọc qua MCP.",
            "params": {"source": "mcp", "server": "inside", "tool": "leave_balance",
                       "idempotency": "none",
                       "arguments": {"employee_id": "${employee}"}},
        }],
        "acceptance_criteria": [], "version": 1,
    }


WRITE_SKILL = "sk_demo_open_ticket"
EXAMPLES = ["cho em xin nghỉ vài ngày", "em muốn nghỉ phép", "xin nghỉ phép tuần sau",
            "em cần nghỉ hai ngày", "đăng ký nghỉ phép giúp em", "tạo đơn nghỉ phép",
            "em xin nghỉ ốm ngày mai", "làm đơn nghỉ cho em"]
NEGATIVES = ["số ngày phép của em còn bao nhiêu", "quy định nghỉ phép thế nào",
             "ai duyệt đơn nghỉ của em"]


def write_spec() -> dict:
    """The write side (``tool_call`` on ssc.ticket_create), copied from the shipped pack."""
    step = legacy_leave_pack()["workflow"]["definition"]["steps"][2]
    return {**copy.deepcopy(step["config"]["skill_spec"]), "skill_id": WRITE_SKILL}


def _entry(skill_id: str, version: str, spec: dict, server: str, tool: str,
           parameters: list) -> dict:
    return {"skill_id": skill_id, "version": version, "status": "published",
            "owner": MAINTAINER, "mcp_server": server, "tools": [tool],
            "credential": "required", "parameters": parameters, "spec": spec}


def library_pack(*, version: str = "1.0.0", spec: dict | None = None,
                 tenants: tuple[str, ...] = (TENANT,), skill_id: str = LIB_SKILL) -> dict:
    """A library pack in the ``WorkerPackLibrary`` shape of worker-pack.schema.json:
    the read definition (``version``/``spec`` apply to it) + a fixed write one."""
    spec = {**(spec or library_spec()), "skill_id": skill_id}
    return {"pack_id": "library-demo", "pack_version": version, "schema": 2,
            "deployment": {"kind": "ho_shared", "tenants": list(tenants)},
            "skills": [
                _entry(skill_id, version, spec, "inside", "leave_balance",
                       [{"name": "employee"}]),
                _entry(WRITE_SKILL, "1.0.0", write_spec(), "ssc", "ticket_create", []),
            ]}


def install_library(store, *, tested: bool = True, publish: bool = True, **kw) -> dict:
    """Install → contract trial (``mark_tested``, factory T-0c) → maintainer publish.

    The real order: a pack never claims a passed trial; the signature is recorded by
    the trial run, then the maintainer review publishes."""
    from services.runtime.skills.store import mark_tested
    from services.runtime.workforce_seed.skill_library import library_row_id

    pack = library_pack(**kw)
    summary = seed_worker_pack(store, pack, owner_sub=MAINTAINER)
    if not tested:
        return summary
    for entry in pack["skills"]:
        for tenant in pack["deployment"]["tenants"]:
            row = library_row_id(entry["skill_id"], tenant)
            current = fetch(store, "SELECT v.version FROM skills s JOIN skill_versions v "
                                   "ON v.id = s.current_version_id WHERE s.id=%s", (row,))
            if current and current[0]["version"] == entry["version"]:
                continue
            mark_tested(store, tenant, row, version=entry["version"],
                        signature=gate_signature(entry["spec"]), actor_sub=MAINTAINER,
                        is_admin=True)
    if publish:
        summary = seed_worker_pack(store, pack, maintainer_sub=MAINTAINER)
    return summary


def worker_pack_v2(*, version: str = "2.0.0", params: dict | None = None,
                   second: bool = True, wf_suffix: str = "") -> dict:
    """``hr-leave-request`` reshaped as v2: ``check_balance`` USES the library skill."""
    base = copy.deepcopy(legacy_leave_pack())
    workflow = base.pop("workflow")
    workflow["id"] = f"wf_dwf_lib_main{wf_suffix}"
    workflow["version"] = version
    steps = workflow["definition"]["steps"]
    steps[0] = {"id": "check_balance", "type": "ai_generated", "title": "Kiểm số dư",
                "depends_on": [],
                "skill_ref": {"skill_id": LIB_SKILL, "version": "1.0.0"},
                "params": params if params is not None else {"employee": "${initiator}"}}
    write = steps[2]
    steps[2] = {k: write[k] for k in ("id", "type", "title", "depends_on", "guard",
                                      "degrade_when_skipped")}
    steps[2]["skill_ref"] = {"skill_id": WRITE_SKILL, "version": "1.0.0"}
    workflow.update({"data_purpose": "Xử lý đơn nghỉ phép của nhân viên (thử nghiệm).",
                     "data_classes": ["employee"],
                     "intent": {"examples": list(EXAMPLES), "negative_examples": list(NEGATIVES)}})
    workflows = [workflow]
    if second:
        other = copy.deepcopy(workflow)
        other["id"] = f"wf_dwf_lib_second{wf_suffix}"
        other["name"] = "Quy trình thứ hai"
        other.pop("intent")
        other["status"] = "published"
        workflows.append(other)
    base.update({"pack_id": "dwf-lib-demo", "pack_version": version, "schema": 2,
                 "workflows": workflows,
                 "intent_labels": [f"workflow:{w['id']}" for w in workflows]})
    # R-12: a v2 pack names the server_key only; the URL is the registry's (the gateway
    # endpoint the ``store`` fixture configures, or an operator-written row).
    # The tool schemas come from the server's contract (pack_tools), never inline.
    # A ``transport='aegis'`` server (lc-inside-service, mcp-aegis-inside) is operator
    # registry config with no v2 pack shape, and this demo's steps never call it.
    base["mcp_servers"] = [s for s in base.get("mcp_servers") or [] if not s.get("transport")]
    for server in base["mcp_servers"]:
        server.pop("base_url", None)
        server.pop("tools", None)
    base["worker"]["worker_id"] = "wk_dwf_lib_demo"
    base["worker"]["owner_sub"] = "owner.sub-0001"
    return base


#: The one MCP gateway endpoint a v2 pack's new server rows point at (in-cluster name).
GATEWAY_URL = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"


@pytest.fixture
def store(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GATEWAY_URL)
    with pg_store._conn() as conn:
        apply_to(conn)
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_store


def fetch(store, sql: str, params: tuple = ()) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(conn, sql, params)]
