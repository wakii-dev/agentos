"""Prometheus metrics for the dual-read authorization evaluator
(role-parameterization P0 §D-4 — the shadow-mode proof instrument).

``authz_shadow_discrepancy_total`` staying at ZERO across the full E2E surface
and N days of real use is the cutover gate (spec §Verification / Q-7) — it must
be observable from day one, before any tenant flag flips.

Label cardinality is deliberately bounded: permission keys (~40) × tenants (a
handful) × small enums. Usernames NEVER appear in labels (cardinality + PII) —
the structured log carries the username for triage.
"""
from __future__ import annotations

from prometheus_client import Counter

AUTHZ_DECISIONS = Counter(
    "authz_decisions_total",
    "Authorization decisions by the dual-read evaluator",
    ["permission", "model", "allow"],  # model: legacy | parameterized
)

AUTHZ_SHADOW_DISCREPANCY = Counter(
    "authz_shadow_discrepancy_total",
    "Dual-read disagreements (legacy vs parameterized) — MUST be 0 before cutover",
    ["permission", "tenant", "legacy_allow"],  # legacy_allow: the enforced-side verdict pre-cutover
)
