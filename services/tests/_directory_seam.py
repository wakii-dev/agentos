"""Test seam: the user directory behind the AUTOMATIC doors (spec cross-tenant-staff R-10).

``workers.auto_subject`` reads the subject's roles + home tenant from Keycloak on every
schedule / ticket / handoff / arming decision. The test harness has no Keycloak, so by
default the directory answers "no such user" — the documented fallback (AD-12: the old
assignment-only stand-in), i.e. every pre-existing door test keeps its behaviour. A test of
the cross-tenant rule overrides it with its own ``monkeypatch.setattr(cross_tenant_staff,
"home_identity", …)`` (set later in the same test ⇒ wins).
"""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _directory_unknown_for_auto_doors(monkeypatch):
    try:
        from services.runtime.workers import cross_tenant_staff
    except ModuleNotFoundError:
        return  # donor skeleton: worker directory removed — no auto doors to stub
    monkeypatch.setattr(cross_tenant_staff, "home_identity", lambda sub: None)


class ChainDirectory:
    """Keycloak admin fake for the tenant rule (#2070): users with direct group PATHS (the
    login source) and ``attributes`` (incl. a ``chain`` that must be ignored). Answers the
    calls the directory makes — ``get_group_by_path``, ``list_members`` on
    ``/groups/{id}/children|members``, ``get_user_groups``, ``get_user`` — and records each
    in ``calls`` so a test can bound them."""

    def __init__(self, users: dict[str, dict], groups: dict[str, list[str]],
                 tenants: tuple[str, ...] = ("fptshop", "long_chau")):
        self.users, self.groups, self.calls = users, groups, []
        paths = {"/chains", *(f"/chains/{t}" for t in tenants)}
        for ps in groups.values():
            for p in ps:
                parts = p.strip("/").split("/")
                paths |= {"/" + "/".join(parts[:i]) for i in range(1, len(parts) + 1)}
        self.ids = {p: f"g{i}" for i, p in enumerate(sorted(paths))}
        self.paths = {i: p for p, i in self.ids.items()}

    def _rep(self, path: str) -> dict:
        return {"id": self.ids[path], "path": path, "name": path.rsplit("/", 1)[-1]}

    def get_group_by_path(self, path: str):
        self.calls.append("group_by_path")
        return self._rep(path) if path in self.ids else None

    def list_members(self, path: str, operation: str):
        self.calls.append(operation)
        _, _, gid, kind = path.split("/")
        group = self.paths[gid]
        if kind == "children":
            return [self._rep(p) for p in sorted(self.ids)
                    if p.rsplit("/", 1)[0] == group and p != group]
        return [{"id": uid, **self.users[uid]} for uid, ps in self.groups.items()
                if group in ps]

    def get_user_groups(self, uid: str):
        self.calls.append("user_groups")
        return [self._rep(p) for p in self.groups.get(uid, [])]

    def get_user(self, uid: str):
        self.calls.append("get_user")
        return {"id": uid, **self.users[uid]}
