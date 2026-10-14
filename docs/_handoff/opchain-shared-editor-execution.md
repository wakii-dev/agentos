# OpChain shared editor (Phương án A) — Execution Prompt

> Auto-generated from plan: `docs/plans/opchain-shared-editor-2026-06-21.html`
> Stages: 4 (A0–A3) | Goal: ONE shared "Các bước xử lý" editor (`OpChainEditorCore`, Presentational+Container) used across Phân tích → Đề xuất → Đặc tả; 5 steps stay ONE workflow with step-by-step inheritance via `DraftState` SoT.
> Rules: `.kiro/steering/teams-wizard-architecture.md` (INV-1/INV-2 + gate §3) + `architecture-conformance.md` + `frontend.md` (token/routing/data-fetch) + `PROMPT_TEMPLATE.md` (W1–W6) + `workflow.md` + `deploy.md` (kind real-UI).

## TASK
Tách phần UI thuần của `OpChainEditor` thành component **data-agnostic** `OpChainEditorCore`, dùng chung qua 2 Container (`IntakeOpChainContainer`, `AgentOpChainContainer`) ở cả 3 bước Phân tích/Đề xuất/Đặc tả. Đặc tả: op-chain lên phần chính, kỹ thuật xuống "nâng cao". KHÔNG phá workflow SoT, KHÔNG thêm endpoint mới.

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`  (branch `harden/uc10-succeed`, MR #261 → ci)

## CONTEXT (≤5 dòng)
- `DraftState` (draftReducer.ts) = SoT workflow: `analysis → agents+graph → graph → trial → activation`, kế thừa step-by-step, persist + HYDRATE. KHÔNG thêm state song song.
- Op-chain 2 hình dạng: intake `transforms[]` (1 chuỗi, trước dựng đội) vs agent `agent_spec.operations[]` (sau dựng đội). Core phải data-agnostic.
- Shape-adapter chung đã có: `agentOpAdapter.ts` (raiseOp/lowerVerbBack/canEditAsPicker, deepEqual round-trip là chốt). Pickers: `OpChainPickers*.tsx`.
- Endpoints sẵn có (tái dùng, không đẻ mới): `/intake/sample-columns`, `/intake/dry-run`, `/intake/confirm`, `updateAgentSpec` (PATCH agent spec), `/trial` (Mode A sample dry-run).
- Đặc tả advanced disclosure đã có: `<details data-testid="agent-spec-advanced">` trong `AgentSpecForm.tsx`.

## CONSTRAINTS (bắt buộc — không drift)
- **CONFORMANCE GATE (`teams-wizard-architecture.md §3` + `architecture-conformance.md §3`) — chạy ĐẦU mỗi stage + TRƯỚC khi done.** Per-step op editor riêng / state song song / decouple step / technical-first form / endpoint mới = **BLOCK**.
- **Một core duy nhất** (`OpChainEditorCore`) + Container mỏng; **tái dùng `agentOpAdapter`**; KHÔNG fork picker/logic per-step.
- DraftState là writer DUY NHẤT cho dữ liệu workflow; thay đổi phải chảy forward (reducer action) để bước sau kế thừa; resume/HYDRATE phải còn chạy.
- FE rules (`frontend.md`): semantic token (no raw Tailwind palette), `useNavigate` (no `window.location`), data qua `lib/api.js` + TanStack Query, a11y (htmlFor/aria-label, focus-trap). Token **net-zero**.
- File < 500 LOC (tách core/container để đạt). Tên file/biến tiếng Anh; UI copy tiếng Việt.
- Verify cuối là **real-UI Playwright trên kind** (`deploy.md §11`); redeploy trước test.
- Commit nhỏ, `.githooks/pre-commit` CLEAN (no `--no-verify`); W5 security-scan trước push; MR → ci.

## EXECUTION — 4-STAGE CHAIN
> ⚠️ Orchestrator prompt. Mỗi stage = 1 `subagent` DAG blocking (Variant A). Mỗi sub-agent: chạy CONFORMANCE GATE §3 trước; W1 Context7 (React 19 / TanStack Query 5 / react-intl 7 — verify component+hook pattern mới nhất, không deprecated); W2 ghi SDD song song tại `docs/design/opchain-shared-editor.html`. Verify exit gate BẰNG LỆNH (W3) trước khi sang stage sau.

---

### Stage A0 — Tách core (refactor thuần, intake giữ nguyên hành vi)
**Sub-agents:** 1 (FE)
- Agent: Rút phần UI thuần của `OpChainEditor.tsx` thành `OpChainEditorCore.tsx` (props: `operations, columns, onChange, onDryRun?, onDetectColumns?, readOnly?` — KHÔNG gọi `/intake/*` bên trong; dùng `agentOpAdapter` + `OpChainPickers*` + `AddOpControl` + move/remove/reorder). Tạo `IntakeOpChainContainer.tsx` nối core vào `intake.transforms` + `/intake/sample-columns` + `/intake/dry-run` + `/intake/confirm` (bê nguyên hành vi intake hiện tại). `IntakePanel`/`OpChainEditor` callsite dùng container.

**Conformance (§3):** core data-agnostic; 0 fork logic; intake behavior BẰNG trước (refactor thuần).
**SDD:** tạo `docs/design/opchain-shared-editor.html` (Context + Stage A0).
**Key files:** `pages-next/teamCreation/OpChainEditor.tsx`, `IntakePanel.tsx`, `opChainHelpers.ts`, `OpChainPickers*.tsx`, `agentOpAdapter.ts`.
**Exit gate (verify ALL bằng lệnh):**
- [ ] `cd services/ui && npx tsc --noEmit` xanh.
- [ ] `npx vitest run src/__tests__/OpChainEditor.test.tsx src/components/builder/agentOpAdapter.test.ts` xanh (0 đổi hành vi intake).
- [ ] `wc -l` mỗi file mới ≤ 500.
- [ ] Token net-zero: `git diff --stat` không thêm raw Tailwind palette (`grep -nE "(bg|text|border|ring|from|to|via)-(red|green|blue|gray|slate|amber|emerald)-[0-9]" <changed>` = 0).
**Handoff:** `docs/_handoff/opchain-shared-stage-a0-done.md` (core props chốt + container wiring + test count).

---

### Stage A1 — AgentOpChainContainer (op-chain theo agent dùng core)
**Reads:** `stage-a0-done.md`. **Assumes done:** core + intake container.
**Sub-agents:** 1 (FE)
- Agent: Tạo `AgentOpChainContainer.tsx` nối core vào `agent_spec.operations` (đọc cột từ spec.inputs/mẫu; lưu qua `api.updateAgentSpec` → dispatch `RELOAD`; dry-run qua `api.trial` Mode A). Nâng `AgentOpChainView` (Stage 3 cũ) lên đủ add/remove/reorder bằng cách render core (bỏ phần chỉ-pickers cũ nếu trùng). Round-trip-safe (deepEqual).

**W1 Context7:** React 19 controlled-component + TanStack Query mutation pattern. **Conformance:** cùng core, không fork.
**Key files:** `components/builder/AgentOpChainView.tsx`, `lib/api.ts` (updateAgentSpec/trial — chỉ đọc), `draftReducer.ts` (RELOAD — chỉ đọc), `agentOpAdapter.ts`.
**Exit gate:**
- [ ] `npx tsc --noEmit` xanh.
- [ ] vitest mới `AgentOpChainContainer`/`AgentOpChainView`: mọi op-kind (merge/transform/derive/aggregate/reconcile/report/fetch) render editable-or-advanced; add/remove/reorder hoạt động; round-trip identity giữ.
- [ ] Lưu gọi đúng `updateAgentSpec` (mock) + dispatch RELOAD; KHÔNG endpoint mới.
**Handoff:** `docs/_handoff/opchain-shared-stage-a1-done.md`.

---

### Stage A2 — Đặc tả + Đề xuất dùng core (consistency)
**Reads:** `stage-a1-done.md`.
**Sub-agents:** 1 (FE)
- Agent: `AgentSpecForm.tsx` — đưa `AgentOpChainContainer` lên làm phần CHÍNH ("Các bước xử lý"); dồn inputs/outputs/schema/acceptance/raw vào `<details data-testid="agent-spec-advanced">`. `AgentOperationsList.tsx` (card Đề xuất) — mở `AgentOpChainContainer` (cùng core) để sửa THỰC SỰ (không chỉ mô tả); giữ describeOp cho dòng tóm tắt.

**W1 Context7:** react-intl 7 message pattern (nếu thêm key). **Conformance:** Đặc tả friendly-first; Đề xuất sửa được param; cùng core.
**Key files:** `components/builder/AgentSpecForm.tsx`, `AgentProfilePanel.tsx`, `pages-next/teamCreation/AgentOperationsList.tsx`, i18n `en.json`/`vi.json`.
**Exit gate:**
- [ ] `npx tsc --noEmit` xanh; vitest `AgentSpecForm` + `AgentProfilePanel` + `AgentOperationsList` xanh.
- [ ] Đặc tả: op-chain core là phần chính (test query thấy core trước advanced); inputs/outputs trong `agent-spec-advanced`.
- [ ] i18n en+vi cân bằng key (no missing); token net-zero.
**Handoff:** `docs/_handoff/opchain-shared-stage-a2-done.md`.

---

### Stage A3 — Real-UI E2E + Senior Review + Security + push
**Reads:** tất cả handoff trước.
**Orchestrator tự lái, rồi spawn review + scan:**
1. `./scripts/deploy-fast.sh api ui` + verify pods Ready + routing 200 + module import OK.
2. **Playwright real-UI trên kind** (finance.lead): `/teams/new` → analyze → (Phân tích) sửa op-chain → Đề xuất: mở card agent → sửa op qua core → Đặc tả: op-chain là phần chính, sửa được, kỹ thuật ẩn trong nâng cao. Screenshot mỗi màn + MỞ ảnh xác nhận tính nhất quán 3 màn. Cập nhật/ą thêm spec ở `services/ui/e2e/` (vd mở rộng `uc10-faf001.create-run` hoặc thêm `teams-opchain-consistency.spec.ts`).
3. Bug nào lộ → patch ở **tầng core/container/SoT** (gate §3, KHÔNG per-step fork) → redeploy → re-run → loop. Same blocker ≥3× distinct → ghi evidence + cách unblock + dừng lane đó.

**Senior Review (W4 — spawn 1 sub-agent, model cao nhất):** review toàn bộ thay đổi + plan; correctness, **boundary-shape** (core props ↔ container ↔ agentOpAdapter ↔ BE spec), tech-freshness (Context7), scope, **VÀ gate `teams-wizard-architecture.md §3` + `architecture-conformance.md §3`** (verify 1 core dùng chung, DraftState SoT, kế thừa step-by-step, friendly-first, 0 endpoint mới, 0 state song song). Fix [P0]–[P3]; rerun test + real-UI; loop tới 0 P0/P1.
**Security Scan (W5):** scan full diff (secrets/PII/internal-infra; screenshot real-data gitignored) — BLOCK on any finding.

**Exit gate (FINAL):**
- [ ] Real-UI: cùng "Các bước xử lý" core hiện + sửa được ở Phân tích + Đề xuất + Đặc tả; Đặc tả friendly-first; workflow kế thừa step-by-step (resume OK).
- [ ] tsc + toàn bộ vitest liên quan xanh; real-UI spec xanh.
- [ ] Senior review APPROVED (0 P0/P1; gate §3 = YES); security CLEAN; SDD đủ tại `docs/design/opchain-shared-editor.html`.
- [ ] MR → ci; cluster phục hồi (stop pf nếu mở; clean tmp).
**Handoff:** `docs/_handoff/opchain-shared-done.md`.

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Đọc lại plan + `teams-wizard-architecture.md` (W6 + gate).
2. Chạy Stage A0 bằng `subagent` (blocking, model cao nhất). Prompt sub-agent PHẢI có: "Chạy gate §3 trước; một core data-agnostic dùng chung + Container; tái dùng agentOpAdapter; DraftState là SoT, kế thừa step-by-step; KHÔNG per-step editor/endpoint/state mới; token net-zero; Context7 verify React19/TanStack5."
3. Verify exit gate BẰNG LỆNH + gate §3 + scope check (W3). PASS → handoff → stage sau. FAIL → fix in-context, re-verify, KHÔNG skip.
4. Stage A3 là loop: deploy → real-UI → bug → patch tầng core/SoT (§3) → redeploy → re-run.
5. Stage A3 kết thúc bằng senior review (W4, verify §3) + security scan (W5) trước push.

## ERROR RECOVERY
- Core khó tách khỏi intake → A0 refactor THUẦN trước (test chốt 0-đổi-hành-vi), tổng quát hoá sau.
- Cần dry-run per-agent mà không có endpoint → dùng `/trial` Mode A; KHÔNG đẻ endpoint.
- Cám dỗ "viết editor riêng cho bước này cho nhanh" → tái phạm INV-2; STOP, dùng core.
- File phình > 500 LOC → tách core/container/helpers.
- Context gần limit → ghi progress vào handoff + resume point, tiếp tục.

## FINAL EXIT CRITERIA (source of truth = plan §6)
- [ ] MỘT `OpChainEditorCore` dùng chung ở Phân tích + Đề xuất + Đặc tả (Presentational+Container, DRY).
- [ ] Đặc tả gọn (op-chain chính; kỹ thuật ở "nâng cao"); Đề xuất sửa được param thực sự.
- [ ] Workflow 5-bước kế thừa step-by-step nguyên vẹn (DraftState SoT; 0 endpoint mới; resume OK).
- [ ] tsc + vitest + real-UI E2E xanh; senior review APPROVED; security CLEAN; SDD đủ; MR → ci.
- [ ] Conformance gate `teams-wizard-architecture.md §3` = YES toàn bộ.
