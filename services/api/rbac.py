"""RBAC tối giản Phase 1.5/3 — role toàn cục admin|member (bảng users).

Quyền là DATA (law donor: policy-as-data): 1 bản đồ action → set role được phép.
Mọi route mới hỏi qua ``can(role, action)`` — không check rải rác if-else.
Role per-project (lead/…) thêm ở Phase 3 khi có bảng teams DB-first; khi đó
action kéo theo scope (vd ``gate.approve:<project>``) và ``can`` nhận scope.
"""
from __future__ import annotations

from typing import Literal

Role = Literal["admin", "member"]

# action → roles được phép. Mặc định từ chối: action không liệt kê = không ai làm.
PERMISSIONS: dict[str, frozenset[str]] = {
    # đọc bản đồ/chat: mọi user đã đăng nhập
    "map.read": frozenset({"admin", "member"}),
    "chat.read": frozenset({"admin", "member"}),
    "chat.send": frozenset({"admin", "member"}),
    "tasks.dispatch": frozenset({"admin", "member"}),
    # quản trị: chỉ admin
    "users.create": frozenset({"admin"}),
    "users.list": frozenset({"admin"}),
    "teams.manage": frozenset({"admin"}),
    "repos.manage": frozenset({"admin"}),
    # duyệt gate: Phase 2B mở cho member khi có ticket context; hiện admin
    "gate.approve": frozenset({"admin"}),
}


class PermissionDenied(Exception):
    """Action ngoài quyền role — route map thành 403."""


def can(role: str, action: str) -> bool:
    """True nếu ``role`` được làm ``action``. Role lạ / action lạ → False (fail-closed)."""
    allowed = PERMISSIONS.get(action)
    return role in allowed if allowed else False


def require(role: str, action: str) -> None:
    if not can(role, action):
        raise PermissionDenied(f"{role} không có quyền {action}")
