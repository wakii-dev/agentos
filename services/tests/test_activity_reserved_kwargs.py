"""GitLab #2936: the dispatchers add engine plumbing (``_step_config``…) to an activity's kwargs.

An activity that does not declare such a key must not receive it. ``mail_send`` and
``mail_track_replies`` crashed with ``TypeError: … unexpected keyword argument '_step_config'``.
These tests run activities through the real dev ``Executor._run_step`` dispatcher, which builds
the kwargs the same way as the Temporal worker's direct-call path (both use ``activity_kwargs``).
"""
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from services.runtime import activities
from services.runtime.activities import RESERVED_INPUT_KEYS, activity_kwargs, mail_flows
from services.runtime.dsl import WorkflowDefinition, WorkflowStep
from services.runtime.executor import ExecutionContext, Executor

CONFIG = {"portal": "p"}


async def _without_config(ctx, *, value=None):
    return {"value": value}


async def _with_config(ctx, *, _step_config=None, value=None):
    return {"value": value, "config": _step_config}


async def _with_var_kwargs(ctx, **inputs):
    return {"keys": sorted(inputs)}


def _executor(tmp_path) -> Executor:
    executor = Executor(MagicMock(), tmp_path)
    executor._apply_risk_gate = lambda *a, **k: None  # the risk gate is not under test
    executor._insert_contribution = lambda *a, **k: None
    return executor


async def _dispatch(tmp_path, activity: str, inputs: dict, config: dict | None = None) -> dict:
    step = WorkflowStep(id="s1", type="activity", activity=activity, inputs=inputs,
                        config=config or {})
    wf = WorkflowDefinition(id="wf_reserved_kwargs", name="reserved kwargs", steps=[step])
    ctx = ExecutionContext(run_id="run-1", workspace=tmp_path, store=MagicMock(), inputs={},
                           vars={})
    return await _executor(tmp_path)._run_step(wf, step, ctx)


@pytest.fixture
def registered(monkeypatch):
    for name, fn in (("t_without_config", _without_config), ("t_with_config", _with_config),
                     ("t_var_kwargs", _with_var_kwargs)):
        monkeypatch.setitem(activities.REGISTRY, name, fn)


@pytest.mark.asyncio
async def test_activity_without_step_config_runs_when_dispatcher_adds_it(tmp_path, registered):
    out = await _dispatch(tmp_path, "t_without_config", {"value": 7}, CONFIG)
    assert out == {"value": 7}


@pytest.mark.asyncio
async def test_activity_declaring_step_config_still_receives_it(tmp_path, registered):
    out = await _dispatch(tmp_path, "t_with_config", {"value": 7}, CONFIG)
    assert out == {"value": 7, "config": CONFIG}


@pytest.mark.asyncio
async def test_activity_with_var_kwargs_receives_every_key_as_before(tmp_path, registered):
    out = await _dispatch(tmp_path, "t_var_kwargs", {"value": 7}, CONFIG)
    assert out == {"keys": ["_step_config", "value"]}


@pytest.mark.asyncio
async def test_unknown_input_still_fails_loud(tmp_path, registered):
    with pytest.raises(TypeError, match="surprise"):
        await _dispatch(tmp_path, "t_without_config", {"surprise": 1}, CONFIG)


def test_unreserved_underscore_key_is_never_dropped():
    assert activity_kwargs(_without_config, {"_mine": 1, "_step_config": {}}) == {"_mine": 1}


def test_reserved_keys_cover_the_step_io_private_keys():
    from services.api._runs_step_io import _PRIVATE_INPUT_KEYS

    assert {k for k in _PRIVATE_INPUT_KEYS if k.startswith("_")} <= RESERVED_INPUT_KEYS


# ── the two mail activities named in the incident, IO stubbed ────────────────────────────


class _Store:
    """Just enough of the Store for the claim read in ``send_mail`` and the empty scan."""

    fingerprint = None

    @contextmanager
    def _conn(self):
        yield None

    def _fetchone(self, conn, sql, params=()):
        if "INSERT INTO mail_sends" in sql:
            self.fingerprint = params[2]
            return {"request_id": params[1]}
        return {"input_hash": self.fingerprint,
                "result": {"request_id": "req-1", "status": "sent"}}

    def _fetchall(self, conn, sql, params=()):
        return []


@pytest.fixture
def mail_io(monkeypatch):
    monkeypatch.setattr(mail_flows, "_scope", lambda ctx: (_Store(), "fptshop", "run-1"))
    monkeypatch.setattr(mail_flows, "_run_row", lambda store, run_id: {})
    monkeypatch.setattr(mail_flows, "_require_human_approval", lambda *a, **k: None)


@pytest.mark.asyncio
async def test_mail_send_is_callable_through_the_dispatcher(tmp_path, mail_io):
    mail = {"request_id": "req-1", "subject": "s", "body_ref": "ref", "to": ["a@example.invalid"]}
    out = await _dispatch(tmp_path, "mail_send", {"mail": mail, "allowed_targets": []}, CONFIG)
    assert out == {"request_id": "req-1", "status": "sent"}


@pytest.mark.asyncio
async def test_mail_track_replies_is_callable_through_the_dispatcher(tmp_path, mail_io):
    out = await _dispatch(tmp_path, "mail_track_replies", {"allowed_targets": []}, CONFIG)
    assert out == {"scanned": 0, "delivered": 0}
