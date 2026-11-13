"""BYOT O-5 (second half) — a missing login PARKS the shift, and a login RESUMES it.

Spec: ``docs/specs/v3-teach-byot.html`` O-5 — *"thiếu phiên ⇒ ca làm dừng, báo người
đó đăng nhập (Portal/Cowork), đăng nhập xong chạy tiếp"*; Design: *"trạng thái
``awaiting_login`` (degrade-to-resolvable), thông báo Portal + Cowork, tiếp tục bằng
signal"*. ``test_tb_byot_awaiting_login`` already covers the REFUSAL (never another
person's session); this file covers everything after it.

The E2E scenario it decomposes (A logs in, B runs, B is asked to log in, B logs in,
the shift continues) is asserted hop by hop:

    park (inbox task + awaiting_login status)
      → the workflow waits on the signal key
      → B's capture clears ONLY B's wait (A's login does nothing)
      → the frontier re-runs ONLY the unfinished steps  ← "chạy tiếp TỪ bước đó"

Red when reverted (each proves a specific regression):
  * drop ``awaiting_login`` from the vocabulary/migration → the park write violates
    ``chk_runs_status`` and ``test_park_sets_resolvable_status`` fails;
  * widen the wait lookup past (tenant, assignee, source_system) →
    ``test_only_the_named_person_clears_the_wait`` fails;
  * resume the whole run instead of the unfinished steps →
    ``test_resume_reruns_only_unfinished_steps`` fails;
  * match the failure by message instead of type →
    ``test_awaiting_login_is_detected_by_type_across_the_boundary`` fails;
  * drop the park/park-idempotency → the duplicate-task assertions fail.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import session_resume
from services.runtime.migrations import run_awaiting_login
from services.runtime.session_runner_gate import AWAITING_LOGIN_TYPE

_ALICE = "finance.lead"
_BOB = "finance.operator"
_TENANT = "fptshop"
_PORTAL = "report_frt"
_LOGIN_URL = "https://report.frt.vn/login"


# ── fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def parked(pg_store, pg_conn):
    """A real PG store with the O-5 schema applied + one running run row.

    The migration is applied here (not assumed) because its registry wiring is the
    orchestrator's INTEGRATION REQUEST — applying it explicitly keeps this test
    honest about what it depends on, and it is idempotent.
    """
    run_awaiting_login.apply_postgres(pg_conn)
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) "
                          "VALUES (?, ?, ?, 'published')", ("wf_o5", _TENANT, "Đối soát"))
        pg_store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, "
                          "initiator) VALUES (?, ?, ?, 'running', ?)",
                       ("run_o5", _TENANT, "wf_o5", _BOB))
    return pg_store


def _park(store, **over):
    kwargs = dict(run_id="run_o5", tenant_id=_TENANT, step_id="fetch_mb",
                  on_behalf_of=_BOB, source_system=_PORTAL, target_url=_LOGIN_URL,
                  session_key="sess_bob", worker_id="wk_fetch", message="cần đăng nhập")
    kwargs.update(over)
    return asyncio.run(session_resume.park_login_wait(store, **kwargs))


def _tasks(store, run_id="run_o5"):
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT id, task_type, title, status, assignee, source_system, step_id "
               "FROM human_tasks WHERE run_id=? ORDER BY created_at", (run_id,))
    return [dict(r) for r in rows]


# ── park: the notice + the resolvable status ────────────────────────────────

def test_park_sets_resolvable_status(parked):
    """The shift parks in ``awaiting_login`` — a NON-terminal status, so it can still
    go back to running. Red when the status is dropped from the vocabulary (the write
    then violates ``chk_runs_status``) or swapped for ``degraded``/``failed``, both of
    which ``Store.set_run_status`` treats as terminal and would wedge the row."""
    task_id = _park(parked)
    assert task_id
    assert parked.get_run("run_o5")["status"] == session_resume.AWAITING_LOGIN_STATUS
    # Still resolvable: the resumed shift can be marked running again.
    parked.set_run_status("run_o5", "running")
    assert parked.get_run("run_o5")["status"] == "running"


def test_park_writes_one_actionable_inbox_task(parked):
    """One task in the EXISTING human inbox, naming the portal and the person who can
    clear it — that is what Portal's work inbox and Cowork both read."""
    _park(parked)
    tasks = _tasks(parked)
    assert len(tasks) == 1
    task = tasks[0]
    assert task["task_type"] == session_resume.LOGIN_TASK_TYPE
    assert _PORTAL in task["title"] and task["title"].startswith("Cần đăng nhập")
    assert task["assignee"] == _BOB          # only B can clear it
    assert task["source_system"] == _PORTAL  # which portal to log in to
    assert task["step_id"] == "fetch_mb"     # where to resume
    assert task["status"] == "pending"


def test_park_is_idempotent_per_step(parked):
    """A Temporal activity retry of the same step must not pile up identical notices.
    Red when the pending-task lookup is removed."""
    first = _park(parked)
    second = _park(parked)
    assert first == second
    assert len(_tasks(parked)) == 1


def test_park_without_a_run_is_a_no_op(parked):
    """A direct unit call of the activity (no run id) cannot park — and must not
    invent one. The caller's raise then stays today's plain failure."""
    assert _park(parked, run_id="") is None
    assert _tasks(parked) == []


# ── the wait is scoped to the person who must act ──────────────────────────

def test_only_the_named_person_clears_the_wait(parked):
    """BYOT restated on the resume side: A logging in must NOT resume a shift that
    needs B's session. Red the moment the lookup drops assignee/tenant/system."""
    _park(parked)
    assert session_resume.pending_login_waits(
        parked, tenant_id=_TENANT, assignee=_ALICE, source_system=_PORTAL) == []
    assert session_resume.pending_login_waits(
        parked, tenant_id="longchau", assignee=_BOB, source_system=_PORTAL) == []
    assert session_resume.pending_login_waits(
        parked, tenant_id=_TENANT, assignee=_BOB, source_system="other_portal") == []
    mine = session_resume.pending_login_waits(
        parked, tenant_id=_TENANT, assignee=_BOB, source_system=_PORTAL)
    assert [w["run_id"] for w in mine] == ["run_o5"]


def test_resolve_login_wait_unparks_once(parked):
    """Clearing a wait completes the inbox task AND un-parks the run; a second call
    (two captures racing) reports False instead of double-resuming."""
    task_id = _park(parked)
    first = asyncio.run(session_resume.resolve_login_wait(
        parked, task_id, run_id="run_o5", resolved_by=_BOB, session_key="sess_bob"))
    assert first is True
    assert parked.get_run("run_o5")["status"] == "running"
    assert _tasks(parked)[0]["status"] == "completed"
    again = asyncio.run(session_resume.resolve_login_wait(
        parked, task_id, run_id="run_o5", resolved_by=_BOB))
    assert again is False


# ── the failure type survives the Temporal boundary ────────────────────────

class _ApplicationErrorLike(Exception):
    """What the workflow body actually sees: the SDK keeps only the type NAME."""

    def __init__(self, message: str, type_: str) -> None:
        super().__init__(message)
        self.type = type_


def test_awaiting_login_is_detected_by_type_across_the_boundary():
    """The workflow must recognise the park-worthy failure from the type name alone
    (``ApplicationError.type`` is all Temporal preserves), and must NOT treat other
    session failures as resolvable. Red when the check goes back to a message match."""
    from services.runtime.operations.base import AwaitingLoginError, SessionNotBoundError

    assert type(AwaitingLoginError("x")).__name__ == AWAITING_LOGIN_TYPE
    assert session_resume.is_awaiting_login_failure(AwaitingLoginError("x"))
    # The real wire shape: ActivityError → ApplicationError(type=...) via __cause__.
    wrapped = RuntimeError("Activity task failed")
    wrapped.__cause__ = _ApplicationErrorLike("no session", AWAITING_LOGIN_TYPE)
    assert session_resume.is_awaiting_login_failure(wrapped)
    # NOT resolvable: a genuinely unbound session, or any other error.
    assert not session_resume.is_awaiting_login_failure(SessionNotBoundError("unbound"))
    assert not session_resume.is_awaiting_login_failure(RuntimeError("selector gone"))


def test_login_key_cannot_collide_with_an_approval(parked):
    """The resume signal rides the existing ``approve`` channel, so its key must live
    in a namespace an approval id can never enter."""
    key = session_resume.login_wait_key("run_o5")
    assert key == "login:run_o5"
    assert key.startswith(session_resume.LOGIN_WAIT_PREFIX)
    payload = session_resume.login_signal_payload("run_o5", resolved_by=_BOB)
    assert payload["approval_id"] == key and payload["terminal"] is True


# ── the identity actually reaches the wire ─────────────────────────────────

def test_session_read_threads_the_runner_identity():
    """The session read must CARRY the person the run acts for.

    This is the contract wave 1 introduced (``fetch_session(..., on_behalf_of)``) and
    nothing pinned it: drop the argument and the API would fall back to "whatever is
    bound" — the exact vulnerability O-5 closes — while every other test still passed.
    Red when the identity stops being threaded.
    """
    from unittest.mock import patch

    from services.runtime.activities.live_fetch import _read_session_state

    ctx = {
        "run_id": "run_o5",
        "inputs": {
            "initiator": _BOB,
            "_session_worker_map": {"sess_bob": "wk_fetch"},
            "_run_chain": _TENANT,
        },
    }
    with patch("services.runtime.runtime_session_client.fetch_session",
               return_value={"session": {"cookies": []}}) as fs:
        asyncio.run(_read_session_state(ctx, "sess_bob"))
    fs.assert_called_once_with("sess_bob", "wk_fetch", _TENANT, _BOB)


# ── the API hook: who gets resumed, and what survives a failure ────────────

def test_capture_hook_resumes_only_this_persons_shifts(parked, monkeypatch):
    """The ``POST /sessions/{id}/capture`` hook (``routes_sessions_resume``): B's login
    clears B's wait and signals B's run; A's login clears nothing.

    The 2-line Temporal transport is stubbed here (the real client is exercised by the
    kind E2E) so this test needs no API app boot — deliberate, because the DB-side
    scoping is the part that must never widen.
    """
    from services.api import routes_sessions_resume as hook

    signalled: list[tuple[str, str]] = []

    async def fake_signal(run_id, *, payload):
        signalled.append((run_id, payload["approval_id"]))

    monkeypatch.setattr(hook, "_signal_run_login_ready", fake_signal)
    _park(parked)

    # A logs in to the same portal → nothing of B's is touched.
    assert asyncio.run(hook.resume_shifts_awaiting_login(
        parked, tenant_id=_TENANT, actor=_ALICE, source_system=_PORTAL,
        session_key="sess_alice")) == []
    assert parked.get_run("run_o5")["status"] == session_resume.AWAITING_LOGIN_STATUS
    assert signalled == []

    # B logs in → B's wait clears, B's run is signalled on the namespaced key.
    assert asyncio.run(hook.resume_shifts_awaiting_login(
        parked, tenant_id=_TENANT, actor=_BOB, source_system=_PORTAL,
        session_key="sess_bob")) == ["run_o5"]
    assert parked.get_run("run_o5")["status"] == "running"
    assert signalled == [("run_o5", session_resume.login_wait_key("run_o5"))]

    # Idempotent: a second capture finds no pending wait and signals nothing more.
    assert asyncio.run(hook.resume_shifts_awaiting_login(
        parked, tenant_id=_TENANT, actor=_BOB, source_system=_PORTAL,
        session_key="sess_bob")) == []
    assert len(signalled) == 1


def test_capture_hook_never_fails_the_login(parked, monkeypatch):
    """A broken signal must not fail the capture — the person DID log in, and losing
    that would be worse than leaving the shift parked (still resolvable)."""
    from services.api import routes_sessions_resume as hook

    async def boom(run_id, *, payload):
        raise RuntimeError("temporal down")

    monkeypatch.setattr(hook, "_signal_run_login_ready", boom)
    _park(parked)
    assert asyncio.run(hook.resume_shifts_awaiting_login(
        parked, tenant_id=_TENANT, actor=_BOB, source_system=_PORTAL,
        session_key="sess_bob")) == []


# ── resume: the frontier re-runs ONLY what never finished ──────────────────

class _FakeWorkflowSdk:
    """Minimal stand-in for ``temporalio.workflow`` inside the wrapper.

    The real SDK's ``wait_condition``/``logger`` require a workflow event loop (they
    raise ``_NotInWorkflowEventLoopError`` outside one), so the deterministic logic is
    asserted here and the REAL loop is exercised by the kind E2E (handoff §5).
    """

    def __init__(self, on_wait) -> None:
        self._on_wait = on_wait
        self.waits = 0
        self.logger = __import__("logging").getLogger("test.fake.workflow")

    async def wait_condition(self, predicate, timeout=None):
        self.waits += 1
        await self._on_wait(self, predicate, timeout)


class _FakeRun:
    """A workflow double exposing exactly what the wrapper touches: the shared signal
    counter and ``_run_frontier``. ``plan`` lists one behaviour per frontier call."""

    def __init__(self, plan) -> None:
        self._signal_seq: dict[str, int] = {}
        self._plan = list(plan)
        self.calls: list[list[str]] = []

    async def _run_frontier(self, steps, vars_, outputs, **kw):
        self.calls.append([s["id"] for s in steps])
        behaviour = self._plan.pop(0)
        return behaviour(steps, vars_, outputs)


def _run_wrapper(monkeypatch, fake_run, fake_sdk, steps, outputs=None):
    import temporalio

    monkeypatch.setattr(temporalio, "workflow", fake_sdk, raising=False)
    outputs = {} if outputs is None else outputs
    return asyncio.run(
        session_resume.frontier_with_login_waits(
            fake_run, steps, {}, outputs, run_id="run_o5"))


def _steps(*ids):
    return [{"id": i} for i in ids]


def test_resume_reruns_only_unfinished_steps(monkeypatch):
    """THE outcome: step A finished, step B parked. After the login the frontier is
    re-entered with ONLY B (and C, which never ran) — the shift continues FROM THAT
    STEP instead of re-running the whole thing. Red when the pruning is removed."""
    from services.runtime.operations.base import AwaitingLoginError

    def park_on_b(steps, vars_, outputs):
        outputs["a"] = {"ok": True}          # A completed before B failed
        raise AwaitingLoginError("B needs a login")

    def finish(steps, vars_, outputs):
        for s in steps:
            outputs[s["id"]] = {"ok": True}
        return "done"

    fake_run = _FakeRun([park_on_b, finish])

    async def login_arrives(sdk, predicate, timeout):
        # The capture's signal lands on the shared counter, exactly like `approve`.
        fake_run._signal_seq[session_resume.login_wait_key("run_o5")] = 1
        assert predicate() is True

    sdk = _FakeWorkflowSdk(login_arrives)
    assert _run_wrapper(monkeypatch, fake_run, sdk, _steps("a", "b", "c")) == "done"
    assert sdk.waits == 1
    assert fake_run.calls == [["a", "b", "c"], ["b", "c"]]


def test_no_wait_when_nothing_parks(monkeypatch):
    """A healthy run issues no wait and no extra frontier call — the wrapper is
    transparent, which is also why it needs no ``workflow.patched`` gate."""
    fake_run = _FakeRun([lambda steps, vars_, outputs: "done"])
    sdk = _FakeWorkflowSdk(lambda *a: asyncio.sleep(0))
    assert _run_wrapper(monkeypatch, fake_run, sdk, _steps("a")) == "done"
    assert sdk.waits == 0 and fake_run.calls == [["a"]]


def test_other_failures_still_fail_the_run(monkeypatch):
    """Only ``awaiting_login`` parks. Everything else propagates — no swallowing, no
    retry loop around unrelated bugs."""
    def boom(steps, vars_, outputs):
        raise RuntimeError("selector not found")

    fake_run = _FakeRun([boom])
    sdk = _FakeWorkflowSdk(lambda *a: asyncio.sleep(0))
    with pytest.raises(RuntimeError, match="selector not found"):
        _run_wrapper(monkeypatch, fake_run, sdk, _steps("a"))
    assert sdk.waits == 0


def test_login_waits_are_bounded(monkeypatch):
    """If the person keeps not fixing it (wrong portal), the shift fails for real
    instead of parking forever. Red when the MAX_LOGIN_WAITS bound is removed."""
    from services.runtime.operations.base import AwaitingLoginError

    def always_park(steps, vars_, outputs):
        raise AwaitingLoginError("still no session")

    fake_run = _FakeRun([always_park] * (session_resume.MAX_LOGIN_WAITS + 1))

    async def login_arrives(sdk, predicate, timeout):
        key = session_resume.login_wait_key("run_o5")
        fake_run._signal_seq[key] = fake_run._signal_seq.get(key, 0) + 1

    sdk = _FakeWorkflowSdk(login_arrives)
    with pytest.raises(AwaitingLoginError):
        _run_wrapper(monkeypatch, fake_run, sdk, _steps("a"))
    assert sdk.waits == session_resume.MAX_LOGIN_WAITS


def test_wait_timeout_fails_with_the_original_cause(monkeypatch):
    """Nobody logged in within the window ⇒ the run fails with the ORIGINAL
    awaiting_login cause (so the run page still says what to do), not with an opaque
    timeout. The bound also keeps the wait inside the 4h stale-run reaper."""
    from services.runtime.operations.base import AwaitingLoginError

    def always_park(steps, vars_, outputs):
        raise AwaitingLoginError("B needs a login")

    fake_run = _FakeRun([always_park])

    async def never(sdk, predicate, timeout):
        assert timeout == session_resume.LOGIN_WAIT_TIMEOUT
        raise TimeoutError("wait_condition timed out")

    sdk = _FakeWorkflowSdk(never)
    with pytest.raises(AwaitingLoginError, match="B needs a login"):
        _run_wrapper(monkeypatch, fake_run, sdk, _steps("a"))
    assert session_resume.LOGIN_WAIT_TIMEOUT.total_seconds() < 4 * 3600


def test_wrapper_matches_the_real_frontier_signature():
    """Boundary (§8.5): the wrapper is spliced into ``workflow.py`` by an INTEGRATION
    REQUEST this slice cannot apply, so the contract is pinned HERE instead — the
    wrapper must accept exactly what the call site passes and forward exactly what
    ``RunWorkflow._run_frontier`` accepts. Red if either side's parameters change.
    """
    import inspect

    from services.runtime.workflow import RunWorkflow

    # What the IR's call site passes (keyword args), per docs/_handoff §4 IR-1.
    passed = {"run_id", "inputs", "guard", "fail_loud_refs", "route_fetch",
              "fetch_task_queue", "parallel_enabled"}
    frontier = inspect.signature(RunWorkflow._run_frontier).parameters
    assert passed <= set(frontier), f"frontier lost params: {passed - set(frontier)}"
    # Positional contract: (steps, vars_, outputs) in that order on both sides.
    positional = [n for n, p in frontier.items()
                  if p.kind is p.POSITIONAL_OR_KEYWORD and n != "self"]
    assert positional[:3] == ["steps", "vars_", "outputs"]
    wrapper = inspect.signature(session_resume.frontier_with_login_waits).parameters
    assert [n for n in wrapper][:4] == ["wf", "steps", "vars_", "outputs"]
    assert any(p.kind is p.VAR_KEYWORD for p in wrapper.values()), \
        "the wrapper must forward the frontier's keyword args verbatim"


# ── park context (both ctx shapes) ─────────────────────────────────────────

@pytest.mark.parametrize("ctx,run_id,tenant,step", [
    ({"run_id": "r1", "tenant_id": "t1", "task_id": "s1", "inputs": {}}, "r1", "t1", "s1"),
    ({"inputs": {"run_id": "r2", "chain": "t2"}, "task_id": "s2"}, "r2", "t2", "s2"),
    ({"inputs": {"_inputs": {"run_id": "r3", "chain": "t3"}}}, "r3", "t3", None),
    ({}, "", "", None),
])
def test_park_context_reads_both_ctx_shapes(ctx, run_id, tenant, step):
    """One reader for the in-process and Temporal ctx shapes — the same traversal
    ``_resolve_run_chain``/``resolve_run_actor`` use, so a value reachable for the
    chain is reachable for the park."""
    got = session_resume.park_context(ctx)
    assert (got["run_id"], got["tenant_id"], got["step_id"]) == (run_id, tenant, step)
