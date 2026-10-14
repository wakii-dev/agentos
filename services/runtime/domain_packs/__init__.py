"""Domain-pack onboarding (spec ``docs/specs/domain-pack-onboarding.html``).

A *domain pack* is a declarative bundle that idempotently seeds everything a new
department / vertical needs that is DB source-of-truth — the domain (+ detection
keywords), its NIST profile, redaction policies, the department row, tenant
bindings, and the RBAC role→permission grants — through the existing SoT stores,
SEED-ONLY (never clobbering an admin edit).

The complementary *code half* (role IDENTITIES in ``auth.VALID_ROLES``, the
Keycloak realm roles/groups, the LLM ``domain_detected`` enum) stays in code by
the security model; ``scripts.onboard_domain_pack`` prints the exact snippets to
add for any pack role not yet declared in code.

Public surface:
  * ``DomainPack`` / ``parse`` / ``DomainPackError`` (schema)
  * ``load_pack_files`` / ``iter_packs`` (registry — read ``infra/domain_packs``)
  * ``apply_pack`` / ``apply_all_packs`` (loader — idempotent, seed-only, fail-safe)
"""
from __future__ import annotations

from .schema import DomainPack, DomainPackError, parse
from .registry import iter_packs, load_pack_files
from .loader import apply_all_packs, apply_pack

__all__ = [
    "DomainPack",
    "DomainPackError",
    "parse",
    "load_pack_files",
    "iter_packs",
    "apply_pack",
    "apply_all_packs",
]
