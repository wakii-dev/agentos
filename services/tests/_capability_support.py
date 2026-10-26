"""Shared synthetic rows for the capability-registry tests (test_capability_*.py).

Generic data only (rules §3.2): two published workflows the caller may use, one
personal workflow of another owner, one workflow of another tenant, a library-style
skill that calls one MCP tool, and the MCP server/tools it references.
"""
from __future__ import annotations

import hashlib
import json

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
CALLER = "cap.caller"
STRANGER = "cap.stranger"
WORKER = "wk_cap_registry_1"
WF_SHARED = "wf_cap_shared"
WF_WORKER = "wf_cap_worker"
WF_PRIVATE = "wf_cap_private"
WF_FOREIGN = "wf_cap_foreign"
SKILL = "sk_cap_read.fptshop"
SKILL_PRIVATE = "sk_cap_private"


class Caller:
    """Stand-in principal (the attribute names ``allowed_labels`` reads)."""

    def __init__(self, username: str = CALLER, tenant_id: str = TENANT,
                 roles: tuple[str, ...] = ("finance.operator",)) -> None:
        self.username = username
        self.tenant_id = tenant_id
        self.roles = list(roles)
        self.groups: list[str] = []
        self.departments: list[str] = []
        self.kind = "human"
        self.email = f"{username}@example.test"
        self.name = username

    @property
    def is_admin(self) -> bool:
        return "platform.admin" in self.roles

    @property
    def is_service(self) -> bool:
        return False


def fake_embed(text: str) -> list[float]:
    """Deterministic unit-ish vector of the configured dimension (rows, not meaning)."""
    from services.api.config_flags import get_embedding_dim

    dim = get_embedding_dim()
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    return [((seed[i % len(seed)] / 255.0) - 0.5) for i in range(dim)]


def mcp_spec() -> dict:
    return {
        "skill_id": "sk_cap_read", "name": "Đọc số dư", "skill_type": "fetch",
        "mission": "Đọc một con số qua công cụ MCP (chỉ đọc).",
        "inputs": [{"name": "employee", "type": "string", "required": True}],
        "outputs": [{"name": "balance_days", "type": "integer"}],
        "operations": [{"id": "read", "kind": "fetch", "description": "Đọc qua MCP.",
                        "params": {"source": "mcp", "server": "inside",
                                   "tool": "leave_balance", "idempotency": "none"}}],
    }


def definition(name: str) -> dict:
    return {"workflow_id": name, "domain": "finance",
            "inputs": [{"name": "period", "type": "date", "required": True},
                       {"name": "note", "type": "text"}],
            "steps": [{"id": "read", "type": "ai_generated", "depends_on": [],
                       "config": {"skill_spec": mcp_spec()}}]}


def _wf(cur, wid: str, *, tenant: str, owner: str, visibility: str, name: str,
        description: str, worker: str | None = None, version: bool = True) -> None:
    body = definition(wid)
    cur.execute(
        "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, visibility, "
        "status, definition_json, worker_id, version) VALUES "
        "(%s,%s,%s,%s,%s,%s,'published',%s::jsonb,%s,'1.0.0')",
        (wid, tenant, name, description, owner, visibility, json.dumps(body), worker))
    if version:
        from services.runtime.workflow_versions._common import definition_hash

        cur.execute(
            "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
            "definition_json, definition_hash) VALUES (%s,%s,%s,'1.0.0',%s::jsonb,%s)",
            (f"v_{wid}", wid, tenant, json.dumps(body), definition_hash(body)))
        cur.execute("UPDATE workflows SET current_version_id=%s WHERE id=%s",
                    (f"v_{wid}", wid))


def seed_registry(conn) -> None:
    """Idempotent within one cloned test DB (call once per test)."""
    from services.runtime.skills.versioning import definition_hash as skill_hash

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub, visibility,"
            " description, config_json) VALUES (%s,%s,%s,%s,'tenant',%s,%s::jsonb)",
            (WORKER, TENANT, "Cap Registry Một", CALLER, "Nhân viên số thử. Làm việc thử.",
             json.dumps({"pack_ref": {"pack_id": "cap-pack", "worker_id": "wk_cap",
                                      "tenant_id": TENANT}})))
        _wf(cur, WF_SHARED, tenant=TENANT, owner=STRANGER, visibility="tenant",
            name="Đối soát thử nghiệm", description="Đối soát số liệu thử. Chi tiết thêm.")
        _wf(cur, WF_WORKER, tenant=TENANT, owner=CALLER, visibility="personal",
            name="Tổng hợp thử nghiệm", description="Tổng hợp báo cáo thử.", worker=WORKER)
        _wf(cur, WF_PRIVATE, tenant=TENANT, owner=STRANGER, visibility="personal",
            name="Bảng lương mật thử", description="Chỉ chủ sở hữu.")
        _wf(cur, WF_FOREIGN, tenant=OTHER_TENANT, owner=CALLER, visibility="tenant",
            name="Việc tenant khác", description="Tenant khác.")
        spec = mcp_spec()
        for sid, owner, vis in ((SKILL, STRANGER, "ho"), (SKILL_PRIVATE, STRANGER, "personal")):
            cur.execute(
                "INSERT INTO skills (id, tenant_id, skill_type, name, description, owner_sub,"
                " visibility, status, current_version_id) VALUES "
                "(%s,%s,'fetch',%s,%s,%s,%s,'published',%s)",
                (sid, TENANT, f"Kỹ năng {sid}", "Đọc số dư.", owner, vis, f"sv_{sid}"))
            cur.execute(
                "INSERT INTO skill_versions (id, skill_id, tenant_id, version, spec_json, "
                "definition_hash) VALUES (%s,%s,%s,'1.0.0',%s::jsonb,%s)",
                (f"sv_{sid}", sid, TENANT, json.dumps(spec), skill_hash(spec)))
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url) VALUES "
            "('srv_cap_inside', %s, 'inside', 'https://inside.example.test')", (TENANT,))
        for tool in ("leave_balance", "unrelated_tool"):
            cur.execute(
                "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                "description, input_schema) VALUES (%s,%s,'inside',%s,%s,%s::jsonb)",
                (f"t_cap_{tool}", TENANT, tool, f"Công cụ {tool}.",
                 json.dumps({"properties": {"employee_id": {"type": "string"}},
                             "required": ["employee_id"]})))
    conn.commit()
