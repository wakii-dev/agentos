"""Wave 2 ``foreach`` iteration (skill-fidelity interpreter).

Covers ``Interpreter.run_skill_spec`` when the spec carries an ``iteration``
block: the operations run once per item, outputs fan out as
``<output>__<item>``, and two synthetic outputs are added —
``_iteration_report`` (per-item status) and ``_iteration_summary`` (counts).

Decision under test: per-item failures are REPORTED, not fatal (partial
results) — one bad item does not abort the others. When EVERY item only lacked
a live fetch (pre-activation), a single ``FetchNotAvailable`` is re-raised so the
trial maps the whole iteration to "simulated", never a silent green.

Deterministic: no network, no LLM, no DB. pandas DataFrames are the op data.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import FetchNotAvailable
from services.runtime.operations.base import REGISTRY, OperationError, register
from services.runtime.specs.interpreter import Interpreter, InterpreterError


# --------------------------------------------------------------------------- #
# A custom, deterministic per-item failure operation.
#
# The interpreter binds the current iteration item into ctx.extra["session_entity"]
# when bind_session_by == "entity". This gate op fails for exactly one designated
# entity and passes the frame through for the rest — giving a clean partial-failure
# without depending on data shape. Specs using it run with validate=False (the kind
# is intentionally outside the schema vocabulary).
# --------------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def _register_entity_gate():
    """Register the test-only ``entity_gate`` op into the GLOBAL operations
    REGISTRY for the duration of each test, then REMOVE it on teardown.

    ``entity_gate`` is a deterministic per-item failure op used by the partial-
    failure tests below. It must be registered before the interpreter resolves it,
    but it MUST NOT linger in the process-wide REGISTRY after the test — a leaked
    custom op pollutes every subsequent test on the same xdist worker (it can make
    a gold-standard parity test in another module flake). The conftest-level
    ``_restore_operations_registry`` fixture already snapshots/restores the
    registry as a safety net; this fixture is the explicit, local cleanup so the
    intent is obvious at the registration site."""
    added = "entity_gate" not in REGISTRY

    if added:
        @register("entity_gate")
        async def _entity_gate(params: dict, data, ctx):  # noqa: ANN001
            ent = ctx.extra.get("session_entity")
            if ent == params.get("fail_for"):
                raise OperationError(
                    f"entity {ent} blocked", op_id="op_gate", kind="entity_gate")
            return data

    yield

    if added:
        REGISTRY.pop("entity_gate", None)


def _dedupe_spec(over) -> dict:
    """A minimal, schema-valid iterating spec: dedupe a table per entity."""
    return {
        "skill_id": "an_khang_001",
        "name": "An Khang",
        "skill_type": "transform",
        "version": 1,
        "mission": "x",
        "iteration": {"over": over, "as": "entity", "bind_session_by": "entity"},
        "inputs": [{"name": "raw", "type": "table"}],
        "outputs": [{"name": "clean", "type": "table"}],
        "operations": [
            {
                "id": "op_clean",
                "kind": "transform",
                "input_ref": "raw",
                "params": {"rules": [{"type": "dedupe"}]},
            }
        ],
    }


def _dupe_df() -> pd.DataFrame:
    # 3 rows, 1 duplicate -> dedupe yields 2 distinct rows.
    return pd.DataFrame({"a": [1, 1, 2]})


# --------------------------------------------------------------------------- #
# fan-out over an explicit entity list
# --------------------------------------------------------------------------- #
def test_fanout_three_entities_dedupe():
    spec = _dedupe_spec(["HCM", "HNI", "DAG"])
    res = asyncio.run(Interpreter().run_skill_spec(spec, {"raw": _dupe_df()}))

    keys = set(res.outputs)
    assert {"clean__HCM", "clean__HNI", "clean__DAG"} <= keys
    assert "_iteration_report" in keys
    assert "_iteration_summary" in keys

    assert res.outputs["_iteration_summary"] == {
        "total": 3, "succeeded": 3, "failed": 0, "simulated": 0,
    }
    # Each per-entity output is the deduped frame (2 distinct rows).
    for entity in ("HCM", "HNI", "DAG"):
        frame = res.outputs[f"clean__{entity}"]
        assert isinstance(frame, pd.DataFrame)
        assert len(frame) == 2

    # Report mirrors the summary: one succeeded entry per item.
    report = res.outputs["_iteration_report"]
    assert [r["item"] for r in report] == ["HCM", "HNI", "DAG"]
    assert all(r["status"] == "succeeded" for r in report)


# --------------------------------------------------------------------------- #
# `over` as an input name resolving to a list
# --------------------------------------------------------------------------- #
def test_over_as_input_name():
    spec = _dedupe_spec("entities")
    res = asyncio.run(
        Interpreter().run_skill_spec(
            spec, {"entities": ["HCM", "HNI"], "raw": _dupe_df()}
        )
    )
    keys = set(res.outputs)
    assert {"clean__HCM", "clean__HNI"} <= keys
    assert "clean__DAG" not in keys  # only the two supplied entities
    assert res.outputs["_iteration_summary"] == {
        "total": 2, "succeeded": 2, "failed": 0, "simulated": 0,
    }


# --------------------------------------------------------------------------- #
# `over` invalid shapes -> InterpreterError
# --------------------------------------------------------------------------- #
def test_over_not_list_or_str_raises():
    spec = _dedupe_spec(5)  # neither a list nor an input name
    with pytest.raises(InterpreterError):
        asyncio.run(Interpreter().run_skill_spec(spec, {"raw": _dupe_df()}))


def test_over_input_name_not_a_list_raises():
    spec = _dedupe_spec("entities")  # names an input that isn't a list
    with pytest.raises(InterpreterError):
        asyncio.run(
            Interpreter().run_skill_spec(
                spec, {"entities": "HCM", "raw": _dupe_df()}
            )
        )


# --------------------------------------------------------------------------- #
# empty resolved list (via input name) -> fail-closed, NOT a silent green
# --------------------------------------------------------------------------- #
def test_over_empty_input_list_raises():
    """A foreach whose `over` input resolves to [] did no work — it must NOT
    return a green RunResult (would false-green the trial). Fail-closed."""
    spec = _dedupe_spec("entities")
    with pytest.raises(InterpreterError):
        asyncio.run(
            Interpreter().run_skill_spec(
                spec, {"entities": [], "raw": _dupe_df()}
            )
        )


# --------------------------------------------------------------------------- #
# duplicate items collapse to one output key -> data loss; reject up-front
# --------------------------------------------------------------------------- #
def test_duplicate_items_rejected():
    """Two items that stringify to the same suffix would silently clobber each
    other's output while the report claims both succeeded. Reject, don't lose."""
    spec = _dedupe_spec("entities")
    with pytest.raises(InterpreterError):
        asyncio.run(
            Interpreter().run_skill_spec(
                spec, {"entities": ["HCM", "HCM"], "raw": _dupe_df()}
            )
        )


def test_distinct_items_that_stringify_collide_rejected():
    """1 (int) and "1" (str) both stringify to "1" -> collision -> reject."""
    spec = _dedupe_spec("entities")
    with pytest.raises(InterpreterError):
        asyncio.run(
            Interpreter().run_skill_spec(
                spec, {"entities": [1, "1"], "raw": _dupe_df()}
            )
        )


# --------------------------------------------------------------------------- #
# custom output_suffix template is honored (not silently ignored)
# --------------------------------------------------------------------------- #
def test_output_suffix_template_honored():
    spec = _dedupe_spec(["HCM", "HNI"])
    spec["iteration"]["output_suffix"] = "_for_{item}"
    res = asyncio.run(Interpreter().run_skill_spec(spec, {"raw": _dupe_df()}))
    keys = set(res.outputs)
    assert {"clean_for_HCM", "clean_for_HNI"} <= keys
    # default suffix must NOT also appear when a template is given
    assert "clean__HCM" not in keys


def test_output_suffix_without_placeholder_appends_item():
    """A template lacking {item} still appends the item so keys stay unique."""
    spec = _dedupe_spec(["HCM", "HNI"])
    spec["iteration"]["output_suffix"] = "-"
    res = asyncio.run(Interpreter().run_skill_spec(spec, {"raw": _dupe_df()}))
    keys = set(res.outputs)
    assert {"clean-HCM", "clean-HNI"} <= keys


# --------------------------------------------------------------------------- #
# partial failure — run ALL items, report per-item failures (partial results)
# --------------------------------------------------------------------------- #
def test_partial_failure_reports_and_keeps_survivors():
    spec = {
        "skill_id": "a", "name": "A", "skill_type": "transform", "version": 1,
        "mission": "x",
        "iteration": {"over": ["HCM", "HNI", "DAG"], "as": "entity",
                      "bind_session_by": "entity"},
        "inputs": [{"name": "raw", "type": "table"}],
        "outputs": [{"name": "clean", "type": "table"}],
        "operations": [
            {"id": "op_gate", "kind": "entity_gate", "input_ref": "raw",
             "params": {"fail_for": "HNI"}}
        ],
    }
    # validate=False: entity_gate is a test-only kind outside the schema vocab.
    res = asyncio.run(
        Interpreter().run_skill_spec(spec, {"raw": _dupe_df()}, validate=False)
    )

    summary = res.outputs["_iteration_summary"]
    assert summary["total"] == 3
    assert summary["failed"] >= 1
    assert summary["succeeded"] >= 1
    assert summary["failed"] + summary["succeeded"] + summary["simulated"] == 3

    # Survivors fanned out; the failed item produced no output.
    assert "clean__HCM" in res.outputs
    assert "clean__DAG" in res.outputs
    assert "clean__HNI" not in res.outputs

    report = {r["item"]: r["status"] for r in res.outputs["_iteration_report"]}
    assert report["HNI"] == "failed"
    assert report["HCM"] == "succeeded"
    assert report["DAG"] == "succeeded"
    # A failed item carries its error detail for traceability.
    hni = next(r for r in res.outputs["_iteration_report"] if r["item"] == "HNI")
    assert "error" in hni


# --------------------------------------------------------------------------- #
# simulated-all — every item only lacked a live fetch -> single FetchNotAvailable
# --------------------------------------------------------------------------- #
def test_all_items_fetch_only_reraises_fetch_not_available():
    spec = {
        "skill_id": "f", "name": "F", "skill_type": "fetch", "version": 1,
        "mission": "x",
        "iteration": {"over": ["HCM", "HNI"], "as": "entity",
                      "bind_session_by": "entity"},
        "inputs": [],
        "outputs": [{"name": "data", "type": "table"}],
        "operations": [
            {"id": "op_f", "kind": "fetch",
             "params": {"source": "recording", "recording_id": "r"}}
        ],
    }
    with pytest.raises(FetchNotAvailable):
        asyncio.run(Interpreter().run_skill_spec(spec, {}))


# --------------------------------------------------------------------------- #
# non-iterated spec still works — normal single RunResult, no __suffix keys
# --------------------------------------------------------------------------- #
def test_non_iterated_spec_is_plain_runresult():
    spec = _dedupe_spec(["HCM"])  # start from the iterating spec...
    spec.pop("iteration")          # ...then strip the iteration block.
    res = asyncio.run(Interpreter().run_skill_spec(spec, {"raw": _dupe_df()}))

    assert "clean" in res.outputs
    assert isinstance(res.outputs["clean"], pd.DataFrame)
    assert len(res.outputs["clean"]) == 2
    # No iteration synthetics, no fan-out suffix keys.
    assert "_iteration_report" not in res.outputs
    assert "_iteration_summary" not in res.outputs
    assert not any("__" in k for k in res.outputs)
