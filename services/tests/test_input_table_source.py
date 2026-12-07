"""R-24 / T-19 (spec ams-inc-15-1-aegis) — a workflow INPUT may take its choices from a
pack table (``x-agentos-options-from: {"table","value","label"}``) on all four doors.

Red when reverted:
  * a malformed table source parses (missing / blank / non-string table, value, label);
  * the seed check refuses a well-formed table source (it would fail install) or accepts a
    malformed one; MCP sources are still checked as before;
  * the run form does not list the table rows in the MCP shape, or an unreadable table is
    a 500 instead of that input's own ``table_unavailable`` reason;
  * chat slot filling does not offer the rows, accepts a value outside them, or reads the
    table more than once per turn;
  * the hand-off check accepts a value outside the table, accepts one when the table
    cannot be read (fail-open), or reads another tenant's table.
Pure tests — ``pack_tables.read_table`` is stubbed; no PG needed. Synthetic data only.
"""
from __future__ import annotations

import asyncio
import contextlib

import pytest

from services.runtime.intent import slot_options
from services.runtime.intent.slots import spec_from_input
from services.runtime.tools import table_options as tabopt
from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY, OptionsSourceError
from services.runtime.triggers.targets import SpawnRefused, check_declared_inputs
from services.runtime.workforce_seed import pack_tables as pt

TENANT = "tenant-a"
SOURCE = {"table": "ref_groups", "value": "code", "label": "name"}
ROWS = [{"code": "G1", "name": "Nhóm một"}, {"code": "G2", "name": "Nhóm hai"},
        {"code": "G2", "name": "trùng"}, {"code": None, "name": "rỗng"}]


class _FakeStore:
    """Only what the table path touches: a no-op ``_conn()`` context manager."""

    def _conn(self):
        return contextlib.nullcontext(None)


@pytest.fixture
def reads(monkeypatch):
    seen: list[tuple[str, str]] = []

    def _read(store, conn, tenant_id, name, version=None):
        seen.append((tenant_id, name))
        if tenant_id != TENANT or name != "ref_groups":
            raise pt.PackTableError(f"table {name!r} is not installed in tenant {tenant_id}")
        return {"name": name, "version": "1.0.0", "content_hash": "h", "rows": ROWS}

    monkeypatch.setattr(pt, "read_table", _read)
    return seen


# ── parse ─────────────────────────────────────────────────────────────────────

def test_parse_ok():
    src = tabopt.parse_table_source(SOURCE)
    assert (src.table, src.value, src.label) == ("ref_groups", "code", "name")
    assert tabopt.is_table_source(SOURCE)
    assert not tabopt.is_table_source({"server": "s", "tool": "t"})


@pytest.mark.parametrize("raw", [
    "ref_groups", None, {"value": "code", "label": "name"},
    {"table": "ref_groups", "label": "name"}, {"table": "ref_groups", "value": "code"},
    {"table": "ref_groups", "value": "", "label": "name"},
    {"table": "ref_groups", "value": "code", "label": "  "},
    {"table": "ref_groups", "value": 3, "label": "name"},
    {"table": "  ", "value": "code", "label": "name"},
])
def test_parse_malformed_raises_with_reason(raw):
    with pytest.raises(OptionsSourceError) as err:
        tabopt.parse_table_source(raw)
    assert err.value.reason == tabopt.REASON_SOURCE_INVALID
    assert OPTIONS_FROM_KEY in str(err.value)


def test_strict_loader_maps_rows_and_names_unreadable_table(reads):
    got = tabopt.load_table_choices(None, SOURCE, tenant_id=TENANT)
    assert [(c.value, c.label) for c in got] == [("G1", "Nhóm một"), ("G2", "Nhóm hai")]
    with pytest.raises(tabopt.TableSourceError) as err:
        tabopt.load_table_choices(None, SOURCE, tenant_id="tenant-b")
    assert err.value.reason == "table_unavailable"
    assert str(err.value).startswith("Không tải được danh sách")


def test_api_module_is_the_same_source():
    from services.api import _approval_table_options as api_mod

    assert api_mod.table_choices is tabopt.table_choices
    assert api_mod.is_table_source is tabopt.is_table_source


# ── seed check ───────────────────────────────────────────────────────────────

def _defn(source):
    return {"inputs": [{"name": "group", "type": "string", OPTIONS_FROM_KEY: source}]}


def test_seed_check_accepts_a_table_from_any_pack():
    from services.runtime.workforce_seed.pack_checks import check_option_sources

    check_option_sources(_defn(SOURCE), {})  # table not in this pack — OQ-8: still OK


def test_seed_check_refuses_a_malformed_table_and_still_checks_mcp():
    from services.runtime.workforce_seed.pack_checks import check_option_sources

    with pytest.raises(ValueError, match="label"):
        check_option_sources(_defn({"table": "ref_groups", "value": "code"}), {})
    with pytest.raises(ValueError, match="does not declare"):
        check_option_sources(_defn({"server": "s", "tool": "t", "items": "/x",
                                    "value": "a", "label": "b"}), {})


# ── run form ─────────────────────────────────────────────────────────────────

def _run_form(inputs):
    from services.api._run_form_options import input_options

    return asyncio.run(input_options(_FakeStore(), {"inputs": inputs}, wf_id="wf",
                                     tenant_id=TENANT, token="tok", sub="u1"))


def test_run_form_lists_table_rows_in_the_mcp_shape(reads):
    out = _run_form([{"name": "group", OPTIONS_FROM_KEY: SOURCE},
                     {"name": "plain", "type": "string"}])
    assert out == {"options": {"group": {
        "choices": [{"value": "G1", "label": "Nhóm một", "hint": None},
                    {"value": "G2", "label": "Nhóm hai", "hint": None}],
        "error": None, "reason": None}}}


def test_run_form_unreadable_table_is_a_reason_not_a_500(reads):
    out = _run_form([{"name": "group", "label": "Nhóm", OPTIONS_FROM_KEY:
                      {**SOURCE, "table": "missing"}},
                     {"name": "bad", OPTIONS_FROM_KEY: {"table": "ref_groups"}}])
    group, bad = out["options"]["group"], out["options"]["bad"]
    assert group["choices"] == [] and group["reason"] == "table_unavailable"
    assert "Nhóm" in group["error"]
    assert bad["choices"] == [] and bad["reason"] == "source_invalid"


# ── chat slot filling ────────────────────────────────────────────────────────

SPECS = (spec_from_input({"name": "group", "label": "Nhóm", OPTIONS_FROM_KEY: SOURCE}),)


def _prepare(given):
    return slot_options.prepare(None, SPECS, label="workflow:wf", tenant_id=TENANT,
                                given=given, principal_token=None, principal_sub="u1")


def test_slot_accepts_a_label_and_offers_the_rows(reads):
    _specs, values, refs = _prepare({"group": "Nhóm hai"})
    assert values == {"group": "G2"}
    assert refs[slot_options.CHOICES_KEY] == {"group": [["G1", "Nhóm một"],
                                                        ["G2", "Nhóm hai"]]}
    assert reads == [(TENANT, "ref_groups")]  # one read per turn


def test_slot_refuses_a_value_outside_the_table(reads):
    _specs, values, refs = _prepare({"group": "G9"})
    assert "group" not in values
    assert "không có trong danh sách" in refs[slot_options.REASONS_KEY]["group"]


def test_slot_unreadable_table_leaves_the_slot_missing_with_a_reason(monkeypatch):
    def _raise(*a, **k):
        raise pt.PackTableError("not installed")

    monkeypatch.setattr(pt, "read_table", _raise)
    _specs, values, refs = _prepare({"group": "G1"})
    assert "group" not in values and "Nhóm" in refs[slot_options.REASONS_KEY]["group"]


# ── hand-off ─────────────────────────────────────────────────────────────────

HDEF = {"inputs": [{"name": "group", "type": "string", "required": True,
                    OPTIONS_FROM_KEY: SOURCE},
                   {"name": "groups", "type": "array", OPTIONS_FROM_KEY: SOURCE}]}


def test_handoff_accepts_values_of_the_table(reads):
    check_declared_inputs(HDEF, {"group": "G1", "groups": ["G1", "G2"]},
                          store=_FakeStore(), tenant_id=TENANT)
    assert set(reads) == {(TENANT, "ref_groups")}


@pytest.mark.parametrize("inputs", [{"group": "G9"}, {"group": "G1", "groups": ["G1", "X"]}])
def test_handoff_refuses_a_value_outside_the_table(reads, inputs):
    with pytest.raises(SpawnRefused) as err:
        check_declared_inputs(HDEF, inputs, store=_FakeStore(), tenant_id=TENANT)
    assert err.value.code == "HandoffInputInvalid" and "ref_groups" in str(err.value)


def test_handoff_reads_the_targets_tenant_and_fails_closed(reads):
    with pytest.raises(SpawnRefused) as err:  # other tenant ⇒ table unreadable ⇒ refused
        check_declared_inputs(HDEF, {"group": "G1"}, store=_FakeStore(), tenant_id="tenant-b")
    assert "Không tải được danh sách" in str(err.value)
    with pytest.raises(SpawnRefused):  # no store ⇒ cannot check ⇒ refused
        check_declared_inputs(HDEF, {"group": "G1"})


def test_handoff_without_a_table_source_needs_no_store():
    check_declared_inputs({"inputs": [{"name": "x", "type": "string"}]}, {"x": "any"})


# ── senior review (G8): the API door + a DB error is not a data problem ──────

def test_a_db_error_propagates_instead_of_a_permanent_refusal(monkeypatch):
    """A connection drop is transient: it must reach the hand-off activity as an error it
    retries, never as a non-retryable ``HandoffInputInvalid`` (red when the loader catches
    every exception again)."""
    class _DbDown(Exception):
        pass

    def _raise(*a, **k):
        raise _DbDown("connection lost")

    monkeypatch.setattr(pt, "read_table", _raise)
    with pytest.raises(_DbDown):
        tabopt.load_table_choices(None, SOURCE, tenant_id=TENANT)
    with pytest.raises(_DbDown):
        check_declared_inputs(HDEF, {"group": "G1"}, store=_FakeStore(), tenant_id=TENANT)
    # the approval card stays lenient: a reason, never a 500
    assert tabopt.table_choices(_FakeStore(), SOURCE, tenant_id=TENANT, query="") == (
        [], "Không tải được danh sách: _DbDown")


@pytest.mark.parametrize("inputs,reason", [({}, "required"), ({"group": " "}, "required"),
                                           ({"group": "G9"}, "enum"),
                                           ({"group": "G1", "groups": ["X"]}, "enum")])
def test_the_run_api_refuses_what_the_form_cannot_pick(reads, inputs, reason):
    """R-24(a): ``POST /runs`` (gate 3) answers a missing / outside-the-table value with the
    422 field error the Portal form reads — red when the gate is not called."""
    from fastapi import HTTPException

    from services.api._run_typed_inputs import typed_inputs

    with pytest.raises(HTTPException) as err:
        typed_inputs(HDEF, inputs, store=_FakeStore(), tenant_id=TENANT)
    assert err.value.status_code == 422
    (field,) = err.value.detail
    assert field["key"] in ("group", "groups") and field["reason"] == reason
    assert field["loc"][:2] == ["body", "inputs"]
    assert typed_inputs(HDEF, {"group": "G1", "groups": ["G2"]}, store=_FakeStore(),
                        tenant_id=TENANT) == {"group": "G1", "groups": ["G2"]}


def test_the_run_route_passes_its_store_and_tenant_to_gate_3():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "api" / "_run_start_flow.py").read_text("utf-8")
    assert "typed_inputs(_defn, req.inputs, store=store, tenant_id=_tid)" in src
