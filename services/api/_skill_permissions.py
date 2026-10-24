"""The ``skill.*`` permission catalog (T-27) — declared here, registered in ONE place.

``services/api/permissions.py`` stays the single registry of permission → default
roles; this module only DECLARES the skill entries as data so the registry can
splat them in with one line (see the handoff's INTEGRATION REQUEST IR-S2):

    from ._skill_permissions import skill_permissions
    _PERMISSION_LIST: tuple[Permission, ...] = (
        ...,
        *skill_permissions(Permission, _ALL_ROLES),
    )

Why the defaults look the way they do
-------------------------------------
Teaching a digital worker is SELF-SERVICE: a person describes their own work,
teaches a skill, trials it and publishes it for themselves (SDD §1.6 UC-06/UC-09).
So the authoring verbs default to "any authenticated role", exactly like the
carried ``recording.manage`` / ``teams.list`` entries they sit beside — and, like
those, the REAL control is ownership plus tenant isolation, enforced per row in
``runtime/skills/rows.py`` (``visibility_scope`` / ``can_write``): a person only
ever reads what is shared with them and only ever writes what they own. Narrowing
any of these to a role subset is a matrix edit (no redeploy), not a code change.

Three entries are deliberately NOT open:

``skill.publish_wide``
    the approver half of SDD §1.4 — publishing at ``department`` scope and wider, or
    publishing an L3+ skill, needs an approver. Named here instead of hardcoding an
    approver tuple at the call site, which is the drift the registry exists to stop.
``skill.unarchive``
    admin-class with the un-removable admin floor ("archived → published | admin").
``skill.library.publish``
    the skill-library maintainer review of a shared definition (factory R-20).
"""
from __future__ import annotations

from dataclasses import dataclass

#: Approver group — mirrors the carried ``_REVIEWER_GROUP`` (approver + admin).
APPROVER_ROLES = ("finance.approver", "platform.admin")
ADMIN_ONLY = ("platform.admin",)


@dataclass(frozen=True)
class SkillPermissionSpec:
    """One declared permission: key, label, and how it resolves by default.

    ``open_to_all`` means "any authenticated principal holding a valid app role"
    (the registry resolves those dynamically to the current role set);
    ``admin_floor`` means ``platform.admin`` can never be removed from it.
    """

    key: str
    label: str
    open_to_all: bool = False
    admin_floor: bool = False
    roles: tuple[str, ...] = ()


SKILL_PERMISSION_SPECS: tuple[SkillPermissionSpec, ...] = (
    SkillPermissionSpec("skill.read", "Đọc kỹ năng (catalog + picker)", open_to_all=True),
    SkillPermissionSpec("skill.create", "Tạo kỹ năng (bản nháp)", open_to_all=True),
    SkillPermissionSpec("skill.edit", "Sửa kỹ năng mình sở hữu + tạo phiên bản",
                        open_to_all=True),
    SkillPermissionSpec("skill.clone", "Nhân bản kỹ năng đọc được", open_to_all=True),
    SkillPermissionSpec("skill.publish", "Publish kỹ năng (phạm vi cá nhân)",
                        open_to_all=True),
    SkillPermissionSpec("skill.publish_wide",
                        "Duyệt publish kỹ năng ở phạm vi bộ phận/tenant hoặc L≥3",
                        roles=APPROVER_ROLES),
    # Factory R-20: review of a shared LIBRARY definition (visibility 'ho'). Admin
    # floor; the realm role ``skill.library.maintainer`` joins this default once it
    # exists in VALID_ROLES + both realm files (handoff IR, A-lib stage 0A).
    SkillPermissionSpec("skill.library.publish",
                        "Duyệt publish định nghĩa kỹ năng thư viện dùng chung",
                        roles=ADMIN_ONLY, admin_floor=True),
    SkillPermissionSpec("skill.deprecate", "Thu hồi / lưu trữ kỹ năng mình sở hữu",
                        open_to_all=True),
    SkillPermissionSpec("skill.delete", "Xoá bản nháp kỹ năng mình sở hữu",
                        open_to_all=True),
    SkillPermissionSpec("skill.unarchive", "Phục hồi kỹ năng đã lưu trữ (admin)",
                        roles=ADMIN_ONLY, admin_floor=True),
)

SKILL_PERMISSIONS: dict[str, SkillPermissionSpec] = {
    spec.key: spec for spec in SKILL_PERMISSION_SPECS
}


def skill_permissions(permission_cls, all_roles: tuple[str, ...]) -> tuple:
    """Build the registry entries for ``permissions.py``.

    ``permission_cls`` is that module's ``Permission`` dataclass and ``all_roles``
    its ``_ALL_ROLES`` snapshot — injected rather than imported so this module stays
    import-safe (no cycle with ``permissions`` → ``auth`` → ``require_permission``).
    """
    return tuple(
        permission_cls(
            spec.key,
            all_roles if spec.open_to_all else spec.roles,
            spec.label,
            admin_floor=spec.admin_floor,
            open_to_all=spec.open_to_all,
        )
        for spec in SKILL_PERMISSION_SPECS
    )


def default_roles_for(key: str, all_roles: tuple[str, ...]) -> tuple[str, ...]:
    """The role set a key resolves to by default (open-to-all → every valid role)."""
    spec = SKILL_PERMISSIONS[key]
    return tuple(all_roles) if spec.open_to_all else spec.roles


__all__ = [
    "ADMIN_ONLY",
    "APPROVER_ROLES",
    "SKILL_PERMISSIONS",
    "SKILL_PERMISSION_SPECS",
    "SkillPermissionSpec",
    "default_roles_for",
    "skill_permissions",
]
