# Op-Chain Shared Editor — DONE (Stages A0–A3)

> Plan: `docs/plans/opchain-shared-editor-2026-06-21.html` · SDD: `docs/design/opchain-shared-editor.html`
> Branch: `harden/uc10-succeed` → MR #261 → `ci` · Invariant: `.kiro/steering/teams-wizard-architecture.md` (INV-1/INV-2)

## Outcome
ONE shared **`OpChainEditorCore`** (data-agnostic Presentational) + thin Containers now power the "Các bước xử lý" op-chain edit surface across all three teams/new steps:

| Step | Container | Source / persist |
|------|-----------|------------------|
| Phân tích (intake) | `IntakeOpChainContainer` | `intake.transforms[]` · `/intake/sample-columns` · `/intake/dry-run` · `/intake/confirm` |
| Đề xuất (proposal card) | `AgentOpChainContainer` (in `AgentOperationsList`) | `agent_spec.operations[]` · `updateAgentSpec` (optimistic draft + 400ms debounce) |
| Đặc tả (spec form) | `AgentOpChainContainer` (in `AgentSpecForm`, friendly-first) | `agent_spec.operations[]` · form Save (`updateAgentSpec`) |

Shape bridging reuses the existing **`agentOpAdapter`** (`raiseOp`/`lowerVerbBack`/`applyPickerEditToLowered`/`canEditAsPicker` + new `freshSpecOp`) — round-trip byte-identity gate intact. No new endpoint; `DraftState`/agent `spec` stay the single source of truth; 5-step inheritance + resume/HYDRATE preserved.

## Commits (5, on `harden/uc10-succeed`)
- `e520b4f` A0 — extract data-agnostic `OpChainEditorCore` + `IntakeOpChainContainer` (pure refactor).
- `0ed2891` A1 — `AgentOpChainContainer` adopts the core (add/remove/reorder) + `freshSpecOp`; `AgentOpChainView` thinned.
- `c35426e` A2 — `AgentSpecForm` friendly-first (op-chain primary, technical → `agent-spec-advanced`); `AgentOperationsList` edits params for real.
- `1574865` A3 — real-UI consistency E2E + remove dead `AgentOpChainView`.
- `0de1e80` A3 review — Đề xuất optimistic draft + debounced save ([P1] fix) + regression test.

## Verification (evidence)
- `tsc --noEmit` = 0.
- Full UI vitest: **74 files / 700 tests** green — deterministic across 2 runs.
- Real-UI Playwright (`opchain-consistency`, kind): **5 passed (~3.1m)** — shared core on Đề xuất + Đặc tả, friendly-first DOM order; screenshots in `e2e/artifacts/phase3/opchain-consistency/` (gitignored).
- Token net-zero; i18n en=vi=1820 balanced (0 new keys).
- Senior review (W4): **APPROVED** — 0 P0/P1 remaining; boundary-shape OK; Context7 tech-freshness OK; teams-wizard §3 + architecture-conformance §3 = all YES.
- Security scan (W5): **CLEAN** (0 BLOCK/WARN).

## Known follow-up (deferred, non-blocking)
- **[P2] `agentOpAdapter.ts` = 603 LOC > 500 guardrail** (pre-existing 551 + 52 for `freshSpecOp`). Split deferred to avoid a circular-import risk through the safety-critical round-trip corruption guard. Recommended: extract `paramsOf`/`asRecord`/`deepEqual` to a leaf module, then move `agentSpecColumns`/`freshSpecOp`/`roundTripCheck` to a sibling (re-exported from the barrel) → ~466 LOC. Tracked here for a dedicated hygiene MR.

## Final exit criteria (plan §6) — ✅
- ✅ ONE `OpChainEditorCore` across Phân tích + Đề xuất + Đặc tả (DRY, Presentational+Container).
- ✅ Đặc tả friendly-first (op-chain primary; inputs/outputs/schema/acceptance/raw in advanced).
- ✅ Đề xuất edits op params for real (not just description).
- ✅ 5-step workflow inheritance intact (DraftState SoT; no new endpoint; resume OK).
- ✅ tsc + vitest + real-UI E2E green; senior review APPROVED; security CLEAN; SDD complete.
