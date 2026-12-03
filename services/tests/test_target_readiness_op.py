"""#2559 slice 1 — ``target_readiness`` + the ONE runnable rule (``targets.unrunnable``).

Offline (fake store). Each group is red when its code is reverted: the agreement table and the
spy test when either caller re-inlines the tenant/status check, the column tests when the
right-side derivation or the always-written outputs change, the fail-closed tests when a store
fault is swallowed.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from pathlib import Path

import jsonschema
import pandas as pd
import pytest

from services.runtime.operations import target_readiness
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.triggers import targets
from services.runtime.triggers.targets import (
    CAUSE_OF_CODE, SpawnRefused, TargetWorkflow, assert_target_runnable, load_target,
    target_cause, unrunnable)

TENANT, OTHER = "t_a", "t_b"
_SCHEMA = Path(__file__).parents[1] / "runtime/specs/schemas/operation_kinds.schema.json"


class FakeStore:
    """``workflows`` rows ``{id: (tenant, status, canonical_or_None)}`` answering the two SQL
    shapes of ``targets`` (``find_target``, ``tenant_instance``)."""

    def __init__(self, rows: dict | None = None, boom: Exception | None = None) -> None:
        self.rows, self.boom, self.calls = rows or {}, boom, 0

    @contextmanager
    def _conn(self):
        if self.boom:
            raise self.boom
        yield self

    def _fetchone(self, conn, sql, params):
        self.calls += 1
        wid = params[0]
        row = self.rows.get(wid)
        if "AS canonical" in sql:  # tenant_instance: same id AND tenant
            return ({"canonical": row[2]} if row and row[0] == params[1] else None)
        if row is None:
            return None
        return {"id": wid, "tenant_id": row[0], "status": row[1], "worker_id": "w",
                "definition_json": "{}", "created_by": "c", "owner_sub": "o"}


def _ctx(store, tenant=TENANT, key="tenant_id") -> OpContext:
    return OpContext(expr=ExprEngine(), extra={"store": store, key: tenant})


def _run(params, frames, ctx):
    return asyncio.run(target_readiness.execute(params, frames, ctx))


ROWS = pd.DataFrame({"use_case": ["A", "B", "C"], "note": ["x", "y", "z"]})


def _lookup(ids, **extra) -> pd.DataFrame:
    return pd.DataFrame({"use_case": ["A", "B", "C"][:len(ids)], "note": ["x", "y", "z"][:len(ids)],
                         "workflow_id": ids, "title": [f"T-{i}" for i in ids],
                         "_join_status": ["both"] * len(ids), **extra})


# ── THE rule: the op agrees with the hand-off gate for every status / tenant / absent row ────

STATUSES = ["published", "tested", "archived", "draft", "deprecated", ""]


def _gate_code(store, wid, tenant) -> str | None:
    """The code the HAND-OFF gate refuses with (None = tenant+status pass)."""
    try:
        target = load_target(store, wid)
    except SpawnRefused as exc:
        return exc.code
    try:
        assert_target_runnable(store, target, tenant_id=tenant, subject_sub="")
    except SpawnRefused as exc:
        # empty subject refuses AFTER tenant+status: reaching it means the rule passed
        return None if "đứng tên" in str(exc) else exc.code
    return None


@pytest.mark.parametrize("status", STATUSES)
@pytest.mark.parametrize("row_tenant", [TENANT, OTHER, None])  # None = no row at all
def test_the_op_agrees_with_the_gate(status, row_tenant):
    store = FakeStore({} if row_tenant is None else {"wf": (row_tenant, status, None)})
    code = _gate_code(store, "wf", TENANT)
    want = "" if code is None else CAUSE_OF_CODE[code]
    out = _run({"workflow_column": "workflow_id"}, [_lookup(["wf"]), ROWS[:1]], _ctx(store))
    assert out["target_cause"].tolist() == [want]
    assert target_cause(store, "wf", TENANT)[2] == want
    assert (want == "") == (row_tenant == TENANT and status == "published")


def test_the_cause_table_covers_every_code_the_rule_can_return():
    codes = set()
    for target in (None, *(TargetWorkflow("w", t, s, "", "", "") for t in (TENANT, OTHER, "")
                           for s in STATUSES)):
        for tenant in (TENANT, "", "  "):
            refusal = unrunnable(target, tenant)
            if refusal is not None:
                codes.add(refusal.code)
    assert codes == set(CAUSE_OF_CODE) == {"TargetNotReady", "TargetNotFound", "TargetForbidden"}
    assert set(CAUSE_OF_CODE.values()) == {"not_published", "not_found"}


def test_gate_and_op_both_call_the_one_rule(monkeypatch):
    seen = []
    real = targets.unrunnable
    monkeypatch.setattr(targets, "unrunnable",
                        lambda *a, **k: seen.append(a[0]) or real(*a, **k))
    store = FakeStore({"wf": (TENANT, "archived", None)})
    target = load_target(store, "wf")
    with pytest.raises(SpawnRefused):
        assert_target_runnable(store, target, tenant_id=TENANT, subject_sub="s")
    assert len(seen) == 1
    _run({"workflow_column": "workflow_id"}, [_lookup(["wf"]), ROWS[:1]], _ctx(store))
    assert len(seen) == 2


def test_the_ready_path_calls_the_one_rule_too(monkeypatch):
    """A published row: an inline shortcut for the ready case must go red as well."""
    seen = []
    real = targets.unrunnable
    monkeypatch.setattr(targets, "unrunnable",
                        lambda *a, **k: seen.append(a[0]) or real(*a, **k))
    store = FakeStore({"wf": (TENANT, "published", None)})
    assert target_cause(store, "wf", TENANT)[2] == "" and len(seen) == 1
    assert _gate_code(store, "wf", TENANT) is None and len(seen) == 2
    out = _run({"workflow_column": "workflow_id"}, [_lookup(["wf"]), ROWS[:1]], _ctx(store))
    assert out["target_cause"].tolist() == [""] and len(seen) == 3


def test_one_read_per_distinct_id():
    store = FakeStore({"a": (TENANT, "published", None), "b": (TENANT, "archived", None)})
    ids = ["a", "b", "a", "b", "a", "", "zz", "zz"]
    lookup = pd.DataFrame({"use_case": list("ABCDEFGH"), "workflow_id": ids})
    out = _run({"workflow_column": "workflow_id"}, [lookup, lookup[["use_case"]]], _ctx(store))
    assert out["target_cause"].tolist() == ["", "not_published", "", "not_published", "",
                                            "", "not_found", "not_found"]
    # 3 distinct non-blank ids; "a" and "b" are 2 SELECTs each (tenant_instance + find_target)
    assert store.calls <= 3 * 2 and store.calls == 6


def test_the_gate_texts_and_codes_are_unchanged():
    store = FakeStore({"wf": (TENANT, "tested", None), "ow": (OTHER, "published", None)})
    with pytest.raises(SpawnRefused) as exc:
        assert_target_runnable(store, load_target(store, "wf"), tenant_id=TENANT, subject_sub="s")
    assert (exc.value.code, str(exc.value)) == (
        "TargetNotReady", "quy trình đích 'wf' chưa phát hành (trạng thái 'tested')")
    with pytest.raises(SpawnRefused) as exc:
        assert_target_runnable(store, load_target(store, "ow"), tenant_id=TENANT, subject_sub="s")
    assert (exc.value.code, str(exc.value)) == (
        "TargetForbidden", "quy trình đích 'ow' thuộc đơn vị khác")
    with pytest.raises(SpawnRefused) as exc:
        assert_target_runnable(store, load_target(store, "ow"), tenant_id="", subject_sub="s")
    assert exc.value.code == "TargetForbidden"
    with pytest.raises(SpawnRefused) as exc:
        load_target(store, "nope")
    assert (exc.value.code, str(exc.value)) == (
        "TargetNotFound", "quy trình đích 'nope' không tồn tại")


# ── the op: columns ───────────────────────────────────────────────────────────

def test_a_ready_row_is_untouched_and_the_outputs_are_still_written():
    store = FakeStore({"wf": (TENANT, "published", None)})
    lookup = _lookup(["wf"])
    out = _run({"workflow_column": "workflow_id"}, [lookup, ROWS[:1]], _ctx(store))
    assert out.drop(columns=["target_cause", "target_unready_id"]).equals(lookup)
    assert out["target_cause"].tolist() == [""] and out["target_unready_id"].tolist() == [""]


def test_an_unready_row_becomes_an_exact_left_only_row():
    store = FakeStore({"arch": (TENANT, "archived", None), "ok": (TENANT, "published", None),
                       "far": (OTHER, "published", None)})
    lookup = _lookup(["arch", "ok", "far"])
    out = _run({"workflow_column": "workflow_id"}, [lookup, ROWS], _ctx(store))
    assert out["target_cause"].tolist() == ["not_published", "", "not_found"]
    assert out["target_unready_id"].tolist() == ["arch", "", "far"]
    for i in (0, 2):  # right-side columns null, left kept, indicator left_only
        assert out.loc[i, "workflow_id"] is None and out.loc[i, "title"] is None
        assert out.loc[i, "_join_status"] == "left_only"
        assert out.loc[i, "use_case"] == lookup.loc[i, "use_case"]
        assert out.loc[i, "note"] == lookup.loc[i, "note"]
    assert out.loc[1, "workflow_id"] == "ok" and out.loc[1, "_join_status"] == "both"


def test_a_blank_id_is_neither_read_nor_unready():
    store = FakeStore()
    out = _run({"workflow_column": "workflow_id"},
               [_lookup([None, "  ", float("nan")]), ROWS], _ctx(store))
    assert out["target_cause"].tolist() == ["", "", ""] and store.calls == 0
    assert out["target_unready_id"].tolist() == ["", "", ""]


def test_a_left_column_colliding_with_the_reference_keeps_its_x_value():
    """pandas suffixes a shared non-key name ``_x`` (left) / ``_y`` (right): only ``_y`` is right."""
    store = FakeStore({"arch": (TENANT, "archived", None)})
    rows = pd.DataFrame({"use_case": ["A"], "note": ["x"], "label": ["left"]})
    lookup = pd.DataFrame({"use_case": ["A"], "note": ["x"], "label_x": ["left"],
                           "label_y": ["right"], "workflow_id": ["arch"],
                           "_join_status": ["both"]})
    out = _run({"workflow_column": "workflow_id"}, [lookup, rows], _ctx(store))
    assert out.loc[0, "label_x"] == "left"
    assert out.loc[0, "label_y"] is None and out.loc[0, "workflow_id"] is None


def test_a_suffixed_indicator_is_found_by_its_real_name():
    """``merge._free_indicator_name`` yields ``_join_status_2`` when the left already has one."""
    store = FakeStore({"arch": (TENANT, "archived", None)})
    rows = pd.DataFrame({"use_case": ["A"], "_join_status": ["both"]})
    lookup = pd.DataFrame({"use_case": ["A"], "_join_status": ["both"], "workflow_id": ["arch"],
                           "_join_status_2": ["both"]})
    out = _run({"workflow_column": "workflow_id"}, [lookup, rows], _ctx(store))
    assert out.loc[0, "_join_status_2"] == "left_only"
    assert out.loc[0, "_join_status"] == "both"  # the LEFT one is data, untouched


def test_the_tenant_is_the_runs_alone():
    store = FakeStore({"wf": (TENANT, "published", None)})
    lookup = _lookup(["wf"], tenant_id=[OTHER])  # a data column named tenant_id is just data
    ok = _run({"workflow_column": "workflow_id"}, [lookup, ROWS[:1]], _ctx(store, key="tenant_of"))
    assert ok["target_cause"].tolist() == [""]
    gone = _run({"workflow_column": "workflow_id"}, [lookup, ROWS[:1]], _ctx(store, tenant=OTHER))
    assert gone["target_cause"].tolist() == ["not_found"]


def test_an_ho_shared_canonical_id_resolves_to_the_tenant_instance():
    store = FakeStore({f"wf.{TENANT}": (TENANT, "published", "wf"),
                       f"wf.{OTHER}": (OTHER, "archived", "wf")})
    out = _run({"workflow_column": "workflow_id"}, [_lookup(["wf"]), ROWS[:1]], _ctx(store))
    assert out["target_cause"].tolist() == [""]
    other = _run({"workflow_column": "workflow_id"}, [_lookup(["wf"]), ROWS[:1]],
                 _ctx(store, tenant=OTHER))
    assert other["target_cause"].tolist() == ["not_published"]


# ── fail-closed: unreadable is not evidence ──────────────────────────────────────

def test_a_store_error_is_loud_and_nothing_is_cleared():
    store = FakeStore({"wf": (TENANT, "published", None)}, boom=RuntimeError("db down"))
    lookup = _lookup(["wf"])
    before = lookup.copy()
    with pytest.raises(OperationError, match="RuntimeError") as exc:
        _run({"workflow_column": "workflow_id"}, [lookup, ROWS[:1]], _ctx(store))
    assert lookup.equals(before)
    assert "db down" not in str(exc.value) and isinstance(exc.value.__cause__, RuntimeError)


def test_the_error_message_never_carries_the_driver_text():
    boom = RuntimeError('connection to server at "10.1.2.3", port 5432 failed')
    with pytest.raises(OperationError) as exc:
        _run({"workflow_column": "workflow_id"}, [_lookup(["wf"]), ROWS[:1]],
             _ctx(FakeStore(boom=boom)))
    assert "10.1.2.3" not in str(exc.value) and "5432" not in str(exc.value)
    assert exc.value.__cause__ is boom


@pytest.mark.parametrize("extra", [{}, {"store": FakeStore()}, {"tenant_id": TENANT},
                                   {"store": FakeStore(), "tenant_id": "  "}])
def test_no_store_or_no_tenant_is_loud(extra):
    with pytest.raises(OperationError):
        _run({"workflow_column": "workflow_id"}, [_lookup(["wf"]), ROWS[:1]],
             OpContext(expr=ExprEngine(), extra=extra))


@pytest.mark.parametrize("params, frames", [
    ({}, [_lookup(["wf"]), ROWS]),
    ({"workflow_column": "nope"}, [_lookup(["wf"]), ROWS]),
    ({"workflow_column": "workflow_id"}, [_lookup(["wf"])]),
    ({"workflow_column": "workflow_id"}, _lookup(["wf"])),
])
def test_a_bad_call_is_loud(params, frames):
    with pytest.raises(OperationError):
        _run(params, frames, _ctx(FakeStore()))


# ── schema ───────────────────────────────────────────────────────────────────

def _op(params) -> dict:
    return {"id": "r", "kind": "target_readiness", "input_ref": ["lookup", "rows"],
            "params": params}


def test_the_schema_knows_the_kind_and_refuses_a_tenant_param():
    schema = json.loads(_SCHEMA.read_text())
    op_schema = {"$ref": "#/$defs/operation", "$defs": schema["$defs"]}
    v = jsonschema.Draft202012Validator(op_schema)
    assert not list(v.iter_errors(_op({"workflow_column": "workflow_id"})))
    assert list(v.iter_errors(_op({})))                                    # required
    assert list(v.iter_errors(_op({"workflow_column": "w", "tenant_id": "t"})))  # no tenant param


def test_the_kind_is_registered_and_in_the_transform_family():
    import services.runtime.operations  # noqa: F401  (registers every kind)
    import services.runtime.skill_types as at
    from services.runtime.operations.base import known_kinds

    assert "target_readiness" in known_kinds()
    assert "target_readiness" in at.op_family("transform")
