---
inclusion: always
---

# Architecture Conformance — No Per-Case Hardcode (frt-aix-bo)

> **↑ Application của north-star `harness-first.md`** (Harness / AI Agent OS) — "no per-case hardcode" chính là quy tắc *fix ở generic-tier của component harness*. Map việc vào 1 trong 7 component + sửa ở tầng đó TRƯỚC khi áp rule dưới.

> **Hard rule** — trọng số ngang `security-precommit.md`. Loaded mỗi session.
> Chạy **Conformance gate (§3)** TRƯỚC khi build một capability cho use case VÀ trước khi tuyên bố done.
> Per-case hardcode / architecture violation = **BLOCK**: fix ở **generic tier**, không bao giờ ship.
>
> **Sự cố gốc:** 2026-06-20 — agent hardcode một bộ "đối-soát CQT" (`build_reconciliation_spec` + extractor + confirm-bridge + FE preset), tối ưu cho "golden 10108/1 xanh", **đi vòng** cơ chế tự-dựng-team tổng quát và phá mô hình persona–archetype–team. Đây là biến thể KIẾN-TRÚC của anti-pattern "làm-cho-chạy".

## 1. Invariant — đây là PLATFORM tổng quát, KHÔNG phải tool cho 1 use case

1. User mang **use case của chính họ** (quy trình họ làm hằng ngày).
2. Hệ thống **tự dựng team**: chọn **archetype** (taxonomy 13 loại), khởi tạo **persona** (mỗi agent = 1 persona kế thừa 1 archetype, làm **đúng 1 việc**), và **wire** thành workflow DAG.
3. User **review + sửa từng agent** qua **form Đặc tả** (per-agent edit form) cho khớp ý định — đề xuất tự động là ĐIỂM KHỞI ĐẦU, không phải đáp án cuối.
4. **Dry-run** verify (golden-gate / R-10 bắt output sai, fail-loud); **activate** + run.

> Use case (CQT đối-soát, bank recon, cash/e-wallet, …) là **TEST CASE** validate hệ thống tổng quát. Hệ thống **KHÔNG BAO GIỜ** được build cho một use case cụ thể. Use case không chạy được qua flow tổng quát = **GENERIC GAP**, fix ở generic tier với use case làm test.

## 2. Anti-pattern CẤM (BLOCK — không bao giờ làm)

- ❌ **Per-case composer/builder** hardcode chain của 1 use case (`build_<usecase>_spec`, `<usecase>_chain.py`).
- ❌ **Per-case extractor/recognizer** ("if intent == <usecase> then build the <usecase> chain").
- ❌ **Bridge/override** đi vòng pipeline tổng quát để ép một output cụ thể.
- ❌ **Mega-agent** làm nhiều việc (vi phạm persona = 1 archetype = 1 job).
- ❌ **Per-case FE preset** hardcode op-chain shape của 1 use case.
- ❌ **Tối ưu cho một metric đo được** (golden/test xanh, "make it run") bằng cách hardcode đáp án thay vì để hệ thống TỔNG QUÁT sinh ra nó. Xanh là **cần, KHÔNG đủ** — cấu trúc phải conform.
- ❌ Đặt tên file/function **production** theo use case (`reconciliation_*`, `tax_*`) cho composition logic. Tên use-case chỉ dành cho **test/fixture**.

## 3. Conformance gate (YES tất cả; bất kỳ NO → STOP, fix ở generic tier)

1. Capability có đi qua **pipeline tổng quát** (analyze → composer hợp nhất → per-agent ops → wire DAG → form Đặc tả → dry-run → activate), KHÔNG qua file per-case?
2. Output có là **team of persona** (mỗi cái 1 archetype, 1 job) khớp shape `builtin_usecase*_team` — không mega-agent, không hardcoded chain?
3. File/function tôi thêm có tên theo use case — nó là **TEST/fixture**, không phải production composition?
4. User đạt correctness bằng **sửa team đề xuất** (per-agent edit form + golden-gate), KHÔNG bằng code tôi hardcode đáp án?
5. Tôi đã **so cấu trúc** output với canonical references (§4) trước khi tuyên bố done?
6. Use case fail → tôi fix **generic tier** (composer/synth/ops/edit-form) với use case làm test, KHÔNG thêm shortcut per-case?

## 4. Canonical references (phải KHỚP code — verify trước khi sửa · cập nhật 2026-06-22 sau coherence P0–P7)

- **Archetype taxonomy:** `services/runtime/agents/__init__.py` (13 archetype → 4 family) + `services/runtime/agent_types`.
- **Team shape mẫu:** `services/runtime/ai/builtin_usecase*_team.py` — mỗi agent = persona (`An …`) + 1 archetype + 1 job, wire bằng `source:"agent"` edges. ĐÂY là cấu trúc auto-build phải sinh ra.
- **Composer HỢP NHẤT (ONE op→agent path):** `services/runtime/ai/_agent_factory.py::op_to_agent` — wrapper DUY NHẤT biến 1 op → spec+node cho **CẢ HAI** lane.
  - *Classic lane:* `team_compose.compose_team_from_analysis` build + consume `work_chain.CanonicalOpChain`, mỗi op → `op_to_agent`. `team_composer.propose_team` nay là **thin shim** gọi `compose_team_from_analysis` (LLM decomposition + random-naming đã retire — coherence P2b).
  - *Intake lane:* `intake_builder.build_from_mapped` → cùng `op_to_agent` (qua `_intake_build_transforms`).
  - *Param synthesis (classic ops):* `operation_synthesizer.synthesize_op_params` / `_synth_params`. *DAG wiring:* `spec_workflow.build_workflow_definition`.
  - ⚠️ **KHÔNG mở rộng** đường thứ hai `spec_generator.generate_agent_specs` (LLM free-decompose) — chỉ còn sót ở `/propose` cached-spec heal (`services/api/routes_teams_propose.py`) cho case *cards-without-specs*; nếu chạm phải, **route lại qua `op_to_agent`**, đừng thêm nhánh.
- **Form Đặc tả (per-agent edit form):** `services/ui/src/components/builder/AgentSpecForm.tsx` + `AgentOpChainContainer.tsx`, mount shared core `services/ui/src/pages-next/teamCreation/OpChainEditorCore.tsx` qua adapter `components/builder/agentOpAdapter.ts`. *(`AgentOpChainView.tsx` đã bị xóa — đừng tham chiếu.)* Chi tiết invariant edit-surface ở `teams-wizard-architecture.md` (INV-2).
- **Verify tổng quát:** golden-gate / R-10 expected-diff (`_intake_golden`) — silent-wrong guard. GIỮ generic, không per-case.

## 5. Khi nghi ngờ — hỏi, đừng đoán

Nếu chỗ đặt generic chưa rõ, **HỎI human** (rẻ hơn một lần redo sai kiến trúc). Nêu kiến trúc tôi tin là đúng và confirm trước khi build. Một *feature* goal được approve **KHÔNG override** các *architecture* invariant — feature xanh trên kiến trúc hardcode là defect, không phải done.
