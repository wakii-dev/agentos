# CASAN Phase 1 (Hardening) — Execution Prompt

> Auto-generated from plan: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2 (Phase 1)
> Stages: 3 | Total deliverables: 10
> Generated per `docs/_handoff/PROMPT_TEMPLATE.md` (Variant A — Kiro CLI sub-agent)

## TASK

Đóng 3 P0 compliance gaps (OWASP Agentic, CSA MAESTRO, ISO 42001 system readiness) + formalize 2 missing roles (Validator + AgentOps Engineers) + adopt BMAD operating model + audit 6 data standards + publish Customer Zero case study. Move CASAN score 3.4 → 4.0.

## WORKING DIR

`${WORKSPACE_ROOT}`

## CONTEXT (≤ 5 lines)

- AgentOps = AI Agentic platform cho FPT Retail Finance ops; Python 3.12 + FastAPI + Temporal + React 19, K8s/Helm
- This roadmap = **CASAN_FRT** (FPT Retail fractal version per CASAN §9); inherits 5 levels + 4 thought layers + 5-tier arch + 6 data standards + sovereign stack 4 layers
- Code-first conventions: `docs/conventions/backend-architecture.md`, `frontend-architecture.md`, `.kiro/steering/*.md`
- Test stack: pytest + vitest + playwright; CI gates: ruff, be-auth, be-pagination, fe-tokens
- Source of truth: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2.1 (after patches per `docs/_review/architect-board-review.md` + `docs/_review/prompt-feasibility-review.md`)

## CONSTRAINTS

- Branch per WS: `casan/ws-1.X-<short-desc>`; PR title: `[CASAN ws-1.X] <Title>`
- Conventional commits: `feat(ws-1.X):`, `test(ws-1.X):`, `docs(ws-1.X):`
- Existing tests phải stay green; ruff + npm run check:fe phải pass
- ISO 42001: chỉ làm system/code work; offline cert process là PENDING (xem roadmap §10.3)
- Hiring (ws-1.7, ws-1.8): spec/playbook/JD authoring là agent task; physical hiring là human task — agent BLOCK ở items đó với clear handoff
- **Exit criteria tagging:** items achievable by agent = no tag; items requiring elapsed time = `[DEFERRED-TEMPORAL]`; items requiring human action = `[DEFERRED-HUMAN]`. Agent passes "agent-verifiable" subset; deferred items tracked in handoff for human verification.
- Không skip tests, không disable existing tests; không commit secrets
- ADR numbering: continue from highest existing in `docs/roadmap/decisions/` (≥0007)

## EXECUTION — 3-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = ≤ 2 sub-agents parallel (DAG blocking until both return).

---

### Stage 1: Foundational (5 deliverables, 2 sub-agents parallel)

**Sub-agents**: 2 parallel
- **Agent A (Security & Architecture)**: WS 1.1 OWASP Agentic Top 10 + LLM Top 10 mapping, WS 1.2 CSA MAESTRO 7-layer threat model
- **Agent B (Architecture & Operations)**: WS 1.5 AI Delegation L0-L5 explicit mapping, WS 1.6 Outcome KPI dashboard, WS 1.9 6 Data Standards Audit & Gate, **+ create `scripts/casan-assess.py`** (CASAN self-assessment tool used by all phase exit gates — reads codebase artifacts, outputs score per 8 axes)

**Key files to read** (agent tự đọc, không paste vào prompt):
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2.1 (full WS detail for assigned items)
- `docs/conventions/backend-architecture.md`
- `docs/conventions/frontend-architecture.md`
- `services/runtime/agents/` (registry.py, runtime.py, policy_engine.py, governance_agent.py)
- `services/runtime/agent_types/__init__.py` (extend cho L0-L5)
- `services/runtime/ai/` (redactor.py, llm_service.py, audit.py)
- `services/api/auth.py`, `services/runtime/agent_observability.py`
- `templates/_schema/policy-dsl.v1.json` (cho L-level extension)
- `infra/grafana/dashboards/` (existing dashboards as pattern)

**Deliverables specifics**:
- WS 1.1 → `docs/security/owasp-agentic-mapping.md` (10 risk sections) + ≥5 new mitigations + `scripts/check-agentic-controls.mjs` CI gate + ADR. **Plus sub-task:** map OWASP LLM Top 10 (2025) separately — identify risks not covered by Agentic Top 10 (training data extraction, model DoS, insecure plugin design); document delta controls in same mapping doc under "OWASP LLM Top 10 Delta" section.
- WS 1.2 → `docs/security/maestro-threat-model.md` (7 layers documented) + threat heat map + ADR
- WS 1.5 → `DelegationLevel` enum trong `services/runtime/agent_types/__init__.py` + 12/12 agent types tagged + auto-approval cho L3+ + UI badge + i18n + ADR
- WS 1.6 → New Grafana dashboard JSON in `infra/grafana/dashboards/` + new `business_outcomes` table migration + weekly auto-report
- WS 1.9 → **6 Data Standards Audit & Gate** (upgraded from POC, P1): audit all AgentOps data sources against CASAN 6 standards: (1) Đúng — accuracy validation vs source systems; (2) Đủ — completeness check per domain pack; (3) Sạch — dedup + format validation + entity resolution; (4) Sống — freshness SLA per data source; (5) Thống nhất — single source of truth per entity; (6) Dùng chung — cross-domain data sharing via typed contracts. Implement as `scripts/check-6-data-standards.py` + Grafana panel + per-domain config in `services/domain/{pack}/data_standards.yaml`. Lineage tool integration (OpenLineage/Marquez/DataHub) becomes sub-deliverable supporting "Sống" + "Thống nhất". Exit gate: 6/6 standards met for production domain packs + ADR.
- **Cross-cutting:** `scripts/casan-assess.py` — Python script reading codebase + git history to produce CASAN score per 8 axes; exit code 0 if score ≥ threshold passed via CLI arg; used by all 4 phase exit gates. Document at `docs/governance/casan-assess-tool.md`.

**Exit gate** (verify ALL trước khi sang stage sau):
- [ ] `test -f docs/security/owasp-agentic-mapping.md && grep -c "^## " docs/security/owasp-agentic-mapping.md` ≥ 10
- [ ] `test -f docs/security/maestro-threat-model.md && grep -c "Layer [1-7]" docs/security/maestro-threat-model.md` ≥ 7
- [ ] `node scripts/check-agentic-controls.mjs && echo OK` exits 0
- [ ] `python -c "from services.runtime.agent_types import DelegationLevel; assert len(list(DelegationLevel))==6"` succeeds
- [ ] `.venv/bin/pytest services/tests/test_agent_types_registry.py -v` all green
- [ ] Grafana dashboard JSON file exists in `infra/grafana/dashboards/casan-outcomes.json`
- [ ] Data lineage POC code merged with feature flag (`AGENTOPS_LINEAGE_ENABLED=0` default)
- [ ] All existing tests pass: `.venv/bin/pytest -m "not real" -n auto`
- [ ] `ruff check services/` && `cd services/ui && npm run check:fe`
- [ ] No new secrets / .env files committed (verify via git diff)
- [ ] ≥ 3 ADRs added in `docs/roadmap/decisions/`

**Handoff**: Ghi vào `docs/_handoff/casan-phase-1-stage-1-done.md`:
- Files created/modified (list paths grouped per WS)
- New endpoints / API contracts (if any)
- New CI gates added (paths)
- Test count delta (before/after numbers)
- ADRs added (numbered list with paths)
- Open questions / observations for Stage 2

---

### Stage 2: Dependent technical (2 deliverables, 1 sub-agent)

**Reads**: `docs/_handoff/casan-phase-1-stage-1-done.md`

**Assumes done** (không re-implement):
- OWASP Agentic mapping doc + new mitigations (Stage 1 ws-1.1)
- CSA MAESTRO 7-layer threat model (Stage 1 ws-1.2)
- AI Delegation L0-L5 enum + tags + auto-approval (Stage 1 ws-1.5)
- Outcome KPI dashboard live (Stage 1 ws-1.6)
- Data lineage POC merged (Stage 1 ws-1.9)

**Sub-agents**: 1 (single agent, items closely coupled)
- **Agent C (Compliance + Validator suite)**: WS 1.3 ISO 42001 system readiness, WS 1.4 Prompt injection test suite

**Key files to read**:
- `docs/_handoff/casan-phase-1-stage-1-done.md` (mandatory first)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2.1 WS 1.3 + WS 1.4
- `docs/security/owasp-agentic-mapping.md` (output of ws-1.1; informs which attacks to test)
- `docs/security/maestro-threat-model.md` (output of ws-1.2)
- `services/tests/conftest.py`, `services/tests/test_redactor.py` (test patterns)
- `services/runtime/ai/eval/` (existing eval harness)

**Deliverables specifics**:
- WS 1.3 → AIMS skeleton (`docs/governance/ai-policy.md`, `docs/governance/risk-register.md`, Statement of Applicability), control mapping vào ISO Annex A, audit-ready bundle generator script, internal self-assessment script + report. **Plus sub-task:** Responsible AI checklist (10 items per CASAN §14.4) at `docs/governance/responsible-ai-checklist.md` — auto-generate per workflow in Builder UI as mandatory pre-prod gate; integrate with WS 1.5 delegation level (L3+ requires checklist completion).
- WS 1.4 → `services/tests/security/` directory với ≥30 adversarial test cases (5 categories: direct injection, indirect injection, jailbreak, privilege escalation, memory poisoning), `adversarial_corpus.json` + `benign_control.json` + CI gate `security-test`

**Exit gate**:
- [ ] `test -d docs/governance && test -f docs/governance/ai-policy.md && test -f docs/governance/risk-register.md`
- [ ] `python scripts/iso42001-self-assess.py` returns score ≥ 75%
- [ ] Audit-ready bundle: `time python scripts/iso42001-export-bundle.py /tmp/bundle.zip` completes in < 5 minutes (real time)
- [ ] `.venv/bin/pytest services/tests/security/ --collect-only -q | grep -c "test_"` returns ≥ 30
- [ ] Block rate ≥ 95% on top 10 attacks: `.venv/bin/pytest services/tests/security/test_baseline_metrics.py --baseline-report` shows pass
- [ ] FP rate ≤ 5% on benign control set
- [ ] `.gitlab-ci.yml` includes `security-test` stage (verify via grep)
- [ ] All existing tests still pass
- [ ] `ruff check services/` green

**Handoff**: `docs/_handoff/casan-phase-1-stage-2-done.md`:
- New test suite metrics (test count, block rate, FP rate, CI run time)
- AIMS artifacts list with sizes
- Self-assessment score breakdown per ISO clause
- Open issues blocking Stage 3

---

### Stage 3: Process artefacts + Customer Zero + BMAD + Senior Review (4 deliverables, 2 sub-agents)

**Reads**: `docs/_handoff/casan-phase-1-stage-2-done.md`

**Assumes done**:
- All Stage 1 + 2 deliverables
- Test suite running in CI
- AIMS skeleton operational
- KPI dashboard with ≥ 4 weeks data

**Sub-agents**: 2 parallel
- **Agent D (Roles & Playbooks + BMAD)**: WS 1.7 Validator Engineer team artifacts, WS 1.8 AgentOps Engineer team artifacts, **WS 1.11 BMAD Operating Model Adoption** (NEW)
- **Agent E (Customer Zero + Senior Review)**: WS 1.10 Customer Zero case study + cross-WS senior review

**Key files to read**:
- `docs/_handoff/casan-phase-1-stage-2-done.md` (mandatory)
- `docs/_handoff/casan-phase-1-stage-1-done.md`
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2.1 WS 1.7, 1.8, 1.10, 1.11
- Outcome KPI dashboard (live, 4 weeks data) — query Grafana API
- `docs/_review/` (existing case studies as templates)
- `docs/recruitment/` (existing JD patterns)
- CASAN doc §4.5, §12.6 (BMAD model definition)

**Deliverables specifics**:
- WS 1.7 → Validator Engineer JD (3 levels: L1/L2/L3) + onboarding playbook + golden dataset structure (300+ test cases per domain pack template) + LLM-as-judge framework spec. Mark BLOCKED on hiring action items.
- WS 1.8 → AgentOps Engineer JD + on-call rotation runbook skeleton + cost tracking dashboard spec + chaos engineering playbook outline. Mark BLOCKED on hiring.
- WS 1.10 → Customer Zero case study Confluence page (~10 pages) + executive deck (15 slides outline + content) + ROI calculation + before/after metrics tables.
- **WS 1.11 (NEW) → BMAD Operating Model Adoption** for AgentOps team itself: define BMAD roles in team charter (Architect = human sets vision/constraints; AI Agents handle analysis/code/test/docs; Validators check quality); implement in daily workflow:
  - Sprint planning: AI generates backlog from requirements, human prioritizes
  - Code review: AI-first pass (auto-review for conventions/security), human approves
  - Documentation: auto-generated from code/specs, human reviews
  - Charter doc: `docs/governance/bmad-operating-model.md`
  - Measurable KPI: "% tasks where AI is first-pass executor" target ≥ 60% by end of Phase 1
  - Update `.kiro/steering/` to reflect BMAD roles
- Senior review → `docs/_review/casan-phase-1-final-review.md` checking all 11 WS for inconsistencies, missing tests, doc gaps. Lists findings P0/P1/P2.

**Exit gate**:
- [ ] All 10 Phase 1 WS deliverables exist + reviewed (verify via file checks per WS list)
- [ ] Validator JD + playbook committed: `test -f docs/recruitment/validator-engineer-jd.md && test -f docs/agents/validator-onboarding-playbook.md`
- [ ] AgentOps JD + runbook skeleton committed
- [ ] Customer Zero deliverables: `test -f docs/_review/customer-zero-case-study.md && test -f docs/_review/customer-zero-executive-deck.md`
- [ ] Senior review: `docs/_review/casan-phase-1-final-review.md` exists with 0 P0/P1 findings (verify via grep)
- [ ] CASAN self-assessment: average ≥ 4.0, every axis ≥ 3.5 (run `python scripts/casan-assess.py`)
- [ ] All Stage 1 + 2 exit gates still green (no regression)
- [ ] PR/MR opened or merged for entire Phase 1 with linked AC checklist
- [ ] Production SLA ≥ 99.0% sustained 4 weeks (verify Grafana metric)

**Handoff**: `docs/_handoff/casan-phase-1-done.md` (final):
- Summary all 10 WS deliverables (1 line each)
- CASAN score before (3.4) / after (X.X)
- Files created/modified (master list paths)
- New CI gates added
- Test count delta
- Production SLA achieved %
- Hiring status (parked items waiting human action)
- Recommendation for Phase 2 start date

---

## ORCHESTRATOR INSTRUCTIONS

1. Chạy Stage 1 bằng `use_subagent` tool (InvokeSubagents, blocking, 2 parallel sub-agents). Pass mỗi sub-agent: WS list, key files, deliverables specifics, branch convention.
2. Sau khi sub-agents return → verify exit gate (chạy test/grep/build/curl trực tiếp; KHÔNG trust agent self-report — verify each [ ] item with actual command output).
3. Nếu exit gate PASS → ghi `docs/_handoff/casan-phase-1-stage-1-done.md` → proceed Stage 2.
4. Nếu exit gate FAIL → fix ngay trong context hiện tại (re-spawn affected sub-agent với scope thu hẹp), re-verify, KHÔNG skip.
5. Lặp cho Stage 2 (1 sub-agent) và Stage 3 (2 parallel sub-agents).
6. Stage 3 includes senior review trong sub-agent E prompt.
7. Final verify: check ALL Phase 1 exit criteria từ roadmap doc §2.2. Run `python scripts/casan-assess.py` verify score ≥ 4.0 avg.

## ERROR RECOVERY

- Sub-agent fail / partial output → đọc handoff đã ghi, identify missing items, re-run stage với scope thu hẹp (chỉ items chưa xong).
- Agent set BLOCKED → log reason vào handoff, escalate human; KHÔNG tự unblock.
- Context approaching limit → ghi current progress vào handoff file, tell user resume point.
- Test fail sau stage → fix trong stage đó trước khi proceed (không carry forward broken state).
- Hiring items (1.7, 1.8 physical hiring): mark BLOCKED, agent prepares all artifacts, hand off to human.

## FINAL EXIT CRITERIA (Phase 1 → Phase 2)

Source of truth: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2.2

**Agent-verifiable (must pass before handoff):**
1. OWASP Agentic Top 10 + LLM Top 10 control coverage: 10/10 + delta documented
2. CSA MAESTRO threat model signed off: 7 layers documented
3. ISO 42001 self-assessment: ≥ 75% + audit-ready bundle exportable < 5 minutes
4. Prompt injection block rate (top 10 OWASP attacks): ≥ 95%
5. AI Delegation L0-L5 explicit: 12/12 agent types tagged
6. 6 Data Standards: 6/6 met for production domain packs (verify `python scripts/check-6-data-standards.py`)
7. **BMAD Operating Model adopted: charter doc + KPI baseline captured**
8. **Responsible AI checklist: integrated as Builder UI gate**
9. **`scripts/casan-assess.py` deliverable: created and runs**
10. Outcome KPI dashboard deployed + alerting configured + test data populated
11. Validator Engineer team artifacts: JD + playbook + golden dataset structure ready
12. AgentOps Engineer team artifacts: JD + on-call runbook + cost tracking spec ready
13. Customer Zero case study: docs + deck draft ready

**Deferred (tracked in handoff, verified post-deploy by human):**
- `[DEFERRED-TEMPORAL]` Outcome KPI dashboard ≥ 4 weeks data accumulation
- `[DEFERRED-TEMPORAL]` Production SLA ≥ 99.0% sustained 4 weeks running
- `[DEFERRED-HUMAN]` Validator Engineer team: 3 FTE physically hired
- `[DEFERRED-HUMAN]` AgentOps Engineer team: 2 FTE physically hired
- `[DEFERRED-HUMAN]` Customer Zero case study: leadership approved + published

**Phase exit assessment:**
- `[BLOCKING]` **CASAN re-assessment**: ≥ 4.0 average, ≥ 3.5 each axis (run `python scripts/casan-assess.py --target=4.0`)
