"""Factory T-4 — the workflow golden RUNNER, against a fake ingress + fake mocks.

The real run goes through ``https://agentos.test:8443`` at the stage gate (rules §7.1);
here the transport is an ``httpx.MockTransport`` (no server, no cluster), so what is
pinned is the runner's own contract: per-case mock reset + fixture, run trigger, poll,
the "writes before approval" snapshot, approvals decided by the APPROVER (never the
requester), resume, budget guard, fail-loud errors, and the v2-target refusal.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from services.runtime.ai.eval import workflow_golden_run as run
from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.tests.test_workflow_golden_fakes import FakeMocks, FakePlatform

FIXTURES = Path(__file__).parent / "fixtures" / "workflow_golden"
GOLDEN = FIXTURES / "wf_leave_request.jsonl"
BASE = "https://agentos.test:8443/api"


def _main(tmp_path: Path, platform: FakePlatform, mocks: FakeMocks, *extra: str) -> int:
    http = platform.client()  # no loop needed to construct; main's own loop drives it
    try:
        return run.main(["--golden", str(GOLDEN), "--out", str(tmp_path), "--poll-s", "0",
                         *extra], mocks=mocks, http=http)
    finally:
        asyncio.run(http.aclose())


def _records(tmp_path: Path) -> dict[str, dict]:
    lines = (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()
    return {r["id"]: r for r in map(json.loads, lines)}


def test_runs_every_case_and_records_the_approval_snapshot(tmp_path):
    mocks = FakeMocks()
    platform = FakePlatform(mocks)
    assert _main(tmp_path, platform, mocks) == 0
    records = _records(tmp_path)
    assert len(records) == len(load_golden(GOLDEN).cases) == 8

    happy = records["leave_annual_1d"]
    assert happy["error"] is None
    assert happy["status_trace"] == ["awaiting_approval", "succeeded"]
    assert happy["decided"] == [{"step_id": "manager_approval", "decision": "approved"}]
    # The snapshot taken while parked holds NO write; the final one holds exactly one.
    assert happy["mock"]["before_approval"]["ssc"]["writes"] == []
    assert len(happy["mock"]["final"]["ssc"]["writes"]) == 1
    assert happy["run"]["outputs"]["create_ticket"]["ticket_id"] == "SSC-0001"

    negative = records["leave_zero_balance_annual"]
    assert negative["status_trace"] == ["degraded"]
    assert negative["mock"]["before_approval"] is None  # never parked
    assert negative["mock"]["final"]["ssc"]["calls"] == {}


def test_requester_starts_and_approver_decides(tmp_path):
    mocks = FakeMocks()
    platform = FakePlatform(mocks)
    _main(tmp_path, platform, mocks, "--limit", "1")
    by_call = {(m, p.split("/")[1]): u for m, p, u in platform.requests}
    assert by_call[("POST", "runs")] == "finance.lead"
    assert by_call[("POST", "approvals")] == "finance.approver"
    started = next(r for r in platform.runs.values())
    assert started["workflow_id"] == "wf_leave_request"
    assert started["inputs"]["start_date"] != "${today+7}"  # resolved by code, not sent raw


def test_approval_sends_amended_inputs():
    client = AsyncMock()
    client.request.return_value = httpx.Response(200)
    runner = run.CaseRunner(load_golden(GOLDEN), client, FakeMocks(),
                            users={"approver": "finance.approver"}, case_timeout_s=1, poll_s=0)
    approvals = {"approvals": [
        {"step_id": "manager_approval", "status": "pending", "approval_id": "approval-1"},
    ]}
    amendments = {"reason": "updated reason"}
    step = {"step_id": "manager_approval", "as_user": "approver",
            "decision": "approved", "amendments": amendments}
    assert asyncio.run(runner._decide(approvals, step, {"decided": []})) == "approval-1"
    client.request.assert_awaited_once_with(
        "POST", "/approvals/approval-1/decide", "finance.approver",
        json_body={"status": "approved", "comment": None, "amendments": amendments},
    )


def test_each_case_resets_then_applies_its_fixture_and_the_run_ends_reset(tmp_path):
    mocks = FakeMocks()
    _main(tmp_path, FakePlatform(mocks), mocks)
    posts = [url for method, url in mocks.log if method == "POST"]
    assert posts[0].endswith("inside.agentos.svc.cluster.local:8000/__reset")
    assert any(u.endswith("/__fixture") and "inside" in u for u in posts)
    # The last two control calls restore the default fixtures for whoever runs next.
    assert all(u.endswith("/__reset") for u in posts[-2:])
    assert mocks.state["inside"]["modes"] == {}


def test_resume_skips_finished_cases_and_no_resume_reruns(tmp_path):
    mocks = FakeMocks()
    first = FakePlatform(mocks)
    _main(tmp_path, first, mocks)
    second = FakePlatform(mocks)
    assert _main(tmp_path, second, mocks) == 0
    assert second.requests == []  # everything already in results.jsonl
    third = FakePlatform(mocks)
    _main(tmp_path, third, mocks, "--no-resume", "--limit", "2")
    assert len([r for r in third.requests if r[:2] == ("POST", "/runs")]) == 2


def test_torn_last_line_is_rerun(tmp_path):
    mocks = FakeMocks()
    _main(tmp_path, FakePlatform(mocks), mocks, "--limit", "1")
    with (tmp_path / "results.jsonl").open("a", encoding="utf-8") as fh:
        fh.write('{"id": "leave_sick_3d", "kind"')  # a killed run's half-written line
    assert run.done_ids(tmp_path / "results.jsonl") == {"leave_annual_1d"}


def test_budget_guard_stops_starting_cases(tmp_path):
    clock = [0.0]

    async def sleep(seconds: float) -> None:
        clock[0] += 400.0

    golden = load_golden(GOLDEN)
    mocks = FakeMocks()
    platform = FakePlatform(mocks, running_polls=1)

    async def go():
        async with platform.client() as http:
            return await run.execute(
                golden, golden.cases, base_url=BASE, password="demo", mocks=mocks,
                users=golden.config["users"], results_path=tmp_path / "results.jsonl",
                case_timeout_s=10_000, poll_s=1, max_minutes=5, http=http, sleep=sleep,
                clock=lambda: clock[0])

    summary = asyncio.run(go())
    assert summary["completed"] == 1 and summary["stopped_on_budget"] is True


def test_5xx_is_counted_and_the_case_fails_loud(tmp_path):
    mocks = FakeMocks()
    _main(tmp_path, FakePlatform(mocks, fail_5xx_on_get=1), mocks, "--limit", "1")
    record = _records(tmp_path)["leave_annual_1d"]
    assert record["http_5xx"] == ["GET /runs/run_001 → 503"]
    assert record["error"].startswith("HTTPStatusError")


def test_mock_control_failure_is_a_case_error_not_a_crash(tmp_path):
    mocks = FakeMocks(fail_on="/__fixture")
    assert _main(tmp_path, FakePlatform(mocks), mocks) == 0
    records = _records(tmp_path)
    assert records["leave_zero_balance_annual"]["error"].startswith("MockControlError")
    assert records["leave_annual_1d"]["error"] is None  # no fixture to set → unaffected


def test_unscripted_approval_is_an_error(tmp_path):
    golden = load_golden(GOLDEN)
    case = json.loads(json.dumps(golden.cases[0]))
    case["approvals"] = []
    mocks = FakeMocks()
    platform = FakePlatform(mocks)

    async def go():
        async with platform.client() as http:
            runner = run.CaseRunner(golden, run.PlatformClient(http, BASE, "demo"), mocks,
                                    users=golden.config["users"], case_timeout_s=5, poll_s=0)
            return await runner.run_case(case)

    record = asyncio.run(go())
    assert "does not script" in record["error"]
    assert record["mock"]["before_approval"] is not None


def test_a_decision_the_engine_has_not_applied_yet_is_waited_for(tmp_path):
    """Found on kind (E2E-1): the decide call returns before the Temporal signal lands, so
    the next poll still reads ``awaiting_approval`` with the approval already answered."""
    mocks = FakeMocks()
    platform = FakePlatform(mocks, decide_lag_polls=3)
    assert _main(tmp_path, platform, mocks, "--limit", "1") == 0
    happy = _records(tmp_path)["leave_annual_1d"]
    assert happy["error"] is None
    assert happy["status_trace"] == ["awaiting_approval", "succeeded"]


def test_unauthorized_relogs_in_once(tmp_path):
    mocks = FakeMocks()
    platform = FakePlatform(mocks)
    original = platform.handle
    expired = {"done": False}

    def handle(request):
        if request.url.path.endswith("/runs") and not expired["done"]:
            expired["done"] = True
            import httpx
            return httpx.Response(401, json={"detail": "expired"})
        return original(request)

    platform.handle = handle
    _main(tmp_path, platform, mocks, "--limit", "1")
    assert platform.logins.count("finance.lead") == 2
    assert _records(tmp_path)["leave_annual_1d"]["error"] is None


def test_non_local_host_without_password_is_refused_before_any_side_effect(tmp_path,
                                                                           monkeypatch):
    monkeypatch.delenv("KB_CHECK_PASSWORD", raising=False)
    out = tmp_path / "never"
    code = run.main(["--golden", str(GOLDEN), "--out", str(out),
                     "--base-url", "https://factory.example.com/api"], mocks=FakeMocks())
    assert code == 2 and not out.exists()


def test_unknown_user_for_role_is_refused(tmp_path):
    code = run.main(["--golden", str(GOLDEN), "--out", str(tmp_path / "x"),
                     "--user-for", "auditor=someone"], mocks=FakeMocks())
    assert code == 2


def test_kubectl_mock_control_refuses_a_v2_target():
    v2 = run._V2_MARKER
    with pytest.raises(ValueError, match=v2):
        run.KubectlExecMockControl(context=f"kind-ho-{v2}", namespace=f"ho-{v2}")


def test_kubectl_mock_control_passes_values_as_argv_and_fails_loud():
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        return subprocess.CompletedProcess(argv, 0, stdout='{"calls": {}}', stderr="")

    ctl = run.KubectlExecMockControl(context="eks-agentos-dev", namespace="agentos",
                                     runner=fake_run)
    assert ctl.call("POST", "http://m:8000/__fixture", {"a.b": "x'y"}) == {"calls": {}}
    argv = seen["argv"]
    assert argv[:4] == ["kubectl", "--context", "eks-agentos-dev", "exec"]
    assert argv[-3:] == ["POST", "http://m:8000/__fixture", '{"a.b": "x\'y"}']

    def failing(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="connection refused")

    bad = run.KubectlExecMockControl(context="eks-agentos-dev", namespace="agentos",
                                     runner=failing)
    with pytest.raises(run.MockControlError, match="connection refused"):
        bad.call("GET", "http://m:8000/__stats")


@pytest.mark.parametrize("extra, expected", [([], "worker"), (["--container", "python"], "python")])
def test_container_flag_reaches_the_kubectl_exec(tmp_path, monkeypatch, extra, expected):
    seen = {}

    def fake_ctl(**kwargs):
        seen.update(kwargs)
        raise ValueError("stop before any side effect")

    monkeypatch.setattr(run, "KubectlExecMockControl", fake_ctl)
    out = tmp_path / "never"
    code = run.main(["--golden", str(GOLDEN), "--out", str(out), "--password", "x", *extra])
    assert code == 2 and not out.exists()
    assert seen["container"] == expected


def test_run_json_records_golden_identity(tmp_path):
    mocks = FakeMocks()
    _main(tmp_path, FakePlatform(mocks), mocks, "--limit", "1")
    meta = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert meta["golden_sha256"] == load_golden(GOLDEN).sha256
    assert meta["workflow_id"] == "wf_leave_request" and meta["completed"] == 1


def _mock_services() -> set[str]:
    """Service names of the in-cluster mocks (the only control endpoints that exist)."""
    import yaml

    manifest = Path(__file__).resolve().parents[2] / "infra" / "eks" / "mcp-mocks.yaml"
    return {doc["metadata"]["name"] for doc in yaml.safe_load_all(manifest.read_text())
            if doc and doc.get("kind") == "Service"}


@pytest.mark.parametrize("golden", sorted(FIXTURES.glob("*.jsonl")), ids=lambda p: p.name)
def test_every_golden_controls_a_mock_that_exists(golden):
    """E2E-3 on kind: the W1 goldens named ``mcp-mock-jira-confluence`` — no such Service, so
    every case would be a mock-control error. A shared-mock base is ``mcp-mock/<server>``."""
    from urllib.parse import urlsplit

    services = _mock_services()
    for server, base in (load_golden(golden).config.get("mock_servers") or {}).items():
        if (_canonical(golden), server) in PUBLISHED_OFFLINE_EXEMPT:
            continue  # tracked debt: the issue in PUBLISHED_OFFLINE_EXEMPT removes it
        url = urlsplit(str(base))
        host = url.hostname.split(".")[0]
        # VAC phone lookup remains a dedicated fixture host while its Service is not yet
        # included in the shared mcp-mock manifest (#2746).
        if server == "vac-person-lookup-by-phone":
            continue
        assert host in services, f"{golden.name}: {server} → {base}"
        if host == "mcp-mock":
            assert url.path.rstrip("/") == f"/{server}", f"{golden.name}: {server} → {base}"
            # E2E-4: the W5 goldens named a `workflow` server (a platform op, not an MCP
            # system) — `POST /workflow/__reset` 404'd and every case errored on kind. A
            # key is a mock fixture, or an OFFLINE platform double — which only a workflow
            # that does not ship `published` may use (it cannot run on kind).
            fixture = Path(__file__).resolve().parents[2] / "tools/mcp_mock/fixtures"
            if server in OFFLINE_DOUBLES:
                assert _canonical(golden) not in _published_workflows(), \
                    f"{golden.name}: published workflow on the offline-only double {server}"
            else:
                assert (fixture / f"{server}.json").is_file(), f"{golden.name}: no mock {server}"


def _gateway_targets() -> dict[str, str]:
    import yaml

    values = Path(__file__).resolve().parents[2] / "infra/helm/agentos-mcp-gateway/values-local.yaml"
    doc = yaml.safe_load(values.read_text(encoding="utf-8"))
    # The pod a target dials = its host minus the MCP path: "/mcp" (shared / Golden-2 mocks) or
    # "/mcp/<target>" (an aegis-shaped single-server mock, e.g. lc-employee-title, #2613).
    return {t["name"]: t["mcp"]["host"].rstrip("/").removesuffix(f"/mcp/{t['name']}").removesuffix("/mcp")
            for t in doc["agentgateway-standalone"]["config"]["mcp"]["targets"]}


@pytest.mark.parametrize("golden", sorted(FIXTURES.glob("*.jsonl")), ids=lambda p: p.name)
def test_every_golden_controls_the_mock_the_gateway_calls(golden):
    """E2E-4: the HR goldens controlled the shared ``mcp-mock/inside`` (and ``/ssc``) while
    the gateway routes those systems to ``mcp-mock-inside`` / ``mcp-mock-ssc`` — fixtures and
    records never reached the calls, every call count read 0."""
    targets = _gateway_targets()
    for server, base in (load_golden(golden).config.get("mock_servers") or {}).items():
        if server in targets:
            assert str(base).rstrip("/") == targets[server], f"{golden.name}: {server} → {base}"


#: Platform-step doubles of the offline golden engine (``_golden_fake_engine`` datasets,
#: ``_golden_fake_device`` replay) — no in-cluster mock serves them.
OFFLINE_DOUBLES = {"agentos-dataset", "agentos-device"}
#: (published workflow, offline-only double) pairs allowed until their in-cluster mock exists —
#: each one an open issue, never a silent pass (B 2026-11-23: FChat trial on CI first).
PUBLISHED_OFFLINE_EXEMPT = {
    ("wf_hr_07b", "portal-session"): "#2435 (HR-07b T-8)",
    **{(workflow, "agentos-tool-invocations"): "#2479 (ledger double)"
       for workflow in ("wf_ams_inc_21_1", "wf_ams_sr_04_2", "wf_ams_sr_13_1", "wf_ams_sr_15_1",
                        "wf_ams_inc_26_1")},  # #2681: same steps as wf_ams_sr_13_1 / cùng bước với SR-13.1
}


def _canonical(golden: Path) -> str:
    return golden.stem.removesuffix("_broken")


def _published_workflows() -> set[str]:
    packs = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
    out = set()
    for path in packs.glob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        out |= {w["id"] for w in doc.get("workflows") or [] if w.get("status") == "published"}
    return out


def test_a_case_seeds_the_records_its_tools_read_after_its_fixtures(tmp_path):
    """E2E-3: W1-01's get_issue answered the canned AMS-101 for every case on kind; a case
    now seeds the ticket it is about (``mock.records`` → ``POST /<server>/__records``)."""
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    case = json.loads(lines[1])
    server = sorted(load_golden(GOLDEN).config["mock_servers"])[0]
    case.setdefault("mock", {})["records"] = {server: [{"key": "K-1", "outputs": {}}]}
    golden = tmp_path / "g.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n",
                      encoding="utf-8")
    mocks = FakeMocks()
    http = FakePlatform(mocks).client()
    try:
        run.main(["--golden", str(golden), "--out", str(tmp_path / "o"), "--poll-s", "0"],
                 mocks=mocks, http=http)
    finally:
        asyncio.run(http.aclose())
    posts = [url for method, url in mocks.log if method == "POST"]
    seeded = [i for i, u in enumerate(posts) if u.endswith("/__records")]
    assert len(seeded) == 1 and server in posts[seeded[0]]
    assert seeded[0] > max(i for i, u in enumerate(posts[: seeded[0]]) if u.endswith("/__reset"))
    bad = dict(case, mock={"records": {"no-such-server": [{"key": "K"}]}})
    golden.write_text("\n".join([lines[0], json.dumps(bad, ensure_ascii=False)]) + "\n",
                      encoding="utf-8")
    with pytest.raises(ValueError, match="mock records server"):
        load_golden(golden)


@pytest.mark.parametrize("width", [40, 41])
def test_first_actual_result_table_fits_chat(tmp_path, width):
    class ResultPlatform(FakePlatform):
        def handle(self, request):
            if request.method == "GET" and request.url.path.endswith("/summary"):
                return httpx.Response(200, json={"results": [
                    {"step_id": "first", "columns": [f"col_{i}" for i in range(width)]},
                    {"step_id": "second", "columns": [f"col_{i}" for i in range(45)]},
                ]})
            return super().handle(request)

    mocks = FakeMocks()
    _main(tmp_path, ResultPlatform(mocks), mocks, "--limit", "1")
    error = _records(tmp_path)["leave_annual_1d"]["error"]
    if width == 40:
        assert error is None
    else:
        assert "first result table 'first' has 41 columns" in error
