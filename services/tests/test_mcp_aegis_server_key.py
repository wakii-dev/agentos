"""A pack server served at ANOTHER aegis key (spec access-request-chat-self-service R-21).

``jira-requester-read`` (the ticket read with the asker's own PAT) is served by aegis at its
client-pat ``jira`` path, not at ``/mcp/jira-requester-read``. The pack declares
``aegis_server: jira``; the seed writes ``<base>/mcp/jira`` onto the row and the hub, the
catalog refresh and the readiness check read it back from the row
(``mcp_aegis_result.aegis_endpoint``) — no column, no migration. A server that declares
nothing, and every row written before, is dialled exactly as before.

Pure (no DB): the endpoint formula, the seed writer's URL and its load-time check.
"""
from __future__ import annotations

import pytest

from services.runtime.tools.mcp_aegis_result import aegis_endpoint, declared_aegis_server
from services.runtime.workforce_seed.loader import PackValidationError
from services.runtime.workforce_seed.writers import _aegis_base_url, _check_transport_zone

BASE = "https://aegis.example.test"
MOCK = "http://mcp-mock-jira-requester-read.agentos.svc.cluster.local:8000/mcp/jira-requester-read"
REQUESTER = {"server_key": "jira-requester-read", "transport": "aegis", "aegis_server": "jira"}


@pytest.fixture
def aegis_base(monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", BASE + "/")


def test_seed_writes_the_declared_aegis_key(aegis_base):
    assert _aegis_base_url(REQUESTER) == f"{BASE}/mcp/jira"
    assert _aegis_base_url({"server_key": "jira-write", "transport": "aegis"}) == \
        f"{BASE}/mcp/jira-write"


def test_hub_dials_the_key_the_seed_wrote_on_the_row(aegis_base):
    row = _aegis_base_url(REQUESTER)
    assert aegis_endpoint("jira-requester-read", row) == f"{BASE}/mcp/jira"


@pytest.mark.parametrize("row", [
    None, "", MOCK,  # a row still at the kind mock / operator row with no URL
    f"{BASE}/mcp/jira-write",  # a row written by the seed before R-21
    "https://other-aegis.example.test/mcp/jira",  # an old base: the deployment's wins
    f"{BASE}/mcp/jira/extra", f"{BASE}/mcp/",  # not a single aegis key
])
def test_rows_without_a_declared_key_dial_as_before(aegis_base, row):
    assert aegis_endpoint("jira-write", row) == f"{BASE}/mcp/jira-write"


def test_no_base_keeps_the_rows_own_url(monkeypatch):
    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
    assert aegis_endpoint("jira-requester-read", MOCK) == MOCK
    assert aegis_endpoint("jira-requester-read", None, "jira") == ""
    assert _aegis_base_url(REQUESTER) is None  # the seed keeps the pack's mock URL


@pytest.mark.parametrize("server", [
    {"server_key": "jira-requester-read", "aegis_server": "jira"},  # not an aegis server
    {"server_key": "jira-requester-read", "transport": "aegis", "aegis_server": "Jira"},
    {"server_key": "jira-requester-read", "transport": "aegis", "aegis_server": "jira/x"},
    {"server_key": "jira-requester-read", "transport": "aegis", "aegis_server": "jira\n"},
    {"server_key": "jira-requester-read", "transport": "aegis", "aegis_server": 3},
])
def test_a_bad_aegis_server_fails_the_pack_at_load(server):
    with pytest.raises(ValueError):
        declared_aegis_server(server)
    with pytest.raises(PackValidationError, match="aegis_server"):
        _check_transport_zone({"pack_id": "p"}, server)


def test_a_server_without_the_field_passes_the_load_check():
    assert declared_aegis_server({"server_key": "jira", "transport": "aegis"}) is None
    _check_transport_zone({"pack_id": "p"}, {"server_key": "jira", "transport": "aegis"})
    _check_transport_zone({"pack_id": "p"}, dict(REQUESTER))
