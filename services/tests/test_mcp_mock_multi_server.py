"""Several mock servers in ONE process (``--server a,b,c``) — spec mcp-aegis-jira-confluence AD-11.

On kind the five aegis Jira/Confluence mocks ran as five pods, so a write on ``jira-admin``
never reached the read-back on ``jira`` (R-21 ``reflects`` is per process). One pod now
co-hosts the family while each key keeps its Service, ``base_url`` and wire path.

Two halves:

* the PURE routing/parsing half (``tools.mcp_mock.multi``) and the manifest — run in the
  services venv;
* the HTTP half through ``server.build_all_app`` — needs the ``mcp`` SDK, which is absent
  from the services venv by design (``tools/mcp_mock/requirements.txt``), so those tests
  skip there and run wherever the SDK is installed (the mock image's closure). The image
  build gate (``--selftest``) checks the same tools/list parity on every own-wire-path key.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from tools import mcp_mock
from tools.mcp_mock import multi

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "infra" / "eks" / "mcp-mocks.yaml"
ATLASSIAN = ("jira", "jira-write", "jira-files", "jira-files-write", "jira-requester-read",
             "jira-admin",
             "confluence", "confluence-admin")
PAT = {"jira": "X-Jira-Token", "jira-write": "X-Jira-Token", "jira-files": "X-Jira-Token",
       "jira-files-write": "X-Jira-Token",
       "jira-requester-read": "X-Jira-Token", "jira-admin": "X-Jira-Token",
       "confluence": "X-Confluence-Token", "confluence-admin": "X-Confluence-Token"}


# ── --server parsing ─────────────────────────────────────────────────────────────────────

def test_one_key_keeps_single_server_mode_and_all_is_every_fixture():
    assert multi.parse_servers("jira") is None
    assert multi.parse_servers(" all ") == mcp_mock.server_keys()


def test_a_list_is_exactly_those_keys_in_order():
    assert multi.parse_servers(",".join(ATLASSIAN)) == ATLASSIAN
    assert multi.parse_servers("jira, jira-admin") == ("jira", "jira-admin")


@pytest.mark.parametrize("value, match", [
    ("jira,nope", "unknown server.*nope"),
    ("nope", "unknown server.*nope"),
    ("jira,,jira-admin", "empty server key"),
    ("jira,", "empty server key"),
    ("jira,jira", "duplicate server key"),
])
def test_a_bad_list_is_refused_loudly(value, match):
    with pytest.raises(mcp_mock.MockFixtureError, match=match):
        multi.parse_servers(value)


def test_two_keys_on_one_wire_path_cannot_be_co_hosted(monkeypatch):
    real = mcp_mock.wire_config
    monkeypatch.setattr(multi, "wire_config", lambda k: {**real(k), "mcp_path": "/mcp/x"})
    with pytest.raises(mcp_mock.MockFixtureError, match="share wire path"):
        multi.wire_paths(("jira", "jira-admin"))


# ── routing ──────────────────────────────────────────────────────────────────────────────

PATHS = multi.wire_paths(ATLASSIAN + ("inside",))


@pytest.mark.parametrize("path, host, expected", [
    ("/mcp/jira", None, ("jira", "/mcp/jira")),                  # own wire path, unchanged
    ("/mcp/jira-admin", "mcp-mock-jira", ("jira-admin", "/mcp/jira-admin")),
    ("/mcp/jira/", None, ("jira", "/mcp/jira/")),
    ("/mcp/jira-adminx", None, None),                            # a prefix is not a path
    ("/jira-admin/__stats", None, ("jira-admin", "/__stats")),   # shared-mock layout
    ("/inside/mcp", None, ("inside", "/mcp")),
    ("/inside", None, ("inside", "/")),
    ("/__stats", "mcp-mock-jira-admin.agentos.svc.cluster.local:8000",
     ("jira-admin", "/__stats")),                                # the dialled Service
    ("/__reset", "MCP-MOCK-CONFLUENCE:8000", ("confluence", "/__reset")),
    ("/healthz", "10.244.0.7:8000", None),                       # a probe on the pod IP
    ("/__stats", "mcp-mock.agentos.svc.cluster.local:8000", None),  # the shared Service
    ("/__stats", "mcp-mock-ssc:8000", None),                     # not served here
    ("/__stats", None, None),
])
def test_route_picks_the_key_and_the_path_its_own_pod_would_receive(path, host, expected):
    assert multi.route(path, host, ATLASSIAN + ("inside",), PATHS) == expected


def test_only_keys_with_their_own_wire_path_route_by_it():
    assert set(PATHS.values()) == set(ATLASSIAN)  # inside answers at the default /mcp
    assert all(path == f"/mcp/{key}" for path, key in PATHS.items())


# ── the kind manifest co-hosts the Atlassian family ──────────────────────────────────────

def _docs() -> list[dict]:
    return [d for d in yaml.safe_load_all(MANIFEST.read_text(encoding="utf-8")) if d]


def _server_arg(deploy: dict) -> str:
    args = deploy["spec"]["template"]["spec"]["containers"][0]["args"]
    return args[args.index("--server") + 1]


def test_every_co_hosted_key_keeps_its_service_and_it_selects_the_one_pod():
    """A list Deployment ⇒ ONE replica, and for every key a Service ``mcp-mock-<key>``
    (the Host the dispatcher reads — ``multi.SERVICE_HOST_PREFIX``) on port 8000 that
    selects exactly that Deployment's pods (no leftover per-key pod behind it). Two list
    Deployments: the Atlassian family, and lc-inside-hr co-hosting lc-hr-profile (spec
    hr-07a-econtract-import-prep AD-27), lc-hr-long-leave (spec hr-12f, GitLab #2401) and
    the FPT Shop twins (spec hr-12-fptshop-tenant R-5)."""
    docs = _docs()
    deploys = [d for d in docs if d["kind"] == "Deployment"]
    services = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Service"}
    lists = {d["metadata"]["name"]: d for d in deploys if "," in _server_arg(d)}
    assert sorted(lists) == ["mcp-mock-atlassian", "mcp-mock-lc-inside-hr"]
    assert multi.parse_servers(_server_arg(lists["mcp-mock-atlassian"])) == ATLASSIAN
    assert multi.parse_servers(_server_arg(lists["mcp-mock-lc-inside-hr"])) == (
        "lc-inside-hr", "lc-hr-profile", "lc-hr-long-leave", "ict-inside-hr",
        "ict-hr-maternity", "ict-hr-long-leave", "ict-hr-profile",
        "lc-employee-file-write")  # #3297
    for name, deploy in lists.items():
        assert deploy["spec"]["replicas"] == 1  # the ledger is per process
        for key in multi.parse_servers(_server_arg(deploy)):
            service = services[f"{multi.SERVICE_HOST_PREFIX}{key}"]
            assert service["spec"]["ports"] == [
                {"name": "http", "port": 8000, "targetPort": 8000}]
            selector = service["spec"]["selector"]
            matched = [d["metadata"]["name"] for d in deploys
                       if all(d["spec"]["template"]["metadata"]["labels"].get(k) == v
                              for k, v in selector.items())]
            assert matched == [name], f"{key}: Service selects {matched}"
        labels = deploy["spec"]["template"]["metadata"]["labels"]
        assert labels["mcp-transport"] == "aegis"  # the api's kind egress rule selects it
        assert all(labels.get(k) == v
                   for k, v in deploy["spec"]["selector"]["matchLabels"].items())


# ── HTTP through server.build_all_app (needs the mcp SDK) ────────────────────────────────

_ACCEPT = "application/json, text/event-stream"


@pytest.fixture
def server():
    return pytest.importorskip(
        "tools.mcp_mock.server",
        reason="the mcp SDK is not in the services venv (tools/mcp_mock/requirements.txt)")


def _rpc(client, key: str, method: str, params: dict | None = None, run: str | None = None):
    headers = {"accept": _ACCEPT, "authorization": "Bearer t", PAT[key]: "pat"}
    if run:
        headers["x-agentos-run"] = run
    body = {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params else {})}
    return client.post(f"/mcp/{key}", json=body, headers=headers)


def _call(client, key: str, tool: str, arguments: dict, run: str):
    reply = _rpc(client, key, "tools/call", {"name": tool, "arguments": arguments}, run)
    assert reply.status_code == 200
    result = reply.json()["result"]
    assert not result.get("isError"), result
    return json.loads(result["content"][0]["text"])


@pytest.mark.parametrize("key", ATLASSIAN)
def test_a_co_hosted_key_answers_its_wire_path_like_its_own_pod(server, key):
    from starlette.testclient import TestClient

    with TestClient(server.build_all_app(ATLASSIAN)) as shared, \
            TestClient(server.require_bearer_on_mcp(server.build_app(key), key)) as own:
        assert _rpc(shared, key, "tools/list").content == _rpc(own, key, "tools/list").content
        no_pat = shared.post(f"/mcp/{key}", json={"jsonrpc": "2.0", "id": 1,
                                                  "method": "tools/list"},
                             headers={"accept": _ACCEPT, "authorization": "Bearer t"})
        assert no_pat.status_code == 403  # the aegis PAT check still applies


def test_a_write_on_one_key_is_seen_by_the_read_back_on_another(server):
    """R-21 on kind: the grant on ``jira-admin`` / ``confluence-admin`` is reflected by the
    read on ``jira`` / ``confluence`` of the SAME run — through the wire, one process."""
    from starlette.testclient import TestClient

    with TestClient(server.build_all_app(ATLASSIAN)) as client:
        def groups():
            return _call(client, "jira", "jira_get_user_access", {"username": "90002"},
                         "run-x")["groups"]

        assert "dx-members" not in groups()
        _call(client, "jira-admin", "jira_add_user_to_group",
              {"group": "dx-members", "username": "90002"}, "run-x")
        assert groups()[-1] == "dx-members"
        _call(client, "jira-admin", "jira_add_user_to_project_role",
              {"project_key": "DX", "role_id": "10002", "username": "90002"}, "run-x")
        actors = _call(client, "jira", "jira_get_project_role",
                       {"project_key": "DX", "role_id": "10002"}, "run-x")["actors"]
        assert "90002" in [a.get("name") for a in actors]
        _call(client, "confluence-admin", "confluence_add_user_to_group",
              {"group": "dx-space-users", "username": "90002"}, "run-x")
        assert _call(client, "confluence", "confluence_get_user_groups",
                     {"username": "90002"}, "run-x")[-1] == "dx-space-users"  # a bare array
        # another run sees none of it
        assert "dx-members" not in _call(client, "jira", "jira_get_user_access",
                                         {"username": "90002"}, "run-y")["groups"]
        server.state_of("jira-admin").reset()
        server.state_of("confluence-admin").reset()


def test_each_service_host_controls_its_own_key_with_the_single_pod_shape(server):
    """``mockControl`` / golden bases dial ``http://mcp-mock-<key>…:8000/__stats`` (root):
    on the co-hosting pod that is the key's own stats, ``/__fixture`` and ``/__reset`` act
    on that key only, and the root without a Service Host still covers every key."""
    from starlette.testclient import TestClient

    def host(key: str) -> dict[str, str]:
        return {"host": f"mcp-mock-{key}.agentos.svc.cluster.local:8000"}

    with TestClient(server.build_all_app(ATLASSIAN)) as client:
        for key in ATLASSIAN:
            assert client.post("/__reset", headers=host(key)).json() == {"ok": True}
        _call(client, "jira-admin", "jira_add_user_to_group",
              {"group": "dx-members", "username": "90002"}, "run-s")
        stats = client.get("/__stats", headers=host("jira-admin")).json()
        assert stats["server"] == "jira-admin"
        assert stats["calls_by_run"]["run-s"] == {"jira-admin.jira_add_user_to_group": 1}
        assert client.get("/__stats", headers=host("jira")).json()["calls_by_run"] == {}
        mode = {"jira-admin.jira_add_user_to_group": "not_reflected"}
        assert client.post("/__fixture", json=mode, headers=host("jira-admin")).status_code == 200
        assert client.get("/__stats", headers=host("jira-admin")).json()["modes"] == mode
        assert client.get("/__stats", headers=host("jira")).json()["modes"] == {}
        assert client.post("/__reset", headers=host("jira-admin")).json() == {"ok": True}
        assert client.get("/__stats", headers=host("jira-admin")).json()["calls"] == {}
        assert set(client.get("/__stats").json()) == set(ATLASSIAN)
        assert client.get("/healthz", headers=host("jira")).json() == {"status": "ok",
                                                                       "server": "jira"}
