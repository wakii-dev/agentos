# ADR 0033 — NIST AI RMF Per-Industry Profiles

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** Compliance Lead, Platform Lead
> **Work Stream:** WS 3.8 (CASAN Phase 3)

## Context

AgentOps serves multiple verticals (Finance, HR, Customer Support) with different risk profiles, regulatory requirements, and stakeholder expectations. A one-size-fits-all governance approach cannot adequately address:

- Finance: high accuracy requirements, regulatory audit trails, amount-based thresholds
- HR: bias/fairness mandates, GDPR Article 22, employment discrimination law
- CSKH: transparency obligations, customer experience, escalation guarantees

NIST AI RMF 1.0 provides a flexible profile mechanism to tailor controls per context.

## Decision

Implement per-vertical NIST AI RMF profiles with runtime enforcement:

1. **3 profiles** at `docs/governance/nist-profiles/{finance,hr,cskh}.md` covering GOVERN/MAP/MEASURE/MANAGE
2. **Auto-detection** via `services/runtime/governance/vertical_detector.py` — detects vertical from workflow metadata, tenant config, or template name
3. **Profile loader** at `services/runtime/governance/nist_profile_loader.py` — returns mandatory controls and delegation limits per vertical
4. **Policy gate** via `vertical_profile_gate()` in `policy_engine.py` — enforces delegation limits per vertical at runtime
5. **Fallback** to `general` profile for workflows without explicit vertical assignment (backwards-compatible)

## Alternatives Considered

| Alternative | Reason Rejected |
|---|---|
| Single universal profile | Cannot address vertical-specific regulations (employment law vs financial regulation) |
| Per-workflow profiles | Too granular; maintenance burden; verticals share common controls |
| Manual profile assignment only | Error-prone; auto-detection with override is safer |

## Consequences

### Positive
- Regulatory compliance tailored per vertical (EU AI Act, GDPR, labor law)
- Runtime enforcement prevents delegation violations
- Backwards-compatible (general fallback)
- Quarterly review cadence ensures profiles stay current

### Negative
- Additional complexity in policy evaluation path
- Profile maintenance overhead (3 profiles × quarterly reviews)
- Auto-detection may misclassify edge-case workflows (mitigated: explicit override via metadata.vertical)
