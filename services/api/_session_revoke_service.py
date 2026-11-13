"""``POST /sessions/{id}/revoke`` — the atomic pre-revoke snapshot transaction.

Harness component: **Governance** (authorize + capture authority) + **Orchestration**
(one atomic unit).

The old route revoked first and let the client work out what to re-bind from
``bound_workers[0]`` — which is one row of up to FOUR owner shapes, and which the revoke
itself deletes. This service replaces that with a server snapshot taken BEFORE the
mutation, inside the SAME PostgreSQL transaction:

1. lock the source session row (tenant-scoped) — the authority for this decision;
2. authorize: coarse ``sessions.manage`` (route dependency) **plus** exact non-blank
   ``sessions.actor == principal.username`` OR ``principal.is_admin``. Actor/source are
   never inferred or back-filled from the caller, the bindings, the Host header or the UI;
3. lock + read every canonical owner (recordings, workflow bindings, worker bindings);
4. if owners exist and the legacy row has a blank actor/source_system → refuse with
   ``409 REMEDIATION_CONTEXT_MISSING`` **before any mutation**;
5. write the immutable pending descriptor (targets + hash + counts + 30-minute TTL);
6. mark the session revoked and remove the bindings.

Any failure raises, the transaction rolls back and NOTHING is revoked — a caller can
retry. A proven ZERO-owner session revokes with ``remediation_id: null`` (there is nothing
to repair); a blank-actor legacy row therefore needs an admin to reach even that path.

Legacy-vault note: the authority is the LOCKED PostgreSQL row whenever the session lives
in this database (always in production, where the vault is PostgreSQL-backed). The test
lane that pairs a real PostgreSQL store with the in-memory vault double has no such row;
there the vault's own tenant-scoped metadata read is the authority and the status write
goes through the vault. The owner/tenant gate is identical on both paths.
"""
from __future__ import annotations

import logging

from ._sessions_owner import may_write_session
from .errors import AppException, workflow_problem
from ..runtime.session_remediation import RemediationAction, build_remediation
from ..runtime.session_remediation_store import insert_pending, pending_id_for_session
from ..runtime.session_remediation_targets import (
    TargetResolutionError,
    resolve_targets,
    unbind_all,
)
from ..runtime.session_vault_metadata import revoke_session_row

logger = logging.getLogger("agentos.api.routes_sessions")

#: Where the UI returns to after a repair. Server-derived; the client never supplies it.
_RETURN_TO = "/sessions"


def session_not_found(session_id: str) -> AppException:
    """Tenant-scoped 404 — a cross-tenant session is INDISTINGUISHABLE from a missing one."""
    return workflow_problem(
        "SESSION_NOT_FOUND",
        detail="Không tìm thấy phiên đăng nhập.",
        detail_en="Login session not found.",
        resolution="Kiểm tra lại hoặc tải lại danh sách phiên đăng nhập.",
        resolution_en="Check again or reload the login session list.",
        scope="session", resource_id=session_id,
    )


def _permission_denied(session_id: str) -> AppException:
    return workflow_problem(
        "PERMISSION_DENIED",
        detail="Bạn không phải chủ sở hữu phiên đăng nhập này.",
        detail_en="You are not the owner of this login session.",
        resolution="Liên hệ chủ sở hữu phiên hoặc quản trị viên để thu hồi.",
        resolution_en="Ask the session owner or an administrator to revoke it.",
        scope="session", resource_id=session_id,
    )


def context_missing(session_id: str, *, reason: str) -> AppException:
    """``409 REMEDIATION_CONTEXT_MISSING`` — raised BEFORE any mutation."""
    logger.warning("remediation context missing for %s: %s", session_id, reason)
    return workflow_problem(
        "REMEDIATION_CONTEXT_MISSING",
        detail=(
            "Phiên đăng nhập này thiếu thông tin chủ sở hữu/cổng nên không thể thu hồi "
            "an toàn."
        ),
        detail_en=(
            "This login session is missing its owner/portal context, so it cannot be "
            "revoked safely."
        ),
        resolution=(
            "Nhờ quản trị viên gán lại chủ sở hữu cho phiên, hoặc tạo phiên mới rồi "
            "gỡ liên kết thủ công."
        ),
        resolution_en=(
            "Ask an administrator to reassign the session owner, or create a new session "
            "and re-bind manually."
        ),
        scope="session", resource_id=session_id,
    )


def _revoke_failed(session_id: str) -> AppException:
    return workflow_problem(
        "SESSION_REVOKE_FAILED",
        detail="Không thu hồi được phiên đăng nhập. Chưa có thay đổi nào được lưu.",
        detail_en="The login session could not be revoked. No change was saved.",
        resolution="Thử lại sau ít phút; nếu vẫn lỗi, liên hệ quản trị viên.",
        resolution_en="Retry in a few minutes; contact an administrator if it persists.",
        scope="session", resource_id=session_id,
    )


def _lock_session_row(conn, session_id: str, tenant_id: str) -> dict | None:
    """Lock the source/owner row, tenant-scoped. ``None`` when it is not in THIS DB."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT key, actor, source_system, tenant_id, revoked FROM sessions "
            "WHERE key = %s AND tenant_id = %s FOR UPDATE",
            (session_id, tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def _authorize(authority: dict, *, session_id: str, principal) -> tuple[str, str]:
    """Return ``(actor, source_system)`` for an authorized caller, else raise 403.

    An admin may revoke any session in scope. A human owner needs an EXACT non-blank
    ``actor`` match — a blank legacy actor can never equal a username, so a blank-actor row
    is admin-only by construction (never "assume the caller owns it").
    """
    actor = str(authority.get("actor") or "").strip()
    source_system = str(authority.get("source_system") or "").strip()
    if not may_write_session(actor, principal, blank_actor_admin_only=True):
        raise _permission_denied(session_id)
    return actor, source_system


def revoke_session_with_snapshot(*, session_id: str, principal, vault, store) -> dict:
    """Revoke ``session_id`` and return ``{status, session_key, remediation_id}``.

    ``remediation_id`` is non-null exactly when a complete pending descriptor was written.
    """
    from .auth import tenant_of

    tenant_id = tenant_of(principal)
    meta = vault.read_meta(session_id, tenant_id=tenant_id)
    if not meta:
        raise session_not_found(session_id)
    # TD-0075: track whether THIS revoke minted a NEW descriptor (vs reused a live one),
    # plus the audit-safe facts (hash + counts, never target detail), so the create can be
    # audited even when zero worker bindings were unbound.
    remediation_created = False
    remediation_hash: str | None = None
    remediation_counts: dict[str, int] | None = None
    try:
        with store._conn() as conn:
            locked = _lock_session_row(conn, session_id, tenant_id)
            authority = locked if locked is not None else dict(meta)
            actor, source_system = _authorize(
                authority, session_id=session_id, principal=principal
            )
            targets = resolve_targets(conn, session_key=session_id, tenant_id=tenant_id)
            remediation_id: str | None = None
            if targets:
                if not actor or not source_system:
                    # Owners exist but the row cannot say WHO may repair them / WHICH
                    # portal to re-login to. Refuse before touching anything.
                    raise context_missing(
                        session_id,
                        reason=("blank actor" if not actor else "blank source_system"),
                    )
                # A live descriptor already covers this session (a repeated revoke, or a
                # double-click): REUSE it. The FIRST snapshot is the complete one — it was
                # taken before the unbind, so it still carries the delegation fields this
                # pass can no longer see. Minting a second would also violate
                # ``uq_session_remediations_pending``.
                remediation_id = pending_id_for_session(
                    conn, tenant_id=tenant_id, session_key=session_id
                )
                if remediation_id is None:
                    descriptor = build_remediation(
                        action=RemediationAction.REBIND,
                        tenant_id=tenant_id,
                        owner_subject=actor,
                        source_session_key=session_id,
                        source_system=source_system,
                        targets=targets,
                        return_to=_RETURN_TO,
                    )
                    insert_pending(conn, descriptor)
                    remediation_id = descriptor.remediation_id
                    remediation_created = True
                    remediation_hash = descriptor.target_set_hash
                    remediation_counts = descriptor.counts
                    logger.info(
                        "session %s revoke snapshot %s: %s targets %s",
                        session_id, remediation_id, len(targets), descriptor.counts,
                    )
            revoked_here = revoke_session_row(conn, session_id, tenant_id=tenant_id)
            unbound = unbind_all(conn, session_key=session_id)
    except AppException:
        raise  # typed 404/403/409 — already the right answer, and already rolled back
    except (TargetResolutionError, ValueError) as exc:
        logger.warning("revoke snapshot refused for %s: %s", session_id, exc)
        raise context_missing(session_id, reason=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - classified: snapshot/revoke/unbind failure
        logger.exception("revoke transaction failed for %s: %s", session_id, exc)
        raise _revoke_failed(session_id) from exc

    if not revoked_here:
        # The session is not stored in THIS database (in-memory vault lane): apply the
        # same soft-delete + unbind through the vault so behaviour is identical.
        vault.revoke(session_id, actor=principal.username, tenant_id=tenant_id)
        for worker_id in vault.bound_workers(session_id):
            vault.unbind_worker(session_id, worker_id)
            unbound.append(worker_id)
    if remediation_created:
        # TD-0075: a descriptor CREATE is audited on its OWN, independent of the unbind —
        # a session with only recording/workflow targets creates a 30-minute grant but
        # unbinds NO worker binding, so the ``session.unbound`` audit below would never
        # fire and the grant would be uncaptured. Payload carries ids + set-hash + counts
        # only (no secret / no per-target detail).
        store.audit(
            actor=principal.username,
            event_type="session.remediation.created",
            payload={
                "remediation_id": remediation_id,
                "source_session_key": session_id,
                "target_set_hash": remediation_hash,
                "counts": remediation_counts,
            },
            tenant_id=tenant_id,
        )
    if unbound:
        store.audit(
            actor=principal.username, event_type="session.unbound",
            payload={"session_id": session_id, "workers": sorted(set(unbound)),
                     "remediation_id": remediation_id},
            tenant_id=tenant_id,
        )
    return {"status": "revoked", "session_key": session_id, "remediation_id": remediation_id}


__all__ = ["context_missing", "revoke_session_with_snapshot", "session_not_found"]
