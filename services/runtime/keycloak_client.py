"""Keycloak service-account client for the worker runtime (R-03 / Stage 3I).

The runtime reads sessions through a confidential client bound to the run's
chain (tenant): ``agentos-runtime-<chain>``, via the OAuth2 client-credentials
grant. The minted token carries a hardcoded ``chain`` claim, so the API
classifies it as a service principal (``azp`` startswith ``agentos-runtime-`` →
``Principal.kind == 'service'``, ``tenant_id`` = chain) and enforces BOTH the
worker↔session binding AND tenant scope on the read. There is no chain-less
runtime client — a tenant-less read is rejected by the API.

Config from the environment — never hardcoded:
  - AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN_UPPER>  (per-chain secret to mint)
  - AGENTOS_KEYCLOAK_INTERNAL_URL                 (realm base, e.g. http://kc/realms/ho-agentos)
client_id is derived as ``agentos-runtime-<chain>``.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from contextlib import contextmanager
from typing import Iterator

import httpx
from .keycloak_admin_idp import KeycloakAdminIdpLinks

logger = logging.getLogger(__name__)


class KeycloakServiceClient:
    """Mints + caches a runtime service-account access token for one client."""

    # Refresh this many seconds before the token actually expires.
    _SKEW = 30

    def __init__(self, client_id: str, client_secret: str, scope: str | None = None) -> None:
        # client_id/secret are always supplied per-chain by get_runtime_keycloak_client.
        # ``scope``: an OPTIONAL client scope to request (e.g. the external MCP gateway's
        # audience, spec mcp-external-gateway R-4) — a default token never carries it.
        self._client_id = client_id
        self._client_secret = client_secret
        self._scope = scope
        from services.api.config import get_keycloak_internal_url
        realm_base = get_keycloak_internal_url(
            default="http://keycloak.ho-agentos-infra.svc.cluster.local/realms/ho-agentos",
        )
        self._token_url = f"{realm_base.rstrip('/')}/protocol/openid-connect/token"
        self._lock = threading.Lock()
        self._cached_token: str | None = None
        self._exp: float = 0.0

    def get_token(self) -> str:
        """Return a valid service access token, minting/refreshing as needed."""
        if not self._client_secret:
            raise RuntimeError(
                f"no secret for runtime client {self._client_id} "
                f"(set AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN>)"
            )
        now = time.time()
        with self._lock:
            if self._cached_token and now < (self._exp - self._SKEW):
                return self._cached_token
            # Bounded retry with exponential backoff + jitter (CLAUDE.md §4.1:
            # external calls retry, never a fixed sleep) — a transient Keycloak
            # blip must not fail an otherwise-valid runtime session read.
            from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY
            last = "unknown"
            for attempt in range(3):
                t0 = time.perf_counter()
                try:
                    resp = httpx.post(
                        self._token_url,
                        data={
                            "grant_type": "client_credentials",
                            "client_id": self._client_id,
                            "client_secret": self._client_secret,
                            **({"scope": self._scope} if self._scope else {}),
                        },
                        timeout=10.0,
                    )
                    EXTERNAL_LATENCY.labels("keycloak", "token").observe(time.perf_counter() - t0)
                    if resp.status_code == 200:
                        EXTERNAL_CALLS.labels("keycloak", "token", "ok").inc()
                        data = resp.json()
                        self._cached_token = data["access_token"]
                        self._exp = now + float(data.get("expires_in", 300))
                        return self._cached_token
                    EXTERNAL_CALLS.labels("keycloak", "token", "error").inc()
                    last = f"{resp.status_code} {resp.text[:200]}"
                    # 4xx (bad secret/client) won't fix on retry — fail fast.
                    if 400 <= resp.status_code < 500:
                        break
                except httpx.HTTPError as exc:
                    EXTERNAL_LATENCY.labels("keycloak", "token").observe(time.perf_counter() - t0)
                    EXTERNAL_CALLS.labels("keycloak", "token", "error").inc()
                    last = str(exc)
                if attempt < 2:
                    time.sleep(min(2.0, 0.2 * (2 ** attempt)) + random.uniform(0, 0.1))
            raise RuntimeError(f"keycloak client-credentials failed: {last}")

    def auth_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.get_token()}"}


class KeycloakAdminClient(KeycloakAdminIdpLinks):
    """Realm-admin client (spec admin-users-keycloak): the confidential ``agentos-admin``
    service-account (client-credentials) on the Admin REST API
    (``{kc_root}/admin/realms/{realm}``). SAME token cache + bounded-retry + metrics as
    ``KeycloakServiceClient``; the secret (``get_keycloak_admin_client_secret``) is NEVER
    logged. SYNC I/O — async routes must not call it on the event loop (#1547).
    Fails LOUD (``RuntimeError``) without a secret so the API maps it to a 503."""

    _CLIENT_ID = "agentos-admin"
    _SKEW = 30
    _TIMEOUT = 10.0
    # Realm roles change rarely; cache the RoleRep lookup for ~5 min so a
    # multi-role reconcile does not re-fetch /roles/{name} on every request.
    _ROLE_CACHE_TTL = 300.0

    def __init__(self, client_secret: str | None) -> None:
        self._client_secret = client_secret
        from services.api.config import get_keycloak_internal_url
        realm_base = get_keycloak_internal_url(
            default="http://keycloak.ho-agentos-infra.svc.cluster.local/realms/ho-agentos",
        ).rstrip("/")
        self._token_url = f"{realm_base}/protocol/openid-connect/token"
        # realm = last path segment; kc_root = realm_base with /realms/{realm} stripped.
        parts = realm_base.split("/realms/")
        kc_root = parts[0] if len(parts) > 1 else realm_base
        self._realm = parts[1].split("/")[0] if len(parts) > 1 else "ho-agentos"
        self._admin_base = f"{kc_root}/admin/realms/{self._realm}"
        self._lock = threading.Lock()
        self._cached_token: str | None = None
        self._exp: float = 0.0
        self._role_cache: dict[str, dict] = {}
        self._role_cache_at: float = 0.0
        self._client_uuid_cache: dict[str, str] = {}

    # ── token (client-credentials) ──────────────────────────────────────────
    def get_token(self) -> str:
        if not self._client_secret:
            raise RuntimeError(
                "no secret for keycloak admin client agentos-admin "
                "(set AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET)"
            )
        now = time.time()
        with self._lock:
            if self._cached_token and now < (self._exp - self._SKEW):
                return self._cached_token
            from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY
            last = "unknown"
            for attempt in range(3):
                t0 = time.perf_counter()
                try:
                    resp = httpx.post(
                        self._token_url,
                        data={
                            "grant_type": "client_credentials",
                            "client_id": self._CLIENT_ID,
                            "client_secret": self._client_secret,
                        },
                        timeout=self._TIMEOUT,
                    )
                    EXTERNAL_LATENCY.labels("keycloak", "admin_token").observe(
                        time.perf_counter() - t0)
                    if resp.status_code == 200:
                        EXTERNAL_CALLS.labels("keycloak", "admin_token", "ok").inc()
                        data = resp.json()
                        self._cached_token = data["access_token"]
                        self._exp = now + float(data.get("expires_in", 300))
                        return self._cached_token
                    EXTERNAL_CALLS.labels("keycloak", "admin_token", "error").inc()
                    last = f"{resp.status_code} {resp.text[:200]}"
                    if 400 <= resp.status_code < 500:
                        break
                except httpx.HTTPError as exc:
                    EXTERNAL_LATENCY.labels("keycloak", "admin_token").observe(
                        time.perf_counter() - t0)
                    EXTERNAL_CALLS.labels("keycloak", "admin_token", "error").inc()
                    last = str(exc)
                if attempt < 2:
                    time.sleep(min(2.0, 0.2 * (2 ** attempt)) + random.uniform(0, 0.1))
            raise RuntimeError(f"keycloak admin client-credentials failed: {last}")

    def _auth_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.get_token()}"}

    # ── generic admin request (bounded retry + metrics) ─────────────────────
    def _request(self, method: str, path: str, operation: str,
                 *, params: dict | None = None, json: object | None = None) -> httpx.Response:
        from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY
        url = f"{self._admin_base}{path}"
        last = "unknown"
        for attempt in range(3):
            t0 = time.perf_counter()
            try:
                resp = httpx.request(
                    method, url, headers=self._auth_header(),
                    params=params, json=json, timeout=self._TIMEOUT,
                )
                EXTERNAL_LATENCY.labels("keycloak", operation).observe(
                    time.perf_counter() - t0)
                if resp.status_code < 400:
                    EXTERNAL_CALLS.labels("keycloak", operation, "ok").inc()
                    return resp
                EXTERNAL_CALLS.labels("keycloak", operation, "error").inc()
                # 4xx are caller errors (dup user, bad id) — surface, don't retry.
                if 400 <= resp.status_code < 500:
                    return resp
                last = f"{resp.status_code} {resp.text[:200]}"
            except httpx.HTTPError as exc:
                EXTERNAL_LATENCY.labels("keycloak", operation).observe(
                    time.perf_counter() - t0)
                EXTERNAL_CALLS.labels("keycloak", operation, "error").inc()
                last = str(exc)
            if attempt < 2:
                time.sleep(min(2.0, 0.2 * (2 ** attempt)) + random.uniform(0, 0.1))
        raise RuntimeError(f"keycloak admin {operation} failed: {last}")

    # ── users ───────────────────────────────────────────────────────────────
    def list_users(self, first: int = 0, max: int = 200,
                   search: str | None = None) -> list[dict]:
        params: dict[str, object] = {"first": first, "max": max}
        if search:
            params["search"] = search
        resp = self._request("GET", "/users", "admin_list_users", params=params)
        resp.raise_for_status()
        return list(resp.json())

    def get_user(self, uid: str) -> dict:
        resp = self._request("GET", f"/users/{uid}", "admin_get_user")
        resp.raise_for_status()
        return dict(resp.json())

    def create_user(self, payload: dict) -> str:
        """POST /users → returns the new user id (parsed from the Location header)."""
        resp = self._request("POST", "/users", "admin_create_user", json=payload)
        if resp.status_code == 409:
            raise KeycloakConflictError("user already exists")
        resp.raise_for_status()
        location = resp.headers.get("Location", "")
        uid = location.rstrip("/").rsplit("/", 1)[-1]
        if not uid:
            raise RuntimeError("keycloak create_user returned no Location/id")
        return uid

    def set_user_enabled(self, uid: str, enabled: bool) -> None:
        resp = self._request(
            "PUT", f"/users/{uid}", "admin_set_user_enabled", json={"enabled": enabled})
        resp.raise_for_status()

    def delete_user(self, uid: str) -> None:
        """DELETE /users/{uid}. Used to roll back a half-created user when a
        post-create step (password / role assignment) fails, so the caller can
        retry the create without hitting a 409 on an orphaned, login-incapable
        account."""
        resp = self._request("DELETE", f"/users/{uid}", "admin_delete_user")
        resp.raise_for_status()

    def set_user_password(self, uid: str, password: str, temporary: bool = True) -> None:
        resp = self._request(
            "PUT", f"/users/{uid}/reset-password", "admin_set_user_password",
            json={"type": "password", "value": password, "temporary": temporary})
        resp.raise_for_status()

    # ── realm-role mappings ─────────────────────────────────────────────────
    def get_user_realm_roles(self, uid: str) -> list[dict]:
        resp = self._request(
            "GET", f"/users/{uid}/role-mappings/realm", "admin_get_user_roles")
        resp.raise_for_status()
        return list(resp.json())

    def add_realm_roles(self, uid: str, roles: list[dict]) -> None:
        if not roles:
            return
        resp = self._request(
            "POST", f"/users/{uid}/role-mappings/realm", "admin_add_user_roles",
            json=roles)
        resp.raise_for_status()

    def remove_realm_roles(self, uid: str, roles: list[dict]) -> None:
        if not roles:
            return
        # DELETE with a body (role representations) — Keycloak Admin REST contract.
        resp = self._request(
            "DELETE", f"/users/{uid}/role-mappings/realm", "admin_remove_user_roles",
            json=roles)
        resp.raise_for_status()

    def list_realm_roles(self) -> list[dict]:
        resp = self._request("GET", "/roles", "admin_list_realm_roles")
        resp.raise_for_status()
        return list(resp.json())

    def get_realm_role(self, name: str) -> dict:
        """GET /roles/{name} → RoleRep ({id,name}), cached ~5 min."""
        now = time.time()
        if (now - self._role_cache_at) > self._ROLE_CACHE_TTL:
            self._role_cache = {}
        cached = self._role_cache.get(name)
        if cached is not None:
            return cached
        resp = self._request("GET", f"/roles/{name}", "admin_get_realm_role")
        resp.raise_for_status()
        rep = dict(resp.json())
        if not self._role_cache:
            self._role_cache_at = now
        self._role_cache[name] = rep
        return rep

    # ── client-role mappings (shared ain-* realm: app roles are CLIENT roles on the
    # audience client agentos-api). Needs the SA's view-clients/query-clients role.
    def get_client_uuid(self, client_id: str) -> str | None:
        """Resolve a client's internal uuid by clientId (cached). None if not found."""
        cached = self._client_uuid_cache.get(client_id)
        if cached:
            return cached
        resp = self._request("GET", "/clients", "admin_list_clients",
                             params={"clientId": client_id})
        resp.raise_for_status()
        arr = list(resp.json())
        uuid = arr[0].get("id") if arr else None
        if uuid:
            self._client_uuid_cache[client_id] = uuid
        return uuid

    def list_client_roles(self, client_uuid: str) -> list[dict]:
        resp = self._request("GET", f"/clients/{client_uuid}/roles", "admin_list_client_roles")
        resp.raise_for_status()
        return list(resp.json())

    def get_client_role(self, client_uuid: str, name: str) -> dict:
        resp = self._request("GET", f"/clients/{client_uuid}/roles/{name}", "admin_get_client_role")
        resp.raise_for_status()
        return dict(resp.json())

    def get_user_client_roles(self, uid: str, client_uuid: str) -> list[dict]:
        resp = self._request("GET", f"/users/{uid}/role-mappings/clients/{client_uuid}",
                             "admin_get_user_client_roles")
        resp.raise_for_status()
        return list(resp.json())

    def add_client_roles(self, uid: str, client_uuid: str, roles: list[dict]) -> None:
        if not roles:
            return
        resp = self._request("POST", f"/users/{uid}/role-mappings/clients/{client_uuid}",
                             "admin_add_user_client_roles", json=roles)
        resp.raise_for_status()

    def remove_client_roles(self, uid: str, client_uuid: str, roles: list[dict]) -> None:
        if not roles:
            return
        resp = self._request("DELETE", f"/users/{uid}/role-mappings/clients/{client_uuid}",
                             "admin_remove_user_client_roles", json=roles)
        resp.raise_for_status()

    # ── group memberships (tenant = the user's single /chains/<x> group) ────
    _GROUP_PAGE_MAX = 1000

    def get_group_by_path(self, path: str) -> dict | None:
        """GET /group-by-path/{path} → GroupRep, or None when the realm has no such group."""
        resp = self._request("GET", f"/group-by-path/{path.strip('/')}", "admin_get_group_by_path")
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return dict(resp.json())

    def get_user_groups(self, uid: str) -> list[dict]:
        """Direct memberships (each GroupRep carries ``path``). A full page means the
        listing may be truncated ⇒ fail loud rather than reconcile on a partial view."""
        resp = self._request("GET", f"/users/{uid}/groups", "admin_get_user_groups",
                             params={"first": 0, "max": self._GROUP_PAGE_MAX})
        resp.raise_for_status()
        rows = list(resp.json())
        if len(rows) >= self._GROUP_PAGE_MAX:
            raise RuntimeError(f"keycloak user {uid} has ≥{self._GROUP_PAGE_MAX} groups")
        return rows

    def list_members(self, path: str, operation: str) -> list[dict]:
        """ALL users of a group / role (``/groups/{id}/members``, ``/roles/{r}/users``,
        ``/clients/{c}/roles/{r}/users``), paged with first/max until a short page
        (never a silently truncated view); 404 (no such group/role) ⇒ ``[]``."""
        rows: list[dict] = []
        while True:
            resp = self._request("GET", path, operation,
                                 params={"first": len(rows), "max": self._GROUP_PAGE_MAX})
            if resp.status_code == 404:
                return rows
            resp.raise_for_status()
            page = list(resp.json())
            rows.extend(page)
            if len(page) < self._GROUP_PAGE_MAX:
                return rows

    def add_user_to_group(self, uid: str, group_id: str) -> None:
        resp = self._request("PUT", f"/users/{uid}/groups/{group_id}", "admin_add_user_group")
        resp.raise_for_status()

    def remove_user_from_group(self, uid: str, group_id: str) -> None:
        resp = self._request("DELETE", f"/users/{uid}/groups/{group_id}",
                             "admin_remove_user_group")
        resp.raise_for_status()


class KeycloakConflictError(RuntimeError):
    """Raised by ``create_user`` when Keycloak returns 409 (duplicate user)."""


class DirectoryUnavailableError(RuntimeError):
    """The user directory (Keycloak admin API) cannot answer a lookup.

    A deployment fault — the admin client is not configured (``config_key`` names the
    missing setting; ``permanent`` = no retry can fix it) or Keycloak is not reachable
    / refuses the service account. Never the same thing as "this user has no entry":
    callers must not turn it into "unknown user" (rules §0 fail-loud)."""

    code = "DIRECTORY_UNAVAILABLE"

    def __init__(self, reason: str, *, config_key: str | None = None,
                 permanent: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.config_key = config_key
        self.permanent = permanent


#: The setting the realm-admin client needs (``config_infra.get_keycloak_admin_client_secret``).
ADMIN_SECRET_KEY = "AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET"

_admin_client: KeycloakAdminClient | None = None
_admin_lock = threading.Lock()


def get_keycloak_admin_client() -> KeycloakAdminClient:
    """Lazy module singleton for the realm-admin client (one per realm).

    Fails LOUD (``RuntimeError``) at call time when the secret is unset so the API
    maps it to a 503. Reads the secret through the config home only."""
    global _admin_client
    with _admin_lock:
        if _admin_client is None:
            from services.api.config import get_keycloak_admin_client_secret
            secret = get_keycloak_admin_client_secret()
            if not secret:
                raise DirectoryUnavailableError(
                    f"keycloak admin client unavailable: {ADMIN_SECRET_KEY} is not set",
                    config_key=ADMIN_SECRET_KEY, permanent=True)
            _admin_client = KeycloakAdminClient(client_secret=secret)
        return _admin_client


@contextmanager
def directory_errors() -> Iterator[None]:
    """Turn a failed admin-API call into ``DirectoryUnavailableError`` (the client's
    own bounded retry has already run). A configuration error passes through as is."""
    try:
        yield
    except DirectoryUnavailableError:
        raise
    except (httpx.HTTPError, RuntimeError) as exc:
        raise DirectoryUnavailableError(
            f"keycloak directory not reachable ({type(exc).__name__}: {exc})") from exc


def find_enabled_user(username: str) -> dict | None:
    """The ONE enabled Keycloak user whose username is exactly ``username``; ``None``
    when there is no such user (or the search is ambiguous). Raises
    ``DirectoryUnavailableError`` when the directory cannot answer."""
    with directory_errors():
        users = [u for u in get_keycloak_admin_client().list_users(search=username)
                 if u.get("username") == username and u.get("enabled", False)]
    return users[0] if len(users) == 1 else None


_by_chain: dict[tuple[str, str | None], KeycloakServiceClient] = {}
_by_chain_lock = threading.Lock()


def get_runtime_keycloak_client(chain: str, scope: str | None = None) -> KeycloakServiceClient:
    """Return the per-chain runtime service client (Stage 3I).

    The runtime ALWAYS reads sessions through a chain-bound client
    (``agentos-runtime-<chain>``, secret from
    ``AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN_UPPER>``) so the minted token carries
    a verifiable ``chain`` claim and the API can enforce tenant on the read. A
    chain-less read is rejected by the API, so we fail closed here rather than
    mint a token that would just be 403'd. Clients are cached per chain (the
    chain set is a small closed enum) so the token cache is reused."""
    if not chain:
        raise RuntimeError("runtime session read requires a chain (tenant)")
    with _by_chain_lock:
        client = _by_chain.get((chain, scope))
        if client is None:
            from services.api.config import get_keycloak_client_secret
            secret = get_keycloak_client_secret(chain)
            client = KeycloakServiceClient(client_id=f"agentos-runtime-{chain}",
                                           client_secret=secret, scope=scope)
            _by_chain[(chain, scope)] = client
        return client
