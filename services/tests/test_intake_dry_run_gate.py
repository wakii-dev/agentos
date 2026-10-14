"""Security-boundary regression tests for the intake dry-run → publish-gate bridge.

``_intake_dry_run.gate_trial_status_from_dry_run`` lets a FETCH-LESS intake team
(all uploads + transforms + report, NO recording-fetch agent) satisfy the Mode-B
publish gate from a GREEN dry-run on the user's real sample — because such a team
has no browser fetch a Mode-B replay could ever make "real". This is a privilege
path: it MUST NOT let a team that DOES have a recording-fetch agent publish on a
dry-run alone, and it MUST NOT promote a failed/simulated/non-green dry-run.

These pin those invariants directly against the two pure helpers (no FastAPI /
TestClient import chain — they run clean on Python 3.9, unlike test_routes_intake).
"""
from __future__ import annotations

from services.api._intake_dry_run import (
    definition_has_recording_fetch,
    gate_trial_status_from_dry_run,
)

# A real browser-recording fetch op (the shape build_portal_agent emits for a portal).
_REC_OP = {
    "source": "recording",
    "access_method": "browser_recording",
    "recording_id": "rec_pending_p",
}


def _fetch_definition() -> dict:
    """A built definition WITH a recording-fetch agent (a portal source)."""
    return {
        "steps": [
            {
                "id": "p",
                "config": {
                    "agent_spec": {
                        "agent_id": "p",
                        "operations": [
                            {"id": "op", "kind": "fetch", "params": dict(_REC_OP)}
                        ],
                    }
                },
            }
        ]
    }


def _upload_definition() -> dict:
    """A built definition with NO fetch — an upload→transform→report file team."""
    return {
        "steps": [
            {
                "id": "f",
                "config": {
                    "agent_spec": {
                        "agent_id": "f",
                        "operations": [{"id": "op", "kind": "ingest", "params": {}}],
                    }
                },
            }
        ]
    }


_GREEN = {
    "ok": True,
    "overall_status": "pass",
    "per_agent": [{"agent_id": "f", "status": "pass", "mode": "A"}],
}
_FAILED = {
    "ok": False,
    "overall_status": "fail",
    "per_agent": [{"agent_id": "f", "status": "fail", "mode": "A"}],
}
_PARTIAL = {"ok": True, "overall_status": "partial", "per_agent": []}
_SIMULATED = {
    "ok": True,
    "overall_status": "simulated",
    "per_agent": [{"agent_id": "f", "status": "simulated", "mode": "A"}],
}


# ── definition_has_recording_fetch — the detector the gate trusts ────────────────


def test_detector_true_for_fetch_team():
    assert definition_has_recording_fetch(_fetch_definition()) is True


def test_detector_false_for_upload_team():
    assert definition_has_recording_fetch(_upload_definition()) is False


def test_detector_fails_closed_on_none():
    """A non-dict definition is treated AS HAVING a fetch (the gate can never
    short-circuit on an input it could not understand)."""
    assert definition_has_recording_fetch(None) is True


def test_detector_fails_closed_on_non_dict():
    assert definition_has_recording_fetch("nope") is True  # type: ignore[arg-type]


# ── gate_trial_status_from_dry_run — the privilege path ─────────────────────────


def test_green_dry_run_does_NOT_satisfy_gate_for_a_fetch_team():
    """INVARIANT (security): a team WITH a recording-fetch agent can NEVER publish on a
    dry-run alone — it still needs the real Mode-B recording verification (the dry-run
    cannot fetch). Even a perfectly GREEN dry-run yields None (gate untouched)."""
    spec = {"intake": {}, "definition": _fetch_definition()}
    assert gate_trial_status_from_dry_run(spec, "t", "n", _GREEN) is None


def test_failed_dry_run_does_NOT_satisfy_gate():
    """INVARIANT: a failed dry-run never satisfies the gate, even for a fetch-less team."""
    spec = {"intake": {}, "definition": _upload_definition()}
    assert gate_trial_status_from_dry_run(spec, "t", "n", _FAILED) is None


def test_partial_dry_run_does_NOT_satisfy_gate():
    """INVARIANT: only overall_status == 'pass' qualifies — partial/incomplete blocks."""
    spec = {"intake": {}, "definition": _upload_definition()}
    assert gate_trial_status_from_dry_run(spec, "t", "n", _PARTIAL) is None


def test_simulated_dry_run_does_NOT_satisfy_gate():
    """INVARIANT: a 'simulated' overall_status is not a real green and never qualifies."""
    spec = {"intake": {}, "definition": _upload_definition()}
    assert gate_trial_status_from_dry_run(spec, "t", "n", _SIMULATED) is None


def test_ok_false_with_pass_status_does_NOT_satisfy_gate():
    """Defense-in-depth: ok=False blocks even if overall_status somehow reads 'pass'."""
    spec = {"intake": {}, "definition": _upload_definition()}
    data = {"ok": False, "overall_status": "pass", "per_agent": []}
    assert gate_trial_status_from_dry_run(spec, "t", "n", data) is None


def test_green_dry_run_satisfies_gate_for_fetch_less_team():
    """The intended path: a GREEN dry-run on a fetch-less upload team yields the EXACT
    gate-satisfying Mode-B shape `_publish_gate_block_reason` reads (real_pass=True,
    any_simulated=False, overall_status='pass')."""
    spec = {"intake": {}, "definition": _upload_definition()}
    out = gate_trial_status_from_dry_run(spec, "t", "n", _GREEN)
    assert out is not None
    assert out["overall_status"] == "pass"
    assert out["mode"] == "B"
    assert out["real_pass"] is True
    assert out["any_simulated"] is False
    assert out["via"] == "intake_dry_run"


def test_synthesized_status_passes_the_publish_gate():
    """End-to-end on the gate itself: the synthesized Mode-B status, dropped into
    trial_status, makes `_publish_gate_block_reason` return None (publish allowed) — and
    the fetch-team / failed-run cases that returned None above keep the gate blocking."""
    from services.api.routes_teams import _publish_gate_block_reason

    spec = {"intake": {}, "definition": _upload_definition()}
    gate_status = gate_trial_status_from_dry_run(spec, "t", "n", _GREEN)
    assert _publish_gate_block_reason({"mode_b": gate_status}) is None

    # A fetch team got None above → gate stays blocked (no mode_b).
    assert _publish_gate_block_reason({"mode_b": None}) is not None
    # A simulated mode_b never passes stage 2.
    assert _publish_gate_block_reason(
        {"mode_b": {"real_pass": False, "any_simulated": True}}
    ) is not None


# ── DURABLE fetch-less dry-run gate (P1(b)): the gate verdict survives a wizard
#    propose/graph-op reset of trial_status when the activate chain is byte-identical. ──
def test_dry_run_gate_signature_is_chain_sensitive():
    """The signature keys ONLY on the runnable op-chain (cosmetic workflow_id/name excluded),
    so the SAME chain → same signature, a DIFFERENT chain → different (no stale-green)."""
    from services.api._intake_dry_run import dry_run_gate_signature

    a = _upload_definition()
    a2 = {**_upload_definition(), "id": "different_wf_id", "name": "Renamed"}
    b = _fetch_definition()
    assert dry_run_gate_signature(a) == dry_run_gate_signature(a2), "cosmetic-only change keeps the signature"
    assert dry_run_gate_signature(a) != dry_run_gate_signature(b), "a different chain changes the signature"
    assert dry_run_gate_signature(None) is None
    assert dry_run_gate_signature({"steps": []}) is None


def test_durable_dry_run_gate_survives_trial_status_reset():
    """``_intake_dry_run_gate_satisfies`` opens the publish gate for the EXACT verified chain
    even when ``trial_status`` was reset (the wizard propose/graph-op stale-green guard), and
    REFUSES a chain whose signature no longer matches (a real edit must re-verify)."""
    from services.api.routes_teams import _intake_dry_run_gate_satisfies, _publish_gate_block_reason
    from services.api._intake_dry_run import dry_run_gate_signature

    verified = _upload_definition()
    sig = dry_run_gate_signature(verified)
    # The wizard reset trial_status to {} → the standard gate blocks…
    assert _publish_gate_block_reason({}) is not None
    # …but the durable marker (persisted by the green dry-run) satisfies it for the SAME chain.
    sess_ok = {"intake_dry_run_gate": {"signature": sig}}
    assert _intake_dry_run_gate_satisfies(sess_ok, verified) is True
    # A DIFFERENT chain being activated → signature mismatch → NOT satisfied (no stale-green).
    assert _intake_dry_run_gate_satisfies(sess_ok, _fetch_definition()) is False
    # No marker / no definition → fail-closed.
    assert _intake_dry_run_gate_satisfies({}, verified) is False
    assert _intake_dry_run_gate_satisfies(sess_ok, None) is False


def test_durable_gate_is_bound_to_sample_revision_sheet_and_golden():
    from copy import deepcopy

    from services.api._intake_definition import (
        dry_run_gate_signature, dry_run_verification_fingerprint,
    )
    from services.api._teams_gates import _intake_dry_run_gate_satisfies

    definition = _upload_definition()
    spec = {"source_samples": {"Sales": {
        "kind": "upload", "revision": 1,
        "files": [{"sha256": "a" * 64, "sheet_used": "Sheet1"}],
    }}}
    golden = {"sha256": "b" * 64, "keys": ["id"], "tolerance": 0.01}
    gate = {
        "signature": dry_run_gate_signature(definition),
        "fingerprint": dry_run_verification_fingerprint(definition, spec, golden),
        "golden": golden,
    }
    assert _intake_dry_run_gate_satisfies(
        {"intake_spec": spec, "intake_dry_run_gate": gate}, definition,
    )
    for change in ("revision", "sheet", "bytes"):
        edited = deepcopy(spec)
        entry = edited["source_samples"]["Sales"]
        if change == "revision":
            entry["revision"] += 1
        elif change == "sheet":
            entry["files"][0]["sheet_used"] = "Sheet2"
        else:
            entry["files"][0]["sha256"] = "c" * 64
        assert not _intake_dry_run_gate_satisfies(
            {"intake_spec": edited, "intake_dry_run_gate": gate}, definition,
        )
    assert not _intake_dry_run_gate_satisfies(
        {"intake_spec": spec, "intake_dry_run_gate": {"signature": gate["signature"]}},
        definition,
    )


def test_dry_run_mode_b_summary_cannot_bypass_stale_fingerprint():
    from services.api._teams_gates import publish_gate_block_for_session
    from services.api._intake_definition import (
        dry_run_gate_signature, dry_run_verification_fingerprint,
    )

    definition = _upload_definition()
    old_spec = {"source_samples": {"A": {"kind": "upload", "revision": 1,
                                      "files": [{"sha256": "a" * 64}]}}}
    gate = {"signature": dry_run_gate_signature(definition),
            "fingerprint": dry_run_verification_fingerprint(definition, old_spec)}
    status = {"mode_b": {"overall_status": "pass", "real_pass": True,
                         "via": "intake_dry_run"}}
    assert publish_gate_block_for_session(
        {"intake_spec": old_spec, "intake_dry_run_gate": gate,
         "trial_status": status}, definition,
    ) is None
    changed = {"source_samples": {"A": {"kind": "upload", "revision": 2,
                                       "files": [{"sha256": "b" * 64}]}}}
    blocked = publish_gate_block_for_session(
        {"intake_spec": changed, "intake_dry_run_gate": gate,
         "trial_status": status}, definition,
    )
    assert blocked is not None and blocked["error"] == "TRIAL_REAL_REQUIRED"
