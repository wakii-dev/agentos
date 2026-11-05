"""``prior_run_table`` live capability — reuse a saved result table (GitLab #1851).

Pure: the store is a fake that records the SQL + params it is handed and answers from a
script, so the tenancy / workflow scope, the result-step guard, the empty-anchor and
"no saved run" paths and the persisted-table shapes are exercised without PG. The SQL itself
against a real PG is NOT run here (Chưa kiểm: PG — scripts/test-eks.sh at the commit gate).
"""
from __future__ import annotations

import pytest

from services.runtime.activities import REGISTRY
from services.runtime.activities import prior_run_table as prt
from services.runtime.activities.live_resolver import resolve_live_fetch_data
from services.runtime.specs.live_capabilities import live_capability

_DEF = {"steps": [{"id": "s00_saved"}, {"id": "s04_result"}, {"id": "s02_raw"}],
        "result_steps": [{"step": "s04_result", "columns": ["a"]}]}


class _Store:
    """Fake store: ``runs`` lookup + one ``find`` answer; records every query."""

    def __init__(self, *, run_tenant="t1", found=None):
        self.run_tenant, self.found, self.queries, self.audits = run_tenant, found, [], []

    from contextlib import contextmanager

    @contextmanager
    def _conn(self):
        yield object()

    def _fetchone(self, _con, sql, params=()):
        self.queries.append((sql, params))
        if sql.startswith("SELECT workflow_id"):
            return None if self.run_tenant is None else {"workflow_id": "wf1",
                                                         "tenant_id": self.run_tenant}
        return self.found

    def _row(self, row, json_cols=None):
        out = dict(row)
        out["outputs"] = out.get("outputs_json")
        return out

    def audit(self, **event):
        self.audits.append(event)


@pytest.fixture(autouse=True)
def _definition(monkeypatch):
    from services.runtime.workflow_versions import runtime_load

    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, wf, run_id=None: (_DEF, "pinned"))


def _ctx(store, *, tenant="t1", anchor="ORD-1"):
    return {"store": store, "task_id": "s00_saved", "tenant_id": tenant,
            "inputs": {"anchor": anchor}}


def _fetch(**params):
    return {"source": "live", "access_method": "prior_run_table",
            "params": {"step": "s04_result", "anchor_input": "anchor", **params}}


async def _call(store, fetch=None, **ctx_kw):
    return await prt.prior_run_table(_ctx(store, **ctx_kw), run_id="r2", fetch=fetch or _fetch())


def test_capability_registered_generic_and_allows_empty():
    cap = live_capability("prior_run_table")
    assert cap is not None and cap.generic_resolvable and cap.allow_empty
    assert REGISTRY["prior_run_table"] is prt.prior_run_table


@pytest.mark.asyncio
async def test_found_returns_rows_with_provenance_and_scopes_tenant_workflow():
    store = _Store(found={"run_id": "r1", "finished_at": "2026-11-01T00:00:00+00:00",
                          "outputs_json": {"rows_derived": [{"a": 1}, {"a": 2}]}})
    out = await _call(store)
    assert out["records"] == [
        {"a": 1, "_saved_run_id": "r1", "_saved_finished_at": "2026-11-01T00:00:00+00:00"},
        {"a": 2, "_saved_run_id": "r1", "_saved_finished_at": "2026-11-01T00:00:00+00:00"}]
    sql, params = store.queries[-1]
    assert "r.tenant_id = %s AND r.workflow_id = %s AND r.run_id <> %s" in sql
    assert "r.status = 'succeeded'" in sql and "make_interval" not in sql
    assert params == ("s00_saved", "s04_result", "t1", "wf1", "r2", "anchor", "ORD-1")
    assert store.audits[0]["event_type"] == prt.AUDIT_EVENT
    assert store.audits[0]["payload"]["saved_run_id"] == "r1"


@pytest.mark.asyncio
async def test_no_saved_run_is_empty_not_an_error():
    store = _Store(found=None)
    assert await _call(store) == {"records": []}
    assert store.audits == []


@pytest.mark.asyncio
async def test_empty_anchor_never_queries_runs():
    store = _Store(found={"run_id": "r1"})
    assert await _call(store, anchor="  ") == {"records": []}
    assert all(q[0].startswith("SELECT workflow_id") for q in store.queries)


@pytest.mark.asyncio
@pytest.mark.parametrize("tenant,run_tenant", [("", "t1"), ("t1", "t2"), ("t1", None)])
async def test_tenant_missing_or_foreign_run_fails_closed(tenant, run_tenant):
    store = _Store(run_tenant=run_tenant, found={"run_id": "r1"})
    with pytest.raises(prt.PriorRunTableError):
        await _call(store, tenant=tenant)
    assert not any("JOIN run_steps" in q[0] for q in store.queries)


@pytest.mark.asyncio
async def test_step_outside_result_steps_is_refused():
    with pytest.raises(prt.PriorRunTableError, match="result_steps"):
        await _call(_Store(found={"run_id": "r1"}), fetch=_fetch(step="s02_raw"))


@pytest.mark.asyncio
async def test_saved_run_whose_pinned_version_lacks_the_result_step_is_refused(monkeypatch):
    """The SAVED run's own pinned definition is checked too: an older version in which the
    step id was not a declared result step (e.g. it held a raw table) is never read."""
    from services.runtime.workflow_versions import runtime_load

    old = {"steps": _DEF["steps"], "result_steps": []}
    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, wf, run_id=None: (old if run_id == "r1" else _DEF,
                                                        "pinned"))
    store = _Store(found={"run_id": "r1", "outputs_json": {"rows_derived": [{"a": 1}]}})
    with pytest.raises(prt.PriorRunTableError, match="result_steps"):
        await _call(store)
    assert store.audits == []


@pytest.mark.asyncio
async def test_max_age_days_bounds_the_query_and_rejects_bad_values():
    store = _Store(found=None)
    await _call(store, fetch=_fetch(max_age_days=30))
    sql, params = store.queries[-1]
    assert "make_interval(days => %s)" in sql and params[-1] == 30
    with pytest.raises(prt.PriorRunTableError):
        await _call(_Store(), fetch=_fetch(max_age_days=0))


def test_table_records_shapes():
    env = {"__kind__": "agentos.frame_envelope/v1", "columns": ["a"], "records": []}
    assert prt.table_records({"t": env}, {}, "t") == []
    assert prt.table_records({"t": [{"a": 1}]}, {}, None) == [{"a": 1}]
    with pytest.raises(prt.PriorRunTableError):
        prt.table_records({"t": "text"}, {}, "t")
    with pytest.raises(prt.PriorRunTableError):
        prt.table_records({"t": [{"a": i} for i in range(prt.MAX_ROWS + 1)]}, {}, "t")


@pytest.mark.asyncio
async def test_resolver_threads_empty_frame_for_allow_empty(monkeypatch):
    async def none(ctx, *, run_id=None, fetch=None, **kw):
        return {"records": []}

    monkeypatch.setitem(REGISTRY, "prior_run_table", none)
    spec = {"operations": [{"id": "op1", "kind": "fetch", "params": _fetch()}]}
    out = await resolve_live_fetch_data(spec, {}, run_id="r", task_id="t", inputs={},
                                        store=None, tenant_id="t1")
    frame = out["fetch_data"]["op1"]
    assert len(frame) == 0


def _library_entry() -> dict:
    from services.runtime.workforce_seed import load_pack

    return next(e for e in load_pack("library-table")["skills"]
                if (e["skill_id"], e["version"]) == ("prior_run_table", "1.0.0"))


@pytest.mark.parametrize(("usage", "want"), [
    ({"step": "s04_result"}, {"step": "s04_result", "anchor_input": "anchor"}),
    ({"step": "s04_result", "max_age_days": 30},
     {"step": "s04_result", "anchor_input": "anchor", "max_age_days": 30}),
])
def test_usage_params_reach_the_nested_live_params(usage, want):
    """The usage binding (``skill_library.apply_params`` via ``resolve_step``) substitutes
    INTO the nested live ``params``, keeps the literal type, and leaves an absent optional
    out (never ``"${max_age_days}"``); the result passes the strict live-config check."""
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.live_capabilities import validate_live_config

    spec = bind_usage(_library_entry(), usage)
    (op,) = spec["operations"]
    assert op["params"]["access_method"] == "prior_run_table"
    assert op["params"]["params"] == want
    assert validate_live_config("prior_run_table", op["params"]["params"]) == (
        "prior_run_table", want)


def test_library_definition_is_a_fetch_without_a_generator_key():
    """Referenced by skill_ref only: no ``provenance.library_key`` ⇒ the Teach generator
    never proposes it on its own (internal plumbing, like keyed_reconcile@1.1.0)."""
    entry = _library_entry()
    assert (entry["status"], entry["credential"], entry["delegation_level"]) == (
        "published", "none", "L0")
    assert entry["spec"]["skill_type"] == "fetch" and "provenance" not in entry["spec"]
    assert [o["name"] for o in entry["spec"]["outputs"]] == ["rows"]


def test_library_definition_passes_its_contract_case():
    import tools.mcp_mock as mock

    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature

    entry = _library_entry()
    assert trial(mock, entry) == gate_signature(entry["spec"])
