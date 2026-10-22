"""RBAC role-reconciliation guard (SoT-migration B1).

Locks the invariant that ``VALID_ROLES`` is the authoritative superset:

  1. Every realm role in ``infra/keycloak/realm-export.json`` (the prod RBAC
     source of truth) is present in ``VALID_ROLES`` — otherwise a
     ``require_role(<realm-role>)`` would crash the API at import.
  2. Every role literal used as a worker ``owner_role`` / ``approver_role`` that
     denotes an RBAC role is present in ``VALID_ROLES``.
  3. ``require_role(...)`` rejects unknown roles (closed-set enforcement still
     fires).

Regression target: ``hr.*`` realm roles + ``finance.bank_ops`` owner_role were
absent from ``VALID_ROLES`` before B1.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.api.auth import IMPLICIT_ROLES, VALID_ROLES, require_role

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_REALM_EXPORT = _REPO_ROOT / "infra" / "keycloak" / "realm-export.json"
_PROD_TEMPLATE = _REPO_ROOT / "infra" / "keycloak" / "agentos-realm.template.json"


def _realm_roles() -> set[str]:
    data = json.loads(_REALM_EXPORT.read_text(encoding="utf-8"))
    return {r["name"] for r in data.get("roles", {}).get("realm", [])}


def _load_prod_template() -> dict:
    """Parse the prod realm template by replacing every ``${...}`` placeholder
    with a dummy literal so the result is valid JSON (envsubst-equivalent)."""
    import re

    raw = _PROD_TEMPLATE.read_text(encoding="utf-8")
    rendered = re.sub(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}", "DUMMY", raw)
    return json.loads(rendered)


def _prod_template_roles() -> set[str]:
    data = _load_prod_template()
    return {r["name"] for r in data.get("roles", {}).get("realm", [])}


def test_realm_export_exists():
    assert _REALM_EXPORT.is_file(), f"realm export missing at {_REALM_EXPORT}"


def test_realm_roles_subset_of_valid_roles():
    """Every realm role MUST be in VALID_ROLES (VALID_ROLES ⊇ realm roles)."""
    missing = _realm_roles() - set(VALID_ROLES)
    assert not missing, (
        f"realm roles absent from VALID_ROLES: {sorted(missing)}; "
        "require_role() on any of these would crash at import"
    )


#: Roles a Keycloak realm may carry: VALID_ROLES minus the IMPLICIT ones
#: (``tenant.member`` is server-derived, never a realm/client role — spec
#: v3-identity-access-layer D-1/R-2).
_REALM_ROLES_EXPECTED = set(VALID_ROLES - IMPLICIT_ROLES)


def test_realm_roles_equal_valid_roles():
    """Bidirectional drift guard: the realm role set MUST equal VALID_ROLES minus
    the implicit roles.

    A role in VALID_ROLES but not the realm means no Keycloak user can be granted
    it (dead role); a role in the realm but not VALID_ROLES crashes require_role
    at import. Either way it's drift — keep the realm export and the code role
    catalog in lock-step."""
    realm = _realm_roles()
    code = _REALM_ROLES_EXPECTED
    assert realm == code, (
        f"realm<->code role drift — only in realm: {sorted(realm - code)}; "
        f"only in VALID_ROLES: {sorted(code - realm)}"
    )


def test_realm_groups_match_roles():
    """Every realm role has a same-named group that grants exactly that role, so
    company identity admins assign access by group membership."""
    data = json.loads(_REALM_EXPORT.read_text(encoding="utf-8"))
    groups = {g["name"]: set(g.get("realmRoles", [])) for g in data.get("groups", [])}
    for role in _realm_roles():
        assert role in groups, f"realm role {role!r} has no matching group"
        assert role in groups[role], f"group {role!r} must grant role {role!r}"


def test_hr_roles_present():
    """B1 regression: the hr.* roles from the realm must be reconciled."""
    for role in ("hr.lead", "hr.operator", "hr.approver", "hr.auditor"):
        assert role in VALID_ROLES


def test_bank_ops_owner_role_present():
    """B1 regression: finance.bank_ops (a worker owner_role) must be present."""
    assert "finance.bank_ops" in VALID_ROLES


def test_bootstrap_owner_roles_subset():
    """Owner-role *RBAC* literals referenced in the enterprise bootstrap that map
    onto the finance/hr/platform/workflow/builder role namespaces must all be in
    VALID_ROLES. (Worker-org owner_role values outside those namespaces — e.g.
    ``platform.runtime`` placeholders — are worker metadata, not RBAC gates, and
    are intentionally not asserted here.)"""
    bootstrap = (_REPO_ROOT / "services" / "runtime" / "workers"
                 / "bootstrap_enterprise.py")
    text = bootstrap.read_text(encoding="utf-8")
    # Extract owner_role string literals.
    import re
    literals = set(re.findall(r"owner_role[\"']?\s*[:=]\s*[\"']([^\"']+)[\"']", text))
    rbac_literals = {r for r in literals
                     if r in _realm_roles() or r == "finance.bank_ops"}
    missing = rbac_literals - set(VALID_ROLES)
    assert not missing, f"bootstrap owner_roles absent from VALID_ROLES: {sorted(missing)}"


def test_prod_template_exists():
    assert _PROD_TEMPLATE.is_file(), f"prod realm template missing at {_PROD_TEMPLATE}"


def test_prod_template_roles_equal_local_realm():
    """The prod realm template MUST declare the SAME 13 roles as the local realm
    export — otherwise the prod and local realms can drift (a user granted a role
    locally would hit a missing role in prod, or vice versa)."""
    local = _realm_roles()
    prod = _prod_template_roles()
    assert local == prod, (
        f"prod-template <-> local-realm role drift — only in local: "
        f"{sorted(local - prod)}; only in prod template: {sorted(prod - local)}"
    )


def test_prod_template_roles_equal_valid_roles():
    """And the prod template roles MUST equal VALID_ROLES − IMPLICIT_ROLES."""
    assert _prod_template_roles() == _REALM_ROLES_EXPECTED


def test_implicit_roles_absent_from_realm_files():
    """An implicit role in a realm file would let IAM 'grant' a role the server
    strips anyway (confusing) — or, worse, suggest it is assignable. Never."""
    assert not (_realm_roles() & IMPLICIT_ROLES)
    assert not (_prod_template_roles() & IMPLICIT_ROLES)


def test_prod_template_carries_no_users():
    """Prod realm template must NOT ship dev users (company manages identities)."""
    data = _load_prod_template()
    assert not data.get("users"), "prod template must have no users array"


def test_prod_template_web_client_has_chain_and_audience_mappers():
    """agentos-web in the prod template MUST carry the `chain` attribute mapper
    and the `agentos-api` audience mapper."""
    data = _load_prod_template()
    clients = {c["clientId"]: c for c in data.get("clients", [])}
    assert "agentos-web" in clients, "prod template missing agentos-web client"
    assert "agentos-api" in clients, "prod template missing agentos-api client"
    mappers = clients["agentos-web"].get("protocolMappers", [])
    chain = any(m.get("config", {}).get("user.attribute") == "chain" for m in mappers)
    audience = any(
        m.get("config", {}).get("included.client.audience") == "agentos-api"
        for m in mappers
    )
    assert chain, "agentos-web missing a `chain` attribute mapper"
    assert audience, "agentos-web missing the `agentos-api` audience mapper"


def test_prod_template_web_client_matches_app_login_flow():
    """The prod web client's grant config MUST match what the app's ``/auth/login``
    actually uses. ``services/api/auth.login()`` (active when DEV_AUTH=false, i.e.
    prod) issues tokens via a Resource-Owner-Password-Credentials (ROPC / direct
    access) grant against ``agentos-web`` — there is NO authorization-code/PKCE
    redirect flow in the SPA. So ``directAccessGrantsEnabled`` MUST be true, or
    every prod human login returns 401. This mirrors the working local realm
    export, keeping prod and local in lock-step."""
    data = _load_prod_template()
    clients = {c["clientId"]: c for c in data.get("clients", [])}
    web = clients["agentos-web"]
    assert web.get("directAccessGrantsEnabled") is True, (
        "prod agentos-web must have directAccessGrantsEnabled=true — the app's "
        "/auth/login uses the password (ROPC) grant against this client; "
        "disabling it breaks all prod logins (no PKCE redirect flow exists)"
    )
    # PKCE S256 stays configured (harmless, enforced for any standard-flow logins).
    assert web.get("attributes", {}).get("pkce.code.challenge.method") == "S256"


def test_require_role_accepts_valid_role():
    # Should not raise at construction time.
    require_role("hr.lead")
    require_role("finance.bank_ops")


def test_require_role_rejects_unknown():
    with pytest.raises(ValueError):
        require_role("definitely.not.a.role")
