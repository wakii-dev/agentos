"""Tests for aegis server catalog refresh (spec mcp-aegis-inside R-4, R-8, R-6)."""
import copy
import json
import pytest
from unittest.mock import AsyncMock, patch

from services.runtime.tools.mcp_catalog_sync import (
    RefreshReport, parse_aegis_tool, label_from_annotations, CatalogError
)
from services.runtime.tools.mcp_server_admin import _check_url
from services.runtime.tools.mcp_schema_ddl import TABLE_SERVERS, TABLE_SERVER_TOOLS


class TestParseAegisTool:
    """parse_aegis_tool: unprefixed name, no split_gateway_name."""

    def test_parse_aegis_tool_with_annotation_read(self):
        """Tool with readOnlyHint=true → effects=read, L0."""
        tool = {
            "name": "getStatus",
            "description": "Get status",
            "inputSchema": {"type": "object", "properties": {}},
            "outputSchema": {"type": "object"},
            "annotations": {"readOnlyHint": True}
        }
        row, err = parse_aegis_tool(tool, "inside")
        assert err is None
        assert row["tool_name"] == "getStatus"
        assert row["effects"] == "read"
        assert row["delegation_level"] == "L0"

    def test_parse_aegis_tool_no_annotation_defaults_write_L3(self):
        """Tool without annotation → effects=write, L3 (fail-closed)."""
        tool = {
            "name": "createTicket",
            "description": "Create ticket",
            "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}},
            "outputSchema": {"type": "object"}
        }
        row, err = parse_aegis_tool(tool, "ssc")
        assert err is None
        assert row["effects"] == "write"
        assert row["delegation_level"] == "L3"
        assert row["label_source"] == "default"

    def test_parse_aegis_tool_missing_input_schema(self):
        """Missing inputSchema → skip with reason."""
        tool = {"name": "bad", "description": "Bad tool", "outputSchema": {}}
        row, err = parse_aegis_tool(tool, "inside")
        assert row is None
        assert "inputSchema" in err


class TestRefreshCatalogAegis:
    """refresh_catalog: loop aegis servers, per-server error handling."""

    @pytest.mark.asyncio
    async def test_refresh_catalog_aegis_server_unprefixed_names(self, pg_conn):
        """Aegis server refresh uses unprefixed tool names, no split_gateway_name."""
        from services.runtime.tools.mcp_catalog_sync import refresh_catalog

        # Seed an aegis server
        with pg_conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE_SERVERS} "
                "(id, tenant_id, server_key, display_name, base_url, "
                "transport, token_strategy, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                ("mcps_t1_inside", "t1", "inside", "Inside", "https://mock-inside/mcp/inside",
                 "aegis", "user", "L3", "test"))
            cur.execute(
                f"INSERT INTO {TABLE_SERVERS} "
                "(id, tenant_id, server_key, display_name, base_url, "
                "token_strategy, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                ("mcps_t1_gw", "t1", "gw", "Gateway", "https://gw", "user", "L3", "test"))
        pg_conn.commit()

        # Mock gateway and aegis responses
        gateway_tools = [{"name": "gw_op1", "inputSchema": {"type": "object"}}]
        aegis_tools = [
            {"name": "getLeaves", "inputSchema": {"type": "object"}}
        ]

        with patch("services.runtime.tools.mcp_wire.list_tools") as mock_list:
            async def side_effect(endpoint, **kwargs):
                if "inside" in endpoint:
                    return aegis_tools
                return gateway_tools
            mock_list.side_effect = side_effect

            report = await refresh_catalog(pg_conn, tenant_id="t1", token="tk", actor="test")

        # Verify aegis tool stored with unprefixed name
        with pg_conn.cursor() as cur:
            cur.execute(
                f"SELECT tool_name FROM {TABLE_SERVER_TOOLS} "
                "WHERE tenant_id = %s AND server_key = %s",
                ("t1", "inside"))
            tools = [r["tool_name"] for r in cur.fetchall()]
        assert "getLeaves" in tools  # Not "inside_getLeaves" (unprefixed)

    @pytest.mark.asyncio
    async def test_refresh_catalog_aegis_no_annotation_write_L3(self, pg_conn):
        """Tool without annotation → write/L3 (fail-closed)."""
        from services.runtime.tools.mcp_catalog_sync import refresh_catalog

        # Seed aegis server
        with pg_conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE_SERVERS} "
                "(id, tenant_id, server_key, display_name, base_url, "
                "transport, token_strategy, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                ("mcps_t2_inside", "t2", "inside", "Inside", "https://mock-inside/mcp/inside",
                 "aegis", "user", "L3", "test"))
            cur.execute(
                f"INSERT INTO {TABLE_SERVERS} "
                "(id, tenant_id, server_key, display_name, base_url, "
                "token_strategy, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                ("mcps_t2_gw", "t2", "gw", "Gateway", "https://gw", "user", "L3", "test"))
        pg_conn.commit()

        # Tool with no annotations (fail-closed)
        tools = [{"name": "op", "inputSchema": {"type": "object"}}]

        with patch("services.runtime.tools.mcp_wire.list_tools",
                   new_callable=AsyncMock) as mock_list:
            mock_list.return_value = tools

            await refresh_catalog(pg_conn, tenant_id="t2", token="tk", actor="test")

        # Verify tool has effects=write, delegation_level=L3
        with pg_conn.cursor() as cur:
            cur.execute(
                f"SELECT effects, delegation_level FROM {TABLE_SERVER_TOOLS} "
                "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s",
                ("t2", "inside", "op"))
            row = cur.fetchone()
        assert row["effects"] == "write"
        assert row["delegation_level"] == "L3"

    @pytest.mark.asyncio
    async def test_refresh_catalog_aegis_error_continues(self, pg_conn, monkeypatch):
        """One failing aegis server reported in per_server_errors; gateway refresh still applies."""
        from services.runtime.tools.mcp_catalog_sync import refresh_catalog

        monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gateway.test/mcp")

        # Seed 2 aegis servers + gateway
        with pg_conn.cursor() as cur:
            for key in ["s1", "s2"]:
                cur.execute(
                    f"INSERT INTO {TABLE_SERVERS} "
                    "(id, tenant_id, server_key, display_name, base_url, "
                    "transport, token_strategy, delegation_level, enabled, updated_by) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                    (f"mcps_t3_{key}", "t3", key, f"Server {key}", f"https://mock-{key}",
                     "aegis", "user", "L3", "test"))
            cur.execute(
                f"INSERT INTO {TABLE_SERVERS} "
                "(id, tenant_id, server_key, display_name, base_url, "
                "token_strategy, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                ("mcps_t3_gw", "t3", "gw", "Gateway", "https://gw", "user", "L3", "test"))
        pg_conn.commit()

        from services.runtime.tools.mcp_client_hub import McpCallError

        def list_tools_side_effect(endpoint, **kwargs):
            if "s1" in endpoint:
                raise McpCallError("Network error", reason="http")
            elif "s2" in endpoint:
                return [{"name": "s2_op", "inputSchema": {"type": "object"}}]
            else:  # gateway
                return [{"name": "gw_op", "inputSchema": {"type": "object"}}]

        with patch("services.runtime.tools.mcp_wire.list_tools",
                   new_callable=AsyncMock) as mock_list:
            mock_list.side_effect = list_tools_side_effect

            report = await refresh_catalog(pg_conn, tenant_id="t3", token="tk", actor="test")

        # Verify s1 error in per_server_errors, s2 and gateway still processed
        assert any(e["server_key"] == "s1" for e in report.per_server_errors)
        assert "mcp:s2.s2_op" in report.upserted
        assert "mcp:gw.op" in report.upserted  # gateway names are <server>_<tool>

    @pytest.mark.asyncio
    async def test_refresh_dials_the_deployment_aegis_base_not_a_stale_row(
            self, pg_conn, monkeypatch):
        """R-14: refresh dials where the hub calls — the env base wins over the row's URL
        (a row seeded under an older base, e.g. https, must not break the refresh)."""
        from services.runtime.tools.mcp_catalog_aegis import refresh_aegis_servers

        monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "http://aegis.test/")
        servers = [{"server_key": "lc", "base_url": "https://aegis.test/mcp/lc"}]
        with patch("services.runtime.tools.mcp_wire.list_tools",
                   new_callable=AsyncMock) as mock_list:
            mock_list.return_value = []
            await refresh_aegis_servers(pg_conn, servers, tenant_id="t9", token="tk",
                                        actor="test")
        assert mock_list.call_args.args[0] == "http://aegis.test/mcp/lc"

    @pytest.mark.asyncio
    async def test_refresh_catalog_empty_aegis_tools_disables_nothing(self, pg_conn):
        """Empty tools/list from aegis server disables no tools."""
        from services.runtime.tools.mcp_catalog_sync import refresh_catalog

        # Seed aegis server with existing tool
        with pg_conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE_SERVERS} "
                "(id, tenant_id, server_key, display_name, base_url, "
                "transport, token_strategy, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                ("mcps_t4_inside", "t4", "inside", "Inside", "https://mock-inside/mcp/inside",
                 "aegis", "user", "L3", "test"))
            # Pre-existing tool
            cur.execute(
                f"INSERT INTO {TABLE_SERVER_TOOLS} "
                "(id, tenant_id, server_key, tool_name, input_schema, output_schema, "
                "effects, delegation_level, enabled, source, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, 'gateway', %s)",
                ("mcpt_t4_inside_oldop", "t4", "inside", "oldop", "{}", "{}", "write", "L3", "test"))
            cur.execute(
                f"INSERT INTO {TABLE_SERVERS} "
                "(id, tenant_id, server_key, display_name, base_url, "
                "token_strategy, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s)",
                ("mcps_t4_gw", "t4", "gw", "Gateway", "https://gw", "user", "L3", "test"))
        pg_conn.commit()

        with patch("services.runtime.tools.mcp_wire.list_tools",
                   new_callable=AsyncMock) as mock_list:
            async def side_effect(endpoint, **kwargs):
                if "inside" in endpoint:
                    return []  # Empty
                return [{"name": "gw_op", "inputSchema": {"type": "object"}}]
            mock_list.side_effect = side_effect

            await refresh_catalog(pg_conn, tenant_id="t4", token="tk", actor="test")

        # Verify oldop still enabled (not disabled)
        with pg_conn.cursor() as cur:
            cur.execute(
                f"SELECT enabled FROM {TABLE_SERVER_TOOLS} "
                "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s",
                ("t4", "inside", "oldop"))
            row = cur.fetchone()
        assert row["enabled"] is True


class TestAdminCheckUrlLock:
    """_check_url locks base_url for aegis servers (R-8 BE)."""

    def test_check_url_aegis_locked(self):
        """transport='aegis' → base_url is locked."""
        with pytest.raises(CatalogError) as exc_info:
            _check_url("https://new.url", server_transport="aegis")
        assert exc_info.value.code == "base_url_locked"

    def test_check_url_gateway_allows_update(self, monkeypatch):
        """A non-aegis server on the gateway transport may have its base_url edited."""
        monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
        result = _check_url("https://valid.url", server_transport=None)
        assert "https://valid.url" in result


class TestSeedAegisServer:
    """The real pack seeds the aegis leave servers (lc-leave + lc-leave-request, as aegis
    kong-routes f59d436 offers them) with transport='aegis' (R-6, AD-5)."""

    @pytest.fixture
    def store(self, pg_store):
        from services.runtime.tools import mcp_policy
        from services.runtime.tools.mcp_schema_ddl import apply_to

        with pg_store._conn() as conn:
            apply_to(conn)
        mcp_policy.invalidate_policy_cache()
        return pg_store

    @staticmethod
    def _server(store, tenant: str, key: str = "lc-leave-request") -> dict:
        with store._conn() as conn:
            return store._fetchall(
                conn, f"SELECT transport, base_url FROM {TABLE_SERVERS} "
                "WHERE tenant_id = ? AND server_key = ?", (tenant, key))[0]

    def test_pack_seeds_aegis_server_with_the_kind_mock_url(self, store, monkeypatch):
        from services.runtime.workforce_seed import seed_worker_pack

        monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
        seed_worker_pack(store, "hr-leave-request", tenant_id="t_aegis1")
        for key in ("lc-leave", "lc-leave-request"):
            row = self._server(store, "t_aegis1", key)
            assert row["transport"] == "aegis"
            assert row["base_url"] == (f"http://mcp-mock-{key}.agentos.svc.cluster"
                                       f".local:8000/mcp/{key}")

    def test_aegis_base_url_env_points_the_seed_at_aegis(self, store, monkeypatch):
        from services.runtime.workforce_seed import load_pack, seed_worker_pack

        monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "https://ci-aegis.frt.local/")
        pack = load_pack("hr-leave-request")  # + a non-aegis server (1.3.0 has none)
        direct = {**copy.deepcopy(pack["mcp_servers"][0]), "server_key": "lc-direct",
                  "base_url": "http://mcp-mock.agentos.svc.cluster.local:8000/mcp"}
        direct.pop("transport")
        pack["mcp_servers"].append(direct)
        seed_worker_pack(store, pack, tenant_id="t_aegis2")
        for key in ("lc-leave", "lc-leave-request"):
            assert self._server(store, "t_aegis2", key)["base_url"] == (
                f"https://ci-aegis.frt.local/mcp/{key}")
        with store._conn() as conn:  # a non-aegis server keeps its pack URL
            inside = store._fetchall(conn, f"SELECT base_url FROM {TABLE_SERVERS} "
                                     "WHERE tenant_id = ? AND server_key = ?",
                                     ("t_aegis2", "lc-direct"))[0]
        assert inside["base_url"] == "http://mcp-mock.agentos.svc.cluster.local:8000/mcp"

    @pytest.mark.parametrize("env", [None, "https://ci-aegis.frt.local/"])
    def test_a_v2_aegis_server_gets_its_own_url_never_the_gateway(self, monkeypatch, env):
        """spec mcp-aegis-jira-confluence R-1: a v2 pack's ``transport: aegis`` server is
        written like a v1 one (R-6): the aegis base when set, else the pack's kind mock;
        a v2 server WITHOUT transport still may not name a URL."""
        from services.runtime.workforce_seed.loader import PackValidationError
        from services.runtime.workforce_seed.writers import _server_base_url

        mock = "http://mcp-mock-jira.agentos.svc.cluster.local:8000/mcp/jira"
        if env:
            monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", env)
        else:
            monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
        monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
        pack = {"pack_id": "p", "schema": 2}
        server = {"server_key": "jira", "transport": "aegis", "base_url": mock}
        want = "https://ci-aegis.frt.local/mcp/jira" if env else mock
        assert _server_base_url(None, None, pack, server, "t1") == want
        if not env:
            class _Rows:  # the tenant's registered row, if any (AD-3: kept when no URL)
                def __init__(self, row):
                    self.row = row

                def _fetchone(self, conn, sql, params):
                    return self.row

            bare = {"server_key": "jira", "transport": "aegis"}
            with pytest.raises(PackValidationError, match="no base_url"):
                _server_base_url(_Rows(None), None, pack, bare, "t1")
            assert _server_base_url(_Rows({"base_url": mock}), None, pack, bare, "t1") is None
        with pytest.raises(PackValidationError, match="declares base_url"):
            _server_base_url(None, None, pack, {"server_key": "jira", "base_url": mock}, "t1")

    def test_pack_allows_only_the_three_spec_tools(self, store):
        """A tool aegis adds later (e.g. getSubstituteEmployees) is catalogued by a refresh
        but not callable until an admin allows it (fail-closed tenant layer, AD-6)."""
        from services.runtime.workforce_seed import seed_worker_pack

        seed_worker_pack(store, "hr-leave-request", tenant_id="t_aegis4")
        with store._conn() as conn:
            rows = store._fetchall(conn, f"SELECT server_key, allow_tools FROM {TABLE_SERVERS} "
                                   "WHERE tenant_id = ? AND server_key LIKE 'lc-leave%%'",
                                   ("t_aegis4",))
        allow = {r["server_key"]: sorted(json.loads(r["allow_tools"])
                                         if isinstance(r["allow_tools"], str)
                                         else r["allow_tools"]) for r in rows}
        assert allow == {"lc-leave": ["getLeaveRequests", "getLeaveTypes"],
                         "lc-leave-request": ["createLeaveRequest", "getEmployeeWarehouses",
                                              "getSubstituteEmployees"]}

    def test_pack_seeds_the_five_tools_with_their_labels(self, store):
        from services.runtime.workforce_seed import seed_worker_pack

        seed_worker_pack(store, "hr-leave-request", tenant_id="t_aegis3")
        with store._conn() as conn:
            rows = store._fetchall(
                conn, f"SELECT tool_name, effects, delegation_level FROM {TABLE_SERVER_TOOLS} "
                "WHERE tenant_id = ? AND server_key LIKE 'lc-leave%%'", ("t_aegis3",))
        assert {r["tool_name"]: (r["effects"], r["delegation_level"]) for r in rows} == {
            "getLeaveTypes": ("read", "L0"), "getLeaveRequests": ("read", "L0"),
            "getEmployeeWarehouses": ("read", "L0"), "getSubstituteEmployees": ("read", "L0"),
            "createLeaveRequest": ("write", "L2")}  # ADR-0096


class TestCreateLeaveRequestOutputSchema:
    """The SEEDED createLeaveRequest output_schema, through the hub's own gate (R-5/R-6):
    Inside's ``result:false`` is an error that carries Inside's ``mess``."""

    @staticmethod
    def _schema(tool: str) -> dict:
        from services.runtime.workforce_seed.loader import pack_path

        pack = json.loads(pack_path("hr-leave-request").read_text(encoding="utf-8"))
        return next(t for s in pack["mcp_servers"] for t in s["tools"]
                    if t["name"] == tool)["output_schema"]

    def test_rejected_request_is_an_error_carrying_insides_message(self):
        from services.runtime.tools.mcp_client_hub import McpCallError, _validate

        with pytest.raises(McpCallError) as err:
            _validate({"items": [{"result": False, "mess": "Trùng ngày nghỉ đã duyệt"}]},
                      self._schema("createLeaveRequest"), what="Kết quả trả về")
        assert err.value.reason == "schema"
        assert "Trùng ngày nghỉ đã duyệt" in str(err.value)

    def test_accepted_request_and_null_message_pass(self):
        from services.runtime.tools.mcp_client_hub import _validate

        schema = self._schema("createLeaveRequest")
        _validate({"items": [{"result": True, "mess": "Thành công"}]}, schema, what="x")
        _validate({"items": [{"result": True, "mess": None}]}, schema, what="x")

    def test_reads_accept_insides_nullable_fields(self):
        """Inside's spec marks every field nullable (openapi v6.0.1)."""
        from services.runtime.tools.mcp_client_hub import _validate

        _validate({"employeeCode": None, "leaves": None}, self._schema("getLeaveTypes"), what="x")
        _validate({"employeeCode": "NV-TEST-0001", "leaves": [{"leaveTypeName": None,
                   "startDate": None, "leaveDays": 1.5}]},
                  self._schema("getLeaveRequests"), what="x")


def test_error_text_pointer_is_data_and_bounded():
    from services.runtime.tools.mcp_wire import error_text as _error_text

    payload = {"items": [{"mess": "  " + "x" * 400 + "  "}]}
    assert _error_text(payload, "/items/0/mess") == " — " + "x" * 300
    assert _error_text(payload, "/items/5/mess") == ""
    assert _error_text(payload, None) == ""
    assert _error_text({"items": [{"mess": 3}]}, "/items/0/mess") == ""
    # RFC 6901: "~1" is "/" and "~0" is "~" inside a key.
    assert _error_text({"a/b": {"c~d": "lý do"}}, "/a~1b/c~0d") == " — lý do"


@pytest.mark.asyncio
async def test_refresh_with_only_aegis_servers_needs_no_gateway(pg_conn, monkeypatch):
    """An environment with aegis servers and no agentgateway still refreshes them."""
    from services.runtime.tools.mcp_catalog_sync import refresh_catalog

    monkeypatch.delenv("AGENTOS_MCP_GATEWAY_URL", raising=False)
    with pg_conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {TABLE_SERVERS} (id, tenant_id, server_key, display_name, base_url, "
            "transport, token_strategy, delegation_level, enabled, updated_by) "
            "VALUES ('mcps_only', 't_only', 'lc', 'LC', 'https://aegis.test/mcp/lc', "
            "'aegis', 'user', 'L3', TRUE, 'test')")
    pg_conn.commit()
    with patch("services.runtime.tools.mcp_wire.list_tools", new_callable=AsyncMock) as lt:
        lt.return_value = [{"name": "getLeaveTypes", "inputSchema": {"type": "object"}}]
        report = await refresh_catalog(pg_conn, tenant_id="t_only", token="tk", actor="test")
    assert lt.await_args.args[0] == "https://aegis.test/mcp/lc"
    assert report.upserted == ["mcp:lc.getLeaveTypes"]


@pytest.mark.asyncio
async def test_refresh_with_no_gateway_and_no_aegis_server_is_a_policy_error(pg_conn,
                                                                           monkeypatch):
    from services.runtime.tools.mcp_catalog_sync import refresh_catalog
    from services.runtime.tools.mcp_client_hub import McpCallError

    monkeypatch.delenv("AGENTOS_MCP_GATEWAY_URL", raising=False)
    with pytest.raises(McpCallError) as err:
        await refresh_catalog(pg_conn, tenant_id="t_none", token="tk", actor="test")
    assert err.value.reason == "policy"


def _server(cur, tenant: str, key: str, *, aegis: bool) -> None:
    cur.execute(
        f"INSERT INTO {TABLE_SERVERS} (id, tenant_id, server_key, display_name, base_url, "
        "transport, token_strategy, delegation_level, enabled, updated_by) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'user', 'L3', TRUE, 'test')",
        (f"mcps_{tenant}_{key}", tenant, key, key, f"https://aegis.test/mcp/{key}",
         "aegis" if aegis else None))


def _tool(cur, tenant: str, key: str, name: str, *, source: str = "gateway",
          effects: str = "write", level: str = "L3", out: dict | None = None) -> None:
    cur.execute(
        f"INSERT INTO {TABLE_SERVER_TOOLS} (id, tenant_id, server_key, tool_name, "
        "input_schema, output_schema, effects, delegation_level, idempotency, enabled, "
        "source, label_source, updated_by) VALUES (%s, %s, %s, %s, '{\"type\":\"object\"}', "
        "%s::jsonb, %s, %s, %s, TRUE, %s, %s, 'test')",
        (f"mcpt_{tenant}_{key}_{name}", tenant, key, name, json.dumps(out or {}), effects,
         level, "run_step" if effects == "write" else "none", source,
         "seed" if source == "seed" else "default"))


def _enabled(conn, tenant: str) -> dict[str, bool]:
    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key, tool_name, enabled FROM {TABLE_SERVER_TOOLS} "
                    "WHERE tenant_id = %s", (tenant,))
        return {f"{r['server_key']}.{r['tool_name']}": r["enabled"] for r in cur.fetchall()}


def test_aegis_sweep_disables_only_its_own_server(pg_conn):
    """A refresh of aegis server A drops A's vanished tool and nothing of B or the gateway."""
    from services.runtime.tools.mcp_catalog_sync import apply_refresh

    with pg_conn.cursor() as cur:
        _server(cur, "t_sw", "a", aegis=True)
        _server(cur, "t_sw", "b", aegis=True)
        _server(cur, "t_sw", "gw", aegis=False)
        for key, name in (("a", "gone"), ("b", "other"), ("gw", "op")):
            _tool(cur, "t_sw", key, name)
    pg_conn.commit()
    report = apply_refresh(pg_conn, tenant_id="t_sw", endpoint="https://aegis.test/mcp/a",
                           actor="test", server_key="a",
                           tools=[{"name": "kept", "inputSchema": {"type": "object"}}])
    assert report.disabled == ["mcp:a.gone"]
    assert _enabled(pg_conn, "t_sw") == {"a.gone": False, "a.kept": True, "b.other": True,
                                         "gw.op": True}


def test_gateway_sweep_never_disables_an_aegis_servers_tools(pg_conn):
    from services.runtime.tools.mcp_catalog_sync import apply_refresh

    with pg_conn.cursor() as cur:
        _server(cur, "t_gs", "a", aegis=True)
        _server(cur, "t_gs", "gw", aegis=False)
        _tool(cur, "t_gs", "a", "listed")
        _tool(cur, "t_gs", "gw", "gone")
    pg_conn.commit()
    report = apply_refresh(pg_conn, tenant_id="t_gs", endpoint="http://gw.test/mcp",
                           actor="test",
                           tools=[{"name": "gw_new", "inputSchema": {"type": "object"}}])
    assert report.disabled == ["mcp:gw.gone"]
    assert _enabled(pg_conn, "t_gs")["a.listed"] is True


def test_unannotated_refresh_keeps_the_seeded_label_and_output_schema(pg_conn):
    """aegis publishes no annotation and no outputSchema: a seeded read/L0 stays read/L0
    with its schema, while a tool nobody seeded is fail-closed write/L3 (R-4)."""
    from services.runtime.tools.mcp_catalog_sync import apply_refresh

    seeded_out = {"type": "object", "properties": {"leaves": {"type": ["array", "null"]}}}
    with pg_conn.cursor() as cur:
        _server(cur, "t_sd", "lc", aegis=True)
        _tool(cur, "t_sd", "lc", "getLeaveTypes", source="seed", effects="read", level="L0",
              out=seeded_out)
    pg_conn.commit()
    apply_refresh(pg_conn, tenant_id="t_sd", endpoint="https://aegis.test/mcp/lc",
                  actor="test", server_key="lc",
                  tools=[{"name": n, "inputSchema": {"type": "object"}}
                         for n in ("getLeaveTypes", "getEmployeeWarehouses")])
    with pg_conn.cursor() as cur:
        cur.execute(f"SELECT tool_name, effects, delegation_level, idempotency, source, "
                    f"label_source, output_schema FROM {TABLE_SERVER_TOOLS} "
                    "WHERE tenant_id = 't_sd' ORDER BY tool_name")
        rows = {r["tool_name"]: r for r in cur.fetchall()}
    seeded, fresh = rows["getLeaveTypes"], rows["getEmployeeWarehouses"]
    assert (seeded["effects"], seeded["delegation_level"], seeded["idempotency"],
            seeded["source"], seeded["label_source"]) == ("read", "L0", "none", "seed", "seed")
    assert seeded["output_schema"] == seeded_out
    assert (fresh["effects"], fresh["delegation_level"], fresh["label_source"]) == (
        "write", "L3", "default")


def _seeded_create_leave_view(**overrides):
    from services.runtime.ai.mcp_tool_choice import McpToolView
    from services.runtime.tools.mcp_catalog_levels import is_destructive
    from services.runtime.workforce_seed.loader import pack_path

    pack = json.loads(pack_path("hr-leave-request").read_text(encoding="utf-8"))
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "lc-leave-request")
    tool = {**next(t for t in server["tools"] if t["name"] == "createLeaveRequest"),
            **overrides}
    view = McpToolView("mcp:lc-leave-request.createLeaveRequest", "lc-leave-request",
                       tool["name"], tool["description"], tool["effects"],
                       tool["delegation_level"], tool["input_schema"],
                       destructive=is_destructive(tool.get("annotations")))
    return view, tuple(tool["input_schema"]["required"])


def test_seeded_create_leave_request_runs_on_the_requesters_confirmation_alone():
    """ADR-0096 (spec leave-request-aegis OQ-1=B): the SEEDED createLeaveRequest is an
    L2 non-destructive write, so the chat plan has no approval step — the requester's
    plan_hash confirmation is the HITL — and the definition builds under the gate."""
    from services.runtime.ai import mcp_chat_plan
    from services.runtime.ai.mcp_tool_choice import views_tool_lookup
    from services.runtime.ai.spec_workflow import build_workflow_definition

    view, required = _seeded_create_leave_view()
    assert (view.delegation_level, view.destructive, view.needs_approval) == (
        "L2", False, False)
    graph, specs = mcp_chat_plan.tool_graph(view, required)
    assert [n["type"] for n in graph["nodes"]].count("approval") == 0
    steps = {s["id"]: s for s in build_workflow_definition(
        graph, specs, workflow_id="wf_lc", name="lc",
        tool_lookup=views_tool_lookup({view.name: view}))["steps"]}
    assert not steps[mcp_chat_plan.STEP_WRITE].get("depends_on")


def test_a_destructive_create_leave_request_still_needs_an_approval():
    """The same tool WITHOUT destructiveHint=false is L3 again: approval in front, and no
    definition without it (the label, not the tool name, decides)."""
    from services.runtime.ai import mcp_chat_plan
    from services.runtime.ai.mcp_tool_choice import views_tool_lookup
    from services.runtime.ai.spec_workflow import build_workflow_definition

    view, required = _seeded_create_leave_view(annotations=None)
    assert view.needs_approval is True
    graph, specs = mcp_chat_plan.tool_graph(view, required)
    lookup = views_tool_lookup({view.name: view})
    steps = {s["id"]: s for s in build_workflow_definition(
        graph, specs, workflow_id="wf_lc", name="lc", tool_lookup=lookup)["steps"]}
    assert steps[mcp_chat_plan.STEP_WRITE]["depends_on"] == [mcp_chat_plan.STEP_APPROVAL]
    no_gate = {"nodes": [n for n in graph["nodes"] if n["type"] != "approval"], "edges": []}
    with pytest.raises(ValueError, match="ERR_MCP_APPROVAL_REQUIRED"):
        build_workflow_definition(no_gate, specs, workflow_id="wf_lc2", name="lc",
                                  tool_lookup=lookup)


def test_unannotated_refresh_keeps_the_seeded_hints(pg_conn):
    """aegis publishes no annotation: a seeded write's destructiveHint=false survives a
    refresh (otherwise its L2 silently becomes L3 again); an upstream that DOES publish
    hints still wins."""
    from services.runtime.tools.mcp_catalog_sync import apply_refresh

    hints = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
             "openWorldHint": True}
    with pg_conn.cursor() as cur:
        _server(cur, "t_hn", "lc", aegis=True)
        for name in ("createLeaveRequest", "other"):
            _tool(cur, "t_hn", "lc", name, source="seed", level="L2")
            cur.execute(f"UPDATE {TABLE_SERVER_TOOLS} SET annotations = %s::jsonb "
                        "WHERE tenant_id = 't_hn' AND tool_name = %s",
                        (json.dumps(hints), name))
    pg_conn.commit()
    loud = {"readOnlyHint": False, "destructiveHint": True}
    apply_refresh(pg_conn, tenant_id="t_hn", endpoint="https://aegis.test/mcp/lc",
                  actor="test", server_key="lc",
                  tools=[{"name": "createLeaveRequest", "inputSchema": {"type": "object"}},
                         {"name": "other", "inputSchema": {"type": "object"},
                          "annotations": loud}])
    with pg_conn.cursor() as cur:
        cur.execute(f"SELECT tool_name, annotations, delegation_level FROM "
                    f"{TABLE_SERVER_TOOLS} WHERE tenant_id = 't_hn'")
        rows = {r["tool_name"]: r for r in cur.fetchall()}
    assert rows["createLeaveRequest"]["annotations"] == hints
    assert rows["createLeaveRequest"]["delegation_level"] == "L2"
    assert rows["other"]["annotations"]["destructiveHint"] is True


# ── lc-inside-hr (hr-12-bhxh-decrease-resigned R-14 / T-13) ─────────────────────────────
#: aegis ``lc-inside-hr`` tools/list as probed on CI 2026-10-31 (the ONE tool, verbatim).
LC_INSIDE_HR_TOOLS_LIST = [{
    "name": "getResignedEmployees",
    "description": (
        "Liệt kê nhân viên Long Châu có ngày làm việc cuối cùng trong khoảng fromDate..toDate. "
        "Mỗi dòng: mã nhân viên, tên, ngày làm việc cuối (dd/MM/yyyy), ngày sinh, giới tính, "
        "số CCCD, mã và mức BHXH, mã và tên chức danh, mã, tên và địa chỉ cửa hàng, vùng, "
        "lương vị trí. Trả totalEmployee và data. Hai ngày là bắt buộc (thiếu thì dịch vụ trả "
        "400); dùng khoảng ngắn (một vài tháng). Dữ liệu cá nhân nhạy cảm: chỉ đưa vào câu trả "
        "lời đúng trường người dùng hỏi, không liệt kê CCCD hay lương khi không được yêu cầu."),
    "inputSchema": {"type": "object", "required": ["fromDate", "toDate"], "properties": {
        "fromDate": {"type": "string",
                     "description": "Ngày đầu khoảng, YYYY-MM-DD, ví dụ 2026-09-01"},
        "toDate": {"type": "string",
                   "description": "Ngày cuối khoảng, YYYY-MM-DD, ví dụ 2026-10-31"}}},
}, {  # aegis 61ba24b (02/11/2026, spec hr-12b-bhxh-decrease-maternity R-1): tools.yaml verbatim
    "name": "getMaternityLeaveEmployees",
    "description": (
        "Liệt kê nhân viên Long Châu có ngày nghỉ thai sản (maternityLeaveDate, dd/MM/yyyy) "
        "trong khoảng fromDate..toDate. Mỗi dòng: mã nhân viên, tên, ngày nghỉ thai sản, ngày "
        "sinh, giới tính, số CCCD, mã và mức BHXH, mã và tên chức danh, mã, tên và địa chỉ cửa "
        "hàng, vùng, lương vị trí. Trả totalEmployee và data. Truyền cả hai ngày; dùng khoảng "
        "ngắn (một vài tháng). Dữ liệu cá nhân nhạy cảm: chỉ đưa vào câu trả lời đúng trường "
        "người dùng hỏi, không liệt kê CCCD hay lương khi không được yêu cầu."),
    "inputSchema": {"type": "object", "required": ["fromDate", "toDate"], "properties": {
        "fromDate": {"type": "string",
                     "description": "Ngày đầu khoảng, YYYY-MM-DD, ví dụ 2026-10-01"},
        "toDate": {"type": "string",
                   "description": "Ngày cuối khoảng, YYYY-MM-DD, ví dụ 2026-11-30"}}},
}]
LC_INSIDE_HR_TOOLS_LIST.append({"name": "getFirstContractEmployees",  # aegis 17f0dbd (hr-12c)
    "description": ("Liệt kê nhân viên Long Châu ký hợp đồng lao động lần đầu (contractSignDate, "
        "dd/MM/yyyy) trong khoảng fromDate..toDate. Mỗi dòng: mã nhân viên, tên, ngày ký hợp "
        "đồng, ngày sinh, giới tính, số CCCD, mã và mức BHXH, dualInsuranceFlag, mã và tên chức "
        "danh, mã và địa chỉ cửa hàng (không có tên cửa hàng), vùng, lương vị trí, địa chỉ và "
        "phường thường trú, số điện thoại. Trả totalEmployee và data. Truyền cả hai ngày; dùng "
        "khoảng ngắn (một vài tháng). Dữ liệu cá nhân nhạy cảm: chỉ đưa vào câu trả lời đúng "
        "trường người dùng hỏi, không liệt kê CCCD, số điện thoại hay lương khi không được yêu "
        "cầu."), "inputSchema": copy.deepcopy(LC_INSIDE_HR_TOOLS_LIST[1]["inputSchema"])})


def test_lc_inside_hr_mock_publishes_the_real_tools_list():
    """The wire is aegis's (no annotations, no outputSchema); the only addition is the mock
    contract's ``additionalProperties: false`` (a misspelt argument fails on the mock)."""
    from tools import mcp_mock

    assert not mcp_mock.wire_config("lc-inside-hr")["annotations"]
    assert "lc-inside-hr" not in mcp_mock.contract_server_keys()
    real = [{**t, "inputSchema": {**t["inputSchema"], "additionalProperties": False}}
            for t in LC_INSIDE_HR_TOOLS_LIST]
    wire = {t["name"]: t for t in mcp_mock.wire_tools("lc-inside-hr")}
    assert [wire[t["name"]] for t in real] == real  # + 12d / 12e / 12f tools, pinned in their tests
    assert set(wire) - {t["name"] for t in real} == {"getMaternityEndEmployees", "getSalaryChangeEmployees", "getCoreEmployeesByShopChange"}


#: The 18 fields of one row of the aegis answer (CI probe 2026-10-31) — the R-1 contract of
#: inside.list_resigned_employees, which this tool replaces, so no later step changes.
LC_INSIDE_HR_ROW_FIELDS = {
    "employeeCode", "employeeName", "lastDay", "socialInsuranceCode", "dateOfBirth", "gender",
    "idCardNumber", "jobCode", "jobName", "shopOrganCode", "shopOrganName", "shopOrganAddress",
    "wardCode", "boFoFlag", "regionCode", "regionName", "positionSalary", "socialInsuranceRate"}


def test_lc_inside_hr_answers_the_resigned_contract_field_for_field():
    """R-14: ``{totalEmployee, data[]}`` with the 18 fields + the optional R-25 flag, every answer
    valid against the platform contract; the golden periods are keyed by ``fromDate``."""
    import jsonschema

    from tools import mcp_mock

    tool = next(t for t in mcp_mock.load_fixture("lc-inside-hr")["tools"]
                if t["name"] == "getResignedEmployees")
    assert (tool["effects"], tool["delegation_level"], tool["idempotency"]) == (
        "read", "L0", "none")
    schema = tool["output_schema"]
    assert set(schema["required"]) == {"totalEmployee", "data"}
    assert set(schema["properties"]["data"]["items"]["required"]) == LC_INSIDE_HR_ROW_FIELDS
    assert tool["fixture_by_argument"] == "fromDate"
    assert set(tool["fixture_overrides"]) == {"2026-08-31", "2026-09-30", "2026-12-31"}
    for day in ("2026-10-01", *tool["fixture_overrides"]):
        answer = mcp_mock.resolve_output("lc-inside-hr", "getResignedEmployees",
                                         {"fromDate": day, "toDate": "2026-12-31"})
        jsonschema.validate(answer, schema)
        assert answer["totalEmployee"] == len(answer["data"]) > 0, day
        assert all(set(r) == LC_INSIDE_HR_ROW_FIELDS | {"dualInsuranceFlag"} for r in answer["data"]), day
    assert mcp_mock.resolve_output("lc-inside-hr", "getResignedEmployees", {
        "fromDate": "2026-08-31", "toDate": "2026-09-29"})["totalEmployee"] == 10


LC_INSIDE_HR_MATERNITY_FIELDS = LC_INSIDE_HR_ROW_FIELDS - {"lastDay"} | {"maternityLeaveDate"}
LC_INSIDE_HR_FIRST_CONTRACT_FIELDS = LC_INSIDE_HR_ROW_FIELDS - {"lastDay", "shopOrganName"} | {
    "contractSignDate", "dualInsuranceFlag", "permanentAddress", "permanentWard", "phoneNumber1"}

@pytest.mark.parametrize(("name", "fields"), [
    ("getMaternityLeaveEmployees", LC_INSIDE_HR_MATERNITY_FIELDS),  # hr-12b R-1 (aegis 61ba24b)
    ("getFirstContractEmployees", LC_INSIDE_HR_FIRST_CONTRACT_FIELDS)])  # hr-12c R-1 (17f0dbd)
def test_lc_inside_hr_answers_the_dated_contracts_field_for_field(name, fields):
    """Every canned answer valid against the contract, keyed by ``fromDate``; no toDate ⇒ 400."""
    import jsonschema

    from tools import mcp_mock

    tool = next(t for t in mcp_mock.load_fixture("lc-inside-hr")["tools"] if t["name"] == name)
    assert (tool["effects"], tool["delegation_level"], tool["idempotency"]) == (
        "read", "L0", "none")
    assert set(tool["output_schema"]["properties"]["data"]["items"]["required"]) == fields
    assert (tool["fixture_by_argument"], set(tool["fixture_overrides"])) == (
        "fromDate", {"2026-10-01", "2026-11-01", "2026-12-01"})
    for day in ("2026-09-15", *tool["fixture_overrides"]):
        answer = mcp_mock.resolve_output("lc-inside-hr", name,
                                         {"fromDate": day, "toDate": "2026-12-31"})
        jsonschema.validate(answer, tool["output_schema"])
        assert answer["totalEmployee"] == len(answer["data"]) > 0, day
        assert all(set(r) == fields for r in answer["data"]), day
    with pytest.raises(jsonschema.ValidationError):
        mcp_mock.validate_arguments("lc-inside-hr", name, {"fromDate": "2026-10-01"})

@pytest.mark.parametrize("arguments", [
    {"from_date": "2026-08-31", "to_date": "2026-09-29"},  # the old inside names
    {"fromDate": "2026-08-31"},                            # aegis answers 400 without toDate
])
def test_lc_inside_hr_mock_refuses_the_arguments_aegis_refuses(arguments):
    import jsonschema

    from tools import mcp_mock

    mcp_mock.validate_arguments("lc-inside-hr", "getResignedEmployees",
                                {"fromDate": "2026-08-31", "toDate": "2026-09-29"})
    with pytest.raises(jsonschema.ValidationError):
        mcp_mock.validate_arguments("lc-inside-hr", "getResignedEmployees", arguments)


# ── ict-order-read (ams-inc-08-1-aegis draft 3, R-2 / T-1) ──────────────────────────────
def test_ict_order_read_mock_publishes_the_aegis_wire():
    """Like lc-inside-hr: no annotations / outputSchema on the wire (Higress), outside the
    agentos-mcps contract, served at /mcp/<server>; the one tool takes exactly orderCode,
    required, and a misspelt argument fails on the mock."""
    import jsonschema

    from tools import mcp_mock

    server, tool, arg = "ict-order-read", "getOrderByOrderCode", "orderCode"
    wire = mcp_mock.wire_config(server)
    assert (wire["annotations"], wire["output_schema"], wire["mcp_path"]) == (
        False, False, f"/mcp/{server}")
    assert server not in mcp_mock.contract_server_keys()
    served = {t["name"]: t for t in mcp_mock.wire_tools(server)}
    assert set(served) == {tool, "getOrderCheckSnapshot", "getEInvoiceByOrderCode"}  # SR-02.1
    schema = served[tool]["inputSchema"]
    assert (set(schema["properties"]), schema["required"]) == ({arg}, [arg])
    assert "annotations" not in served[tool] and "outputSchema" not in served[tool]
    mcp_mock.validate_arguments(server, tool, {arg: "ICT-MOCK-0801"})
    for bad in ({}, {arg.lower(): "ICT-MOCK-0801"}):
        with pytest.raises(jsonschema.ValidationError):
            mcp_mock.validate_arguments(server, tool, bad)
