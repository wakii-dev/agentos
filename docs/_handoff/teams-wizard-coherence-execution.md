# Teams/new Coherence — Execution Prompt

> Auto-generated from plan: `docs/plans/teams-wizard-coherence-2026-06-21.html`
> Stages: 6 (P0–P5) | Branch: `harden/uc10-succeed` → MR #261 → ci
> Rules: `.kiro/steering/teams-wizard-architecture.md` (INV-1/INV-2 + §3) + `architecture-conformance.md` (§3, NO per-case hardcode) + `frontend.md` + `PROMPT_TEMPLATE.md` (W1–W6) + `deploy.md` (real-UI kind).

## TASK
Hiện thực hóa kiến trúc đã cam kết (INV-1/INV-2): op-chain Phân tích **biến thành** op của agent ở Đề xuất/Đặc tả — MỘT mô hình công việc canonical, MỘT SoT đặt tên, lineage truy vết, mọi op sửa được thân thiện. Fix tại CORE, không vá.

## LOCKED DECISIONS (user 2026-06-21)
- **Q1=A + no-branch:** đầu vào chọn 1 trong 2 entry-mode (structured intake / classic analysis); **chuẩn hoá về MỘT op-chain canonical NGAY tại ingestion**; downstream MỘT flow, MỘT SoT, **CẤM `if intake else classic` rải rác**.
- **Q2=LLM:** giữ tên riêng LLM (unique theo guard R-6) + Tổ/archetype là cầu nối; Phân tích hiện Tổ/vai trò, KHÔNG bịa tên nhân viên giả.
- **Q3=Depth 2:** `conditions[]` là biểu diễn run-time DUY NHẤT cho structured filter; executor (`transform.py`) đánh giá conditions trực tiếp; bỏ chuỗi predicate dẫn xuất; raw-expr `{predicate}` là mode riêng; op predicate cũ vẫn chạy (backward-compat additive).
- **Q4=A:** thêm `provenance.intake_idx` op-level (mở op-schema additionalProperties:false + validator + TS).
- **Q5=A:** autonomous P0→P5; chỉ dừng nếu security [BLOCK].

## CONSTRAINTS (không drift)
- Generic tier ONLY (composer/synthesizer/persona_registry/agentOpAdapter/spec_workflow/op-schema/transform.py). CẤM per-case hardcode, CẤM bảng persona thứ 2, CẤM preset op-chain theo use-case, CẤM endpoint mới, CẤM surface op-chain thứ 3, CẤM trộn 2 cửa persist (`PATCH /spec` vs `/intake/confirm`).
- Round-trip gate (`agentOpAdapter` deepEqual) là FINAL AUTHORITY — mọi op editable phải round-trip identity; có test.
- Backward-compat: op/spec/golden cũ vẫn validate + chạy. Tenant không structured intake: vẫn hoạt động (chung một flow canonical).
- `.githooks/pre-commit` CLEAN mỗi commit (no `--no-verify`); W5 security-scan trước push; commit nhỏ trace về deliverable.
- Mỗi stage: W1 Context7 verify API trước khi code (no new dep — stack đã verify ở MR #261; re-verify pattern cụ thể); W2 ghi SDD song song `docs/design/teams-wizard-coherence.html`; W3 scope-check + exit gate bằng lệnh.

## STAGES

### P0 — Contracts & canonical model (foundation)
**Deliverables:** (1) op-schema: thêm optional `provenance` (object, gồm `intake_idx`) vào `operation_kinds.schema.json $defs/operation` + `validate_agent_spec` + `SpecOperation` TS; (2) filter Depth-2 schema: cho phép `transform` rule `{type:keep_rows/drop_rows, conditions[], match}` SONG SONG với `{predicate}` (cả hai hợp lệ); (3) định nghĩa "canonical op-chain" struct (1 nguồn) + ingest adapter skeleton (chưa wire); (4) naming helper `resolve_persona`-based dùng được bởi composer.
**Exit:** pytest schema/validator xanh (op cũ + op mới đều validate); tsc xanh; op predicate cũ + conditions mới đều pass schema.
**Handoff:** `docs/_handoff/coherence-p0-done.md` (shapes chốt).

### P1 — Executor Depth-2 (filter conditions native)
**Deliverables:** `transform.py` đánh giá `conditions[]` (column/op/value + mode/match) qua `_predicate`/`expr_engine`; `{predicate}` vẫn chạy (backward-compat); `_intake_filter_rules` emit `conditions` cho structured shape, `predicate` passthrough cho raw.
**Exit:** pytest operations/transform: conditions eval đúng (keep/drop, all/any, ci); predicate cũ vẫn đúng; golden filter cũ pass.
**Handoff:** `docs/_handoff/coherence-p1-done.md`.

### P2 — Canonical ingestion + distribution (no-branch) + naming + provenance
**Deliverables:** ingest adapter chuẩn hoá 2 entry-mode → canonical op-chain; `operation_synthesizer`/`spec_generator` phân phối op→agent theo role (một path), stamp `provenance.intake_idx`; `team_composer` đặt tên qua một SoT; `routes_teams` idempotency hash gộp op-chain. Fallback: không op-chain → canonical rỗng, pipeline vẫn chạy (không branch riêng).
**Exit:** pytest: structured intake → agent ops = op-chain phân phối + provenance; classic → vẫn ra đội hợp lệ qua CÙNG path; idempotency không kẹt; 0 nhánh `if intake else`.
**Handoff:** `docs/_handoff/coherence-p2-done.md`.

### P3 — FE picker coverage (round-trip) + filter conditions picker
**Deliverables:** `agentOpAdapter` raise/lower/canEdit cho merge-concat, dedupe, rename, cast, filter(conditions); mở `AGENT_EDITABLE_VERBS`+`VERB_EXPECTED_KIND`; MergePicker + FilterConditionsPicker + rule-pickers theo `pickerShared.PickerProps`; freshSpecOp cập nhật. Round-trip identity test mỗi op.
**Exit:** vitest round-trip cho từng op mới; deepEqual gate giữ; full UI suite xanh; tsc xanh.
**Handoff:** `docs/_handoff/coherence-p3-done.md`.

### P4 — Lineage + naming UI + friendly advanced
**Deliverables:** Phân tích hiện Tổ/vai trò (bỏ tên giả `PERSONA_BY_OP`); Đề xuất/Đặc tả hiện "← từ Phân tích: [op]" qua provenance; Tổ nhất quán 3 bước; `OpParamsEditor` friendly per-kind, advanced chỉ hiện khi op thật sự không picker.
**Exit:** vitest + tsc; i18n en=vi cân bằng; token net-zero; advanced co lại đúng.
**Handoff:** `docs/_handoff/coherence-p4-done.md`.

### P5 — Real-UI E2E + senior review + security + push
**Deliverables:** deploy kind; Playwright xuyên 5 bước chứng minh continuity (op Phân tích → agent op + lineage) + editability (filter/merge/… sửa được) + naming nhất quán; senior review (gồm §3 gates + boundary-shape + tech-freshness + no-branch audit); security scan; push MR #261.
**Exit:** e2e xanh; review APPROVED 0 P0/P1 + §3 YES + 0 downstream branch; security CLEAN; SDD đủ.
**Handoff:** `docs/_handoff/teams-wizard-coherence-done.md`.

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Đọc lại plan + steering (W6) trước mỗi stage.
2. Chạy mỗi stage bằng `subagent` (blocking, model cao nhất); prompt PHẢI nhắc: locked decisions (Q1 no-branch, Q3 Depth2, Q2 LLM+Tổ, Q4 provenance), generic-tier only, round-trip gate, backward-compat, Context7 verify.
3. Verify exit gate BẰNG LỆNH + scope check (W3) + §3 gate. PASS → handoff → stage sau. FAIL → fix in-context, KHÔNG skip.
4. BE stages (P0–P2) chạy pytest trên PG harness; FE stages (P3–P4) tsc + vitest; P5 real-UI kind.
5. P5 kết: senior review (W4, audit no-branch + §3) + security scan (W5) trước push.

## FINAL EXIT CRITERIA (= plan §9)
- Op-chain Phân tích chảy thành agent ops (lineage truy vết); tên/Tổ nhất quán 3 bước (một SoT).
- Mọi op thông dụng sửa được thân thiện; advanced chỉ cho op hiếm + đã friendly.
- MỘT flow canonical downstream, KHÔNG rẽ nhánh entry-mode; filter Depth-2 (conditions native, no predicate duality); backward-compat giữ.
- 0 per-case hardcode; 0 endpoint mới; round-trip gate giữ.
- tsc + pytest + vitest + real-UI E2E xanh; senior review APPROVED; security CLEAN; SDD `docs/design/teams-wizard-coherence.html` đủ.

---

## P2 DECISION ADDENDUM — Option A (user 2026-06-21): unify on ONE op→agent composer

Investigation refined the premise: the two entry-modes are TWO FULL composition mechanisms (structured intake `build_from_mapped` = op→agent role-named via `resolve_persona`, converging into `team_proposal` that `/propose` short-circuits to via `proposal_input_hash`; classic `propose_team`+`synthesize_operations` = LLM-named multi-op agents). User chose **A (full unify, dứt điểm)**. P2 is split:

**P2a — unified composer + structured + harden convergence:**
- Generalize the deterministic op→agent builder (`build_from_mapped`'s transform/source/report builders) into ONE entry `compose_team_from_canonical(chain: CanonicalOpChain, sources, deliverables, gates, *, tenant, name) -> team_proposal+graph`: op-derived agents, `resolve_persona` role names (one SoT), each op stamped `provenance.{intake_idx,entry_mode}`.
- Structured intake produces its `CanonicalOpChain` (via `intake_transforms_to_chain`) + sources/deliverables → calls it.
- **Harden convergence:** the op-derived team is AUTHORITATIVE — `/propose` must NEVER overwrite it with an LLM team (mark team source=intake-built; short-circuit robust regardless of hash drift — fixes the reported overwrite symptom).
- Exit: pytest — structured → op-derived role-named agents + provenance on each transform op; `/propose` after intake-confirm returns the SAME team even on hash drift; existing intake goldens pass.

**P2b — classic onto the same composer + retire propose+synthesize:**
- Classic `analysis` → `CanonicalOpChain` (`analysis_to_chain`) + sources (`analysis.data_sources`) + deliverables + gates (`analysis.human_gates`) → SAME `compose_team_from_canonical`.
- Retire `propose_team`+`synthesize_operations` for the data-team (keep LLM only if an analysis-understanding gap genuinely needs it). idempotency hash includes the canonical chain.
- Update classic goldens to the unified op-derived role-named shape (the new CORRECT behavior).
- Exit: pytest — classic → op-derived role-named team via the SAME path; grep proves ONE composer (0 `if intake else classic` downstream); classic goldens updated+green; structured unchanged; full BE suite green.
