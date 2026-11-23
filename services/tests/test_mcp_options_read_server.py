"""``mcp_options.server_serving_read`` — which server serves READ tool X for a write
server's system (spec ams-approval-card-ticket-info T-2). Stub connection, no DB."""
from __future__ import annotations

import pytest

from services.runtime.tools.mcp_options import OptionsSourceError, server_serving_read


class _Cur:
    def __init__(self, conn):
        self.conn = conn
        self.row = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.conn.calls.append((sql, tuple(params)))
        if "credential_system FROM" in sql:  # system_of
            self.row = {"credential_system": self.conn.system} if self.conn.system else None
        else:  # the tool-server lookup
            self.row = self.conn.found

    def fetchone(self):
        return self.row


class _Conn:
    def __init__(self, *, system=None, found=None):
        self.system, self.found, self.calls = system, found, []

    def cursor(self, *a, **k):
        return _Cur(self)


def test_returns_the_found_server_key():
    conn = _Conn(system="jira", found={"server_key": "jira-read"})
    assert server_serving_read(conn, tenant_id="t1", write_server="jira-write",
                               tool="get_issue") == "jira-read"


def test_parameters_bind_tenant_tool_write_server_and_system():
    conn = _Conn(system="jira", found={"server_key": "jira-write"})
    server_serving_read(conn, tenant_id="t1", write_server="jira-write", tool="get_issue")
    sql, params = conn.calls[-1]
    assert params == ("t1", "get_issue", "jira-write", "jira", "jira-write")
    assert "%s" in sql and "t1" not in sql and "get_issue" not in sql  # parameterized
    assert "t.effects = 'read'" in sql and "s.enabled AND t.enabled" in sql


def test_system_defaults_to_the_write_server_itself():
    conn = _Conn(system=None, found={"server_key": "solo"})
    server_serving_read(conn, tenant_id="t1", write_server="solo", tool="x")
    assert conn.calls[-1][1] == ("t1", "x", "solo", "solo", "solo")


def test_no_server_raises_options_source_error():
    conn = _Conn(system="jira", found=None)
    with pytest.raises(OptionsSourceError, match="get_issue"):
        server_serving_read(conn, tenant_id="t1", write_server="jira-write", tool="get_issue")
