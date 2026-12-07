"""Group listing of the realm-admin client (spec kb-audience-directory-picker R-1).

Mixed into ``keycloak_client.KeycloakAdminClient`` on top of the IdP-link mixin, because
``keycloak_client.py`` sits at its 500-LOC budget. Goes through the SAME ``list_members``
paging (first/max until a short page) and ``_request`` (token cache, bounded retry,
``agentos_external_*`` metrics) as the rest of the admin client — no second transport.
SYNC I/O.
"""
from __future__ import annotations

from collections import deque

from .keycloak_admin_idp import KeycloakAdminIdpLinks

#: Upper bound on the groups walked by :meth:`KeycloakAdminGroups.list_groups`. A realm
#: with more is drift (or a runaway tree): fail loud instead of returning a partial
#: directory, because a missing group would turn a valid audience into "not in the
#: directory". Dev realm: 190 groups.
MAX_GROUPS = 5000


class KeycloakAdminGroups(KeycloakAdminIdpLinks):
    """Every group of the realm, flattened."""

    def list_members(self, path: str, operation: str) -> list[dict]:  # pragma: no cover
        raise NotImplementedError  # provided by KeycloakAdminClient

    def list_groups(self) -> list[dict]:
        """All groups of the realm as ``{"id", "name", "path"}``, parents before children.

        Top level = ``GET /groups`` (paged). On Keycloak 24 that list carries
        ``subGroups: []`` plus ``subGroupCount``, so the tree is walked breadth-first
        through ``GET /groups/{id}/children`` (paged) — the same walk as
        ``_admin_users_chain.home_members``. A group reporting ``subGroupCount == 0`` is
        not asked for children; inline ``subGroups`` (older servers) are honoured too.
        More than :data:`MAX_GROUPS` groups ⇒ ``RuntimeError`` (never a partial view).
        """
        queue = deque(self.list_members("/groups", "admin_list_groups"))
        seen: set[str] = set()
        out: list[dict] = []
        while queue:
            group = queue.popleft()
            gid, path = group.get("id"), group.get("path")
            if not gid or not path or gid in seen:
                continue
            seen.add(gid)
            out.append({"id": gid, "name": group.get("name") or "", "path": path})
            if len(out) > MAX_GROUPS:
                raise RuntimeError(f"keycloak realm has more than {MAX_GROUPS} groups")
            queue.extend(group.get("subGroups") or [])
            if group.get("subGroupCount") != 0:
                queue.extend(self.list_members(f"/groups/{gid}/children",
                                               "admin_group_children"))
        return out
