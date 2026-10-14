"""Keycloak service-account client for the agent runtime (R-03 / Stage 3I).

The runtime reads sessions through a confidential client bound to the run's
chain (tenant): ``agentops-runtime-<chain>``, via the OAuth2 client-credentials
grant. The minted token carries a hardcoded ``chain`` claim, so the API
classifies it as a service principal (``azp`` startswith ``agentops-runtime-`` →
``Principal.kind == 'service'``, ``tenant_id`` = chain) and enforces BOTH the
agent↔session binding AND tenant scope on the read. There is no chain-less
runtime client — a tenant-less read is rejected by the API.

Config from the environment — never hardcoded:
  - AGENTOPS_KEYCLOAK_CLIENT_SECRET_<CHAIN_UPPER>  (per-chain secret to mint)
  - AGENTOPS_KEYCLOAK_INTERNAL_URL                 (realm base, e.g. http://kc/realms/ho-agentops)
client_id is derived as ``agentops-runtime-<chain>``.
"""
from __future__ import annotations

import logging
import random
import threading
import time

import httpx

logger = logging.getLogger(__name__)


class KeycloakServiceClient:
    """Mints + caches a runtime service-account access token for one client."""

    # Refresh this many seconds before the token actually expires.
    _SKEW = 30

    def __init__(self, client_id: str, client_secret: str) -> None:
        # client_id/secret are always supplied per-chain by get_runtime_keycloak_client.
        self._client_id = client_id
        self._client_secret = client_secret
        from services.api.config import get_keycloak_internal_url
        realm_base = get_keycloak_internal_url(
            default="http://keycloak.ho-agentops-infra.svc.cluster.local/realms/ho-agentops",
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
                f"(set AGENTOPS_KEYCLOAK_CLIENT_SECRET_<CHAIN>)"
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


class KeycloakAdminClient:
    """Realm-admin client for the Admin Users feature (spec admin-users-keycloak).

    Authenticates via the confidential ``agentops-admin`` service-account
    (client-credentials) and talks to the Keycloak Admin REST API
    (``{kc_root}/admin/realms/{realm}``) to list/create users and reconcile their
    realm-role mappings. Reuses the SAME token cache + bounded-retry + metrics
    pattern as ``KeycloakServiceClient``. The secret is read from config
    (``get_keycloak_admin_client_secret``) and is NEVER logged.

    Fails LOUD (``RuntimeError``) when no secret is configured so the API maps it
    to a 503 rather than attempting an unauthenticated admin call.
    """

    _CLIENT_ID = "agentops-admin"
    _SKEW = 30
    _TIMEOUT = 10.0
    # Realm roles change rarely; cache the RoleRep lookup for ~5 min so a
    # multi-role reconcile does not re-fetch /roles/{name} on every request.
    _ROLE_CACHE_TTL = 300.0

    def __init__(self, client_secret: str | None) -> None:
        self._client_secret = client_secret
        from services.api.config import get_keycloak_internal_url
        realm_base = get_keycloak_internal_url(
            default="http://keycloak.ho-agentops-infra.svc.cluster.local/realms/ho-agentops",
        ).rstrip("/")
        self._token_url = f"{realm_base}/protocol/openid-connect/token"
        # realm = last path segment; kc_root = realm_base with /realms/{realm} stripped.
        parts = realm_base.split("/realms/")
        kc_root = parts[0] if len(parts) > 1 else realm_base
        self._realm = parts[1].split("/")[0] if len(parts) > 1 else "ho-agentops"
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
                "no secret for keycloak admin client agentops-admin "
                "(set AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET)"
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

    # ── client-role mappings (shared ain-* realm: app roles are client-scoped) ─
    # On the shared realm, AgentOps app roles live as CLIENT roles on the audience
    # client (agentops-api), not realm roles — so the admin-users feature must
    # read/write them here. Needs the SA's view-clients/query-clients role.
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


class KeycloakConflictError(RuntimeError):
    """Raised by ``create_user`` when Keycloak returns 409 (duplicate user)."""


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
                raise RuntimeError(
                    "keycloak admin client unavailable: "
                    "AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET is not set"
                )
            _admin_client = KeycloakAdminClient(client_secret=secret)
        return _admin_client


_by_chain: dict[str, KeycloakServiceClient] = {}
_by_chain_lock = threading.Lock()


def get_runtime_keycloak_client(chain: str) -> KeycloakServiceClient:
    """Return the per-chain runtime service client (Stage 3I).

    The runtime ALWAYS reads sessions through a chain-bound client
    (``agentops-runtime-<chain>``, secret from
    ``AGENTOPS_KEYCLOAK_CLIENT_SECRET_<CHAIN_UPPER>``) so the minted token carries
    a verifiable ``chain`` claim and the API can enforce tenant on the read. A
    chain-less read is rejected by the API, so we fail closed here rather than
    mint a token that would just be 403'd. Clients are cached per chain (the
    chain set is a small closed enum) so the token cache is reused."""
    if not chain:
        raise RuntimeError("runtime session read requires a chain (tenant)")
    with _by_chain_lock:
        client = _by_chain.get(chain)
        if client is None:
            from services.api.config import get_keycloak_client_secret
            secret = get_keycloak_client_secret(chain)
            client = KeycloakServiceClient(client_id=f"agentops-runtime-{chain}", client_secret=secret)
            _by_chain[chain] = client
        return client
