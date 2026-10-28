"""Who may do WHAT in the KB dictionary (spec kb-doc-faq-lifecycle v2 R-47, D-19;
ADR-0098 §8; ADR-0097).

Governance component of the harness. The dictionary (``kb_shorthand``) is shared by the
whole tenant, not per department, so the caller's level is the HIGHEST level the
identity token grants in ANY department (``kb_claims.resolve``) — never a role alone
(fail-closed: a ``kb.admin`` holder with no level, e.g. a finance builder, gets nothing):

==================  =========================================================
Cấp 1 (author)      send PROPOSALS only (a term / a synonym set lands ``proposed``)
Cấp 2 (lead)        add straight to Đang dùng, approve, reject, edit, reuse a
                    rejected entry, the bulk tools (import, AI suggestions, find
                    new terms)
Quản trị            same as Cấp 2 — the deliberate exception to D-15 (Quản trị
(platform.admin)    only reads documents / FAQs, but manages the dictionary)
==================  =========================================================

The technical department ``eval`` grants nothing (D-17; ``kb_claims`` already drops it,
this module filters it again so the rule does not depend on one reader). AgentOS stores
no membership (ADR-0097): everything is read from the token claims at request time.
"""
from __future__ import annotations

from typing import Any

from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT

from .approval_chain import ADMIN_ROLE, held_roles
from .kb_claims import LEVEL_GROUP_LEAF, KbClaims, claims_of, highest, resolve

#: Dictionary levels (the value ``GET /kb/shorthand`` reports as ``my_level``).
LEVEL_AUTHOR = "author"
LEVEL_LEAD = "lead"
LEVEL_ADMIN = "admin"
LEVELS = (LEVEL_AUTHOR, LEVEL_LEAD, LEVEL_ADMIN)

#: Actions of the v2 matrix. ``propose`` is open to every level; every other action
#: is Cấp 2 / Quản trị.
ACTION_PROPOSE = "propose"
ACTION_ADD = "add"          # write straight into Đang dùng
ACTION_REVIEW = "review"    # approve / reject / edit / reuse
ACTION_BULK = "bulk"        # import file, AI suggestions, find new terms
ACTIONS = (ACTION_PROPOSE, ACTION_ADD, ACTION_REVIEW, ACTION_BULK)
_LEAD_ACTIONS = frozenset({ACTION_ADD, ACTION_REVIEW, ACTION_BULK})

CODE_NO_LEVEL = "DICTIONARY_FORBIDDEN"
CODE_LEAD_REQUIRED = "DICTIONARY_LEAD_REQUIRED"


class DictionaryDenied(PermissionError):
    """403. ``code`` = :data:`CODE_NO_LEVEL` (no Cấp 1 / Cấp 2 in any department and
    not Quản trị) or :data:`CODE_LEAD_REQUIRED` (Cấp 1 tried a Cấp 2 action)."""

    def __init__(self, message: str, *, code: str, level: str | None) -> None:
        super().__init__(message)
        self.code = code
        self.level = level


def level_of(principal_or_claims: Any) -> str | None:
    """The dictionary level of a principal (or its :class:`KbClaims`), ``None`` = none."""
    claims = (principal_or_claims if isinstance(principal_or_claims, KbClaims)
              else claims_of(principal_or_claims))
    if ADMIN_ROLE in held_roles(claims):
        return LEVEL_ADMIN
    authority = resolve(claims)
    levels: set[str] = set()
    for department, held in authority.levels.items():
        if department != EVAL_DEPARTMENT:
            levels |= set(held)
    top = highest(levels)
    return LEVEL_GROUP_LEAF[top] if top else None


def may(level: str | None, action: str) -> bool:
    """Whether ``level`` may perform ``action`` (unknown action ⇒ ``ValueError``)."""
    if action not in ACTIONS:
        raise ValueError(f"action phải thuộc {ACTIONS}, nhận {action!r}")
    if level is None:
        return False
    return action not in _LEAD_ACTIONS or level in (LEVEL_LEAD, LEVEL_ADMIN)


def require(principal_or_claims: Any, action: str) -> str:
    """The caller's level when it may perform ``action``; else :class:`DictionaryDenied`."""
    level = level_of(principal_or_claims)
    if level is None:
        raise DictionaryDenied(
            "Tài khoản của anh chị không có quyền Nhân viên soạn / Trưởng bộ phận ở phòng "
            "ban nào (quyền do SSO/IAM cấp) — không thao tác được từ điển.",
            code=CODE_NO_LEVEL, level=None)
    if not may(level, action):
        raise DictionaryDenied(
            "Nhân viên soạn chỉ gửi đề xuất cho từ điển; thêm vào Đang dùng, duyệt, bỏ, "
            "sửa, dùng lại và công cụ hàng loạt do Trưởng bộ phận / Quản trị thực hiện.",
            code=CODE_LEAD_REQUIRED, level=level)
    return level


__all__ = [
    "ACTIONS", "ACTION_ADD", "ACTION_BULK", "ACTION_PROPOSE", "ACTION_REVIEW",
    "CODE_LEAD_REQUIRED", "CODE_NO_LEVEL", "DictionaryDenied", "LEVELS", "LEVEL_ADMIN",
    "LEVEL_AUTHOR", "LEVEL_LEAD", "level_of", "may", "require",
]
