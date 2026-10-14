# CSA MAESTRO 7-Layer Threat Model — AgentOps

> **Scope:** AgentOps platform (FPT Retail Finance)
> **Date:** 2026-05-23
> **Framework:** CSA MAESTRO (Multi-Agent Environment Security Threat & Risk Operations)
> **Owner:** Security & Compliance Lead
> **Status:** Living document — CASAN Phase 1 WS 1.2

---

## Layer 1: Foundation Model (Claude API Integration)

**Assets:**
- Anthropic Claude API credentials (API key)
- System prompts (proprietary business logic)
- Model routing configuration (`services/runtime/ai/llm_service.py` L15–30)
- Feature-to-tier mapping (light/standard/heavy)

**Threats (STRIDE):**
| Threat | Category | Description |
|---|---|---|
| T1.1 | Spoofing | Attacker uses stolen API key to impersonate AgentOps |
| T1.2 | Tampering | Man-in-middle modifies prompts/responses in transit |
| T1.3 | Repudiation | LLM invocations without audit trail |
| T1.4 | Information Disclosure | System prompts leaked via prompt extraction attacks |
| T1.5 | Denial of Service | Token exhaustion via crafted large inputs |
| T1.6 | Elevation of Privilege | Prompt injection hijacks model behavior |

**Agentic-Specific Risks:**
- Prompt injection (direct + indirect) — OWASP Agentic §7
- Cascading hallucinations from model errors — OWASP Agentic §4
- Model version drift causing behavioral changes without notice

**Existing Mitigations:**
- API key stored in K8s Secret (not in code) — `infra/helm/`
- HTTPS-only communication with Anthropic API
- `services/runtime/ai/audit.py`: Every invocation recorded with model, tokens,
  latency, status, redaction state
- `services/runtime/ai/redactor.py`: PII stripped before sending to model
- Circuit breaker pattern in llm_service.py prevents runaway calls
- Server-side system prompt construction (no user passthrough)

**Residual Risk:** Medium — prompt injection detection not yet implemented;
model version pinning relies on Anthropic's API stability.

---

## Layer 2: Data Operations (PostgreSQL + MinIO)

**Assets:**
- PostgreSQL database (workflow configs, audit logs, agent registry, AI invocations)
- MinIO object storage (Excel/PDF artifacts, uploaded files)
- Database credentials (connection string)
- Data integrity (financial reconciliation results)

**Threats (STRIDE):**
| Threat | Category | Description |
|---|---|---|
| T2.1 | Spoofing | Unauthorized DB access via leaked connection string |
| T2.2 | Tampering | Modification of audit records or workflow configs |
| T2.3 | Repudiation | Data changes without attribution |
| T2.4 | Information Disclosure | PII exposure from database dumps |
| T2.5 | Denial of Service | Database resource exhaustion |
| T2.6 | Elevation of Privilege | SQL injection via unsanitized inputs |

**Agentic-Specific Risks:**
- Memory poisoning via tampered workflow configs — OWASP Agentic §3
- Data exfiltration through agent-accessible MinIO buckets
- Integrity loss in financial reconciliation data (business-critical)

**Existing Mitigations:**
- PostgreSQL with parameterized queries (psycopg, no ORM) — `docs/conventions/backend-architecture.md`
- K8s Secret for DB credentials
- Soft-delete pattern (status column) — preserves audit trail
- TIMESTAMPTZ (UTC) for all timestamps — consistent audit timeline
- MinIO access via service account (not user credentials)
- Redactor strips PII before data enters AI pipeline

**Residual Risk:** Medium — single shared DB credential (not per-agent scoped);
no encryption at rest enforcement verified.

---

## Layer 3: Agent Framework (services/runtime/agents/)

**Assets:**
- Agent registry (`services/runtime/agents/registry.py`) — 7 bootstrap agents
- Agent type definitions (`services/runtime/agent_types/__init__.py`) — 9 types
- Policy engine (`services/runtime/agents/policy_engine.py`)
- Workflow runtime (Temporal activities)
- Agent capabilities and config schemas

**Threats (STRIDE):**
| Threat | Category | Description |
|---|---|---|
| T3.1 | Spoofing | Agent impersonation within workflow |
| T3.2 | Tampering | Modification of agent config at runtime |
| T3.3 | Repudiation | Agent actions without audit attribution |
| T3.4 | Information Disclosure | Agent leaks data across workflow boundaries |
| T3.5 | Denial of Service | Runaway agent loop consuming resources |
| T3.6 | Elevation of Privilege | Agent exceeds declared capabilities |

**Agentic-Specific Risks:**
- Tool misuse — agent invokes tools beyond intended scope — OWASP Agentic §1
- Excessive agency — agent takes unauthorized actions — OWASP Agentic §5
- Agent identity abuse — impersonation across workflow steps — OWASP Agentic §2

**Existing Mitigations:**
- AgentSpec with immutable `agent_id`, `kind`, `risk_level` (registry.py)
- 9 purpose-specific agent types with JSON Schema config validation
- PolicyEngine evaluates before action execution (deny/escalate/allow)
- `action` type: `requires_approval: true`, `dry_run_default: true`
- Temporal activity timeouts prevent infinite loops
- Display name validation prevents human-name spoofing

**Residual Risk:** Medium — no runtime capability enforcement; no per-agent
rate limiting; DelegationLevel not yet implemented.

---

## Layer 4: Deployment Infrastructure (Helm + K8s)

**Assets:**
- Kind cluster `ho-agentops` (dev) / production K8s cluster
- Helm charts (`infra/helm/`) — API, UI, Worker, Worker-Browser
- Container images (agentops-api, agentops-ui, agentops-worker, agentops-worker-browser)
- Ingress controller (nginx) with TLS
- Keycloak (identity provider)

**Threats (STRIDE):**
| Threat | Category | Description |
|---|---|---|
| T4.1 | Spoofing | Compromised container image (supply chain) |
| T4.2 | Tampering | Helm values modification in transit |
| T4.3 | Repudiation | Deployment without audit trail |
| T4.4 | Information Disclosure | Secrets exposed in pod env vars |
| T4.5 | Denial of Service | Resource exhaustion (no limits) |
| T4.6 | Elevation of Privilege | Container escape |

**Agentic-Specific Risks:**
- Inadequate sandboxing — agent pods can reach any cluster service — OWASP Agentic §9
- Supply chain compromise via poisoned base images — OWASP Agentic §6
- Browser worker with full Chromium capabilities (potential escape vector)

**Existing Mitigations:**
- `readOnlyRootFilesystem: true` on all pods
- `runAsNonRoot: true` on all pods
- Separate browser worker pod (isolation from API)
- Pinned Helm chart versions
- TLS on ingress (nginx)
- Keycloak RS256 JWT validation in production

**Residual Risk:** Medium — no NetworkPolicy; no seccomp profiles; no SBOM;
no image signing/verification.

---

## Layer 5: Evaluation & Observability (OTel + services/runtime/ai/eval/)

**Assets:**
- OpenTelemetry traces and metrics
- AI invocation audit records (`ai_invocations` table)
- Grafana dashboards (`infra/grafana/dashboards/`)
- Evaluation harness (`services/runtime/ai/eval/`)
- Cost and performance metrics

**Threats (STRIDE):**
| Threat | Category | Description |
|---|---|---|
| T5.1 | Spoofing | Injected fake telemetry data |
| T5.2 | Tampering | Modification of audit records post-facto |
| T5.3 | Repudiation | Missing telemetry for critical operations |
| T5.4 | Information Disclosure | PII in traces/logs |
| T5.5 | Denial of Service | Telemetry pipeline overwhelm |
| T5.6 | Elevation of Privilege | Dashboard access without proper auth |

**Agentic-Specific Risks:**
- Cascading hallucination detection failure — eval harness misses quality degradation
- Observability blind spots in agent-to-agent communication
- Cost explosion undetected due to missing budget alerts

**Existing Mitigations:**
- `services/runtime/ai/audit.py`: Records every AI invocation with full metadata
- OTel GenAI semantic conventions (span attributes for model, tokens, status)
- Audit failure is non-fatal (warn + continue) — never crashes LLM calls
- Redactor applied before audit (PII not stored in traces)
- Per-feature model tier routing limits cost per operation

**Residual Risk:** Low-Medium — no per-tenant budget enforcement; no automated
anomaly alerting on cost spikes; eval harness coverage incomplete.

---

## Layer 6: Security & Compliance (RBAC + Audit + Redactor)

**Assets:**
- RBAC system (`services/api/auth.py`) — 9 roles, closed-set
- Keycloak realm configuration
- Redaction policies (`services/runtime/ai/redactor.py`)
- Policy DSL engine and policy files
- Audit trail (ai_invocations + OTel)

**Threats (STRIDE):**
| Threat | Category | Description |
|---|---|---|
| T6.1 | Spoofing | Token forgery (JWT manipulation) |
| T6.2 | Tampering | Role escalation via token modification |
| T6.3 | Repudiation | Actions without principal attribution |
| T6.4 | Information Disclosure | PII bypass through redactor gaps |
| T6.5 | Denial of Service | Auth service unavailability |
| T6.6 | Elevation of Privilege | Role not in VALID_ROLES bypasses check |

**Agentic-Specific Risks:**
- Excessive privileges — shared DB credential for all agents — OWASP Agentic §10
- Agent identity abuse — no per-agent cryptographic identity — OWASP Agentic §2
- Redactor bypass via encoding tricks (base64, unicode normalization)

**Existing Mitigations:**
- Closed-set VALID_ROLES with boot-time validation (auth.py L42–55)
- `require_role()` decorator on every endpoint
- Keycloak RS256 JWT in production (JWKS validation)
- Dev auth isolated behind `AGENTOPS_DEV_AUTH` flag
- Redactor with Presidio NER defense-in-depth
- PolicyRegistry fail-closed (UnknownPolicyError on missing policy)
- TokenMap TTL 30 min (ephemeral, no persistent token storage)

**Residual Risk:** Low — closed-set RBAC is strong; main gap is per-agent
credential scoping and redactor encoding bypass testing.

---

## Layer 7: Agent Ecosystem (Multi-Agent + External Clients)

**Assets:**
- Multi-agent workflow orchestration (Temporal)
- External portal integrations (browser fetch agent)
- Webhook/notify agent (outbound communications)
- Template marketplace (workflow templates)
- Client API consumers

**Threats (STRIDE):**
| Threat | Category | Description |
|---|---|---|
| T7.1 | Spoofing | External system impersonation |
| T7.2 | Tampering | Poisoned data from external portals |
| T7.3 | Repudiation | External actions without audit |
| T7.4 | Information Disclosure | Data leakage via webhook/notify |
| T7.5 | Denial of Service | External dependency failure cascading |
| T7.6 | Elevation of Privilege | Template with elevated permissions |

**Agentic-Specific Risks:**
- Supply chain compromise via external portal data — OWASP Agentic §6
- Indirect prompt injection via fetched portal content — OWASP Agentic §7
- Cascading failures when external services degrade — OWASP Agentic §4
- Insecure output handling when forwarding to external systems — OWASP Agentic §8

**Existing Mitigations:**
- Browser worker in isolated pod with Temporal timeout
- `notify` agent type has explicit `channel` + `recipients` config (no wildcard)
- `action` type `requires_approval: true` for external actions
- Template configs are platform-defined (no user-uploaded executable code)
- Webhook URLs validated against config schema

**Residual Risk:** Medium — no URL allowlist for browser fetch; no content
validation on fetched portal data; no outbound data loss prevention (DLP).

---

## Threat Heat Map

| Layer | Top Threat | Severity | Likelihood | Residual Risk |
|---|---|---|---|---|
| Layer 1: Foundation Model | T1.6 Prompt Injection | Critical | Medium | Medium |
| Layer 2: Data Operations | T2.2 Data Tampering | High | Low | Medium |
| Layer 3: Agent Framework | T3.6 Privilege Escalation | High | Medium | Medium |
| Layer 4: Deployment Infra | T4.6 Container Escape | Critical | Low | Medium |
| Layer 5: Eval & Observability | T5.3 Missing Telemetry | Medium | Medium | Low-Medium |
| Layer 6: Security & Compliance | T6.4 PII Bypass | High | Low | Low |
| Layer 7: Agent Ecosystem | T7.2 Poisoned External Data | High | Medium | Medium |

### Risk Matrix (Severity × Likelihood)

```
              Low Likelihood    Medium Likelihood    High Likelihood
Critical    │ L4-T4.6          │ L1-T1.6            │                │
High        │ L2-T2.2, L6-T6.4│ L3-T3.6, L7-T7.2  │                │
Medium      │                  │ L5-T5.3            │                │
Low         │                  │                    │                │
```

---

## Cross-Reference to OWASP Agentic Mapping

| MAESTRO Layer | OWASP Agentic Risk(s) | Shared Mitigations |
|---|---|---|
| Layer 1 | §7 Prompt Injection, §4 Cascading Hallucinations | Redactor, server-side prompts, audit |
| Layer 2 | §3 Memory Poisoning | Stateless agents, TokenMap TTL, parameterized queries |
| Layer 3 | §1 Tool Misuse, §2 Identity Abuse, §5 Excessive Agency | PolicyEngine, type separation, risk_level |
| Layer 4 | §9 Inadequate Sandboxing | readOnlyRoot, runAsNonRoot, pod isolation |
| Layer 5 | §4 Cascading Hallucinations | Reconcile agent, detect agent, audit trail |
| Layer 6 | §2 Identity Abuse, §10 Excessive Privileges | Closed-set RBAC, require_role, Keycloak |
| Layer 7 | §6 Supply Chain, §7 Indirect Injection, §8 Insecure Output | Approval gates, isolated browser, notify config |

See `docs/security/owasp-agentic-mapping.md` for detailed per-risk analysis.

---

## Recommendations for Phase 2+

1. **Layer 1:** Implement prompt injection sentinel + output validation (Phase 2 WS 2.x)
2. **Layer 3:** Runtime capability enforcement + DelegationLevel (Phase 1 WS 1.5)
3. **Layer 4:** NetworkPolicy + seccomp profiles (Phase 2)
4. **Layer 5:** Per-tenant budget enforcement + cost alerting (Phase 2)
5. **Layer 7:** URL allowlist for browser fetch + outbound DLP (Phase 2)
