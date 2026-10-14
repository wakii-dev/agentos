# Responsible AI Checklist — Period Dataset & Retention (persist / read / completeness-gate)

> **Applies to:** feature `period-dataset-retention` (spec con `dataset-persist-activity`,
> `dataset-read-activity`, `dataset-completeness-gate`) · **DelegationLevel: L3+**
> (dữ liệu tài chính + retention + access).
> **Template gốc:** `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001 v1.0).
> **Validator:** `services/runtime/ai/responsible_ai_check.py::validate_checklist`.
>
> **BMAD:** B = KhoiPD (architecture/approve) · M = DiepPNN + coding agent (đã chuẩn bị
> bằng chứng dưới) · **A = human approver (CHƯA ký — mục 7/9/10 còn mở)** · D = AgentOps
> Engineer (deploy soak chưa chạy).
>
> ⚠️ **Trạng thái: PRE-MERGE — chưa PASS.** Đây là bản M chuẩn bị để A rà soát. `validate_checklist`
> hiện trả **False** vì mục 7/9/10 chưa True. KHÔNG suy ra approval từ tài liệu này; A phải
> tự xác nhận và ký out-of-band trước merge/deploy. Bối cảnh đặc thù: đường persist/read/coverage
> là **activity deterministic — KHÔNG gọi LLM ở runtime**; RAI ở đây tập trung vào PII / access /
> audit / data-quality / fail-loud, không phải guardrail sinh-văn-bản LLM.

## Checklist

| # | Item | Trạng thái | Bằng chứng / Ghi chú |
|---|------|-----------|----------------------|
| 1 | **data_privacy_verified** | ✅ M-verified | PII masking **fail-closed** ở `dataset_read` (RD-13): resolve `pii_policy` qua `domain_redaction_policies`, mask từng cell, không policy hợp lệ → không trả frame. Persist ghi **scope cột PII** (D-14) cho retention sau; audit **metadata-only, không raw** (C-13/RD-15). Data plane deterministic — không đẩy dữ liệu sang LLM. Tests: `test_dataset_read` (mask string/number/date/null), `test_dataset_read_access`. |
| 2 | **security_threats_assessed** | ✅ M-verified (áp dụng) | Authz **default-deny** `datasets.raw_read`; client `_authorization_grants` bị strip → server-owned stamp (chống forgery); scheduled firing **re-resolve Keycloak role mỗi lần**, stamp shape exact, fail-closed + log (`dataset_read_access.py`, RD-20). SQL **parameterized** toàn bộ (không f-string). Tenant isolation + composite FK fail-closed. Secret/PII scan **CLEAN**. Prompt-injection/SSRF/zip-bomb **N/A** (không LLM/không fetch ngoài ở path này). Tests: `test_rbac_matrix`, `test_dataset_read_access`, `test_db_write_role_fallback`. |
| 3 | **human_oversight_defined** | ✅ M-verified | DelegationLevel L3; publish/activate/schedule **re-stamp + re-auth** (`authorize_stored_workflow_schedule`); active/scheduled workflow **không sửa definition in-place** (fail-loud RESOURCE_CONFLICT). Completeness gate **fail-loud** `DATASET_PERIOD_INCOMPLETE`, **không có bypass/HITL-continue ở v1** (C-7/C-8) — HITL là feature kế tiếp, documented (§4.7). |
| 4 | **bias_fairness_evaluated** | ⚪ N/A | Không có logic quyết định ML / thuộc tính nhân khẩu. Đây là data plane deterministic (versioned upsert + query theo kỳ). Không phát sinh output phân biệt đối xử. Rationale ghi để A xác nhận N/A. |
| 5 | **transparency_documented** | ✅ M-verified | `audit_events` cho `dataset.persist` + read (refused/pass) — ai/khi/đọc dataset+kỳ nào; receipt metadata rõ ràng; 3 spec HTML approved (Requirements/Design/Tasks) + README ranh giới scope. |
| 6 | **error_handling_tested** | 🟨 M-verified (unit/PG) · E2E pending | Fail-loud toàn boundary; **atomic Tx1/Tx2/Tx3**; retry short-circuit; **accounting invariant** `rows_in==inserted+updated+noop+deduped` assert trước success; `domain_writer`/`domain_reader` fail-closed; advisory-lock chống lost-update. Tests PG thật (persist/read/store/coverage) — **173 passed** sau fix. **Browser E2E persist→coverage→read hoãn (TD-0217/TD-0218)** — cần đóng trước deploy. |
| 7 | **performance_baselined** | 🟨 PENDING (A/D) | Thiết kế: partition pruning theo tháng + lookback ceiling `DATASET_READ_MAX_LOOKBACK` (365d). **Chưa có baseline latency/token/cost production** (cần deploy + đo). Ghi threshold vào monitoring khi D deploy. |
| 8 | **data_quality_validated** | ✅ M-verified | Đúng: versioned upsert + checksum no-op/version-bump. Đủ: coverage per-day (kể cả ngày 0 row) + completeness gate. Sạch: fail-loud key null/date sai. Sống: business_date theo tz catalog, không insert-clock. Thống nhất: tenant isolation + catalog SoT `(tenant,portal,column_signature)`. Dùng chung: Gold PII-free. Tests: `test_source_coverage` (9/9), `test_dataset_store_coverage`, `test_migration_pg_integration`. |
| 9 | **rollback_plan_ready** | 🟨 PENDING (D) | Feature **additive** (activity + bảng mới, migration idempotent + guarded). Rollback = `kubectl rollout undo` / `helm rollback`; không cần global feature-flag (activity chỉ chạy khi được wire vào workflow). **Runbook rollback cần D xác nhận** trước deploy. |
| 10 | **stakeholder_approval_obtained** | ⬜ PENDING (A) | B đã approve architecture của 3 spec con (out-of-band 2026-09-23). **A (human approver) CHƯA ký RAI**; residual risk (E2E missing-date chưa đóng — TD-0217/0218) cần A chấp nhận rõ ràng hoặc chặn merge. **GATING.** |

## Validation (trạng thái hiện tại)

```python
from services.runtime.ai.responsible_ai_check import validate_checklist

result, errors = validate_checklist({
    "data_privacy_verified": True,
    "security_threats_assessed": True,
    "human_oversight_defined": True,
    "bias_fairness_evaluated": True,        # N/A → chấp nhận True kèm rationale (A xác nhận)
    "transparency_documented": True,
    "error_handling_tested": True,          # unit/PG done; E2E missing-date deferred (TD-0217)
    "performance_baselined": False,         # ⬜ chờ deploy + đo
    "data_quality_validated": True,
    "rollback_plan_ready": False,           # ⬜ chờ D xác nhận runbook
    "stakeholder_approval_obtained": False, # ⬜ chờ A ký
})
# result == False → deploy bị chặn tới khi 7/9/10 = True. Đúng như thiết kế L3 gate.
```

## Residual risks (A phải chấp nhận rõ ràng hoặc chặn)

- **RR-1:** Positive browser E2E cho nhánh **check missing-date** chưa chạy (đã E2E phần retention/persist). Chặn bởi `TD-0217` (dynamic-date replay). `TD-0218` theo dõi việc đóng. → phải xử `TD-0217` + chạy E2E rồi mới đóng scope.
- **RR-2:** Tech-freshness Context7 **chưa verify được** (quota exceeded — cả phiên soạn spec lẫn phiên review). Best-known: `postgres:16`, psycopg v3, partitioning/DISTINCT ON/advisory-lock đều là pattern chuẩn không deprecated; nhưng official-docs verification vẫn mở.
- **RR-3:** Performance baseline production chưa có (mục 7).

## Review history

| Date | Reviewer | Changes |
|------|----------|---------|
| 2026-09-29 | M (DiepPNN + agent) | Bản đầu — điền checklist theo bằng chứng M-side; mục 7/9/10 để mở cho A/D; ghi residual risks RR-1..RR-3. |
