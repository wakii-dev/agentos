"""R-16 / AD-58 (spec ams-inc-08-1-aegis) — a declared input the run did not supply owns
its name in the run's variables from the start, so a same-named key in a step's result can
no longer take it.

Real failure (``run_cbd8c8c61a464c35``): optional input ``pl`` left empty, ``s00a`` returned
``pl: ["ICT1"]``, the flatten (``setdefault``) gave it the free name ``pl``, and
``${pl || s03b_conclusion.rows_mapped.0.pl}`` resolved to the list — the handoff target
refused it (``đầu vào 'pl' phải là string``).

Proven on:
  * the shared helper (``run_vars.seed_declared_inputs``);
  * the dev ``Executor`` (in-memory store double — no DB needed for this rule);
  * the REAL Temporal ``RunWorkflow`` body on a time-skipping ``WorkflowEnvironment``,
    on the ``depends_on`` frontier (``workflow_frontier``, the path of every new run;
    fan-in and chain) — skips if the test server binary is unavailable;
  * the replay gate: the seeding sits behind ``workflow.patched(DECLARED_INPUTS_PATCH)``.
"""
from __future__ import annotations

import asyncio
import contextlib
import inspect
from unittest.mock import patch

import pytest

from services.runtime.run_vars import DECLARED_INPUTS_PATCH, seed_declared_inputs

PL_REF = "${pl || lookup.rows_mapped.0.pl}"
DECLARED = [
    {"name": "ticket_key", "type": "string", "required": True},
    {"name": "pl", "type": "string", "required": False},
]


def _steps(shape: str) -> list[dict]:
    """``read`` returns a list under ``pl`` (the ticket's own field), ``lookup`` the table
    row, ``use`` reads ``${pl || <table>}`` — the shape of INC-08.1 s00a → s03d. ``shape``:
    ``linear`` (no ``depends_on``), ``fanin`` (``use`` after both), ``chain`` (one after
    another)."""
    steps = [
        {"id": "read", "type": "transform", "activity": "read_ticket", "inputs": {}},
        {"id": "lookup", "type": "transform", "activity": "lookup_table", "inputs": {}},
        {"id": "use", "type": "transform", "activity": "use_pl", "inputs": {"pl": PL_REF}},
    ]
    if shape == "fanin":
        steps[0]["depends_on"], steps[1]["depends_on"] = [], []
        steps[2]["depends_on"] = ["read", "lookup"]
    elif shape == "chain":
        steps[0]["depends_on"], steps[1]["depends_on"] = [], ["read"]
        steps[2]["depends_on"] = ["lookup"]
    return steps


def _result(activity: str, payload: dict, seen: dict) -> dict:
    if activity == "read_ticket":
        return {"pl": ["ICT1"], "key": "FADS-1"}
    if activity == "lookup_table":
        return {"rows_mapped": [{"pl": "ICT1"}]}
    seen["pl"] = payload.get("pl")
    return {"ok": True}


# ── helper ───────────────────────────────────────────────────────────────────

def test_seed_adds_unsupplied_declared_inputs_with_default_else_none():
    declared = DECLARED + [{"name": "mode", "type": "string", "default": "auto"}]
    out = seed_declared_inputs({"ticket_key": "FADS-1", "run_id": "r1"}, declared)
    assert out == {"ticket_key": "FADS-1", "run_id": "r1", "pl": None, "mode": "auto"}


def test_seed_supplied_and_engine_keys_win_and_undeclared_untouched():
    vars_ = {"pl": "X", "run_id": "r1", "extra": 1}
    seed_declared_inputs(vars_, DECLARED + [{"name": "run_id", "type": "string",
                                             "default": "nope"}])
    assert vars_ == {"pl": "X", "run_id": "r1", "extra": 1, "ticket_key": None}


def test_seed_supplied_none_is_kept_and_bad_declarations_skipped():
    vars_ = {"pl": None}
    seed_declared_inputs(vars_, [{"name": "pl", "default": "D"}, {"type": "string"},
                                 {"name": ""}, "pl", None])
    assert vars_ == {"pl": None}
    assert seed_declared_inputs({}, None) == {} and seed_declared_inputs({}, {"a": 1}) == {}


def test_seed_reads_dsl_models_and_copies_the_default():
    from services.runtime.dsl import WorkflowInput

    default = {"codes": ["A"]}
    vars_ = seed_declared_inputs({}, [WorkflowInput(name="cfg", type="object",
                                                    default=default)])
    assert vars_ == {"cfg": {"codes": ["A"]}}
    vars_["cfg"]["codes"].append("B")
    assert default == {"codes": ["A"]}  # the definition is never mutated via the run


# ── dev executor ─────────────────────────────────────────────────────────────

class _MemStore:
    """The few ``Store`` calls a plain transform run makes — no DB for this rule."""

    def __init__(self) -> None:
        self.runs: dict[str, dict] = {}

    def create_run(self, **kw) -> str:
        run_id = f"run_{len(self.runs) + 1}"
        self.runs[run_id] = {"run_id": run_id, "status": "running", **kw}
        return run_id

    def set_run_status(self, run_id, status, outputs=None, error=None, **_kw) -> None:
        self.runs[run_id].update(status=status, outputs=outputs, error=error)

    def get_run(self, run_id):
        return self.runs.get(run_id)

    def step_started(self, run_id, step_id, step_type) -> int:
        return 1

    def step_finished(self, *a, **kw) -> None:
        return None

    @contextlib.contextmanager
    def _conn(self):
        yield None

    def _exec(self, *a, **kw) -> None:
        return None

    def _now(self) -> str:
        return "2026-11-12T00:00:00Z"


def _run_executor(tmp_path, inputs: dict, *, shape: str) -> tuple[dict, dict]:
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor

    wf = WorkflowDefinition(id="wf_r16", name="r16", version="1", inputs=DECLARED,
                            steps=_steps(shape))
    store, seen = _MemStore(), {}

    def _activity(name):
        async def _fn(ctx, **kwargs):
            return _result(name, kwargs, seen)
        return _fn

    with patch("services.runtime.executor.get_activity", side_effect=_activity):
        run_id = asyncio.run(Executor(store, tmp_path).run_sync(wf, inputs, initiator="t"))
    return store.get_run(run_id), seen


@pytest.mark.parametrize("shape", ["linear", "fanin"])
def test_executor_unsupplied_input_keeps_its_name(tmp_path, shape):
    run, seen = _run_executor(tmp_path, {"ticket_key": "FADS-1"}, shape=shape)
    assert run["status"] == "succeeded", run
    assert seen["pl"] == "ICT1"  # not the ['ICT1'] list of the read step
    assert run["inputs"] == {"ticket_key": "FADS-1"}  # persisted inputs unchanged


@pytest.mark.parametrize("shape", ["linear", "fanin"])
def test_executor_supplied_input_wins(tmp_path, shape):
    run, seen = _run_executor(tmp_path, {"ticket_key": "FADS-1", "pl": "X"}, shape=shape)
    assert run["status"] == "succeeded", run
    assert seen["pl"] == "X"


# ── Temporal RunWorkflow (a new run always takes the depends_on frontier) ─────
# Without ``depends_on`` every step is ready at once on the frontier, so ``use`` would
# run beside ``read`` — the shapes below give it its producers first.

async def _run_temporal(inputs: dict, *, shape: str, tag: str) -> dict:
    from temporalio import activity
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")
    seen: dict = {}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "inputs": DECLARED, "steps": _steps(shape)}

    def _act(name):
        @activity.defn(name=name)
        async def _fn(payload: dict) -> dict:
            return _result(name, payload, seen)
        return _fn

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        seen.setdefault("statuses", []).append((status, error))
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")
    async with env:
        async with Worker(env.client, task_queue=f"tq-{tag}", workflows=[RunWorkflow],
                          activities=[_load, _act("read_ticket"), _act("lookup_table"),
                                      _act("use_pl"), _srs]):
            await env.client.execute_workflow(RunWorkflow.run, args=[tag, "wf_r16", inputs],
                                              id=tag, task_queue=f"tq-{tag}")
    return seen


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ["fanin", "chain"])
async def test_temporal_unsupplied_input_keeps_its_name(shape):
    seen = await _run_temporal({"ticket_key": "FADS-1"}, shape=shape, tag=f"r16-absent-{shape}")
    assert seen["pl"] == "ICT1", seen
    assert seen["statuses"][-1][0] == "succeeded", seen


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ["fanin", "chain"])
async def test_temporal_supplied_input_wins(shape):
    seen = await _run_temporal({"ticket_key": "FADS-1", "pl": "X"}, shape=shape,
                               tag=f"r16-given-{shape}")
    assert seen["pl"] == "X", seen


# ── replay gate ──────────────────────────────────────────────────────────────

def test_temporal_seeding_is_behind_its_patch():
    from services.runtime import workflow as wf_mod

    assert DECLARED_INPUTS_PATCH == "run-vars-declared-inputs-v1"
    src = inspect.getsource(wf_mod.RunWorkflow.run)
    gate = "if workflow.patched(DECLARED_INPUTS_PATCH):"
    assert gate in src, "the seeding must be gated so an older history replays unchanged"
    body = src.split(gate, 1)[1].splitlines()[1].strip()
    assert body == 'seed_declared_inputs(vars_, wf_def.get("inputs"))', body
    assert src.count("seed_declared_inputs(") == 1  # no ungated second call
