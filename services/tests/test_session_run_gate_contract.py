"""Contract tests for the run-rejection row and the ONE session gate (MR394 2B, op 3).

What is frozen here:

* ``RunSessionOutcome`` = ``ProbeOutcome`` (six required fields) + exactly
  ``remediation_id`` and ``recommended_action`` — nothing else, and no ``alive``.
* the reason → action table (``rebind`` / ``relogin`` / ``retry`` / ``configure``), which
  is exhaustive over every blocking reason and refuses ``VERIFIED``;
* ``remediation_id`` non-null ONLY for a remediable action;
* the refusal code: ``SESSION_EXPIRED`` when ANY row is positively dead (mixed
  dead+unknown included), else ``SESSION_NOT_READY``;
* the single operation-4 seam that will supply ``remediation_id``;
* that no PRODUCTION module resolves liveness through the legacy dead-only adapters.

Pure unit (no browser, no HTTP) — the route/no-dispatch proofs live in
``test_session_gate_no_dispatch_pg.py``.
"""
from __future__ import annotations

import ast
import pathlib

import pytest
from pydantic import ValidationError

from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeReason,
    ProbeStatus,
    TargetSource,
    make_outcome,
)
from services.runtime.session_run_gate import (
    SESSION_EXPIRED,
    SESSION_NOT_READY,
    GateLane,
    build_blocking_rows,
    gate_code,
)
from services.runtime.session_run_outcome import (
    REMEDIABLE_ACTIONS,
    RecommendedAction,
    RunSessionOutcome,
    action_for_reason,
    run_session_outcome,
)

_SERVICES = pathlib.Path(__file__).resolve().parents[1]

# reason → (expected action, expected status) — the frozen normative table.
_EXPECTED = {
    ProbeReason.REVOKED: (RecommendedAction.REBIND, ProbeStatus.DEAD),
    ProbeReason.EXPIRED: (RecommendedAction.RELOGIN, ProbeStatus.DEAD),
    ProbeReason.AUTH_REQUIRED: (RecommendedAction.RELOGIN, ProbeStatus.DEAD),
    ProbeReason.TIMEOUT: (RecommendedAction.RETRY, ProbeStatus.UNKNOWN),
    ProbeReason.PROBE_UNAVAILABLE: (RecommendedAction.RETRY, ProbeStatus.UNKNOWN),
    ProbeReason.NAVIGATION_ERROR: (RecommendedAction.RETRY, ProbeStatus.UNKNOWN),
    ProbeReason.SETTLE_CAP_EXHAUSTED: (RecommendedAction.RETRY, ProbeStatus.UNKNOWN),
    ProbeReason.INVALID_POLICY: (RecommendedAction.CONFIGURE, ProbeStatus.UNKNOWN),
    ProbeReason.UNPROBEABLE: (RecommendedAction.CONFIGURE, ProbeStatus.UNKNOWN),
    # Tier-4 differential: the target served the anonymous open too, so no auth-delta
    # exists to read. Deterministic — a retry re-runs the same comparison and gets the
    # same nothing — so the owner must make the target verifiable: CONFIGURE, not RETRY.
    ProbeReason.NOT_AUTH_GATED: (RecommendedAction.CONFIGURE, ProbeStatus.UNKNOWN),
}

_EVIDENCE = {
    ProbeReason.REVOKED: EvidenceKind.METADATA,
    ProbeReason.EXPIRED: EvidenceKind.METADATA,
    ProbeReason.AUTH_REQUIRED: EvidenceKind.AUTH_URL,
    ProbeReason.TIMEOUT: EvidenceKind.INFRA,
    ProbeReason.PROBE_UNAVAILABLE: EvidenceKind.INFRA,
    ProbeReason.NAVIGATION_ERROR: EvidenceKind.INFRA,
    ProbeReason.SETTLE_CAP_EXHAUSTED: EvidenceKind.NONE,
    ProbeReason.INVALID_POLICY: EvidenceKind.NONE,
    ProbeReason.UNPROBEABLE: EvidenceKind.NONE,
    # No delta was observable, so there is no evidence to name — the coherence rule in
    # ``session_probe_types`` allows only NONE here.
    ProbeReason.NOT_AUTH_GATED: EvidenceKind.NONE,
}


def _outcome(reason: ProbeReason, key: str = "sess_x"):
    return make_outcome(
        key, reason=reason, target_source=TargetSource.CATALOG,
        evidence_kind=_EVIDENCE[reason],
    )


# ── the row shape ───────────────────────────────────────────────────────────

def test_row_has_exactly_the_probe_fields_plus_the_two_routing_fields():
    row = run_session_outcome(_outcome(ProbeReason.REVOKED))
    assert set(row.model_dump()) == {
        "session_key", "status", "reason", "checked_at", "target_source",
        "evidence_kind", "remediation_id", "recommended_action",
    }


def test_no_alive_field_anywhere_on_the_row():
    dumped = run_session_outcome(_outcome(ProbeReason.EXPIRED)).model_dump(mode="json")
    assert "alive" not in dumped
    assert "alive" not in RunSessionOutcome.model_fields


def test_row_serializes_every_enum_as_its_plain_string():
    dumped = run_session_outcome(_outcome(ProbeReason.AUTH_REQUIRED)).model_dump(mode="json")
    assert dumped["status"] == "dead"
    assert dumped["reason"] == "AUTH_REQUIRED"
    assert dumped["target_source"] == "catalog"
    assert dumped["evidence_kind"] == "auth_url"
    assert dumped["recommended_action"] == "relogin"
    assert dumped["remediation_id"] is None


def test_recommended_action_values_are_exactly_the_four_frozen_strings():
    assert [a.value for a in RecommendedAction] == ["rebind", "relogin", "retry", "configure"]
    assert {a.value for a in REMEDIABLE_ACTIONS} == {"rebind", "relogin"}


def test_row_rejects_an_extra_field():
    with pytest.raises(ValidationError):
        RunSessionOutcome(
            **_outcome(ProbeReason.REVOKED).model_dump(),
            recommended_action=RecommendedAction.REBIND,
            escalate=True,
        )


def test_row_is_frozen():
    row = run_session_outcome(_outcome(ProbeReason.REVOKED))
    with pytest.raises(ValidationError):
        row.recommended_action = RecommendedAction.RETRY


# ── the reason → action table ───────────────────────────────────────────────

@pytest.mark.parametrize("reason", sorted(_EXPECTED, key=lambda r: r.value))
def test_every_blocking_reason_maps_to_its_frozen_action_and_status(reason):
    want_action, want_status = _EXPECTED[reason]
    row = run_session_outcome(_outcome(reason))
    assert (row.recommended_action, row.status) == (want_action, want_status)
    assert action_for_reason(reason) is want_action


def test_the_table_covers_every_blocking_reason_and_refuses_verified():
    assert set(_EXPECTED) == set(ProbeReason) - {ProbeReason.VERIFIED}
    with pytest.raises(ValueError):
        action_for_reason(ProbeReason.VERIFIED)


def test_an_alive_outcome_is_never_a_rejection_row():
    alive = make_outcome(
        "sess_alive", reason=ProbeReason.VERIFIED,
        target_source=TargetSource.CATALOG, evidence_kind=EvidenceKind.SUCCESS_PATTERN,
    )
    with pytest.raises(ValueError):
        run_session_outcome(alive)


def test_a_mismatched_action_is_rejected_at_construction():
    with pytest.raises(ValidationError):
        RunSessionOutcome(
            **_outcome(ProbeReason.REVOKED).model_dump(),
            recommended_action=RecommendedAction.RETRY,
        )


def test_an_incoherent_probe_triple_is_still_rejected_through_the_subclass():
    """The inherited status↔reason↔evidence validator must survive subclassing."""
    with pytest.raises(ValidationError):
        RunSessionOutcome(
            session_key="s", status=ProbeStatus.ALIVE, reason=ProbeReason.TIMEOUT,
            checked_at="2026-07-26T00:00:00+00:00", target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.INFRA, recommended_action=RecommendedAction.RETRY,
        )


# ── remediation_id ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("reason", [ProbeReason.REVOKED, ProbeReason.EXPIRED,
                                    ProbeReason.AUTH_REQUIRED])
def test_a_remediable_row_may_carry_a_remediation_id(reason):
    row = run_session_outcome(_outcome(reason), remediation_id="rem_123")
    assert row.remediation_id == "rem_123"


@pytest.mark.parametrize("reason", [ProbeReason.TIMEOUT, ProbeReason.PROBE_UNAVAILABLE,
                                    ProbeReason.NAVIGATION_ERROR,
                                    ProbeReason.SETTLE_CAP_EXHAUSTED,
                                    ProbeReason.INVALID_POLICY, ProbeReason.UNPROBEABLE])
def test_a_non_remediable_row_can_never_carry_a_remediation_id(reason):
    # The builder drops it …
    assert run_session_outcome(_outcome(reason), remediation_id="rem_123").remediation_id is None
    # … and the model refuses it outright, so no other producer can sneak one in.
    with pytest.raises(ValidationError):
        RunSessionOutcome(
            **_outcome(reason).model_dump(),
            recommended_action=action_for_reason(reason),
            remediation_id="rem_123",
        )


def test_a_blank_remediation_id_is_rejected_rather_than_stored():
    with pytest.raises(ValidationError):
        RunSessionOutcome(
            **_outcome(ProbeReason.REVOKED).model_dump(),
            recommended_action=RecommendedAction.REBIND,
            remediation_id="   ",
        )


# ── the operation-4 seam ────────────────────────────────────────────────────

def test_the_seam_answers_none_when_no_descriptor_exists():
    """Operation 4 filled the seam from ``session_remediations``; with no snapshot for this
    key (any action) it still answers ``None`` — a refusal without a dead-end CTA. The
    populated path is proved against real PostgreSQL in
    ``test_session_remediation_revoke_pg.py``."""
    from services.runtime.session_remediation_ref import pending_remediation_id

    for action in RecommendedAction:
        assert pending_remediation_id(
            tenant_id="fptshop", session_key="sess_x", action=action
        ) is None


def test_the_seam_has_exactly_one_production_call_site():
    """Operation 4 must only have to change ``session_remediation_ref``."""
    callers = []
    for path in sorted(_SERVICES.rglob("*.py")):
        if "tests" in path.parts or "node_modules" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "pending_remediation_id" in text and path.name != "session_remediation_ref.py":
            callers.append(str(path.relative_to(_SERVICES)))
    assert callers == ["runtime/session_run_gate.py"], callers


# ── the refusal code ────────────────────────────────────────────────────────

def test_nothing_blocking_has_no_code():
    assert gate_code(()) is None
    alive = make_outcome("s", reason=ProbeReason.VERIFIED,
                         target_source=TargetSource.CATALOG,
                         evidence_kind=EvidenceKind.SUCCESS_PATTERN)
    rows = build_blocking_rows({"s": alive}, tenant_id="fptshop")
    assert rows == ()
    assert gate_code(rows) is None


def test_any_dead_row_is_session_expired():
    rows = build_blocking_rows({"d": _outcome(ProbeReason.EXPIRED, "d")}, tenant_id="t")
    assert gate_code(rows) == SESSION_EXPIRED == "SESSION_EXPIRED"


def test_unknown_only_is_session_not_ready():
    rows = build_blocking_rows(
        {"u1": _outcome(ProbeReason.TIMEOUT, "u1"),
         "u2": _outcome(ProbeReason.UNPROBEABLE, "u2")},
        tenant_id="t",
    )
    assert {r.status for r in rows} == {ProbeStatus.UNKNOWN}
    assert gate_code(rows) == SESSION_NOT_READY == "SESSION_NOT_READY"


def test_mixed_dead_and_unknown_is_session_expired_and_keeps_every_keyed_row():
    outcomes = {
        "u": _outcome(ProbeReason.PROBE_UNAVAILABLE, "u"),
        "d": _outcome(ProbeReason.REVOKED, "d"),
    }
    rows = build_blocking_rows(outcomes, tenant_id="t")
    assert gate_code(rows) == SESSION_EXPIRED
    assert [r.session_key for r in rows] == ["d", "u"]  # deterministic key order
    assert [r.recommended_action.value for r in rows] == ["rebind", "retry"]


def test_alive_rows_are_excluded_but_blocking_siblings_are_kept():
    outcomes = {
        "alive": make_outcome("alive", reason=ProbeReason.VERIFIED,
                              target_source=TargetSource.CATALOG,
                              evidence_kind=EvidenceKind.SUCCESS_PATTERN),
        "dead": _outcome(ProbeReason.EXPIRED, "dead"),
    }
    rows = build_blocking_rows(outcomes, tenant_id="t")
    assert [r.session_key for r in rows] == ["dead"]


# ── lanes + the empty-key pass ──────────────────────────────────────────────

def test_the_four_dispatch_lanes_are_named():
    assert [lane.value for lane in GateLane] == [
        "interactive", "scheduled", "trial", "worker",
    ]


def test_no_keys_is_a_pass_and_never_probes():
    import asyncio

    from services.runtime.session_run_gate import evaluate_session_gate

    class _ForbiddenVault:
        def probe_context(self, *a, **k):  # pragma: no cover - must never run
            raise AssertionError("a keyless gate must not touch the vault")

    verdict = asyncio.run(evaluate_session_gate(
        _ForbiddenVault(), [], tenant_id="fptshop", lane=GateLane.INTERACTIVE,
    ))
    assert (verdict.blocked, verdict.code, verdict.payload()) == (False, None, [])


# ── the legacy dead-only producers have no production caller left ───────────

_LEGACY_PRODUCERS = ("check_liveness", "probe_liveness")
# The adapters' own modules (they define them) and the facade that re-exports them.
_ALLOWED = {
    "runtime/session_gate.py", "runtime/session_reconcile.py",
    "runtime/session_preflight.py",
}


def test_no_production_module_imports_the_legacy_dead_only_producers():
    """A dead-only producer degrades unknown to "not dead" — the exact fail-open hole
    package 2B closes. Both adapters are kept for their reason vocabulary / frozen
    export surface, but NO production module may resolve liveness through them again."""
    offenders: list[tuple[str, str]] = []
    for path in sorted(_SERVICES.rglob("*.py")):
        if "tests" in path.parts or "node_modules" in path.parts:
            continue
        rel = str(path.relative_to(_SERVICES))
        if rel in _ALLOWED:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name in _LEGACY_PRODUCERS:
                        offenders.append((rel, alias.name))
    assert not offenders, f"legacy dead-only producer re-introduced: {offenders}"


def test_the_run_gate_resolves_the_one_keyed_producer():
    """The gate must go through ``session_reconcile.probe_outcomes`` →
    ``session_outcome.probe_session_outcomes`` and nothing else."""
    src = (_SERVICES / "runtime" / "session_run_gate.py").read_text(encoding="utf-8")
    assert "from .session_reconcile import probe_outcomes" in src
    assert "check_liveness" not in src and "probe_liveness" not in src
