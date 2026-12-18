"""The two steps around a folder transfer: reading the folder (``edge_dispatch`` with
``file_list``) and the governance of ``folder_transfer`` (spec ``cowork-folder-transfer``
R-1, R-2, R-4, R-7, R-9).

| Test | Red when… |
|---|---|
| `test_the_step_goes_on_as_soon_as_the_folder_is_picked` | waiting for a folder ends the attempt |
| `test_a_listing_that_would_miscount_is_refused` | a wrong count reaches the report |
| `test_one_file_jobs_cannot_be_a_step_of_their_own` | a definition sends a file with no ledger |
| `test_a_transfer_without_an_approval_before_it_is_not_installable` | the gate forgets the activity |
| `test_the_links_tool_being_a_read_does_not_lower_the_transfer` | the catalog decides the level |
| `test_a_link_is_not_stored_by_the_tool_ledger` | ``store_output`` is dropped |
"""
from __future__ import annotations

import asyncio
import copy
import json
import unicodedata

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import _edge_outcome, edge_dispatch as dispatch
from services.runtime.activities import folder_listing, folder_transfer_plan as planning
from services.runtime.devices import artifacts
from services.runtime.tools import mcp_gate

from . import _folder_transfer_support as support
from ._de_support import TENANT, device_env
from .test_mcp_call_activity import TENANT as MCP_TENANT
from .test_mcp_call_activity import _call, gateway, seeded  # noqa: F401 - pytest fixtures

A, B = "001-Nguyễn An.pdf", "002-Trần Bình.pdf"
FILES = {A: (10, 1), B: (20, 2)}


def _listing(**over) -> bytes:
    files = [{"name": n, "bytes": b, "modified_at": m} for n, (b, m) in FILES.items()]
    return json.dumps({"grant_id": "g", "count": 2, "skipped_hidden": 0, "skipped_dirs": 0,
                       "files": files, **over}).encode()


# ── reading the folder ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_the_step_goes_on_as_soon_as_the_folder_is_picked(pg_store, monkeypatch):
    from services.runtime.devices import folder_jobs, jobs

    device_env(monkeypatch)
    support.seed(pg_store)
    machine = support.Machine(pg_store, support.ready_device(pg_store), FILES,
                              support.Destination())
    support.install(monkeypatch, machine)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(artifacts, "presign_put", lambda key, **_: {
        "url": "https://s3.example.test/x", "object_key": key, "method": "PUT"})
    ctx = {"store": pg_store, "run_id": support.RUN, "vars": {"chain": TENANT}}
    task = asyncio.create_task(dispatch.edge_dispatch(
        ctx, _task_id="doc-thu-muc", kind="file_list", done_dir="Đã xong",
        grant_id="grn_of_someone_else"))
    await asyncio.sleep(0.1)
    with pg_store._conn() as c:
        job = jobs.job_for_step(pg_store, c, run_id=support.RUN, step_id="doc-thu-muc")
    assert not task.done()
    assert (job["degrade_reason"], job["payload"].get("grant_id")) == ("folder_needed", None)

    with pg_store._conn() as c:
        folder_jobs.attach_folder(
            pg_store, c, job_id=job["job_id"], tenant_id=TENANT, user_sub=support.OWNER,
            device_id=machine.device_id, max_grants=20,
            grant={"id": support.GRANT, "root": "/Users/an/Ho so", "mode": "read_write"})
    key = job["payload"]["upload"]["object_key"]
    monkeypatch.setattr(machine, "_do", lambda kind, p: {
        "status": "succeeded", "result_ref": {"object_key": key, "sha256": "0" * 64, "bytes": 1}})
    assert machine.step()
    out = await asyncio.wait_for(task, 10)

    assert (out["count"], out["done_dir"], out["grant_id"]) == (2, "Đã xong", support.GRANT)
    assert [f["name"] for f in out["files"]] == [A, B]
    assert out["job_id"] == job["job_id"] and out["device_id"] == machine.device_id
    assert key.endswith("/folder-listing.json")


def test_a_wait_for_a_folder_says_where_to_click():
    job = {"job_id": "j", "status": "degraded", "degrade_reason": "folder_needed",
           "kind": "file_list"}
    _edge_outcome.raise_for(job, None, linked_devices=-1)  # keeps polling
    assert "Chọn thư mục" in str(_edge_outcome.waiting(job))
    with pytest.raises(_edge_outcome.EdgeStepWaiting):
        _edge_outcome.raise_for({**job, "kind": "file_read", "degrade_reason": "grant_miss"},
                                None, linked_devices=-1)
    with pytest.raises(ApplicationError):
        _edge_outcome.raise_for(job, "expired", linked_devices=1)


@pytest.mark.parametrize("kind", ["file_upload", "file_move"])
@pytest.mark.asyncio
async def test_one_file_jobs_cannot_be_a_step_of_their_own(pg_store, kind):
    with pytest.raises(dispatch.EdgeStepGrantMissing):
        await dispatch.edge_dispatch({"store": pg_store, "run_id": "r"}, _task_id="s", kind=kind)


def test_names_come_back_in_one_spelling():
    apart = unicodedata.normalize("NFD", A)
    raw = _listing(count=1, files=[{"name": apart, "bytes": 1, "modified_at": 1}])
    assert folder_listing.parse_listing(raw, grant_id="g")["files"] == [
        {"name": A, "bytes": 1, "modified_at": 1, "disk_name": apart}]


_ROW = {"name": A, "bytes": 1, "modified_at": 1}


@pytest.mark.parametrize("raw", [
    b"khong phai json", b"[]", _listing(count=3), _listing(grant_id="khac"),
    _listing(skipped_dirs=-1),
    _listing(count=1, files=[{**_ROW, "path": "/x"}]),
    _listing(count=1, files=[{**_ROW, "name": "../x"}]),
    _listing(count=1, files=[{**_ROW, "bytes": "1"}]),
    _listing(files=[_ROW, {**_ROW, "name": unicodedata.normalize("NFD", A)}]),
])
def test_a_listing_that_would_miscount_is_refused(raw):
    with pytest.raises(ApplicationError) as err:
        folder_listing.parse_listing(raw, grant_id="g")
    assert err.value.non_retryable


# ── the plan and the report ─────────────────────────────────────────────────

_LISTED = folder_listing.parse_listing(_listing(), grant_id="g")["files"]
_INPUTS = {"server": "s", "tool": "t", "destination": "d", "files": [{"name": A}],
           "skipped": [B]}


@pytest.mark.parametrize("change", [
    {"skipped": []},                                    # B is in no group
    {"files": [{"name": A}, {"name": B}]},              # B is in two
    {"files": [{"name": A}, {"name": A}]},
    {"files": [{"name": "la.pdf"}]},                    # not in the folder
    {"server": ""}, {"max_bytes": 10 * 1024 * 1024 + 1}, {"max_bytes": True},
    {"rate_per_minute": 0}, {"timeout_s": 25 * 3600}, {"arguments": []},
    {"argument_fields": {"x": 1}}, {"files": "001"},
])
def test_a_plan_that_does_not_cover_the_folder_sends_nothing(change):
    with pytest.raises(planning.PlanError):
        planning.build({**_INPUTS, **change}, _LISTED)


def test_tables_and_skipped_steps_are_read_as_lists():
    import pandas as pd

    plan = planning.build({**_INPUTS, "files": pd.DataFrame([{"name": A, "ma": 7}]),
                           "to_fix": {"skipped": True}, "argument_fields": {"code": "ma"},
                           "arguments": {"category": "ksk"}}, _LISTED)
    assert plan.arguments_for(_LISTED[0]) == {"category": "ksk", "code": 7}
    with pytest.raises(planning.PlanError):
        planning.build({**_INPUTS, "argument_fields": {"code": "ma"}}, _LISTED).arguments_for(
            _LISTED[0])


def test_a_report_that_does_not_add_up_fails():
    plan = planning.build(_INPUTS, _LISTED)
    with pytest.raises(planning.PlanError):
        planning.report(plan, {})
    out = planning.report(plan, {A: ("failed", "http_500")})
    assert (out["count"], out["failed"], out["skipped"]) == (2, 1, 1)
    assert out["rows"][0]["note"]  # an unknown code still says something


# ── governance ──────────────────────────────────────────────────────────────

def _definition(**transfer) -> dict:
    definition = copy.deepcopy(support.DEFINITION)
    definition["steps"][2].update(transfer)
    return definition


def test_a_transfer_behind_an_approval_is_accepted():
    mcp_gate.assert_mcp_gate(_definition())
    assert mcp_gate.mcp_step_levels(_definition()) == {support.STEP: "L3"}


def test_a_transfer_without_an_approval_before_it_is_not_installable():
    with pytest.raises(mcp_gate.McpGateError) as err:
        mcp_gate.assert_mcp_gate(_definition(depends_on=["doc-thu-muc"]))
    assert err.value.code == mcp_gate.ERR_APPROVAL_REQUIRED
    hidden = _definition()
    hidden["steps"][1]["on_reject"] = {"activity": "folder_transfer"}
    with pytest.raises(mcp_gate.McpGateError):
        mcp_gate.assert_mcp_gate(hidden)


def test_the_links_tool_being_a_read_does_not_lower_the_transfer():
    def lookup(server, tool):
        return {"effects": "read", "delegation_level": "L0", "destructive": False}

    with pytest.raises(mcp_gate.McpGateError):
        mcp_gate.assert_mcp_gate(_definition(depends_on=["doc-thu-muc"]), tool_lookup=lookup)
    with pytest.raises(mcp_gate.McpGateError):
        mcp_gate.assert_mcp_gate(_definition(for_each={"over": "${a.b}"}))


def test_every_reader_of_tool_steps_knows_the_transfer():
    from services.api._run_dispatch_service import _calls_mcp
    from services.api._workflows_source_create import high_delegation_steps
    from services.runtime import workflow, workflow_step_policy
    from services.runtime.activities import REGISTRY
    from services.runtime.tools import mcp_activity_usages, mcp_credentials_resolve

    name = mcp_gate.FOLDER_TRANSFER_ACTIVITY
    assert name in REGISTRY
    assert workflow_step_policy.FOLDER_TRANSFER_ACTIVITY == name
    assert mcp_activity_usages.SERVER_FROM_INPUTS == name
    assert _calls_mcp(_definition())
    assert support.STEP in high_delegation_steps(_definition())
    assert {"usage_id": support.STEP, "server_key": "store", "skill_id": None} in \
        mcp_credentials_resolve.definition_usages(_definition())
    policy = workflow_step_policy._retry_policy_for(name)
    assert policy.maximum_attempts == 0
    longest = planning.build({**_INPUTS, "timeout_s": 24 * 3600}, _LISTED).timeout_s
    assert workflow._activity_timeout(name).total_seconds() > longest


# ── the link ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_link_is_not_stored_by_the_tool_ledger(seeded, gateway):  # noqa: F811
    out = await _call(seeded, store_output=False, idempotency="none")

    assert out["output"] == {"ticket_id": "SSC-123"}  # the caller still gets it
    with seeded._conn() as c:
        row = dict(seeded._fetchone(
            c, "SELECT response_redacted FROM tool_invocations WHERE tenant_id = ?",
            (MCP_TENANT,)))
        audit = seeded._fetchall(c, "SELECT payload_json FROM audit_events", ())
    assert row["response_redacted"] == {"stored": False, "fields": ["ticket_id"]}
    assert "SSC-123" not in repr(audit)


def test_the_destination_is_named_never_guessed():
    """Two steps, one tool, two categories: not the same destination (review 2026-12-16)."""
    with pytest.raises(planning.PlanError, match="destination"):
        planning.build({**_INPUTS, "destination": ""}, _LISTED)


def test_a_report_too_long_to_store_is_refused_before_sending(monkeypatch):
    monkeypatch.setattr(planning, "MAX_REPORT_BYTES", 100)
    with pytest.raises(planning.PlanError, match="quá dài"):
        planning.build(_INPUTS, _LISTED)


@pytest.mark.parametrize("key", ["_run_id", "_task_id", "_inputs"])
def test_a_definition_cannot_name_another_run_or_person(key):
    definition = _definition()
    next(s for s in definition["steps"] if s["id"] == support.STEP)["inputs"][key] = "run_khac"
    with pytest.raises(mcp_gate.McpGateError):
        mcp_gate.assert_mcp_gate(definition)
