"""THE user directory, as "Nhân sự của phòng" reads it (spec cross-tenant-staff R-2, D-10).

Split from ``routes_people_cross_tenant`` (400-LOC route budget). Reads only through the
existing admin-directory door (``keycloak_client.get_keycloak_admin_client`` +
``_admin_users_roles`` — app roles read per ROLE, realm ∪ audience client, the same reading
``routes_admin_users.list_users`` uses). A directory that cannot answer is the canonical
503 ``KEYCLOAK_UNAVAILABLE`` — never "nobody in your department" (fail-loud).

Scope (one rule, ``cross_tenant_staff.in_scope``): a person is listed / writable for the
caller when their home tenant = the caller's home tenant AND they hold a role
``<dept>.*`` of a department the caller leads (admin: every person of the home tenant).
Home tenant = the LOGIN rule, membership of exactly one ``/chains/<t>`` group
(``auth_claims.single_tenant``); the ``chain`` user attribute is NOT read (#2070: SSO users
carry only the group). Scope is evaluated on the person's CURRENT roles, at read AND at
write time (AD-7).
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .errors import workflow_problem

logger = logging.getLogger("agentos.api._people_directory")

_PHASE = dict(scope="people_cross_tenant", phase="people",
              phase_label="Nhân sự của phòng", phase_label_en="Department staff")


def unavailable(exc: Exception) -> Exception:
    logger.warning("people directory unavailable: %s", type(exc).__name__)
    return workflow_problem(
        "KEYCLOAK_UNAVAILABLE",
        detail="Dịch vụ quản lý người dùng không phản hồi khi tải nhân sự của phòng.",
        detail_en="The identity service did not respond while loading department staff.",
        resolution="Thử lại sau ít phút. Nếu lỗi tiếp diễn, liên hệ quản trị hệ thống.",
        resolution_en="Try again shortly. If it persists, contact a system administrator.",
        step_name="Tải danh bạ", step_name_en="Load directory", **_PHASE)


def out_of_scope(person: str) -> Exception:
    return workflow_problem(
        "PEOPLE_SCOPE_FORBIDDEN",
        detail=f"'{person}' không thuộc phòng anh/chị quản lý ở đơn vị gốc của anh/chị.",
        detail_en=f"'{person}' is not in a department you lead in your home tenant.",
        resolution="Chỉ cấp/gỡ cho nhân sự cùng đơn vị gốc có vai trò thuộc phòng mình.",
        resolution_en="Only grant or revoke for people of your own department.",
        step_name="Kiểm tra phạm vi", step_name_en="Check scope", field="person_sub",
        **_PHASE)


def _person(user: dict, roles: list[str], home: str) -> dict[str, Any]:
    first, last = user.get("firstName") or "", user.get("lastName") or ""
    return {"username": str(user.get("username") or ""),
            "name": (user.get("name") or f"{first} {last}").strip(),
            "email": str(user.get("email") or ""), "chain": home,
            "roles": sorted(roles), "enabled": bool(user.get("enabled", False))}


def _client():
    from ..runtime.keycloak_client import get_keycloak_admin_client

    return get_keycloak_admin_client()


def department_people(p: Any, *, home: str) -> list[dict[str, Any]]:
    """Every ENABLED person of ``home`` in the caller's departments, by username. Each item:
    ``username, name, email, chain, roles, roles_in_scope``. Home = the login rule (#2070,
    ``_admin_users_chain.home_members``); Keycloak calls are O(app roles + chain groups)."""
    from ..runtime.workers.cross_tenant_staff import dept_keys, in_scope
    from ._admin_users_chain import home_members
    from ._admin_users_roles import read_app_roles_bulk, resolve_namespaces

    depts = dept_keys(p.roles)
    try:
        client = _client()
        members = home_members(client, home)
        held = read_app_roles_bulk(client, resolve_namespaces(client))
    except (RuntimeError, httpx.HTTPError) as exc:  # DirectoryUnavailableError ⊂ RuntimeError
        raise unavailable(exc) from exc
    out = []
    for uid, user in members.items():
        if uid not in held:  # no app role ⇒ not listed (unchanged by #2070)
            continue
        roles = held[uid]
        u = _person(user, roles, home)
        if not u["enabled"] or not u["username"] or not in_scope(p.roles, p.is_admin, roles):
            continue
        u["roles_in_scope"] = (u["roles"] if p.is_admin else
                               [r for r in u["roles"] if r.split(".", 1)[0] in depts])
        out.append(u)
    return sorted(out, key=lambda x: x["username"])


def person_in_scope(p: Any, *, home: str, person_sub: str,
                    allow_departed: bool = False) -> dict[str, Any]:
    """The person, re-read NOW from the directory, when the caller may act for them (AD-7);
    else the 403 (unknown / disabled / other home tenant / outside the departments).

    ``allow_departed`` (revoke only): a person no longer enabled in the directory has no
    current roles to scope by, and a revoke only REMOVES access — so it is allowed (the
    grant row itself is already bound to the caller's home tenant) instead of leaving a
    live grant nobody can remove. No email ⇒ the message outcome is ``no_recipients``."""
    from ..runtime.keycloak_client import find_enabled_user
    from ..runtime.workers.cross_tenant_staff import in_scope
    from ._admin_users_chain import chain_of_groups
    from ._admin_users_roles import read_app_roles, resolve_namespaces

    try:
        user = find_enabled_user(person_sub)
        if user is None or not user.get("id"):
            if allow_departed:
                return {"username": person_sub, "name": "", "email": "", "chain": home,
                        "roles": [], "enabled": False}
            raise out_of_scope(person_sub)
        client = _client()
        tenant = chain_of_groups(client.get_user_groups(user["id"]))  # login rule (#2070)
        person = _person(user, read_app_roles(client, user["id"], resolve_namespaces(client)),
                         tenant)
    except (RuntimeError, httpx.HTTPError) as exc:
        raise unavailable(exc) from exc
    if person["chain"] != home or not in_scope(p.roles, p.is_admin, person["roles"]):
        raise out_of_scope(person_sub)
    return person


__all__ = ["department_people", "out_of_scope", "person_in_scope", "unavailable"]
