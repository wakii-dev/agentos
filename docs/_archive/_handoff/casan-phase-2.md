# CASAN Phase 2 (Expansion) — Execution Prompt

> Auto-generated from plan: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3 (Phase 2)
> Stages: 4 | Total deliverables: 11
> Generated per `docs/_handoff/PROMPT_TEMPLATE.md` (Variant A — Kiro CLI sub-agent)
> **Patched 2026-05-23**: split Stage 1 (overload), add WS 2.11 Customer Materials Kit, add MTTR baseline capture, tag deferred criteria — per `docs/_review/prompt-feasibility-review.md` + `docs/_review/architect-board-review.md`

## TASK

Mở rộng theo 3 trục: domain coverage (HR), capability depth (knowledge layer, AI Builder full, multi-tenant), validation thực tế (ISO 42001 system maturity + 1 external customer pilot). Move CASAN score 4.0 → 4.5.

## WORKING DIR

`${WORKSPACE_ROOT}`

## CONTEXT (≤ 5 lines)

- AgentOps đã hoàn thành Phase 1 (Hardening) → Cấp 4 baseline; tham chiếu `docs/_handoff/casan-phase-1-done.md`
- Phase 2 mở rộng: HR domain pack, multi-tenant runtime, knowledge layer/RAG, AI Builder copilot v3
- ISO 42001: tiếp tục system maturity (cert offline = PENDING)
- 1 external customer pilot 8-12 tuần — engagement-heavy, agent prepares playbooks/contract templates
- Source of truth cho WS detail: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.1

## CONSTRAINTS

- Phase 1 must be DONE (verify `docs/_handoff/casan-phase-1-done.md` exists)
- Branch per WS: `casan/ws-2.X-<short-desc>`; PR title: `[CASAN ws-2.X] <Title>`
- Conventional commits với prefix `feat(ws-2.X):` etc.
- Existing tests phải stay green; ruff + npm run check:fe phải pass
- Multi-tenant changes: backwards-compatible, không phá tenant filter pattern hiện hữu
- HR domain: re-use 5-tier architecture; thêm RBAC roles `hr.lead`, `hr.operator`, `hr.approver`, `hr.auditor` (extend ADR-0006)
- Per-tenant data isolation strict — no cross-tenant leak
- Hiring (training rollout, customer success): JD/playbook là agent task; physical onboarding human

## EXECUTION — 4-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.

---

### Stage 1a: Multi-tenant + HR Domain (parallel, independent)

**Sub-agents**: 2 parallel
- **Agent A (Architecture)**: WS 2.2 Multi-tenant runtime full
- **Agent B (Domain)**: WS 2.1 HR domain pack (M2)

**Key files to read**:
- `docs/_handoff/casan-phase-1-done.md` (mandatory)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.1 (WS 2.1, 2.2)
- `docs/conventions/backend-architecture.md`, `frontend-architecture.md`
- `services/runtime/store.py`, `services/api/auth.py` (tenant filter pattern)
- `services/runtime/agents/`, `services/runtime/agent_types/__init__.py`
- `services/domain/tax_reconciliation/`, `services/domain/longchau_*/` (domain pack patterns)
- `templates/longchau.tax.v1.json`, `templates/finance.tax_reconciliation.v2.json`
- `services/runtime/ai/redactor.py` (extend cho HR PII policies)
- `docs/roadmap/decisions/0006-rbac-matrix.md` (extend cho HR roles)

**Deliverables specifics**:
- WS 2.1 → `services/domain/hr_payroll/`, `hr_recruitment/`, `hr_performance/` packs với core/reports/detectors/transformers; HR templates JSON; redaction policies r7-r12 (lương/sức khỏe/hợp đồng); RBAC extension (4 hr.* roles); 1 HR workflow live + tests
- WS 2.2 → Per-tenant config table + admin UI; rate limiter Redis token bucket; cost accounting per tenant; tenant secrets isolation; optional dedicated namespace; tenant onboarding/offboarding workflow GDPR-compliant

**Exit gate**:
- [ ] HR domain: `test -d services/domain/hr_payroll && .venv/bin/pytest services/tests/test_hr_*.py` green
- [ ] HR workflow live: 1 sample run end-to-end, artifacts in MinIO, audit log entries present
- [ ] HR redaction: `.venv/bin/pytest services/tests/test_redactor.py::test_hr_policies` green (r7-r12)
- [ ] RBAC extension: 4 new roles in Keycloak realm export; ADR-0006 v2 committed
- [ ] Multi-tenant: 3 tenants live (FPTShop, Long Châu, 1 stub-external); cross-tenant leak test green
- [ ] Per-tenant cost dashboard exists in Grafana
- [ ] All existing tests pass; ruff + FE checks green
- [ ] ≥ 2 ADRs added (RBAC HR extension, multi-tenant architecture)

**Handoff**: `docs/_handoff/casan-phase-2-stage-1a-done.md`

---

### Stage 1b: Knowledge Layer + Agent Memory + Multi-Agent (parallel, builds on Stage 1a)

**Reads**: `docs/_handoff/casan-phase-2-stage-1a-done.md`

**Assumes done**:
- Multi-tenant runtime ready (Stage 1a ws-2.2)
- HR domain pack production (Stage 1a ws-2.1)

**Sub-agents**: 2 parallel
- **Agent C (Knowledge & Memory)**: WS 2.4 Knowledge layer (RAG), WS 2.5 Agent memory + MCP-like protocol
- **Agent D (Multi-agent + Customer Materials)**: WS 2.6 Multi-agent patterns, **WS 2.11 (NEW) CASAN Customer Materials Kit**

**Key files to read**:
- `docs/_handoff/casan-phase-2-stage-1a-done.md` (mandatory)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.1 (WS 2.4, 2.5, 2.6)
- CASAN doc §20.1, §20.4 (40-question diagnostic + 12-item customer doc set)
- `services/runtime/agents/router.py` (multi-agent router pattern)
- `services/runtime/ai/eval/` (eval framework)

**Deliverables specifics**:
- WS 2.4 → Vector store (pgvector vs Qdrant POC + ADR with recommendation); ingestion pipeline (Confluence/runbooks/domain docs/past runs); per-tenant KB isolation; RAG retrieval + re-ranking; citation tracking (every AI output has refs); knowledge freshness monitoring
- WS 2.5 → `agent_memory` table (short-term + long-term, TTL, access control, poisoning detection); MCP-like tool description protocol JSON Schema; tool registry với versioning; sandbox isolation cho high-risk tool execution
- WS 2.6 → Planner/Executor/Critic patterns; debate pattern; cost optimization (haiku critic, sonnet main); eval impact report
- **WS 2.11 (NEW) → CASAN Customer Materials Kit:**
  - 40-question diagnostic tool: web app at `services/ui/src/pages-next/diagnostic/`, auto-scoring CASAN 1-5 per 8 dimensions, exportable PDF report. Backend at `services/api/routes_diagnostic.py`.
  - 12-item customer document set per CASAN §20.4 in `docs/sales/customer-materials/`:
    1. Executive deck 15 slides (`exec-deck-template.pptx` + .md source)
    2. CASAN one-pager (`casan-overview-1pager.md`)
    3. Scorecard template (`scorecard-template.md`)
    4. Case study template (`case-study-template.md`)
    5. ROI calculator (`roi-calculator.xlsx` + `roi-formula-doc.md`)
    6. Blueprint template (`blueprint-template.md`)
    7. Pilot proposal template (`pilot-proposal-template.md`)
    8. SLA template (`sla-template.md`)
    9. Pricing calculator (`pricing-calculator.xlsx` + `pricing-models-doc.md`)
    10. FAQ doc (`customer-faq.md`)
    11. Objection handling guide (`objection-handling.md`)
    12. Competitive comparison (`competitive-positioning.md`)

**Exit gate**:
- [ ] Knowledge layer: `.venv/bin/pytest services/tests/test_knowledge_layer.py` green; retrieval p95 < 500ms (benchmark)
- [ ] Citation tracking: 100% AI outputs in test runs have citations
- [ ] Agent memory: schema migrated, `.venv/bin/pytest services/tests/test_agent_memory.py` green; ≥1 production workflow uses it
- [ ] MCP-like protocol: ≥3 tools migrated
- [ ] Multi-agent: eval report shows ≥10% accuracy lift, cost increase ≤30%
- [ ] **Diagnostic tool: web UI live + PDF export works (verify via curl/manual)**
- [ ] **Customer materials kit: 12/12 items exist in `docs/sales/customer-materials/`**
- [ ] All existing tests pass; ruff + FE checks green
- [ ] ≥ 3 ADRs added (vector store choice, MCP protocol adoption, multi-agent patterns)

**Handoff**: `docs/_handoff/casan-phase-2-stage-1b-done.md`

---

### Stage 2: Build on Stage 1 (3 deliverables, 2 sub-agents parallel)

**Reads**: `docs/_handoff/casan-phase-2-stage-1b-done.md` (and 1a)

**Assumes done**:
- Multi-tenant runtime full (Stage 1a ws-2.2)
- HR domain pack 1 workflow production (Stage 1a ws-2.1)
- Knowledge layer live (Stage 1b ws-2.4)
- Agent memory + MCP protocol (Stage 1b ws-2.5)
- Multi-agent patterns available (Stage 1b ws-2.6)
- Customer Materials Kit (Stage 1b ws-2.11)

**Sub-agents**: 2 parallel
- **Agent C (AI/UX)**: WS 2.3 AI Builder copilot complete (uses Knowledge layer from 2.4)
- **Agent D (Operations & Catalog)**: WS 2.8 ISO 42001 operational maturity, WS 2.10 Self-running service catalog (5 SKUs)

**Key files to read**:
- `docs/_handoff/casan-phase-2-stage-1-done.md` (mandatory)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.1 (WS 2.3, 2.8, 2.10)
- `services/ui/src/pages-next/Builder.v2.tsx`, `services/ui/src/components/builder/CopilotPanel.tsx`
- `services/api/app.py` (existing `/ai/draft-workflow` endpoint)
- `services/runtime/ai/dsl_bridge.py` (graph ↔ runtime DSL)
- `docs/governance/ai-policy.md`, `docs/governance/risk-register.md` (Phase 1 outputs)
- `templates/longchau.*.json`, `templates/finance.*.json` (existing service templates)

**Deliverables specifics**:
- WS 2.3 → Builder UI v3: chat sidebar context-aware (knows workflow đang edit), multi-turn refinement (user feedback → AI revise), diff view, per-step explanation, validation pre-save, "Test run with AI" feature, schedule + retry config AI suggestion, BMAD pattern strict implementation
- WS 2.8 → Operationalize 9 ISO 42001 clauses trong daily ops; 2 internal auditors trained (online courses + practice); 4 quarterly internal audit drills planned; continuous improvement loop (findings → tickets → fix → re-audit); management review meetings cadence; surveillance audit prep templates; mature SoA + AI Policy + Risk Register
- WS 2.10 → 5 self-running services packaged: S1 Đối soát tài chính (existing), S2 Xử lý tài liệu (existing), S3 Phát hiện thất thoát (new build), S4 Rà soát hợp đồng (new), S5 Hỗ trợ khách hàng (new); SLA template per service; pricing template (subscription + outcome-based); marketing one-pagers; sales enablement training material

**Exit gate**:
- [ ] AI Builder copilot: `.venv/bin/pytest services/tests/test_ai_draft_workflow.py services/tests/test_builder_endpoints.py` green
- [ ] UX research: ≥80% workflows created from NL ≤3 refinement turns (run benchmark + record metric in `docs/_review/builder-copilot-effectiveness.md`)
- [ ] FE build: `cd services/ui && npm run build && npm run test:fe` green
- [ ] ISO 42001: self-assessment ≥90% (run `python scripts/iso42001-self-assess.py`)
- [ ] Internal audit drill #1 complete: `docs/governance/audit-drill-2026-XX.md` exists with ≤5 findings, all P0/P1 closed
- [ ] 2 internal auditors trained: certificates in `docs/recruitment/auditor-certs/`
- [ ] Service catalog: 5 SKU one-pagers in `docs/marketing/services/` (S1-S5)
- [ ] Pricing template + sales enablement: `docs/sales/pricing-template-v2.md`, `docs/sales/enablement-self-running.md`
- [ ] All existing tests + new tests pass
- [ ] No raw Tailwind palette classes added (token check pass)

**Handoff**: `docs/_handoff/casan-phase-2-stage-2-done.md`:
- AI Builder effectiveness metrics
- ISO maturity score breakdown
- Service SKUs status
- **MTTR baseline captured at `docs/_review/phase-2-mttr-baseline.md` (REQUIRED by Phase 3 ws-3.4 exit gate)** — measure current MTTR for incidents over last 4 weeks production data; document methodology + per-incident-type breakdown
- Open issues for Stage 3

---

### Stage 3: Process + Customer + Closure (2 deliverables, 1 sub-agent)

**Reads**: `docs/_handoff/casan-phase-2-stage-2-done.md`

**Assumes done**:
- All Stage 1 + 2 deliverables
- AI Builder copilot effective (Stage 2 ws-2.3)
- ISO maturity ≥90% (Stage 2 ws-2.8)
- 5 service SKUs ready (Stage 2 ws-2.10)

**Sub-agents**: 1 (process-heavy + customer engagement coupled)
- **Agent E (Training + External Customer + Senior Review)**: WS 2.7 Training certification rollout, WS 2.9 First external customer pilot, cross-WS senior review

**Key files to read**:
- `docs/_handoff/casan-phase-2-stage-2-done.md` (mandatory)
- `docs/_handoff/casan-phase-2-stage-1-done.md`
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.1 (WS 2.7, 2.9)
- `docs/recruitment/validator-engineer-jd.md`, `docs/recruitment/agentops-engineer-jd.md` (Phase 1 outputs)
- `docs/sales/pricing-template-v2.md`, `docs/marketing/services/*.md` (Phase 2 Stage 2 outputs)
- `docs/_review/customer-zero-case-study.md` (Phase 1 output — reference)

**Deliverables specifics**:
- WS 2.7 → Foundation cert curriculum (8-16h online, AI tools usage + prompt engineering + ethics + DLP + prompt injection awareness); Professional cert curriculum (4-6 tuần bootcamp, RAG + MLOps + governance + ISO 42001 readiness); course material + lab exercises + project-based assessment templates; FPT Academy AI-Native Engineer certification process; quarterly cohort schedule (50 engineers/cohort); co-cert pathways (Microsoft, Anthropic)
- WS 2.9 → Customer selection criteria + diagnostic 40-question CASAN assessment template; blueprint design template (CASAN 5-tier); pilot scope template (1-2 use cases, 8-12 tuần); outcome-based contract template (phí nền + outcome); joint team playbook (FPT + customer); before/after metrics + ROI report template; customer reference template
- Senior review → `docs/_review/casan-phase-2-final-review.md` checking all 10 WS for inconsistencies, missing tests, doc gaps, P0/P1 findings

**Exit gate**:
- [ ] Foundation cert: ≥50 certified by end of phase (track via FPT Academy DB or `docs/training/foundation-cohort-X.md`)
- [ ] Professional cert: ≥20 certified
- [ ] Curriculum + lab materials committed: `docs/training/foundation-curriculum.md`, `docs/training/professional-curriculum.md`
- [ ] Customer diagnostic + contract templates: `docs/sales/casan-diagnostic-40q.md`, `docs/sales/outcome-based-contract-template.md`
- [ ] External customer pilot: ≥1 customer onboarded with KPI met (verify pilot report in `docs/_review/customer-pilot-X-report.md`)
- [ ] Customer reference: external case study ready (anonymized version)
- [ ] Senior review: `docs/_review/casan-phase-2-final-review.md` exists with 0 P0/P1 findings
- [ ] CASAN re-assessment: average ≥ 4.5, every axis ≥ 4.0 (run `python scripts/casan-assess.py`)
- [ ] All Stage 1 + 2 exit gates still green
- [ ] Production SLA ≥ 99.5% sustained
- [ ] PR/MR opened/merged for entire Phase 2

**Handoff**: `docs/_handoff/casan-phase-2-done.md` (final):
- Summary all 10 WS deliverables
- CASAN score before (4.0) / after (X.X)
- Training certified count (Foundation, Professional)
- External customer pilot status + KPI achieved
- ISO 42001 maturity score
- Service catalog: which SKUs have paying customers
- Production SLA achieved %
- Recommendation for Phase 3 start date

---

## ORCHESTRATOR INSTRUCTIONS

1. Verify Phase 1 DONE: `test -f docs/_handoff/casan-phase-1-done.md` succeeds; if not, STOP — Phase 1 chưa xong.
2. Chạy Stage 1 bằng `use_subagent` (InvokeSubagents, blocking, 2 parallel).
3. Verify exit gate (run actual commands; do not trust agent self-report).
4. PASS → ghi handoff → proceed Stage 2. FAIL → fix in context, re-verify, không skip.
5. Lặp cho Stage 2 (2 parallel) và Stage 3 (1 sub-agent).
6. Stage 3 includes senior review trong sub-agent E prompt.
7. Final verify: ALL Phase 2 exit criteria từ roadmap §3.2.

## ERROR RECOVERY

- Sub-agent fail → đọc handoff, identify missing items, re-run scope thu hẹp.
- Agent BLOCKED → log reason, escalate human; KHÔNG tự unblock.
- Context limit → ghi progress vào handoff, báo user resume point.
- Test fail sau stage → fix trước khi proceed.
- Hiring (cohort 50 engineers): partial completion OK; track in handoff; continue parallel với Phase 3.
- External customer pilot KPI miss: don't fake — escalate human, document learnings, may extend Phase 2 1-2 tuần.

## FINAL EXIT CRITERIA (Phase 2 → Phase 3)

Source of truth: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §3.2

**Agent-verifiable (must pass before handoff):**
1. HR domain pack production: 1 workflow live + tests green
2. Multi-tenant strict isolation: 3 tenants, cross-leak test green
3. AI Builder copilot capability: NL → workflow draft works (synthetic benchmark)
4. Knowledge layer live: 3 KBs, citations 100%, p95 retrieval < 500ms
5. ISO 42001 system maturity: Self-assessment ≥ 90% + 1+ internal drill done
6. **CASAN Customer Materials Kit: 12/12 items + diagnostic tool live**
7. **MTTR baseline captured at `docs/_review/phase-2-mttr-baseline.md`**
8. Service catalog: 5 SKUs packaged with templates
9. Training curriculum + platform: Foundation + Professional materials ready

**Deferred (tracked in handoff, verified post-deploy by human):**
- `[DEFERRED-TEMPORAL]` HR workflow ≥ 4 weeks at 99% SLA
- `[DEFERRED-TEMPORAL]` 4 internal audit drills (1 done, 3 pending)
- `[DEFERRED-HUMAN]` AI Builder copilot effectiveness ≥ 80% (requires UX research with real users)
- `[DEFERRED-HUMAN]` External customer pilot KPI met (pilot execution = human)
- `[DEFERRED-HUMAN]` Training certified: 50+ Foundation, 20+ Professional
- `[DEFERRED-HUMAN]` Service catalog: 3 SKUs with paying customers
- `[DEFERRED-TEMPORAL]` Production SLA ≥ 99.5% sustained

**Phase exit assessment:**
- `[BLOCKING]` **CASAN re-assessment: ≥ 4.5 average, ≥ 4.0 each axis** (run `python scripts/casan-assess.py --target=4.5`)
