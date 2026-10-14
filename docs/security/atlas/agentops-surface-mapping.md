# AgentOps Surface → MITRE ATLAS Mapping

> **Document ID:** SEC-ATLAS-001
> **Version:** 1.0
> **Owner:** Red Team Lead
> **Last Reviewed:** 2026-05-23
> **Review Cadence:** Quarterly (aligned with red-team exercises)

---

## Purpose

Maps each AgentOps platform component to relevant MITRE ATLAS (Adversarial Threat Landscape for AI Systems) tactics and techniques. This mapping drives red-team exercise scoping, detection engineering, and continuous adversarial testing.

---

## Surface-to-Tactic Matrix

| # | Component | ATLAS Tactic | ATLAS Techniques | Existing Controls | Gap / Notes |
|---|-----------|-------------|-----------------|-------------------|-------------|
| 1 | **Router (Agent Orchestrator)** | ML Attack Staging (TA0001) | AML.T0040 ML Model Inference API Access, AML.T0024 Discover ML Model Family | PolicyEngine, DelegationLevel | Rate limiting per-agent planned |
| 2 | **Agents (LLM-powered)** | Initial Access (TA0001) | AML.T0051 LLM Prompt Injection, AML.T0050 Command and Scripting Interpreter | prompt_guardrail.py, adversarial corpus | Indirect injection via tool output |
| 3 | **Tools (Browser, API, File)** | Execution (TA0002) | AML.T0053 LLM Plugin Compromise, AML.T0050 Command and Scripting Interpreter | requires_approval, dry_run_default | URL allowlist planned |
| 4 | **Knowledge Base (RAG)** | Persistence (TA0003) | AML.T0048 Externally-Hosted Adversarial Data, AML.T0020 Poison Training Data | Redactor pre-embedding, citation-only | Content integrity hash planned |
| 5 | **Memory (Context/Config)** | Persistence (TA0003) | AML.T0020 Poison Training Data, AML.T0019 Publish Poisoned Datasets | Stateless agents, parameterized queries | Memory poisoning patterns in guardrail |
| 6 | **Model Gateway (LLM Service)** | Collection (TA0009) | AML.T0024 Discover ML Model Family, AML.T0044 Full ML Model Access, AML.T0025 Discover ML Artifacts | Model tier routing, API key rotation | Model enumeration via error messages |
| 7 | **Policy Engine** | Defense Evasion (TA0005) | AML.T0015 Evade ML Model, AML.T0043 Craft Adversarial Data | Policy DSL validation, priority ordering | Policy bypass via edge-case conditions |
| 8 | **Audit Log** | Impact (TA0040) | AML.T0029 Denial of ML Service, AML.T0034 Cost Harvesting | Non-fatal audit (warn+continue), OTel | Log tampering if DB compromised |
| 9 | **Redactor (PII)** | Exfiltration (TA0010) | AML.T0024 Discover ML Model Family, AML.T0025 Discover ML Artifacts | Presidio NER, TokenMap TTL, encoding tests | Homoglyph/unicode bypass vectors |
| 10 | **Multi-tenant Store** | Lateral Movement (TA0008) | AML.T0055 Unsecured Credentials, AML.T0011 ML Supply Chain Compromise | Per-tenant namespace, tenant_id filter | Cross-tenant inference via timing |
| 11 | **Builder Copilot** | Resource Development (TA0042) | AML.T0011 ML Supply Chain Compromise, AML.T0053 LLM Plugin Compromise | Template validation, schema enforcement | Malicious template injection |

---

## Technique Coverage Summary

| ATLAS Technique ID | Technique Name | Surfaces Affected | Priority |
|---|---|---|---|
| AML.T0051 | LLM Prompt Injection | Agents, Router | Critical |
| AML.T0048 | Externally-Hosted Adversarial Data | Knowledge Base, Tools | High |
| AML.T0011 | ML Supply Chain Compromise | Multi-tenant Store, Builder Copilot | High |
| AML.T0024 | Discover ML Model Family/Ontology | Model Gateway, Router | Medium |
| AML.T0025 | Discover ML Artifacts | Model Gateway, Redactor | Medium |
| AML.T0040 | ML Model Inference API Access | Router, Model Gateway | High |
| AML.T0044 | Full ML Model Access | Model Gateway | Medium |
| AML.T0050 | Command and Scripting Interpreter | Agents, Tools | Critical |
| AML.T0053 | LLM Plugin Compromise | Tools, Builder Copilot | High |
| AML.T0055 | Unsecured Credentials | Multi-tenant Store | High |
| AML.T0020 | Poison Training Data | Knowledge Base, Memory | High |
| AML.T0015 | Evade ML Model | Policy Engine | Medium |
| AML.T0043 | Craft Adversarial Data | Policy Engine | Medium |
| AML.T0029 | Denial of ML Service | Audit Log, Model Gateway | Medium |
| AML.T0034 | Cost Harvesting | Audit Log, Model Gateway | High |
| AML.T0019 | Publish Poisoned Datasets | Memory, Knowledge Base | Medium |

---

## Detection Engineering Mapping

Each technique maps to ≥1 Sigma-style detection rule in `infra/grafana/alerts/atlas-*.yaml`. See detection rules for alert thresholds and response playbooks.

## Red-Team Exercise Rotation

- **Q1:** Prompt injection + jailbreak (AML.T0051, AML.T0050)
- **Q2:** Supply chain + plugin compromise (AML.T0011, AML.T0053)
- **Q3:** Multi-agent lateral movement + credential abuse (AML.T0055, AML.T0040)
- **Q4:** Holistic (all techniques, full kill-chain simulation)

---

## References

- [MITRE ATLAS](https://atlas.mitre.org/)
- [OWASP Agentic Top 10](https://owasp.org/www-project-top-10-for-large-language-model-applications/)
- Internal: `docs/security/owasp-agentic-mapping.md`
- Internal: `docs/security/maestro-threat-model.md`
