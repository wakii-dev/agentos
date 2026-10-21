"""Unit tests for the recording-replay submitter activity (R-06..R-08).

Uses a fake BrowserWorker + synthetic ctx — no real browser, DB, or portal.
Real-portal end-to-end is a separate (manual) verification per
docs/specs/recording-replay-submitter.html.
"""
from __future__ import annotations

import pytest

from services.runtime.activities.recording_fetch import (
    _build_recording_job,
    fetch_via_recording,
)


def _ctx(*, direct=True, chain="long_chau", binding=True):
    inner: dict = {}
    if binding:
        inner["_session_worker_map"] = {"cqt_portal": "worker-cqt"}
    if chain:
        inner["_run_chain"] = chain
    # direct=True → in-process executor shape; else Temporal worker nests run
    # inputs under "_inputs".
    inputs = inner if direct else {"_inputs": inner}
    return {"inputs": inputs, "run_id": "run-1", "task_id": "task-1"}


# ── _build_recording_job (pure, no I/O) ────────────────────────────────────

def test_build_job_in_process_ctx():
    job = _build_recording_job(_ctx(direct=True), "cqt_portal", "rec-1", {"from": "2026-05-01"})
    assert job.access_method == "browser_recording"
    assert job.worker_id == "worker-cqt"
    assert job.tenant_id == "long_chau"
    assert job.recording_id == "rec-1"
    assert job.auth_key == "cqt_portal"
    assert job.dynamic_params == {"from": "2026-05-01"}
    assert job.run_id == "run-1"


def test_build_job_temporal_nested_ctx():
    job = _build_recording_job(_ctx(direct=False), "cqt_portal", "rec-1", None)
    assert job.worker_id == "worker-cqt"
    assert job.tenant_id == "long_chau"
    assert job.dynamic_params == {}


def test_build_job_no_binding_fails_closed():
    with pytest.raises(RuntimeError, match="no bound fetch worker"):
        _build_recording_job(_ctx(binding=False), "cqt_portal", "rec-1", None)


def test_build_job_no_chain_fails_closed():
    with pytest.raises(RuntimeError, match="run chain"):
        _build_recording_job(_ctx(chain=None), "cqt_portal", "rec-1", None)


def test_build_job_no_recording_id_fails():
    with pytest.raises(RuntimeError, match="recording_id required"):
        _build_recording_job(_ctx(), "cqt_portal", "", None)


# ── fetch_via_recording (fake worker) ──────────────────────────────────────

class _FakeWorker:
    def __init__(self, result):
        self._result = result
        self.handled = None

    async def _handle(self, job):
        self.handled = job
        return self._result


@pytest.mark.asyncio
async def test_activity_returns_evidence_on_ok():
    fake = _FakeWorker({"ok": True, "mode": "recording", "evidence": {"screenshot_artifact_id": 7}})
    out = await fetch_via_recording(_ctx(), session_key="cqt_portal", recording_id="rec-1", _worker=fake)
    assert out["ok"] is True
    assert out["evidence"]["screenshot_artifact_id"] == 7
    # The job handed to the worker is a tenant-scoped browser_recording job.
    assert fake.handled.access_method == "browser_recording"
    assert fake.handled.worker_id == "worker-cqt"
    assert fake.handled.tenant_id == "long_chau"
    assert fake.handled.recording_id == "rec-1"


@pytest.mark.asyncio
async def test_activity_raises_on_worker_failure():
    fake = _FakeWorker({"ok": False, "error": "recording missing"})
    with pytest.raises(RuntimeError, match="recording replay failed"):
        await fetch_via_recording(_ctx(), session_key="cqt_portal", recording_id="rec-1", _worker=fake)
    # …but a plain replay failure stays a RuntimeError (retryable), not session-typed.
    from services.runtime.operations.base import SessionNotBoundError
    fake2 = _FakeWorker({"ok": False, "error": "recording missing"})
    with pytest.raises(RuntimeError) as ei:
        await fetch_via_recording(_ctx(), session_key="cqt_portal", recording_id="rec-1", _worker=fake2)
    assert not isinstance(ei.value, SessionNotBoundError)


@pytest.mark.asyncio
async def test_activity_session_unavailable_raises_typed_session_not_bound():
    """A "session unavailable" worker result (the worker's BOUND login session is
    missing/expired — browser_worker._handle's RuntimeSessionError branch) must surface
    as the TYPED SessionNotBoundError, not a bare RuntimeError. That (a) puts it in
    Temporal's non_retryable_error_types so the run fails in seconds instead of retry-
    storming, and (b) carries worker_id so the run page can offer a targeted bind-session
    CTA (the "không còn luồng gắn phiên" dead-end the user hit)."""
    from services.runtime.operations.base import SessionNotBoundError
    fake = _FakeWorker({"ok": False, "error": "session unavailable", "code": "SESSION_NOT_FOUND"})
    with pytest.raises(SessionNotBoundError, match="bound login session is unavailable") as ei:
        await fetch_via_recording(_ctx(), session_key="cqt_portal", recording_id="rec-1", _worker=fake)
    assert ei.value.worker_id == "worker-cqt"   # → bind dialog targets THIS step
    assert ei.value.recording_id == "rec-1"
    assert "worker 'worker-cqt'" in str(ei.value)  # skillIdFromReason can recover the id


def test_activity_is_registered():
    from services.runtime.activities import get
    assert get("fetch_via_recording") is fetch_via_recording


# ── date-range → date_from/date_to derivation (#89) ──────────────────────────

def test_build_job_derives_date_range_from_ctx():
    ctx = _ctx(direct=True)
    ctx["inputs"]["date_range"] = {"from": "01/05/2026", "to": "29/05/2026"}
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params == {"date_from": "01/05/2026", "date_to": "29/05/2026"}


def test_build_job_derives_date_range_temporal_nested():
    ctx = _ctx(direct=False)
    ctx["inputs"]["_inputs"]["date_range"] = {"from": "01/05/2026", "to": "29/05/2026"}
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params == {"date_from": "01/05/2026", "date_to": "29/05/2026"}


def test_build_job_explicit_params_win_over_ctx_range():
    ctx = _ctx(direct=True)
    ctx["inputs"]["date_range"] = {"from": "01/05/2026", "to": "29/05/2026"}
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", {"date_from": "15/05/2026"})
    assert job.dynamic_params["date_from"] == "15/05/2026"  # explicit wins
    assert job.dynamic_params["date_to"] == "29/05/2026"   # ctx fills the gap


def test_build_job_no_date_range_leaves_params_untouched():
    job = _build_recording_job(_ctx(direct=True), "cqt_portal", "rec-1", {"x": "1"})
    assert job.dynamic_params == {"x": "1"}


def test_build_job_non_dict_date_range_is_ignored():
    # A malformed date_range (wrong type) must not crash nor inject params.
    ctx = _ctx(direct=True)
    ctx["inputs"]["date_range"] = "2026-05-01..2026-05-29"
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params == {}


def test_build_job_empty_date_bounds_do_not_set_params():
    # Falsy from/to (empty strings) must not bind a param to an empty value.
    ctx = _ctx(direct=True)
    ctx["inputs"]["date_range"] = {"from": "", "to": ""}
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert "date_from" not in job.dynamic_params
    assert "date_to" not in job.dynamic_params


def test_build_job_partial_date_range_sets_only_present_bound():
    # Only `from` present → only date_from is derived; date_to stays unset.
    ctx = _ctx(direct=True)
    ctx["inputs"]["date_range"] = {"from": "01/05/2026"}
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params == {"date_from": "01/05/2026"}


# ── BUG #2: top-level run inputs (from_Date/to_Date) → dynamic_params ───────────
# RunNew now renders a field per {{runtime.<key>}} the recording binds and sends them
# as TOP-LEVEL run inputs. _build_recording_job must forward each scalar run input as
# a dynamic_param under its own key so the replay's _substitute resolves it.

def test_build_job_forwards_top_level_run_inputs_as_dynamic_params():
    ctx = _ctx(direct=True)
    ctx["inputs"]["from_Date"] = "01/05/2026"
    ctx["inputs"]["to_Date"] = "29/05/2026"
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params["from_Date"] == "01/05/2026"
    assert job.dynamic_params["to_Date"] == "29/05/2026"


def test_build_job_forwards_run_inputs_temporal_nested():
    ctx = _ctx(direct=False)
    ctx["inputs"]["_inputs"]["from_Date"] = "01/05/2026"
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params["from_Date"] == "01/05/2026"


def test_build_job_skips_reserved_and_nonscalar_inputs():
    ctx = _ctx(direct=True)
    ctx["inputs"]["from_Date"] = "01/05/2026"          # forwarded
    ctx["inputs"]["date_range"] = {"from": "x"}        # reserved (and a dict) → not a param key
    ctx["inputs"]["column_map"] = {"a": "b"}           # reserved dict
    ctx["inputs"]["live_mode"] = True                  # reserved bool
    ctx["inputs"]["cqt_files"] = ["/tmp/a.xlsx"]       # list → skipped
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params.get("from_Date") == "01/05/2026"
    for k in ("date_range", "column_map", "live_mode", "cqt_files",
              "_session_worker_map", "_run_chain"):
        assert k not in job.dynamic_params


def test_build_job_explicit_dynamic_params_win_over_run_inputs():
    ctx = _ctx(direct=True)
    ctx["inputs"]["from_Date"] = "01/05/2026"
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", {"from_Date": "15/05/2026"})
    assert job.dynamic_params["from_Date"] == "15/05/2026"  # explicit DSL value wins


def test_build_job_forwards_numeric_run_input_as_string():
    ctx = _ctx(direct=True)
    ctx["inputs"]["page_size"] = 50
    job = _build_recording_job(ctx, "cqt_portal", "rec-1", None)
    assert job.dynamic_params["page_size"] == "50"


# ── resolve_browser_recording_fetch_data (run-path wiring: replay → frame) ─────

def test_resolve_browser_recording_injects_downloaded_frame(monkeypatch):
    """A TAUGHT browser-recording fetch op replays, downloads, parses → fetch_data[op_id]."""
    import asyncio
    import pandas as pd
    from services.runtime.activities import recording_fetch as rf
    import services.runtime.specs.artifact_data as ad

    async def fake_replay(ctx, *, session_key, recording_id, **kw):
        assert session_key == "cqt_portal" and recording_id == "rec-real-1"
        # The REAL ``_handle`` shape: the EvidenceBundle (with its downloads) is nested
        # under "evidence" — NOT a top-level "downloads" key. A fake that flattened it
        # masked the run-path bug where the resolver read result["downloads"] (→ None).
        return {"ok": True, "mode": "recording",
                "evidence": {"downloads": [{"artifact_id": 42, "filename": "export.csv"}]}}

    df = pd.DataFrame([{"sku": "P001", "price": 100}])
    monkeypatch.setattr(rf, "fetch_via_recording", fake_replay)
    monkeypatch.setattr(ad, "load_download_frame", lambda store, **kw: df)

    spec = {"skill_id": "worker-cqt", "operations": [
        {"id": "op_src", "kind": "fetch",
         "params": {"source": "recording", "access_method": "browser_recording",
                    "recording_id": "rec-real-1"}}]}
    inputs = {"_session_worker_map": {"cqt_portal": "worker-cqt"}, "_run_chain": "long_chau"}
    out = asyncio.run(rf.resolve_browser_recording_fetch_data(
        spec, {}, run_id="run-1", task_id="op_src", inputs=inputs, store=object()))
    assert out["fetch_data"]["op_src"].equals(df)


def test_resolve_finds_binding_keys_nested_under_inputs(monkeypatch):
    """REGRESSION (run-path dead-wiring): on the Temporal prod engine the
    ``run_skill_spec`` activity receives the per-STEP resolved inputs, which do NOT
    carry the run-start binding keys (``_session_worker_map`` / ``_run_chain``). The
    workflow body threads the FULL run inputs under ``_inputs`` (parity with the
    generic activity branch). This test pins the activity-shape contract: the
    bound session MUST resolve from the nested ``_inputs`` map — otherwise a taught
    recording fails closed on every run and the feature is dead in prod."""
    import asyncio
    import pandas as pd
    from services.runtime.activities import recording_fetch as rf
    import services.runtime.specs.artifact_data as ad

    async def fake_replay(ctx, *, session_key, recording_id, **kw):
        assert session_key == "cqt_portal" and recording_id == "rec-real-1"
        # The REAL ``_handle`` shape: the EvidenceBundle (with its downloads) is nested
        # under "evidence" — NOT a top-level "downloads" key. A fake that flattened it
        # masked the run-path bug where the resolver read result["downloads"] (→ None).
        return {"ok": True, "mode": "recording",
                "evidence": {"downloads": [{"artifact_id": 42, "filename": "export.csv"}]}}

    df = pd.DataFrame([{"sku": "P001", "price": 100}])
    monkeypatch.setattr(rf, "fetch_via_recording", fake_replay)
    monkeypatch.setattr(ad, "load_download_frame", lambda store, **kw: df)

    spec = {"skill_id": "worker-cqt", "operations": [
        {"id": "op_src", "kind": "fetch",
         "params": {"source": "recording", "access_method": "browser_recording",
                    "recording_id": "rec-real-1"}}]}
    # The EXACT shape run_skill_spec passes after the workflow-body fix: the step's
    # data-flow wired inputs PLUS the full run inputs nested under _inputs.
    activity_inputs = {
        "src_file": "<upstream>",
        "_inputs": {"_session_worker_map": {"cqt_portal": "worker-cqt"},
                    "_run_chain": "long_chau"},
    }
    out = asyncio.run(rf.resolve_browser_recording_fetch_data(
        spec, {}, run_id="run-1", task_id="op_src", inputs=activity_inputs, store=object()))
    assert out["fetch_data"]["op_src"].equals(df)


def test_resolve_skips_pending_recording(monkeypatch):
    """A not-yet-taught (rec_pending_*) op must NOT replay — leaves fetch untouched."""
    import asyncio
    from services.runtime.activities import recording_fetch as rf
    called = []

    async def fake_replay(*a, **k):
        called.append(1)
        return {"ok": True, "mode": "recording", "evidence": {"downloads": []}}

    monkeypatch.setattr(rf, "fetch_via_recording", fake_replay)
    spec = {"skill_id": "a", "operations": [
        {"id": "op_src", "kind": "fetch",
         "params": {"source": "recording", "access_method": "browser_recording",
                    "recording_id": "rec_pending_a"}}]}
    out = asyncio.run(rf.resolve_browser_recording_fetch_data(
        spec, {}, run_id="r", task_id="op_src",
        inputs={"_session_worker_map": {"s": "a"}}, store=object()))
    assert not called and out.get("fetch_data", {}) == {}


def test_resolve_raises_without_bound_session():
    """A taught op with no bound login session fails closed (no silent empty frame)."""
    import asyncio
    import pytest as _pt
    from services.runtime.activities import recording_fetch as rf
    spec = {"skill_id": "a", "operations": [
        {"id": "op_src", "kind": "fetch",
         "params": {"source": "recording", "access_method": "browser_recording",
                    "recording_id": "rec-real-1"}}]}
    # Now a typed SessionNotBoundError (⊂ OperationError) so the run fails fast
    # (non_retryable) instead of retry-storming for minutes — and it carries the failing
    # worker + recording for the targeted re-bind CTA.
    from services.runtime.operations.base import SessionNotBoundError
    with _pt.raises(SessionNotBoundError, match="no bound") as ei:
        asyncio.run(rf.resolve_browser_recording_fetch_data(
            spec, {}, run_id="r", task_id="op_src",
            inputs={"_session_worker_map": {}}, store=object()))
    assert ei.value.worker_id == "a"
    assert ei.value.recording_id == "rec-real-1"


def test_resolve_reads_downloads_from_evidence_not_toplevel(monkeypatch):
    """REGRESSION (live run-path bug): ``_handle`` returns the downloaded files under
    ``result['evidence']['downloads']`` (the EvidenceBundle), NOT a top-level
    ``result['downloads']``. The resolver previously read the top-level key, so a
    replay that ACTUALLY downloaded a file resolved to [] → raised 'downloaded no
    file' and every taught recording failed live. Pin both: (a) a top-level
    ``downloads`` is IGNORED, and (b) ``evidence.downloads`` is what's consumed."""
    import asyncio
    import pandas as pd
    from services.runtime.activities import recording_fetch as rf
    import services.runtime.specs.artifact_data as ad

    df = pd.DataFrame([{"sku": "P001", "price": 100}])
    captured = {}

    async def fake_replay(ctx, *, session_key, recording_id, **kw):
        # A top-level "downloads" that should be IGNORED, and the REAL nested one.
        return {"ok": True, "mode": "recording", "downloads": [{"artifact_id": 999}],
                "evidence": {"downloads": [{"artifact_id": 42, "filename": "export.csv"}]}}

    def fake_load(store, **kw):
        captured.update(kw)  # prove we loaded the EVIDENCE artifact (42), not 999
        return df

    monkeypatch.setattr(rf, "fetch_via_recording", fake_replay)
    monkeypatch.setattr(ad, "load_download_frame", fake_load)
    spec = {"skill_id": "a", "operations": [
        {"id": "op_src", "kind": "fetch",
         "params": {"source": "recording", "access_method": "browser_recording",
                    "recording_id": "rec-real-1"}}]}
    out = asyncio.run(rf.resolve_browser_recording_fetch_data(
        spec, {}, run_id="r", task_id="op_src",
        inputs={"_session_worker_map": {"s": "a"}, "_run_chain": "fptshop"}, store=object()))
    assert out["fetch_data"]["op_src"].equals(df)
    assert captured.get("artifact_id") == 42, "must consume evidence.downloads, not top-level"


def test_resolve_raises_when_evidence_has_no_download(monkeypatch):
    """A taught op whose replay returns an EMPTY ``evidence.downloads`` fails closed
    ('downloaded no file') — never a silent empty frame."""
    import asyncio
    import pytest as _pt
    from services.runtime.activities import recording_fetch as rf

    async def fake_replay(ctx, *, session_key, recording_id, **kw):
        return {"ok": True, "mode": "recording", "evidence": {"downloads": []}}

    monkeypatch.setattr(rf, "fetch_via_recording", fake_replay)
    spec = {"skill_id": "a", "operations": [
        {"id": "op_src", "kind": "fetch",
         "params": {"source": "recording", "access_method": "browser_recording",
                    "recording_id": "rec-real-1"}}]}
    with _pt.raises(RuntimeError, match="downloaded no file"):
        asyncio.run(rf.resolve_browser_recording_fetch_data(
            spec, {}, run_id="r", task_id="op_src",
            inputs={"_session_worker_map": {"s": "a"}, "_run_chain": "fptshop"}, store=object()))


# ── workflow-body → run_skill_spec dispatch threads the run-start binding keys ──

def test_ai_generated_branch_threads_inputs_into_run_skill_spec():
    """SOURCE forcing-function (no Temporal server needed): the ``ai_generated``
    branch of ``RunWorkflow.run`` MUST thread the full run inputs under ``_inputs``
    in the ``run_skill_spec`` activity payload — otherwise the activity's
    browser-recording run-path wiring cannot see ``_session_worker_map`` /
    ``_run_chain`` (which live ONLY in the run-level inputs) and every taught
    recording fails closed. Pin the literal so a future edit can't silently drop it.
    """
    import inspect
    from services.runtime.workflow import RunWorkflow

    # MR-N moved the per-type dispatch from the run() loop into _execute_step.
    src = inspect.getsource(RunWorkflow._execute_step)
    # Scope to the ai_generated dispatch block (between its `resolved = _resolve(...)`
    # and the `run_skill_spec` execute_activity) so an identical _inputs line in
    # ANOTHER branch (on_approve / generic) can't satisfy this assertion by accident.
    # Indentation-robust marker: the activity-name arg of the execute_activity call.
    marker = '"run_skill_spec",'
    assert marker in src, "run_skill_spec dispatch not found — workflow body changed"
    block = src[:src.index(marker)]
    # The nearest preceding `resolved = _resolve(...)` opens the ai_generated block.
    ai_block = block[block.rindex("resolved = _resolve("):]
    assert 'resolved.setdefault("_inputs", inputs)' in ai_block, (
        "ai_generated branch no longer threads run inputs under _inputs before the "
        "run_skill_spec dispatch — the browser-recording run-path wiring will lose "
        "_session_worker_map/_run_chain and every taught recording fails closed")


@pytest.fixture(scope="module")
def time_skipping_temporal():
    """TD-0202: decide ONCE per module whether the time-skipping Temporal test server
    can start (it is a downloaded binary — absent offline). Unavailable ⇒ the dependent
    test is skipped at SETUP with the reason; available ⇒ the test body may not skip,
    so a server that starts here but fails inside the test fails loudly."""
    import asyncio

    from temporalio.testing import WorkflowEnvironment

    async def _probe() -> None:
        env = await WorkflowEnvironment.start_time_skipping()
        await env.shutdown()

    try:
        asyncio.run(_probe())
    except Exception as exc:  # noqa: BLE001 — any start failure = server unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")


@pytest.mark.asyncio
async def test_run_skill_spec_receives_binding_keys_under_inputs(time_skipping_temporal):
    """BEHAVIORAL forcing-function: drive the REAL ``RunWorkflow`` with a one-step
    ``ai_generated`` workflow on a time-skipping Temporal env, stub the
    ``run_skill_spec`` activity to CAPTURE its payload, and assert the run-start
    binding keys reached it under ``inputs._inputs``. This is the end-to-end proof
    that a TAUGHT browser recording can resolve its bound session on the prod
    engine (the bug: the activity used to get only the per-step resolved inputs)."""
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker
    from services.runtime.workflow import RunWorkflow

    captured: dict = {}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": [{
            "id": "worker_node", "type": "ai_generated", "title": "Worker",
            "inputs": {"src": "${some_upstream}"},
            "config": {"skill_spec": {"skill_id": "worker-cqt",
                                      "operations": [], "inputs": [], "outputs": []}},
        }]}

    @activity.defn(name="run_skill_spec")
    async def _run_skill_spec(payload: dict) -> dict:
        captured["payload"] = payload
        return {"ok": True}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None) -> dict:
        return {"run_id": run_id, "status": status}

    env = await WorkflowEnvironment.start_time_skipping()  # availability: fixture

    # The run-level inputs the API injects at start_run (the binding keys live HERE).
    run_inputs = {
        "some_upstream": "x",
        "_session_worker_map": {"cqt_portal": "worker-cqt"},
        "_run_chain": "long_chau",
    }
    async with env:
        async with Worker(
            env.client, task_queue="agentos-default", workflows=[RunWorkflow],
            activities=[_load, _run_skill_spec, _srs],
        ):
            await env.client.execute_workflow(
                RunWorkflow.run, args=["run-bind-1", "wf-bind-1", run_inputs],
                id="run-bind-1", task_queue="agentos-default",
            )

    payload = captured.get("payload")
    assert payload is not None, "run_skill_spec was never dispatched"
    nested = payload["inputs"].get("_inputs") or {}
    assert nested.get("_session_worker_map") == {"cqt_portal": "worker-cqt"}, payload
    assert nested.get("_run_chain") == "long_chau", payload


def test_no_test_body_skips_mid_test():
    """TD-0202 guard: availability is decided by a fixture at setup; a ``pytest.skip``
    inside a test body would let a half-run test report as skipped instead of red."""
    import ast
    import pathlib

    tree = ast.parse(pathlib.Path(__file__).read_text(encoding="utf-8"))
    offenders = [
        fn.name for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("test_")
        for node in ast.walk(fn)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "skip" and getattr(node.func.value, "id", "") == "pytest"
    ]
    assert offenders == []
