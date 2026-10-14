# Responsible AI Checklist — Upload sample một lần cho mỗi source & tái dùng khi chạy thử

> **Applies to:** feature `source-sample-upload-once-dry-run` (+ họ hàng `multi-source-sample-uploaders`,
> `intake-opchain-edit-integrity`) · **DelegationLevel: L3+** — tác động **publish gate**
> (`dry_run_gate_signature` / `trial_status`) điều phối activation của workflow chứa agent L3
> (transform/normalize/report).
> **Template gốc:** `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001 v1.0).
> **Validator:** `services/runtime/ai/responsible_ai_check.py::validate_checklist`.
>
> **BMAD:** B = DiepPNN (vision/approve architecture) · M = Codex + reviewer agent (đã chuẩn bị
> bằng chứng dưới) · **A = human approver (CHƯA chỉ định / CHƯA ký — mục 7/9/10 còn mở)** ·
> D = AgentOps Engineer (deploy soak chưa chạy).
>
> ⚠️ **Trạng thái: PRE-MERGE — chưa PASS.** Đây là bản M chuẩn bị để A rà soát. `validate_checklist`
> hiện trả **False** vì mục 7/9/10 chưa True. KHÔNG suy ra approval từ tài liệu này; A phải tự
> xác nhận và ký out-of-band trước merge/deploy. Bối cảnh: data plane upload→persist→resolve→
> dry-run là **deterministic, KHÔNG gọi LLM ở runtime** (LLM chỉ ở bước extract doc→schema, không
> chạm sample bytes); RAI ở đây tập trung PII / access / audit / data-quality / fail-loud.

## Checklist

| # | Item | Trạng thái | Bằng chứng / Ghi chú |
|---|------|-----------|----------------------|
| 1 | **data_privacy_verified** | ✅ M-verified | Sample bytes lưu MinIO với **object key tenant/session-scoped**; **KHÔNG trả object key / signed URL** cho UI (restore project metadata an toàn — R-13). Filename **sanitized** (`Path(x).name` + reject `..`/dot-prefix). Audit **metadata-only, không raw cell** (R-14). Data plane deterministic — sample bytes không đẩy sang LLM. Tests: `test_source_sample_storage_integration`, `test_source_sample_manifest`, `test_source_sample_resolver`. |
| 2 | **security_threats_assessed** | ✅ M-verified (áp dụng) | Authz **default-deny**: intake endpoints qua `_require_intake_session` (flag-gate 404, tenant/owner 403). SQL **parameterized** (`persist_intake_if_sample_unchanged` dùng `%s`/param, không f-string). Object write lỗi → **fail-loud `OBJECT_STORE_UNAVAILABLE`**, không fallback local. Read cross-tenant/absent → `SOURCE_SAMPLE_NOT_FOUND`. **Zip/size/type caps** giữ (R-14). **SSRF/stand-in guardrail** (R-20): file đứng-thay portal CHỈ cho dry-run, đánh dấu `fetch_standin`, trial bỏ qua → không silent-wrong. Secret/PII scan **CLEAN** (reviewer chạy trên diff). |
| 3 | **human_oversight_defined** | ✅ M-verified | L3. Publish gate **re-sign khi sample/chain đổi** (R-06/07/18): revision bump + stale-gate CAS → verdict xanh cũ không tái dùng. `build_intent` (A-1) giữ user chủ động advance (dry-run/config KHÔNG auto-jump). Dry-run bắt buộc trước activate. |
| 4 | **bias_fairness_evaluated** | ⚪ N/A | Không có logic quyết định ML / thuộc tính nhân khẩu. Data plane deterministic (persist/resolve/dry-run op-chain). Rationale ghi để A xác nhận N/A. |
| 5 | **transparency_documented** | ✅ M-verified | `audit_events` cho `intake.extract_map` / `intake.confirm_built` / `intake.confirm_refused` + dry-run gate. 3 spec HTML: `multi-source-sample-uploaders` (approved), `source-sample-upload-once-dry-run` (Requirements/Design + 4 OQ chốt bởi B), `intake-opchain-edit-integrity` (mới). |
| 6 | **error_handling_tested** | ✅ M-verified (unit/PG + E2E) | Fail-loud toàn boundary (`OBJECT_STORE_UNAVAILABLE`, `SOURCE_SAMPLE_NOT_FOUND`, `SOURCE_SAMPLE_STALE` 409, `AMBIGUOUS_SOURCE_SAMPLE`); stale-gate compare-and-set (`test_intake_sample_revision_cas`). **BE pytest 96 passed / 1 skipped** trên PG kind cluster. **E2E kind: `run_ad7322cd67db4c35` = `succeeded`** (wf `wf_f3ac9b0bba57`, 2026-10-01 06:04:26→06:04:43, error=None). |
| 7 | **performance_baselined** | 🟨 PENDING (A/D) | Thiết kế: object read **bounded**, count/per-file/zip/time/row caps giữ (R-14); latency/error counters cho object-store write/read/delete. **Chưa có baseline latency/cost production** — cần D deploy + đo, set threshold monitoring. |
| 8 | **data_quality_validated** | ✅ M-verified | Bind **exact source identity** (R-03): `slugify(source_name)` + builder provenance, **bỏ filename-stem heuristic** cho manifest mới (chỉ giữ ở legacy multipart lane). Revision **monotonic**; ambiguity **fail-loud** (không đoán file đầu/cuối). Backward-compat: normalize legacy `source_samples` URL entry vào union theo `kind`, giữ `input_name` (R-21). Tests: `test_intake_join_infer_samples`, `test_intake_vietnamese_source_grounding`. |
| 9 | **rollback_plan_ready** | 🟨 PENDING (D) | Feature **additive + behind flag** `intake.structured` (per-tenant opt-out → tắt được tức thì). Manifest nằm trong `intake_spec` **JSONB blob** (không migration cột phá vỡ). Rollback = `kubectl rollout undo` / `helm rollback`. **Runbook rollback cần D xác nhận** trước deploy. |
| 10 | **stakeholder_approval_obtained** | ⬜ PENDING (A) | B đã approve Requirements/Design/Tasks out-of-band (changelog spec) + chốt 4 OQ. **A (human approver) CHƯA ký RAI**; residual risk (mục 7 baseline, mục 9 runbook) cần A chấp nhận rõ ràng hoặc chặn merge. **GATING.** |

## Validation (trạng thái hiện tại)

```python
from services.runtime.ai.responsible_ai_check import validate_checklist

result, errors = validate_checklist({
    "data_privacy_verified": True,
    "security_threats_assessed": True,
    "human_oversight_defined": True,
    "bias_fairness_evaluated": True,         # N/A → True kèm rationale (A xác nhận)
    "transparency_documented": True,
    "error_handling_tested": True,           # unit/PG + E2E run_ad7322cd67db4c35 succeeded
    "performance_baselined": False,          # 🟨 chờ deploy + đo baseline
    "data_quality_validated": True,
    "rollback_plan_ready": False,            # 🟨 chờ D xác nhận runbook
    "stakeholder_approval_obtained": False,  # ⬜ chờ A ký
})
# result == False → deploy bị chặn tới khi 7/9/10 = True. Đúng thiết kế L3 gate.
```

## Residual risks (A phải chấp nhận rõ ràng hoặc chặn)

- **RR-1:** Baseline latency/cost production chưa có (mục 7) — cần đo sau deploy.
- **RR-2:** Runbook rollback chưa được D xác nhận (mục 9) — flag opt-out đã có, nhưng cần D ký quy trình.
- **RR-3:** Tech-freshness Context7 chưa re-verify lần review này. Best-known: React 19.2 / TS 5.8 / psycopg v3 / MinIO SDK đều pattern chuẩn, không deprecated; official-docs verification vẫn mở.

## Review history

| Date | Reviewer | Changes |
|------|----------|---------|
| 2026-10-01 | M (Codex + reviewer agent) | Bản đầu — điền checklist theo bằng chứng M-side; mục 7/9/10 để mở cho A/D; E2E `run_ad7322cd67db4c35` succeeded đóng mục 6; residual risks RR-1..RR-3. |
