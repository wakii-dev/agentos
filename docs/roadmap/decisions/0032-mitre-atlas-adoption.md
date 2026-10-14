# ADR 0032 — MITRE ATLAS Adoption for AI Red-Teaming

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** Security Lead, Platform Lead
> **Work Stream:** WS 3.2 (CASAN Phase 3)

## Context

AgentOps has an existing security posture based on OWASP Agentic Top 10 (WS 1.1) and MAESTRO threat model (WS 1.3). However, these frameworks focus on defensive categorization. We need a structured offensive testing methodology specifically designed for AI/ML systems to:

1. Systematically identify attack surfaces unique to LLM-powered agent platforms
2. Establish repeatable red-team exercises with measurable coverage
3. Build detection engineering aligned with known adversarial techniques
4. Benchmark our defenses against industry-standard attack catalogs

MITRE ATLAS (Adversarial Threat Landscape for AI Systems) provides this — it is the AI/ML equivalent of MITRE ATT&CK for traditional systems.

## Decision

Adopt MITRE ATLAS as the primary framework for:
- **Surface mapping:** Each AgentOps component mapped to ATLAS tactics + techniques
- **Red-team exercises:** Quarterly exercises scoped by ATLAS technique rotation
- **Detection engineering:** Sigma-style rules aligned to ATLAS technique IDs
- **Bug bounty:** Vulnerability categories aligned to ATLAS taxonomy
- **CI integration:** Lightweight adversarial subset (`@pytest.mark.security and @pytest.mark.ci_fast`) runs on every MR; full suite on schedule

### Implementation

1. Surface mapping at `docs/security/atlas/agentops-surface-mapping.md` — 11 components × 16 techniques
2. Test suite at `services/tests/security/test_atlas_techniques.py` — ≥10 techniques with automated assertions
3. Detection rules at `infra/grafana/alerts/atlas-*.yaml` — ≥10 Sigma-style rules
4. Quarterly framework at `docs/security/red-team/quarterly-framework.md`
5. CI fast-track: `pytest -m "security and ci_fast"` in MR pipelines (< 30s)

## Alternatives Considered

| Alternative | Reason Rejected |
|---|---|
| OWASP only | Defensive-only; no structured offensive methodology |
| Custom taxonomy | Not industry-standard; harder to communicate with external assessors |
| MITRE ATT&CK only | Designed for traditional IT; misses AI-specific techniques |
| No formal framework | Ad-hoc testing misses systematic coverage |

## Consequences

### Positive
- Industry-standard vocabulary for AI security findings
- Measurable technique coverage (% of ATLAS catalog tested)
- External red-team firms can align to same framework
- Detection rules directly traceable to threat techniques
- Bug bounty reporters use consistent taxonomy

### Negative
- ATLAS is evolving; technique IDs may change (mitigated: version-pin references)
- Additional CI time for security tests (mitigated: fast subset < 30s)
- Requires Red Team Lead hire to maintain program (JD prepared)

### Risks
- ATLAS coverage ≠ security (novel attacks may not be cataloged yet)
- Over-reliance on framework may create blind spots for creative attacks
- Mitigation: annual external red-team with "beyond ATLAS" scope

## References

- [MITRE ATLAS](https://atlas.mitre.org/)
- [OWASP Agentic Top 10](https://owasp.org/www-project-top-10-for-large-language-model-applications/)
- Internal: `docs/security/owasp-agentic-mapping.md`
- Internal: `docs/security/maestro-threat-model.md`
