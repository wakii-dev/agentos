# OWASP Agentic Top 10 — Gap Analysis & Mitigation Mapping

> **Scope:** AgentOps platform (FPT Retail Finance)
> **Date:** 2026-05-23
> **Owner:** Security & Compliance Lead
> **Status:** Living document — updated per CASAN Phase 1 WS 1.1

This document maps the OWASP Agentic Top 10 (v1.0, 2026) risks against AgentOps
current controls, identifies gaps, and defines mitigation plans.

---

## 1. Tool Misuse

**Risk:** Agents invoke tools (browser automation, API calls, file operations) in
unintended ways — e.g., fetching unauthorized URLs, exfiltrating data via webhook.

**Current Controls:**
- `services/runtime/agents/policy_engine.py` (L1–67): PolicyEngine evaluates
  declarative policies before any action execution. Effect `deny` or `escalate`
  blocks tool invocation.
- `templates/_schema/policy-dsl.v1.json`: Schema enforces `accountable_role` per
  policy — every tool invocation has a named human accountable.
- Agent type `action` (services/runtime/agent_types/__init__.py L139–149):
  `dry_run_default: true` + `requires_approval: true` — external actions require
  explicit human approval by default.

**Gap Analysis:**
- No runtime allowlist of permitted URLs/endpoints per agent instance.
- No rate limiting on tool invocations per agent per time window.
- No output validation on tool results before passing to next agent.

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Policy DSL `when` conditions restrict tool targets per agent | in-place |
| `requires_approval` default on `action` type | in-place |
| **[NEW] URL allowlist per agent instance in config_schema** | planned |
| **[NEW] Per-agent rate limiter (token bucket) on tool calls** | planned |
| **[NEW] Tool output schema validation before downstream propagation** | planned |

---

## 2. Agent Identity Abuse

**Risk:** An agent impersonates another agent or escalates its own privileges to
access resources beyond its scope.

**Current Controls:**
- `services/runtime/agents/registry.py` (L40–55): AgentSpec has `agent_id`,
  `kind`, `owner_role`, `risk_level` — identity is immutable after registration.
- `services/api/auth.py` (L1–30): Closed-set VALID_ROLES enforced at
  decorator-construction time — unknown roles crash the API at boot.
- `services/api/auth.py` (L155–170): `require_role()` validates Principal against
  VALID_ROLES; any role string not in the frozenset raises ValueError at import.
- Agent display_name validation (registry.py L30–45): Pattern-enforced naming
  prevents spoofing human-like names.

**Gap Analysis:**
- No per-agent cryptographic identity (signed agent tokens).
- Agent-to-agent calls within a workflow don't carry caller identity in context.
- No mutual TLS or signed assertions between agent runtime and external services.

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Closed-set RBAC with boot-time validation | in-place |
| AgentSpec immutable identity fields | in-place |
| Display name anti-spoofing regex | in-place |
| **[NEW] Agent identity JWT — signed per-invocation token with agent_id claim** | planned |
| **[NEW] Caller-chain propagation in workflow context (provenance header)** | planned |

---

## 3. Memory Poisoning

**Risk:** Adversary injects malicious content into agent memory/context that
persists across invocations, causing future decisions to be corrupted.

**Current Controls:**
- `services/runtime/ai/redactor.py` (L1–250): Redactor strips PII/identity before
  LLM calls — limits what enters the model context.
- TokenMap TTL 30 min (redactor.py L95): Ephemeral token maps expire, preventing
  stale context accumulation.
- No persistent agent memory store — agents are stateless per workflow run
  (Temporal activity model).

**Gap Analysis:**
- Template configs stored in DB could be poisoned if an attacker gains write access.
- Workflow run history (used for AI narrative features) could contain injected content.
- No integrity validation on data read from PostgreSQL before feeding to LLM.

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Stateless agent execution (no persistent memory) | in-place |
| Redactor strips identity before LLM context | in-place |
| TokenMap TTL prevents stale context | in-place |
| **[NEW] Content integrity hash on template configs (detect tampering)** | planned |
| **[NEW] Input sanitization layer on workflow history before AI narrative** | planned |

---

## 4. Cascading Hallucinations

**Risk:** One agent's hallucinated output is consumed as fact by downstream agents,
amplifying errors through the workflow chain.

**Current Controls:**
- `services/runtime/agent_types/__init__.py`: `reconcile` agent type performs
  cross-source validation — catches discrepancies between data sources.
- `detect` agent type (L107–130): Anomaly detection with severity thresholds
  flags logic errors and gaps.
- `approval` agent type (L132–147): Human approval gate breaks autonomous chains.
- Policy DSL `effect: escalate` (policy_engine.py): Forces human review when
  conditions match.

**Gap Analysis:**
- No confidence scoring on AI outputs that downstream agents can threshold on.
- No automatic circuit breaker when consecutive agent outputs fail validation.
- No cross-agent output consistency check within a single workflow run.

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Reconciliation agent validates cross-source data | in-place |
| Anomaly detection with severity thresholds | in-place |
| Human approval gates break autonomous chains | in-place |
| **[NEW] Confidence score field on LLMResponse, threshold gate per agent** | planned |
| **[NEW] Workflow-level consistency validator (compare outputs across steps)** | planned |

---

## 5. Excessive Agency

**Risk:** Agents take actions beyond their intended scope — e.g., an agent designed
to read data also writes/deletes, or an agent escalates its own delegation level.

**Current Controls:**
- Agent type separation (agent_types/__init__.py): 9 distinct types with
  purpose-specific config schemas — `transform` cannot invoke `action` capabilities.
- `risk_level` field on AgentSpec (registry.py L70): `normal | sensitive | risky_action`
  classification per agent.
- Policy DSL `effect: require_human` (policy-dsl.v1.json): Policies can mandate
  human involvement for high-risk actions.
- `action` type: `requires_approval: true` default.

**Gap Analysis:**
- No capability-based access control (CBAC) — agents aren't restricted to declared
  capabilities at runtime.
- No maximum action count per workflow run (runaway agent could loop).
- DelegationLevel not yet implemented (planned WS 1.5).

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Type-separated agent architecture | in-place |
| risk_level classification | in-place |
| Policy-enforced human gates | in-place |
| **[NEW] Runtime capability enforcement — agent can only invoke declared capabilities** | planned |
| **[NEW] Max-actions-per-run circuit breaker** | planned |

---

## 6. Supply Chain Compromise

**Risk:** Malicious or vulnerable dependencies in the agent runtime, LLM provider
compromise, or poisoned model weights.

**Current Controls:**
- Single LLM provider (Anthropic Claude) — no third-party plugins or model
  marketplace (llm_service.py L15–20).
- `ruff` linter enforced in CI — catches import of unknown modules.
- Helm charts pin image versions (infra/helm/).
- No user-uploaded code execution — agents are platform-defined types only.

**Gap Analysis:**
- No SBOM (Software Bill of Materials) generation in CI.
- No dependency vulnerability scanning (Dependabot/Snyk equivalent).
- No model provenance verification (hash of model version used).

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Single trusted LLM provider (no plugin marketplace) | in-place |
| Platform-defined agent types only (no user code) | in-place |
| Pinned Helm chart versions | in-place |
| **[NEW] SBOM generation in CI pipeline (CycloneDX/SPDX)** | planned |
| **[NEW] Model version hash logging in audit trail** | planned |

---

## 7. Prompt Injection (Direct + Indirect)

**Risk:** Attacker crafts input that hijacks agent behavior — either directly
(user-facing prompt) or indirectly (via data the agent processes).

**Current Controls:**
- `services/runtime/ai/redactor.py`: Redactor processes all input before LLM —
  strips identity tokens that could be used in injection payloads.
- Policy DSL conditions can match on input patterns (policy-dsl.v1.json `matches`
  operator supports regex).
- No direct user-to-LLM prompt path — all AI features go through
  `services/runtime/ai/llm_service.py` which constructs system prompts
  server-side.

**Gap Analysis:**
- No dedicated prompt injection detection layer (sentinel/canary tokens).
- No input length limits enforced before LLM call.
- Indirect injection via fetched portal data (browser agent downloads content
  that could contain injection payloads).
- No output validation to detect if LLM followed injected instructions.

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Server-side system prompt construction (no user prompt passthrough) | in-place |
| Redactor strips sensitive patterns from input | in-place |
| Policy DSL regex matching on inputs | in-place |
| **[NEW] Prompt injection sentinel — canary token in system prompt, verify in output** | planned |
| **[NEW] Input length + complexity limits before LLM invocation** | planned |
| **[NEW] Output instruction-following validator (detect hijacked responses)** | planned |

---

## 8. Insecure Output Handling

**Risk:** Agent outputs (LLM responses, computed results) are rendered or executed
without sanitization — enabling XSS, command injection, or data corruption.

**Current Controls:**
- `services/runtime/ai/redactor.py` (L170–175): `validate_no_leftover_tokens()`
  checks for unreplaced sentinel tokens in output.
- `assert_no_leak()` (redactor.py L177–190): Verifies no original identity leaks
  into redacted output.
- React UI uses JSX (auto-escapes HTML) — no `dangerouslySetInnerHTML` in
  agent output rendering.
- `report` agent type outputs structured Excel/PDF — not executable formats.

**Gap Analysis:**
- No Content-Security-Policy headers on API responses containing AI output.
- No structured output schema validation on LLM responses before use.
- Webhook/notify agent could forward unsanitized AI output to external systems.

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Token leak detection in output | in-place |
| Identity leak assertion | in-place |
| React JSX auto-escaping | in-place |
| Structured output formats (Excel/PDF) | in-place |
| **[NEW] JSON Schema validation on LLM structured outputs before downstream use** | planned |
| **[NEW] Sanitize AI output before webhook/notify forwarding** | planned |

---

## 9. Inadequate Sandboxing

**Risk:** Agent execution environment lacks isolation — a compromised agent can
access other agents' data, host resources, or escape its container.

**Current Controls:**
- K8s deployment with `readOnlyRootFilesystem: true`, `runAsNonRoot: true`
  (infra/helm/ security context).
- Temporal activity isolation — each agent step runs as a separate Temporal
  activity with its own timeout.
- Browser automation runs in dedicated `agentops-worker-browser` pod — separate
  from API pod.
- No shared filesystem between pods (MinIO object storage for artifacts).

**Gap Analysis:**
- No network policy restricting inter-pod communication (agent pods can reach
  any cluster service).
- No seccomp/AppArmor profiles on agent pods.
- Browser worker has full Chromium capabilities (no restricted sandbox flags).

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Read-only root filesystem | in-place |
| Non-root container execution | in-place |
| Separate browser worker pod | in-place |
| Temporal activity isolation with timeouts | in-place |
| **[NEW] K8s NetworkPolicy restricting agent pod egress** | planned |
| **[NEW] Seccomp profile for agent worker pods** | planned |

---

## 10. Excessive Privileges

**Risk:** Agents or their service accounts have more permissions than needed —
violating least-privilege principle.

**Current Controls:**
- `services/api/auth.py`: Closed-set VALID_ROLES (9 roles) — no wildcard or
  dynamic role creation.
- `require_role()` decorator enforces per-endpoint access control.
- Agent `owner_role` field (registry.py) — each agent has a declared owner role.
- Policy DSL `accountable_role` — every policy decision has a named accountable.

**Gap Analysis:**
- Database connection uses a single shared credential (not per-agent).
- MinIO access uses a single service account (not per-workflow).
- No periodic access review automation (stale roles persist).

**Mitigation Plan:**
| Mitigation | Status |
|---|---|
| Closed-set role inventory with boot-time validation | in-place |
| Per-endpoint RBAC enforcement | in-place |
| Per-agent owner_role declaration | in-place |
| Per-policy accountable_role | in-place |
| **[NEW] Per-agent database credential scoping (row-level security)** | planned |
| **[NEW] Periodic access review automation script** | planned |

---

## OWASP LLM Top 10 Delta

The following risks from OWASP LLM Top 10 (2025) are **not fully covered** by the
Agentic Top 10 above and require additional controls:

### LLM-D1: Training Data Extraction

**Risk:** Adversary extracts proprietary training data or memorized PII from the
model through carefully crafted prompts.

**Current Controls:**
- AgentOps uses Anthropic Claude API (no custom fine-tuning) — no proprietary
  training data in the model.
- Redactor (redactor.py) strips PII before sending to Claude — limits what the
  model could memorize from our prompts.

**Gap:**
- No monitoring for extraction-style prompt patterns (repeated probing queries).
- No output filtering for patterns that look like memorized training data.

**Mitigation:**
- **[NEW] Extraction pattern detector — flag prompts with repetitive probing structure**
- **[NEW] Output anomaly detector — flag responses with unusual data density**

### LLM-D2: Model Denial of Service

**Risk:** Adversary sends inputs designed to consume excessive model compute,
causing service degradation or cost explosion.

**Current Controls:**
- `llm_service.py`: Circuit breaker pattern (BreakerOpenError) — stops calls when
  provider is unhealthy.
- Per-feature model tier routing (light/standard/heavy) — limits compute per feature.
- `services/runtime/ai/audit.py`: Records input_tokens + output_tokens per
  invocation — enables cost monitoring.

**Gap:**
- No per-tenant/per-user token budget enforcement.
- No input size limit before LLM call (large payloads pass through).
- No cost alerting threshold.

**Mitigation:**
- **[NEW] Per-tenant token budget with hard cap (daily/monthly)**
- **[NEW] Input token count validation before LLM call (reject > threshold)**
- **[NEW] Cost alerting via OTel metrics + Grafana alert rules**

### LLM-D3: Insecure Plugin Design

**Risk:** LLM plugins/tools have overly permissive interfaces, lack input
validation, or expose sensitive operations without proper authorization.

**Current Controls:**
- No plugin marketplace — all agent types are platform-defined
  (agent_types/__init__.py).
- Each agent type has a JSON Schema `config_schema` — validated at registration.
- `action` type requires approval by default.

**Gap:**
- Agent type schemas validate config structure but not runtime input values.
- No formal security review process for new agent type additions.
- No capability restriction enforcement at runtime (declared vs actual).

**Mitigation:**
- **[NEW] Runtime input validation against input_schema per agent type**
- **[NEW] Security review gate for new agent type PRs (CI check)**
- **[NEW] Capability enforcement — runtime rejects undeclared capability invocations**

---

## Summary of NEW Mitigations Identified

| # | Mitigation | Risk(s) Addressed | Priority |
|---|---|---|---|
| 1 | Prompt injection sentinel (canary token in system prompt) | §7 Prompt Injection | P0 |
| 2 | Per-agent rate limiter (token bucket on tool calls) | §1 Tool Misuse, §5 Excessive Agency | P1 |
| 3 | Agent identity JWT with per-invocation signing | §2 Agent Identity Abuse | P1 |
| 4 | Content integrity hash on template configs | §3 Memory Poisoning | P1 |
| 5 | K8s NetworkPolicy restricting agent pod egress | §9 Inadequate Sandboxing | P1 |
| 6 | Per-tenant token budget with hard cap | LLM-D2 Model DoS | P1 |
| 7 | Runtime capability enforcement (declared vs actual) | §5 Excessive Agency, LLM-D3 | P1 |
| 8 | Confidence score + threshold gate on LLM outputs | §4 Cascading Hallucinations | P2 |
| 9 | SBOM generation in CI (CycloneDX) | §6 Supply Chain | P2 |
| 10 | Output JSON Schema validation before downstream use | §8 Insecure Output | P2 |
| 11 | Extraction pattern detector | LLM-D1 Training Data Extraction | P2 |
| 12 | Input token count validation before LLM call | LLM-D2 Model DoS | P2 |

---

## Cross-Reference to CSA MAESTRO

See `docs/security/maestro-threat-model.md` for layer-by-layer threat model.
Mitigations in this document map to MAESTRO layers as follows:
- §7 Prompt Injection → MAESTRO Layer 1 (Foundation Model)
- §3 Memory Poisoning → MAESTRO Layer 2 (Data Operations)
- §1, §5 Tool/Agency → MAESTRO Layer 3 (Agent Framework)
- §9 Sandboxing → MAESTRO Layer 4 (Deployment Infrastructure)
- §4 Hallucinations → MAESTRO Layer 5 (Evaluation & Observability)
- §2, §10 Identity/Privileges → MAESTRO Layer 6 (Security & Compliance)
- §6 Supply Chain → MAESTRO Layer 7 (Agent Ecosystem)
