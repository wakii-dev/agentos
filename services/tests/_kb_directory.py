"""A fake identity directory for the KB audience tests (spec kb-audience-directory-picker).

``FakeDirectory`` IS a ``KeycloakAdminClient``: only the HTTP transport (``_request``)
is replaced, so the real ``list_members`` paging, the real ``list_groups`` walk and the real
``kb_audience_directory`` build run against it — a test cannot pass on a fake that is
kinder than Keycloak. It answers the admin REST shapes measured on the CI realm
(Keycloak 24: top-level ``GET /groups`` carries ``subGroups: []`` + ``subGroupCount``;
children only through ``GET /groups/{id}/children``).

``install`` puts the fake behind ``keycloak_client.get_keycloak_admin_client`` (the one door
every directory read goes through) and clears the in-process cache. Each test module wraps
it in a two-line ``directory`` fixture. Tests that upload or PATCH a group / role audience
through the API use it instead of loosening assertions.
"""
from __future__ import annotations

import httpx

from services.api.config import KEYCLOAK_AUDIENCE
from services.runtime import keycloak_client
from services.runtime.knowledge import kb_audience_directory

#: A realm shaped like the dev one: KB groups, two tenants, one sub-group of a tenant.
DEFAULT_GROUPS = (
    "/AIX/ops", "/kb/hr/author", "/kb/hr/lead", "/kb/finance/lead",
    "/chains/fptshop", "/chains/long_chau", "/chains/long_chau/stores",
)
#: Realm roles incl. noise a realm shared with other apps carries.
DEFAULT_REALM_ROLES = ("hr.lead", "offline_access", "default-roles-ain-dev")
#: Client roles of the audience client: an app role, an implicit role, another app's role.
DEFAULT_CLIENT_ROLES = ("hr.operator", "tenant.member", "other.app.viewer")
_CLIENT_UUID = "client-uuid-1"


def _ancestors(path: str) -> list[str]:
    parts = path.strip("/").split("/")
    return [f"/{'/'.join(parts[:i])}" for i in range(1, len(parts) + 1)]


class FakeDirectory(keycloak_client.KeycloakAdminClient):
    """In-memory realm. ``fail`` = ``True`` (every call) or a set of operation names
    (``admin_list_client_roles`` …) that raise like ``_request`` after its retries."""

    def __init__(self, groups=DEFAULT_GROUPS, realm_roles=DEFAULT_REALM_ROLES,
                 client_roles=DEFAULT_CLIENT_ROLES, *, audience_client: bool = True,
                 page: int = 1000, fail: bool | set[str] = False) -> None:
        super().__init__(client_secret="unit-test")
        self._GROUP_PAGE_MAX = page
        self.realm_roles, self.client_roles = list(realm_roles), list(client_roles)
        self.audience_client, self.fail = audience_client, fail
        self.calls: list[tuple[str, str]] = []
        paths = sorted({a for p in groups for a in _ancestors(p)})
        self._ids = {p: f"g{i}" for i, p in enumerate(paths, 1)}
        self._by_id = {i: p for p, i in self._ids.items()}
        self._children: dict[str, list[str]] = {p: [] for p in paths}
        self._tops: list[str] = []
        for p in paths:
            parent = p.rsplit("/", 1)[0]
            (self._children[parent] if parent else self._tops).append(p)

    def count(self, operation: str) -> int:
        return sum(1 for _, op in self.calls if op == operation)

    def _rep(self, path: str, *, top: bool) -> dict:
        rep = {"id": self._ids[path], "name": path.rsplit("/", 1)[1], "path": path,
               "subGroupCount": len(self._children[path])}
        return {**rep, "subGroups": []} if top else rep

    @staticmethod
    def _page(rows: list, params: dict | None) -> list:
        first, size = int((params or {}).get("first", 0)), int((params or {}).get("max", 10**6))
        return rows[first:first + size]

    def _request(self, method: str, path: str, operation: str, *,
                 params: dict | None = None, json: object | None = None) -> httpx.Response:
        self.calls.append((path, operation))
        if self.fail is True or (isinstance(self.fail, set) and operation in self.fail):
            raise RuntimeError(f"keycloak admin {operation} failed: 503 unavailable")
        rows: list
        if path == "/groups":
            rows = self._page([self._rep(p, top=True) for p in self._tops], params)
        elif path.startswith("/groups/") and path.endswith("/children"):
            parent = self._by_id[path.split("/")[2]]
            rows = self._page([self._rep(p, top=False) for p in self._children[parent]],
                              params)
        elif path == "/roles":
            rows = [{"name": n} for n in self.realm_roles]
        elif path == "/clients":
            found = self.audience_client and (params or {}).get("clientId") == KEYCLOAK_AUDIENCE
            rows = [{"id": _CLIENT_UUID, "clientId": KEYCLOAK_AUDIENCE}] if found else []
        elif path == f"/clients/{_CLIENT_UUID}/roles":
            rows = [{"name": n} for n in self.client_roles]
        else:  # pragma: no cover - a call the fake does not model is a test bug
            raise AssertionError(f"FakeDirectory: unmodelled {method} {path}")
        return httpx.Response(200, json=rows, request=httpx.Request(method, f"http://kc{path}"))


def install(monkeypatch, directory: FakeDirectory | None = None, **kwargs) -> FakeDirectory:
    """Put ``directory`` (default: a new ``FakeDirectory(**kwargs)``) behind the admin-client
    door and start from an empty cache."""
    from services.api import routes_kb_warnings

    fake = directory or FakeDirectory(**kwargs)
    monkeypatch.setattr(keycloak_client, "get_keycloak_admin_client", lambda: fake)
    kb_audience_directory.clear_cache()
    routes_kb_warnings._directory_down_until.clear()  # the warnings read's outage backoff
    return fake


#: The ``value`` of every default group a document may name for tenant ``fptshop``.
FPTSHOP_GROUPS = ("/AIX", "/AIX/ops", "/chains", "/chains/fptshop", "/kb", "/kb/finance",
                  "/kb/finance/lead", "/kb/hr", "/kb/hr/author", "/kb/hr/lead")
FPTSHOP_ROLES = ("hr.lead", "hr.operator")

__all__ = ["DEFAULT_GROUPS", "FPTSHOP_GROUPS", "FPTSHOP_ROLES", "FakeDirectory", "install"]
