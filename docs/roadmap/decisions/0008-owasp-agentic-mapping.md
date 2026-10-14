# ADR-0008: OWASP Agentic Top 10 + LLM Top 10 Mapping

## Status

Accepted

## Date

2026-05-23

## Context

CASAN Level 4 requires explicit mapping of all OWASP Agentic Top 10 risks against
platform controls. AgentOps had implicit controls (redactor, policy engine, RBAC)
but no formal gap analysis documenting coverage vs residual risk.

Additionally, OWASP LLM Top 10 (2025) contains risks not fully addressed by the
Agentic Top 10 — specifically training data extraction, model DoS, and insecure
plugin design — requiring a delta analysis.

## Decision

1. Create `docs/security/owasp-agentic-mapping.md` as the living document mapping
   all 10 Agentic risks + 3 LLM delta risks to current controls and planned mitigations.
2. Add `scripts/check-agentic-controls.mjs` as a CI gate verifying document
   completeness and control file existence.
3. Each risk section cites specific code paths (file + line ranges) — no fabricated
   references.
4. New mitigations identified are tracked with status (in-place / planned /
   accepted-risk) and cross-referenced to CSA MAESTRO layers.

## Consequences

- Security review can verify coverage by reading one document.
- CI gate prevents regression (accidental deletion of control files).
- Planned mitigations become trackable work items for subsequent phases.
- Document must be updated when new agent types or AI features are added.
