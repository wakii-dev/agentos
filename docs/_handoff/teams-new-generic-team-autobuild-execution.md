# Teams/new — đối-soát qua hệ thống TỔNG QUÁT (gỡ hardcode) — Execution Prompt

> Auto-generated from plan: `docs/plans/teams-new-generic-team-autobuild-2026-06-20.html`
> Stages: 5 | Goal: teams/new dựng đối-soát BI↔CQT **qua luồng tự-dựng-team TỔNG QUÁT** (LLM propose persona từ archetype → user sửa qua Đặc tả → dry-run → activate), **KHÔNG hardcode per-case**. CQT golden 10108/1 chỉ là **test**.
> Rules: `.kiro/steering/architecture-conformance.md` (anti-hardcode gate §3) + `PROMPT_TEMPLATE.md` (W1–W6) + `workflow.md` + `infrastructure.md` (PG-only) + `deploy.md` (kind real-UI) + `frontend.md`.

## TASK
Gỡ toàn bộ phần hardcode CQT (`reconciliation_chain`/`extractor`/`_intake_reconciliation_bridge`/FE preset) và làm cho **tầng generic** (`team_composer.propose_team` → `operation_synthesizer` → `spec_workflow.build_workflow_definition` → form Đặc tả `AgentSpecForm`/`AgentOpChainView` → golden-gate R-10) **tự dựng team-persona đúng** cho lớp UC "đối-soát đa nguồn". User sửa team auto-propose qua Đặc tả → dry-run khớp golden → activate. CQT FAF001 (10108/1) = test case validate hệ thống tổng quát.

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`  (branch `harden/uc10-succeed`, MR #261 → `ci`)

## CONTEXT (≤5 dòng)
- Tầng generic ĐÃ CÓ: `team_composer` (decompose UC → personas/archetypes/edges) + `operation_synthesizer` (per-agent ops theo archetype) + `spec_workflow` (wire DAG) + Đặc tả edit form + golden-gate R-10. Bản trước hardcode CQT đi vòng qua nó → SAI kiến trúc.
- Mô hình đúng: persona kế thừa archetype, **mỗi agent 1 việc**; auto-propose là điểm bắt đầu, user sửa qua Đặc tả; golden-gate chặn silent-wrong. UC = test (xem `architecture-conformance.md §1`).
- GIỮ phần generic đã làm (golden-gate, RC-6 `_teams_trial_binding`, row-cap dry-run, column-gate `intake_column_thread`, reconcile-picker editable, crash-fix acceptance_criteria). GỠ phần per-case.
- Real data: `docs/requirements/af/fptshop/cqt/{bi_faf001_17052026.csv, cqt_hddt_0..2, cqt_mtt_0..2}.xlsx`; golden `DS_HD_Lech.xlsx`. PG: pf 5433 → `tmp/.test_pg_url`. Cluster kind `https://agentops.test`, finance.lead/demo.

## CONSTRAINTS (bắt buộc — không drift)
- **CONFORMANCE GATE (`architecture-conformance.md §3`) — chạy ĐẦU mỗi stage + TRƯỚC khi done.** Per-case hardcode / mega-agent / bypass-pipeline = **BLOCK**. Production composition KHÔNG được đặt tên theo use-case (`reconciliation_*`, `tax_*`); tên use-case chỉ ở test/fixture.
- **Sửa ở TẦNG GENERIC** (`team_composer`/`operation_synthesizer`/`spec_workflow`/base ops/edit-form), với CQT là test. KHÔNG nhồi 10108/1 vào composer. Nếu UC fail qua luồng generic → đó là GAP generic, vá generic.
- **GIỮ NGUYÊN**: `services/runtime/operations/*` (primitive), `services/domain/tax_reconciliation/*` + `templates/finance.tax_reconciliation.v2.json` (golden measure), golden-gate, RC-6, row-cap, column-gate, đặc tả edit forms.
- PG-only (psycopg, no SQLite); no `os.environ` ngoài `services/api/config.py`; file <500 LOC; tên file/biến **tiếng Anh chuẩn** (chỉ data-contract/output cols + UI copy + intent regex được tiếng Việt).
- Verify cuối là **real-UI Playwright trên kind** (`deploy.md §11`) — như end-user. Redeploy trước test.
- Commit nhỏ, `.githooks/pre-commit` CLEAN (no `--no-verify`); W5 security-scan trước push; MR → ci.

## EXECUTION — 5-STAGE CHAIN
> ⚠️ Orchestrator prompt. Mỗi stage = 1 `subagent` DAG blocking (Variant A). Mỗi sub-agent: chạy CONFORMANCE GATE §3 trước; W1 Context7 (nếu đụng lib); W2 ghi SDD song song tại `docs/design/teams-new-generic-team-autobuild.html`. Verify exit gate BẰNG LỆNH (W3) trước khi sang stage sau.

---

### Stage 0 — Cleanup: gỡ hardcode, giữ generic
**Sub-agents:** 1
- Agent (runtime+FE): GỠ `services/runtime/ai/reconciliation_chain.py`, `reconciliation_extractor.py`, `services/api/_intake_reconciliation_bridge.py` + đoạn wiring bridge trong `routes_intake.confirm_intake`; FE `services/ui/src/lib/reconciliationPreset.ts`, `pages-next/teamCreation/ReconciliationPreset.tsx`, hook `<ReconciliationPreset>` trong `OpChainEditor.tsx`, i18n keys `team_creation.intake.reconciliation.*`; test gắn riêng: `test_composable_reconciliation_chain.py`, `test_composable_reconciliation_extractor.py`, `reconciliationPreset.test.tsx`, `uc10-faf001.reconciliation-composable.create-run.spec.ts`. **GIỮ** phần generic (golden-gate `_intake_golden`/`_intake_definition`, RC-6 `_teams_trial_binding`, row-cap `_intake_dry_run*`, column-gate `intake_column_check`/`intake_column_thread`, đặc tả `agentOpAdapter`/`OpChainPickers` reconcile-picker, crash-fix `AgentIOFlow`/`AgentSpecForm`).

**Conformance (§3):** sau cleanup, KHÔNG còn production composition đặt tên use-case.
**SDD:** tạo `docs/design/teams-new-generic-team-autobuild.html` (Context + Stage-0 section).
**Key files:** `services/api/routes_intake.py` (gỡ bridge call), `services/ui/src/pages-next/teamCreation/OpChainEditor.tsx` (gỡ hook).
**Exit gate (verify ALL bằng lệnh):**
- [ ] `grep -rinE "reconciliation_chain|reconciliation_extractor|_intake_reconciliation_bridge|build_reconciliation_spec|build_reconciliation_definition" services --include=*.py | grep -v "/tests/"` = 0.
- [ ] `grep -rinE "reconciliationPreset|ReconciliationPreset" services/ui/src` = 0.
- [ ] Không import treo: `AGENTOPS_TEST_PG_URL=… pytest services/tests/test_intake_extractor.py test_routes_intake.py test_intake_dry_run_gate.py test_rc6_recording_bind_trial.py test_intake_column_check.py -p no:cacheprovider -o addopts='' -q` xanh; FE `npx tsc --noEmit` + `npx vitest run src/__tests__/OpChainEditor.test.tsx src/components/builder/agentOpAdapter.test.ts` xanh.
- [ ] Scope: 4 hardcode artifact đã gỡ; phần generic còn nguyên.
**Handoff:** `docs/_handoff/generic-autobuild-stage-0-done.md` (đã gỡ gì, giữ gì, suite xanh).

---

### Stage 1 — Soi auto-build thật (tìm gap)
**Reads:** `generic-autobuild-stage-0-done.md`. **Assumes done:** hardcode đã gỡ.
**Sub-agents:** 1
- Agent (runtime/AI): viết PG test chạy mô tả CQT qua luồng THẬT `propose_team` (mock + nếu được, real-LLM path) → `operation_synthesizer` per-agent → `spec_workflow.build_workflow_definition` → ghi lại team tự dựng (agents, archetype, ops, edges). Assert luồng generic dựng **team multi-agent** cho mô tả CQT. Liệt kê GAP (op/shape per-agent nào chưa đủ để — sau khi user sửa — ra 10108/1).

**Conformance (§3):** output là team persona (mỗi agent 1 archetype), không mega-agent.
**Key files:** `services/runtime/ai/team_composer.py`, `team_composer_mock.py`, `operation_synthesizer.py`, `spec_workflow.py`; tham chiếu `builtin_usecase1_team.py` (khuôn đúng).
**Exit gate:**
- [ ] PG test: `propose_team(analysis_CQT)` → team ≥4 persona, archetype hợp lệ (∈ 13-type), graph nối đúng; `operation_synthesizer` ra op cho từng agent.
- [ ] Handoff liệt kê GAP cụ thể (vs khuôn `builtin_usecase*_team` + vs chuỗi cần để ra 10108/1 sau sửa).
**Handoff:** `docs/_handoff/generic-autobuild-stage-1-done.md` (team auto-build + gap list).

---

### Stage 2 — Vá tầng generic (không hardcode)
**Reads:** `stage-1-done.md`. **Assumes done:** gap đã rõ.
**Sub-agents:** ≤2 parallel
- Agent A (`team_composer`): cải tiến prompt/mock để decompose UC đa-nguồn → đúng persona-team (prep mỗi nguồn / reconcile / report), generic (lợi mọi UC, không nhánh `if CQT`).
- Agent B (`operation_synthesizer`): cải tiến op-synthesis theo archetype (reconcile/transform/aggregate/derive) cho lớp đa-nguồn — scaffold hợp lý user sửa được. Generic.

**W1 Context7:** nếu đụng LLM/prompt lib. **Conformance (§3):** so cấu trúc với `builtin_usecase*_team` — phải khớp.
**Exit gate:**
- [ ] Auto-build cho mô tả CQT ra team đúng khuôn builtin (persona-1-việc, archetype hợp lệ, edges nối); conformance §3 = YES toàn bộ.
- [ ] Test generic (PG) xanh; KHÔNG có file/hàm composition đặt tên CQT.
**Handoff:** `docs/_handoff/generic-autobuild-stage-2-done.md`.

---

### Stage 3 — Form Đặc tả đủ cho mọi op-kind
**Reads:** `stage-2-done.md`.
**Sub-agents:** 1 (FE)
- Agent (FE): đảm bảo mỗi op-kind synthesizer sinh ra (merge / transform[rename·normalize·filter] / derive_column[MAP·Phan_loai] / aggregate / reconcile[key·compare·tolerance — đã có] / report[columns]) **sửa được trong Đặc tả** (`AgentOpChainView`/`agentOpAdapter` picker round-trip-safe) hoặc fallback advanced raw editor rõ ràng. Bổ sung picker coverage còn thiếu (round-trip-safe), token-clean.

**W1 Context7:** React. **Conformance:** chỉ generic op-kind, không picker per-case.
**Exit gate:**
- [ ] vitest: với team đối-soát, mỗi op render form sửa được (hoặc advanced) trong Đặc tả; round-trip identity giữ; `npx tsc --noEmit` xanh; token net-zero.
**Handoff:** `docs/_handoff/generic-autobuild-stage-3-done.md`.

---

### Stage 4 — Test UC10 real-UI + patch-generic + Senior Review + Security
**Reads:** tất cả handoff trước.
**Orchestrator tự lái (loop), rồi spawn review + scan:**
1. `./scripts/deploy-fast.sh --helm api ui` + rollout (pick `:dev`). Verify pods Ready + routing 200.
2. **Playwright E2E UC10 trên UI thật** (finance.lead, end-user) qua luồng TỔNG QUÁT: `/teams/new` → mô tả UC10 FAF001 đối-soát → team **tự dựng** → **user sửa qua Đặc tả từng agent** (script hóa: điền đúng cột/khóa/tolerance/MAP) → dry-run = **10108/1** (golden-gate) → activate → run. Spec ở `services/ui/e2e/usecases/`. Screenshot mỗi màn + MỞ ảnh xác nhận.
3. Cập nhật spec canonical `uc10-faf001.create-run.spec.ts`: phản ánh luồng generic giờ tới được 10108/1 qua sửa-tay (không còn coi "generic ≠ golden" là terminal chấp nhận).
4. **Bug nào lộ ra → patch ĐÚNG architecture (`§3`): tầng generic, KHÔNG hardcode** → redeploy → re-run → loop tới xanh. Same blocker ≥3× distinct attempts → ghi rõ (evidence + cách unblock) + dừng lane đó; còn lại tiếp tới xanh.

**Senior Review (W4 — spawn 1 sub-agent, opus):** review toàn bộ thay đổi + plan; correctness, boundary-shape, fail-loud, tech-freshness (Context7), scope, **VÀ conformance gate `§3` (verify 0 hardcode mới, team-of-personas, qua pipeline generic)**. Fix [P0]–[P3]; rerun test + real-run; loop tới 0 P0/P1.
**Security Scan (W5):** scan full diff (secrets/PII/internal-infra/real-data screenshots gitignored) — BLOCK on any finding.

**Exit gate (FINAL):**
- [ ] Real-UI UC10: luồng generic → team tự dựng → sửa qua Đặc tả → dry-run **10108/1** → activate → run terminal đúng (verify run-detail + `GET /api/runs/{id}` + artifact + screenshots).
- [ ] Mọi bug patch ở **tầng generic** (conformance §3 = YES; 0 hardcode mới; 0 file composition tên-use-case trong production).
- [ ] Spec uc10 canonical xanh; test generic (PG) + FE vitest xanh.
- [ ] Senior review APPROVED (0 P0/P1, conformance YES); security CLEAN; SDD đủ; push MR → ci.
- [ ] Cluster phục hồi (revert env tạm; stop port-forward; clean tmp).
**Handoff:** `docs/_handoff/generic-autobuild-done.md`.

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Đọc lại plan (`docs/plans/teams-new-generic-team-autobuild-2026-06-20.html`) + `architecture-conformance.md` (W6 + gate).
2. Chạy Stage 0 bằng `subagent` (blocking, opus). Prompt sub-agent PHẢI có: "Chạy conformance gate §3 trước; sửa ở tầng generic; KHÔNG per-case hardcode; PG-only; tên tiếng Anh; golden-gate fail-loud."
3. Verify exit gate BẰNG LỆNH + conformance §3 + scope check (W3). PASS → handoff → stage sau. FAIL → fix in-context, re-verify, KHÔNG skip.
4. Stage 4 là loop: deploy → real-UI Playwright UC10 → bug → patch tầng generic (§3) → redeploy → re-run. Tới gate hoặc ghi blocker.
5. Stage 4 kết thúc bằng senior review (W4, verify §3) + security scan (W5) trước push.

## ERROR RECOVERY
- Auto-build chưa ra team đúng → KHÔNG hardcode; vá `team_composer`/`operation_synthesizer` (generic), CQT là test.
- Dry-run chưa 10108/1 sau sửa-tay → kiểm form Đặc tả đủ cột/khóa/tolerance/MAP chưa; thiếu picker → bổ sung (Stage 3), KHÔNG nhồi đáp án.
- Cám dỗ "tạo lại file reconciliation_* cho nhanh" → đó là tái phạm; STOP, vá generic.
- Context gần limit → ghi progress vào handoff + resume point, tiếp tục.

## FINAL EXIT CRITERIA (source of truth = plan §6 + §7)
- [ ] CQT đối-soát đi qua **luồng tự-dựng tổng quát** (không hardcode); user sửa team auto-propose qua **form Đặc tả từng agent** → dry-run **10108/1** → activate. Golden-gate chặn silent-wrong.
- [ ] **Playwright E2E UC10 trên UI THẬT chạy lại xanh** qua luồng tổng quát (mô tả → tự dựng → sửa Đặc tả → 10108/1 → activate → run); mọi bug patch **đúng architecture** (tầng generic, 0 hardcode mới).
- [ ] **Không còn file composition đặt tên theo use-case** trong production; vá generic lợi cho mọi UC đa-nguồn (chứng minh bằng 1 mô tả đối-soát khác — tier-2).
- [ ] **Conformance gate `architecture-conformance.md §3` = YES toàn bộ.**
- [ ] SDD đủ tại `docs/design/teams-new-generic-team-autobuild.html`; Context7 tech-freshness OK; senior review APPROVED; security CLEAN; MR → ci; cluster phục hồi.
