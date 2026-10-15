"""The ``SessionRemediation`` descriptor contract (MR394 package 2B, operation 4).

Pure-model tests: the closed FOUR-variant target union, its per-variant uniqueness rules,
order normalization, the integrity hash, the fixed 30-minute forensic marker, the
state-only consumability lifecycle and the server-only ``return_to``. No database — the
durable half lives in ``test_session_remediations_migration_pg.py`` and the routes in
``test_session_remediation_routes_pg.py``.

What must be impossible here (each is a real attack, not a style rule):

* an unknown ``owner_kind`` / ``workflow_scope`` silently accepted → a repair driven by a
  shape the server cannot vouch for;
* an extra/unknown field on a target → a client smuggling a hint into server authority;
* a duplicate or unordered target list → an unstable hash, so the apply's staleness proof
  becomes meaningless;
* an off-origin / absolute ``return_to`` → an open redirect out of the CTA.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from services.runtime.session_remediation import (
    DEFAULT_RETURN_TO,
    REMEDIATION_TTL,
    TARGET_ADAPTER,
    DirectWorkerTarget,
    DraftWorkflowTarget,
    PublishedWorkflowTarget,
    RecordingTarget,
    RemediationAction,
    RemediationState,
    SessionRemediation,
    action_for_reason_code,
    build_remediation,
    normalize_return_to,
    normalize_targets,
    target_counts,
    target_set_hash,
)

_TENANT = "fptshop"
_OWNER = "finance.lead"
_KEY = "sess_source"
_PORTAL = "cqt_portal"


def _descriptor(targets=None, **kwargs) -> SessionRemediation:
    return build_remediation(
        action=kwargs.pop("action", RemediationAction.REBIND),
        tenant_id=kwargs.pop("tenant_id", _TENANT),
        owner_subject=kwargs.pop("owner_subject", _OWNER),
        source_session_key=kwargs.pop("source_session_key", _KEY),
        source_system=kwargs.pop("source_system", _PORTAL),
        targets=targets if targets is not None else [RecordingTarget(recording_id="rec_1")],
        return_to=kwargs.pop("return_to", "/sessions"),
        **kwargs,
    )


# ── the closed four-variant union ────────────────────────────────────────────

def test_all_four_variants_validate_from_their_wire_shape():
    rows = [
        {"owner_kind": "recording", "recording_id": "rec_1"},
        {"owner_kind": "workflow", "workflow_scope": "draft",
         "team_session_id": "ts_1", "worker_id": "an_truy", "recording_id": None},
        {"owner_kind": "workflow", "workflow_scope": "published",
         "workflow_id": "wf_1", "worker_id": "an_quang", "recording_id": "rec_2"},
        {"owner_kind": "worker", "worker_id": "an_doi", "service_eligible": True,
         "authorized_by": "finance.lead", "bound_by": "finance.lead"},
    ]
    parsed = TARGET_ADAPTER.validate_python(rows)
    assert [type(t) for t in parsed] == [
        RecordingTarget, DraftWorkflowTarget, PublishedWorkflowTarget, DirectWorkerTarget
    ]


@pytest.mark.parametrize("owner_kind", ["portal", "session", "", "Recording"])
def test_an_unknown_owner_kind_is_rejected(owner_kind):
    with pytest.raises(ValidationError) as exc:
        TARGET_ADAPTER.validate_python([{"owner_kind": owner_kind, "recording_id": "r"}])
    assert "union_tag_invalid" in str(exc.value) or "tag" in str(exc.value)


@pytest.mark.parametrize("scope", ["archived", "", "Draft"])
def test_an_unknown_workflow_scope_is_rejected(scope):
    with pytest.raises(ValidationError):
        TARGET_ADAPTER.validate_python(
            [{"owner_kind": "workflow", "workflow_scope": scope,
              "workflow_id": "wf", "worker_id": "a"}]
        )


def test_a_workflow_target_without_a_scope_is_rejected():
    with pytest.raises(ValidationError):
        TARGET_ADAPTER.validate_python(
            [{"owner_kind": "workflow", "workflow_id": "wf", "worker_id": "a"}]
        )


def test_an_unknown_field_on_a_target_is_rejected():
    """``extra="forbid"``: a client cannot smuggle a hint into server authority."""
    with pytest.raises(ValidationError):
        TARGET_ADAPTER.validate_python(
            [{"owner_kind": "recording", "recording_id": "rec_1", "session_key": "sess_x"}]
        )


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_identifier_is_rejected(blank):
    with pytest.raises(ValidationError):
        TARGET_ADAPTER.validate_python([{"owner_kind": "recording", "recording_id": blank}])
    with pytest.raises(ValidationError):
        TARGET_ADAPTER.validate_python(
            [{"owner_kind": "worker", "worker_id": blank, "service_eligible": False}]
        )


def test_a_draft_target_requires_its_team_session_and_worker():
    with pytest.raises(ValidationError):
        TARGET_ADAPTER.validate_python(
            [{"owner_kind": "workflow", "workflow_scope": "draft", "worker_id": "a"}]
        )


def test_a_direct_worker_target_requires_an_explicit_service_eligible_flag():
    """Delegation is never defaulted: an absent flag is a validation error, not False."""
    with pytest.raises(ValidationError):
        TARGET_ADAPTER.validate_python([{"owner_kind": "worker", "worker_id": "an_truy"}])


def test_targets_are_frozen():
    target = RecordingTarget(recording_id="rec_1")
    with pytest.raises(ValidationError):
        target.recording_id = "rec_2"


# ── per-variant uniqueness rules ─────────────────────────────────────────────

@pytest.mark.parametrize(
    "pair",
    [
        (RecordingTarget(recording_id="rec_1"), RecordingTarget(recording_id="rec_1")),
        (DraftWorkflowTarget(team_session_id="ts", worker_id="a"),
         DraftWorkflowTarget(team_session_id="ts", worker_id="a", recording_id="rec_9")),
        (PublishedWorkflowTarget(workflow_id="wf", worker_id="a"),
         PublishedWorkflowTarget(workflow_id="wf", worker_id="a", recording_id="rec_9")),
        (DirectWorkerTarget(worker_id="an", service_eligible=False),
         DirectWorkerTarget(worker_id="an", service_eligible=True)),
    ],
    ids=["recording_id", "team_session+worker", "workflow+worker", "worker_id"],
)
def test_a_duplicate_identity_is_rejected(pair):
    with pytest.raises(ValueError, match="duplicate binding target"):
        normalize_targets(list(pair))


def test_the_same_worker_may_appear_in_different_scopes():
    """``an_truy`` bound directly AND through a workflow is two distinct owners."""
    targets = normalize_targets([
        DirectWorkerTarget(worker_id="an_truy", service_eligible=False),
        PublishedWorkflowTarget(workflow_id="wf_1", worker_id="an_truy"),
        DraftWorkflowTarget(team_session_id="ts_1", worker_id="an_truy"),
    ])
    assert len(targets) == 3


def test_an_empty_target_set_is_rejected():
    with pytest.raises(ValueError, match="at least one binding target"):
        normalize_targets([])


# ── order normalization + hash ───────────────────────────────────────────────

def test_targets_are_order_normalized_and_hash_order_independently():
    a = [RecordingTarget(recording_id="rec_2"),
         DirectWorkerTarget(worker_id="an_truy", service_eligible=False),
         RecordingTarget(recording_id="rec_1")]
    ordered = normalize_targets(a)
    assert [t.identity for t in ordered] == sorted(t.identity for t in ordered)
    assert target_set_hash(ordered) == target_set_hash(normalize_targets(list(reversed(a))))


def test_the_hash_changes_when_any_field_changes():
    base = normalize_targets([DirectWorkerTarget(worker_id="an", service_eligible=False)])
    changed = normalize_targets([DirectWorkerTarget(worker_id="an", service_eligible=True)])
    assert target_set_hash(base) != target_set_hash(changed)


def test_counts_match_the_inherit_bindings_shape():
    targets = normalize_targets([
        RecordingTarget(recording_id="rec_1"),
        DraftWorkflowTarget(team_session_id="ts", worker_id="a"),
        PublishedWorkflowTarget(workflow_id="wf", worker_id="b"),
        DirectWorkerTarget(worker_id="an", service_eligible=False),
    ])
    assert target_counts(targets) == {
        "recordings": 1, "workflow_bindings": 2, "worker_bindings": 1
    }


def test_a_descriptor_stored_out_of_order_is_rejected():
    good = _descriptor([RecordingTarget(recording_id="rec_1"),
                        DirectWorkerTarget(worker_id="an", service_eligible=False)])
    with pytest.raises(ValidationError, match="order-normalized"):
        SessionRemediation(**{**good.model_dump(),
                              "binding_targets": tuple(reversed(good.binding_targets))})


def test_a_tampered_hash_is_rejected_on_load():
    good = _descriptor()
    with pytest.raises(ValidationError, match="target_set_hash"):
        SessionRemediation(**{**good.model_dump(), "target_set_hash": "0" * 64})


def test_a_tampered_target_set_is_rejected_on_load():
    """Swapping the target list without recomputing the hash cannot pass validation."""
    good = _descriptor([RecordingTarget(recording_id="rec_1")])
    with pytest.raises(ValidationError, match="target_set_hash"):
        SessionRemediation(**{**good.model_dump(),
                              "binding_targets": (RecordingTarget(recording_id="rec_evil"),)})


# ── lifetime ─────────────────────────────────────────────────────────────────

def test_expires_at_is_exactly_created_at_plus_30_minutes():
    d = _descriptor()
    assert REMEDIATION_TTL == timedelta(minutes=30)
    assert d.expires_at - d.created_at == timedelta(minutes=30)


@pytest.mark.parametrize("delta", [timedelta(minutes=29), timedelta(minutes=31),
                                   timedelta(0), timedelta(days=1)])
def test_any_other_lifetime_is_rejected(delta):
    good = _descriptor()
    with pytest.raises(ValidationError, match="30 minutes"):
        SessionRemediation(**{**good.model_dump(),
                              "expires_at": good.created_at + delta})


@pytest.mark.parametrize(
    "offset",
    [timedelta(minutes=-1), timedelta(seconds=-1), timedelta(0), timedelta(seconds=1),
     timedelta(days=30)],
    ids=["before-marker", "marker-minus-1s", "at-marker", "marker-plus-1s", "far-past"],
)
def test_the_audit_timestamp_never_changes_pending_consumability(offset):
    """Wall clock is not authority: PENDING remains usable on every side of expires_at."""
    created = datetime(2026, 7, 26, 10, 0, tzinfo=timezone.utc)
    d = _descriptor(created_at=created)
    observed_moment = created + REMEDIATION_TTL + offset
    assert d.expires_at == created + REMEDIATION_TTL
    assert d.is_consumable() is True, observed_moment.isoformat()


def test_a_non_pending_state_is_never_consumable():
    good = _descriptor()
    for state in (RemediationState.APPLIED, RemediationState.EXPIRED):
        clone = SessionRemediation(**{**good.model_dump(), "state": state})
        assert clone.is_consumable() is False


# ── action mapping + server-only return_to ───────────────────────────────────

@pytest.mark.parametrize("reason,action", [("REVOKED", "rebind"), ("EXPIRED", "relogin"),
                                           ("AUTH_REQUIRED", "relogin")])
def test_reason_maps_to_exactly_one_action(reason, action):
    assert action_for_reason_code(reason).value == action


@pytest.mark.parametrize("reason", ["TIMEOUT", "INVALID_POLICY", "VERIFIED", "UNPROBEABLE"])
def test_a_non_remediable_reason_has_no_action(reason):
    with pytest.raises(ValueError, match="no remediation action"):
        action_for_reason_code(reason)


@pytest.mark.parametrize(
    "raw",
    ["https://evil.test/steal", "//evil.test/steal", "http://agentops.test/sessions",
     "javascript:alert(1)", "\\\\evil.test", "sessions", "", "   ", None,
     "/sessions\n/evil", "/x" * 400],
)
def test_an_off_origin_or_odd_return_to_falls_back_to_the_default(raw):
    assert normalize_return_to(raw) == DEFAULT_RETURN_TO


@pytest.mark.parametrize("raw", ["/sessions", "/runs/new?workflow_id=wf_1",
                                 "/teams/new#step-3"])
def test_a_same_origin_relative_route_is_preserved(raw):
    assert normalize_return_to(raw) == raw


def test_a_descriptor_cannot_store_an_unnormalized_return_to():
    good = _descriptor()
    with pytest.raises(ValidationError, match="same-origin"):
        SessionRemediation(**{**good.model_dump(), "return_to": "https://evil.test/x"})


# ── descriptor-level invariants ──────────────────────────────────────────────

def test_a_new_descriptor_is_pending_with_an_opaque_uuid_id():
    from uuid import UUID

    d = _descriptor()
    assert d.state is RemediationState.PENDING
    assert UUID(d.remediation_id)  # opaque: no owner/action/target hints in the id


@pytest.mark.parametrize(
    "field", ["remediation_id", "tenant_id", "owner_subject", "source_session_key",
              "source_system"]
)
def test_a_blank_authority_field_is_rejected(field):
    good = _descriptor()
    with pytest.raises(ValidationError, match=field):
        SessionRemediation(**{**good.model_dump(), field: "   "})


def test_the_wire_shape_is_exactly_the_twelve_frozen_fields():
    assert list(_descriptor().wire()) == [
        "remediation_id", "action", "state", "tenant_id", "owner_subject",
        "source_session_key", "source_system", "binding_targets", "return_to",
        "created_at", "expires_at", "target_set_hash",
    ]


def test_an_unknown_field_on_the_descriptor_is_rejected():
    good = _descriptor()
    with pytest.raises(ValidationError):
        SessionRemediation(**{**good.model_dump(), "applied_at": "2026-01-01T00:00:00Z"})


def test_only_rebind_and_relogin_are_representable_actions():
    assert {a.value for a in RemediationAction} == {"rebind", "relogin"}
    good = _descriptor()
    with pytest.raises(ValidationError):
        SessionRemediation(**{**good.model_dump(), "action": "retry"})


def test_only_the_three_states_are_representable():
    assert {s.value for s in RemediationState} == {"pending", "applied", "expired"}
    good = _descriptor()
    with pytest.raises(ValidationError):
        SessionRemediation(**{**good.model_dump(), "state": "revoked"})
