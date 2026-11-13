# run-form-options-datepicker — Stage 2 / T-7 done: pack `hr-leave-request` 1.3.2 (R-6)

> Spec: `docs/specs/run-form-options-datepicker.html` R-6 · §Design "Hợp đồng dữ liệu" (khoá `hint`).
> Harness component: **Context** (pack = DATA, rules §3.2; không sửa code production). Không commit.

## Files đổi

| File | Thay đổi |
|---|---|
| `services/runtime/workforce_seed/packs/hr-leave-request.json` | `pack_version` 1.3.1 → **1.3.2**; `workflow.version` 1.3.1 → **1.3.2**; thêm `hint` vào `x-agentos-options-from` ở **2 chỗ**: run input `leave_type` và `createLeaveRequest.input_schema.properties.leaveTypeCode`; thêm mục `_comment` "1.3.2" (giải thích vì sao bump: published definition bất biến, loader từ chối định nghĩa đổi cùng version — bài học 1.3.1, d443b435). Không đổi step/tool/server. |
| `services/tests/test_leave_pack_aegis.py` | Docstring → 1.3.2; hằng `LEAVE_TYPE_HINT`; assert `pack_version == "1.3.2"` + `workflow.version == "1.3.2"`; assert dict `x-agentos-options-from` của `leaveTypeCode` (hàng catalog sau seed) có `hint`; assert `inputs["leave_type"]["x-agentos-options-from"]["hint"]` trong published definition. |

Hint khai (đúng hợp đồng `tools/mcp_options.py::_parse_hint` — một `{value}`):
```json
"hint": {"field": "maxLeaveDays", "format": "tối đa {value} ngày"}
```

## KHÔNG đổi (đã kiểm)
- `services/tests/fixtures/packs/hr-leave-request-1.2.0.json` + `_legacy_leave_pack.py`: fixture 1.2.0 đóng băng, không ai so với version hiện tại.
- Các test khác đọc pack thật (`test_workforce_seed_pack`, `test_dwf_worker_pack_schema`, `test_mcp_catalog_aegis`, `test_mcp_mock_contract`, `test_ext_t9_zone_lint`, `test_s1e_rule_table`, `test_dwf_pack_lint`…): grep `1.3.1` / `options-from` → không khoá version cứng, không so full dict options-from ⇒ không sửa. Chỉ `test_leave_pack_aegis.py` khoá version.
- `tools/mcp_mock/fixtures/lc-leave.json`: output `/leaves` đã có `maxLeaveDays`.
- `docs/devops-deployment/ci-leave-request-aegis-steps.md`: "tự động từ 1.3.1" là mốc lịch sử (pack vào `packs/sync/manifest.json` từ 1.3.1), không phải version hiện hành ⇒ giữ nguyên.

## Kết quả lệnh (local, 2026-10-29)
- `.venv/bin/python -m json.tool …/hr-leave-request.json` → `json ok`.
- `uvx ruff check services/tests/test_leave_pack_aegis.py` → `All checks passed!`; không dòng >100 ký tự.
- `parse_source` trên cả 2 chỗ (input workflow `default_server=None`, schema tool `default_server='lc-leave-request'`) → cùng `OptionsSource(server='lc-leave', tool='getLeaveTypes', items='/leaves', value='leaveTypeCode', label='leaveTypeName', hint=OptionsHint(field='maxLeaveDays', format='tối đa {value} ngày'))`.
- `pick(mock /leaves, source)` → `Choice('ODY','Nghỉ hàng năm','tối đa 12 ngày')`, `Choice('SICK','Nghỉ bệnh','tối đa 30 ngày')`, `Choice('UNPAID','Nghỉ không lương','tối đa 365 ngày')` — hint render đúng end-to-end trên fixture mock.
- `scripts/pack_lint.py` **CHƯA chạy được local**: `.venv` thiếu `yaml`, `pandas`, `dateutil` (ModuleNotFoundError; thử overlay `uv run --with pyyaml` vẫn gãy ở `pandas`). Không cài package theo ràng buộc task. Cùng lý do, `pack_checks.parse_source` (seed-time) không import được local — nhưng nó gọi chính `mcp_options.parse_source` đã verify ở trên.

## Chưa chạy (cần env đủ dep + PG)
- `pytest services/tests/test_leave_pack_aegis.py services/tests/test_dwf_pack_lint.py services/tests/test_workforce_seed_pack.py services/tests/test_mcp_catalog_aegis.py` (PG-only harness, `AGENTOPS_TEST_PG_URL`).
- `python scripts/pack_lint.py services/runtime/workforce_seed/packs/hr-leave-request.json` (exit 0 mong đợi).
- Pack-sync cài 1.3.2 trên kind sau `deploy-fast.sh` (R-6 verification: định nghĩa published mới dưới version 1.3.2, idempotent lần 2).
