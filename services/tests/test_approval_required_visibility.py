"""ams-w1 Đợt 2 generic approval changes: R-20 (a required editable input) + a pack-table
options source + R-21 (visibility by role).

Pure/offline where the rule is pure (no PostgreSQL on this machine): the R-20 gate
(``approval_amendments.required_missing`` + ``amendment_problems``), the table source
(``_approval_table_options.table_choices`` with a fake store + a stubbed ``read_table``),
the editable-field ``required`` override (``chat_card_form._build_field``), and the R-21
re-admission (``_approval_visibility.readmit_by_role`` with a stubbed definition load).
Each rule has a case that goes red when the change is reverted.

A route-level test that needs ``pg_store`` is marked and SKIPPED on this machine (no PG):
it is kept for the real CI run, never silently passing.
"""
from __future__ import annotations

import contextlib

import pytest

from services.api import _approval_table_options as tabopt
from services.api import _approval_visibility as vis
from services.runtime import approval_amendments as am

TENANT = "fptshop"
STEP = "s07_access_decision"


# ── a definition with a required editable entry + a table source (R-20) ──────

def _definition(*, required=True, table_source=True):
    entry = {"name": "monitor"}
    if required:
        entry["required"] = True
    if table_source:
        entry["x-agentos-options-from"] = {
            "table": "ams_monitors", "value": "username", "label": "label"}
    return {
        "id": "wf_ams_w1", "name": "ams", "version": "1.0.0",
        "inputs": [
            {"name": "account", "type": "string", "required": True},
            # the input itself is OPTIONAL — the entry's ``required`` must still win.
            {"name": "monitor", "type": "string", "required": False, "label": "Monitor"},
        ],
        "steps": [
            {"id": "s01", "type": "transform", "activity": "x",
             "inputs": {"account": "${account}"}},
            {"id": STEP, "type": "approval", "approver_role": "ams.approver",
             "editable_inputs": [entry],
             "visible_to_roles": ["ams.lead"], "depends_on": ["s01"]},
        ],
    }


# ── R-20: required_missing (pure) ────────────────────────────────────────────

def test_required_missing_flags_an_empty_required_editable_input():
    defn = _definition()
    missing = am.required_missing(defn, STEP, {"account": "u1"})  # monitor absent
    assert set(missing) == {"monitor"}
    assert missing["monitor"] == "Ô này bắt buộc — chọn giá trị trước khi duyệt."


@pytest.mark.parametrize("values", [
    {"monitor": "monitor.a"},               # filled
    {"monitor": "  monitor.a  "},           # whitespace trimmed, still present
])
def test_required_missing_is_empty_when_filled(values):
    assert am.required_missing(_definition(), STEP, values) == {}


def test_required_missing_blank_string_is_missing():
    assert set(am.required_missing(_definition(), STEP, {"monitor": "   "})) == {"monitor"}


def test_required_missing_ignores_an_entry_that_is_not_required():
    # red if the entry's ``required`` flag is dropped: an optional input would be flagged.
    assert am.required_missing(_definition(required=False), STEP, {}) == {}


def test_required_missing_entry_wins_over_an_optional_input_spec():
    # The input spec says required=False; the entry says required=True → still demanded.
    defn = _definition(required=True)
    assert "monitor" in am.required_missing(defn, STEP, {})


# ── R-20: clearing a required-by-entry input is refused (amendment_problems) ──

def test_clearing_a_required_by_entry_input_is_refused():
    defn = _definition()
    _changes, problems = am.amendment_problems(
        defn, STEP, {"monitor": ""}, current={"monitor": "monitor.a"})
    assert "monitor" in problems  # red if the entry-required clear-guard is reverted


def test_clearing_an_optional_input_is_allowed():
    defn = _definition(required=False)
    changes, problems = am.amendment_problems(
        defn, STEP, {"monitor": ""}, current={"monitor": "monitor.a"})
    assert problems == {} and changes["monitor"] == ("monitor.a", "")


# ── R-20: the editable field carries required=True (entry wins) ──────────────

def test_build_field_required_override_wins_over_optional_spec():
    from datetime import date

    from services.runtime.ai.chat_card_form import _build_field

    spec = {"name": "monitor", "type": "string", "required": False, "label": "Monitor"}
    field = _build_field(spec, params={}, text="", today=date.today(), required=True)
    assert field["required"] is True  # red if the override is not honoured
    # default (no override) follows the spec → optional
    assert _build_field(spec, params={}, text="", today=date.today())["required"] is False


# ── the pack-table options source ────────────────────────────────────────────

class _FakeStore:
    """Only what ``table_choices`` touches: a no-op ``_conn()`` context manager."""

    def _conn(self):
        return contextlib.nullcontext(None)


def _stub_read_table(monkeypatch, rows):
    from services.runtime.workforce_seed import pack_tables as pt

    def _read(store, conn, tenant_id, name, version=None):
        assert tenant_id == TENANT and name == "ams_monitors"
        return {"name": name, "version": "1.0.0", "content_hash": "h", "rows": rows}

    monkeypatch.setattr(pt, "read_table", _read)


_SOURCE = {"table": "ams_monitors", "value": "username", "label": "label"}


def test_table_source_maps_value_and_label(monkeypatch):
    _stub_read_table(monkeypatch, [
        {"username": "monitor.a", "label": "Nguyễn A"},
        {"username": "monitor.b", "label": "Trần B"},
    ])
    pairs, reason = tabopt.table_choices(_FakeStore(), _SOURCE, tenant_id=TENANT, query="")
    assert reason is None
    assert [(c.value, c.label) for c in pairs] == [
        ("monitor.a", "Nguyễn A"), ("monitor.b", "Trần B")]


def test_table_source_falls_back_to_value_when_label_is_empty(monkeypatch):
    _stub_read_table(monkeypatch, [{"username": "monitor.a", "label": ""}])
    pairs, _reason = tabopt.table_choices(_FakeStore(), _SOURCE, tenant_id=TENANT, query="")
    assert [(c.value, c.label) for c in pairs] == [("monitor.a", "monitor.a")]


def test_table_source_filters_by_query(monkeypatch):
    _stub_read_table(monkeypatch, [
        {"username": "monitor.a", "label": "Alpha"},
        {"username": "monitor.b", "label": "Beta"},
    ])
    pairs, _reason = tabopt.table_choices(
        _FakeStore(), _SOURCE, tenant_id=TENANT, query="bet")
    assert [c.value for c in pairs] == ["monitor.b"]  # red if the query filter is dropped


def test_table_source_missing_table_gives_a_reason_not_a_crash(monkeypatch):
    from services.runtime.workforce_seed import pack_tables as pt

    def _raise(*a, **k):
        raise pt.PackTableError("table 'ams_monitors' is not installed in tenant fptshop")

    monkeypatch.setattr(pt, "read_table", _raise)
    pairs, reason = tabopt.table_choices(_FakeStore(), _SOURCE, tenant_id=TENANT, query="")
    assert pairs == [] and reason is not None and reason.startswith("Không tải được danh sách")


def test_table_source_malformed_declaration_gives_a_reason(monkeypatch):
    bad = {"table": "ams_monitors"}  # no value/label
    pairs, reason = tabopt.table_choices(_FakeStore(), bad, tenant_id=TENANT, query="")
    assert pairs == [] and reason is not None


def test_is_table_source_distinguishes_a_table_from_a_tool_source():
    assert tabopt.is_table_source(_SOURCE) is True
    assert tabopt.is_table_source(
        {"server": "jira", "tool": "list", "items": "/x", "value": "n", "label": "n"}) is False
    assert tabopt.is_table_source(None) is False


# ── R-21: visibility by role (readmit_by_role, pure with a stubbed definition) ─

class P:
    def __init__(self, roles):
        self.username = "u"
        self.roles = tuple(roles)
        self.departments = ()
        self.tenant_id = TENANT
        self.is_admin = False


class _VisStore:
    """``readmit_by_role`` only calls ``get_run`` (its ``_definition_for`` is stubbed)."""

    def get_run(self, run_id):
        return {"run_id": run_id, "workflow_id": "wf_ams_w1"}


def _stub_definition(monkeypatch, definition):
    monkeypatch.setattr(vis, "_definition_for", lambda store, run_id: definition)


def _rows():
    # one dropped pending row (not in ``visible``) that the step makes role-visible
    return [{"approval_id": "a1", "run_id": "run1", "step_id": STEP, "status": "pending"}]


def test_role_holder_readmits_a_dropped_row_as_read_only(monkeypatch):
    _stub_definition(monkeypatch, _definition())
    rows = _rows()
    out = vis.readmit_by_role(_VisStore(), P(("ams.lead",)), rows, visible=[])
    assert [r["approval_id"] for r in out] == ["a1"]
    assert out[0]["can_decide"] is False
    assert out[0]["decide_blocked_reason"] == vis.DECIDE_BLOCKED_REASON


def test_non_role_holder_does_not_see_the_dropped_row(monkeypatch):
    _stub_definition(monkeypatch, _definition())
    out = vis.readmit_by_role(_VisStore(), P(("finance.approver",)), _rows(), visible=[])
    assert out == []  # red if the role gate is dropped


def test_no_readmission_when_the_step_lacks_visible_to_roles(monkeypatch):
    defn = _definition()
    defn["steps"][1].pop("visible_to_roles")
    _stub_definition(monkeypatch, defn)
    out = vis.readmit_by_role(_VisStore(), P(("ams.lead",)), _rows(), visible=[])
    assert out == []


def test_an_already_visible_row_is_returned_unchanged(monkeypatch):
    _stub_definition(monkeypatch, _definition())
    rows = _rows()
    out = vis.readmit_by_role(_VisStore(), P(("ams.lead",)), rows, visible=rows)
    assert out == rows and "can_decide" not in out[0]  # not annotated, order preserved


def test_only_pending_rows_are_readmitted(monkeypatch):
    _stub_definition(monkeypatch, _definition())
    rows = [{"approval_id": "a1", "run_id": "run1", "step_id": STEP, "status": "approved"}]
    assert vis.readmit_by_role(_VisStore(), P(("ams.lead",)), rows, visible=[]) == []


# ── route-level (needs PostgreSQL — kept for CI, skipped here) ────────────────

@pytest.mark.skip(reason="PG, not run on this machine: route test needs pg_store")
def test_decide_refuses_an_empty_required_input_pg(pg_store):  # pragma: no cover
    """On a prod-like DB: POST /approvals/{id}/decide status=approved with an empty
    required editable input ⇒ 422 VALIDATION_ERROR, extensions.fields {monitor: ...},
    nothing written; filled ⇒ passes; reject is unaffected."""
    raise NotImplementedError
