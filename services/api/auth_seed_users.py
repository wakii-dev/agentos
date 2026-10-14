"""Dev/seed user catalog for ``AGENTOPS_DEV_AUTH=1`` logins.

Extracted from ``auth.py`` (code-health: that file sits at its legacy LOC
ceiling) — pure DATA, no behaviour. ``auth.SEED_USERS`` re-exports it, so every
existing ``from services.api.auth import SEED_USERS`` keeps working.

Each entry mirrors the Keycloak realm export
(``infra/keycloak/realm-export.json``): the same roles/groups, and a ``chain``
(tenant) attribute. ``departments`` is OPTIONAL (KB applicability hint,
ADR-0054 §3) and absent for every seed user today.
"""
from __future__ import annotations

from typing import Any


# Stage 3H: each dev user carries a `chain` (tenant) — the hard isolation
# boundary, mirrored by the `chain` user attribute + protocol mapper in the
# Keycloak realm export. admin.platform sits in a different chain (long_chau) so
# the cross-tenant isolation tests still exercise two distinct tenants.
SEED_USERS: dict[str, dict[str, Any]] = {
    "finance.lead": {
        "password": "demo",
        "email": "finance.lead@local",
        "name": "Finance Lead",
        "roles": ["finance.tax_lead", "finance.operator"],
        "groups": ["finance.tax_lead", "finance.operator"],
        "chain": "fptshop",
    },
    "finance.approver": {
        "password": "demo",
        "email": "approver@local",
        "name": "Finance Approver",
        "roles": ["finance.approver"],
        "groups": ["finance.approver"],
        "chain": "fptshop",
    },
    "finance.auditor": {
        "password": "demo",
        "email": "auditor@local",
        "name": "Finance Auditor",
        "roles": ["finance.auditor"],
        "groups": ["finance.auditor"],
        "chain": "fptshop",
    },
    "admin.platform": {
        "password": "demo",
        "email": "admin@local",
        "name": "Platform Admin",
        "roles": ["platform.admin"],
        "groups": ["platform.admin"],
        "chain": "long_chau",
    },
    # Wave-3 (Option C2) dev catalog for the 3 new roles. Mirrored in the
    # Keycloak realm export (``infra/keycloak/realm-export.json``) for prod.
    "workflow.publisher": {
        "password": "demo",
        "email": "workflow.publisher@local",
        "name": "Workflow Publisher",
        "roles": ["workflow.publish"],
        "groups": ["workflow.publish"],
        "chain": "fptshop",
    },
    "builder.finance": {
        "password": "demo",
        "email": "builder.finance@local",
        "name": "Finance Builder",
        "roles": ["builder.finance", "workflow.publish"],
        "groups": ["builder.finance", "workflow.publish"],
        "chain": "fptshop",
    },
    "builder.tax": {
        "password": "demo",
        "email": "builder.tax@local",
        "name": "Tax Builder",
        "roles": ["builder.tax", "workflow.publish"],
        "groups": ["builder.tax", "workflow.publish"],
        "chain": "fptshop",
    },
    # A non-admin authoring identity in the long_chau tenant — mirrors
    # builder.finance but in the other chain so cross-tenant isolation tests can
    # exercise two distinct non-admin proposers (the only other long_chau seed,
    # admin.platform, is an admin and sees everything).
    "builder.longchau": {
        "password": "demo",
        "email": "builder.longchau@local",
        "name": "Long Châu Builder",
        "roles": ["builder.finance", "workflow.publish"],
        "groups": ["builder.finance", "workflow.publish"],
        "chain": "long_chau",
    },
}


__all__ = ["SEED_USERS"]
