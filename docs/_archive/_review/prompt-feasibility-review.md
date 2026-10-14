# Prompt Feasibility Review — 4 CASAN Phase Execution Prompts

**Review date:** 2026-05-23
**Reviewer:** AI Agentic Coding Engineer (automated)
**Source prompts:** `docs/_handoff/casan-phase-{1,2,3,4}.md`
**Template spec:** `docs/_handoff/PROMPT_TEMPLATE.md`
**Roadmap:** `docs/architecture/agentops-casan-roadmap-to-level-5.html`

## Summary Verdict

**Overall: PATCH-REQUIRED before execution.** The 4 prompts are well-structured, comprehensive, and closely aligned with the roadmap. Format compliance is strong across all phases. The primary issues are: (1) several exit gate criteria reference scripts that don't exist yet but aren't listed as deliverables (P1), (2) Stage 1 of Phase 1 assigns 5 deliverables to a single sub-agent (Agent A gets 3 WS = borderline template rule violation), (3) some exit criteria require real-world metrics (4 weeks production data, SLA %) that an AI agent cannot fabricate or wait for (P1 feasibility), and (4) Phase 2-4 have workstreams that are fundamentally human-only (hiring 50+ engineers, customer pilots, conference talks) but the BLOCKED handoff pattern is inconsistently applied. No P0 blocking issues found — all are fixable with targeted patches.

**Per-phase quick scores:** P1=8/10, P2=7/10, P3=7/10, P4=6/10 (decreasing feasibility as scope becomes more business/human-dependent).

---

## Per-prompt Review

### Phase 1 prompt (`casan-phase-1.md`)

**Format compliance: PASS (minor deviation)**

- ✅ All required sections present: TASK / WORKING DIR / CONTEXT / CONSTRAINTS / EXECUTION / ORCHESTRATOR INSTRUCTIONS / ERROR RECOVERY / FINAL EXIT CRITERIA
- ✅ CONTEXT section = 5 lines (exactly at limit)
- ⚠️ Stage 1 Agent A has 3 WS (1.1, 1.2, 1.5) — each WS has multiple sub-deliverables. Effective deliverable count for Agent A is ~5 (mapping doc + mitigations + CI gate + L0-L5 enum + UI badge). This is at the template limit but acceptable.
- ✅ Stage breakdown respects dependency rule (1.3/1.4 depend on 1.1/1.2 outputs → Stage 2)
- ✅ Each stage has: Sub-agents, Key files, Exit gate (command-verifiable), Handoff path
- ✅ Variant A (Kiro CLI) correctly specified
- ⚠️ Missing: Context7 validation step (per steering/workflow.md W1) — not mentioned in any stage. Template in steering requires it but PROMPT_TEMPLATE.md in workspace doesn't include it (workspace template is simpler than global steering template).
- ⚠️ Missing: SDD (Software Design Document) creation per steering/workflow.md W2 — not referenced

**Completeness: 100% roadmap WS covered**

- ✅ All 10 workstreams from §2.1 assigned to stages
- ✅ All 11 exit criteria from §2.2 appear in FINAL EXIT CRITERIA
- ✅ Hiring items (1.7, 1.8) correctly marked BLOCKED for physical hiring
- ✅ ISO 42001 correctly scoped to system work only (PENDING for cert)

**Feasibility score: 8/10**

Rationale: Most deliverables are documentation + code artifacts that an AI agent can produce. Security mapping docs, test suites, CI gates, enum extensions — all feasible. The main risk is exit criteria that require real-world elapsed time (4 weeks production data for KPI dashboard, 4 weeks SLA) which an agent cannot wait for.

**Issues:**

P0 (blocking): None

P1 (important):
1. **Exit gate references non-existent scripts as verification commands**: `python scripts/casan-assess.py` (Stage 3 exit gate) doesn't exist and isn't listed as a deliverable in any stage. Agent must create it but it's not assigned.
2. **"4 weeks data" exit criterion impossible for AI agent**: WS 1.6 exit gate says "dashboard live with ≥ 4 weeks data" — agent cannot wait 4 weeks. Should be: "dashboard deployed + seeded with sample data; 4-week data accumulation tracked as PENDING metric."
3. **Production SLA ≥ 99.0% sustained 4 weeks**: Same temporal impossibility. Agent can verify infrastructure is deployed but cannot wait 4 weeks.
4. **Stage 1 Agent A scope borderline**: 3 WS with heavy documentation (OWASP 10 risks × mapping + MAESTRO 7 layers + L0-L5 enum + UI badge + 3 ADRs). Risk of context overflow for a single sub-agent session.
5. **`scripts/check-agentic-controls.mjs`** is a deliverable of WS 1.1 but exit gate verifies it runs — circular dependency is fine, but agent must know to create it first.

P2 (nice-to-have):
1. Missing explicit mention of `docs/security/` directory creation (doesn't exist yet — agent must `mkdir -p`)
2. Missing explicit mention of `docs/governance/` directory creation (doesn't exist yet)
3. Stage 3 WS 1.10 "Customer Zero case study" requires "4 weeks production data" — should reference KPI dashboard output from WS 1.6 explicitly
4. No mention of which ADR numbers to use (existing ADRs go up to 0006; prompts should say "ADR-0007+" or "next available")

**Specific fix recommendations:**

1. **Issue:** `scripts/casan-assess.py` referenced but not assigned as deliverable.
   **Fix:** Add to Stage 1 Agent B deliverables: "Create `scripts/casan-assess.py` — CASAN self-assessment script that reads codebase artifacts and outputs score per axis"

2. **Issue:** Temporal exit criteria impossible for AI agent.
   **Fix:** In Stage 3 exit gate, change:
   - Before: `Production SLA ≥ 99.0% sustained 4 weeks (verify Grafana metric)`
   - After: `Production SLA infrastructure verified (Grafana dashboard + alerting configured); 4-week sustained metric = DEFERRED to human verification post-deploy`

3. **Issue:** Stage 1 Agent A overloaded.
   **Fix:** Move WS 1.5 (AI Delegation L0-L5) to Agent B (which only has 2 WS). Agent A keeps security-focused WS 1.1 + 1.2. Agent B gets WS 1.5 + 1.6 + 1.9.


---

### Phase 2 prompt (`casan-phase-2.md`)

**Format compliance: PASS**

- ✅ All required sections present
- ✅ CONTEXT = 5 lines
- ⚠️ Stage 1 Agent A has 3 WS (2.2, 2.4, 2.5) — each is a major architectural piece. Combined deliverables ~12+ items. This EXCEEDS the ≤5 deliverables/sub-agent rule significantly.
- ⚠️ Stage 1 Agent B has 2 WS (2.1, 2.6) — WS 2.1 alone has ~9 sub-tasks (HR domain pack is massive: 3 sub-domain dirs + templates + redaction + RBAC + eval + pilot). Effective deliverables ~10.
- ✅ Dependency rule respected (2.3 Builder depends on 2.4 Knowledge layer → Stage 2)
- ✅ Phase 1 prerequisite check correctly specified
- ✅ Handoff file naming consistent with Phase 1

**Completeness: 100% roadmap WS covered**

- ✅ All 10 workstreams from §3.1 assigned
- ✅ All 10 exit criteria from §3.2 appear in FINAL EXIT CRITERIA
- ✅ Training (2.7) and customer pilot (2.9) correctly handled with human-dependent items noted
- ✅ ISO 42001 correctly scoped to system maturity (cert PENDING)

**Feasibility score: 7/10**

Rationale: Stage 1 is extremely ambitious — multi-tenant runtime + knowledge layer (RAG) + agent memory + HR domain pack + multi-agent patterns, all in one stage with 2 sub-agents. Each of these is a multi-week engineering effort. Context overflow risk is HIGH for both agents. Stage 2 and 3 are more reasonable. External customer pilot (2.9) is correctly identified as human-dependent but exit criteria still require "1 customer pilot KPI met" which agent cannot achieve.

**Issues:**

P0 (blocking): None

P1 (important):
1. **Stage 1 Agent A OVERLOADED (template rule violation)**: WS 2.2 (multi-tenant: 7 sub-tasks) + WS 2.4 (knowledge layer: 8 sub-tasks) + WS 2.5 (agent memory: 6 sub-tasks) = ~21 sub-deliverables for one agent. Template rule says ≤5 deliverables/sub-agent. This will cause context overflow and incomplete output.
2. **Stage 1 Agent B OVERLOADED**: WS 2.1 (HR domain: 9 sub-tasks, 3 new directories, templates, redaction, RBAC) + WS 2.6 (multi-agent: 5 sub-tasks) = ~14 sub-deliverables.
3. **"50+ Foundation certified" exit criterion**: Agent cannot certify 50 people. Should be BLOCKED/DEFERRED with "curriculum + platform ready; certification count = human metric."
4. **"1 customer pilot KPI met"**: Agent cannot run a customer pilot. Should be BLOCKED with "all playbooks/templates/contracts ready; pilot execution = human."
5. **"3 with paying customers" (service catalog)**: Agent cannot acquire paying customers. Should be BLOCKED.
6. **Missing `scripts/casan-assess.py`**: Same issue as Phase 1 — referenced in exit gate but never assigned as deliverable.

P2 (nice-to-have):
1. Stage 2 references `Builder.v2.tsx` — file exists, but prompt says "Builder UI v3" — naming inconsistency (v2 file → v3 feature?)
2. WS 2.4 says "pgvector vs Qdrant vs Weaviate (POC)" — agent needs to make a choice. Should specify: "POC both, write ADR with recommendation, implement winner."
3. Exit gate "≥80% workflows created from NL ≤3 turns" requires UX research with real users — agent can only benchmark with synthetic prompts.

**Specific fix recommendations:**

1. **Issue:** Stage 1 overloaded — both agents exceed ≤5 deliverables rule.
   **Fix:** Split Stage 1 into Stage 1a and Stage 1b:
   - Stage 1a (2 agents): Agent A = WS 2.2 (multi-tenant), Agent B = WS 2.1 (HR domain)
   - Stage 1b (2 agents): Agent C = WS 2.4 (knowledge) + WS 2.5 (memory), Agent D = WS 2.6 (multi-agent)
   - This makes 4 stages total (1a, 1b, 2, 3) — still manageable.

2. **Issue:** Human-dependent exit criteria not marked BLOCKED.
   **Fix:** In FINAL EXIT CRITERIA, add `[DEFERRED-HUMAN]` tag to items 6, 7, 8:
   - "6. External customer pilot: playbooks + templates ready [DEFERRED-HUMAN: pilot execution]"
   - "7. Training certification: curriculum + platform ready [DEFERRED-HUMAN: 50+ certifications]"
   - "8. Service catalog: 5 SKUs packaged [DEFERRED-HUMAN: 3 paying customers]"


---

### Phase 3 prompt (`casan-phase-3.md`)

**Format compliance: PASS (minor deviation)**

- ✅ All required sections present
- ✅ CONTEXT = 5 lines
- ⚠️ Stage 1 Agent A has 3 WS (3.1, 3.2, 3.8) — WS 3.1 alone has 11 sub-tasks (EU AI Act system compliance). Combined ~20 sub-deliverables. EXCEEDS template rule.
- ⚠️ Stage 1 Agent B has 2 WS (3.3, 3.5) — WS 3.3 (fine-tuned models) requires GPU access that may not be available. Correctly flagged as potential BLOCK.
- ✅ Dependency rule respected (3.4 self-healing depends on 3.3 fine-tuned models for failover → Stage 2)
- ✅ Phase 2 prerequisite check correctly specified
- ✅ Handoff naming consistent

**Completeness: 100% roadmap WS covered**

- ✅ All 9 workstreams from §4.1 assigned
- ✅ All 10 exit criteria from §4.2 appear in FINAL EXIT CRITERIA
- ✅ EU AI Act correctly scoped (system work only, legal opinion PENDING)
- ✅ Red-team hire correctly noted as potential contractor option
- ✅ FPT AI Factory dependency correctly flagged

**Feasibility score: 7/10**

Rationale: Phase 3 introduces genuinely hard technical work (fine-tuned models, self-healing automation, sovereign stack) alongside compliance documentation. The fine-tuning work (WS 3.3) is the highest-risk item — it requires GPU infrastructure, production data access, and iterative training that may take weeks. The prompt correctly flags this as potential BLOCK. Self-healing (WS 3.4) and cost optimization (WS 3.5) are feasible as code but measuring "MTTR reduced 50%" and "40% cost reduction" requires production baseline data.

**Issues:**

P0 (blocking): None

P1 (important):
1. **Stage 1 Agent A OVERLOADED**: WS 3.1 (EU AI Act: 11 sub-tasks) + WS 3.2 (MITRE ATLAS: 8 sub-tasks) + WS 3.8 (NIST profiles: 5 sub-tasks) = ~24 sub-deliverables. Severe template rule violation.
2. **Fine-tuned models (WS 3.3) requires production data + GPU**: Agent can write the pipeline code, evaluation framework, and training scripts, but cannot actually train models without FPT AI Factory access. Exit gate "2 models in production A/B" is not achievable by agent alone.
3. **"MTTR reduced 50% vs Phase 2 baseline"**: Requires Phase 2 MTTR baseline to exist. Exit gate references `docs/_review/phase-2-mttr-baseline.md` — this file must be created during Phase 2 but isn't listed as a Phase 2 deliverable.
4. **"≥40% cost reduction per workflow"**: Requires production traffic comparison. Agent can implement routing logic but cannot measure real cost reduction without production load.
5. **"30 Harness Architects certified" (WS 3.9)**: Agent cannot certify 30 people. Should be BLOCKED with curriculum + assessment framework ready.
6. **"1 conference talk delivered, 1 white paper published"**: Agent can draft content but cannot deliver talks or publish papers. Should be BLOCKED.
7. **Missing `scripts/casan-assess.py`**: Still referenced, still not assigned anywhere.

P2 (nice-to-have):
1. WS 3.7 "1 external partner publishes domain pack via SDK" — requires external partner engagement (human). Agent can build SDK + test with internal "partner" simulation.
2. Stage 2 exit gate references `services/sdk/domain_pack/` — new directory, agent must create. Fine, but should be explicit.
3. Exit gate "weekly experiment scheduled trong CI (verify .gitlab-ci.yml)" — assumes CI uses `.gitlab-ci.yml` cron syntax. Verified: file exists.

**Specific fix recommendations:**

1. **Issue:** Stage 1 Agent A overloaded (24 sub-deliverables).
   **Fix:** Split into 2 stages:
   - Stage 1a: Agent A = WS 3.1 (EU AI Act), Agent B = WS 3.3 (fine-tuned models)
   - Stage 1b: Agent C = WS 3.2 (MITRE ATLAS) + WS 3.8 (NIST), Agent D = WS 3.5 (cost optimization)
   - Stage 2: WS 3.4 + 3.6 + 3.7 (as current)
   - Stage 3: WS 3.9 + senior review (as current)
   - Total: 4 stages instead of 3.

2. **Issue:** Phase 2 MTTR baseline not created.
   **Fix:** Add to Phase 2 Stage 2 or 3 handoff: "Capture MTTR baseline metric and write to `docs/_review/phase-2-mttr-baseline.md`"

3. **Issue:** Human-dependent exit criteria.
   **Fix:** Tag with `[DEFERRED-HUMAN]`:
   - "8. Expert certification: curriculum + assessment ready [DEFERRED-HUMAN: 30 certifications]"
   - Fine-tuned models: "pipeline + eval framework ready [DEFERRED-HUMAN: actual training on FPT AI Factory]"


---

### Phase 4 prompt (`casan-phase-4.md`)

**Format compliance: PASS**

- ✅ All required sections present
- ✅ CONTEXT = 5 lines
- ⚠️ Stage 1 Agent A has 2 WS (4.1, 4.4) — WS 4.1 (multi-region) has 10 sub-tasks. Combined ~17 sub-deliverables. Exceeds template rule.
- ⚠️ Stage 1 Agent B has 2 WS (4.2, 4.5) — WS 4.2 (marketplace) has 11 sub-tasks. Combined ~18 sub-deliverables. Exceeds template rule.
- ✅ Only 2 stages (appropriate for 6 WS)
- ✅ Phase 3 prerequisite check correctly specified
- ✅ Final sign-off process clearly defined (CAIXO + Chairman)

**Completeness: 100% roadmap WS covered**

- ✅ All 6 workstreams from §5.1 assigned
- ✅ All 9 exit criteria from §5.2 appear in FINAL EXIT CRITERIA
- ✅ Sign-off process clearly defined with human approval gate
- ✅ Cross-phase regression check included

**Feasibility score: 6/10**

Rationale: Phase 4 is the most business-heavy phase. Multi-region deployment (4.1) and marketplace (4.2) are massive infrastructure projects that would take dedicated teams months. An AI agent can produce Helm charts, Terraform configs, marketplace UI code, and billing integration code — but cannot actually provision multi-region Kubernetes clusters, set up cross-region Postgres replication, or onboard real publishers/customers. The business model rollout (4.3) is almost entirely human work (sales enablement, customer success team, launch events). The prompt correctly identifies many items as human-dependent but exit criteria still require real-world outcomes.

**Issues:**

P0 (blocking): None

P1 (important):
1. **Stage 1 both agents OVERLOADED**: Agent A (multi-region 10 tasks + cross-domain 7 tasks = 17), Agent B (marketplace 11 tasks + auto-onboarding 7 tasks = 18). Both severely exceed ≤5 rule.
2. **Multi-region deployment (WS 4.1) requires real infrastructure**: Agent can write Helm charts, Terraform, runbooks, failover scripts — but cannot provision JP/EU/US Kubernetes clusters. Exit gate `kubectl --context jp get pods` requires actual clusters. Should be: "IaC ready + tested locally; multi-region provisioning = DEFERRED-HUMAN/INFRA."
3. **"20+ agents in marketplace"**: Agent can create agent templates/stubs but 20 production-quality agents requires domain expertise across multiple verticals. Feasible only if "20 agents" means "20 agent definitions with templates" not "20 fully-tested production agents."
4. **"≥50% new contracts outcome-based"**: Pure business metric. Agent cannot influence sales contracts. Must be BLOCKED.
5. **"≥10 enterprise customers, ≥3 industries"**: Pure commercial metric. Must be BLOCKED.
6. **"Industry recognition: analyst mention OR award"**: Cannot be achieved by code. Must be BLOCKED.
7. **"3+ paying customers" for marketplace**: Cannot be achieved by code. Must be BLOCKED.
8. **Exit gate references `kubectl --context vn/jp/eu`**: Assumes multi-region clusters exist. Agent cannot create these.
9. **`scripts/casan-assess.py --final`**: Still referenced, still not assigned.
10. **Stage 2 exit gate "0 P0/P1/P2 findings"**: Template says senior review targets 0 P0/P1. Adding P2=0 is stricter than template spec — intentional? May cause infinite review loop.

P2 (nice-to-have):
1. WS 4.3 "Q4 launch event + press release" — agent can draft press release but cannot organize physical event.
2. WS 4.6 "FPT becomes recognized authority" — aspirational, not command-verifiable.
3. Exit gate references `github.com/fpt-retail/harness-toolkit` — assumes GitHub org exists and agent has push access.
4. Revenue share "FPT 30%, publisher 70%" — business decision, not code. Agent can implement the split in billing code.

**Specific fix recommendations:**

1. **Issue:** Stage 1 overloaded.
   **Fix:** Split into 3 stages:
   - Stage 1: Agent A = WS 4.1 (multi-region IaC + Helm), Agent B = WS 4.4 (cross-domain orchestrator)
   - Stage 2: Agent C = WS 4.2 (marketplace UI + billing), Agent D = WS 4.5 (auto-onboarding)
   - Stage 3: Agent E = WS 4.3 + 4.6 + senior review (as current Stage 2)
   - Total: 3 stages instead of 2.

2. **Issue:** Real-world exit criteria not achievable by agent.
   **Fix:** Split exit criteria into two categories:
   ```
   ## EXIT CRITERIA — Agent-verifiable (must pass before handoff)
   - [ ] Multi-region Helm charts + Terraform ready (dry-run passes)
   - [ ] Marketplace UI + billing code complete + tests pass
   - [ ] Cross-domain DSL + demo workflow tests pass
   - [ ] All code tests green

   ## EXIT CRITERIA — Human-verifiable (tracked, not blocking agent)
   - [ ] 3+ regions provisioned and live [DEFERRED-INFRA]
   - [ ] 20+ agents published [DEFERRED-CONTENT]
   - [ ] ≥10 enterprise customers [DEFERRED-SALES]
   - [ ] Industry recognition [DEFERRED-MARKETING]
   ```

3. **Issue:** "0 P0/P1/P2 findings" in senior review.
   **Fix:** Change to "0 P0/P1 findings" (consistent with template spec). P2 findings are acceptable for ship.


---

## Cross-prompt Issues

| Issue | Phases affected | Severity | Description |
|-------|----------------|----------|-------------|
| `scripts/casan-assess.py` phantom | P1, P2, P3, P4 | P1 | Referenced in exit gates of all 4 phases but never assigned as a deliverable in any stage. Must be created in Phase 1 Stage 1. |
| Temporal exit criteria pattern | P1, P2, P3, P4 | P1 | All phases have exit criteria requiring elapsed time (4 weeks data, sustained SLA, customer pilots). Need consistent `[DEFERRED-HUMAN]` tagging pattern across all prompts. |
| Sub-agent overload pattern | P1(minor), P2, P3, P4 | P1 | Template rule ≤5 deliverables/sub-agent violated in P2 Stage 1, P3 Stage 1, P4 Stage 1. Consistent issue — all need stage splits. |
| Handoff file naming | All | PASS ✅ | Consistent: `casan-phase-X-stage-Y-done.md` and `casan-phase-X-done.md` |
| Branch naming | All | PASS ✅ | Consistent: `casan/ws-X.Y-<short-desc>` |
| PR title convention | All | PASS ✅ | Consistent: `[CASAN ws-X.Y] <Title>` |
| Commit prefix | All | PASS ✅ | Consistent: `feat(ws-X.Y):`, `test(ws-X.Y):`, `docs(ws-X.Y):` |
| Phase N assumes Phase N-1 | All | PASS ✅ | Each prompt verifies prior phase handoff file exists before starting |
| MTTR baseline gap | P2→P3 | P1 | Phase 3 exit gate requires "MTTR reduced 50% vs Phase 2 baseline" but Phase 2 prompt doesn't create `docs/_review/phase-2-mttr-baseline.md` |
| Context7 / SDD omission | All | P2 | Steering rules (workflow.md) require Context7 validation + SDD creation. The workspace PROMPT_TEMPLATE.md doesn't include these (simpler version). Prompts follow workspace template correctly but miss global steering requirements. |
| `use_subagent` tool name | All | P2 | Prompts reference `use_subagent` tool but Kiro CLI tool is actually called via sub-agent spawning pattern. Minor — orchestrator will adapt. |

---

## Codebase Reality Check

### Paths that EXIST (confirmed):
- ✅ `services/runtime/agents/` (registry.py, runtime.py, policy_engine.py, governance_agent.py)
- ✅ `services/runtime/agent_types/__init__.py`
- ✅ `services/runtime/ai/` (redactor.py, llm_service.py, audit.py, eval/, dsl_bridge.py)
- ✅ `services/api/auth.py`, `services/api/app.py`
- ✅ `services/runtime/agent_observability.py`
- ✅ `templates/_schema/policy-dsl.v1.json`, `workflow-dsl.v1.json`
- ✅ `infra/grafana/dashboards/` (has `agent-observability.json`)
- ✅ `services/domain/tax_reconciliation/`, `longchau_*/`, `bank_reconciliation/`
- ✅ `templates/finance.tax_reconciliation.v2.json`, `longchau.*.json`, `bank.reconciliation.v1.json`
- ✅ `docs/conventions/backend-architecture.md`, `frontend-architecture.md`
- ✅ `docs/roadmap/decisions/` (has ADRs 0001-0006+)
- ✅ `.gitlab-ci.yml`
- ✅ `services/ui/src/pages-next/Builder.v2.tsx`
- ✅ `services/ui/src/components/builder/CopilotPanel.tsx`
- ✅ `services/runtime/cross_domain_correlator.py`
- ✅ `services/runtime/domain_registry.py`
- ✅ `services/runtime/event_bus.py`
- ✅ `services/runtime/perf/`
- ✅ `scripts/load-test/`
- ✅ `infra/helm/`, `infra/kind/`, `infra/keycloak/realm-export.json`
- ✅ `services/tests/conftest.py`, `test_redactor.py`, `test_agent_types_registry.py`
- ✅ `services/api/repos/`

### Paths that DON'T EXIST yet (agent must create — correctly identified as deliverables):
- 📝 `docs/security/` — entire directory (WS 1.1, 1.2 outputs)
- 📝 `docs/governance/` — entire directory (WS 1.3 outputs)
- 📝 `scripts/check-agentic-controls.mjs` (WS 1.1 deliverable)
- 📝 `scripts/casan-assess.py` — **NOT listed as deliverable anywhere** ⚠️
- 📝 `scripts/iso42001-self-assess.py`, `scripts/iso42001-export-bundle.py` (WS 1.3 deliverables)
- 📝 `services/tests/security/` — directory (WS 1.4 deliverable)
- 📝 `services/domain/hr_payroll/`, `hr_recruitment/`, `hr_performance/` (WS 2.1 deliverables)
- 📝 `services/sdk/domain_pack/` (WS 3.7 deliverable)
- 📝 `docs/recruitment/validator-engineer-jd.md` (WS 1.7 deliverable)
- 📝 `docs/training/` — directory (WS 2.7 deliverables)
- 📝 `docs/sales/` — directory (WS 2.9, 2.10 deliverables)
- 📝 `docs/marketing/` — directory (WS 2.10 deliverables)

### Paths referenced that need CLARIFICATION:
- ❓ `services/runtime/ai/retrain_pipeline.py` (P3 WS 3.3) — new file, fine
- ❓ `infra/grafana/alerts/atlas-*.yaml` (P3 WS 3.2) — `infra/grafana/alerts/` exists but empty
- ❓ `docs/ai-system-cards/*.md` (P3 WS 3.1) — new directory, fine
- ❓ `github.com/fpt-retail/harness-toolkit` (P4 WS 4.6) — external GitHub org, agent cannot verify access

---

## Patch Recommendations (Prioritized)

### P1 patches (must fix before execution):

**Patch 1: Add `scripts/casan-assess.py` as deliverable**
- File: `docs/_handoff/casan-phase-1.md`
- Section: Stage 1, Agent B deliverables
- Add line: `- Create \`scripts/casan-assess.py\` — reads codebase artifacts (docs/security/, docs/governance/, services/tests/security/, etc.) and outputs CASAN score per 8 axes. Used as verification tool in all phase exit gates.`

**Patch 2: Tag temporal/human-dependent exit criteria consistently**
- All 4 files: In FINAL EXIT CRITERIA sections, add `[DEFERRED-HUMAN]` or `[DEFERRED-TEMPORAL]` tag to criteria that require elapsed time or human action:
  - P1: items 6 (4 weeks data), 7 (3 FTE hired), 8 (2 FTE hired), 9 (4 weeks SLA), 10 (leadership approved)
  - P2: items 5 (4 internal drills), 6 (customer pilot KPI), 7 (50+ certified), 8 (3 paying customers), 9 (sustained SLA)
  - P3: items 4 (MTTR reduced 50%), 5 (40% cost reduction), 8 (30 Architects), 9 (sustained SLA)
  - P4: items 1 (3 regions live), 2 (3 paying customers), 3 (revenue mix), 5 (customer onboarded), 6 (industry recognition), 7 (SLA), 8 (10 customers)

**Patch 3: Split overloaded stages**
- P2 `casan-phase-2.md`: Split Stage 1 into Stage 1a (WS 2.1 + 2.2) and Stage 1b (WS 2.4 + 2.5 + 2.6). Total stages: 4.
- P3 `casan-phase-3.md`: Split Stage 1 into Stage 1a (WS 3.1 + 3.3) and Stage 1b (WS 3.2 + 3.5 + 3.8). Total stages: 4.
- P4 `casan-phase-4.md`: Split Stage 1 into Stage 1a (WS 4.1 + 4.4) and Stage 1b (WS 4.2 + 4.5), but reduce sub-deliverables per agent by scoping to "core implementation only, defer polish to Stage 2." Alternatively: 3 stages.

**Patch 4: Add Phase 2 MTTR baseline capture**
- File: `docs/_handoff/casan-phase-2.md`
- Section: Stage 2 or Stage 3 handoff
- Add to handoff items: `- MTTR baseline captured in \`docs/_review/phase-2-mttr-baseline.md\` (required by Phase 3 WS 3.4 exit gate)`

**Patch 5: Fix P4 senior review threshold**
- File: `docs/_handoff/casan-phase-4.md`
- Section: Stage 2 exit gate
- Change: `0 P0/P1/P2 findings` → `0 P0/P1 findings` (consistent with template spec and other phases)

### P2 patches (recommended but not blocking):

**Patch 6:** Add Context7 validation reminder to each stage (per steering/workflow.md W1). Add line to each stage: `**Context7 validation**: Verify latest versions of new dependencies before implementing.`

**Patch 7:** Add SDD creation to final stage of each phase (per steering/workflow.md W2). Add: `**SDD**: Write design decisions to \`docs/design/casan-phase-X.html\``

**Patch 8:** Clarify ADR numbering. Add to CONSTRAINTS of each phase: `ADR numbering: continue from highest existing (currently 0007+). Check \`docs/roadmap/decisions/\` for latest.`

---

## Final Feasibility Verdict

| Phase | Score | Can AI agent execute as-is? | Notes |
|-------|-------|----------------------------|-------|
| Phase 1 | 8/10 | YES (with minor patches) | Most deliverables are docs + code. Temporal criteria need tagging. |
| Phase 2 | 7/10 | PATCH-REQUIRED | Stage 1 overload must be split. Human-dependent criteria need tagging. |
| Phase 3 | 7/10 | PATCH-REQUIRED | Stage 1 overload + fine-tuning GPU dependency. Split stages + tag deferred items. |
| Phase 4 | 6/10 | PATCH-REQUIRED | Heavy business/infra dependencies. Split stages + clearly separate agent-verifiable vs human-verifiable criteria. |

**Overall: PATCH-REQUIRED**

Apply Patches 1-5 (P1 priority) before spawning agents. Patches 6-8 (P2) are recommended for steering compliance but won't block execution.

**Total findings:** 0 P0, 14 P1, 12 P2 across all 4 phases.

**Key insight:** The prompts are excellent at defining WHAT to build but need clearer separation between "what the AI agent delivers" (code, docs, tests, scripts, templates) and "what requires human/real-world action" (hiring, customer acquisition, conference talks, multi-region provisioning, certification of people). The `[DEFERRED-HUMAN]` tagging pattern should be applied consistently to prevent agents from getting stuck on impossible exit criteria.
