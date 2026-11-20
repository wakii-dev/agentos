# approvals-rejected-block-failed-runs — T-6 phần golden — handoff (lượt 2: engine)

> Trạng thái: **engine đã sửa, CHƯA chạy lần nào, CHƯA sửa file JSONL nào.** Shell bị từ chối ở chế độ non-interactive, nên không có kết quả pytest / ruff / `wc -l`. Số dòng đo bằng `grep -c '^'` (đúng như lượt 1).
> B đã chọn phương án (a) và duyệt đề xuất "chỉ ghi sổ lỗi, không đổi loại exception của `validate_arguments`". Việc kế tiếp: Claude chạy golden, gửi danh sách ca đỏ; mỗi ca đổi kỳ vọng có căn cứ (mục "Cách đọc ca đỏ").

## File đã đổi

| File | Thay đổi | Dòng |
|---|---|---|
| `services/tests/_golden_fake_faults.py` | **mới.** `FaultLedger` (sổ giả + hai cửa giữ) và khối "PG helpers" chuyển nguyên văn từ engine | 218 |
| `services/tests/_golden_fake_engine.py` | thêm lời gọi tối thiểu (bên dưới); bỏ khối PG helpers (re-export) | 800 → ~727 (đo lại sau khi chạy `wc -l`, trần 800) |

Engine, chỗ đổi (4 chỗ, không đổi hành vi nào khác):
1. Import `FaultLedger` + re-export `HEADERS, MAINTAINER, SYNTHETIC_PAT, bind_owner_credentials, install_libraries, publish, seed_cli, set_header_names, workflow_row` (`# noqa: F401`). Đã grep: 19 file test import các tên này từ engine qua `from … import` hoặc `fe.<tên>`; không test nào `monkeypatch.setattr` lên chúng, nên việc hàm sống ở module khác không đổi hành vi.
2. `GoldenEngine.__init__`: `self.faults = FaultLedger(tenant)`.
3. Nhánh `mcp_call` của `_execute`: `self.mocks.run(...)` được bọc bằng `self.faults.call(run_id, step_id, inputs, lambda: self.mocks.run(...))`. Khối `except McpCallError` (degrade) giữ nguyên.
4. Nhánh `handoff`: một dòng `self.faults.hold_handoff(run["run_id"])` sau khi resolve `params`, trước `allowed_target` (cùng thứ tự `start_handoff_run`: giữ rồi mới đọc đích).

## Hành vi mới (`FaultLedger`)

- **Ghi sổ** khi `mocks.run` ném: `McpCallError` → `(exc.reason, exc.code)` như `mcp_call._finish`; `jsonschema.ValidationError` (kiểm tham số của mock) → `("schema", None)`, đúng cái hub thật ném (`McpCallError(reason="schema")`). Exception **vẫn được ném lại nguyên loại** (không đổi `report[].reason` của `for_each`). Cờ `degraded` = `mcp_soft_read.degrades(inputs)`; dòng degraded bị `system_faults` loại như trên nền tảng. Một lần gọi thành công của cùng `step_id` xoá dòng lỗi cũ của nó.
- **Cửa ghi MCP**: nếu `compiled_effects != "read"` **và** tool khai `effects: write` trong fixture mock → `run_faults.assert_no_system_fault(door="mcp_write", own_step=<step id>)`, từ chối bằng `McpCallActivityError(reason="policy", non_retryable=True)`. Chạy **trước** khi mock kiểm tham số và trước khi gọi, như `activities/mcp_call`.
- **Cửa handoff**: `assert_no_system_fault(door="handoff")`, từ chối bằng `SpawnRefused(code=HELD_CODE)`.
- Luật business / system / needs_person, loại `own_step`, metric `HELD`, câu `SystemFaultHeld: đã giữ lại … vì bước X (server.tool) lỗi hệ thống (<code|reason>)` đều là của `run_faults`, không chép sang test.

## Chưa chắc / không mô phỏng (đọc trước khi tin kết quả)

1. **Chưa chạy gì.** Có thể sai vặt: import (`tools.mcp_mock.load_fixture` trong `_is_write`, `jsonschema`), chữ ký `assert_no_system_fault`, thứ tự sắp xếp. Mọi lỗi kiểu này sẽ làm CẢ bộ golden đỏ cùng một traceback, không phải do ca; sửa engine trước, đừng sửa kỳ vọng.
2. **`ArgumentFormatError`** (từ `render_arguments` trong `GoldenMocks.run`) **không** ghi sổ. Hub thật đổi nó thành `McpCallError(reason="schema")` cuối cùng, tức system. Không nằm trong điều B duyệt; nếu một ca đỏ/xanh khác thường vì lý do này, thêm vào `_record` là một dòng.
3. **Miễn giữ khi lệnh ghi đã thành công dưới cùng khoá** (`hold_write_after_fault(key=…)`, P1-1 b) **không mô phỏng**. Engine giả chỉ chạy mỗi bước một lần, trừ khi sửa tay (`_amend` chạy lại bước phụ thuộc), nên chỉ lệch ở ca sửa tay mà bước ghi chạy lại sau một lỗi hệ thống.
4. **Không có thử lại**: `final_only` vô nghĩa; mọi lỗi tool đều là lần thử cuối.
5. **Chờ người** (`pat_missing`, `session_expired`): nền tảng đỗ run; engine giả không đỗ, chỉ ghi sổ khi lỗi thoát ra như một exception. Không đổi.
6. **Metric** `agentos_system_fault_held_total{door}` là biến của cả process; test đọc nó trong cùng pytest phải so delta.
7. **`terminal_run_status`** quyết định trạng thái cuối khi một item `for_each` (`on_item_error: continue`) bị giữ; chưa biết có phải `failed`. Phải nhìn kết quả chạy, không đoán.
8. **Lỗi tool của mock không có mã**: `tool_error_hook` chỉ ra `upstream_unauthorized`/`upstream_forbidden` cho 401/403; mọi trạng thái khác ra `McpCallError(reason="http", code="")` ⇒ `system`. Đúng với hub thật. Fixture 5xx / timeout không degrade sẽ giữ lệnh ghi và handoff phía sau.
9. Khối PG helpers nằm trong `_golden_fake_faults.py` dù không liên quan lỗi (tên file do B chọn, FILES TO WRITE không có file thứ hai). Docstring module nói rõ. Nếu muốn tách, đổi tên module sau, một chỗ re-export.

## Cách đọc ca đỏ (G4.3: một nhóm → một nguyên nhân tầng → kỳ vọng mới có căn cứ)

Bước 0 — loại đỏ do engine hỏng: chạy `bash scripts/test-eks.sh services/tests -k golden -n 8`. Nếu **mọi** ca của một file cùng đỏ với cùng một traceback (ImportError, AssertionError "FaultLedger answers only…", TypeError chữ ký) thì đó là lỗi engine ở mục 1, không phải ca.

Với từng ca đỏ do giữ lệnh, `run.error` (hoặc `steps.<bước>.status=failed`) có dạng:
`<bước>: McpCallActivityError: SystemFaultHeld: đã giữ lại lệnh ghi vì bước <S> (<server>.<tool>) lỗi hệ thống (<mã>).` hoặc `…SpawnRefused: SystemFaultHeld: đã giữ lại chuyển giao …`. Từ đó ghi bảng:

| File | id ca | bước lỗi gốc `<S>` | mã (`code` hoặc `reason`) | lớp (`run_faults.classify`) | bước bị giữ | kỳ vọng cũ → mới |
|---|---|---|---|---|---|---|

Chỉ đổi kỳ vọng khi **cả ba** đúng: (1) mã thuộc `system` hoặc `needs_person` theo `run_faults` (đọc `fixtures` của ca, không đoán); (2) bước `<S>` không khai `on_tool_error: degrade` trong pack đã biên dịch; (3) bước bị giữ thật sự là ghi (`effects: write`) hoặc handoff. Đổi: `run.status`, `steps.<bước bị giữ>.status` → `failed`, `writes` → số ghi thực sự ra ngoài trước lúc giữ, bỏ `outputs.<bước sau>` không còn chạy; `terminal_run_status` xem kết quả thật.

Ca đỏ mà một trong ba KHÔNG đúng = nghi lỗi engine hoặc lỗi nền tảng, **không** sửa kỳ vọng: ghi vào bảng "Nghi vấn" và báo lại.
Ca business (`not_found`, `forbidden`, `upstream_forbidden`, `invalid_arguments`, `conflict`, reason `not_permitted`) và ca degrade phải giữ nguyên (xanh). Một ca business mà đỏ ⇒ nghi `classify` hoặc fixture, dừng.

So với baseline: danh sách đỏ **trước** engine mới nằm ở `~/kiro-logs/2352-golden-before.txt` (Claude dán). Ca đỏ ở cả hai danh sách = đỏ có sẵn (G4.3.7), không thuộc việc này.

## Danh sách ca đã đổi (lượt 3, 2026-11-20 — sau lượt chạy golden của Claude: baseline `ci` 2 đỏ, nhánh 16 đỏ, 14 đỏ mới, `docs/_handoff/approvals-rejected-block-failed-runs-golden-red.md`)

Chưa chạy lại sau khi đổi (shell bị từ chối). Mỗi ca dưới đây đủ cả ba điều kiện: mã là `system` theo `run_faults.classify` (hub thật cho cùng mã: lỗi tool không có `_meta` code ⇒ `reason="http"`, `code=""`; `mcp_wire.tool_output` + `mcp_aegis_result.tool_error_hook` chỉ đặt mã cho 401/403 hoặc trạng thái khai `x-agentos-absent-on`); bước gốc là `for_each` `on_item_error: continue`, **không** khai `on_tool_error: degrade` (grep: pack W2 không có khoá này; trong thư viện chỉ `getOrderCheckSnapshot@1.1.0`, `jira_get_issue@1.1.0`, 2 tool `ict-product` khai); bước bị giữ là bước handoff **cuối cùng** của workflow (đọc thứ tự bước trong pack), nên không có bước nào sau nó mất kỳ vọng. Các kết luận (`s06a`/`s06c`/`s05a`/`s03a` …) chạy trước cửa giữ nên giữ nguyên.

| File | id ca | lỗi gốc (bước · tool · mock) | mã → lớp | bước bị giữ | kỳ vọng cũ → mới |
|---|---|---|---|---|---|
| `wf_ams_inc_03_1.jsonl` | `attachment_download_500_stops_for_ams` | `s02a_jira_get_attachment[0]` · `jira-files.jira_get_attachment` · mode `__server_error__` (HTTP 500) | `http`/`""` → system | `s06j_handoff` (→ W1-04) | `run.status` degraded → **failed**; `steps.s06j_handoff.status` succeeded → **failed**; `outputs.s06j_handoff.target_workflow` `wf_ams_w1_04` → `{"$present": false}` |
| `wf_ams_inc_03_1.jsonl` | `payment_history_read_failed_is_not_looked_up` | `s04a_get_payment_history[0]` · `lc-payment-read.getPaymentHistory` · record `PC-MOCK-0307` `$tool_error` 504 | `http`/`""` → system | `s06j_handoff` | như trên |
| `wf_ams_inc_03_2.jsonl` | `payment_history_read_failed_is_not_looked_up_no_voucher_read` | `s04a_get_payment_history[0]` · record `PC-MOCK-0329` 504 | `http`/`""` → system | `s06j_handoff` | như trên |
| `wf_ams_inc_21_1.jsonl` | `one_sku_fails_the_other_concludes` | `ict-boom-read.getShopStock` (SKU 99000109) · 404 `RSA_ADJUST_ORDER_SHOP_CODE_WRONG` | `http`/`""` → system (404 không khai absent) | `s05h_handoff` (→ W1-02) | `run.status` succeeded → **failed** (+ `run.error` `$present`); `steps.s05h_handoff.status` succeeded → **failed**; `outputs.s05h_handoff.target_workflow` `wf_ams_w1_02` → `{"$present": false}` |
| `wf_ams_sr_23_2.jsonl` | `h_rules_tool_not_routed` | `ict-promotion-read.getPromotionRulesByCode` (KM-MOCK-24) · 404 `no Route matched` (gateway chưa route tool) | `http`/`""` → system | `s03e_handoff` (→ W1-02) | `run.status` succeeded → **failed** (+ `run.error` `$present`); thêm `steps.s03e_handoff.status` = **failed**; `outputs.s03e_handoff.target_workflow` `wf_ams_w1_02` → `{"$present": false}` |
| `wf_ams_sr_24_1.jsonl` | `e_read_failed_504_is_not_orphan` | `lc-inventory-read` + `lc-booking-read` · 504 `UPSTREAM_TIMEOUT` | `http`/`""` → system | `s03d_handoff` (→ W1-02) | `run.status` succeeded → **failed** (+ `run.error` `$present`); thêm `steps.s03d_handoff.status` = **failed**; `outputs.s03d_handoff.target_workflow` `wf_ams_w1_02` → `{"$present": false}` |

Test đổi theo (cùng hành vi mới):
- `test_ams_2205_sr2401_pack.py::test_the_golden_has_a_case_per_conclusion_and_runs_offline`: tập `run.status` = `{succeeded, degraded, failed}` và đúng một ca `failed` = `e_read_failed_504_is_not_orphan` (kết luận `read_failed` vẫn có trong tập kết luận).
- `test_ams_2231_payment_history_types.py::test_the_golden_has_the_two_new_cases`: ca đọc lịch sử lỗi kỳ vọng `run.status` failed, `steps.s06j_handoff.status` failed, không có `target_workflow`; docstring module sửa câu "run degraded".
- **Test đột biến 2231 / 2252 không đổi.** Đỏ hiện tại của chúng chỉ là ca bị giữ thừa ra trong tập đỏ (`attachment_download_500_stops_for_ams`, `payment_history_read_failed*` trong "Extra items in the left set"). Sau khi đổi JSONL các ca đó xanh ở bản gốc. Đột biến vẫn phân biệt được: (a) bỏ mệnh đề `h_failed` ⇒ ca đọc lịch sử lỗi ra `state=ok` thay vì `lookup_error` (bước kết luận chạy TRƯỚC cửa giữ) ⇒ vẫn đỏ đúng ca đó; (b) `isConfirm` chỉ boolean ⇒ ca `paid_transfer_is_confirm_number_0*` đọc lỗi `schema` ⇒ `lookup_error` thay vì `ok` ⇒ đỏ đúng ca đó; (c) 2252 (bắt buộc mã / bỏ kiểm mã ticket) không chạm ca bị giữ (ảnh tải lỗi / lịch sử lỗi không tới bước so tiền). Không cần chọn ca mốc khác.
- `test_s3_w2_golden.py`: không đổi (các r8 test chỉ chạy golden; không test nào ghim kỳ vọng của 6 ca trên).

## KHÔNG đổi — cần quyết định / sửa ngoài FILES TO WRITE

1. **`wf_ams_sr_23_3.jsonl` — `g2_console_grant_revoked` và `g4_grant_revoked_ticket_incomplete`: KHÔNG đổi kỳ vọng; đã sửa mock ở tầng chung (lượt 4, B/Claude chọn).** Mock giờ cho câu trả lời lỗi kèm mã: `{"$tool_error": TEXT, "$tool_error_code": CODE}` (`tools/mcp_mock/contract.py`: `TOOL_ERROR_CODE_KEY`, `TOOL_ERROR_CODES` = `MCP_CALL_CODES`, `check_tool_errors` trong `validate_fixture`; mã sai / thiếu chữ / khoá thừa ⇒ `FixtureContractError`). Server MCP trả mã đó trong `_meta["io.agentos/error"]` (`server.py`, đúng dạng lỗi của SDK); engine giả đọc câu trả lời lỗi qua chính `mcp_wire.tool_output` của hub (`_golden_fake_engine.GoldenMocks.run`) nên ghi `McpCallError.code` như hub. Fixture `ict-einvoice-read.json` mode `__grant_revoked__` (2 tool) mang `"$tool_error_code": "forbidden"` = mã `mcp_gateway_deny.gateway_refusal` ghi cho 403 của cổng ⇒ `classify` = business ⇒ không giữ ⇒ kỳ vọng cũ (handoff W1-02, `succeeded`) đúng lại. Lệch còn lại: hub đọc mã `forbidden` qua `_meta` ra `reason="http"` (`TOOL_ERROR_REASONS` không có `forbidden`), còn `gateway_refusal` ghi `reason="auth"`; `classify` đọc `code` trước nên lớp như nhau; chữ lỗi giống hệt (pack gắn nhãn «chờ cấp quyền Console» theo chữ `not allowed on tools`). Nếu `report[].reason` của `for_each` hiện ở đâu đó trong ca g2/g4 thì có thể lệch — cần chạy để biết. Test: `test_mcp_mock_aegis_grants.py` (6 test mới, cuối file).
2. **`services/tests/test_s3_w2_inc032_pack.py:65-66`** (ngoài FILES TO WRITE) ghim `"payment_history_read_failed_is_not_looked_up_no_voucher_read": ("lookup_error", None, "degraded")` đọc từ JSONL ⇒ sẽ **đỏ** sau đổi của tôi. Cần đổi `"degraded"` → `"failed"` (một từ, cùng căn cứ với dòng 03_2 ở bảng trên). Chưa sửa vì không có quyền.
3. **Dòng E `failed_fields: expected 1 observed 0, path 'huma…'`** không thuộc 6 golden trên (không ca nào của chúng có `human_approvals: 1`); tôi coi đó là một trong 2 đỏ có sẵn của baseline. Nếu không phải, cần danh sách id ca đầy đủ (từ `scores.json`) để xử lý.
4. **Câu hỏi sản phẩm (không chặn):** INC-21.1 coi 404 `RSA_ADJUST_ORDER_SHOP_CODE_WRONG` ("Mã shop không đúng") là lỗi hệ thống vì tool không khai mã. Về nghĩa, đó là câu trả lời của nguồn (dữ liệu ticket sai). Nếu B muốn nó là business, cần khai trên contract (`x-agentos-absent-on` hoặc mã lỗi của tool) — sửa contract/thư viện, không sửa golden.

## Gate cần chạy sau lượt này

```
bash scripts/test-eks.sh services/tests/test_s3_w2_golden.py services/tests/test_ams_2205_sr2401_pack.py services/tests/test_ams_2231_payment_history_types.py services/tests/test_ams_2252_amount_rule.py services/tests/test_s3_w2_inc032_pack.py services/tests/test_ams_2084_sr232_pack.py services/tests/test_ams_2085_sr233_pack.py -o addopts=''
```
Kỳ vọng: còn đỏ `test_the_golden_passes_every_r8_gate[wf_ams_sr_23_3-fptshop]` (mục 1) và `test_s3_w2_inc032_pack` (mục 2), cộng 2 đỏ baseline.

## Gate cần chạy

```
ruff check services/tests/_golden_fake_faults.py services/tests/_golden_fake_engine.py
wc -l services/tests/_golden_fake_engine.py          # ≤ 800 (đo bằng grep: ~727)
bash scripts/test-eks.sh services/tests -k "golden or s1_w or s3_w or s2_h or hr_ or ams_" -n 8   # so danh sách đỏ với 2352-golden-before.txt
bash scripts/lint-guardrails.sh --staged             # size budget + env + guardrails của file test
```
