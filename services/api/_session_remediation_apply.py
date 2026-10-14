"""``POST /session-remediations/{id}/apply`` — consume the snapshot, atomically.

Harness component: **Governance** (authorize) + **Validation** (prove the target set is
unchanged) + **Orchestration** (one transaction for every target).

Order of proof, each step fail-closed:

1. **Body** — ``{destination_session_key}`` only; an unknown field is ``422``.
2. **Descriptor** — loaded, then ``404 REMEDIATION_NOT_FOUND`` (unknown/cross-tenant,
   indistinguishable on purpose) · ``403 REMEDIATION_FORBIDDEN`` (same tenant, not the
   snapshot owner and not admin) · ``409 REMEDIATION_ALREADY_APPLIED``. TTL is audit
   metadata, never a gate. A migration restores the oldest original legacy ``expired``
   snapshot when no current pending/applied competitor exists.
3. **Destination snapshot** — same tenant, same owner, same portal, captured/non-revoked,
   unexpired session metadata and ``credential_generation`` are snapshotted without a lock.
4. **Destination liveness** — through the ONE session gate, outside locks, so "ready" means
   the same thing here as at run start. Anything not ``alive/VERIFIED`` is
   ``409 SESSION_NOT_READY`` and carries the typed ``session_outcomes[]`` rows.
5. **Mutation transaction** — re-lock the descriptor AND destination; re-check every
   destination authority/state/version field (including unchanged credential generation),
   re-assert the integrity hash AND per-surface counts, verify every surviving owner row
   still points at the source (``409 REMEDIATION_STALE``), re-point all targets, then consume
   the descriptor (``pending → applied`` guarded by ``state='pending'``). Any failure rolls
   the whole thing back.

The probe runs BETWEEN the two transactions on purpose: a browser probe can take 25 s and
must not be executed while holding row locks. Phase 3 re-proves the exact destination row
under ``FOR UPDATE``, so a transfer, revoke, recapture, portal edit or expiry crossing can
never reuse stale browser proof.
"""
from __future__ import annotations

import logging

from pydantic import ValidationError as PydanticValidationError

from .errors import AppException, workflow_problem
from ..runtime.log_redaction import redacted_cause
from ..runtime.session_remediation import target_counts, target_set_hash
from ..runtime.session_remediation_destination import (
    DestinationSessionSnapshot,
    changed_destination_fields,
    load_destination_snapshot,
)
from ..runtime.session_remediation_store import (
    RemediationStateError,
    load,
    mark_applied,
)
from ..runtime.session_remediation_targets import (
    TargetResolutionError,
    repoint_targets,
    verify_targets_still_point_at_source,
)

logger = logging.getLogger("agentops.api.routes_session_remediations")


def _problem(code: str, *, remediation_id: str, vi: str, en: str, fix_vi: str, fix_en: str,
             extensions: dict | None = None) -> AppException:
    return workflow_problem(
        code, detail=vi, detail_en=en, resolution=fix_vi, resolution_en=fix_en,
        scope="session", phase="remediation",
        phase_label="Khôi phục phiên", phase_label_en="Session repair",
        resource_id=remediation_id, extensions=extensions,
    )


def not_found(remediation_id: str) -> AppException:
    return _problem(
        "REMEDIATION_NOT_FOUND", remediation_id=remediation_id,
        vi="Không tìm thấy yêu cầu khôi phục phiên.",
        en="Session repair request not found.",
        fix_vi="Thu hồi lại phiên đăng nhập để tạo yêu cầu mới.",
        fix_en="Revoke the login session again to create a new request.",
    )


def forbidden(remediation_id: str) -> AppException:
    return _problem(
        "REMEDIATION_FORBIDDEN", remediation_id=remediation_id,
        vi="Bạn không có quyền với yêu cầu khôi phục phiên này.",
        en="You do not have permission for this session repair request.",
        fix_vi="Yêu cầu này thuộc về chủ sở hữu phiên gốc.",
        fix_en="This request belongs to the owner of the original session.",
    )


def expired(remediation_id: str) -> AppException:
    return _problem(
        "REMEDIATION_EXPIRED", remediation_id=remediation_id,
        vi="Yêu cầu khôi phục cũ này không phải yêu cầu đang hoạt động.",
        en="This legacy session repair request is not the active request.",
        fix_vi="Mở yêu cầu khôi phục hiện tại từ lần chạy bị từ chối.",
        fix_en="Open the current repair request from the blocked run.",
    )


def already_applied(remediation_id: str) -> AppException:
    return _problem(
        "REMEDIATION_ALREADY_APPLIED", remediation_id=remediation_id,
        vi="Yêu cầu khôi phục phiên này đã được áp dụng.",
        en="This session repair request has already been applied.",
        fix_vi="Tải lại danh sách phiên để xem liên kết hiện tại.",
        fix_en="Reload the session list to see the current bindings.",
    )


def _stale(remediation_id: str, reason: str) -> AppException:
    logger.warning("remediation %s is stale: %s", remediation_id, reason)
    return _problem(
        "REMEDIATION_STALE", remediation_id=remediation_id,
        vi="Danh sách liên kết đã thay đổi kể từ khi tạo yêu cầu khôi phục.",
        en="The binding set changed after this repair request was created.",
        fix_vi="Tải lại trang và thu hồi lại phiên để tạo yêu cầu mới.",
        fix_en="Reload the page and revoke the session again to create a new request.",
    )


def _portal_mismatch(remediation_id: str) -> AppException:
    return _problem(
        "SOURCE_SYSTEM_MISMATCH", remediation_id=remediation_id,
        vi="Phiên đăng nhập mới thuộc cổng khác với phiên gốc.",
        en="The new login session belongs to a different portal than the original.",
        fix_vi="Chọn hoặc tạo phiên đăng nhập trên đúng cổng của phiên gốc.",
        fix_en="Select or capture a login session on the same portal as the original.",
    )


def _not_ready(remediation_id: str, outcomes: list[dict]) -> AppException:
    return _problem(
        "SESSION_NOT_READY", remediation_id=remediation_id,
        vi="Phiên đăng nhập mới chưa sẵn sàng (chưa xác minh được đăng nhập).",
        en="The new login session is not ready (its login could not be verified).",
        fix_vi="Đăng nhập lại vào cổng rồi thử áp dụng lại.",
        fix_en="Log in to the portal again, then re-apply.",
        extensions={"session_outcomes": outcomes},
    )


def _apply_failed(remediation_id: str) -> AppException:
    return _problem(
        "REMEDIATION_APPLY_FAILED", remediation_id=remediation_id,
        vi="Không áp dụng được yêu cầu khôi phục. Không có thay đổi nào được lưu.",
        en="The repair could not be applied. No change was saved.",
        fix_vi="Thử lại sau ít phút; nếu vẫn lỗi, liên hệ quản trị viên.",
        fix_en="Retry in a few minutes; contact an administrator if it persists.",
    )


def load_authorized(conn, remediation_id: str, *, tenant_id: str, principal,
                    for_update: bool = False):
    """Load + authorize a descriptor. Returns ``(descriptor, applied_at, destination)``.

    Cross-tenant and unknown ids answer the SAME 404 — the caller must not be able to
    probe another tenant's id space. Within the tenant, only the snapshot's
    ``owner_subject`` (or an admin) may read it. A stored row the closed union/hash can no
    longer validate is ``409 REMEDIATION_STALE``: it is not repairable, and the harness
    never repairs a shape it cannot vouch for.
    """
    try:
        loaded = load(conn, remediation_id, for_update=for_update)
    except (PydanticValidationError, ValueError) as exc:
        # TD-0149: a validation error can echo the invalid stored field values into its
        # message; the ``reason`` here is logged by ``_stale``, so pass only the type.
        raise _stale(
            remediation_id, f"stored descriptor is invalid (exception_type={redacted_cause(exc)})"
        ) from exc
    if loaded is None:
        raise not_found(remediation_id)
    descriptor, applied_at, destination = loaded
    if descriptor.tenant_id != tenant_id:
        raise not_found(remediation_id)
    if not principal.is_admin and descriptor.owner_subject != principal.username:
        raise forbidden(remediation_id)
    return descriptor, applied_at, destination


def assert_consumable(descriptor) -> None:
    """Consumable iff the canonical lifecycle state is still ``pending``.

    ``expires_at`` is audit/forensic metadata only. Identity and the current destination
    proof authorize a repair; elapsed wall clock never does. The migration restores one
    original legacy ``expired`` snapshot per source when safe. Any duplicate/superseded
    legacy rows left ``expired`` remain non-active, while ``applied`` is one-time terminal.
    """
    from ..runtime.session_remediation import RemediationState

    if descriptor.is_consumable():
        return
    if descriptor.state is RemediationState.APPLIED:
        raise already_applied(descriptor.remediation_id)
    if descriptor.state is RemediationState.EXPIRED:
        raise expired(descriptor.remediation_id)


def _context_missing(remediation_id: str, reason: str) -> AppException:
    logger.warning("remediation %s context missing: %s", remediation_id, reason)
    return _problem(
        "REMEDIATION_CONTEXT_MISSING", remediation_id=remediation_id,
        vi="Phiên đăng nhập mới thiếu thông tin chủ sở hữu/cổng.",
        en="The new login session is missing its owner/portal context.",
        fix_vi="Tạo lại phiên đăng nhập từ trang Phiên đăng nhập rồi thử lại.",
        fix_en="Capture the login session again from the Sessions page, then retry.",
    )


def _assert_destination(
    snapshot: DestinationSessionSnapshot | None,
    descriptor,
    *,
    principal,
) -> DestinationSessionSnapshot:
    """Authorize one tenant-scoped destination snapshot without claiming liveness."""
    if snapshot is None:
        # Missing / cross-tenant is indistinguishable from a dead destination; this route
        # must not become an existence oracle for another tenant.
        raise _not_ready(descriptor.remediation_id, [])
    owner = str(snapshot.actor or "").strip()
    source_system = str(snapshot.source_system or "").strip()
    if not owner or not source_system:
        raise _context_missing(
            descriptor.remediation_id,
            f"destination {snapshot.key} has a blank "
            + ("actor" if not owner else "source_system"),
        )
    if not principal.is_admin and owner != descriptor.owner_subject:
        raise forbidden(descriptor.remediation_id)
    if source_system != descriptor.source_system:
        raise _portal_mismatch(descriptor.remediation_id)
    return snapshot


def _assert_destination_unchanged(
    before: DestinationSessionSnapshot,
    after: DestinationSessionSnapshot | None,
    descriptor,
    *,
    principal,
) -> DestinationSessionSnapshot:
    """Reject every authority/state/version drift before phase-3 target mutation."""
    if after is None:
        raise _not_ready(descriptor.remediation_id, [])
    changed = changed_destination_fields(before, after)
    if "actor" in changed:
        raise forbidden(descriptor.remediation_id)
    if "source_system" in changed:
        raise _portal_mismatch(descriptor.remediation_id)
    not_ready_fields = {
        "key",
        "tenant_id",
        "revoked",
        "status",
        "expires_at",
        "expiry_elapsed",
        "credential_generation",
    }
    if changed & not_ready_fields:
        logger.warning(
            "remediation %s destination proof invalidated; changed fields=%s",
            descriptor.remediation_id,
            sorted(changed & not_ready_fields),
        )
        raise _not_ready(descriptor.remediation_id, [])
    validated = _assert_destination(after, descriptor, principal=principal)
    if not validated.metadata_ready:
        raise _not_ready(descriptor.remediation_id, [])
    return validated


async def _assert_destination_live(vault, descriptor, destination_key: str, *,
                                   tenant_id: str) -> None:
    """Destination must be ``alive/VERIFIED`` through the ONE session gate."""
    from ..runtime.session_run_gate import GateLane, evaluate_session_gate

    verdict = await evaluate_session_gate(
        vault, [destination_key], tenant_id=tenant_id, lane=GateLane.INTERACTIVE
    )
    if verdict.blocked:
        raise _not_ready(descriptor.remediation_id, verdict.payload())


def _assert_snapshot_integrity(descriptor, *, expected_hash: str, expected_counts: dict) -> None:
    """The stored hash + per-surface counts must still describe this target set."""
    if target_set_hash(descriptor.binding_targets) != expected_hash:
        raise _stale(descriptor.remediation_id, "target_set_hash mismatch")
    if target_counts(descriptor.binding_targets) != expected_counts:
        raise _stale(descriptor.remediation_id, "target counts mismatch")


async def apply_remediation(*, remediation_id: str, destination_session_key: str,
                            principal, vault, store) -> dict:
    """Apply the snapshot onto ``destination_session_key`` and consume it."""
    from .auth import tenant_of

    tenant_id = tenant_of(principal)
    destination_key = (destination_session_key or "").strip()
    if not destination_key:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thiếu phiên đăng nhập mới để áp dụng.",
            detail_en="The destination login session is missing.",
            resolution="Chọn hoặc tạo phiên đăng nhập mới rồi thử lại.",
            resolution_en="Select or capture a new login session, then try again.",
            scope="session", resource_id=remediation_id, field="destination_session_key",
        )

    # ── phase 1: immutable descriptor + versioned destination snapshot ───────
    # Read-only by design: no row lock survives this transaction. The browser probe can
    # take 25 seconds, so every authority/state/version field is snapshotted now and
    # re-proved under lock in phase 3 instead of holding a lock across network I/O.
    with store._conn() as conn:
        descriptor, _applied_at, _dest = load_authorized(
            conn, remediation_id, tenant_id=tenant_id, principal=principal
        )
        assert_consumable(descriptor)
        expected_hash = descriptor.target_set_hash
        expected_counts = descriptor.counts
        destination_before = load_destination_snapshot(
            conn, session_key=destination_key, tenant_id=tenant_id
        )
    destination_before = _assert_destination(
        destination_before, descriptor, principal=principal
    )

    # ── phase 2: liveness (outside every lock — a probe can take 25 s) ───────
    await _assert_destination_live(vault, descriptor, destination_key, tenant_id=tenant_id)

    # ── phase 3: one transaction — re-prove, mutate every target, consume ────
    try:
        with store._conn() as conn:
            descriptor, _applied_at, _dest = load_authorized(
                conn, remediation_id, tenant_id=tenant_id, principal=principal,
                for_update=True,
            )
            assert_consumable(descriptor)
            destination_after = load_destination_snapshot(
                conn,
                session_key=destination_key,
                tenant_id=tenant_id,
                for_update=True,
            )
            _assert_destination_unchanged(
                destination_before, destination_after, descriptor, principal=principal
            )
            _assert_snapshot_integrity(
                descriptor, expected_hash=expected_hash, expected_counts=expected_counts
            )
            verify_targets_still_point_at_source(
                conn, descriptor.binding_targets,
                session_key=descriptor.source_session_key, tenant_id=tenant_id,
            )
            updated = repoint_targets(
                conn, descriptor.binding_targets,
                source_session_key=descriptor.source_session_key,
                destination_session_key=destination_key,
                tenant_id=tenant_id,
            )
            mark_applied(conn, remediation_id, destination_session_key=destination_key)
    except AppException:
        raise
    except TargetResolutionError as exc:
        # TD-0149: reason is log-only (the client sees a fixed message); pass the type.
        raise _stale(
            remediation_id, f"target resolution failed (exception_type={redacted_cause(exc)})"
        ) from exc
    except RemediationStateError as exc:
        # Lost a consumption race after the read-time check → the winner already applied.
        logger.warning(
            "remediation %s consumption race (exception_type=%s)",
            remediation_id, redacted_cause(exc),
        )
        raise already_applied(remediation_id) from exc
    except Exception as exc:  # noqa: BLE001 - classified: full rollback + typed 500
        # TD-0149: an unexpected failure here can be a psycopg error whose message embeds
        # the connection DSN. Log ONLY the exception type — no ``str(exc)`` and no
        # ``logger.exception`` traceback (whose final frame reprints the message). The full
        # transaction already rolled back; the type + remediation_id route diagnosis.
        logger.error(
            "remediation %s apply failed (exception_type=%s)",
            remediation_id, redacted_cause(exc),
        )
        raise _apply_failed(remediation_id) from exc

    store.audit(
        actor=principal.username, event_type="session.remediation.applied",
        payload={"remediation_id": remediation_id,
                 "source_session_key": descriptor.source_session_key,
                 "destination_session_key": destination_key, "updated": updated},
        tenant_id=tenant_id,
    )
    logger.info(
        "remediation %s applied: %s → %s %s",
        remediation_id, descriptor.source_session_key, destination_key, updated,
    )
    # TD-0077: phase 2 (``_assert_destination_live``) just PROVED this destination
    # alive/VERIFIED through the ONE session gate. Grant a one-time bypass so the FE's
    # mandatory post-apply re-probe is not rejected by the per-session probe cooldown with a
    # false 429 (the probe still runs — only the RATE limit is relaxed, once). Best-effort:
    # a grant failure only means the FE may see the normal cooldown, never a wrong verdict.
    from ._teams_rate_limit import grant_probe_bypass

    grant_probe_bypass(tenant_id, destination_key)
    return {
        "remediation_id": remediation_id,
        "state": "applied",
        "destination_session_key": destination_key,
        "updated": updated,
        "return_to": descriptor.return_to,
    }


__all__ = [
    "already_applied",
    "apply_remediation",
    "assert_consumable",
    "expired",
    "forbidden",
    "load_authorized",
    "not_found",
]
