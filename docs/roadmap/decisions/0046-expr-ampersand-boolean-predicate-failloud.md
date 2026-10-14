# ADR-0046 — Excel `&` dùng trực tiếp làm boolean predicate phải fail-loud

**Status:** Accepted
**Date:** 2026-08-17 · **Approved:** 2026-08-24
**Decider:** KhoiPD (B — Builder) · ✅ approved 2026-08-24
**Author (M — Maker):** dieppnn@fpt.com
**Approver (A):** KhoiPD · ✅ ký 2026-08-24 (item #10 `stakeholder_approval_obtained` đóng → gate L3 mở)
**BMAD Delegation Level:** **L3** (đổi deterministic validation, ảnh hưởng hành vi agent/workflow khi predicate/guard chứa `&`)
**Affected pillars / streams:** Pillar 04 (BE platform) — Harness component **Validation** (`services/runtime/specs/`)
**Trả nợ:** `docs/techdebt/TECHDEBT.md` → **TD-0159** (P3, api, Open — nhóm "cần B quyết design")

---

## Context

Trong DSL biểu thức của harness, `&` được cố ý map sang **Excel string-concat** (`_excel_concat`
ở `services/runtime/specs/expr_engine.py`), đúng cho derive kiểu `MAP = AF & B` — cột report/đối-soát
là text/code, không phải bit flag, và extractor copy công thức BRD verbatim.

Vấn đề (TD-0159, phát hiện khi review MR !410): nếu LLM/người viết `a & b` với **ý boolean-AND**
trong một **predicate** (guard, row-filter, acceptance criterion), kết quả là **chuỗi nối** — thường
truthy — nên predicate ra **sai im lặng, không lỗi**. Đây là **silent-wrong ở boundary Validation**,
vi phạm nguyên tắc harness fail-loud (`harness-first.md §1.2`, `§2`). Độ tin cậy phải đến từ
Validation deterministic, không từ kỳ vọng "LLM viết đúng `and`".

TD-0159 được ledger park ở nhóm **"cần B quyết định rồi mới code"** + fix note ghi *"cần quyết design"*
→ ADR này codify quyết định để B ký trước khi merge.

## Decision

Trong ngữ cảnh **boolean/predicate**, `&` dùng **trực tiếp làm truthiness** MUST **fail-loud**
(`ExprSyntaxError`), thay vì nối chuỗi rồi ép truthy.

- **Predicate** (guard step, row-mask filter, acceptance criterion, predicate ở save-time spec
  validation) đi qua `check_bool_expr`; nếu `&` (hoặc `&` lồng trong `and`/`or`/`not`/`if-else`)
  feed truthiness trực tiếp → raise `ExprSyntaxError("operator '&' is Excel text concatenation,
  not boolean AND; use 'and' or compare the concatenated value explicitly")`.
- **Value / derive expression** (`/derivations/*/expr`, rule `value`, `.../expr`) — `&` **GIỮ NGUYÊN**
  là Excel concat. Không đổi. `strict_vocabulary` scope giữ **y hệt trước TD-0159**.
- **Escape hatch (được phép, không bị chặn):** so sánh kết quả concat — `(a & b) == expected` — hoặc
  ép tường minh — `bool(a & b)`. Đây là cách chủ đích để dùng concat trong ngữ cảnh boolean.
### Control barrier fail-CLOSED trên guard không-đánh-giá-được (đã implement)

**CONTROL barrier (`governance_gate` / `approval`) MUST fail-CLOSED khi guard KHÔNG đánh giá được.**
Phân biệt 3 trạng thái verdict, KHÔNG gộp "false" với "lỗi":

- guard **cleanly false** → **skip** (giữ nguyên — đây là fix MR-H: gate không escalate trên clean
  run `total_flagged==0`);
- guard **cleanly true** → **enforce** (escalate/deny per policy);
- guard **UNEVALUABLE** (invalid / eval error, gồm `a & b` predicate concat) → **enforce / require
  human** — KHÔNG bao giờ skip. Silently disable một control trên guard hỏng là silent-wrong mà
  deny-by-default cấm.

> **Lý do đổi:** trước đây cả 2 engine gộp "false" và "lỗi" vào `default=False` → guard hỏng →
> gate **skip** (fail-OPEN — âm thầm tắt chốt kiểm soát). Nay tách bằng verdict 3 trạng thái.

**Thiết kế sandbox-safe (quan trọng):** verdict tính qua `eval_guard_tristate` trả **giá trị**
`True|False|None` (`None` = unevaluable), **KHÔNG raise** qua ranh giới Temporal workflow sandbox
(exception băng qua sandbox có thể fail workflow-task do class bị re-import khác identity). Evaluator
`expr_engine` được **bind ở module-load của `guard.py`** (dưới `imports_passed_through`), tránh
runtime-import bị sandbox chặn ("Cannot access os.path from inside a workflow").

**Replay determinism:** nhánh Temporal gate sau `workflow.patched("barrier-guard-failclosed-v1")` —
run đang chạy (recorded trước deploy) giữ verdict fail-open cũ (deterministic replay); run MỚI dùng
fail-closed. Dev engine không có ràng buộc replay nên áp thẳng. Parity 2 engine verify bằng test.

## Consequences

### Positive
- Đóng silent-wrong ở tầng Validation (harness fail-loud) — dứt điểm generic-tier, không per-case.
- Hướng người dùng viết boolean đúng nghĩa (`and`) hoặc so sánh tường minh.
- Save-time reject sớm (spec validation) thay vì để predicate sai chạy tới runtime.

### Negative
- **Breaking (có chủ đích):** predicate/guard đang lưu dùng `a & b` như boolean sẽ đổi hành vi
  (save-reject / guard→False→skip / row-mask fail-loud). Grep `config/flows` + `templates` = **0 match**
  nên rủi ro config ~0; spec đã activate trong DB không enumerate được ở host — cần lưu ý khi deploy
  (nhưng đó vốn là hành vi sai, đổi = cải thiện).

### Neutral
- `evaluate_bool` giờ luôn chạy `check_bool_expr` trước — chi phí parse thêm 1 lần; `row_mask` đã tối
  ưu bằng validate-once up-front thay vì per-row.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Giữ nguyên (concat truthy) | Chính là silent-wrong của TD-0159 — vi phạm harness fail-loud |
| A2 | "Sửa prompt cho LLM viết `and`" | Anti-pattern `harness-first §2` — perfect-the-LLM, unwinnable loop; reliability phải từ Validation |
| A3 | Tự động coi `&` trong predicate là boolean-AND | Nhập nhằng ngữ nghĩa với concat; im lặng đổi ý người viết → nguồn bug mới |

## Implementation Tasks

### Backend — predicate concat gate (`&` fail-loud)
- `specs/expr_language.py` — `has_ambiguous_concat_truthiness()` (AST walk: `BitAnd`/`BoolOp`/`Not`/`IfExp`).
- `specs/expr_engine.py` — `check_bool_expr()`; `evaluate_bool()` gọi `check_bool_expr` trước.
- `specs/validator.py` — `_expr_errors` phân luồng value-expr (`check_expr`) vs predicate (`check_bool_expr`); giữ `strict_vocabulary` scope cũ.
- `operations/_predicate.py` — `row_mask` validate-once up-front + `evaluate` per-row.
- `ai/activate_flow.py` — `_invalid_guards` dùng `check_bool_expr`.

### Backend — control-barrier fail-CLOSED (guard unevaluable → enforce)
- `specs/guard.py` — `eval_guard_tristate()` (verdict `True|False|None`, không raise); bind
  `evaluate_bool`/`ExprError` ở **module-load** (sandbox-safe, thay lazy import).
- `runtime/executor.py` — `_guard_verdict()` (pre-pass `_resolve_value` + tri-state);
  `_governance_gate_skips()` = "skip chỉ khi verdict is False"; wire vào nhánh governance_gate.
- `runtime/executor_governance.py` — `handle_approval` auto-skip **chỉ** khi `_guard_verdict is False`.
- `runtime/workflow.py` — `_guard_verdict()` (Temporal); nhánh `approval` + `governance_gate`
  fail-closed sau `workflow.patched("barrier-guard-failclosed-v1")` (replay-safe).

### Tests
- Concat gate: `test_expr_engine.py`, `test_agent_spec_validator.py`, `test_conditions_vectorised_parity.py`, `test_guard_evaluator_parity.py`, `test_acceptance_trial.py` — fail-loud + escape-hatch + value-concat regression. **177 passed PG thật**; detector 2 chiều (neuter gate → 7 đỏ, restore → xanh).
- Fail-closed barrier: `test_guard_evaluator_parity.py` (tri-state unit: clean bool vs `None`); `test_temporal_governance_gate.py` (dev + Temporal + parity: unevaluable guard ENFORCES, clean-false SKIPS) — **16 passed**; regression consumers (executor/DAG/HITL/pre-action/cross-domain) **89 passed, 1 skipped**.

### Documentation
- ADR này. Ledger `TD-0159` → Done (đóng cùng MR !417).

## Responsible AI Checklist (L3 — bắt buộc trước prod)

> Theo `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001), validate bởi
> `services/runtime/ai/responsible_ai_check.py`. M (Maker) pre-fill evidence kỹ thuật;
> **A (Approver) xác nhận + ký item #10 trước merge**. Item nào `⬜` = chờ human.

| # | Item | Status | Evidence / ghi chú |
|---|------|--------|--------------------|
| 1 | `data_privacy_verified` | ✅ | Không đụng redaction/PII path. Guard log dùng `%r` của expr + lý do lỗi — KHÔNG in giá trị cell/secret (verified: `guard(tristate)` warning chỉ log expr string + exception message). |
| 2 | `security_threats_assessed` | ✅ | Chính là **security hardening**: đóng silent control-bypass (guard hỏng → trước fail-open skip, nay fail-closed enforce). OWASP Agentic "excessive agency / improper output handling" giảm; không mở bề mặt injection mới (không eval input mới). |
| 3 | `human_oversight_defined` | ✅ | **Tăng** oversight: guard unevaluable ở `governance_gate`/`approval` → require-human (escalate), không auto-skip. Delegation L3 giữ nguyên; escalation path = approval gate hiện có. |
| 4 | `bias_fairness_evaluated` | ✅ (N/A-preserved) | Thay đổi thuần logic biểu thức deterministic + guard verdict; không đụng decision model/LLM output, không thêm logic phân biệt theo thuộc tính. |
| 5 | `transparency_documented` | ✅ | ADR-0046 document decision + design. Audit: skip/enforce có log (`step_finished skipped` / escalate audit event). |
| 6 | `error_handling_tested` | ✅ | Trọng tâm change. Concat gate fail-loud + detector 2 chiều (neuter→7 đỏ, restore→xanh). Fail-closed: tri-state `None` → enforce; sandbox-safe (không raise qua boundary). Parity dev↔Temporal verify (16 passed). Fallback deterministic giữ (clean-false vẫn skip). |
| 7 | `performance_baselined` | ✅ | Không thêm LLM call/cost. `row_mask` đổi sang validate-once-then-loop (khử regression per-row); guard thêm 1 check tĩnh O(1) đã cache (`lru_cache` `has_ambiguous_concat_truthiness`, maxsize=1024). Hot-path frame rỗng short-circuit. |
| 8 | `data_quality_validated` | ✅ (N/A) | Không đổi input data source / 6 Data Standards; chỉ đổi cách diễn giải operator trong expr. |
| 9 | `rollback_plan_ready` | ✅ | `git revert <sha>` — không migration, không config mới. Temporal nhánh mới sau `workflow.patched("barrier-guard-failclosed-v1")` → in-flight run giữ hành vi cũ (an toàn khi revert). |
| 10 | `stakeholder_approval_obtained` | ✅ | **B (KhoiPD)** duyệt ADR-0046 (design + hướng fail-closed) + ký sign-off **2026-08-24** (review session). Residual risk đã thông báo + chấp nhận: spec cũ dựa `&`-as-boolean sẽ fail-loud khi save/activate (đã grep config/flows + templates = 0 match; **spec đã activate trong DB cần quét trước khi deploy prod** — xem finding review [P2]). |

**Verdict:** 10/10 ✅ — B (KhoiPD) đã duyệt + ký #10 (2026-08-24). Deploy gate mở.

## References

- Tech-debt: `docs/techdebt/TECHDEBT.md` (TD-0159)
- RAI: `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001), validator `services/runtime/ai/responsible_ai_check.py`
- Steering: `.kiro/steering/harness-first.md` (§1.2 Context+Validation, §2 anti-perfect-LLM), `architecture-conformance.md` (§2 generic-tier)
- BMAD: `docs/governance/bmad-operating-model.md`, `docs/governance/responsible-ai-checklist.md` (L3)
- Code: `services/runtime/specs/{expr_language,expr_engine,validator,guard}.py`, `services/runtime/operations/_predicate.py`, `services/runtime/ai/activate_flow.py`
