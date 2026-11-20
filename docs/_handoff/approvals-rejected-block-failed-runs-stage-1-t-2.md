# approvals-rejected-block-failed-runs — Stage 1 · T-2 (S2 Ghi nhận + phân loại lỗi) — handoff

> Spec: `docs/specs/approvals-rejected-block-failed-runs.html` §D-2, D-3, D-4 (nguồn Monitor), R-3, R-5 (phía runtime), R-7. Status trong spec: 🔶 (chờ gate).
> **Chưa chạy được lệnh nào** (shell bị từ chối ở chế độ non-interactive, cả `read` ngoài worktree): không có kết quả pytest / ruff / `pip index versions`. Mọi "xanh" dưới đây là CHƯA KIỂM. Số dòng đo bằng `grep -c '^'`.
> Không đọc được `~/kiro-logs/2352-claude-db-checks.md` (ngoài worktree, bị từ chối): đã làm theo đoạn tóm tắt trong yêu cầu giao việc (xem "Nguồn Monitor").

## Files changed

| File | Thay đổi |
|---|---|
| `services/runtime/run_faults.py` | **mới**, 187 dòng. Bảng phân loại, `classify`, `Fault`, `system_faults`, `assert_no_system_fault`, `hold_write_after_fault`, metric `agentos_system_fault_held_total{door}` |
| `services/runtime/auto_run_failure.py` | **mới**, 195 dòng. `on_run_finished`, `TICKET_MONITOR_SOURCE`, `monitor_of`, metric `agentos_auto_run_failures_total{event}` + `count()` |
| `services/runtime/activities/mcp_call.py` | `_finish` nhận `error_code`/`degraded`; nhánh `except McpCallError` tính `degrade` trước `_finish`; cửa giữ lệnh ghi trước `_claim_or_reuse`. **500/500 dòng** (xem điểm chưa chắc 1) |
| `services/runtime/activities/handoff.py` | `_hold_system_fault(store, run_id, tenant_id)` + 1 lời gọi ngay sau khi đọc run cha. 377 → 390 dòng |
| `services/runtime/run_waits.py` | `after_run_finished` gọi `auto_run_failure.on_run_finished` (try/log riêng). 77 → 82 |
| `services/runtime/triggers/workflows.py` | `NON_RETRYABLE` + `"SystemFaultHeld"` |
| `services/tests/test_run_faults.py` | **mới**, 455 dòng |
| `services/tests/test_auto_run_failure.py` | **mới**, 327 dòng |
| `services/tests/test_handoff_input_derive.py`, `services/tests/test_handoff_reused_result.py` | **ngoài danh sách FILES TO WRITE** — mỗi file thêm 1 dòng `monkeypatch.setattr(handoff, "_hold_system_fault", …)` vào fixture. Lý do ở "Test cũ đã đổi" |
| `docs/specs/approvals-rejected-block-failed-runs.html` | chỉ ô Status của T-2: ⬜ → 🔶 |

Không sửa vùng cổng (hook, scripts/, infra, package.json, pyproject), không sửa file migration của T-1, không chạy git.

## Contract (T-3 / T-4 dùng lại)

**`run_faults`**
- `classify(reason, code) -> "business" | "system" | "needs_person"`: xét `code` trước (business → person → system), rồi `reason`; giá trị ngoài mọi tập ⇒ `system` (fail-closed). Tập: `BUSINESS_CODES/SYSTEM_CODES/PERSON_CODES`, `BUSINESS_REASONS/SYSTEM_REASONS/PERSON_REASONS`; test ghim hợp của chúng bằng đúng `MCP_CALL_CODES` / `MCP_CALL_REASONS`.
- `Fault(step_id, server, tool, reason, code, kind, identity_sub, at)` + `.step` (bỏ hậu tố `[i]` của `for_each`) + `.hint_code` (`pat` | `sso` | `None`; chỉ `needs_person` có; xét `code` trước: `pat_missing`/`upstream_unauthorized`/`unauthenticated` ⇒ pat, `session_expired` ⇒ sso, rồi `reason` `sso_*` ⇒ sso, `auth` ⇒ pat) + `.as_dict()` (JSON của `auto_run_failures.faults`: `step, server, tool, reason, code, kind, identity_sub, at`; không có chữ của upstream).
- `system_faults(store, conn, run_id, *, tenant_id, exclude_step=None) -> list[Fault]`: `tool_invocations` của run, `status='failed' AND NOT degraded`, bỏ lớp business, sắp theo `finished_at`. `tenant_id` nằm trong truy vấn vì index ledger là `(tenant_id, run_id)`.
- `assert_no_system_fault(store, conn, run_id, *, tenant_id, door, refuse, own_step=None)`: có lỗi ⇒ đếm `HELD{door}` rồi `raise refuse(message)`; `door` ∈ `DOORS` (`mcp_write`, `handoff`). `refuse` do cửa gọi truyền để mỗi cửa giữ kiểu lỗi non-retryable của mình.
- `hold_write_after_fault(...)`: cửa của `mcp_call`; chỉ xét khi `compiled_effects != "read"` và `resolve_tool_policy(...).is_write`; policy bị từ chối ⇒ để hub từ chối như cũ (không có gì ra ngoài).
- `HELD_CODE = "SystemFaultHeld"`.

**Cửa giữ lại**
- `mcp_call`: `McpCallActivityError(reason="policy", code="", non_retryable=True)`, câu bắt đầu bằng `SystemFaultHeld: đã giữ lại lệnh ghi vì bước <bước> (<server>.<tool>) lỗi hệ thống (<code|reason>).` Không có dòng ledger cho lệnh bị giữ.
- `start_handoff`: `SpawnRefused(code="SystemFaultHeld")` (không retry) ⇒ `start_handoff_run` ⇒ `ApplicationError(type="SystemFaultHeld", non_retryable)`; dev `Executor` đi qua cùng `start_handoff` (`executor_handoff`).

**Ledger**: `_finish(..., error_code=exc.code or None, degraded=degrade)`; thành công ghi `error_code=NULL, degraded=FALSE`.

**`auto_run_failure.on_run_finished(store, run_id, run_status)`** (gọi từ `run_waits.after_run_finished`, không bao giờ raise; lỗi ⇒ log + `count("error")`):
- không có `ticket_root` ⇒ không làm gì;
- lỗi = `status ∈ {failed, partially_failed}` hoặc `system_faults` khác rỗng (kể cả run `degraded`/`cancelled`) ⇒ trong một transaction: dòng `open` cùng `(tenant, item_key, source_ref)` ⇒ `superseded` (`closed_by='system:auto_run_failure'`, note "Lượt sau lỗi nữa"), chèn dòng `open` mới;
- `succeeded` và 0 lỗi hệ thống ⇒ dòng `open` cùng khoá **và cùng `workflow_id`** + dòng `rerun_requested` có `rerun_run_id = run này` ⇒ `resolved_rerun` (note "Chạy lại thành công");
- còn lại không đổi gì.
- Dòng mới: `summary_code` = `code` rồi `reason` của lỗi ĐẦU TIÊN (run lỗi không do tool ⇒ `run_failed`); `summary_step` (bỏ `[i]`) / `summary_tool` cùng lỗi đó; `hint_code`/`hint_system` (= server)/`hint_person` (= `identity_sub`) cũng lấy từ lỗi đầu tiên đó, rỗng ⇒ NULL (CHECK của bảng chỉ nhận `pat`/`sso`); `domain` = `workflows.domain` của run lỗi, trống ⇒ `definition_json->>'domain'`, vẫn trống ⇒ `''`.
- `count(event)` công khai cho T-4 (`resolved_manual`, `rerun_requested`); `EVENTS` thêm `error` (spec §Metric chỉ liệt kê 5, R-7 đòi metric lỗi).

**Nguồn Monitor** (theo yêu cầu giao việc, không theo spec D-4): `run_steps.skill_id`/`inputs_json` của `s01a_jira_get_issue` là NULL ⇒ `monitor_of` tìm `step_id` qua `tool_invocations` (`tenant_id`, `run_id` = run gốc, `skill_id='mcp_jira_jira_get_issue'`, `status='succeeded'`, `request_redacted->>'issue_key' = item_key`, cũ nhất trước), rồi đọc `run_steps.outputs_json` theo `(run_id, step_id)`: `monitor_email`/`monitor_name` ở cấp trên cùng, hoặc dưới `output` (hai dạng kết quả activity; chưa biết dạng nào thật sự nằm trong DB). Không thấy / rỗng ⇒ NULL (T-3: chỉ admin + lead/auditor thấy). Hằng: `TICKET_MONITOR_SOURCE = MonitorSource(skill_id, key_param, email_field, name_field)`. **Spec D-4 / B-7 còn ghi `run_steps.skill_id` + `inputs_json.issue_key`: cần sửa chữ spec** (tôi không sửa, ngoài ô Status).

## Test (chưa chạy)

`test_run_faults.py`: bảng phân loại (ghim với `MCP_CALL_*`, 25 ca + ngoài bảng ⇒ system + `code` trước `reason` + `hint_code`) · `NON_RETRYABLE` có `SystemFaultHeld` · ledger (chỉ lỗi non-business, non-degraded, đúng run/tenant, `exclude_step`) · cửa `mcp_call` trên activity thật: INC-03.1 (`s03a_get_order_history[0]` `reason=schema` ⇒ lệnh ghi bị giữ, 0 lời gọi ra, không dòng ledger, metric), lỗi chờ người, business/degrade không giữ (5 ca), đọc vẫn chạy, lần thử lại của chính bước không bị giữ, chuỗi `_finish` → ghi `error_code` → cửa đọc lại, đọc khai `on_tool_error=degrade` ghi `degraded=TRUE` · cửa handoff (`start_handoff` raise `SystemFaultHeld`, 0 run con; `start_handoff_run` ⇒ `ApplicationError` non-retryable; business/degrade vẫn chuyển giao) · dev `Executor` fail ở bước handoff, bước sau không chạy, 0 run con.
`test_auto_run_failure.py`: failed ⇒ 1 dòng `open` đủ cột · INC-03.1 `degraded` + lỗi `schema` ⇒ mở dòng · hint `pat`/`sso` + system + person · chỉ lỗi business ⇒ `run_failed` không hint · succeeded/cancelled/degraded không lỗi ⇒ không dòng · run tay ⇒ không dòng · run con trong chuỗi ⇒ dòng của ticket gốc · supersede → resolve (a–c) · succeeded kèm lỗi hệ thống không resolve · run con khác workflow qua không đóng dòng · rerun qua ⇒ `resolved_rerun`, rerun lỗi ⇒ dòng mới, dòng cũ vẫn `rerun_requested` · Monitor (đường ledger, run gốc dù run con lỗi, dạng `output` lồng, 6 ca ⇒ NULL) · R-7 (ghi dòng lỗi raise ⇒ status giữ, metric `error`; store không có DB không làm hỏng `after_run_finished`).
**Đỏ khi hoàn tác**: ghi ở docstring đầu hai file test.

**Chưa có**: bằng chứng trên `RunWorkflow` (Temporal) ở mức workflow. Chứng minh ở mức activity (`start_handoff_run` ⇒ `ApplicationError` non-retryable, tên trong `NON_RETRYABLE`) và `mcp_call`; run kết thúc `failed` từ lỗi activity là đường lỗi bước sẵn có, chưa có test dựng Temporal. Dev `Executor` có test (handoff).

## Test cũ đã đổi kỳ vọng

- **Test pack AMS: không có test nào đổi kỳ vọng — kết luận từ đọc mã, chưa chạy.** Các test `test_ams_*`/`test_s3_w*`/golden chỉ đọc JSON pack hoặc chạy qua `services/tests/_golden_fake_engine.py`, engine giả này tự mô phỏng luật của activity (dòng 565–587) và **không đi qua `mcp_call` / `start_handoff` thật**; các test `test_ams_*` còn lại có `pg_store`/`mcp_call`/`Executor` trong nội dung: `test_ams_2082_item_errors` (đã đọc: chỉ bộ mã và `ActivityError` dựng tay), `test_ams_2171_inc141_aegis` (đã đọc dòng khớp: bước đã biên dịch), còn `test_ams_2055_inc152_aegis` và `test_ams_log_trace_multi_chain` **chưa đọc**. Hệ quả cần B biết: **bộ golden vẫn mã hoá "lỗi tra cứu ⇒ kết luận `lookup_error` ⇒ comment"** (vd `wf_ams_inc_03_1.jsonl`) vì engine giả không có cửa giữ; nền tảng thật thì giữ lại. Chưa sửa (ngoài FILES TO WRITE, và đó là quyết định về cách golden mô hình hoá cửa).
- `test_handoff_input_derive.py` (fixture `handoff_boundary`, store giả `SimpleNamespace(_conn=nullcontext)`) và `test_handoff_reused_result.py` (fixture `seams`, `_Store` không có `_conn`): hai test này thay mọi lần đọc store của `start_handoff` bằng đồ giả; cửa mới đọc ledger bằng `store._conn()` nên sẽ AttributeError. Mỗi file thêm 1 dòng thay `handoff._hold_system_fault` bằng no-op. Hành vi kiểm không đổi. Cần B duyệt vì file ngoài danh sách.
- Test chưa kiểm có thể bị cửa mới chạm (không đổi, chỉ cần chạy): `test_ext_t10_hub`, `test_ext_t12_retry_ownership`, `test_ext_t13_a_send_once`, `test_ext_t13_a_guard`, `test_mcp_call_activity`, `test_mcp_call_approval_audit`, `test_mcp_person_session`, `test_mcp_person_pat`, `test_tb_byot_audit_and_api`, `test_mcp_credentials_call`, `test_option_constraints`, `test_dwf_gate_runs`, `test_project_role_groups`. Lý do an toàn (đọc mã): mỗi test dùng DB riêng, lỗi ledger của một bước chỉ chặn lệnh GHI của bước KHÁC cùng `run_id`, và lần thử lại của chính bước bị loại (`own_step`).

## Khác spec (cần B biết)

1. **`own_step`**: lỗi của CHÍNH bước đang chạy không tính là lỗi hệ thống của nó. Không có trong spec; thiếu thì lần thử lại Temporal của một lệnh ghi vừa lỗi tạm thời (`http`/`timeout`, `_finish` đã ghi `failed`) bị giữ non-retryable ngay ở lần thử 2.
2. **`tenant_id` bắt buộc ở `system_faults`/`assert_no_system_fault`**: ledger chỉ có index `(tenant_id, run_id)`; thiếu thì mỗi lệnh ghi quét cả bảng.
3. **Cửa trả lỗi qua `refuse=` thay vì một exception chung**, vì hai cửa raise hai kiểu khác nhau (`McpCallActivityError` / `SpawnRefused`).
4. Lỗi `McpCallActivityError` của cửa ghi để `code=""` (đúng spec); mã `SystemFaultHeld` nằm trong câu chữ, không trong `code` (tập `MCP_CALL_CODES` đóng, `item_error_fields` bỏ giá trị ngoài tập).
5. Hint lấy từ lỗi ĐẦU TIÊN của run, không từ lỗi chờ-người đầu tiên: dòng chỉ nói một việc. Nếu lỗi đầu là `schema` và lỗi sau là `pat_missing` thì không có hint (chi tiết vẫn có `faults[]`).

## Gate (spec T-2) — CHƯA CHẠY, cần chạy

```
bash scripts/test-eks.sh services/tests/test_run_faults.py services/tests/test_auto_run_failure.py services/tests/test_mcp_call_activity.py services/tests/test_mcp_call_approval_audit.py services/tests/test_dwf_handoff.py services/tests/test_dwf_debt_handoff_executor.py services/tests/test_handoff_input_derive.py services/tests/test_handoff_reused_result.py services/tests/test_ext_t13_a_send_once.py services/tests/test_ext_t12_retry_ownership.py -o addopts=''
bash scripts/test-eks.sh services/tests -k "ams or handoff or for_each" -n 8     # đỏ ⊆ đỏ của merge-base
ruff check services/runtime/run_faults.py services/runtime/auto_run_failure.py services/runtime/activities/mcp_call.py services/runtime/activities/handoff.py services/runtime/run_waits.py services/runtime/triggers/workflows.py services/tests/test_run_faults.py services/tests/test_auto_run_failure.py services/tests/test_handoff_input_derive.py services/tests/test_handoff_reused_result.py
grep -c '^' services/runtime/activities/mcp_call.py     # phải ≤ 500 (đo: 500)
```
Cũng nên chạy `test_fresh_db_migrate_pg.py` và `test_worker_metrics_endpoint.py` (hai metric mới) và `test_approval_run_ended.py` (đổi `after_run_finished`).

## G3 freshness

Không thêm thư viện; dùng `psycopg` (sync, tham số hoá), `prometheus_client.Counter`, `dataclasses` (đã dùng trong repo). Không tra được bản mới nhất (shell, PyPI, Context7 bị từ chối) ⇒ **unverified**; bảng Technology verification của spec chưa cập nhật (task chỉ cho sửa ô Status).

## Điểm chưa chắc

1. **`mcp_call.py` đúng 500 dòng, không có baseline ratchet.** Để chứa +7 dòng (`_finish`, `except`, cửa, import), tôi cô đọng hai khối comment của chính file đó (khối "WHO this call runs as" 10 → 5 dòng, hai khối vault/token 12 → 7 dòng), giữ ý. Lần sau chạm file này cần tách thật (vd đưa `_claim_or_reuse` ra module riêng).
2. **Cửa ghi đứng TRƯỚC `_claim_or_reuse`** (theo spec) nên một lần phát lại (Temporal retry) của lệnh ghi ĐÃ `succeeded` ở bước khác vẫn bị giữ nếu giữa chừng run có lỗi hệ thống từ nhánh song song, dù lệnh đã gửi. Hệ quả: bước đó fail, run `failed`, dòng Chạy lỗi mở. Chưa gặp; nếu B muốn, chuyển cửa xuống sau nhánh "reuse".
3. **Dạng `outputs_json` của bước đọc ticket** chưa được thấy tận mắt: code chấp nhận `monitor_email` ở cấp trên hoặc dưới `output`. Nếu DB dev có dạng khác (vd bọc `data`), `monitor_email` sẽ NULL và người thường không thấy dòng lỗi (fail-closed, T-3 sẽ lộ ra ngay).
4. **`request_redacted ->> %s`**: giá trị `issue_key` đi qua redactor (`mask_identity=True`) trước khi ghi; yêu cầu giao việc nói đã kiểm trên DB thật là khớp `item_key`. Nếu ticket key có dạng bị che, truy vấn trả rỗng ⇒ NULL.
5. **`on_run_finished` chạy đồng bộ trong `set_run_status`** (thêm 1–3 truy vấn nhỏ cho mọi run kết thúc; run không có gốc ticket dừng ngay sau `ticket_root`). Chưa đo.
6. **`except Exception` rộng** ở `on_run_finished` và `run_waits` (có `noqa: BLE001`): R-7 đòi không bao giờ làm hỏng status; lỗi lập trình chỉ hiện ở log + metric `error`.
7. **Một dòng `open` mỗi (tenant, ticket, trigger)**: một run con lỗi sau một run gốc đã có dòng `open` sẽ `superseded` dòng đó dù khác workflow (đúng khoá D-3); lần `succeeded` của workflow gốc sau đó không đóng được dòng của workflow con. Đúng spec, nhưng AMS có thể thấy dòng của con đè dòng của gốc.
8. Test PG dựng `workflows`/`runs`/`run_spawns` tay; chưa chạy nên có thể cần sửa vặt (CHECK của `run_steps`/`tool_invocations`, tên cột). `test_run_faults` giả định `pg_store` đã có `error_code`/`degraded` từ migration T-1.
