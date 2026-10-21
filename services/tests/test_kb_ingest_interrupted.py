"""R-4 (spec ``kb-harness-hardening``, TD-0452): a burst of KB uploads must neither
OOM the worker nor leave a dead ingest reporting ``processing`` forever.

The ledger symptom, in two halves:

(a) 87 documents pushed at a 3-pod worker (``max_concurrent_activities=20``, memory
    limit 2Gi) ran up to 60 memory-heavy ingests at once → 3 pods OOMKilled, 49
    ``KbIngestWorkflow`` FAILED on ``activity Heartbeat timeout``;
(b) those 49 were invisible: the attempt is killed from OUTSIDE, so the activity's own
    ``except`` never ran, the ``processing`` row it had already committed stayed
    ``processing``, ``GET /kb/jobs/{id}`` kept saying "đang xử lý", and
    ``kb_reingest`` would not pick the document up either (it only takes a terminal
    status). The operator had to re-run the workflows by hand.

Red-when-reverted map (each group fails if its own fix is removed):

* ``TestConcurrencyBound``      — the per-process slot pool. Remove the
                                  ``_memory_bounded`` wrap in ``all_activities`` and
                                  ``test_only_the_bound_number_run_at_once`` sees all
                                  12 running together; remove the ``heartbeating``
                                  around the wait and
                                  ``test_a_queued_attempt_keeps_heartbeating`` sees no
                                  beat (which is what made the server kill queued
                                  attempts and re-parse the same documents).
* ``TestWorkflowCompensation``  — the workflow branch. Drop the ``except
                                  ActivityError`` and no compensation activity is
                                  started; swallow the original error instead of
                                  re-raising and the workflow stops recording the
                                  failure.
* ``TestCompensationOnPostgres``— the activity, through real rows: a ``processing``
                                  document + job become ``failed`` /
                                  ``ingest_interrupted``, ``GET /kb/jobs/{id}``
                                  reports it, ``kb_reingest`` can now select it, and a
                                  document that reached a REAL outcome
                                  (``ready``/``ocr_review``) is never relabelled.
"""
from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.api.config_tunables import (
    KB_INGEST_MAX_CONCURRENCY_DEFAULT,
    get_kb_ingest_max_concurrency,
)
from services.runtime import worker_activities as wa
from services.runtime.activities import REGISTRY, kb_derive, kb_ingest
from services.runtime.kb_ingest_workflow import (
    INGEST_TIMEOUT,
    KB_INGEST_ACTIVITY_NAME,
    KB_MARK_INTERRUPTED_ACTIVITY_NAME,
    MARK_INTERRUPTED_RETRY,
    MARK_INTERRUPTED_TIMEOUT,
    KbIngestWorkflow,
)
from services.runtime.knowledge import kb_reingest
from services.runtime.knowledge.object_keys import kb_object_key

#: finance.lead → authoring group ⇒ holds kb.admin (same identity as the other KB tests).
ADMIN = "finance.lead"
TENANT = "fptshop"
COLL = "policy"
ENV_LIMIT = "AGENTOS_KB_INGEST_MAX_CONCURRENCY"


def _hdr(username: str = ADMIN) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


# ═════════ group A — the per-process bound (R-4 first half, TD-0452 (a)) ══════


class TestConcurrencyBound:
    def test_the_default_bound_is_four_and_env_tunable(self, monkeypatch) -> None:
        """Config, not code (spec OQ-2: 4 is the RAM-measured default on kind)."""
        monkeypatch.delenv(ENV_LIMIT, raising=False)
        assert get_kb_ingest_max_concurrency() == KB_INGEST_MAX_CONCURRENCY_DEFAULT == 4

        monkeypatch.setenv(ENV_LIMIT, "7")
        assert get_kb_ingest_max_concurrency() == 7

    def test_a_malformed_or_zero_bound_degrades_to_something_runnable(
            self, monkeypatch) -> None:
        """A typo must not stall every upload: the value becomes an
        ``asyncio.Semaphore``, and ``0``/``-3`` there would park ingest forever."""
        monkeypatch.setenv(ENV_LIMIT, "four")
        assert get_kb_ingest_max_concurrency() == KB_INGEST_MAX_CONCURRENCY_DEFAULT
        monkeypatch.setenv(ENV_LIMIT, "0")
        assert get_kb_ingest_max_concurrency() == 1
        monkeypatch.setenv(ENV_LIMIT, "-3")
        assert get_kb_ingest_max_concurrency() == 1

    def test_the_gated_names_are_the_heavy_activities_themselves(self) -> None:
        """The set in ``worker_activities`` is literals (the activity modules are
        imported lazily), so it is pinned against the modules' own constants here —
        a renamed activity that silently escapes the bound is the regression."""
        assert wa.MEMORY_BOUND_ACTIVITIES == {
            kb_ingest.KB_INGEST_ACTIVITY, kb_derive.KB_DERIVE_ACTIVITY}
        assert kb_ingest.KB_INGEST_ACTIVITY in REGISTRY
        assert kb_derive.KB_DERIVE_ACTIVITY in REGISTRY

    @pytest.mark.asyncio
    async def test_only_the_bound_number_run_at_once(self, monkeypatch) -> None:
        """THE anchor for TD-0452 (a).

        12 ingests arrive together (the ledger's burst, scaled down); at most ``limit``
        bodies may be inside at any instant. The control in the same test runs the
        SAME fake un-gated and sees all 12 together, so the assertion measures the
        gate rather than the harness's own serialisation.
        """
        monkeypatch.setenv(ENV_LIMIT, "4")
        gated_body, raw_body = _slow_body(), _slow_body()
        peak_gated = await _peak_concurrency(
            wa._memory_bounded(kb_ingest.KB_INGEST_ACTIVITY, gated_body), gated_body,
            count=12)
        peak_raw = await _peak_concurrency(raw_body, raw_body, count=12)

        assert peak_gated == 4, f"bound ignored: {peak_gated} bodies ran together"
        assert peak_raw == 12, "control: the un-gated activity is what the bound limits"

    @pytest.mark.asyncio
    async def test_the_worker_actually_applies_the_bound(self, monkeypatch) -> None:
        """The wiring, not just the helper: the gate must be applied where the worker
        builds its activity list, or every assertion above tests dead code.

        Drives the REAL ``all_activities`` over a one-entry registry (the heavy
        dependency prewarm and registry seed are the production ones), then calls the
        wrapped activity 12 times at once.
        """
        monkeypatch.setenv(ENV_LIMIT, "3")
        body = _slow_body()

        async def _entry(ctx=None, **payload):
            return await body(ctx, **payload)

        monkeypatch.setitem(REGISTRY, kb_ingest.KB_INGEST_ACTIVITY, _entry)
        built = wa.all_activities(
            name_filter=lambda n: n == kb_ingest.KB_INGEST_ACTIVITY,
            store=get_store())
        assert len(built) == 1, "the one-entry registry filter did not hold"

        await asyncio.gather(*(built[0]({}) for _ in range(12)))

        assert body.calls == 12
        assert body.peak == 3, f"the worker ran {body.peak} heavy activities at once"

    @pytest.mark.asyncio
    async def test_the_derive_activity_shares_the_same_pool(self, monkeypatch) -> None:
        """TD-0452 (a) says ingest AND derive: one pool, not one each — two pools of 4
        would still put 8 documents in memory on a 2Gi pod."""
        monkeypatch.setenv(ENV_LIMIT, "2")
        body = _slow_body()
        gated = [wa._memory_bounded(kb_ingest.KB_INGEST_ACTIVITY, body),
                 wa._memory_bounded(kb_derive.KB_DERIVE_ACTIVITY, body)]

        await asyncio.gather(*(gated[i % 2]({}) for i in range(8)))

        assert body.peak == 2, f"the two activities did not share the pool: {body.peak}"

    @pytest.mark.asyncio
    async def test_a_slot_is_released_when_the_activity_raises(
            self, monkeypatch) -> None:
        """A failing ingest must not retire a slot — leak 4 and the worker stops
        ingesting anything until it restarts."""
        monkeypatch.setenv(ENV_LIMIT, "1")

        async def _boom(ctx=None, **payload):
            raise RuntimeError("embed OOM")

        gated_boom = wa._memory_bounded(kb_ingest.KB_INGEST_ACTIVITY, _boom)
        for _ in range(3):
            with pytest.raises(RuntimeError):
                await gated_boom({})

        body = _slow_body()
        await asyncio.wait_for(
            wa._memory_bounded(kb_ingest.KB_INGEST_ACTIVITY, body)({}), timeout=2)
        assert body.calls == 1

    @pytest.mark.asyncio
    async def test_a_queued_attempt_keeps_heartbeating(self, monkeypatch) -> None:
        """The other half of the bound (and the reason it is safe to queue INSIDE the
        activity): a waiting attempt is still a live activity, so without a heartbeat
        the server declares it dead after ``heartbeat_timeout`` (2 min) and retries
        it — a burst would re-parse the same documents instead of pacing them.
        """
        monkeypatch.setenv(ENV_LIMIT, "1")
        beats = _install_heartbeat_recorder(monkeypatch)

        body = _slow_body(delay=0.05)
        gated = wa._memory_bounded(kb_ingest.KB_INGEST_ACTIVITY, body)
        await asyncio.gather(gated({}), gated({}), gated({}))

        queued = [b for b in beats if b.get("phase") == "queue"]
        assert queued, f"a queued attempt sent no heartbeat: {beats}"
        assert all(b.get("stage") == kb_ingest.KB_INGEST_ACTIVITY for b in queued)

    @pytest.mark.asyncio
    async def test_the_pool_is_rebuilt_when_the_limit_changes(self, monkeypatch) -> None:
        """The accessor is read per acquisition, so an overlay change takes effect on
        the next pod without a code change."""
        monkeypatch.setenv(ENV_LIMIT, "3")
        assert (await _slot_limit()) == 3
        monkeypatch.setenv(ENV_LIMIT, "5")
        assert (await _slot_limit()) == 5


class _slow_body:  # noqa: N801 - a callable double, named like the fixture it is
    """Activity double that records how many copies are inside it at once."""

    def __init__(self, delay: float = 0.02) -> None:
        self.delay = delay
        self.inside = 0
        self.peak = 0
        self.calls = 0

    async def __call__(self, ctx: dict | None = None, **payload) -> dict:
        self.inside += 1
        self.calls += 1
        self.peak = max(self.peak, self.inside)
        try:
            await asyncio.sleep(self.delay)
        finally:
            self.inside -= 1
        return {"ok": True}


async def _peak_concurrency(call, body: "_slow_body", *, count: int) -> int:
    await asyncio.gather(*(call({}) for _ in range(count)))
    return body.peak


async def _slot_limit() -> int:
    return wa._memory_slot()[1]


def _install_heartbeat_recorder(monkeypatch) -> list[dict]:
    """Make ``activity.heartbeat`` observable outside a worker (the pump is a no-op
    when ``in_activity()`` is False, which is the honest default in tests)."""
    from temporalio import activity

    beats: list[dict] = []
    monkeypatch.setattr(activity, "in_activity", lambda: True)
    monkeypatch.setattr(activity, "heartbeat", lambda *args: beats.append(
        dict(args[0]) if args and isinstance(args[0], dict) else {}))
    return beats


# ═════════ group B — the workflow branch (R-4 second half, TD-0452 (b)) ═══════


def _activity_error(message: str = "Activity task failed") -> Exception:
    """The wrapper ``KbIngestWorkflow`` actually catches when an activity has used up
    its retries (heartbeat timeout included). Built from the real SDK class."""
    from temporalio.exceptions import ActivityError, RetryState

    return ActivityError(
        message, scheduled_event_id=1, started_event_id=2, identity="test",
        activity_type=KB_INGEST_ACTIVITY_NAME, activity_id="1",
        retry_state=RetryState.MAXIMUM_ATTEMPTS_REACHED,
    )


def _payload(**extra) -> dict:
    return {"tenant_id": TENANT, "object_key": f"kb/{TENANT}/abc123/quydinh.pdf",
            "job_id": "kb-ingest-deadbeef", "filename": "quydinh.pdf", **extra}


class _WorkflowSpy:
    """Record every ``execute_activity`` the body issues; fail the ones asked to."""

    def __init__(self, *, fail: set[str] = frozenset(), result: dict | None = None):
        self.fail = set(fail)
        self.result = result if result is not None else {"document_id": 7,
                                                         "status": "ready"}
        self.calls: list[dict] = []

    async def __call__(self, name, arg, **kwargs):
        self.calls.append({"name": name, "arg": arg, **kwargs})
        if name in self.fail:
            raise _activity_error()
        if name == KB_INGEST_ACTIVITY_NAME:
            return self.result
        return {"published": 1}

    def names(self) -> list[str]:
        return [c["name"] for c in self.calls]

    def call(self, name: str) -> dict:
        found = [c for c in self.calls if c["name"] == name]
        assert found, f"{name} was never started (calls: {self.names()})"
        return found[-1]


def _install_spy(monkeypatch, spy: _WorkflowSpy) -> _WorkflowSpy:
    """Drive the REAL workflow body offline (the pattern in
    ``test_worker_graceful_shutdown``), with ``workflow.logger`` doubled too: the SDK
    adapter raises ``_NotInWorkflowEventLoopError`` outside a workflow, and the
    compensation branch logs its outcome."""
    import logging

    from services.runtime import kb_ingest_workflow as wf_mod

    monkeypatch.setattr(wf_mod.workflow, "execute_activity", spy)
    monkeypatch.setattr(wf_mod.workflow, "logger",
                        logging.getLogger("test.kb_ingest_workflow"))
    return spy


class TestWorkflowCompensation:
    @pytest.mark.asyncio
    async def test_an_exhausted_ingest_starts_the_compensation_then_still_fails(
            self, monkeypatch) -> None:
        """THE anchor for TD-0452 (b): the workflow still ends FAILED (that is the
        durable record), but it first tells the DB what happened — with the SAME
        object key, so the compensation can find the row the dead attempt left."""
        spy = _install_spy(monkeypatch, _WorkflowSpy(fail={KB_INGEST_ACTIVITY_NAME}))

        with pytest.raises(Exception) as caught:
            await KbIngestWorkflow().run(_payload())

        assert KB_MARK_INTERRUPTED_ACTIVITY_NAME in spy.names()
        assert type(caught.value).__name__ == "ActivityError", (
            "the original ingest failure must propagate, not the compensation's")
        arg = spy.call(KB_MARK_INTERRUPTED_ACTIVITY_NAME)["arg"]
        assert arg == {"tenant_id": TENANT,
                       "object_key": f"kb/{TENANT}/abc123/quydinh.pdf",
                       "job_id": "kb-ingest-deadbeef"}

    @pytest.mark.asyncio
    async def test_the_compensation_is_bounded_and_retried(self, monkeypatch) -> None:
        """Its own small budget: the upload has already failed and the admin is
        waiting for a verdict, so it must not inherit the ingest's 30 minutes."""
        spy = _install_spy(monkeypatch, _WorkflowSpy(fail={KB_INGEST_ACTIVITY_NAME}))

        with pytest.raises(Exception):
            await KbIngestWorkflow().run(_payload())

        call = spy.call(KB_MARK_INTERRUPTED_ACTIVITY_NAME)
        assert call["start_to_close_timeout"] == MARK_INTERRUPTED_TIMEOUT
        assert MARK_INTERRUPTED_TIMEOUT < INGEST_TIMEOUT
        assert call["retry_policy"] is MARK_INTERRUPTED_RETRY
        assert MARK_INTERRUPTED_RETRY.maximum_attempts == 3
        assert "ValueError" in (MARK_INTERRUPTED_RETRY.non_retryable_error_types or [])

    @pytest.mark.asyncio
    async def test_a_successful_ingest_runs_no_compensation(self, monkeypatch) -> None:
        """No-regress: the ONLY trigger is an ingest that ran out of retries."""
        spy = _install_spy(monkeypatch, _WorkflowSpy())

        out = await KbIngestWorkflow().run(_payload())

        assert out["document_id"] == 7 and out["derive"] == {"published": 1}
        assert KB_MARK_INTERRUPTED_ACTIVITY_NAME not in spy.names()

    @pytest.mark.asyncio
    async def test_a_failed_derive_runs_no_compensation(self, monkeypatch) -> None:
        """Derivation is best-effort on a document that is already ``ready`` —
        marking that upload ``failed`` would be the silent-wrong reversed."""
        spy = _install_spy(monkeypatch, _WorkflowSpy(fail={"kb_derive_knowledge"}))

        out = await KbIngestWorkflow().run(_payload())

        assert out["derive"]["skipped"] is True
        assert KB_MARK_INTERRUPTED_ACTIVITY_NAME not in spy.names()

    @pytest.mark.asyncio
    async def test_a_failing_compensation_does_not_hide_the_real_cause(
            self, monkeypatch) -> None:
        """If the status write itself cannot run, the admin must still get the ingest
        failure in the workflow history rather than "the status write failed"."""
        spy = _install_spy(monkeypatch, _WorkflowSpy(
            fail={KB_INGEST_ACTIVITY_NAME, KB_MARK_INTERRUPTED_ACTIVITY_NAME}))

        with pytest.raises(Exception) as caught:
            await KbIngestWorkflow().run(_payload())

        assert KB_MARK_INTERRUPTED_ACTIVITY_NAME in spy.names()
        assert caught.value.activity_type == KB_INGEST_ACTIVITY_NAME

    def test_the_workflow_refers_to_the_activity_by_its_registered_name(self) -> None:
        """The workflow body must not import the activity module (sandbox), so the
        name is a literal on both sides — pinned here, as for the other two. The
        worker side is asserted too: a compensation the worker does not SERVE would
        fail every time with "activity not registered", which is the same invisible
        ``processing`` the branch exists to end.
        """
        from temporalio import activity

        assert (KB_MARK_INTERRUPTED_ACTIVITY_NAME
                == kb_ingest.KB_INGEST_MARK_INTERRUPTED_ACTIVITY)
        assert KB_MARK_INTERRUPTED_ACTIVITY_NAME in REGISTRY
        built = wa.all_activities(
            name_filter=lambda n: n == KB_MARK_INTERRUPTED_ACTIVITY_NAME,
            store=get_store())
        served = [activity._Definition.from_callable(f).name for f in built]
        assert served == [KB_MARK_INTERRUPTED_ACTIVITY_NAME], served


# ═════════ group C — the compensating activity on real Postgres ══════════════


def _seed(status: str = "processing", *, with_job: bool = True,
          key_tenant: str | None = None,
          filename: str = "quydinh.pdf") -> tuple[int, str, str | None]:
    """One committed document in ``status`` plus (optionally) its job row — the state
    a killed attempt leaves behind. Returns ``(document_id, object_key, job_id)``."""
    object_key = kb_object_key(key_tenant or TENANT, uuid.uuid4().hex[:12], filename)
    job_id = f"kb-ingest-{uuid.uuid4().hex[:12]}" if with_job else None
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                        "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                        "RETURNING id", (TENANT, COLL))
            collection_id = int(cur.fetchone()["id"])
            cur.execute(
                "INSERT INTO kb_document (collection_id, title, content, hash, status, "
                "object_key, mime_type) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (collection_id, filename, "Điều 1. Nội dung.", uuid.uuid4().hex, status,
                 object_key, "application/pdf"))
            document_id = int(cur.fetchone()["id"])
            if job_id:
                cur.execute(
                    "INSERT INTO kb_ingest_job (id, tenant_id, object_key, filename, "
                    "title, collection_name, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (job_id, TENANT, object_key, filename, filename, COLL, ADMIN))
        conn.commit()
    return document_id, object_key, job_id


def _job_only() -> tuple[str, str]:
    """A job whose attempt died BEFORE it committed a document row."""
    object_key = kb_object_key(TENANT, uuid.uuid4().hex[:12], "scan.pdf")
    job_id = f"kb-ingest-{uuid.uuid4().hex[:12]}"
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_ingest_job (id, tenant_id, object_key, filename, title, "
                "collection_name, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (job_id, TENANT, object_key, "scan.pdf", "scan.pdf", COLL, ADMIN))
        conn.commit()
    return object_key, job_id


def _doc_row(document_id: int) -> dict:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, error_code FROM kb_document WHERE id = %s",
                    (document_id,))
        return dict(cur.fetchone())


def _job_row(job_id: str) -> dict:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, error_code, document_id FROM kb_ingest_job "
                    "WHERE id = %s", (job_id,))
        return dict(cur.fetchone())


def _compensate(object_key: str, job_id: str | None, *, tenant: str = TENANT) -> dict:
    """Run the REAL compensating activity the way the worker calls it."""
    return asyncio.run(kb_ingest.kb_ingest_mark_interrupted(
        {"store": get_store()},
        params={"tenant_id": tenant, "object_key": object_key, "job_id": job_id}))


class TestCompensationOnPostgres:
    def test_a_killed_attempt_becomes_failed_with_a_machine_reason(self) -> None:
        document_id, object_key, job_id = _seed()

        out = _compensate(object_key, job_id)

        assert out["document_marked"] is True and out["job_marked"] is True
        assert out["document_id"] == document_id
        assert _doc_row(document_id) == {
            "status": "failed", "error_code": kb_ingest.INGEST_INTERRUPTED_ERROR_CODE}
        job = _job_row(job_id)
        assert job["status"] == "failed"
        assert job["error_code"] == kb_ingest.INGEST_INTERRUPTED_ERROR_CODE
        assert job["document_id"] == document_id

    def test_the_admin_endpoint_reports_the_failure(self, client) -> None:
        """What the ledger says was impossible: the screen stops spinning. Asserted
        through ``GET /kb/jobs/{id}`` because ``sync_ingest_job`` reconciles the job
        against the document, so a producer-side-only fix could be dead code."""
        document_id, object_key, job_id = _seed()
        _compensate(object_key, job_id)

        body = client.get(f"/kb/jobs/{job_id}", headers=_hdr()).json()

        assert body["status"] == "failed", body
        assert body["error_code"] == kb_ingest.INGEST_INTERRUPTED_ERROR_CODE
        assert body["document_status"] == "failed"
        assert body["document_error_code"] == kb_ingest.INGEST_INTERRUPTED_ERROR_CODE
        assert body["document_id"] == document_id

    def test_the_document_can_now_be_re_ingested(self) -> None:
        """The second half of "visible": ``kb_reingest`` only takes a terminal status,
        so a ``processing`` corpse could not be retried by the tool either."""
        document_id, object_key, job_id = _seed()
        with kb_connection() as conn:
            before = {int(r["id"]) for r in kb_reingest.select_documents(
                conn, tenant_id=TENANT, formats=("pdf",), limit=500)}
        assert document_id not in before, "a processing row must not be re-ingestable"

        _compensate(object_key, job_id)

        with kb_connection() as conn:
            after = {int(r["id"]) for r in kb_reingest.select_documents(
                conn, tenant_id=TENANT, formats=("pdf",), limit=500)}
        assert document_id in after
        assert "failed" in kb_reingest.REINGESTABLE_STATUSES

    @pytest.mark.parametrize("status", ["ready", "ocr_review"])
    def test_a_document_with_a_real_outcome_is_never_relabelled(self, status) -> None:
        """A late compensation (the attempt died AFTER the document went live, e.g.
        during the post-ready date pass) must not tell the admin a successful upload
        failed — and must leave the job row that reports it alone."""
        document_id, object_key, job_id = _seed(status)
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_ingest_job SET status='ready', document_id=%s "
                            "WHERE id=%s", (document_id, job_id))
            conn.commit()

        out = _compensate(object_key, job_id)

        assert out["document_marked"] is False and out["job_marked"] is False
        assert out["document_status"] == status
        assert _doc_row(document_id)["status"] == status
        assert _job_row(job_id)["status"] == "ready"

    def test_a_held_document_keeps_the_content_gates_reason(self) -> None:
        """``incomplete`` is terminal and carries its own ``error_code`` (R-8); the
        compensation would erase WHY the document is held."""
        document_id, object_key, job_id = _seed("processing")
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_document SET status='incomplete', "
                            "error_code='hollow_document' WHERE id=%s", (document_id,))
            conn.commit()

        out = _compensate(object_key, job_id)

        assert out["document_marked"] is False
        assert _doc_row(document_id) == {"status": "incomplete",
                                         "error_code": "hollow_document"}

    def test_an_attempt_that_committed_nothing_still_closes_its_job(self) -> None:
        """The parse/OCR phase is the longest, so a killed attempt often leaves NO
        document row — then the job row is the only place that can say so."""
        object_key, job_id = _job_only()

        out = _compensate(object_key, job_id)

        assert out["document_id"] is None and out["document_marked"] is False
        assert out["job_marked"] is True
        assert _job_row(job_id)["status"] == "failed"

    def test_running_it_twice_keeps_the_first_cause(self) -> None:
        """Temporal retries the compensation itself (it has a retry policy), so it
        must be idempotent — and must not overwrite a cause already recorded."""
        document_id, object_key, job_id = _seed()
        _compensate(object_key, job_id)

        out = _compensate(object_key, job_id)

        assert out["document_marked"] is False and out["document_status"] == "failed"
        assert _doc_row(document_id)["error_code"] == (
            kb_ingest.INGEST_INTERRUPTED_ERROR_CODE)

    def test_a_key_from_another_tenant_is_refused(self) -> None:
        """Same fail-closed key check as the ingest itself (TD-0198): the compensation
        writes a status, so a forged key must not reach another tenant's document."""
        _document_id, foreign_key, job_id = _seed(key_tenant="long_chau")

        with pytest.raises(ValueError):
            _compensate(foreign_key, job_id)

    def test_it_refuses_to_run_without_a_tenant_or_a_store(self) -> None:
        _document_id, object_key, job_id = _seed()
        with pytest.raises(ValueError):
            asyncio.run(kb_ingest.kb_ingest_mark_interrupted(
                {"store": get_store()}, params={"object_key": object_key}))
        with pytest.raises(ValueError):
            asyncio.run(kb_ingest.kb_ingest_mark_interrupted(
                {}, params={"tenant_id": TENANT, "object_key": object_key,
                            "job_id": job_id}))
