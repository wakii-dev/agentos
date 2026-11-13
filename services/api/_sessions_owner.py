"""Session ownership gate — the ONE predicate every ``/sessions/*`` write shares.

Spec: ``docs/specs/v3-stage3-unblock.html`` O-4 / T-5 (B's answer to question 4 = **A**:
*"chặn — chỉ chủ phiên, hoặc quản trị viên, được ghi đè"*).

Extracted verbatim from ``routes_sessions_bindings._authorize_owner_or_403``: same
``workflow_problem`` codes, same bilingual detail/resolution copy, same 404-before-403
ordering. The move exists because the rule had ONE implementation and TWO populations of
caller — the four binding routes used it, while ``POST /sessions/{id}/capture`` (board
finding B-1, proven red on HEAD) was gated on ``sessions.manage`` + tenant alone, so a
colleague in the same chain could overwrite a teammate's stored portal credentials. One
owner of the rule, no second path (rules.md §13.1.3).

Why its own leaf module rather than a helper on either route file: ``routes_sessions``
owns the vault accessors that ``routes_sessions_bindings`` imports, so hosting the gate in
either direction forces a lazy in-function import to dodge the cycle (what
``GET /sessions/{id}`` used to do). This module imports no route module, so BOTH import it
at top level.

TD-0549: ``_session_revoke_service`` used to carry its own in-transaction variant of the
rule. Both callers now go through :func:`may_write_session`; the one real difference
between them — whether a blank legacy ``actor`` is admin-only — is an explicit keyword,
not a second predicate.
"""
from __future__ import annotations

from .auth import Principal
from .errors import workflow_problem


def may_write_session(actor, p: Principal, *, blank_actor_admin_only: bool) -> bool:
    """THE owner-or-admin predicate for a login-session row (TD-0549).

    ``platform.admin`` may always proceed. Otherwise the caller must be the row's
    ``actor`` (compared stripped). ``blank_actor_admin_only=True`` makes a blank legacy
    actor admin-only by rule rather than by accident: a blank actor never matches, even
    for a principal whose username is itself blank — the caller never "assumes it owns"
    an unowned row. Callers must choose the flag explicitly.
    """
    if p.is_admin:
        return True
    owner = str(actor or "").strip()
    if blank_actor_admin_only and not owner:
        return False
    return owner == p.username


def assert_session_owner(meta: dict, p: Principal, session_id: str, *,
                         blank_actor_admin_only: bool = False) -> None:
    """Enforce that ``p`` owns this session row — or is a platform admin.

    A login session carries one human's portal credentials, so every write to it (capture,
    rename, bind-worker, service-authorize, inherit-from) belongs to its owner.
    ``platform.admin`` keeps the operate-on-behalf door open (B: *"quản trị viên vẫn làm hộ
    được"*), which is why the gate is owner-OR-admin rather than owner-only.

    This is the THIRD, per-row gate: the route's ``require_permission`` dependency already
    checked the role and the tenant-scoped meta read already checked the chain. Raises
    403 ``PERMISSION_DENIED``; returns ``None`` when the caller may proceed.
    """
    if not may_write_session(meta.get("actor"), p,
                             blank_actor_admin_only=blank_actor_admin_only):
        raise workflow_problem(
            "PERMISSION_DENIED",
            detail="Bạn không phải chủ sở hữu phiên đăng nhập này.",
            detail_en="You are not the owner of this login session.",
            resolution="Chỉ chủ sở hữu phiên hoặc quản trị viên mới thực hiện được thao tác này.",
            resolution_en="Only the session owner or an administrator can perform this action.",
            scope="session", resource_id=session_id,
        )


def resolve_owned_session_meta(vault, session_id: str, p: Principal, tid: str) -> dict:
    """Resolve the session meta (tenant-scoped) and enforce owner-or-admin.

    Returns the meta on success. Fail-closed refusals, in this order:
      * unknown key **or** another tenant's key → 404 ``SESSION_NOT_FOUND`` (a cross-tenant
        row is indistinguishable from a missing one — the 403 below must never confirm that
        a key exists elsewhere);
      * same-tenant non-owner → 403 ``PERMISSION_DENIED``, raised BEFORE the caller's route
        inspects any further state, so a non-owner cannot use the refusal codes as an
        oracle for the row's status (e.g. revoked vs active).
    """
    meta = vault._read_meta(session_id, tenant_id=tid)
    if not meta:
        raise workflow_problem(
            "SESSION_NOT_FOUND",
            detail="Không tìm thấy phiên đăng nhập.",
            detail_en="Login session not found.",
            resolution="Kiểm tra lại hoặc tải lại danh sách phiên đăng nhập.",
            resolution_en="Check again or reload the login session list.",
            scope="session", resource_id=session_id,
        )
    assert_session_owner(meta, p, session_id)
    return meta
