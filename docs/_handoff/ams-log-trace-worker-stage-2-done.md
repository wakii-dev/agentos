# ams-log-trace-worker — stage 2 done

## S2-A — T-2c: giữ ràng buộc tham số AgentOS khai + kiểm trước khi gọi (Tool/Validation, generic)

**Tiền đề đúng (đã đọc code)** — bản sửa theo quyết định orchestrator (bỏ FormatChecker): `mcp_contract_keys.merge_contract_keys` chỉ giữ `x-agentos-*` (+ `format` khi property có khoá vendor) ⇒ refresh aegis `tools/list` (chỉ name/type/required) xoá `pattern/maxLength/minimum/maximum/additionalProperties`; `_validate` không có FormatChecker ⇒ `date-time` không kiểm. jsonschema 4.26.0; `rfc3339-validator` KHÔNG cài ⇒ checker `date-time` có sẵn của jsonschema không tồn tại (đã thử: `'date-time' in FormatChecker().checkers == False`).

**Files**
- `services/runtime/tools/mcp_contract_keys.py` — mới `merge_declared_constraints()`; `refreshed_contract_schema(old_row, row)` nhận cả row cũ: row `source='seed'` (khai từ pack/fixture hợp đồng hoặc operator) ⇒ giữ ràng buộc khai, không bao giờ nới (bound lấy chặt hơn; `pattern/enum/const/format` lấy của AgentOS; `additionalProperties:false` giữ; đệ quy object lồng). Property đổi `type` hoặc bị upstream xoá ⇒ không ép, báo khoá vào log + `agentos_mcp_contract_keys_dropped_total`. Row `source='gateway'` (không có khai báo AgentOS) giữ hành vi cũ: upstream sở hữu.
- `services/runtime/tools/mcp_catalog_sync.py` — 1 dòng: truyền `old` row (đã SELECT `source`). Vẫn 500 LOC.
- `services/runtime/tools/mcp_arg_validate.py` (mới, 40 LOC) — `validate_schema()` chuyển nguyên từ hub (`_validate` + `_schema_error_text`, lỗi/reason giữ nguyên: `schema` / `policy`). **KHÔNG FormatChecker** (quyết định orchestrator, G4.1.6): `format` vẫn là annotation đúng như trước; checker `date-time` đã xoá.
- `services/runtime/tools/mcp_client_hub.py` — `_validate` = re-export `validate_schema` (import cũ của test vẫn chạy); bước input truyền `what="Tham số đầu vào của <server>.<tool>"` ⇒ lỗi tiếng Việt nêu tool + đường dẫn tham số, trước `_resolve_token`/`_dial`. 500 → 476 LOC.
- `services/tests/test_mcp_arg_constraints.py` (mới) — 13 test thuần (gồm `test_format_is_not_enforced_by_the_gate` chốt quyết định không kiểm `format`) + 1 test PG (refresh aegis trên row seed rồi `call_tool` bị từ chối, không dial).

**Hành vi `format`:** không đổi cho mọi pack (omni, ssc, long-chill, … không bị ảnh hưởng). ict-log-read ép dạng datetime bằng `pattern` trong fixture (`from`/`to`, agent khác thêm) — `pattern` này được giữ qua refresh và test có case `from: "2026-11-01"` bị từ chối.

**Tests (đã chạy)**
- `ruff check` 5 file: All checks passed.
- `pytest services/tests/test_mcp_arg_constraints.py --noconftest -k "not aegis_refresh_then_call"`: 13 passed.
- 10 file liên quan (catalog_sync, leave_pack_aegis, catalog_aegis, ict_sales/ict_log library defs, s3_w2_golden, arg_format, wire, aegis_transport, client_hub) `--noconftest`: 197 passed, 0 failed, 87 error = toàn bộ `fixture 'pg_conn' not found`.
- `scripts/lint-guardrails.sh` không nhận path (chỉ `--staged`/whole-repo) ⇒ không chạy; đã kiểm tay: size ≤ budget, không đọc env.

**Chưa kiểm**
- Chưa kiểm: pytest PG (`test_mcp_arg_constraints.py::test_aegis_refresh_then_call_refuses_before_dialling`, `test_mcp_catalog_sync.py`, `test_mcp_client_hub.py`, `test_mcp_catalog_aegis.py`, `test_mcp_aegis_transport.py`, `test_leave_pack_aegis.py`, `test_mcp_arg_format.py`) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- `required` không được hợp nhất (upstream bỏ một `required` ⇒ vẫn nới); ngoài phạm vi T-2c.
- Có sẵn từ trước: `exc.message` của jsonschema có chứa giá trị (vd `'…' does not match`) — comment cũ "không echo giá trị" là sai, đã bỏ comment; không đổi format lỗi.
- Hợp đồng siết lại SAU khi row đã được `tools/list` liệt kê (`last_seen_at` có) không tới tenant (pack_tools chỉ reseed `input_schema` khi `last_seen_at IS NULL`) — gap riêng, chưa xử lý.

## S2-B — T-1/T-3: pack `ams-log-trace` (worker `wk_ams_log_trace`, workflow `wf_ams_log_trace`, tenant fptshop)

**Harness:** Orchestration (DAG) + Context (bảng dữ liệu) + Governance (chạy bóng, duyệt trước ghi). Pack viết tay (tiền lệ `hr-leave-request.json`, không `built_by`); template W2 `wf_ams_inc_08_1` (rule_check_summary → rule_table_decision, facts inline, `|| 0`), W1 `s02c_transform` (column_derive đọc `${table.x}` trong dòng), W1/W6 dòng server `jira-write` (approver_pat). Chỉ dùng kỹ năng có sẵn + `path_template_lookup@1.0.0` + 4 `mcp_ict_log_read_search_*_logs@1.0.0`.

### Files
- NEW `services/runtime/workforce_seed/packs/ams-log-trace.json` (pack 1.0.0, schema 2, ho_shared tenants [fptshop], `workflow_tenants`, `tenant_params.fptshop = {log_env: "ci", log_trace_mode: "shadow"}`).
- `services/runtime/workforce_seed/packs/sync/manifest.json` — `ams-log-trace` cuối `workers`.
- NEW `services/tests/test_ams_log_trace_pack.py` — 18 test offline.

### mcp_servers
- `ict-log-read`: aegis, skill_owner_secret, `credential_headers ["X-Log-Api-Key"]`, `credential_system log-center`, L0, base_url `http://mcp-mock-ict-log-read.agentos.svc.cluster.local:8000/mcp/ict-log-read`, allow 4 tool search.
- `jira-write`: copy W1/W6 (aegis, approver_pat, `X-Jira-Token`, L3, allow `jira_add_comment`).

### Steps
| id | skill@ver | việc | guard |
|---|---|---|---|
| s01a_scope | column_derive@1.0.1 | 1 dòng: anchor (order_code ‖ payment_trans_code), regex `^[A-Za-z0-9_-]{4,40}$`, span/age (ngày, `column_formats yyyy-MM-dd`), hạn lưu từng nguồn từ `log_index_registry` lọc chain=`${chain}` + env=`${tenant.log_env}`, covered/searchable/partly_expired, page_size từ `log_trace_limits` | — |
| s01b_scope | rule_table_decision@1.1.0 | missing_anchor / bad_window / no_log_coverage / log_expired / search (loại trừ nhau) | — |
| s02_{rsa_order,rsa_ecom,einvoice,payment_gateway} | mcp_ict_log_read_search_*_logs@1.0.0 | tra vòng 1: phrase, from `${window_from}T00:00:00+07:00`, to `${window_to}T23:59:59+07:00`, size | decision == 'search' |
| s03a/b/c_union | table_union@1.0.0 ×3 | gộp hits 4 nguồn | decision == 'search' |
| s04_identify | path_template_lookup@1.0.0 | method+path ↔ `log_action_catalog` (`http_method`, `path_template`) | search and `s03c_union.rows.0` (degrade_when_skipped) |
| s04b_log_summary | rule_check_summary@1.1.0 | đếm log_row / identified / unidentified / error (status ≥ 400) | `s04_identify.rows_mapped.0` |
| s05_compare | keyed_reconcile@1.0.0 | expected_events ↔ log theo khoá (process_step, employee_code) | `expected_events and s04_identify.rows_mapped.0` |
| s05b_compare_summary | rule_check_summary@1.1.0 | matched / log_only / expected_missing | `s05_compare.reconciled.0` |
| s06_conclusion | rule_table_decision@1.1.0 | missing_anchor (gồm bad_window) / log_expired / no_log_coverage / claim_contradicted / action_found / no_action_in_log — loại trừ nhau theo thứ tự ưu tiên spec | — |
| s07_reply | column_derive@1.0.1 | câu trả lời tiếng Việt tất định: kết luận + mỗi dòng log (giờ UTC · thao tác hoặc "thao tác chưa định danh (METHOD path)" · NV · HTTP · id log) | — |
| s08a_comment_approval | approval (ams.approver) | duyệt trước ghi | `'${tenant.log_trace_mode}' == 'live' and s07_reply.rows_derived.0.reply` |
| s08b_jira_add_comment | mcp_jira_write_jira_add_comment@1.0.0 | ghi comment lên `${ticket_key}` | như s08a ⇒ shadow: bound `'shadow' == 'live'` = false |

Inputs: `ticket_key` (bắt buộc), `order_code` / `payment_trans_code` (không bắt buộc, thiếu cả hai ⇒ s01b missing_anchor), `window_from`, `window_to`, `as_of` (date, bắt buộc; default `{"relative":"D"}` cho thẻ chat), `requester_claim` (advanced), `expected_events` (table, advanced). result_steps: s06_conclusion, s04_identify, s05_compare. data_classes `order, payment, employee_identifier`.

### Tables
- `log_index_registry` 12 dòng = fptshop × {rsa_order, rsa_ecom, einvoice, payment_gateway} × {ci 4, uat 2, prod 7 (rsa_ecom prod 15)}; cột tenant_chain, service, env, tool, logger_family, index_pattern (tài liệu, từ log-index-map.md; không host), retention_days, has_user_actions. Promotion (Error-only) không có.
- `log_action_catalog` 6 dòng = đúng endpoint của mock (confidence `fixture`, source_ref/reviewed_by rỗng). **Cột method tên `http_method`** (không phải `method`) để khỏi va cột `method` của dòng log khi merge (`_x/_y`) — stage 3 merge seed nghiên cứu phải dùng tên này.
- `log_trace_limits` 1 dòng {max_window_days 7, max_rounds 2, max_calls 5, page_size 100}.

### GAPS (yêu cầu spec không làm được bằng kỹ năng sẵn có trong v1)
1. **Không có đồng hồ lượt chạy** cho chạy chat/chuyển việc (RUN_VARS = run_id/initiator/chain) ⇒ R-6 cần input `as_of` (ngày nhận ticket) do luồng gọi truyền; default relative chỉ áp ở thẻ chat (chưa kiểm POST /runs áp default).
2. **R-15 khoảng tra không bắt buộc / cắt theo 7 ngày**: không suy được khoảng từ hạn lưu ⇒ `window_from/window_to` bắt buộc; khoảng > max_window_days ⇒ dừng `bad_window` (không cắt).
3. **Hạn lưu theo môi trường**: tenant_params không phân biệt CI/prod ⇒ `log_env = "ci"`; bản prod cần giá trị riêng (cơ chế tham số theo môi trường chưa có).
4. **R-7 vòng 2 theo mã liên kết**: không làm. `for_each` có nhưng `max_items` vượt ⇒ fail (không phải "chưa tra hết"), gather dict chưa kiểm; allowlist mã liên kết trong Catalog chưa có (AD-10 chỉ trường tầng ngoài). max_rounds/max_calls chỉ là dữ liệu chưa được dùng; v1 = 4 lần gọi/lượt (≤ 5).
5. **R-8 ghép theo cửa sổ giờ**: keyed_reconcile khớp đúng khoá (process_step, employee_code), không xét lệch giờ; khoá trùng ⇒ ghép nhiều-nhiều (đếm phồng). Không có kỹ năng "reconcile trong khoảng thời gian".
6. **R-8 giờ VN**: dt_* không đọc chuỗi trong list ⇒ nhật ký in giờ UTC; dòng không sắp theo giờ (theo thứ tự nguồn).
7. **R-9 luật bất thường**: chỉ lỗi 4xx/5xx + chưa định danh; gọi trùng, sau hủy/đã thu, NV khác người theo bước, khoảng trống — chưa làm. `claim_contradicted` = có sự kiện kỳ vọng không thấy trong log (xấp xỉ).
8. **R-10 tóm tắt bằng mô hình có kiểm căn cứ (T-4)**: thay bằng câu tất định từ bảng (mỗi dòng trích id log) — không có mô hình.
9. **R-14 dùng lại nhật ký đã lưu khi log hết hạn**: không làm (lượt chạy lưu kết quả, nhưng lượt sau không đọc lại).
10. **R-4/T-2 validator Catalog** (thiếu căn cứ/người duyệt ⇒ từ chối): chưa có; seed hiện có source_ref/reviewed_by rỗng — validator sau này sẽ từ chối seed, stage 3 phải điền.
11. **R-17 lọc tenant** dựa trên `${chain}` + bảng; index thật cố định ở aegis theo tool (không theo chuỗi) — tool chỉ có cho FPTShop.
12. **RAI**: worker hiệu lực L3 (jira-write) ⇒ cần `docs/governance/rai/ams-log-trace.json` do A ký (pack_lint + wf_readiness báo missing).

### Kết quả kiểm (2026-11-05, local)
- `python3 -m json.tool` pack + manifest: OK.
- `pack_lint.py ams-log-trace.json`: còn đúng 2 finding — `golden` (stage 3) + `rai` (A ký).
- `wf_readiness.py --workflow wf_ams_log_trace` (không DB/registry): 7 missing · 18 unknown · 32 ok · exit 1. missing = verified_against null ×4 (mock), e2e_lane, golden, rai; unknown = cần `--endpoints/--db`, provenance/owner bảng (file `authoring/ams-log-trace.json` — pack viết tay không có authoring).
- `ruff check services/tests/test_ams_log_trace_pack.py`: All checks passed.
- `pytest services/tests/test_ams_log_trace_pack.py -o addopts='' --noconftest`: **18 passed** (gồm 7 ca phạm vi/hạn lưu chạy op thật, catalog định danh đủ dòng mock, endpoint lạ ⇒ left_only, guard shadow bound = false). `test_pack_sync_plan` + `test_dwf_pack_lint` + `test_pack_lint_display_labels`: 68 passed.
- `secret-scan.sh` 3 file: CLEAN 0/0/0.
- Pattern from/to datetime S2-A thêm vào fixture: kiểm `2026-11-03T00:00:00+07:00` / `T23:59:59+07:00` khớp.
- Chưa kiểm: pytest PG (cài pack, publish, golden fake engine) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR. Chưa chạy luồng thật trên CI/EKS.
