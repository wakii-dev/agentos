# ADR-0009: CSA MAESTRO 7-Layer Threat Model

## Status

Accepted

## Date

2026-05-23

## Context

CASAN Level 4 mandates a structured threat model using the CSA MAESTRO framework
before any agent operates in production workflows. MAESTRO provides a 7-layer
decomposition specific to agentic AI systems, complementing traditional STRIDE
analysis with agent-specific risk categories.

AgentOps had no formal threat model document. Security controls existed in code
(redactor, policy engine, RBAC) but were not mapped to a recognized framework.

## Decision

1. Adopt CSA MAESTRO as the primary threat modeling framework for AgentOps.
2. Create `docs/security/maestro-threat-model.md` documenting all 7 layers with
   STRIDE threats, agentic-specific risks, existing mitigations, and residual risk.
3. Include a threat heat map (severity × likelihood × residual risk) for
   prioritization.
4. Cross-reference to OWASP Agentic Top 10 mapping (ADR-0008) where mitigations
   overlap.
5. Treat as a living document — update when new agent types, integrations, or
   infrastructure changes are introduced.

## Consequences

- Security reviews have a structured framework to assess new features against.
- Residual risk is explicitly documented — no hidden assumptions.
- Phase 2+ work items are traceable to specific threat model gaps.
- New agent types must be assessed against Layer 3 + Layer 7 before deployment.
- Annual threat model review required per CASAN Level 4 maintenance.
