# ADR-0013: ISO 42001 System Readiness

## Status

Accepted

## Date

2026-05-23

## Context

CASAN Level 4 requires ISO/IEC 42001:2023 alignment for AI Management System (AIMS).
AgentOps had implicit governance (RBAC, audit, redactor) but no formal AIMS documentation
mapping controls to ISO 42001 Annex A clauses.

## Decision

1. Create AIMS skeleton in `docs/governance/` with 5 core documents:
   - AI Policy (scope, principles, accountability, oversight, risk approach)
   - Risk Register (seeded from MAESTRO threat model heat map, 12 entries)
   - Statement of Applicability (15 Annex A clauses mapped)
   - Incident Response procedure (AI-specific)
   - Responsible AI Checklist (10 items, mandatory for L3+ per CASAN §14.4)

2. Create `services/runtime/ai/responsible_ai_check.py` — programmatic validator
   for the 10-item checklist, integrated with DelegationLevel L3+ gate.

3. Create `scripts/iso42001-self-assess.py` — automated readiness scorer against
   15 Annex A clauses. Exit 0 if score ≥ 75%.

4. Create `scripts/iso42001-export-bundle.py` — audit-ready ZIP bundle generator
   for external auditor consumption.

## Consequences

- ISO 42001 certification readiness can be tracked quantitatively (self-assessment score).
- Audit preparation reduced from weeks to minutes (bundle export).
- Responsible AI Checklist enforces governance gate for autonomous agent workflows.
- Two clauses (A.7, A.13) remain partial — tracked for Phase 2 completion.
- Offline certification process remains a human activity (not automated).
