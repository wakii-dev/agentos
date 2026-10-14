# AI Agentic (Claude) Integration — Execution Prompt

> Auto-generated from plan: `docs/plans/ai-agentic-llm-integration-plan.html`
> Supplementary: `docs/design/platform-domain-pack-extensibility-concept.html`
> Stages: 6 | Total deliverables: 19 (D0.0–D0.5, D1.1–D1.3, D2.0–D2.5, D3.1–D3.6)

## TASK
Implement AI Agentic (Claude) integration cho AgentOps: từ nền tảng dùng chung (llm_service, redactor, audit, eval) đến runtime narratives (R4/R5/R6), Builder Copilot (R1/R2/R3), và Agent authoring + lifecycle copilot (R8–R13). Tuân thủ platform constraint gates C1–C10 và milestone M1 (synthetic demo) → M2 (production).

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT (≤ 5 dòng)
- Claude API đã wire 1 chỗ (`mapping_agent.py`); pattern "AI gợi ý → human confirm → fallback → audit" đã có.
- 2 format DSL không tương thích (graph vs runtime) — cần bridge layer (D2.0) trước Builder Copilot.
- Tenant hiện single hard-code; M2 cần Keycloak-based tenant resolver. M1 chạy synthetic-only.
- Platform extensibility: core ngang + domain pack dọc; finance = domain pack #0 (MVP); redaction/fact-pack/eval là per-domain × per-feature.
- External dependency: `agent_types` registry (plan `template-rules-dsl-plan.html`) phải stable trước Phase 2/3.

## CONSTRAINTS
- PostgreSQL only (no SQLite). Schema changes via idempotent migrations.
- FE: semantic tokens only (no raw Tailwind palette), `useNavigate()` for routing, TanStack Query for data fetching.
- Redact-before-send bắt buộc. Finance: mask identity (tên/MST/số HĐ), giữ amount đã de-identify.
- AI chỉ đề xuất; không tự publish/approve/execute. Human-in-loop enforce bằng code.
- Model IDs pinned: `claude-haiku-4-5-20251001` (nhẹ), `claude-sonnet-4-6` (NL→DSL), `claude-opus-4-7` (nếu sonnet không đủ).
- Prompt cache chỉ bao static blocks đã duyệt; dynamic content nằm ngoài cache boundary.
- Structured Outputs (grammar-enforced) cho R1/R2 — DSL/config hợp lệ by-construction.
- Fact-pack grounding: LLM chỉ verbalize facts tất định; validator reject amount/rank không grounded.
- OTel GenAI semantic conventions cho audit schema.
- Per-domain × per-feature RedactionPolicy; domain pack mới phải đăng ký policy riêng.
- Backward compat: test cũ vẫn pass sau refactor.

## EXECUTION — 6-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Phase 0A — LLM Service Foundation (D0.1 + D0.2)
**Sub-agents**: 2 parallel
- Agent 1 (backend): D0.1 — Tạo `services/runtime/ai/llm_service.py`: shared Claude client + retry + prompt-cache (static blocks only) + model router (haiku/sonnet/opus cascade) + health-check + circuit-breaker. Refactor `mapping_agent.py` để consume service mới.
- Agent 2 (backend): D0.2 — Tạo `Redactor` + `RedactionPolicy(domain, feature)` registry + finance policy (mask identity, giữ amount de-identified cho R4/R5/R6, mask sample values cho R2). Presidio NER defense-in-depth layer. Un-redact round-trip + leftover-token validation.

**Context7 validation** (mỗi agent tự chạy trước khi code):
- `resolve-library-id` + `query-docs` cho: `anthropic` Python SDK (latest API, structured outputs, prompt caching, tool use), `presidio-analyzer`/`presidio-anonymizer`
- Verify latest API, không dùng deprecated patterns
- Ghi kết quả vào SDD

**SDD**: Ghi design decisions vào `docs/design/ai-agentic-llm-integration-sdd.html` (song song với code)

**Key files to read** (agent tự đọc, không paste vào prompt):
- `services/runtime/agents/mapping_agent.py` — Claude integration hiện tại
- `services/runtime/agents/router.py:69-100` — health-check + fallback chain
- `services/runtime/preview.py` — heuristic fallback
- `docs/plans/ai-agentic-llm-integration-plan.html` §3.1, §3.2, §7 (ADOPT-NOW items)
- `docs/design/platform-domain-pack-extensibility-concept.html` §4 (redaction per-domain)

**Exit gate** (verify ALL trước khi sang stage sau):
- [ ] `services/runtime/ai/llm_service.py` exists với client/retry/cache/router/health-check
- [ ] `services/runtime/ai/redactor.py` exists với RedactionPolicy registry + finance policy
- [ ] `mapping_agent.py` refactored để consume `llm_service` — test cũ pass
- [ ] Unit test: monkeypatched Claude (không hit API thật) — retry, fallback, model routing
- [ ] Unit test: finance identity fixture (tên/MST/số HĐ) không leak ở outbound payload
- [ ] Unit test: R2 sample values bị mask; R4/R5/R6 giữ amount đã de-identify
- [ ] Unit test: thiếu/unknown domain policy → fail closed
- [ ] Unit test: cache breakpoint chỉ bao static blocks, dynamic content ngoài boundary
- [ ] All tests pass (`pytest services/runtime/`)
- [ ] Scope completeness: mọi deliverable của stage = ✅ (code + test + wired)

**Handoff**: Ghi vào `docs/_handoff/ai-llm-stage-1-done.md`:
- Files created/modified (list paths)
- API contracts: llm_service interface, RedactionPolicy interface
- Context7 versions verified
- Test count after stage

---

### Stage 2: Phase 0B — Audit + Eval + Tenant Foundation (D0.3 + D0.4 slice + D0.0 slice)
**Reads**: `docs/_handoff/ai-llm-stage-1-done.md`
**Assumes done** (không re-implement):
- `llm_service.py` với client/retry/cache/router
- `Redactor` + finance policy

**Sub-agents**: 2 parallel
- Agent 1 (backend): D0.3 — Audit + observability wiring: ADR chọn mở rộng `agent_invocations` hay tạo `ai_invocations`; migration script; mỗi LLM call ghi tenant/domain/actor/feature/model/tokens/latency/fallback/redaction/idempotency. OTel GenAI semantic conventions. Wire vào `llm_service`.
- Agent 2 (backend): D0.4 slice — Eval harness framework: golden set runner nhận domain namespace; finance corpus slice cho fact-pack grounding (R4/R5); atomic-claim verifier (FinGround-style); CI-runnable. + D0.0 slice: dataset gate cho M1 (AI chỉ chạy trên synthetic data khi flag ON; server-side enforce).

**Context7 validation**:
- `resolve-library-id` + `query-docs` cho: `opentelemetry` Python SDK (GenAI semantic conventions), `psycopg` (migration patterns)
- Verify OTel GenAI conventions schema (experimental — pin version)

**SDD**: Ghi vào `docs/design/ai-agentic-llm-integration-sdd.html`

**Key files to read**:
- `services/runtime/store.py` hoặc DB migration files — schema hiện tại
- `services/api/app.py` — API structure
- `docs/plans/ai-agentic-llm-integration-plan.html` §4.0 (MVP boundary), D0.3, D0.4, N6

**Exit gate**:
- [ ] Migration script tạo audit table (idempotent, `IF NOT EXISTS`)
- [ ] Mỗi `llm_service` call tự ghi audit record (test verify)
- [ ] Eval harness runner chạy được với fixture → output accuracy/grounding-violation rate
- [ ] Dataset gate: khi feature flag OFF, AI endpoints reject non-synthetic data (test verify)
- [ ] OTel trace attributes conform GenAI semantic conventions
- [ ] All tests pass
- [ ] Scope completeness: D0.3 + D0.4 slice + D0.0 slice = ✅

**Handoff**: `docs/_handoff/ai-llm-stage-2-done.md`

---

### Stage 3: Phase 1 — Runtime Narratives / Quick Wins (D1.1 + D1.2 + D1.3)
**Reads**: `docs/_handoff/ai-llm-stage-2-done.md`
**Assumes done**:
- `llm_service` + `Redactor` + audit wiring + eval harness + dataset gate

**Sub-agents**: 2 parallel
- Agent 1 (backend): D1.1 (R4) + D1.2 (R5) — Fact-pack builder cho detect/reconcile steps; hook sau step completion; Claude verbalize từ fact-pack; atomic-claim validator reject amount/rank không grounded; fallback = deterministic fact summary. Idempotency via `idempotency_keys` table.
- Agent 2 (backend + FE): D1.3 (R6) — Approval assistant: fact-pack builder cho approval context; grounded summary trong approval inbox UI; trust signals; không đổi luồng quyết định.

**Context7 validation**:
- `resolve-library-id` + `query-docs` cho: `anthropic` (structured outputs / tool use for fact-pack grounding), `react` (TanStack Query patterns for FE)
- Verify structured output grammar-enforced API

**SDD**: Ghi vào `docs/design/ai-agentic-llm-integration-sdd.html`

**Key files to read**:
- `services/runtime/dsl.py` — WorkflowDefinition / WorkflowStep
- `services/runtime/executor.py` — step execution hooks
- `services/ui/src/pages-next/` — RunDetail, approval UI
- `docs/plans/ai-agentic-llm-integration-plan.html` §3.2.1 (fact-pack schema `finance_narrative.v1`)

**Exit gate**:
- [ ] Run có anomaly → grounded narrative tiếng Việt trong RunDetail (synthetic data)
- [ ] Executive summary đính kèm artifacts cùng fact-pack hash
- [ ] Approval gate hiện grounded summary + trust signals
- [ ] Validator reject narrative có amount/rank/category không nằm trong facts
- [ ] Fallback deterministic khi Claude unavailable (monkeypatch 503)
- [ ] Idempotency: retry cùng (run_id, step_id) trả cached result
- [ ] Eval harness: grounding-violation rate = 0 trên golden fixtures
- [ ] All tests pass
- [ ] **M1 Internal Demo ready**: R4/R5 chạy được trên synthetic data

**Handoff**: `docs/_handoff/ai-llm-stage-3-done.md`

---

### Stage 4: Phase 2A — DSL Bridge + NL→Workflow API (D2.0 + D2.1 + D2.5)
**Reads**: `docs/_handoff/ai-llm-stage-3-done.md`
**Assumes done**:
- Full Phase 0 + Phase 1
**HARD GATE**: C4 (agent_types registry stable) + C5 (graph↔runtime bridge) phải pass. Nếu `services/runtime/agent_types/` chưa merged/stable → STOP, báo user.

**Sub-agents**: 2 parallel
- Agent 1 (backend): D2.0 — Graph DSL ↔ runtime DSL bridge: runtime `steps[]+config` → graph `nodes[]+node.data` và ngược; per-node validate `node.data` theo agent-types schema; round-trip test.
- Agent 2 (backend): D2.1 + D2.5 — API `POST /api/ai/draft-workflow` (tool-schema từ agent-types, structured output grammar-enforced, validate loop qua D2.0 bridge) + `POST /api/ai/explain-validation` (bọc `/validate` error qua llm_service). Prompt-injection guard (tách user input khỏi system prompt; force `requires_approval=true` + `dry_run_default=true` server-side). Server RBAC (C6).

**Context7 validation**:
- `resolve-library-id` + `query-docs` cho: `anthropic` (tool use + structured outputs), `jsonschema` (validation)
- Verify tool-use API shape cho agent-types schema

**SDD**: Ghi vào `docs/design/ai-agentic-llm-integration-sdd.html`

**Key files to read**:
- `services/runtime/agent_types/__init__.py` — 9 agent-type config schemas
- `services/runtime/dsl.py` — runtime DSL
- `services/api/builder_dsl.py` — graph DSL validate
- `services/ui/src/lib/dsl-serializer.ts` — FE deserialize
- `templates/_schema/workflow-dsl.v1.json` — graph schema

**Exit gate**:
- [ ] Round-trip test: runtime step ⇄ graph node không mất field
- [ ] Config rác bị reject với json_path lỗi rõ ràng (per-node validate)
- [ ] Prompt VN → DSL hợp lệ (cả graph- & runtime-shape) — 3+ prompt mẫu pass
- [ ] Injection-attempt mẫu bị chặn (force approval/dry_run server-side)
- [ ] Unauthorized call → 403 (server RBAC test)
- [ ] Validation error → diễn giải tiếng Việt + fix đề xuất; degrade về raw error
- [ ] All tests pass
- [ ] Scope completeness: D2.0 + D2.1 + D2.5 = ✅

**Handoff**: `docs/_handoff/ai-llm-stage-4-done.md`

---

### Stage 5: Phase 2B — Builder Copilot FE + Auto-config (D2.2 + D2.3 + D2.4)
**Reads**: `docs/_handoff/ai-llm-stage-4-done.md`
**Assumes done**:
- D2.0 bridge + D2.1 API + D2.5 explain

**Sub-agents**: 2 parallel
- Agent 1 (frontend): D2.2 — Builder Copilot panel: prompt box → call `/api/ai/draft-workflow` → đổ canvas + badge `_ai_generated`; i18n; loading/error states; degrade khi AI off.
- Agent 2 (backend + FE): D2.3 + D2.4 — API `POST /api/ai/suggest-config` (Redactor cho sample, bounded header+sample, structured output) + Inspector "Gợi ý config" UI (nút gợi ý điền form, user accept/sửa từng field). Server RBAC.

**Context7 validation**:
- `resolve-library-id` + `query-docs` cho: `react` (hooks, state), `@tanstack/react-query` (mutation patterns), `react-router-dom` (navigation)
- Verify TanStack Query mutation + SSE/streaming patterns nếu dùng

**SDD**: Ghi vào `docs/design/ai-agentic-llm-integration-sdd.html`

**Key files to read**:
- `services/ui/src/pages-next/Builder.tsx` — Builder canvas
- `services/ui/src/lib/api.js` — API client
- `services/ui/src/i18n/` — i18n files
- `docs/conventions/frontend-architecture.md` — FE rules

**Exit gate**:
- [ ] User gõ mô tả VN → thấy nodes trên canvas + badge "do AI đề xuất"
- [ ] Sửa được nodes; save như draft thường
- [ ] Upload sample → config đề xuất hiển thị trong inspector form
- [ ] User accept/sửa từng field config
- [ ] i18n đầy đủ (vi + en)
- [ ] AI off → core Builder UX intact (degrade graceful)
- [ ] Server RBAC: unauthorized → 403
- [ ] All tests pass (backend + FE)
- [ ] Scope completeness: D2.2 + D2.3 + D2.4 = ✅

**Handoff**: `docs/_handoff/ai-llm-stage-5-done.md`

---

### Stage 6: Consolidation + Senior Review + Security Scan
**Reads**: `docs/_handoff/ai-llm-stage-5-done.md`
**Assumes done**: All D0.x + D1.x + D2.x

**Sub-agents**: 1 consolidation + 1 senior reviewer

**Consolidation agent** (kiro_default):
1. Đọc plan document — liệt kê TỪNG deliverable D0.0–D2.5
2. Verify từng item: code exists, wired, test passes, user-facing behavior works
3. Run full test suite (`pytest` + FE tests)
4. Fix any remaining gaps
5. Verify M1 demo path: R4/R5 trên synthetic data chạy end-to-end
6. Verify Phase 2 path: NL→canvas→validate→save draft chạy end-to-end

**Senior Review** (bắt buộc — spawn riêng 1 sub-agent):
```
TASK: Senior review + patch + scope completeness + technology freshness
ROLE: Senior architect / code reviewer
FILES TO REVIEW: [all files changed across ALL stages — from handoff files]
PLAN DOCUMENT: docs/plans/ai-agentic-llm-integration-plan.html
SUPPLEMENTARY: docs/design/platform-domain-pack-extensibility-concept.html
SDD: docs/design/ai-agentic-llm-integration-sdd.html
WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo
CONTEXT: Implemented Phase 0 (llm_service, redactor, audit, eval, dataset gate) + Phase 1 (R4/R5/R6 runtime narratives) + Phase 2 (DSL bridge, NL→workflow, auto-config, Builder Copilot UI)
REQUIREMENTS:
1. Read PLAN DOCUMENT — list every deliverable/exit criteria for D0.0–D2.5
2. Read platform-domain-pack-extensibility-concept — verify redaction/fact-pack contracts are per-domain extensible
3. Read all changed files across all stages
4. For each deliverable: verify code exists, is wired, has test, user can use it
5. Verify platform constraint compliance:
   - Redaction per-domain × per-feature (not hardcoded finance-only)
   - Fact-pack framework accepts domain namespace
   - Eval harness accepts domain parameter
   - Audit schema has tenant/domain dimensions
   - Dataset gate enforces synthetic-only for M1
6. Identify bugs, edge cases, cross-platform issues, missing error handling
7. Fix each issue directly. Tag severity [P0]–[P3]
8. If scope gaps: implement missing pieces or report SCOPE GAP clearly
9. Use Context7 (resolve-library-id + query-docs) to verify each major dependency:
   - anthropic SDK: latest stable? structured outputs API current?
   - presidio: version latest?
   - opentelemetry GenAI conventions: pinned version correct?
   - If outdated: patch to latest API or flag for upgrade
10. Run tests after fixes. If code changed → rerun review (loop until no [P0]–[P1] remain)
11. Report: scope checklist (✅/❌ per deliverable), tech freshness table, issues+severity, fixes, test results
DO NOT: Add features beyond plan scope (no D3.x Phase 3), refactor beyond scope, change public API signatures
```

**Security Scan** (bắt buộc trước commit):
- Scan toàn bộ diff (all stages combined) cho secrets/PII/credentials
- Pattern-based (regex: AKIA*, ghp_*, sk-*, -----BEGIN PRIVATE KEY-----, high-entropy strings) + semantic-based (variable names password/secret/token/api_key assigned literal)
- Đặc biệt kiểm tra: Anthropic API key không hardcode, test fixtures không chứa real PII
- [BLOCK] → không commit, báo user. [WARN] → confirm. [INFO] → proceed

**Exit gate**:
- [ ] All D0.1–D2.5 deliverables verified ✅ (scope checklist 100%)
- [ ] M1 demo path works: synthetic run → R4/R5 narrative → RunDetail hiển thị
- [ ] Phase 2 path works: NL prompt → canvas nodes → validate → save draft
- [ ] All tests pass after senior review patches
- [ ] Senior review: 0 P0–P1 findings remaining
- [ ] Tech freshness: no deprecated APIs in new code
- [ ] Security scan: CLEAN or NEEDS_CONFIRMATION (no BLOCK)
- [ ] SDD complete at `docs/design/ai-agentic-llm-integration-sdd.html`
- [ ] Platform extensibility: redaction/fact-pack/eval contracts are domain-agnostic frameworks (finance is just first consumer)

---

## ORCHESTRATOR INSTRUCTIONS
1. **Đọc lại plan document** trước khi bắt đầu (W6 — stay on track)
2. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
   - Sub-agent prompt PHẢI include: "Dùng Context7 (resolve-library-id + query-docs) verify dependencies trước khi code"
3. Verify exit gate (chạy test/grep/build) + scope completeness check (W3)
4. PASS → ghi handoff file → proceed Stage 2
5. FAIL → fix trong context, re-verify, KHÔNG skip
6. Lặp cho đến hết stages
7. **HARD GATE trước Stage 4**: verify C4 (agent_types merged + stable). Nếu chưa → STOP, báo user: "C4 dependency chưa pass. Phase 2 bị chặn cho tới khi `services/runtime/agent_types/` stable."
8. Stage 6: senior review sub-agent (W4) + security scan (W5) trước commit

## ERROR RECOVERY
- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed
- Context7 unavailable → proceed with best-known version, flag in SDD as "unverified"
- Senior review finds P0/P1 → fix immediately, rerun tests, rerun review (loop)
- C4 gate fail → STOP Phase 2+, continue M1 demo path (Stage 1–3 independent)

## PHASE 3 (DEFERRED — separate execution prompt khi C4+C7+C8+C9 pass)
Phase 3 (D3.1–D3.6: Agent authoring, lifecycle copilot, Human Agent Type, BRD intake) cần:
- C4: agent_types registry stable ✓ (gate cho Stage 4 đã check)
- C7: Agent identity + tool gateway + control plane (D0.5 ADR chốt)
- C8: `human` Agent Type contract stable
- C9: Lifecycle product surfaces stable (clone/edit/version, test-run, schedule/retry)
- C10: Eval harness full (NL→DSL + Agent draft + BRD intake golden sets)

Khi các gates pass → tạo execution prompt riêng cho Phase 3 (D3.1–D3.6) + Phase 4 (D4.1–D4.2).

## FINAL EXIT CRITERIA (from plan — M1 + Phase 2)
- [ ] Privacy (N1): test chặn leak — fixture PII giả, assert outbound không khớp giá trị thật
- [ ] Prompt cache boundary (N4): request fixture chứng minh cache chỉ chạm static prefix
- [ ] Fallback (N2): monkeypatch Claude 503 → mọi feature degrade, không crash
- [ ] NL→DSL (N5): corpus prompt → 100% output hợp lệ schema hoặc bị reject sạch
- [ ] Human-in-loop (N3): assert không có code path nào AI publish/approve/execute trực tiếp
- [ ] Financial grounding (R4/R5/R6): fact-pack fixture → validator reject narrative không grounded
- [ ] Tenant isolation: dataset gate enforce synthetic-only cho M1
- [ ] Eval harness: golden set CI pass; grounding-violation rate = 0

**Workflow gates (bắt buộc):**
- [ ] SDD exists at `docs/design/ai-agentic-llm-integration-sdd.html` — complete, not placeholder
- [ ] Context7 tech freshness verified — no deprecated APIs in new code
- [ ] Senior review verdict: APPROVED (0 P0–P1, scope 100%)
- [ ] Security scan: CLEAN (no [BLOCK] findings in final diff)
- [ ] All tests pass after senior review patches
- [ ] Platform extensibility verified: redaction/fact-pack/eval are domain-agnostic frameworks per `platform-domain-pack-extensibility-concept.html`
