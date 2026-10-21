"""The template server passes the AgentOS MCP conformance checker in --strict mode,
both as a mock and against a (faked) upstream. This is the shared contract test every
server in agentos-mcps runs in CI (copy it unchanged with the folder)."""
from __future__ import annotations

import json

import httpx2
import mcp_conformance as checker
import server as example

SAMPLES = {"get_employee": {"employee_id": "E0001"},
           "update_onboarding_status": {"employee_id": "E0001", "status": "done"}}


def _fake_hr(request: httpx2.Request) -> httpx2.Response:
    assert request.headers["authorization"] == "Bearer conformance-token"
    if request.method == "GET":
        return httpx2.Response(200, json={"id": "E0001", "name": "Nhân viên Mẫu",
                                          "dept": "Tài chính", "joined": "2026-10-01"})
    body = json.loads(request.content)
    return httpx2.Response(200, json={"id": "E0001", "status": body["status"]})


def _run(url: str) -> checker.Report:
    return checker.run(f"{url}/mcp", server_key="example-hr", token="conformance-token",
                       strict=True, probe_writes=True, samples=SAMPLES,
                       descriptor_schema=checker.find_descriptor_schema(None))


def _assert_clean(report: checker.Report) -> None:
    failed = [f"{c.id} {c.tool}: {c.message}" for c in report.checks if c.level != checker.PASS]
    assert not failed, failed


def test_mock_mode_is_conformant(serve):
    _assert_clean(_run(serve(example.create_app(mock=True))))


def test_real_mode_is_conformant(serve):
    app = example.create_app(mock=False, upstream_url="http://hr.test",
                             transport=httpx2.MockTransport(_fake_hr))
    _assert_clean(_run(serve(app)))
