"""Regression tests for the fail-closed real-trial readiness gate."""
from __future__ import annotations

from services.api import _teams_contract
from services.api.routes_teams_trial import _summarize_trial, _trial_readiness_block


def test_trial_readiness_gate_blocks_when_contract_evaluation_fails(monkeypatch):
    def fail_contract_check(_sess, _tenant_id):
        raise RuntimeError("contract backend unavailable")

    monkeypatch.setattr(
        _teams_contract,
        "_contract_issues_for_session",
        fail_contract_check,
    )

    verdict = _trial_readiness_block({"intake_spec": {}}, "tenant-a")

    assert verdict is not None
    assert verdict["overall_status"] == "not_ready"
    assert verdict["real_pass"] is False
    assert verdict["blocking"] == [{
        "code": "READINESS_CHECK_FAILED",
        "severity": "error",
        "where": "trial.readiness",
        "message": "Không thể xác minh trạng thái sẵn sàng; vui lòng thử lại.",
    }]


def test_trial_readiness_gate_allows_verified_ready_team(monkeypatch):
    monkeypatch.setattr(
        _teams_contract,
        "_contract_issues_for_session",
        lambda _sess, _tenant_id: ([], {"nodes": [], "edges": []}),
    )

    assert _trial_readiness_block({"intake_spec": {"unresolved": []}}, "tenant-a") is None


def test_trial_readiness_gate_preserves_unresolved_blockers(monkeypatch):
    monkeypatch.setattr(
        _teams_contract,
        "_contract_issues_for_session",
        lambda _sess, _tenant_id: ([], {"nodes": [], "edges": []}),
    )
    unresolved = [{"kind": "join_inputs", "step_id": "step-2"}]

    verdict = _trial_readiness_block(
        {"intake_spec": {"unresolved": unresolved}},
        "tenant-a",
    )

    assert verdict is not None
    assert verdict["not_ready"] is True
    assert verdict["unresolved"] == unresolved


def test_trial_readiness_gate_blocks_unsupported_report_format(monkeypatch):
    issue = {
        "code": "UNSUPPORTED_REPORT_FORMAT", "severity": "error",
        "where": "skill_specs[0].operations[0].params.format",
        "message": "Định dạng đầu ra ‘pages’ chưa được hỗ trợ.",
    }
    monkeypatch.setattr(
        _teams_contract, "_contract_issues_for_session",
        lambda _sess, _tenant_id: ([issue], {"nodes": [], "edges": []}),
    )

    verdict = _trial_readiness_block({"intake_spec": {}}, "tenant-a")

    assert verdict is not None
    assert verdict["blocking"] == [issue]


# ── Package 3A.4: producer-side key sets consumed by the typed FE trial API ──────
# These pin WHICH keys each POST /teams/{session_id}/trial branch emits, because the
# FE mapping distinguishes an ABSENT field from one present-but-empty. The typed
# consumer that motivated the pin lived in the legacy v2 FE app, deleted by TD-0407;
# the pin stays because it guards the WIRE shape for whichever client reads it next.
# Pure functions only — no store, no DB, no HTTP.

# The key set BOTH refusal branches emit (routes_teams_trial.py:71-80 and :83-97).
REFUSAL_KEYS = {
    "overall_status", "not_ready", "mode", "real_pass",
    "any_simulated", "unresolved", "blocking", "results",
}


def test_readiness_refusal_payload_key_set_is_exactly_what_the_typed_client_declares(monkeypatch):
    """The refusal branch carries `results`/`unresolved` PRESENT-BUT-EMPTY and omits the
    two executed-branch flags entirely, so the client's ``typeof x === 'boolean'`` guards
    skip them and the prior flags survive."""
    monkeypatch.setattr(
        _teams_contract,
        "_contract_issues_for_session",
        lambda _sess, _tenant_id: ([], {"nodes": [], "edges": []}),
    )

    verdict = _trial_readiness_block(
        {"intake_spec": {"unresolved": [{"kind": "source_choice", "step_id": "s1"}]}},
        "tenant-a",
    )

    assert verdict is not None
    assert set(verdict) == REFUSAL_KEYS
    # PRESENT-BUT-EMPTY, not absent: the key exists and holds an empty list.
    assert verdict["results"] == []
    # ABSENT, not False: the executed branch adds these two; the refusal branch never does.
    assert "sample_available" not in verdict
    assert "publish_gate_enabled" not in verdict
    # ...and no `canonical_issues` yet — the route merges that in around it.
    assert "canonical_issues" not in verdict


def test_fail_closed_refusal_emits_the_same_key_set_as_the_ready_path_refusal(monkeypatch):
    """The gate has TWO refusal branches (ready-path and the fail-closed ``except``). The
    FE keys off the SAME absence in both, so pin the fail-closed one to the identical key
    set: a flag added to only one branch would silently start overwriting the client's
    `publishGateEnforced`/`sampleAvailable` on a readiness failure."""
    def fail_contract_check(_sess, _tenant_id):
        raise RuntimeError("contract backend unavailable")

    monkeypatch.setattr(_teams_contract, "_contract_issues_for_session", fail_contract_check)

    verdict = _trial_readiness_block({"intake_spec": {}}, "tenant-a")

    assert verdict is not None
    assert set(verdict) == REFUSAL_KEYS
    assert verdict["results"] == []
    assert verdict["unresolved"] == []
    assert "sample_available" not in verdict
    assert "publish_gate_enabled" not in verdict
    assert "canonical_issues" not in verdict


def test_summarize_trial_persists_a_fixed_key_set_with_falsy_defaults():
    """`trial_status.{latest,mode_a,mode_b}` — the shape GET detail returns and the FE's
    ``TrialWireModeSummary`` reads. An absent runner field becomes an explicit ``None``
    (JSON ``null``) or ``False``, never a missing key, so the FE's green checks see a
    concrete falsy value rather than an absent one."""
    assert _summarize_trial({}) == {
        "overall_status": None,
        "mode": None,
        "real_pass": False,
        "any_simulated": False,
        "skills": [],
    }

    summary = _summarize_trial({
        "overall_status": "pass",
        "mode": "real_end_to_end",
        "real_pass": True,
        "any_simulated": False,
        "results": [{"skill_id": "a1", "status": "pass", "mode": "executed"}],
    })
    assert set(summary) == {"overall_status", "mode", "real_pass", "any_simulated", "skills"}
    assert summary["skills"] == [{"skill_id": "a1", "status": "pass", "mode": "executed"}]
    # A row missing every key still yields the three-key pair shape (explicit None).
    assert _summarize_trial({"results": [{}]})["skills"] == [
        {"skill_id": None, "status": None, "mode": None},
    ]
