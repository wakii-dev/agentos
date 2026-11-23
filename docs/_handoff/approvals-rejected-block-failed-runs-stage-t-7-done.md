# approvals-rejected-block-failed-runs — T-7 (chi tiết ba khối, #2352) — handoff

> B chốt 2026-11-20: giữ OQ-4 = A; dòng «Chạy lỗi» hiện đủ để AMS làm tay. Spec: R-3 (e), R-4, R-5 (h), D-3 «Chi tiết ba khối», Data model, API, T-7, Autonomous Decisions.
> **Chưa chạy được lệnh nào** (shell bị từ chối ở chế độ non-interactive): không có kết quả pytest / vitest / ruff / check:fe / i18n:extract. Mọi "xanh" là CHƯA KIỂM. Số dòng đo bằng `grep -c '^'`. Không chạy git, không sửa vùng cổng.

## Files changed

| File | Thay đổi |
|---|---|
| `services/runtime/run_held_writes.py` | **mới**, ~205 dòng: `HeldWrite`, `held_write`, `held_handoff`, `clip`, `record`, `summarize`, `detail`, metric `agentos_run_held_writes_total{kind,outcome}` |
| `services/runtime/run_faults.py` | `assert_no_system_fault(..., held=)` ghi lệnh bị giữ trước khi raise; `hold_write_after_fault(..., request=)`. 253 dòng |
| `services/runtime/activities/mcp_call.py` | truyền `request=request_redacted` (sắp lại 2 dòng, **499/500**, 0 dòng ròng) |
| `services/runtime/activities/handoff.py` | `_hold_system_fault(store, run, tenant, payload)`; 398 dòng |
| `services/runtime/migrations/approvals_ticket_guard.py` | bảng `run_held_writes` + unique (tenant, run, step, kind) + RLS |
| `services/runtime/migrations/_status_vocab.py` | `run_held_writes.kind` = (`mcp_write`, `handoff`) |
| `services/api/routes_approval_failed_runs.py` | detail trả thêm 4 khoá; 300/400 |
| `services/tests/_golden_fake_faults.py`, `_golden_fake_engine.py` | ledger giả ghi lệnh bị giữ qua đúng `record` (store giả nhận 1 câu INSERT → `FaultLedger.held`) |
| `services/tests/test_run_held_writes.py` | **mới** (pure + PG) |
| `services/tests/test_routes_approval_failed_runs.py` | `DETAIL_KEYS`; 2 test detail mới |
| `services/tests/test_ams_log_trace_oms_steps.py` | `_live` trả `(sent, engine)`, kỳ vọng luật A khi `fail_attach`; đổi tên test |
| `services/tests/test_ams_2102_log_trace_followups.py` | theo chữ ký `_live` mới |
| `services/tests/test_s3_w2_inc08_orders.py` | `_engine`; đổi tên + kỳ vọng 2 test |
| `services/ui-v2/src/lib/failedRunsApi.ts` | kiểu `FailedRunReadResult`, `FailedRunHeldWrite`, `FAILED_RUN_LIST_MAX` |
| `services/ui-v2/src/components/approvals/FailedRunEvidence.tsx` | **mới** (107 dòng): `ReadResults`, `HeldWrites` |
| `FailedRunDetailDialog.tsx` (151) + `.test.tsx`, `FailedRunsPanel.messages.ts`, `FailedRunsPanel.test.tsx` | 3 khối, 13 khoá i18n mới |
| `src/i18n/en/work.json`, `src/i18n/vi.json` | 13 khoá (vi.json sửa tay theo thứ tự chữ cái — chạy `npm run i18n:extract` để chắc) |
| `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | mục Chạy lỗi: 3 khối + câu 409 `ticket_scan_blocked` |
| `docs/specs/approvals-rejected-block-failed-runs.html` | Changelog, R-3/R-4/R-5, D-2, D-3, Data model, API, Metric, T-7, Autonomous Decisions |

## Shape mới của `GET /approvals/failed-runs/{id}`

`Detail` cũ + :
```
read_results: [{step_id, server, tool, status:"succeeded", write: bool|null,
                summary: str (JSON gọn của response_redacted, ≤500 + " …[đã cắt]"),
                summary_truncated: bool, at: ISO|null}]          -- ≤50, theo finished_at
read_results_cut: bool
held_writes:  [{step_id, kind:"mcp_write"|"handoff", server|null, tool|null,
                target_workflow|null, payload_redacted: any, payload_truncated: bool,
                held_at: ISO}]                                    -- ≤50, theo held_at
held_writes_cut: bool
```

## Kết quả gate T-7 trên EKS (B báo 2026-11-20): 267 passed, 3 failed → đã xử lý

| Test đỏ | Nguyên nhân | Xử lý |
|---|---|---|
| `test_routes_approval_failed_runs::test_detail_shows_what_was_read_and_what_was_held` | cột JSONB không giữ thứ tự khoá (`{"isPayment": …, "orderCode": …}`), test so chuỗi | so `json.loads(summary)` với dict |
| `test_s3_w2_inc08_orders::test_a_failed_read_still_concludes_the_other_orders_but_holds_the_handoff_with_its_note` | payload giữ lại đi qua redactor, `Đơn B-0002` thành `«NAME_1»`, `startswith` sai | so phần sau tên đã redact (`(RSA ICT) — kết luận: Chưa thu`) và tập khoá |
| `test_ams_2102_log_trace_followups::test_only_log_trace_references_a_soft_read_definition` | **không do nhánh này**: test chỉ quét JSON của pack, không dùng `_live`; diff của tôi ở file đó chỉ là dòng 120 (`sent, _engine = _live(...)`, trong test khác); không đổi assertion hay tập `reviewed`; không sửa pack nào | không sửa, không revert (không có gì để revert). Chưa chạy lại trên baseline `ci` (không có shell): B xác nhận đỏ sẵn trên `ci` |

## ĐIỂM CẦN B BIẾT: nội dung lệnh bị giữ hiển thị ĐÃ REDACT

Payload của lệnh ghi / chuyển giao bị giữ đi qua redactor của ledger (G6, fail-closed) trước khi lưu, nên trên màn hình **mã đơn, tên người… có thể bị che** (vd `Đơn B-0002` → `«NAME_1»`). Hệ quả cho AMS: câu comment copy từ khối «Hệ thống đã giữ lại» có thể phải điền lại mã đơn bằng tay (lấy từ ticket / khối «Đã tra được», cũng đã redact). Nếu B muốn hiện nguyên mã đơn, đó là quyết định về chính sách redact (cấu hình `RedactionPolicy` của `tools.mcp_call`, hoặc lưu bản thô có kiểm soát quyền xem), chưa làm.

## Gate cần chạy

```
bash scripts/test-eks.sh services/tests/test_run_held_writes.py services/tests/test_run_faults.py services/tests/test_routes_approval_failed_runs.py services/tests/test_ams_log_trace_oms_steps.py services/tests/test_ams_2102_log_trace_followups.py services/tests/test_s3_w2_inc08_orders.py services/tests/test_mcp_mock_aegis_grants.py services/tests/test_ticket_scan_block.py services/tests/test_handoff_input_derive.py services/tests/test_handoff_reused_result.py services/tests/test_fresh_db_migrate_pg.py -o addopts=''
bash scripts/test-eks.sh services/tests -k "ams or handoff or golden" -n 8   # đỏ ⊆ đỏ của merge-base
cd services/ui-v2 && npm run i18n:extract && npm run check:fe && npx vitest run src/components/approvals
```
