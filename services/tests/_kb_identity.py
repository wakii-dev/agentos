"""A fake identity provider for the KB lifecycle tests (ADR-0097, spec T-12).

AgentOS holds no membership: Cấp 1 / Cấp 2 per department come from the token's
``groups`` (``kb/<department>/<author|lead>``) or roles × ``departments``. Tests that
used to INSERT a membership row now :func:`grant` a group in this fake IdP; principals
built through :func:`principal` (or :func:`claims`) carry the granted groups at REQUEST
time — exactly what a re-issued token would carry. The :func:`fake_idp` fixture (import
it into a test module; it is autouse) starts every test with an empty directory.
"""
from __future__ import annotations

from typing import Iterable

import pytest

from services.runtime.knowledge.kb_claims import KbClaims

_LEAF = {"kb.author": "author", "kb.lead": "lead", "author": "author", "lead": "lead"}
#: username (lower-case) → the KB groups the fake IdP puts in their token.
GROUPS: dict[str, list[str]] = {}


def grant(user: str, department: str, level: str) -> None:
    """Make ``user`` hold ``level`` (``kb.author`` / ``kb.lead``) in ``department``."""
    path = f"/kb/{department}/{_LEAF[level]}"
    granted = GROUPS.setdefault(user.lower(), [])
    if path not in granted:
        granted.append(path)


def groups_of(user: str) -> list[str]:
    return list(GROUPS.get(str(user or "").lower(), []))


def claims(user: str, *roles: str, departments: Iterable[str] = (),
           groups: Iterable[str] = ()) -> KbClaims:
    """The :class:`KbClaims` a token of ``user`` carries now (granted groups included)."""
    return KbClaims(roles, groups=[*groups, *groups_of(user)], departments=departments)


def principal(user: str, roles: Iterable[str], tenant_id: str, *,
              departments: Iterable[str] = (), groups: Iterable[str] = ()):
    """A ``Principal`` whose ``groups`` include what the fake IdP granted ``user`` — and,
    like ``auth.principal_from_claims``, the level roles those groups earn."""
    from services.api.auth import Principal
    from services.runtime.knowledge.kb_claims import derived_level_roles

    all_groups = [*groups, *groups_of(user)]
    held = list(roles)
    held += [r for r in derived_level_roles(all_groups) if r not in held]
    return Principal(username=user, email="t@local", name="T", roles=held,
                     groups=all_groups, tenant_id=tenant_id, departments=list(departments))


@pytest.fixture(autouse=True)
def fake_idp():
    GROUPS.clear()
    yield GROUPS
    GROUPS.clear()


__all__ = ["GROUPS", "claims", "fake_idp", "grant", "groups_of", "principal"]
