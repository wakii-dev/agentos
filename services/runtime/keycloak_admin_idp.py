"""Identity-provider link calls of the realm-admin client (spec kb-chat-mobile-embed §5.3a).

Methods of ``keycloak_client.KeycloakAdminClient`` (mixed in), kept in their own file
because ``keycloak_client.py`` sits at its 500-LOC budget. They go through the SAME
``_request`` (token cache, bounded retry with jitter, ``agentos_external_*`` metrics) —
no second admin transport. SYNC I/O like the rest of the admin client.
"""
from __future__ import annotations

from urllib.parse import quote

import httpx


class KeycloakAdminIdpLinks:
    """Exact-username lookup + federated-identity (IdP link) read/write."""

    def _request(self, method: str, path: str, operation: str, *,  # pragma: no cover
                 params: dict | None = None, json: object | None = None) -> httpx.Response:
        raise NotImplementedError  # provided by KeycloakAdminClient

    def find_users_by_username(self, username: str) -> list[dict]:
        """Users whose username is EXACTLY ``username`` (``exact=true``; enabled or not).
        Keycloak usernames are unique, so this is ``[]`` or one user."""
        resp = self._request("GET", "/users", "admin_find_user_exact",
                             params={"username": username, "exact": "true"})
        resp.raise_for_status()
        return [u for u in resp.json() if u.get("username") == username]

    def get_federated_identities(self, uid: str) -> list[dict]:
        """GET /users/{uid}/federated-identity → ``[{identityProvider, userId, userName}]``."""
        resp = self._request("GET", f"/users/{quote(uid, safe='')}/federated-identity",
                             "admin_get_federated_identities")
        resp.raise_for_status()
        return list(resp.json())

    def link_federated_identity(self, uid: str, alias: str, idp_user_id: str,
                                idp_user_name: str) -> None:
        """POST /users/{uid}/federated-identity/{alias}. 409 (a link to ``alias`` already
        exists) ⇒ ``KeycloakConflictError`` — never overwritten."""
        from .keycloak_client import KeycloakConflictError

        resp = self._request(
            "POST", f"/users/{quote(uid, safe='')}/federated-identity/{quote(alias, safe='')}",
            "admin_link_federated_identity",
            json={"identityProvider": alias, "userId": idp_user_id, "userName": idp_user_name})
        if resp.status_code == 409:
            raise KeycloakConflictError("federated identity already linked")
        resp.raise_for_status()
