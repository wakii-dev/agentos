"""Handler + SDK behaviour against a faked upstream: identity passthrough, error-code
mapping, retry only for reads, result validation. Red if any of them regresses."""
from __future__ import annotations

import httpx2
import mcp_conformance as checker
import pytest
import server as example
from agentos_mcp_sdk.contract import ERROR_CODES


def _client(serve, handler) -> checker.Client:
    app = example.create_app(mock=False, upstream_url="http://hr.test",
                             transport=httpx2.MockTransport(handler))
    return checker.Client(f"{serve(app)}/mcp", "user-jwt", 10)


def _call(client, name, args):
    _, resp = client.rpc("tools/call", {"name": name, "arguments": args})
    return resp["result"]


def _code(result):
    assert result["isError"] is True
    return result["_meta"]["io.agentos/error"]["code"]


def test_error_codes_match_the_checker():
    assert set(ERROR_CODES) == set(checker.ERROR_CODES)


def test_user_token_is_forwarded_upstream(serve):
    seen = []

    def hr(req):
        seen.append(req.headers.get("authorization"))
        return httpx2.Response(200, json={"id": "E1", "name": "A", "dept": "B"})

    out = _call(_client(serve, hr), "get_employee", {"employee_id": "E1"})
    assert out["structuredContent"] == {"employee_id": "E1", "full_name": "A", "department": "B"}
    assert seen == ["Bearer user-jwt"]


@pytest.mark.parametrize(("status", "code"), [
    (401, "upstream_unauthorized"), (403, "upstream_forbidden"), (404, "not_found"),
    (409, "conflict"), (429, "upstream_rate_limited")])
def test_upstream_status_maps_to_contract_code(serve, status, code):
    result = _call(_client(serve, lambda r: httpx2.Response(status)), "get_employee",
                   {"employee_id": "E1"})
    assert _code(result) == code


def test_read_is_retried_on_503_but_write_is_not(serve):
    calls = {"GET": 0, "PATCH": 0}

    def hr(req):
        calls[req.method] += 1
        return httpx2.Response(503)

    client = _client(serve, hr)
    assert _code(_call(client, "get_employee", {"employee_id": "E1"})) == "upstream_unavailable"
    assert _code(_call(client, "update_onboarding_status",
                       {"employee_id": "E1", "status": "done"})) == "upstream_unavailable"
    assert calls == {"GET": 3, "PATCH": 1}


def test_invalid_arguments_never_reach_upstream(serve):
    hits = []
    client = _client(serve, lambda r: hits.append(r) or httpx2.Response(200, json={}))
    result = _call(client, "update_onboarding_status", {"employee_id": "E1", "status": "nope"})
    assert _code(result) == "invalid_arguments"
    assert hits == []


def test_upstream_answer_violating_output_schema_is_refused(serve):
    client = _client(serve, lambda r: httpx2.Response(200, json={"id": "E1", "name": 5,
                                                                 "dept": "B"}))
    assert _code(_call(client, "get_employee", {"employee_id": "E1"})) == "upstream_bad_response"


def test_unknown_tool_is_a_protocol_error(serve):
    client = _client(serve, lambda r: httpx2.Response(200, json={}))
    _, resp = client.rpc("tools/call", {"name": "nope", "arguments": {}})
    assert resp["error"]["code"] == -32602


def test_no_bearer_is_401(serve):
    client = _client(serve, lambda r: httpx2.Response(200, json={}))
    ans, _ = client.rpc("tools/list", {}, token=None)
    assert ans.status == 401
    assert ans.headers["www-authenticate"].lower().startswith("bearer")
