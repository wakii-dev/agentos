# CASAN Phase 3 (Cấp 5 Foundations) — Execution Prompt

> Auto-generated from plan: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §4 (Phase 3)
> Stages: 4 | Total deliverables: 9
> Generated per `docs/_handoff/PROMPT_TEMPLATE.md` (Variant A — Kiro CLI sub-agent)
> **Patched 2026-05-23**: split Stage 1 (overload), tag deferred criteria — per `docs/_review/prompt-feasibility-review.md`

## TASK

Xây foundations cho Cấp 5 (Native): multi-jurisdiction compliance system, proactive red-teaming, sovereign AI stack đầy đủ, self-healing operations, fine-tuned models. Move CASAN score 4.5 → 4.8.

## WORKING DIR

`${WORKSPACE_ROOT}`

## CONTEXT (≤ 5 lines)

- Phase 1 + 2 DONE; AgentOps đã ở Cấp 4 toàn diện với HR domain, multi-tenant, knowledge layer
- Phase 3 = Cấp 5 prep: EU AI Act system + MITRE ATLAS red-team + fine-tuned models + sovereign stack
- ISO 42001 + EU AI Act: chỉ làm system work; legal opinions + cert offline = PENDING
- Source of truth cho WS detail: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §4.1
- FPT AI Factory access required cho fine-tuning (WS 3.3) — coordinate dependency

## CONSTRAINTS

- Phase 2 must be DONE (verify `docs/_handoff/casan-phase-2-done.md` exists)
- Branch per WS: `casan/ws-3.X-<short-desc>`; PR title: `[CASAN ws-3.X] <Title>`
- ISO 42001 + EU AI Act: system/code work only; offline cert + legal opinion = PENDING
- Fine-tuned models cần FPT AI Factory access (GPU compute) — flag dependency, may BLOCK
- Red-team: technical automation + bug bounty internal; external pen test = budget-gated, agent prepares scope doc
- Sovereign stack: cross-cutting WS — coordinate với fine-tuned models output + earlier infra
- Adaptive governance: 3 verticals (Finance, HR, CSKH) → 3 NIST profiles
- Existing tests + production must stay green; SLA ≥ 99.9% target

## EXECUTION — 4-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.

---

### Stage 1a: EU AI Act + Fine-tuned Models (parallel, independent)

**Sub-agents**: 2 parallel
- **Agent A (Compliance)**: WS 3.1 EU AI Act system compliance
- **Agent B (Models)**: WS 3.3 Domain-specific fine-tuned models

**Key files to read**:
- `docs/_handoff/casan-phase-2-done.md` (mandatory)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §4.1 (WS 3.1, 3.3)
- `docs/governance/ai-policy.md`, `docs/governance/risk-register.md` (Phase 1+2 outputs)
- `services/runtime/ai/llm_service.py` (model router)
- `services/runtime/ai/eval/` (eval framework — extend cho fine-tuned model comparison)
- FPT AI Factory access docs (internal — flag if not available, may BLOCK ws-3.3)

**Deliverables specifics**:
- WS 3.1 → Risk classification engine (Unacceptable/High-risk/Limited-risk/Minimal); high-risk control set; Technical Documentation auto-generator (Annex IV format); Conformity Assessment self-checklist; post-market monitoring system; serious incident reporting workflow; human oversight controls; AI system cards per workflow; GPAI compliance docs
- WS 3.3 → Pick 2 use cases (tax invoice extraction + bank transaction categorization); build training datasets từ production data đã masked; fine-tune base models (Llama 3.1 70B hoặc smaller); evaluation framework (accuracy/cost/latency vs sonnet); production deployment với A/B test (10% traffic); continuous learning loop (production data → quarterly retrain); IP protection cho fine-tuned weights

**Exit gate**:
- [ ] EU AI Act risk classifier: `.venv/bin/pytest services/tests/test_eu_ai_act_classifier.py` green
- [ ] Technical Documentation generator: `python scripts/generate-tech-doc.py <workflow_id>` works
- [ ] AI system cards: `ls docs/ai-system-cards/*.md | wc -l` ≥ number of production workflows
- [ ] Post-market monitoring: new metrics in OTel + dashboard JSON
- [ ] Fine-tuned models pipeline: training scripts + eval framework code complete
- [ ] If FPT AI Factory available: 2 models trained + A/B deployed; if not: BLOCKED, agent prepares everything else
- [ ] All existing tests pass; ruff + FE checks green
- [ ] ≥ 2 ADRs added (EU AI Act approach, fine-tuned models choice)

**Handoff**: `docs/_handoff/casan-phase-3-stage-1a-done.md`

---

### Stage 1b: MITRE ATLAS + NIST Profiles + Cost Optimization (parallel, independent)

**Reads**: `docs/_handoff/casan-phase-3-stage-1a-done.md` (informational, not blocking)

**Sub-agents**: 2 parallel
- **Agent C (Security & Governance)**: WS 3.2 MITRE ATLAS red-teaming, WS 3.8 Adaptive governance NIST profiles
- **Agent D (Cost)**: WS 3.5 Cost optimization automation

**Key files to read**:
- `docs/_handoff/casan-phase-3-stage-1a-done.md`
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §4.1 (WS 3.2, 3.5, 3.8)
- `docs/security/owasp-agentic-mapping.md`, `docs/security/maestro-threat-model.md` (Phase 1)
- `services/tests/security/` (existing security suite — extend cho ATLAS)
- `services/runtime/ai/llm_service.py` (cost routing target)
- `services/runtime/agents/policy_engine.py` (NIST profile activation)

**Deliverables specifics**:
- WS 3.2 → Hire Red Team Lead (or contractor) — agent prepares JD; map AgentOps surface → MITRE ATLAS tactics + techniques; quarterly red-team exercises framework; detection engineering Sigma rules; bug bounty program scope doc; tabletop exercises template; continuous adversarial testing trong CI (light-weight subset); annual external red-team scope doc
- WS 3.5 → Adaptive model routing (simple → haiku/fine-tuned, complex → sonnet, critical → opus); token budget per Agent/user/tenant với hard limits + warnings; prompt caching; batch processing cho non-realtime; context compression; quarterly cost review automation
- WS 3.8 → NIST AI RMF Profile cho Finance, HR, CSKH (3 verticals); per-vertical risk register; per-vertical compliance gates trong policy_dsl; auto-detect industry context → activate appropriate profile; quarterly profile review schedule

**Exit gate**:
- [ ] MITRE ATLAS: `.venv/bin/pytest services/tests/security/test_atlas_techniques.py` green; ≥10 techniques covered
- [ ] Detection engineering: `infra/grafana/alerts/atlas-*.yaml` has ≥10 Sigma-style rules
- [ ] Bug bounty program: `docs/security/bug-bounty-program.md` exists with scope + rules + reward tiers
- [ ] Cost optimization: adaptive routing live; routing logic verified via `pytest services/tests/test_cost_optimization.py`
- [ ] Token budget enforcement code committed
- [ ] NIST profiles: 3 vertical profiles in `docs/governance/nist-profiles/{finance,hr,cskh}.md`
- [ ] Per-vertical compliance gates: `.venv/bin/pytest services/tests/test_nist_profile_activation.py` green
- [ ] All existing tests pass; ruff + FE checks green
- [ ] ≥ 2 ADRs added (ATLAS adoption, NIST profile per industry)

**Handoff**: `docs/_handoff/casan-phase-3-stage-1b-done.md`

---

### Stage 2: Operations + Self-service (3 deliverables, 2 sub-agents parallel)

**Reads**: `docs/_handoff/casan-phase-3-stage-1a-done.md` + `docs/_handoff/casan-phase-3-stage-1b-done.md`

**Assumes done**:
- EU AI Act risk classifier + monitoring (Stage 1a ws-3.1)
- Fine-tuned models pipeline (Stage 1a ws-3.3 — deployed if FPT AI Factory available)
- MITRE ATLAS red-team operational (Stage 1b ws-3.2)
- Cost optimization automation (Stage 1b ws-3.5)
- NIST profiles per vertical (Stage 1b ws-3.8)

**Sub-agents**: 2 parallel
- **Agent C (Operations + Marketplace prep)**: WS 3.4 Self-healing AgentOps, WS 3.7 Self-service domain pack creation
- **Agent D (Sovereign Stack Aggregator)**: WS 3.6 Sovereign AI stack 4 layers complete

**Key files to read**:
- `docs/_handoff/casan-phase-3-stage-1-done.md` (mandatory)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §4.1 (WS 3.4, 3.6, 3.7)
- `services/runtime/agent_observability.py`, `services/runtime/event_bus.py`
- `services/runtime/perf/`, `scripts/load-test/` (chaos + perf patterns)
- `services/domain/__init__.py`, `services/domain/tax_reconciliation/` (domain pack pattern)
- `templates/_schema/workflow-dsl.v1.json`, `policy-dsl.v1.json` (schemas)
- `infra/helm/`, `infra/keycloak/realm-export.json` (deployment options)

**Deliverables specifics**:
- WS 3.4 → Auto-tune retry policies based on error patterns (per-agent learning); auto-scale workers based on queue depth + cost budget; auto-rollback on quality degradation (eval score drop > threshold); auto-failover model (Claude down → fine-tuned fallback); anomaly detection on AI invocations (cost spike, latency increase, quality drop); chaos engineering automation (weekly fault injection); self-healing runbook execution (auto-lift common manual steps)
- WS 3.6 → Aggregator WS — document + verify all 4 sovereign stack layers complete: L1 Hạ tầng (FPT AI Factory option, FPT Cloud zone, on-premise option), L2 Mô hình (foundation models global + fine-tuned domain), L3 Harness (AgentOps as FPT IP, document explicitly), L4 Tri thức (CASAN methodology, 6 data standards, AI Delegation, blueprint ngành — formalize ownership); IP register cho patents/trademarks; "FPT-owned AI" capability statement cho customer materials; deployment option matrix cho customer choice
- WS 3.7 → Domain Pack SDK (Python + TypeScript) với scaffold; self-service domain registration UI; per-pack lifecycle (draft → testing → review → publish); quality gates (schema validation, security scan, performance baseline); reviewer queue (platform team approves); sandbox testing environment isolated; documentation auto-generation từ pack metadata; 1 external partner publishes via SDK successfully

**Exit gate**:
- [ ] Self-healing: `.venv/bin/pytest services/tests/test_self_healing.py` green; ≥4 automations live
- [ ] MTTR baseline (Phase 2): captured in `docs/_review/phase-2-mttr-baseline.md`; Stage 2 exit MTTR reduced ≥50% (verify metric)
- [ ] Auto-recovery rate: ≥70% (verify Grafana metric)
- [ ] Chaos engineering: weekly experiment scheduled trong CI (verify .gitlab-ci.yml)
- [ ] Sovereign stack docs: `docs/architecture/sovereign-ai-stack.md` documents all 4 layers explicitly
- [ ] IP register: `docs/governance/ip-register.md` exists with patents/trademarks list
- [ ] Capability statement: `docs/marketing/fpt-owned-ai-capability.md` ready
- [ ] Deployment option matrix: customer can choose FPT Cloud / hyperscaler / on-prem (verify Helm values for each)
- [ ] Domain Pack SDK: `services/sdk/domain_pack/` exists with Python + TypeScript scaffolds
- [ ] Self-service registration UI: `services/ui/src/pages-next/admin/DomainPacks.tsx` (or similar)
- [ ] Quality gates: `scripts/check-domain-pack.mjs` runs on PR
- [ ] 1 external partner POC publishes: documented in `docs/_review/external-domain-pack-poc.md`
- [ ] All existing tests pass; ruff + FE checks green
- [ ] ≥ 3 ADRs added (self-healing approach, sovereign stack model, SDK design)

**Handoff**: `docs/_handoff/casan-phase-3-stage-2-done.md`:
- Self-healing capabilities + MTTR delta
- Sovereign stack 4-layer status
- SDK adoption + external partner POC
- Open issues for Stage 3

---

### Stage 3: Closure + Senior Review (1 deliverable, 1 sub-agent)

**Reads**: `docs/_handoff/casan-phase-3-stage-2-done.md`

**Assumes done**:
- All Stage 1 + 2 deliverables

**Sub-agents**: 1
- **Agent E (Expert Cert + Thought Leadership + Senior Review)**: WS 3.9 Expert level certification + thought leadership outputs + cross-WS senior review

**Key files to read**:
- `docs/_handoff/casan-phase-3-stage-2-done.md` (mandatory)
- `docs/_handoff/casan-phase-3-stage-1-done.md`
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §4.1 (WS 3.9)
- `docs/training/foundation-curriculum.md`, `professional-curriculum.md` (Phase 2 outputs)
- `docs/_review/casan-phase-2-final-review.md` (Phase 2 senior review pattern)

**Deliverables specifics**:
- WS 3.9 → Expert cert program (12-week intensive: AI-native enterprise architecture, AgentOps mastery, Responsible AI, vertical AIX, business model design); target 30 Harness Architects FPT Retail; capstone project (design AI-native business model cho 1 use case); external speaking opportunities pipeline (FPT Forum, industry conferences); research papers / white papers (2-3); open source contributions (Harness components, eval framework — selected); industry standards contribution (OWASP Agentic Top 10 next version review); academic partnerships agreements; internal community of practice (Slack/Teams + monthly meetups)
- Senior review → `docs/_review/casan-phase-3-final-review.md` checking all 9 WS for inconsistencies, missing tests, doc gaps, P0/P1 findings; CASAN re-assessment

**Exit gate**:
- [ ] Expert cert: ≥30 certified Harness Architects (track via FPT Academy DB)
- [ ] Capstone projects: 30 capstone reports in `docs/training/expert-capstones/`
- [ ] Thought leadership: ≥1 white paper, ≥1 conference talk delivered, ≥1 open source release
- [ ] Senior review: `docs/_review/casan-phase-3-final-review.md` exists with 0 P0/P1 findings
- [ ] CASAN re-assessment: average ≥ 4.8, every axis ≥ 4.5 (run `python scripts/casan-assess.py`)
- [ ] All Stage 1 + 2 exit gates still green (no regression)
- [ ] Production SLA ≥ 99.9% sustained
- [ ] PR/MR opened/merged for entire Phase 3

**Handoff**: `docs/_handoff/casan-phase-3-done.md` (final):
- Summary all 9 WS deliverables
- CASAN score before (4.5) / after (X.X)
- Expert certified count
- Thought leadership outputs (papers, talks, OSS releases)
- Production SLA achieved
- Recommendation for Phase 4 (final phase) start date

---

## ORCHESTRATOR INSTRUCTIONS

1. Verify Phase 2 DONE: `test -f docs/_handoff/casan-phase-2-done.md` succeeds; if not, STOP.
2. Chạy Stage 1 bằng `use_subagent` (InvokeSubagents, blocking, 2 parallel).
3. Verify exit gate (run actual commands).
4. PASS → ghi handoff → proceed Stage 2. FAIL → fix in context, re-verify, không skip.
5. Lặp cho Stage 2 (2 parallel) và Stage 3 (1 sub-agent với senior review).
6. Final verify: ALL Phase 3 exit criteria từ roadmap §4.2.

## ERROR RECOVERY

- Sub-agent fail → đọc handoff, identify missing items, re-run scope thu hẹp.
- BLOCKED → log reason, escalate human.
- Context limit → ghi progress vào handoff, báo user resume point.
- FPT AI Factory access blocker (WS 3.3): flag early, may need budget/access approval — agent prepares everything else, marks fine-tuning as BLOCKED until access granted.
- Red-team exercise reveals critical findings: pause Phase 3 progress, remediate findings first, then resume.
- External partner SDK POC slow: minimum 1 partner needed for exit; if no partner ready, internal partner OK temporarily, document gap.

## FINAL EXIT CRITERIA (Phase 3 → Phase 4)

Source of truth: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §4.2

**Agent-verifiable (must pass before handoff):**
1. EU AI Act compliance: System evidence audit-ready · internal review pass
2. MITRE ATLAS coverage: ≥10 techniques mapped + Sigma rules
3. Fine-tuned models: pipeline + eval framework code complete
4. Self-healing automation: code committed, ≥4 automations live
5. Cost optimization: adaptive routing live (logic verified by tests)
6. Sovereign AI stack 4 layers: documented + Helm options ready
7. Self-service domain pack SDK: code complete + docs

**Deferred (tracked in handoff, verified post-deploy by human):**
- `[DEFERRED-INFRA]` Fine-tuned models trained on FPT AI Factory; ≥30% cost reduction OR ≥10% accuracy lift (real metric requires production traffic)
- `[DEFERRED-TEMPORAL]` MTTR reduced 50% vs Phase 2 baseline (`docs/_review/phase-2-mttr-baseline.md`); auto-recovery ≥ 70%
- `[DEFERRED-TEMPORAL]` ≥40% cost reduction per workflow (real metric requires production traffic)
- `[DEFERRED-HUMAN]` 1 full red-team exercise complete + remediated
- `[DEFERRED-HUMAN]` 1 external partner publishes domain pack via SDK
- `[DEFERRED-HUMAN]` Customer can choose deployment option (validated by sales engagement)
- `[DEFERRED-HUMAN]` 30 Harness Architects certified (curriculum + assessment ready, certifications = human action)
- `[DEFERRED-HUMAN]` Thought leadership: white paper / conference talk / OSS release (drafts ready)
- `[DEFERRED-TEMPORAL]` Production SLA ≥ 99.9% sustained

**Phase exit assessment:**
- `[BLOCKING]` **CASAN re-assessment: ≥ 4.8 average, ≥ 4.5 each axis** (run `python scripts/casan-assess.py --target=4.8`)
