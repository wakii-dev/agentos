"""KB authorization claims — read Cấp 1 / Cấp 2 per department from the identity token
(ADR-0097; spec kb-doc-faq-lifecycle D-5 rev., R-4, T-12).

Governance component of the harness. AgentOS holds NO authorization data: the level a
person acts at, and for which department, is what the verified token says. Name
translation from a company IAM vocabulary is the IdP's job (Keycloak / IAM mappers), never
AgentOS config. The claim contract (``docs/integrations/kb-authorization-claims.md``):

1. **groups** — every ``groups`` entry ``kb/<department>/<author|lead>`` (a leading ``/``
   is optional: Keycloak full-path groups) gives that level in that department.
   ``<department>`` = ``kb_category.owner_department_slug`` (English kebab-case, the
   ``DEPARTMENT_SLUG_PATTERN`` of the column); an entry that does not match the shape
   grants nothing (logged once per resolution).
2. **roles × departments** — only when the token carries NO valid ``kb/*`` group: the
   realm / client roles ``kb.author`` / ``kb.lead`` (legacy ``hr.operator`` /
   ``hr.lead`` via ``LEGACY_ROLE_EQUIVALENTS``) apply to every department listed in the
   SSO ``departments`` claim.
3. otherwise **none**.

Every category has an owner department (spec v2 R-25 / D-17); the "role levels" of a
token are its level roles plus every level a ``kb/*`` group grants (``auth_claims``
derives the matching role from such a group, so a groups-only IdP passes the RBAC gate).

The technical department ``eval`` (``_kb_vocab.EVAL_DEPARTMENT``, the golden category —
measurement only) grants NOTHING: a ``kb/eval/*`` group or an ``eval`` SSO department is
dropped here, so no token ever holds a level there (D-17).

:class:`KbClaims` carries the token claims THROUGH the existing ``roles`` parameters of the
KB write / read paths: it iterates as the role strings (every role-only consumer such as
``approval_chain.held_roles`` reads it unchanged) and adds ``groups`` / ``departments``.
``department_access`` refuses a plain role list where a department decision is needed
(fail-loud: a door that forgot to pass the claims is a bug, not "no access").
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from services.runtime.migrations.kb_doc_faq_lifecycle_data import (
    LEGACY_ROLE_EQUIVALENTS,
    ROLE_AUTHOR,
    ROLE_LEAD,
)
from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT
from services.runtime.migrations.kb_governance_wave3 import DEPARTMENT_SLUG_PATTERN

logger = logging.getLogger(__name__)

#: First path segment of a KB authorization group (``kb/<department>/<level>``).
KB_GROUP_ROOT = "kb"
#: Group leaf → the level role it stands for.
GROUP_LEVELS: dict[str, str] = {"author": ROLE_AUTHOR, "lead": ROLE_LEAD}
#: Level role → group leaf (directory lookups build the group path from it).
LEVEL_GROUP_LEAF: dict[str, str] = {v: k for k, v in GROUP_LEVELS.items()}
#: Level order (D-3): Cấp 1 < Cấp 2.
LEVEL_RANK: dict[str, int] = {ROLE_AUTHOR: 1, ROLE_LEAD: 2}
#: Where the levels came from (``GET /kb/me/permissions`` ``source``).
SOURCE_GROUPS = "groups"
SOURCE_ROLES_DEPARTMENTS = "roles_departments"
SOURCE_NONE = "none"

_SLUG = re.compile(DEPARTMENT_SLUG_PATTERN)


class KbClaims(tuple):
    """The verified token's roles (iterates as them) + its ``groups`` and SSO
    ``departments``. Build it with :func:`claims_of` from the request's ``Principal``."""

    groups: tuple[str, ...]
    departments: tuple[str, ...]

    def __new__(cls, roles: Iterable[str] = (), *, groups: Iterable[str] = (),
                departments: Iterable[str] = ()) -> "KbClaims":
        self = super().__new__(cls, tuple(str(r) for r in roles or ()))
        self.groups = tuple(str(g) for g in groups or ())
        self.departments = tuple(d for d in (str(x).strip() for x in departments or ()) if d)
        return self

    def __repr__(self) -> str:
        return (f"KbClaims(roles={list(self)!r}, groups={list(self.groups)!r}, "
                f"departments={list(self.departments)!r})")


def claims_of(principal: Any) -> KbClaims:
    """:class:`KbClaims` of an authenticated principal (``roles`` / ``groups`` /
    ``departments`` attributes, as ``services.api.auth.Principal`` carries them)."""
    return KbClaims(getattr(principal, "roles", ()) or (),
                    groups=getattr(principal, "groups", ()) or (),
                    departments=getattr(principal, "departments", ()) or ())


def grants_levels(department: str) -> bool:
    """Whether a level may exist in ``department`` — every department but ``eval``."""
    return department != EVAL_DEPARTMENT


def parse_kb_group(group: Any) -> tuple[str, str] | None:
    """``(department, level role)`` of a ``kb/<department>/<author|lead>`` entry (leading
    ``/`` optional), else ``None`` (also for ``kb/eval/*``: eval grants nothing)."""
    parts = str(group or "").strip().removeprefix("/").split("/")
    if (len(parts) == 3 and parts[0] == KB_GROUP_ROOT and _SLUG.match(parts[1])
            and grants_levels(parts[1]) and parts[2] in GROUP_LEVELS):
        return parts[1], GROUP_LEVELS[parts[2]]
    return None


def is_kb_group(group: Any) -> bool:
    """Any entry under ``kb/`` (well-formed or not) — used to report malformed ones."""
    return str(group or "").strip().removeprefix("/").startswith(KB_GROUP_ROOT + "/")


def group_path(department: str, level: str) -> str:
    """The full Keycloak group path of ``level`` in ``department`` (``/kb/hr/lead``)."""
    return f"/{KB_GROUP_ROOT}/{department}/{LEVEL_GROUP_LEAF[level]}"


def role_levels(roles: Iterable[str]) -> frozenset[str]:
    """The level roles held by ``roles`` (legacy ``hr.*`` read as their level)."""
    held = {str(r) for r in roles or ()}
    return frozenset({LEGACY_ROLE_EQUIVALENTS.get(r, r) for r in held}
                     & set(LEVEL_RANK))


def highest(levels: Iterable[str]) -> str | None:
    ranked = sorted((lv for lv in levels if lv in LEVEL_RANK), key=LEVEL_RANK.__getitem__)
    return ranked[-1] if ranked else None


@dataclass(frozen=True)
class KbAuthority:
    """What a token may do in the KB lifecycle: per-department levels + the level roles
    it holds (``by_role`` — RBAC gate / the uploader snapshot, never a department grant)."""

    source: str
    levels: Mapping[str, frozenset[str]] = field(default_factory=dict)
    by_role: frozenset[str] = frozenset()

    def levels_for(self, department: str | None) -> frozenset[str]:
        """Levels in ``department``; ``None`` (no department) or ``eval`` ⇒ none (R-25)."""
        if department is None or not grants_levels(department):
            return frozenset()
        return self.levels.get(department, frozenset())

    def level(self, department: str | None) -> str | None:
        return highest(self.levels_for(department))

    def departments(self) -> frozenset[str]:
        return frozenset(d for d, lv in self.levels.items() if lv)


def resolve(claims: KbClaims) -> KbAuthority:
    """Apply the claim contract (module docstring) to one token's claims."""
    by_group: dict[str, set[str]] = {}
    malformed = []
    for entry in claims.groups:
        parsed = parse_kb_group(entry)
        if parsed is not None:
            by_group.setdefault(parsed[0], set()).add(parsed[1])
        elif is_kb_group(entry):
            malformed.append(entry)
    if malformed:
        logger.warning("kb claims: groups %s are not kb/<department>/<author|lead> — "
                       "they grant nothing (fix the IdP group / mapper)", malformed)
    roles = role_levels(claims)
    if by_group:
        granted = frozenset().union(*by_group.values())
        return KbAuthority(SOURCE_GROUPS, {d: frozenset(v) for d, v in by_group.items()},
                           roles | granted)
    departments = [d for d in claims.departments if grants_levels(d)]
    if roles and departments:
        return KbAuthority(SOURCE_ROLES_DEPARTMENTS, {d: roles for d in departments}, roles)
    return KbAuthority(SOURCE_NONE, {}, roles)


def derived_level_roles(groups: Iterable[str]) -> list[str]:
    """Level roles a token earns from its ``kb/*`` groups (``auth_claims`` adds them to the
    principal's roles so the RBAC permission gate admits a groups-only identity)."""
    found = {parsed[1] for parsed in map(parse_kb_group, groups or ()) if parsed}
    return sorted(found, key=LEVEL_RANK.__getitem__)


def level_snapshot(claims: KbClaims) -> dict[str, Any]:
    """The uploader's resolved levels AT UPLOAD time (``kb_document.uploader_levels``):
    ``{"source", "departments": {dept: highest level}, "role_level": highest by role}``.
    Read by :func:`snapshot_level` when the category (and so the department) is known."""
    authority = resolve(claims)
    return {"source": authority.source,
            "departments": {d: highest(lv) for d, lv in sorted(authority.levels.items())
                            if highest(lv)},
            "role_level": highest(authority.by_role)}


def snapshot_level(snapshot: Any, department: str | None) -> str | None:
    """The level recorded by :func:`level_snapshot` for ``department`` (``None`` =
    a category without owner department ⇒ the role level). Unknown shape ⇒ ``None``."""
    if not isinstance(snapshot, Mapping):
        return None
    if department is None:
        value = snapshot.get("role_level")
    else:
        value = (snapshot.get("departments") or {}).get(department)
    return value if value in LEVEL_RANK else None


__all__ = [
    "GROUP_LEVELS", "KB_GROUP_ROOT", "LEVEL_GROUP_LEAF", "LEVEL_RANK", "SOURCE_GROUPS",
    "SOURCE_NONE", "SOURCE_ROLES_DEPARTMENTS", "KbAuthority", "KbClaims", "claims_of",
    "derived_level_roles", "grants_levels", "group_path", "highest", "is_kb_group", "level_snapshot",
    "parse_kb_group", "resolve", "role_levels", "snapshot_level",
]
