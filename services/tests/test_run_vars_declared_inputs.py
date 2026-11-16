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

L-D (GitLab #2128, run ``run_6c1bfcbd09b54a36``): a declared input whose ``default`` is a
relative date ``{"relative": "D"}`` (``as_of`` of SR-23.1 / SR-02.1 / log-trace, ``run_date``
of HR-12e / HR-16) used to reach the run's variables as the descriptor itself, so a lane that
supplies no value (chat, hand-over, API) fed a dict to a date column. ``seed_declared_inputs``
is the ONE place that applies a default, so it resolves the descriptor there, on all three
engines (groups: every pack · the unit rule · the golden cases · the Temporal gate + body).
"""
from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from services.runtime.relative_date import is_relative_descriptor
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
    if activity == "use_date":
        seen["as_of"] = payload.get("d")
        return {"ok": True}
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


# ── relative-date defaults (L-D, #2128): the helper ─────────────────────────────

ICT = ZoneInfo("Asia/Ho_Chi_Minh")
#: 00:30 on the 16th in Hồ Chí Minh = 17:30 UTC on the 15th — the two calendar days differ
NOW = datetime(2026, 11, 16, 0, 30, tzinfo=ICT)
PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"


def _date_input(default, name: str = "as_of") -> list[dict]:
    return [{"name": name, "type": "date", "required": False, "default": default}]


def _fits(text: str, fmt: str) -> bool:
    """``text`` is a date written in ``fmt`` (the descriptor's format vocabulary)."""
    shape = {"yyyy": r"\d{4}", "MM": r"\d{2}", "dd": r"\d{2}", "M": r"\d{1,2}", "d": r"\d{1,2}"}
    rx = re.sub(r"yyyy|MM|dd|M|d|[^yMd]+", lambda m: shape.get(m.group(), re.escape(m.group())), fmt)
    return re.fullmatch(rx, text) is not None


def _pack_relative_defaults() -> list:
    """Every declared input of EVERY pack workflow whose ``default`` is a relative descriptor —
    a pack added later is swept without touching this file."""
    cases = []
    for path in sorted(PACKS.glob("*.json")):
        for wf in json.loads(path.read_text("utf-8")).get("workflows") or []:
            declared = (wf.get("definition") or {}).get("inputs") or []
            cases += [pytest.param(declared, d["name"], id=f"{path.stem}:{wf['id']}.{d['name']}")
                      for d in declared if is_relative_descriptor(d.get("default"))]
    return cases


def test_the_pack_sweep_sees_the_packs():
    assert list(PACKS.glob("*.json")), PACKS  # a wrong path would make the sweep below empty


@pytest.mark.parametrize(("declared", "name"), _pack_relative_defaults())
def test_every_pack_relative_default_reaches_the_run_as_a_date_text(declared, name):
    """Group 1 — the class: a run that supplies nothing gets a DATE TEXT in the descriptor's
    format, never the descriptor (a dict the date step cannot read: run_6c1bfcbd09b54a36)."""
    default = next(d for d in declared if d["name"] == name)["default"]
    got = seed_declared_inputs({}, declared, now=NOW)[name]
    assert isinstance(got, str), got
    assert _fits(got, default.get("format") or "yyyy-MM-dd"), (got, default)


@pytest.mark.parametrize(("default", "expect"), [
    ({"relative": "D"}, "2026-11-16"),
    ({"relative": "D-1"}, "2026-11-15"),
    ({"relative": "D-1", "format": "dd/MM/yyyy"}, "15/11/2026"),
    ({"relative": "M-1:SOM"}, "2026-10-01"),
    ({"relative": "M-1", "format": "yyyy-MM"}, "2026-10"),
])
def test_relative_default_is_resolved_against_now(default, expect):
    assert seed_declared_inputs({}, _date_input(default), now=NOW) == {"as_of": expect}


def test_relative_default_takes_the_day_of_the_schedule_zone_not_of_the_instant():
    utc = datetime(2026, 11, 15, 17, 30, tzinfo=timezone.utc)  # the same instant as NOW
    assert seed_declared_inputs({}, _date_input({"relative": "D"}), now=utc) == {"as_of": "2026-11-16"}


def test_relative_default_resolves_for_a_dsl_declaration_too():
    from services.runtime.dsl import WorkflowInput

    decl = [WorkflowInput(name="as_of", type="date", default={"relative": "D-1"})]
    assert seed_declared_inputs({}, decl, now=NOW) == {"as_of": "2026-11-15"}


def test_a_supplied_value_wins_over_the_relative_default():
    for given in ("2026-01-01", "", None):
        vars_ = seed_declared_inputs({"as_of": given}, _date_input({"relative": "D"}), now=NOW)
        assert vars_ == {"as_of": given}


def test_the_frozen_param_clock_wins_over_now():
    """``POST /runs`` freezes the day the run was created in ``_param_clock`` (run_start_clock):
    a default resolves against THAT instant, in its zone — not against the engine's clock."""
    for at in ("2026-11-10T23:50:00+07:00", "2026-11-10T16:50:00+00:00"):  # same instant
        clock = {"_param_clock": {"at": at, "tz": "Asia/Ho_Chi_Minh"}}
        got = seed_declared_inputs(dict(clock), _date_input({"relative": "D"}), now=NOW)
        assert got["as_of"] == "2026-11-10", (at, got)


def test_a_bad_token_fails_loud_never_a_guessed_date():
    with pytest.raises(ValueError, match="invalid relative-date token"):
        seed_declared_inputs({}, _date_input({"relative": "X9"}), now=NOW)


def test_now_must_be_zoned():
    with pytest.raises(ValueError, match="time zone"):
        seed_declared_inputs({}, _date_input({"relative": "D"}), now=datetime(2026, 11, 16, 0, 30))


def test_a_malformed_clock_only_matters_to_a_run_that_needs_it():
    bad = {"_param_clock": {"at": "yesterday", "tz": "Asia/Ho_Chi_Minh"}}
    plain = DECLARED + [{"name": "mode", "type": "string", "default": "auto"}]
    assert seed_declared_inputs(dict(bad), plain, now=NOW)["mode"] == "auto"  # nothing to resolve
    with pytest.raises(ValueError, match="_param_clock"):
        seed_declared_inputs(dict(bad), _date_input({"relative": "D"}), now=NOW)


def test_without_now_the_descriptor_is_copied_as_before_so_old_histories_replay_unchanged():
    default = {"relative": "D"}
    vars_ = seed_declared_inputs({}, _date_input(default))
    assert vars_ == {"as_of": {"relative": "D"}}
    vars_["as_of"]["relative"] = "X"
    assert default == {"relative": "D"}


def test_a_default_that_is_not_a_descriptor_is_untouched_by_now():
    declared = _date_input({"codes": ["A"], "relative": 3}) + [
        {"name": "n", "type": "string", "default": "D"}, {"name": "m", "type": "string"}]
    assert seed_declared_inputs({}, declared, now=NOW) == {
        "as_of": {"codes": ["A"], "relative": 3}, "n": "D", "m": None}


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


def _run_executor(tmp_path, inputs: dict, *, shape: str, declared=None,
                  steps=None) -> tuple[dict, dict]:
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor

    wf = WorkflowDefinition(id="wf_r16", name="r16", version="1", inputs=declared or DECLARED,
                            steps=steps or _steps(shape))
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


DATE_STEPS = [{"id": "use", "type": "transform", "activity": "use_date",
               "inputs": {"d": "${as_of}"}}]
TODAY_RELATIVE = _date_input({"relative": "D"})


def _ict_today() -> str:
    return datetime.now(ICT).date().isoformat()


def _assert_run_day(got, before: str) -> None:
    """``got`` is the Hồ Chí Minh day the run started in: the day before it began or the day after
    it ended (a run that straddles midnight is not a failure) — and a DATE TEXT, not a dict."""
    assert isinstance(got, str), f"the date input reached the step as {got!r}"
    assert got in {before, _ict_today()}, got


def test_executor_relative_default_is_a_date_text_not_the_descriptor(tmp_path):
    before = _ict_today()
    run, seen = _run_executor(tmp_path, {}, shape="linear", declared=TODAY_RELATIVE,
                              steps=DATE_STEPS)
    assert run["status"] == "succeeded", run
    _assert_run_day(seen["as_of"], before)
    assert run["inputs"] == {}  # persisted inputs unchanged


def test_executor_bad_relative_default_ends_the_run_failed_with_the_reason(tmp_path):
    run, seen = _run_executor(tmp_path, {}, shape="linear", steps=DATE_STEPS,
                              declared=_date_input({"relative": "X9"}))
    assert run["status"] == "failed" and "invalid relative-date token" in run["error"], run
    assert "as_of" not in seen  # no step ran on a guessed date


def test_executor_supplied_date_and_frozen_clock_win(tmp_path):
    _, seen = _run_executor(tmp_path, {"as_of": "2026-01-01"}, shape="linear",
                            declared=TODAY_RELATIVE, steps=DATE_STEPS)
    assert seen["as_of"] == "2026-01-01"
    clock = {"_param_clock": {"at": "2026-11-10T23:50:00+07:00", "tz": "Asia/Ho_Chi_Minh"}}
    _, seen = _run_executor(tmp_path, clock, shape="linear", declared=TODAY_RELATIVE,
                            steps=DATE_STEPS)
    assert seen["as_of"] == "2026-11-10"


# ── Temporal RunWorkflow (a new run always takes the depends_on frontier) ─────
# Without ``depends_on`` every step is ready at once on the frontier, so ``use`` would
# run beside ``read`` — the shapes below give it its producers first.

async def _run_temporal(inputs: dict, *, shape: str, tag: str, declared=None,
                        steps=None) -> dict:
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
        return {"id": workflow_def_id, "inputs": declared or DECLARED,
                "steps": steps or _steps(shape)}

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
                                      _act("use_pl"), _act("use_date"), _srs]):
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


@pytest.mark.integration
@pytest.mark.asyncio
async def test_temporal_relative_default_is_a_date_text_in_the_schedule_zone():
    """Group 4 — the body: a run that supplies no ``as_of`` gets the day of ``workflow.now()`` in
    Hồ Chí Minh, behind its patch (a chat / hand-over run: no frozen clock)."""
    before = _ict_today()
    seen = await _run_temporal({}, shape="linear", tag="ld-absent", declared=TODAY_RELATIVE,
                               steps=DATE_STEPS)
    _assert_run_day(seen["as_of"], before)
    assert seen["statuses"][-1][0] == "succeeded", seen


@pytest.mark.integration
@pytest.mark.asyncio
async def test_temporal_supplied_date_and_frozen_clock_win_over_the_relative_default():
    seen = await _run_temporal({"as_of": "2026-01-01"}, shape="linear", tag="ld-given",
                               declared=TODAY_RELATIVE, steps=DATE_STEPS)
    assert seen["as_of"] == "2026-01-01", seen
    clock = {"_param_clock": {"at": "2026-11-10T23:50:00+07:00", "tz": "Asia/Ho_Chi_Minh"}}
    seen = await _run_temporal(clock, shape="linear", tag="ld-clock", declared=TODAY_RELATIVE,
                               steps=DATE_STEPS)
    assert seen["as_of"] == "2026-11-10", seen


@pytest.mark.integration
@pytest.mark.asyncio
async def test_temporal_a_bad_token_fails_the_run_terminally_not_the_task_forever():
    """A plain exception in the body fails the workflow TASK and Temporal retries it forever; the
    run must end ``failed`` with the reason (``wait_for``: a regression hangs, never passes)."""
    from temporalio.client import WorkflowFailureError

    with pytest.raises(WorkflowFailureError) as err:
        await asyncio.wait_for(_run_temporal(
            {}, shape="linear", tag="ld-bad", declared=_date_input({"relative": "X9"}),
            steps=DATE_STEPS), timeout=90)
    assert "invalid relative-date token" in str(err.value.cause)


# ── replay gate ──────────────────────────────────────────────────────────────

def test_temporal_seeding_is_behind_its_patches():
    """The seeding keeps its old gate; the relative-default resolving sits behind its OWN patch
    inside it: a history recorded before it replays ``now=None`` (the descriptor copied, as it
    was), and ``workflow.now()`` is read only on a patched run."""
    from services.runtime import workflow as wf_mod
    from services.runtime.run_vars import RELATIVE_DEFAULTS_PATCH

    assert DECLARED_INPUTS_PATCH == "run-vars-declared-inputs-v1"
    assert RELATIVE_DEFAULTS_PATCH == "run-vars-relative-defaults-v1"
    src = inspect.getsource(wf_mod.RunWorkflow.run)
    gate = "if workflow.patched(DECLARED_INPUTS_PATCH):"
    assert gate in src, "the seeding must be gated so an older history replays unchanged"
    body = [line.strip() for line in src.split(gate, 1)[1].splitlines()[1:5]]
    assert body[:3] == [
        "seed_now = workflow.now() if workflow.patched(RELATIVE_DEFAULTS_PATCH) else None",
        "try:",
        'seed_declared_inputs(vars_, wf_def.get("inputs"), now=seed_now)',
    ], body
    assert body[3].startswith("except ValueError"), body  # a bad default ends the run, terminally
    assert src.count("seed_declared_inputs(") == 1  # no ungated second call
    assert src.count("workflow.now()") == 1  # the one clock read of the body
