# CASAN Phase 4 (Native) — Execution Prompt

> Auto-generated from plan: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §5 (Phase 4)
> Stages: 3 | Total deliverables: 6
> Generated per `docs/_handoff/PROMPT_TEMPLATE.md` (Variant A — Kiro CLI sub-agent)
> ⚠️ **Phase 4 sign-off = AgentOps đạt CASAN Cấp 5 (Native)**
> **Patched 2026-05-23**: split Stage 1 (overload), tag deferred criteria, senior review threshold P0/P1=0 (P2 OK) — per `docs/_review/prompt-feasibility-review.md`

## TASK

Tổ chức + sản phẩm + business model thiết kế lại quanh AI-native: marketplace, multi-region, AI-native business model, cross-domain orchestration. Move CASAN score 4.8 → 5.0.

## WORKING DIR

`${WORKSPACE_ROOT}`

## CONTEXT (≤ 5 lines)

- Phase 1 + 2 + 3 DONE; AgentOps đã có sovereign stack 4 layers, fine-tuned models, self-healing, self-service SDK
- Phase 4 = final phase đến Cấp 5 Native; tổ chức tái thiết kế quanh AI
- Marketplace + multi-region + AI-native business model là 3 P0 deliverables
- Source of truth cho WS detail: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §5.1
- Cấp 5 sign-off bởi CAIXO Tập đoàn + Chairman CTTV

## CONSTRAINTS

- Phase 3 must be DONE (verify `docs/_handoff/casan-phase-3-done.md` exists)
- Branch per WS: `casan/ws-4.X-<short-desc>`; PR title: `[CASAN ws-4.X] <Title>`
- Multi-region requires data residency compliance per region (EU AI Act, Vietnam Cybersecurity Law)
- Marketplace requires legal review của terms + revenue share model — agent prepares draft, legal review human
- AI-native business model rollout: agent prepares contract templates + pricing calculators + sales playbooks; physical sales engagements human
- Cross-domain orchestrator: leverage existing `services/runtime/cross_domain_correlator.py` + multi-tenant + delegation L0-L5
- Continuous red-teaming: extend Phase 3 ATLAS work; conference talks + open source contributions = human delivery, agent prepares CFP submissions + drafts

## EXECUTION — 3-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.

---

### Stage 1: Infrastructure (2 deliverables, 2 sub-agents parallel)

**Sub-agents**: 2 parallel
- **Agent A (Multi-region IaC)**: WS 4.1 Multi-region deployment
- **Agent B (Cross-domain)**: WS 4.4 Cross-domain orchestrator

**Key files to read**:
- `docs/_handoff/casan-phase-3-done.md` (mandatory)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §5.1 (WS 4.1, 4.4)
- `docs/architecture/sovereign-ai-stack.md` (Phase 3 output)
- `infra/helm/`, `infra/kind/` (deployment patterns)
- `services/runtime/cross_domain_correlator.py` (existing, extend)
- `services/runtime/domain_registry.py` (extend cho cross-domain DSL)
- `templates/_schema/workflow-dsl.v1.json` (extend cho cross-domain)

**Deliverables specifics**:
- WS 4.1 → Region selection: VN (primary), JP (Asia), EU (compliance), US (optional); per-region Helm chart variants với parity; Postgres streaming replication config + cross-region failover scripts; MinIO multi-region replication config; Temporal global namespace OR per-region; SSE pub/sub Redis cluster per-region; data residency tenant-region mapping; latency optimization (edge caching, CDN); multi-region runbooks (failover, chaos); IaC (Terraform if used) for region provisioning. **Agent delivers IaC + scripts + tests; actual region provisioning = DEFERRED-INFRA.**
- WS 4.4 → Cross-domain workflow DSL extension; inter-domain data contracts (typed, validated); domain dependency resolver; cross-domain RBAC; semantic layer (entity resolution); cross-domain audit trail aggregation; demo "Đối soát tổng quan FPTShop" workflow (tax + bank + revenue parallel với AI summary)

**Exit gate**:
- [ ] Multi-region Helm charts: `helm template ./infra/helm/agentops-api --values values-jp.yaml` succeeds
- [ ] Failover scripts: `bash scripts/failover-test.sh --dry-run vn jp` succeeds
- [ ] Multi-region runbooks: `docs/devops-deployment/multi-region-*.md` files exist (failover, chaos)
- [ ] Cross-region tests: `.venv/bin/pytest services/tests/test_multi_region_*.py` green (with mocks)
- [ ] Cross-domain DSL: `.venv/bin/pytest services/tests/test_cross_domain_dsl.py` green
- [ ] Demo workflow: `services/domain/cross_domain_demo/` exists with `fptshop-overview.json` workflow runnable end-to-end with mock data
- [ ] All existing tests pass; ruff + FE checks green
- [ ] ≥ 2 ADRs added (multi-region architecture, cross-domain DSL)

**Handoff**: `docs/_handoff/casan-phase-4-stage-1-done.md`:
- Multi-region IaC status (Helm + scripts + tests ready)
- Cross-domain demo workflow status
- Open items requiring infra provisioning

---

### Stage 2: Product Launch (2 deliverables, 2 sub-agents parallel)

**Reads**: `docs/_handoff/casan-phase-4-stage-1-done.md`

**Assumes done**:
- Multi-region IaC ready (Stage 1 ws-4.1)
- Cross-domain orchestrator (Stage 1 ws-4.4)

**Sub-agents**: 2 parallel
- **Agent C (Marketplace)**: WS 4.2 Agent marketplace launch
- **Agent D (Auto-onboarding)**: WS 4.5 Adaptive AI for new domains (auto-onboarding)

**Key files to read**:
- `docs/_handoff/casan-phase-4-stage-1-done.md` (mandatory)
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §5.1 (WS 4.2, 4.5)
- `services/sdk/domain_pack/` (Phase 3 SDK output)
- `services/api/repos/` (multi-tenant repos)
- `templates/` (existing template patterns cho marketplace)
- `services/runtime/ai/dsl_bridge.py` (graph ↔ runtime DSL)

**Deliverables specifics**:
- WS 4.2 → Marketplace UI (browse/search/filter/ratings/reviews); publisher portal; quality gates (code review, security scan, performance baseline, eval pass); pricing models (free/one-time/subscription/usage/revenue-share); billing integration (Stripe + FPT Pay + direct invoice — code, not real accounts); discovery (featured/top-rated/trending); per-tenant install + config; versioning + auto-update opt-in; revenue share (FPT 30%, publisher 70%); curation ("FPT Verified" badge); seed with 20+ FPT-built agent templates (templates, not necessarily fully tested production agents)
- WS 4.5 → Customer onboarding wizard (UI + backend) có AI analyze incoming data; AI suggest domain pack; AI sinh skeleton cho domain pack mới; auto-generate first workflow draft; auto-suggest redaction policies; auto-generate eval golden set; human review + approve gate

**Exit gate**:
- [ ] Marketplace UI: `cd services/ui && npm run build && npm run test:fe` green; UI rendering tested
- [ ] Marketplace API: `.venv/bin/pytest services/tests/test_marketplace_*.py` green
- [ ] 20+ agent templates seeded: `ls services/marketplace/seed/*.json | wc -l` ≥ 20
- [ ] Quality gates: `scripts/check-marketplace-agent.mjs` exists + runs on submission
- [ ] Billing code: `.venv/bin/pytest services/tests/test_marketplace_billing.py` green (with mocked payment provider)
- [ ] Auto-onboarding wizard: `.venv/bin/pytest services/tests/test_adaptive_onboarding.py` green
- [ ] All existing tests pass; ruff + FE checks green
- [ ] ≥ 2 ADRs added (marketplace pricing model, adaptive onboarding architecture)

**Handoff**: `docs/_handoff/casan-phase-4-stage-2-done.md`:
- Marketplace UI/API status
- Auto-onboarding wizard status
- Seeded agents count
- Open items requiring real publisher/customer engagement

---

### Stage 3: Commercialization + Closure + Cấp 5 Sign-off (2 deliverables, 1 sub-agent)

**Reads**: `docs/_handoff/casan-phase-4-stage-2-done.md`

**Assumes done**:
- Multi-region IaC + Cross-domain (Stage 1)
- Marketplace + Auto-onboarding (Stage 2)

**Sub-agents**: 1
- **Agent E (Business Model + Continuous Red-team + Cấp 5 Sign-off)**: WS 4.3 AI-native business model rollout, WS 4.6 Continuous red-teaming + thought leadership, final senior review + Cấp 5 assessment

**Key files to read**:
- `docs/_handoff/casan-phase-4-stage-2-done.md` (mandatory)
- `docs/_handoff/casan-phase-4-stage-1-done.md`
- `docs/architecture/agentops-casan-roadmap-to-level-5.html` §5.1 (WS 4.3, 4.6) + §5.2
- `docs/sales/customer-materials/` (Phase 2 ws-2.11 outputs — 12-item kit)
- `docs/sales/pricing-template-v2.md`, `outcome-based-contract-template.md` (Phase 2)
- `docs/governance/bug-bounty-program.md` (Phase 3)
- `docs/_review/red-team-2027-XX.md` (Phase 3 red-team)

**Deliverables specifics**:
- WS 4.3 → Default contract template: outcome-based + subscription base; 5 pricing models templates per CASAN bảng 7; sales enablement playbook + training material; customer success team charter; TCO transparency report template; reference customers framework (5 case studies = templates ready, actual cases = DEFERRED); competitive positioning doc; launch event plan + press release draft
- WS 4.6 → Continuous red-team automation (24/7 CI cron + weekly manual + quarterly deep); public security disclosure page; annual external pen test scope doc; thought leadership content drafts (3 white paper outlines, 10 conference talk abstracts, 5 research paper abstracts); open source release prep (Harness Engineering toolkit selected components — code + license + README); industry standards contribution plan (OWASP Agentic Top 10 next version review); academic partnerships outreach plan
- Final senior review + Cấp 5 assessment → `docs/_review/casan-phase-4-final-review.md` checking all 6 WS + comprehensive cross-phase consistency check (Phase 1-4); CASAN final assessment against 8 axes; sign-off prep doc cho CAIXO + Chairman

**Exit gate**:
- [ ] AI-native business model: contract templates + pricing models + sales playbook + customer success charter exist
- [ ] 5 reference case study templates: `ls docs/_review/customer-cases/*.md | wc -l` ≥ 5
- [ ] Launch event plan + press release draft: `docs/marketing/cap5-launch-event-plan.md` + `press-release-draft.md`
- [ ] Continuous red-team: `.gitlab-ci.yml` includes 24/7 cron job; manual quarterly schedule documented
- [ ] Public security disclosure page: `docs/security/disclosure.md` exists
- [ ] Thought leadership: 3 white paper outlines + 10 talk abstracts + 5 paper abstracts in `docs/marketing/thought-leadership/`
- [ ] OSS release prep: `services/oss-toolkit/` directory with code + LICENSE + README ready
- [ ] **Final senior review: `docs/_review/casan-phase-4-final-review.md` exists with 0 P0/P1 findings (P2 acceptable)**
- [ ] **CASAN final assessment: ≥ 5.0 average, ≥ 4.8 each axis** (`python scripts/casan-assess.py --target=5.0 --final`)
- [ ] All Stage 1 + 2 exit gates still green; all Phase 1-3 exit gates re-verified (no regression)
- [ ] All existing tests pass; ruff + FE checks green
- [ ] Cấp 5 sign-off doc: `docs/_review/casan-cap5-achievement-sign-off.md` ready for CAIXO + Chairman signature

**Handoff**: `docs/_handoff/casan-phase-4-done.md` (FINAL — Cấp 5 achieved):
- Score progression (3.4 → 4.0 → 4.5 → 4.8 → 5.0)
- All 35 WS deliverables summary (1 line each)
- Production metrics: SLA, customers (count + industries), revenue mix (outcome-based %), marketplace stats
- Pending tracks status (ISO cert, EU AI Act offline) — when org will activate
- Industry recognition list
- Open items / Phase 5 (continuous Cấp 5 maturity, optional) recommendations
- Sign-off status: CAIXO + Chairman approval timestamps

---

## ORCHESTRATOR INSTRUCTIONS

1. Verify Phase 3 DONE: `test -f docs/_handoff/casan-phase-3-done.md` succeeds; if not, STOP.
2. Chạy Stage 1 bằng `use_subagent` (InvokeSubagents, blocking, 2 parallel).
3. Verify exit gate (run actual commands).
4. PASS → ghi handoff → proceed Stage 2. FAIL → fix in context, re-verify, không skip.
5. Stage 2 includes final senior review + Cấp 5 assessment trong sub-agent C prompt.
6. Final verify: ALL Phase 4 exit criteria từ roadmap §5.2 + cross-phase regression check.
7. Generate sign-off doc cho CAIXO + Chairman; await human approval.

## ERROR RECOVERY

- Sub-agent fail → đọc handoff, identify missing items, re-run scope thu hẹp.
- BLOCKED → log reason, escalate human; KHÔNG tự unblock.
- Multi-region deployment issue (specific region fails): document specific region + reason; if 2+ regions live OK, can proceed marking 1 region BLOCKED with timeline.
- Marketplace adoption slow (< 20 agents OR < 3 publishers): seed more FPT-built agents; may extend phase 1 month.
- AI-native revenue mix < 20%: don't fake — extend Phase 4 30 days, focus sales on conversion; if still missing, document reality and propose Phase 5 to close gap.
- Industry recognition not achieved by phase end: not auto-blocking; defer 1-2 quarters, plan continuation.
- Cross-phase regression detected: STOP, fix regression, re-verify all 4 phase exit gates before final sign-off.

## FINAL EXIT CRITERIA (Phase 4 → CASAN Cấp 5 (Native) achieved)

Source of truth: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §5.2

**Agent-verifiable (must pass before handoff):**
1. Multi-region IaC: Helm + Terraform + scripts ready, dry-run passes
2. Marketplace UI + API + billing code: complete + tests green
3. Cross-domain DSL + demo workflow: tests green
4. Auto-onboarding wizard: code complete + tests green
5. AI-native business model: contract templates + pricing models + sales enablement + customer success charter ready
6. Continuous red-team automation: 24/7 CI cron live + manual quarterly schedule documented
7. Thought leadership content drafts: white papers, talks, OSS releases ready

**Deferred (tracked in handoff, verified post-deploy by human):**
- `[DEFERRED-INFRA]` 3+ regions provisioned and live (requires real cloud infra)
- `[DEFERRED-CONTENT]` 20+ marketplace agents fully tested production-quality
- `[DEFERRED-SALES]` 3+ paying marketplace customers; ≥10 enterprise customers; ≥3 industries
- `[DEFERRED-SALES]` ≥50% new contracts outcome-based; ≥20% revenue outcome-based
- `[DEFERRED-HUMAN]` 1 customer onboarded ≤1 week (requires real customer)
- `[DEFERRED-MARKETING]` Industry recognition: analyst mention OR award OR top conference talk
- `[DEFERRED-MARKETING]` Q4 launch event executed
- `[DEFERRED-TEMPORAL]` Production SLA ≥ 99.95% per-region, ≥ 99.99% globally (7-day rolling)
- `[DEFERRED-HUMAN]` Conference talks + white papers + OSS releases delivered (drafts ready)

**Phase exit assessment:**
- `[BLOCKING]` Final senior review: `docs/_review/casan-phase-4-final-review.md` with 0 P0/P1 findings (P2 acceptable)
- `[BLOCKING]` **CASAN final assessment: ≥ 5.0 average, ≥ 4.8 each axis** (`python scripts/casan-assess.py --target=5.0 --final`)
- `[BLOCKING]` All Phase 1-3 exit gates still green (cross-phase regression check)
- `[BLOCKING]` Cấp 5 sign-off doc ready for human approval

**Sign-off:** Khi exit criteria pass + sign-off doc approved bởi CAIXO Tập đoàn + Chairman CTTV → AgentOps được công nhận đạt **CASAN Cấp 5 (Native)**. Tổ chức đã được tái thiết kế quanh AI-native operation. Sản phẩm là marketplace + outcome-based services. Mô hình kinh doanh dựa trên kết quả khách hàng. AgentOps trở thành tài sản chiến lược vận hành cốt lõi.
