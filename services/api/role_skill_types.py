"""RBAC role skill_types (role-parameterization P0, spec
``docs/specs/role-parameterization.html`` §D-1/D-2 — approved 2026-06-10).

The CLOSED vocabulary of permission ranks. A full role in the parameterized
model is the PAIR ``(domain, skill_type)`` — the skill_type set here is the
code-owned half (semantics the code must understand: approver gates, auditor
read-only, builder authoring); the domain half is DATA (``domains`` table +
``user_domain_assignments``).

NOT to be confused with WORKER skill_types (``skill_types`` table /
``skill_types.admin`` permission) — those are worker-persona metadata for the
builder UI; these are authorization ranks.

This module is import-safe (no DB, no settings) — it is imported by the
permission evaluator and by the runtime assignments store for validation.
"""
from __future__ import annotations

# Q-1 (approved): ``builder`` is the 5th skill_type — authoring is a real rank,
# distinct from operating. Adding a 6th rank is a SECURITY decision → code MR.
ROLE_SKILL_TYPES: frozenset[str] = frozenset({
    "lead",
    "operator",
    "approver",
    "auditor",
    "builder",
})

# Global (domain-less) roles that stay first-class in Keycloak + code. These are
# NOT skill_types: they are not scoped by a domain assignment.
GLOBAL_ROLES: frozenset[str] = frozenset({
    "platform.admin",
})


def is_skill_type(value: str) -> bool:
    """Whether ``value`` is a member of the closed skill_type vocabulary."""
    return value in ROLE_SKILL_TYPES
