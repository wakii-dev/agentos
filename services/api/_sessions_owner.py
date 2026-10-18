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

Not in scope here: ``_session_revoke_service`` still carries its own in-transaction variant
(``not principal.is_admin and (not actor or actor != principal.username)`` — it also denies
a blank legacy actor). Folding that in means touching the revoke transaction, so it is
ledgered rather than silently changed.
"""
from __future__ import annotations

from .auth import Principal
from .errors import workflow_problem


def assert_session_owner(meta: dict, p: Principal, session_id: str) -> None:
    """Enforce that ``p`` owns this session row — or is a platform admin.

    A login session carries one human's portal credentials, so every write to it (capture,
    rename, bind-worker, service-authorize, inherit-from) belongs to its owner.
    ``platform.admin`` keeps the operate-on-behalf door open (B: *"quản trị viên vẫn làm hộ
    được"*), which is why the gate is owner-OR-admin rather than owner-only.

    This is the THIRD, per-row gate: the route's ``require_permission`` dependency already
    checked the role and the tenant-scoped meta read already checked the chain. Raises
    403 ``PERMISSION_DENIED``; returns ``None`` when the caller may proceed.
    """
    if not p.is_admin and meta.get("actor") != p.username:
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
