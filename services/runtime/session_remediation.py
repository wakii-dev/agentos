"""``SessionRemediation`` — the durable descriptor behind an opaque remediation id.

Harness component: **Governance** (who may repair what) + **Validation** (the closed
target union and the integrity hash).

A revoke DELETES the bindings that answer "what used this session?", so the repair
authority has to be captured BEFORE the mutation and carry everything the later apply
needs — including its own authorization. Three properties make that safe:

1. **Immutable authority.** ``tenant_id`` + ``owner_subject`` are snapshotted, so the
   descriptor is authorizable after the source session row is soft-deleted. Authority is
   never re-derived from the caller, the surviving bindings, the Host header or the UI.
2. **A closed target union.** Every owner shape is one of exactly four variants
   (Pydantic v2 nested discriminated union: ``owner_kind`` then ``workflow_scope``), so
   an unknown/extra/blank field is a validation error rather than a silently ignored
   hint. Validated before insert AND after load.
3. **An order-normalized set + hash.** ``binding_targets`` is stored in one canonical
   order and ``target_set_hash`` is the SHA-256 of that canonical JSON, so the apply can
   prove the target set is byte-for-byte the one the owner was shown.

The CTA carries ONLY ``remediation_id``. ``action``, ``return_to``, the owner and the
targets are server state, never client input — a caller cannot ask to re-point a
recording it does not own, and cannot redirect the browser off-origin.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

#: Fixed audit/forensic correlation window stamped on every descriptor.  This timestamp is
#: NOT an authorization deadline; consumability is governed only by lifecycle state.
REMEDIATION_TTL = timedelta(minutes=30)

#: Fallback route when no server-derived route is available. Same-origin, relative.
DEFAULT_RETURN_TO = "/sessions"

_MAX_RETURN_TO = 512


class RemediationAction(StrEnum):
    """Closed action set — the subset of ``RecommendedAction`` that has a descriptor."""

    REBIND = "rebind"
    RELOGIN = "relogin"


class RemediationState(StrEnum):
    """Canonical lifecycle is ``pending → applied``; ``expired`` is legacy compatibility.

    A reconciliation migration may restore one original legacy ``expired`` snapshot to
    ``pending``.  ``applied`` is always terminal and replay-safe.
    """

    PENDING = "pending"
    APPLIED = "applied"
    EXPIRED = "expired"


class OwnerKind(StrEnum):
    RECORDING = "recording"
    WORKFLOW = "workflow"
    WORKER = "worker"


class WorkflowScope(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


def _non_blank(value: str, field: str) -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{field} must be a non-blank string")
    return text


class _Target(BaseModel):
    """Base for every owner variant: frozen, extra-forbidding, blank-rejecting."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class RecordingTarget(_Target):
    """A taught recording that replays with this session.

    Uniqueness: ``recording_id`` — exactly one ``skill_recordings`` row.
    """

    owner_kind: Literal["recording"] = "recording"
    recording_id: str

    @model_validator(mode="after")
    def _validate(self) -> RecordingTarget:
        _non_blank(self.recording_id, "recording_id")
        return self

    @property
    def identity(self) -> tuple[str, ...]:
        return ("recording", self.recording_id)


class DraftWorkflowTarget(_Target):
    """A wizard/draft workflow binding.

    Uniqueness: ``(team_session_id, worker_id)`` — exactly one draft binding
    (``workflow_session_bindings`` partial unique ``idx_wsb_draft_worker``).
    """

    owner_kind: Literal["workflow"] = "workflow"
    workflow_scope: Literal["draft"] = "draft"
    team_session_id: str
    worker_id: str
    recording_id: str | None = None

    @model_validator(mode="after")
    def _validate(self) -> DraftWorkflowTarget:
        _non_blank(self.team_session_id, "team_session_id")
        _non_blank(self.worker_id, "worker_id")
        if self.recording_id is not None:
            _non_blank(self.recording_id, "recording_id")
        return self

    @property
    def identity(self) -> tuple[str, ...]:
        return ("workflow", "draft", self.team_session_id, self.worker_id)


class PublishedWorkflowTarget(_Target):
    """A published workflow binding.

    Uniqueness: ``(workflow_id, worker_id)`` — exactly one published binding
    (``workflow_session_bindings`` partial unique ``idx_wsb_workflow_worker``).
    """

    owner_kind: Literal["workflow"] = "workflow"
    workflow_scope: Literal["published"] = "published"
    workflow_id: str
    worker_id: str
    recording_id: str | None = None

    @model_validator(mode="after")
    def _validate(self) -> PublishedWorkflowTarget:
        _non_blank(self.workflow_id, "workflow_id")
        _non_blank(self.worker_id, "worker_id")
        if self.recording_id is not None:
            _non_blank(self.recording_id, "recording_id")
        return self

    @property
    def identity(self) -> tuple[str, ...]:
        return ("workflow", "published", self.workflow_id, self.worker_id)


class DirectWorkerTarget(_Target):
    """A legacy global ``session_worker_binding`` row.

    Uniqueness: ``worker_id`` — exactly one source binding. The delegation fields are
    preserved because the revoke DELETES the row: without them a re-bind would silently
    drop an owner's unattended-reuse authorization (``service_eligible`` /
    ``authorized_by``) or its forensic ``bound_by``.
    """

    owner_kind: Literal["worker"] = "worker"
    worker_id: str
    service_eligible: bool
    authorized_by: str | None = None
    bound_by: str | None = None

    @model_validator(mode="after")
    def _validate(self) -> DirectWorkerTarget:
        _non_blank(self.worker_id, "worker_id")
        return self

    @property
    def identity(self) -> tuple[str, ...]:
        return ("worker", self.worker_id)


# Nested discriminated union (Pydantic v2): ``owner_kind`` selects recording / workflow /
# worker, and inside "workflow" ``workflow_scope`` selects draft / published. An unknown
# tag raises ``union_tag_invalid`` instead of falling through to a best-effort match.
WorkflowTarget = Annotated[
    DraftWorkflowTarget | PublishedWorkflowTarget, Field(discriminator="workflow_scope")
]
BindingTarget = Annotated[
    RecordingTarget | WorkflowTarget | DirectWorkerTarget, Field(discriminator="owner_kind")
]

TARGET_ADAPTER: TypeAdapter[list[BindingTarget]] = TypeAdapter(list[BindingTarget])


def normalize_targets(targets) -> tuple:
    """Validate + order-normalize a target set (the ONE canonical ordering).

    Sorted by ``identity``, which is unique per variant, so the same owner set always
    hashes to the same value regardless of the order the owner tables were read in.
    Raises ``ValueError`` for an empty set or a duplicate identity.
    """
    validated = TARGET_ADAPTER.validate_python(
        [t if isinstance(t, dict) else t.model_dump() for t in (targets or [])]
    )
    if not validated:
        raise ValueError("a remediation descriptor needs at least one binding target")
    ordered = tuple(sorted(validated, key=lambda t: t.identity))
    identities = [t.identity for t in ordered]
    if len(set(identities)) != len(identities):
        raise ValueError(f"duplicate binding target: {identities}")
    return ordered


def target_payload(targets) -> list[dict]:
    """Canonical JSON-able form of a normalized target set (what JSONB stores)."""
    return [t.model_dump(mode="json") for t in targets]


def target_set_hash(targets) -> str:
    """SHA-256 over the canonical JSON of the normalized target set."""
    canonical = json.dumps(target_payload(targets), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def target_counts(targets) -> dict[str, int]:
    """Per-surface counts, in the same shape ``SessionVault.inherit_bindings`` returns."""
    counts = {"recordings": 0, "workflow_bindings": 0, "worker_bindings": 0}
    for target in targets:
        if isinstance(target, RecordingTarget):
            counts["recordings"] += 1
        elif isinstance(target, DirectWorkerTarget):
            counts["worker_bindings"] += 1
        else:
            counts["workflow_bindings"] += 1
    return counts


def normalize_return_to(raw: str | None) -> str:
    """Server-derived, same-origin, relative route — or the safe default.

    Rejects (falls back) rather than sanitizing halfway: anything with a scheme, an
    authority (``//host``), a backslash, control characters or whitespace cannot become a
    redirect off this origin. The value is server state; the client never supplies it.
    """
    text = (raw or "").strip()
    if not text or len(text) > _MAX_RETURN_TO:
        return DEFAULT_RETURN_TO
    if any(ch.isspace() or ord(ch) < 0x20 for ch in text):
        return DEFAULT_RETURN_TO
    if "\\" in text or ":" in text.split("?", 1)[0].split("#", 1)[0]:
        return DEFAULT_RETURN_TO
    if not text.startswith("/") or text.startswith("//"):
        return DEFAULT_RETURN_TO
    return text


def action_for_reason_code(reason: str) -> RemediationAction:
    """``REVOKED`` → rebind; ``EXPIRED``/``AUTH_REQUIRED`` → relogin.

    The single mapping, expressed over the probe reason NAME so this module stays free of
    a runtime import cycle with the probe types.
    """
    if reason == "REVOKED":
        return RemediationAction.REBIND
    if reason in ("EXPIRED", "AUTH_REQUIRED"):
        return RemediationAction.RELOGIN
    raise ValueError(f"{reason} has no remediation action")


class SessionRemediation(BaseModel):
    """The descriptor. Field order is the frozen wire order of ``GET`` responses."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    remediation_id: str
    action: RemediationAction
    state: RemediationState
    tenant_id: str
    owner_subject: str
    source_session_key: str
    source_system: str
    binding_targets: tuple[BindingTarget, ...]
    return_to: str
    created_at: datetime
    # Audit/forensic marker (created_at + 30m), retained for historical correlation only.
    # It never gates lookup or apply.
    expires_at: datetime
    target_set_hash: str

    @model_validator(mode="after")
    def _coherent(self) -> SessionRemediation:
        for field in (
            "remediation_id", "tenant_id", "owner_subject",
            "source_session_key", "source_system", "return_to",
        ):
            _non_blank(getattr(self, field), field)
        if self.expires_at - self.created_at != REMEDIATION_TTL:
            raise ValueError("expires_at audit marker must equal created_at + 30 minutes")
        if not self.binding_targets:
            raise ValueError("a remediation descriptor needs at least one binding target")
        identities = [t.identity for t in self.binding_targets]
        if len(set(identities)) != len(identities):
            raise ValueError(f"duplicate binding target: {identities}")
        if list(identities) != sorted(identities):
            raise ValueError("binding_targets must be stored order-normalized")
        expected = target_set_hash(self.binding_targets)
        if self.target_set_hash != expected:
            raise ValueError("target_set_hash does not match binding_targets")
        if self.return_to != normalize_return_to(self.return_to):
            raise ValueError("return_to must be a normalized same-origin relative route")
        return self

    @property
    def counts(self) -> dict[str, int]:
        return target_counts(self.binding_targets)

    def is_consumable(self) -> bool:
        """Lifecycle authority only: every ``pending`` descriptor is consumable."""
        return self.state is RemediationState.PENDING

    def wire(self) -> dict:
        """The exact ``GET /session-remediations/{id}`` ``data`` payload."""
        return self.model_dump(mode="json")


def build_remediation(
    *,
    action: RemediationAction,
    tenant_id: str,
    owner_subject: str,
    source_session_key: str,
    source_system: str,
    targets,
    return_to: str | None,
    created_at: datetime | None = None,
    remediation_id: str | None = None,
) -> SessionRemediation:
    """Mint a PENDING descriptor and stamp its fixed 30-minute audit marker."""
    ordered = normalize_targets(targets)
    created = created_at or datetime.now(timezone.utc)
    return SessionRemediation(
        remediation_id=remediation_id or str(uuid4()),
        action=action,
        state=RemediationState.PENDING,
        tenant_id=tenant_id,
        owner_subject=owner_subject,
        source_session_key=source_session_key,
        source_system=source_system,
        binding_targets=ordered,
        return_to=normalize_return_to(return_to),
        created_at=created,
        expires_at=created + REMEDIATION_TTL,
        target_set_hash=target_set_hash(ordered),
    )


__all__ = [
    "DEFAULT_RETURN_TO",
    "REMEDIATION_TTL",
    "TARGET_ADAPTER",
    "BindingTarget",
    "DirectWorkerTarget",
    "DraftWorkflowTarget",
    "OwnerKind",
    "PublishedWorkflowTarget",
    "RecordingTarget",
    "RemediationAction",
    "RemediationState",
    "SessionRemediation",
    "WorkflowScope",
    "action_for_reason_code",
    "build_remediation",
    "normalize_return_to",
    "normalize_targets",
    "target_counts",
    "target_payload",
    "target_set_hash",
]
