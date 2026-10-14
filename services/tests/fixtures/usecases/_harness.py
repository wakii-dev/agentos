"""Shared, import-only harness for the Phase-12 real-life usecase golden tests.

Each Phase-12 usecase is a TEAM of >=10 agents (a graph: nodes = agent_specs,
edges = consumer ``depends_on`` producer). This harness compiles a team into a
runnable ``WorkflowDefinition`` (via the SAME
``services.runtime.ai.spec_workflow.build_workflow_definition`` the live activate
path uses) and runs it END-TO-END through the in-process
``services.runtime.executor.Executor`` (its ``DAGScheduler`` — Temporal parity is
already proven, so no Temporal is needed for a deterministic golden). The golden
asserts the FINAL outputs are value-correct, not merely schema-valid.

Determinism contract (the whole point of a golden):

* NO LLM, NO live web, NO user, NO Anthropic key — every agent is a hand-authored
  ``agent_spec`` of the 7 deterministic operation kinds (``fetch`` here reads a
  fixture snapshot, never a live portal).
* NO wall-clock, NO RNG — fixtures are static; operations are deterministic.

Why a capturing Executor (the ONE gotcha for usecase authors)
-------------------------------------------------------------
The Executor's terminal ``set_run_status`` runs every var through
``_pluck_serializable``, which **str()-ifies** any non-JSON value — so a pandas
``DataFrame`` read back from ``store.get_run(run_id)["outputs"]`` is a STRING, not
a frame. We therefore capture the LIVE ``ctx.vars`` (real DataFrames /
``ReportArtifact``s still intact) the instant ``_run`` finishes, BEFORE the store
stringifies them. :func:`run_team` returns those live values so an ``assert_fn``
can index columns, sum, etc. on the real frame.

How values pipe between agents (the second gotcha)
--------------------------------------------------
``build_workflow_definition`` wires a downstream input to ``${<name>}``. The
Executor's ``_run_step`` flattens each step's returned ``{output_name: value}``
into ``ctx.vars`` (``ctx.vars.setdefault(output_name, value)``), so a consumer
input whose ``name`` EQUALS an upstream output ``name`` resolves to that upstream
frame. **Convention: name a producer's declared output exactly what the consumer
declares as its input.** When the names diverge but the consumer has exactly ONE
dependency declaring exactly ONE output, ``build_workflow_definition`` wires it
explicitly; ambiguous fan-in is left bare and the interpreter fail-closes. To stay
robust, give every cross-agent edge a UNIQUE, matching output/input name.

Public API (import these from a usecase module)
-----------------------------------------------
* :func:`build_team` ``(nodes, edges, agent_specs) -> WorkflowDefinition`` dict.
* :func:`run_team` ``(definition, inputs) -> dict`` of final live outputs.
* :class:`UsecaseGolden` ``(id, description, agent_specs, graph, inputs, assert_fn)``.
* :func:`assert_golden` ``(case)`` — build + run + assert, the test entry point.
* :func:`make_dirty_df` — a slightly-dirty fixture DataFrame builder.
* :func:`mock_recording_fetch` — the deterministic ``fetch`` snapshot helper
  (see its docstring for the usecase-5 mock-recording decision).
"""

from __future__ import annotations

import asyncio
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.dsl import parse_workflow
from services.runtime.executor import Executor
from services.runtime.store import Store
from services.runtime.specs.validator import validate_agent_spec


# ── team build ────────────────────────────────────────────────────────────────


def build_team(
    nodes: list[dict],
    edges: list[dict],
    agent_specs: list[dict],
    *,
    workflow_id: str = "wf_usecase",
    name: str = "Usecase team",
    domain: str = "finance",
    validate: bool = True,
) -> dict:
    """Compile a team (graph + agent_specs) into a runnable WorkflowDefinition.

    Mirrors the live activate path exactly. When ``validate`` (default), every
    agent_spec is run through the SAME fail-closed validator the interpreter uses,
    so an authoring mistake surfaces at build time, not as a confusing run error.
    """
    if validate:
        for spec in agent_specs:
            result = validate_agent_spec(spec)
            if not result.ok:
                raise AssertionError(
                    f"agent_spec {spec.get('agent_id')!r} is invalid: "
                    + "; ".join(str(e) for e in result.errors)
                )
    graph = {"nodes": nodes, "edges": edges}
    return build_workflow_definition(
        graph, agent_specs, workflow_id=workflow_id, name=name, domain=domain
    )


# ── team run (capturing Executor) ─────────────────────────────────────────────


def run_team(
    definition: dict,
    inputs: dict[str, Any],
    *,
    fetch_snapshots: dict[str, dict[str, pd.DataFrame]] | None = None,
) -> dict[str, Any]:
    """Run a compiled team end-to-end through the in-process Executor and return
    the FINAL live outputs (real DataFrames / ReportArtifacts, NOT stringified).

    Deterministic: a fresh temp store + workspace per call (no shared mutable
    state), the DAGScheduler runs steps in dependency order, and the only inputs
    are the supplied fixtures. Raises ``AssertionError`` if the run does not reach
    ``succeeded`` (a golden must never green on a failed/awaiting run).

    ``fetch_snapshots`` (the usecase-5 hook) maps a ``step_id`` (== node id) to its
    ``{op_id: DataFrame}`` snapshot dict; it is injected into that step's
    ``config.fetch["fetch_data"]`` so the step's real ``fetch`` op returns the
    snapshot deterministically (no live portal). This wires the snapshot through
    the SAME ``execute_agent_spec_step(..., fetch=config.fetch)`` path the live
    trial runner uses — the team graph stays identical to a live one; only the
    fetched bytes are stubbed. See :func:`mock_recording_fetch`.
    """
    if fetch_snapshots:
        for step in definition["steps"]:
            snap = fetch_snapshots.get(step.get("id"))
            if snap is None:
                continue
            cfg = dict(step.get("config") or {})
            fetch_cfg = dict(cfg.get("fetch") or {})
            fetch_cfg["fetch_data"] = {**(fetch_cfg.get("fetch_data") or {}), **snap}
            cfg["fetch"] = fetch_cfg
            step["config"] = cfg
    wf = parse_workflow(definition)
    tmp = Path(tempfile.mkdtemp(prefix="usecase_golden_"))
    # PG-only harness: a real PgStore on this test's isolated per-test PG clone
    # (the flip lane binds AGENTOPS_DB_URL to a fresh migrated DB per test). Seed
    # the ``workflows`` FK parent so ``create_run``'s
    # ``runs.workflow_id REFERENCES workflows(id)`` is satisfied on real PG.
    store = Store()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                    "ON CONFLICT (id) DO NOTHING",
                    (wf.id, getattr(wf, "name", None) or wf.id))
    executor = Executor(store, tmp)

    # Capture the live ctx.vars by wrapping the per-step context. The cleanest
    # capture point is the ExecutionContext the executor builds in ``_run``; we
    # intercept it by monkey-patching the bound ``_run`` to stash ctx.vars. Rather
    # than reach into private build steps, we re-run the DAG ourselves through the
    # SAME public Executor internals used by ``run_sync`` so the path is identical.
    captured: dict[str, Any] = {}

    original_run_step = executor._run_step

    async def _capturing_run_step(wf_, step, ctx):
        result = await original_run_step(wf_, step, ctx)
        # ctx.vars holds the live frames as steps finish; snapshot a reference to
        # the dict (same object every call) so after run() it holds the final set.
        captured.clear()
        captured.update(ctx.vars)
        return result

    executor._run_step = _capturing_run_step  # type: ignore[assignment]

    run_id = asyncio.run(executor.run_sync(wf, inputs))
    run = store.get_run(run_id)
    status = run.get("status") if isinstance(run, dict) else None
    if status != "succeeded":
        error = run.get("error") if isinstance(run, dict) else None
        raise AssertionError(
            f"team run did not succeed: status={status!r} error={error!r}"
        )
    # Drop executor bookkeeping keys so the golden sees only real outputs.
    return {
        k: v
        for k, v in captured.items()
        if k not in ("run_id", "initiator", "_otel_step_span")
    }


# ── golden case + runner ──────────────────────────────────────────────────────


@dataclass
class UsecaseGolden:
    """One self-contained real-life usecase as a deterministic golden.

    Attributes
    ----------
    id : stable test id (e.g. ``"usecase1_price_intel"``).
    description : one-line human summary of the business scenario.
    agent_specs : the >=10 hand-authored agent_specs (the team members).
    graph : ``{"nodes": [...], "edges": [...]}`` wiring producers→consumers.
    inputs : the run inputs (fixture DataFrames keyed by source-node input name).
    assert_fn : ``(final_outputs: dict) -> None`` — asserts the FINAL report
        values are correct (raises ``AssertionError`` on any divergence).
    workflow_id / name / domain : passed through to ``build_team``.
    """

    id: str
    description: str
    agent_specs: list[dict]
    graph: dict
    inputs: dict[str, Any]
    assert_fn: Callable[[dict[str, Any]], None]
    workflow_id: str = ""
    name: str = ""
    domain: str = "finance"
    min_agents: int = 10
    #: Optional usecase-5 hook: ``{step_id: {op_id: DataFrame}}`` snapshots fed to
    #: a step's real ``fetch`` op (deterministic, no live portal). See
    #: :func:`mock_recording_fetch` and :func:`run_team`.
    fetch_snapshots: dict[str, dict[str, "pd.DataFrame"]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.workflow_id:
            self.workflow_id = f"wf_{self.id}"
        if not self.name:
            self.name = self.id


def assert_golden(case: UsecaseGolden) -> dict[str, Any]:
    """Build + run + assert a :class:`UsecaseGolden`. The single test entry point.

    1. Asserts the team has at least ``case.min_agents`` agents (a "team" floor).
    2. Compiles the team (validating every spec) and asserts the graph bound every
       spec to a step (no silent orphan / no-op).
    3. Runs it end-to-end through the Executor and asserts ``succeeded``.
    4. Calls ``case.assert_fn`` on the FINAL live outputs.

    Returns the final outputs so a caller can do extra inspection if desired.
    """
    n_agents = len(case.agent_specs)
    assert n_agents >= case.min_agents, (
        f"{case.id}: a team needs >= {case.min_agents} agents, got {n_agents}"
    )

    nodes = case.graph.get("nodes", [])
    edges = case.graph.get("edges", [])
    definition = build_team(
        nodes, edges, case.agent_specs,
        workflow_id=case.workflow_id, name=case.name, domain=case.domain,
    )

    # Every agent_spec must have compiled to an executable ``ai_generated`` step —
    # a spec that bound to nothing would silently no-op (the scope-gap class of
    # bug). Assert the count matches.
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == n_agents, (
        f"{case.id}: expected {n_agents} ai_generated steps (one per agent), got "
        f"{len(ai_steps)} — a spec did not bind to its graph node and would no-op: "
        f"{[(s['id'], s['type']) for s in definition['steps']]}"
    )

    outputs = run_team(
        definition, case.inputs, fetch_snapshots=case.fetch_snapshots or None
    )
    case.assert_fn(outputs)
    return outputs


# ── fixture helpers ───────────────────────────────────────────────────────────


def make_dirty_df(
    rows: list[dict],
    *,
    add_blank_row: bool = False,
    blank_template: dict | None = None,
    duplicate_indices: list[int] | None = None,
) -> pd.DataFrame:
    """Build a slightly-dirty fixture DataFrame from clean ``rows``.

    Deterministic dirtiness for usecase fixtures (no RNG):

    * ``add_blank_row`` — append one row of all-``None`` (or ``blank_template``)
      so a ``transform`` ``drop_rows``/``fill`` rule has real work.
    * ``duplicate_indices`` — append a verbatim copy of each listed source row so a
      ``dedupe`` rule (or ``merge`` ``dedupe_strategy``) has real work.

    The row ORDER is preserved (clean rows first, then duplicates, then the blank)
    so the fixture is byte-stable across runs.
    """
    out = [dict(r) for r in rows]
    if duplicate_indices:
        for i in duplicate_indices:
            out.append(dict(rows[i]))
    if add_blank_row:
        if blank_template is not None:
            out.append(dict(blank_template))
        elif rows:
            out.append({k: None for k in rows[0]})
    return pd.DataFrame(out)


def mock_recording_fetch(
    op_id: str,
    snapshot: pd.DataFrame,
    *,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the ``ctx.extra`` payload that makes a ``fetch`` op deterministic.

    THE USECASE-5 MOCK-RECORDING DECISION
    -------------------------------------
    A ``fetch`` op is the one I/O boundary. The two candidate mock strategies were:

    (A) ``AGENTOPS_BROWSER_MODE=mock`` replaying a captured browser session against
        a static HTML fixture, then parsing the DOM; and
    (B) a fixture-snapshot ``fetch`` that hands the op a pre-built DataFrame via
        ``ctx.extra["fetch_data"][op_id]``.

    We deliberately pick (B). Rationale: the ``fetch`` op
    (``services/runtime/operations/fetch.py``) ALREADY reads
    ``ctx.extra["fetch_data"][op_id]`` and returns that frame directly — this is the
    exact hook the live trial runner uses to inject a recorded snapshot. It needs
    NO browser process, NO HTML parser, NO env var, and is byte-for-byte
    deterministic. Strategy (A) would add a headless-browser dependency and DOM
    parsing that is neither deterministic enough nor necessary to prove the team's
    data manipulation/compare/evaluate/report logic — which is what these goldens
    assert. So usecase 5's "recorded portal pull" is modelled as a fixture snapshot
    injected here; the agent_spec still declares a real ``fetch`` op, so the team
    graph and wiring are identical to a live one — only the bytes are stubbed.

    The returned dict is passed to ``run_team`` as part of the run inputs ONLY if
    the source node's fetch op needs it; in practice the snapshot is fed by making
    the source agent a plain ``upload``/``const`` input instead (simpler + equally
    deterministic). This helper is provided so a usecase that wants to exercise the
    real ``fetch`` op-kind end-to-end can do so — see usecase5 for the chosen wiring.
    """
    payload: dict[str, Any] = {"fetch_data": {op_id: snapshot}}
    if extra:
        payload.update(extra)
    return payload


__all__ = [
    "build_team",
    "run_team",
    "UsecaseGolden",
    "assert_golden",
    "make_dirty_df",
    "mock_recording_fetch",
]
