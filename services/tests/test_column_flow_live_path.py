"""T-15 wiring (spec v3-stage3-unblock câu 11): the per-step column gate must reach the
LIVE activate/feedback path, not only the engine. Review T-14/T-15 measured the motivating
session (ts_45bb979435d7: two upload roots, rename bridge, reconcile, then a predicate on
the ledger's original money column) at 0 issues WITHOUT ``source_columns`` — i.e. the
production caller never passed it. Red when ``_teams_contract`` stops supplying it."""
from __future__ import annotations

from unittest.mock import patch

from services.runtime.ai.sample_source_binding import source_columns_by_input
from services.tests.test_column_flow_gate import (
    BANK_COLUMNS,
    LEDGER_COLUMNS,
    SESSION_PREDICATE,
    _SESSION_EDGES,
    _session_specs,
)


def _teach_specs(predicate: str) -> list[dict]:
    """The same chain, with the upload roots typed the way the TEACH composer types them
    (``form_upload`` — what ``sample_source_binding.upload_inputs`` reads)."""
    specs = _session_specs(predicate)
    for spec in specs:
        if spec["skill_id"].startswith("ingest_"):
            spec["skill_type"] = "form_upload"
    return specs


def _session(predicate: str) -> dict:
    return {
        "session_id": "ts_live_path",
        "tenant_id": "fptshop",
        "skill_specs": _teach_specs(predicate),
        "current_graph": {"nodes": [{"id": s["skill_id"], "type": s["skill_type"],
                                     "data": {"label": s["name"]}}
                                    for s in _teach_specs(predicate)],
                          "edges": _SESSION_EDGES},
        # The Portal stores samples under ITS slot ids; the binder pairs them by slot id.
        "intake_spec": {"sample_columns": {
            "bank_upload": {"columns": BANK_COLUMNS, "files": [
                {"filename": "sao-ke.csv", "columns": BANK_COLUMNS}]},
            "ledger_upload": {"columns": LEDGER_COLUMNS, "files": [
                {"filename": "so-ke-toan.csv", "columns": LEDGER_COLUMNS}]},
        }},
    }


def test_root_headers_are_bound_per_declared_upload_input():
    sess = _session(SESSION_PREDICATE)
    assert source_columns_by_input(sess["skill_specs"], sess) == {
        "bank_upload": BANK_COLUMNS, "ledger_upload": LEDGER_COLUMNS}


def test_activate_path_passes_the_per_source_headers_to_the_gate():
    from services.api import _teams_contract

    seen: dict = {}
    real = __import__("services.runtime.ai.contract_validator",
                      fromlist=["contract_validate"]).contract_validate

    def spy(definition, **kwargs):
        seen.update(kwargs)
        return real(definition, **kwargs)

    sess = _session(SESSION_PREDICATE)
    with patch("services.runtime.ai.contract_validator.contract_validate", spy), \
         patch.object(_teams_contract, "_fetch_source_columns", lambda *a, **k: []), \
         patch.object(_teams_contract, "_resolve_fetch_recording_ids", lambda *a, **k: []):
        issues, _definition = _teams_contract._contract_issues_for_session(sess, "fptshop")
    assert seen.get("source_columns") == {
        "bank_upload": BANK_COLUMNS, "ledger_upload": LEDGER_COLUMNS}
    codes = [(i.get("code"), i.get("where")) for i in issues]
    assert ("COLUMN_NOT_IN_SAMPLE", "step:check_diff:op:findings") in codes
