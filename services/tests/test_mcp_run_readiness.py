"""Run-start readiness that depends on the run's inputs (spec mcp-aegis-jira-confluence
R-6 / R-15) — the extension of the one run-door gate ``mcp_credential_gate.
assert_run_ready``. Real PG, real resolver, the endpoint registry's own table.

Red when reverted:
  * ``assert_bindings_ready`` ignores ``inputs`` → every ``refused`` test passes the gate;
  * the inputs-only conjunct rule off (every guarded step counts) → ``…left_empty…`` refused;
  * ``aegis_endpoint`` not consulted → the aegis tests flip;
  * ``required_with`` unread → ``test_space_without_group_is_refused``.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.tools import mcp_credential_gate as gate
from services.runtime.tools.mcp_endpoints_ddl import statements as endpoint_ddl

from ._mcp_credentials_support import SERVER, TENANT, WORKFLOW, mcp_step, seed

DEFINITION = {
    "inputs": [{"name": "space_key", "label": "Space Confluence"},
               {"name": "group", "label": "Group Confluence", "required_with": ["space_key"]},
               {"name": "doc_group", "label": "Group Tailieu"}],
    "steps": [{**mcp_step("s_read", "search", "tracker-search"), "guard": "doc_group"},
              {**mcp_step("s_grant", "search", "tracker-search"),
               "guard": "doc_group and (not space_key or s_read.items)",
               "depends_on": ["s_read"]}]}


@pytest.fixture
def conn(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
    with pg_store._conn() as c:
        seed(c, strategy="user", definition=DEFINITION)
        with c.cursor() as cur:
            for stmt in endpoint_ddl():
                cur.execute(stmt)
        c.commit()
        yield c


def _registry(conn, status: str) -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO mcp_endpoints (server_key, environment, base_url, status, "
                    " updated_by) VALUES (%s, 'ci', %s, %s, 'test')",
                    (SERVER, "" if status == "planned" else "https://tracker.frt.vn", status))
    conn.commit()


def _ready(conn, inputs: dict) -> None:
    gate.assert_run_ready(conn, tenant_id=TENANT, workflow_id=WORKFLOW,
                          definition=DEFINITION, inputs=inputs)


def test_a_planned_system_the_inputs_activate_is_refused_naming_the_input(conn):
    _registry(conn, "planned")
    with pytest.raises(gate.CredentialNotReady) as err:
        _ready(conn, {"doc_group": "nhom-a"})
    assert [m["reason"] for m in err.value.missing] == ["server_not_connected"]
    assert str(err.value) == ("Tracker chưa được nối ở môi trường này. Bỏ trống ô "
                              "«Group Tailieu» để chạy phần còn lại của yêu cầu.")


def test_a_planned_system_the_inputs_leave_empty_does_not_block(conn):
    _registry(conn, "planned")
    _ready(conn, {"doc_group": "", "space_key": "SP", "group": "g"})


def test_a_ready_or_unregistered_system_runs(conn):
    _ready(conn, {"doc_group": "nhom-a"})  # no registry row: not judged
    _registry(conn, "ready")
    _ready(conn, {"doc_group": "nhom-a"})


def test_without_inputs_the_door_keeps_the_credential_only_gate(conn):
    _registry(conn, "planned")
    gate.assert_run_ready(conn, tenant_id=TENANT, workflow_id=WORKFLOW,
                          definition=DEFINITION)  # publish / schedule shape unchanged


def _aegis(conn, base_url: str) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET transport = 'aegis', base_url = %s "
                    "WHERE tenant_id = %s AND server_key = %s", (base_url, TENANT, SERVER))
    conn.commit()


def test_an_aegis_system_without_any_endpoint_is_not_connected(conn):
    _aegis(conn, "")
    with pytest.raises(gate.CredentialNotReady):
        _ready(conn, {"doc_group": "nhom-a"})


def test_an_aegis_system_is_connected_by_the_deployment_base(conn, monkeypatch):
    _aegis(conn, "")
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "http://ci-aegis.frt.local")
    _ready(conn, {"doc_group": "nhom-a"})


def test_space_without_group_is_refused(conn):
    with pytest.raises(gate.CredentialNotReady) as err:
        _ready(conn, {"space_key": "SP"})
    assert str(err.value) == "Có «Space Confluence» thì cần nhập «Group Confluence»."
    _ready(conn, {"space_key": "SP", "group": "g"})
    _ready(conn, {})  # Jira-only request: Group may stay empty


def test_the_chat_door_passes_the_plan_inputs(conn):
    from services.runtime.intent import dispatch

    _registry(conn, "planned")
    row = {"id": WORKFLOW, "tenant_id": TENANT, "worker_id": "w",
           "definition_json": json.loads(json.dumps(DEFINITION))}
    with pytest.raises(gate.CredentialNotReady):
        dispatch._assert_credentials_ready(None, row, tenant_id=TENANT,
                                           workflow_id=WORKFLOW, conn=conn,
                                           inputs={"doc_group": "nhom-a"})


def test_the_portal_run_door_answers_409_with_the_sentence(conn, pg_store):
    from services.api import _run_start_service as start_service

    _registry(conn, "planned")
    from services.api.errors import AppException

    with pytest.raises(AppException) as err:
        start_service.assert_credentials_ready(
            pg_store, {"definition_json": DEFINITION}, DEFINITION, TENANT, WORKFLOW,
            inputs={"doc_group": "nhom-a"})
    assert str(err.value) == "RESOURCE_CONFLICT"
    assert err.value.safe_detail.startswith("Tracker chưa được nối ở môi trường này.")
