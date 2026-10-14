# Run/Orchestrate Node UX — Execution Prompt

> Auto-generated from plan: `docs/plans/run-orchestrate-node-ux.html`
> Stages: 3 (P0 → P1 → P2) | Total deliverables: 12 | Variant A (Kiro CLI + sub-agent DAG)

## TASK
Làm node React Flow ở màn **Run** (`NeonAgentNode`) và **Điều Phối** (`NeonStepNode`) tự nói được: ai / nhiệm vụ / đang chạy (đồng hồ + op i/N) / xong (kết quả) / lỗi (loại + chi tiết) — không cần click.

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT (≤5 dòng)
- FE: `services/ui/src` (React 19, @xyflow/react 12.10.2, react-intl, Tailwind v4 tokens). BE: `services/api` + `services/runtime` (Postgres-only, psycopg).
- Node Run mặc định = "Neon": `components/neon-flow/NeonAgentWorkDAG.tsx` + `NeonAgentNode.tsx`; bản "Cổ điển" = `components/RunDetail/AgentNode.tsx`.
- Dữ liệu node: BE `services/api/_runs_helpers.py` → type `services/ui/src/types/agent-work.ts`; live qua `hooks/useAgentWork.ts` (poll 5s + SSE `/api/runs/:id/events`).
- `log_json` chỉ ghi lúc step **finished** (migrations/run_steps_io_log.py) → "đang chạy op nào" cần BE SSE per-op (P1), KHÔNG suy ra ở FE.

## CONSTRAINTS (steering — bắt buộc)
- `frontend.md` P0/P1: chỉ **semantic token** (cấm raw palette `bg-green-500`…); nav qua router; data qua typed `lib/api`; a11y (`aria-label`, focus, `prefers-reduced-motion`). Pre-commit: diff-scoped `eslint --quiet` + palette net-zero + i18n `en`==`vi` balanced.
- `architecture-conformance.md`: enrichment **generic theo archetype**, KHÔNG hardcode use-case (CQT…). Không mở rộng `CAPABILITY_LABEL_VI` theo case mới.
- `teams-wizard-architecture.md` INV-2: đây là **VIEW**, KHÔNG đụng `OpChainEditorCore`/op-chain edit surface. Không fork node thứ 4 — P2 gom 1 core.
- `infrastructure.md`: BE đọc DB/registry, không file-state; migration idempotent (`IF NOT EXISTS`).
- `deploy.md`: E2E **qua kind** (`./scripts/deploy-fast.sh` trước test); KHÔNG uvicorn lẻ. Route đăng ký KHÔNG prefix `/api/`.
- File > 500 LOC phải tách; không `os.getenv` ngoài config; DRY (grep trước khi viết mới).
- KHÔNG commit/push trừ khi user yêu cầu (chỉ implement + verify).

---

## EXECUTION — 3-STAGE CHAIN

> ⚠️ Orchestrator prompt. Chạy tuần tự. Verify exit gate (chạy lệnh thật) trước khi sang stage sau.

### Stage 1 — P0 · FE-only "Run node sống & dễ đọc"
**Sub-agents**: 1 (kiro_default) — tránh clobber `NeonAgentNode.tsx` (nhiều deliverable cùng file).
- D1 Hook `hooks/useElapsed.ts` (tick 1s khi running, dừng khi terminal, format mm:ss / h:mm:ss).
- D2 `NeonAgentNode.tsx` + `neon-flow.css`: badge "ĐANG CHẠY" + spinner + elapsed; respect `prefers-reduced-motion`.
- D3 `NeonAgentNode.tsx`: dòng kết quả từ `summary` + icon output khi có `output_ref`.
- D4 `lib/runFailure.ts`: trích `mapErrorToCta`/`agentIdFromReason`/`FailureCategory` từ `pages-next/RunDetail.tsx`; RunDetail import lại (không trùng). Node failed hiện nhãn loại lỗi + lý do ngắn + "Xem chi tiết" (mở `AgentDetailPanel`).
- D5 Hover detail: `components/neon-flow/AgentHoverCard.tsx` + gắn `NodeToolbar` (isVisible theo `focusId` của `useNeonHighlight`, `className="nopan"`). Mở được bằng keyboard focus.
- D6 Tooltip tên dài (ellipsis) → full name (tái dùng `components/ui/tooltip.tsx`).

**W1 Context7**: P0 không thêm lib. Xác nhận `NodeToolbar` (đã verify trong plan §5) — nếu cần, `resolve-library-id` + `query-docs` cho `@xyflow/react` NodeToolbar trước khi code.
**W2 SDD**: ghi `docs/design/run-orchestrate-node-ux.html` (sections: Context, Requirements, Design Decisions, File Changes, Verification, Autonomous Decisions) — song song code.
**Key files to read**: `NeonAgentNode.tsx`, `NeonAgentWorkDAG.tsx`, `neon-flow/statusVisual.ts`, `neon-flow/useNeonHighlight.ts`, `neon-flow.css`, `pages-next/RunDetail.tsx` (mapErrorToCta), `types/agent-work.ts`, `lib/format.ts`, `components/ui/tooltip.tsx`, `i18n/{en,vi}.json`.

**Exit gate** (verify ALL):
- [ ] `cd services/ui && npx vitest run src/__tests__/NeonAgentWorkDAG.test.tsx src/__tests__/AgentNode.test.tsx` xanh (+ test mới cho useElapsed/runFailure).
- [ ] `npm run check:tokens` palette net-zero; `npm run lint` (≤ max-warnings) pass trên file đổi.
- [ ] i18n `en.json` == `vi.json` cân bằng key mới.
- [ ] `npx tsc -p . --noEmit` (hoặc build) không lỗi type.
- [ ] Scope: D1–D6 đều ✅ (code + test + wired).

**Handoff** → `docs/_handoff/stage-p0-done.md`: files changed, new i18n keys, props/shape mới của node, test count.

---

### Stage 2 — P1 · FE+BE "Nhiệm vụ & đang làm gì"
**Reads**: `docs/_handoff/stage-p0-done.md`.
**Assumes done**: P0 node states/elapsed/error/hover.
**Sub-agents**: 1 (kiro_default) — 1 agent sở hữu TRỌN contract BE↔FE để shape khớp.
- D7 **Verify trước**: `agent_spec` có field `mission`/`objective`? (registry `services/runtime/agents`). Nếu không → fallback (description/summary), ghi vào SDD.
- D8 BE: thêm `mission` + `planned_op_count` vào node (`_runs_helpers.py`), nullable/back-compat; cập nhật `types/agent-work.ts`.
- D9 BE: SSE per-op `agent.op.started {task_id, op_index, op_kind}` (`runtime/specs/run_agent_spec_exec.py` + route events); coalesce/throttle.
- D10 FE: dòng nhiệm vụ (clamp) + "đang chạy &lt;op&gt; (i/N)" + progress bar (`NeonAgentNode.tsx`, `useAgentWork.ts` nhận op event).
- D11 FE Điều Phối: `NeonStepNode.tsx` mission clamp 2 dòng (bỏ cắt 60), nhãn archetype chữ, hover mission đầy đủ (`NeonOrchestrationDiagram.tsx`).

**W1 Context7**: verify SSE/EventSource pattern hiện dùng (`@microsoft/fetch-event-source`) + xyflow nếu chạm.
**Exit gate**:
- [ ] `.venv/bin/python -m pytest services/tests/test_agent_work_routes.py -x` xanh + assert có `mission`/`planned_op_count`.
- [ ] FE vitest xanh; type-check pass.
- [ ] `./scripts/deploy-fast.sh api ui worker` rồi E2E synthetic (deploy.md §11.4): node hiện op i/N live qua SSE; node done hiện mission.
- [ ] **Boundary shape** (§5.3): đọc `_runs_helpers.py` (producer) ↔ `types/agent-work.ts` + `NeonAgentNode` (consumer), khớp field-by-field; trace 1 mission + 1 op event E2E.

**Handoff** → `docs/_handoff/stage-p1-done.md`: contract fields cuối, SSE event name/shape, fallback đã chọn.

---

### Stage 3 — P2 · refactor + Senior Review + Security Scan
**Reads**: `docs/_handoff/stage-p1-done.md`.
**Sub-agents**: 1 implementer (kiro_default) + 1 senior reviewer (model cao nhất).
- D12 `components/neon-flow/AgentNodeCore.tsx` presentational core; `NeonAgentNode` + `RunDetail/AgentNode` mount core (hết drift Neon vs Cổ điển); xoá trùng lặp.

**Senior Review** (spawn riêng, role senior architect, model cao nhất) — theo workflow §5:
```
TASK: Senior review + patch + scope completeness + tech freshness + boundary shape
PLAN: docs/plans/run-orchestrate-node-ux.html · SDD: docs/design/run-orchestrate-node-ux.html
FILES: tất cả file đổi qua P0–P2
REQUIRE: đọc plan, liệt kê từng deliverable D1–D12, verify code+test+wired+user-usable;
  fix trực tiếp, tag [P0]–[P3]; Context7 verify dependency chính; boundary shape API↔FE;
  chạy test sau fix → nếu đổi code thì rerun review (loop tới 0 P0–P1).
DO NOT: thêm feature ngoài plan, đổi public API signature ngoài scope.
```
**Security Scan** (spawn riêng, role security reviewer) — workflow §6: scan toàn diff P0–P2 (secrets/PII/creds), pattern + semantic, verdict BLOCKED/NEEDS_CONFIRMATION/CLEAN. **Chỉ chạy khi user yêu cầu commit** — nếu không commit, vẫn scan để báo cáo nhưng không commit.

**Exit gate**:
- [ ] Toàn bộ FE vitest + BE pytest liên quan xanh.
- [ ] Senior review verdict: 0 [P0]–[P1] còn lại; scope D1–D12 = 100%.
- [ ] Tech freshness: không deprecated API trong code mới.
- [ ] Boundary shape khớp; E2E kind pass.
- [ ] SDD `docs/design/run-orchestrate-node-ux.html` đầy đủ (không placeholder).

---

## ORCHESTRATOR INSTRUCTIONS (Variant A)
1. Đọc lại plan (W6 — stay on track).
2. Chạy Stage 1 bằng `subagent` (blocking, role kiro_default); prompt include "dùng Context7 nếu chạm lib".
3. Verify exit gate (chạy vitest/lint/tsc thật) + scope check (W3). FAIL → fix trong context, re-verify, KHÔNG skip.
4. PASS → ghi `stage-p0-done.md` → Stage 2.
5. Lặp cho Stage 2 (thêm deploy-fast + E2E kind + boundary shape).
6. Stage 3: implementer + senior review subagent (loop tới sạch) + security scan.
7. Final: verify mọi exit criteria của plan §12. KHÔNG commit trừ khi user yêu cầu.

## ERROR RECOVERY
- Sub-agent fail/partial → đọc output, thu hẹp scope, re-run.
- Test fail sau stage → fix trong stage trước khi proceed.
- Context7 unavailable → dùng version đã biết, flag "unverified" trong SDD.
- Senior review P0/P1 → fix ngay, rerun test, rerun review (loop).
- agent_spec không có mission → fallback, ghi Autonomous Decisions trong SDD (không cần re-approve).

## FINAL EXIT CRITERIA (từ plan §12)
- V1–V6 đều ship & verify; node Run tự nói được ai/nhiệm vụ/đang chạy(op i/N+đồng hồ)/xong(kết quả)/lỗi(loại+chi tiết); node Điều Phối có mission+archetype text.
- Test xanh; palette net-zero; a11y pass; SDD đầy đủ; senior review APPROVED (0 P0–P1); boundary shape khớp; E2E kind thật.
- Security scan CLEAN (chạy trước commit — chỉ commit khi user yêu cầu).
