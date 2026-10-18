"""A scheduled machine step, and the sample process that declares one.

Spec `v3-device-execution` O-5 (lịch chạy với bước máy) and O-3 (quy trình có
bước chạy trên máy). Two things are pinned here:

1. **Whose machine a scheduled firing uses.** At 07:00 there is no human in
   front of the run — `ScheduledRunWorkflow` stamps the literal `scheduler` as
   `runs.initiator` — so the step belongs to the person who **armed the
   schedule**, carried as `_on_behalf_of` and read through the one helper the
   BYOT credential reads also use
   (`session_runner_gate.resolve_run_actor`). Red when `edge_dispatch` goes back
   to reading `runs.initiator` alone: the job would fail with `no_owner` instead
   of waiting for the person's laptop.

2. **How a machine step is declared at all.** The sample pack is the reference
   declaration (`type: "activity"`, `activity: "edge_dispatch"`), and these
   tests assert it installs through the real loader — the only way a definition
   enters the platform — rather than merely being valid JSON.

Real Postgres, real loader, no doubles: the thing under test is the seam where
data enters the platform, so a mocked store would prove nothing.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import (
    OTHER, OWNER, TENANT, seed_device, seed_run,
)

#: The pack this slice ships. A generic name on purpose (rules §3.2): it is the
#: SHAPE of a machine step, not one department's process.
PACK_ID = "device-sample"


@pytest.fixture
def no_wait(monkeypatch):
    """Collapse the activity's in-attempt wait so a test does not sleep 25 min."""
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)


def _dispatch(pg_store, run_id: str, *, run_inputs: dict | None = None, **inputs):
    """Invoke the activity the way the Temporal worker does.

    `ctx["inputs"]["_inputs"]` is where the worker nests the RUN inputs, which is
    where the scheduled path stamps `_on_behalf_of` — so the nesting is part of
    what this test exercises, not an artefact of the harness.
    """
    ctx = {"store": pg_store, "run_id": run_id, "vars": {},
           "inputs": {"_inputs": dict(run_inputs or {})}}
    payload = {"kind": "replay_web", "recording_id": "rec_demo",
               "step_id": "read_file_on_device", "_run_id": run_id} | inputs
    return asyncio.run(dispatch.edge_dispatch(ctx, **payload))


# ── O-5: a schedule fires for the person who armed it ───────────────────────

def test_a_scheduled_firing_queues_the_job_for_the_person_who_armed_it(
        pg_store, no_wait):
    """The whole of O-5 on the server side.

    `initiator` is the machine marker `scheduler`, so the owner can only come
    from `_on_behalf_of`. The job waits (`queued`, `awaiting_device`) rather
    than failing: "máy tắt ⇒ chờ khi tôi mở máy".
    """
    seed_run(pg_store, run_id="run_sched_1", initiator="scheduler")

    with pytest.raises(dispatch.EdgeStepWaiting) as excinfo:
        _dispatch(pg_store, "run_sched_1", run_inputs={"_on_behalf_of": OWNER})

    assert excinfo.value.state == dispatch.WAIT_AWAITING_DEVICE

    with pg_store._conn() as c:
        job = jobs_module.job_for_step(
            pg_store, c, run_id="run_sched_1", step_id="read_file_on_device")
    assert job is not None, "việc trên máy phải còn lại để chạy khi mở máy"
    assert job["status"] == "queued"
    assert job["user_scope"] == OWNER, "job phải thuộc người đặt lịch"
    assert job["device_id"] is None


def test_the_schedule_creators_machine_is_the_one_that_can_lease_it(
        pg_store, no_wait):
    """And nobody else's. The person opens their laptop at 09:00 and it runs.

    Red if the outbox scope stops coming from the connected machine's own owner:
    the other person's laptop would lease a job armed by someone else.
    """
    seed_run(pg_store, run_id="run_sched_2", initiator="scheduler")
    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_sched_2", run_inputs={"_on_behalf_of": OWNER})

    theirs = seed_device(pg_store, user_sub=OTHER, pubkey="2" * 43)
    mine = seed_device(pg_store, user_sub=OWNER, pubkey="3" * 43)

    with pg_store._conn() as c:
        assert jobs_module.lease_next(
            pg_store, c, device_id=theirs, lease_id="l_other") is None
        leased = jobs_module.lease_next(
            pg_store, c, device_id=mine, lease_id="l_mine")

    assert leased is not None
    assert leased["step_id"] == "read_file_on_device"


def test_an_explicit_actor_wins_over_the_runs_initiator(pg_store, no_wait):
    """`_on_behalf_of` is the run's own declaration and takes precedence.

    It has to: a schedule armed by A can be *triggered* by a system identity,
    and the credential reads already resolve the actor this way — a machine step
    that disagreed would use one person's session on another person's laptop.
    """
    seed_run(pg_store, run_id="run_sched_3", initiator=f"user:{OTHER}")

    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_sched_3", run_inputs={"_on_behalf_of": OWNER})

    with pg_store._conn() as c:
        job = jobs_module.job_for_step(
            pg_store, c, run_id="run_sched_3", step_id="read_file_on_device")
    assert job["user_scope"] == OWNER


def test_a_schedule_with_no_recorded_creator_fails_loud(pg_store, no_wait):
    """No owner is not "anyone": it is a configuration error, said out loud.

    A schedule row that never recorded `created_by` leaves the run unstamped;
    queueing that job "for whoever" is the cross-user leak the whole slice
    exists to prevent, and silently skipping the step would be worse.
    """
    seed_run(pg_store, run_id="run_sched_4", initiator="scheduler")

    with pytest.raises(dispatch.EdgeDispatchError) as excinfo:
        _dispatch(pg_store, "run_sched_4", run_inputs={})

    assert excinfo.value.reason == "no_owner"
    assert "người đặt lịch" in str(excinfo.value)
    # And nothing was queued for nobody.
    with pg_store._conn() as c:
        assert jobs_module.job_for_step(
            pg_store, c, run_id="run_sched_4",
            step_id="read_file_on_device") is None


def test_the_literal_scheduler_is_never_treated_as_a_person(pg_store, no_wait):
    """`scheduler` is a machine marker, not a subject.

    Red if it is ever accepted as an actor: a job would be scoped to the string
    "scheduler", which no machine can ever lease — work that waits forever and
    looks like a stuck run.
    """
    seed_run(pg_store, run_id="run_sched_5", initiator="scheduler")

    with pytest.raises(dispatch.EdgeDispatchError):
        _dispatch(pg_store, "run_sched_5",
                  run_inputs={"_on_behalf_of": "scheduler"})


# ── O-3: the sample process that declares a machine step ────────────────────

def test_the_sample_pack_validates_through_the_real_loader():
    """It must pass the loader's own validation, including the governance gate."""
    from services.runtime.workforce_seed import loader

    pack = loader.load_pack(PACK_ID)

    assert pack["pack_id"] == PACK_ID
    assert PACK_ID in loader.available_packs()
    steps = pack["workflow"]["definition"]["steps"]
    assert len(steps) == 2, "một bước trên máy + một bước server"


def test_the_pack_declares_the_machine_step_the_only_supported_way():
    """`type: activity` + `activity: edge_dispatch` — not a new step type (AD-11).

    Red if the pack ever grows a bespoke `type: "device"`: the closed step
    vocabulary would have to change, and every executor with it.
    """
    from services.runtime.workforce_seed import loader

    steps = loader.load_pack(PACK_ID)["workflow"]["definition"]["steps"]
    device_step, server_step = steps

    assert device_step["type"] == "activity"
    assert device_step["activity"] == "edge_dispatch"
    assert device_step["inputs"]["kind"] in jobs_module.JOB_KIND_VALUES
    # The deadline and the retry policy are DATA, which is what makes an
    # overnight wait possible without touching the workflow body.
    assert device_step["retry_policy"]["max_attempts"] == 0
    assert device_step["inputs"]["timeout_s"] >= 3600

    # The server step consumes the machine step's output through the blackboard,
    # so the hop is a real data dependency and not two unrelated steps.
    assert server_step["depends_on"] == [device_step["id"]]
    assert server_step["inputs"]["object_key"] == \
        "${" + device_step["id"] + ".object_key}"


def test_the_pack_names_no_use_case_and_no_non_english_identifier():
    """rules §3.2 and §13.1, checked rather than promised.

    Step ids become segments of the S3 object key
    (`devices.artifacts.mint_object_key`), so a Vietnamese id would end up in a
    storage path — and a use-case name in a production artefact is the per-case
    coupling the platform forbids.
    """
    from services.runtime.workforce_seed import loader

    definition = loader.load_pack(PACK_ID)["workflow"]["definition"]
    identifiers = [definition["workflow_id"]] + \
        [step["id"] for step in definition["steps"]] + \
        [item["name"] for item in definition["inputs"]]

    for identifier in identifiers:
        assert identifier.isascii(), identifier
        assert identifier == identifier.lower(), identifier
        assert all(ch.isalnum() or ch in "-_" for ch in identifier), identifier

    # No use-case word in any identifier (the Vietnamese copy is free to say
    # whatever a person needs to read).
    banned = ("cqt", "doisoat", "doi_soat", "tax", "thue", "reconcil")
    blob = " ".join(identifiers).lower()
    for word in banned:
        assert word not in blob, f"{word} nằm trong định danh production"


def test_seeding_the_pack_installs_the_process_and_is_idempotent(pg_store):
    """Installed twice = installed once (`workflow_versions` is append-only).

    The second call must be a true no-op rather than an error or a duplicate
    version, because boot seeds packs on every start.
    """
    from services.runtime.workforce_seed import loader

    first = loader.seed_worker_pack(pg_store, PACK_ID, tenant_id=TENANT)
    second = loader.seed_worker_pack(pg_store, PACK_ID, tenant_id=TENANT)

    assert first["workflow_id"] == second["workflow_id"] == "wf_device_sample"
    assert first["worker_id"] == second["worker_id"] == "wk_device_sample_v1"

    with pg_store._conn() as c:
        versions = pg_store._fetchall(
            c, "SELECT version FROM workflow_versions WHERE workflow_id = ?",
            (first["workflow_id"],))
        stored = dict(pg_store._fetchone(
            c, "SELECT definition_json, status, tenant_id FROM workflows "
               "WHERE id = ?", (first["workflow_id"],)))

    assert len(versions) == 1, "nạp lại không được tạo bản mới"
    assert stored["status"] == "published"
    assert stored["tenant_id"] == TENANT
    definition = stored["definition_json"]
    if isinstance(definition, str):
        definition = json.loads(definition)
    assert [s["activity"] for s in definition["steps"]] == \
        ["edge_dispatch", "noop"]


def test_the_seeded_definition_can_be_dispatched_as_a_machine_step(
        pg_store, no_wait):
    """End to end on the server side: the seeded step shape actually dispatches.

    A pack that installs but whose step the activity rejects would be a process
    that fails the first time a person runs it — which is exactly the gap
    between "valid JSON" and "works".
    """
    from services.runtime.workforce_seed import loader

    loader.seed_worker_pack(pg_store, PACK_ID, tenant_id=TENANT)
    seed_run(pg_store, run_id="run_pack_1", initiator=f"user:{OWNER}")
    step = loader.load_pack(PACK_ID)["workflow"]["definition"]["steps"][0]

    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_pack_1", step_id=step["id"],
                  kind=step["inputs"]["kind"], path="bang-ke.xlsx",
                  filename="bang-ke.xlsx")

    with pg_store._conn() as c:
        job = jobs_module.job_for_step(
            pg_store, c, run_id="run_pack_1", step_id=step["id"])

    assert job["kind"] == "file_read"
    assert job["user_scope"] == OWNER
    # A file-producing kind carries a server-minted upload grant — the machine
    # never chooses where the bytes land.
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["upload"]["object_key"].startswith(f"edge/{TENANT}/run_pack_1/")
    assert "secret" not in json.dumps(payload).lower()
