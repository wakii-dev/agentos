# ams-inc-12-1-aegis — G8 fix 7, phía AgentOS (#2302)

> 2026-11-20 · Đóng F-120 (P2) của G8 pass 5. Không commit / push, không sửa spec HTML, không đụng
> agentos-mcps / aegis, không sửa pack (không cần, nên không chạy `rebuild.sh`). **Không đổi mã nền tảng**:
> fix này chỉ thêm test. md5 4 file nền tảng trước = sau (bảng dưới). Dòng thêm không có IP / host / SĐT /
> email thật, không có dãy ≥ 9 chữ số.

## F-120 → cách sửa

**Lỗ cũ.** Hai dòng mang `upstream_code` trên đường thật không có test nào giữ:
`services/runtime/activities/mcp_call.py:421` (kwarg `upstream_code=` khi activity dựng `McpCallActivityError`)
và `services/runtime/tools/mcp_file_input.py:187` (`mask_content_echo` giữ `upstream_code`). Test ranh giới
cũ thay `GoldenMocks.run` rồi gọi thẳng `refused_for_item_actor`, nên đi vòng qua chuỗi except của hub và
qua activity. Test Temporal cũ thì tự dựng `McpCallActivityError(upstream_code=…)`.

**Cách sửa đã chọn: chạy activity `mcp_call` thật, PG-free. Không tách helper.** Gợi ý ban đầu là tách kwargs
của chỗ raise thành hàm thuần (`McpCallActivityError.from_hub`) rồi test hàm đó. Fix này làm khác vì hai lý do:

1. Test hàm tách ra **không giữ được chỗ gọi**. Nếu activity quay lại raise trực tiếp không qua helper
   (mutation "bỏ qua helper"), test helper vẫn xanh. Muốn đỏ thì phải thêm test đọc AST của activity, loại test
   này giòn. Khi chạy chính activity, mọi cách làm mất trường (bỏ kwarg, raise không qua helper, gán `""`)
   đều đỏ, vì test chỉ nhìn kết quả.
2. **Ngân sách kích thước.** `mcp_call.py` có 499/500 dòng. Thêm classmethod rồi gộp chỗ raise vẫn ra
   +3 dòng, tức 502, vượt ratchet. Muốn vừa thì phải gộp docstring khác, đó là refactor ngoài phạm vi. Chỉ
   thêm test thì mã nền tảng giữ nguyên byte-for-byte.

Activity chạy được không cần PG vì mọi lần đọc DB của nó đều qua một vài cửa có tên rõ. Test chỉ thay đúng các
cửa đó:

- Bên activity: ledger `store` trong bộ nhớ (claim luôn mới, ghi giữ lại), `zone_lookup`, `gating_approval`,
  `acting_identity`, `activity_audit`.
- Bên hub: `resolve_tool_policy` / `with_usage_strategy` (đọc policy từ PG), `_resolve_token` (danh tính cố
  định), `resolve_file_inputs` (tệp được đổi thành base64 trên bản sao, như AD-34), và socket
  (`mcp_wire.call_tool` đưa lời đáp `isError` vào `mcp_wire.tool_output` **thật**).

Mọi thứ còn lại chạy thật, theo đúng thứ tự: `mcp_call` → `call_tool` → `_dial` (nhánh aegis) → `tool_output` →
`tool_error_hook` → `mask_content_echo` → `scrub_secrets` → `refused_by_system` → `refused_for_item_actor` →
`stale_sign_in_refusal` → `_redact` / `park_if_person_wait` / chỗ raise của activity → `encode_failure` /
`decode_failure` với `build_data_converter()` (`SafeSizePayloadCodec`), bọc như `ActivityError` của Temporal →
`item_error_fields`.

**Test mới** `services/tests/test_ams_2302_inc121_upstream_code_path.py` (3 test, khoảng 1,4 s, chạy được với
`--noconftest` và plainrun):

| Test | Kịch bản | Ghim |
|---|---|---|
| `test_the_activity_raise_carries_the_code_across_temporal` | PIS 403, thân ABP `{"error":{"code":"PISCoreAPI:00404","message":…}}` | `item_error_fields(decoded) == {reason: not_permitted, code: upstream_forbidden, upstream_code: PISCoreAPI:00404}`; `non_retryable`; lỗi bước, lỗi sau khi decode và `cause` đều không có `PISCoreAPI` hay message của hệ thống |
| `test_the_hub_masks_an_echoed_file_and_keeps_the_code` | lời gọi có tệp (`img`); upstream trích lại tệp ở trường đầu, mã nằm sau | spy trên `mask_content_echo` xác nhận nhánh echo **đã chạy** (`== [True]`), mã vẫn tới được `item_error_fields`, nội dung tệp không có trong lỗi |
| `test_the_hub_scrubs_an_echoed_token_and_keeps_the_code` | upstream trích lại bearer | spy trên `scrub_secrets` xác nhận đã dựng lỗi mới, mã vẫn giữ, token không có trong lỗi |

Spy có tác dụng như điều kiện tiên quyết. Nếu sau này định dạng lời đáp làm nhánh echo không chạy nữa, test đỏ
thay vì xanh mà không kiểm gì.

**Test PG (chỉ chạy trên EKS)**: thêm `test_a_system_error_code_rides_the_step_error_details` vào
`services/tests/test_mcp_call_activity.py`. Test này dùng fixture `seeded` (PG thật), monkeypatch `call_tool`
để ném `McpCallError` final có `upstream_code`, rồi ghim
`details[0] == {"reason","code","upstream_code"}` và `non_retryable`. Ở máy local, plainrun bỏ qua test này
(cần `pg_store`). **Chưa chạy**, phải chạy trong bộ test EKS.

### Phát hiện khi viết test (không sửa trong fix này, ghi để quyết)

Hook aegis cắt chữ lỗi còn `text[:300]` (`mcp_aegis_result.py:215`), còn `_CONTENT_ECHO` cần một đoạn base64
liền ≥ 256 ký tự. Phần đầu `call failed, status: 403, response: ` đã chiếm 36 ký tự. Vì vậy nhánh echo của
`mask_content_echo` trên lỗi 401 / 403 của aegis **chỉ bắt được** khi nội dung tệp bắt đầu trong khoảng
44 ký tự đầu của thân lỗi (vd trường đầu có tên ≤ 3 ký tự, như test dùng). Với khuôn ABP
`{"error":{"code":…,"message":"<echo>"}}`, đoạn base64 trong 300 ký tự chỉ còn khoảng 218 ký tự, nên không bị
che. Đây không phải lỗi của `upstream_code`: mã vẫn đi đúng ở cả hai nhánh. Nhưng một đoạn dưới 256 ký tự của
tệp có thể lọt vào chữ lỗi khi strategy là `user` (dưới `item_actor_sso` thì chữ lỗi bị thay bằng câu trung
tính nên không lọt). Hành vi này có từ AD-34, không do #2302. Đề xuất mở issue `kind::tech-debt` P3 `area::security`
nếu orchestrator thấy cần. Fix này không sửa, vì đây là ngưỡng của tầng file input, ngoài phạm vi F-120.

## File đổi

- Mới: `services/tests/test_ams_2302_inc121_upstream_code_path.py` (183 dòng).
- Sửa: `services/tests/test_mcp_call_activity.py` (299 → 321 dòng, +1 test PG).
- Báo cáo này.
- Không đổi: mã nền tảng, pack, golden, spec HTML, `test_ams_2302_inc121_pis_403.py`.
- `git add -A` (theo gate) cũng stage `docs/_handoff/ams-inc-12-1-aegis-g8-pass5.md` (báo cáo review pass 5,
  trước đó untracked; fix này không sửa nội dung file đó).

## Đột biến

Script `scratchpad/fix7/bin/mut7.py`. Script thay đúng một chỗ trong file repo, chạy plainrun module mới rồi
trả file về như cũ, và assert md5 sau bằng trước cho từng đột biến.

| Đột biến | Chỗ | Kết quả |
|---|---|---|
| M1 bỏ kwarg `upstream_code=` khi activity raise | `mcp_call.py:421` | **đỏ 3/3** |
| M2 `mask_content_echo` không giữ `upstream_code` | `mcp_file_input.py:187` | **đỏ 1** (`…_echoed_file…`) |
| M3 activity raise không lấy trường từ lỗi của hub (`upstream_code=""`; tương đương "bỏ qua helper") | `mcp_call.py:421` | **đỏ 3/3** |
| M4 `scrub_secrets` không giữ `upstream_code` | `mcp_credentials_call.py:92` | **đỏ 1** (`…_echoed_token…`) |
| M5 hub bỏ qua `mask_content_echo` (`unechoed = exc`) | `mcp_client_hub.py` (chuỗi except) | **đỏ 1** (`…_echoed_file…`) |

Không đột biến: xanh 3/3. md5 sau khi trả file (8 ký tự đầu; bản đủ ở `fix7/md5_before.txt`, so bằng `diff` ⇒ không lệch):

```
c1891579… services/runtime/activities/mcp_call.py
70b767ef… services/runtime/tools/mcp_file_input.py
69daec56… services/runtime/tools/mcp_credentials_call.py
eb863194… services/runtime/tools/mcp_client_hub.py
534ad0c3… …/packs/ams-w3-finance-reconciliation.json
PLATFORM_MD5_UNCHANGED
```

## Gate (chạy thật)

`PY=~/.cache/ams-usecase-aegis/venv/bin/python`, worktree `wt-inc-12-1`.

```
$ plainrun services.tests.test_ams_2302_inc121_upstream_code_path   passed 3 failed 0
$ pytest --noconftest -o addopts='' …/test_ams_2302_inc121_upstream_code_path.py   3 passed in 1.42s
$ plainrun services.tests.test_mcp_call_activity          passed 4 failed 0 skipped(needs conftest fixture) 14
$ plainrun services.tests.test_ams_2302_inc121_pis_403    passed 22 failed 0
$ plainrun services.tests.test_s1_w3_golden               passed 24 failed 0
$ plainrun services.tests.test_ams_2302_inc121_monitor    passed 6 failed 0
$ plainrun services.tests.test_ams_2082_item_errors       passed 10 failed 6   (6 đỏ có sẵn, giống ci: plainrun
      không chạy fixture autouse — test_any_other_gateway_403_keeps_the_r4_sentence ×3,
      test_unusable_sign_in_is_read_whole_ignoring_case_and_space, test_unusable_sign_in_parks_for_that_person,
      test_upstream_403_is_neutral_and_final)
$ PY score121.py services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl <out>
rc=0 · scorer exit 0 | passed True
metrics {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0,
         "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
$ uvx ruff@0.8.6 check services/tests/test_ams_2302_inc121_upstream_code_path.py services/tests/test_mcp_call_activity.py
All checks passed!
$ git add -A && bash scripts/lint-guardrails.sh --staged        ALL CLEAN
$ bash scripts/secret-scan.sh --staged                           BLOCK=0  WARN=0  INFO=0  CLEAN
$ git diff --cached 1317fcef | grep '^+' | grep -cE '(^|[^0-9])[0-9]{9,}([^0-9]|$)'    0
$ TMPDIR=<scratchpad>/fix7 bash compare_tests.sh test_ams_2302_inc121_upstream_code_path test_mcp_call_activity \
      test_mcp_wire test_mcp_item_actor_sso test_ams_2082_item_errors test_ams_2302_inc121_pis_403
rc=0
== đỏ MỚI trên nhánh (không có trên ci):            (trống — 0)
== đỏ có sẵn trên ci, nhánh đã hết:                 (trống)
```

Đã chạy lại ruff / guardrails / secret-scan sau khi thêm báo cáo này (xem cuối phần "Việc còn lại").
Kích thước: `mcp_call.py` 499, `mcp_client_hub.py` 500 (không đổi). Test mới 183, `test_mcp_call_activity.py`
321, đều dưới 800.

## Quyết định cho spec (orchestrator đồng bộ; không mục nào cần hỏi lại)

1. **AD-62, sửa mục (5)** (thay câu «(5) `scrub_secrets` và `mask_content_echo` (hai chỗ dựng lại
   `McpCallError`) giữ trường này.»):
   > (5) `scrub_secrets` và `mask_content_echo`, hai chỗ dựng lại `McpCallError` trong chuỗi except của hub,
   > giữ trường này. Bằng chứng (G8 fix 7, F-120): `test_ams_2302_inc121_upstream_code_path.py` chạy activity
   > `mcp_call` thật → `call_tool` / `_dial` / `tool_output` / `tool_error_hook` thật → chuỗi except thật →
   > failure converter có codec triển khai → `item_error_fields`. Có một case upstream trích lại tệp đính kèm
   > (spy xác nhận `mask_content_echo` đã dựng lỗi mới) và một case trích lại bearer (`scrub_secrets`). Đột biến
   > bỏ `upstream_code` ở `mask_content_echo` ⇒ đỏ 1; ở `scrub_secrets` ⇒ đỏ 1; hub bỏ qua `mask_content_echo`
   > ⇒ đỏ 1. Lưu ý phạm vi: hook aegis cắt chữ lỗi còn 300 ký tự, nên nhánh echo trên lỗi 401 / 403 của aegis
   > chỉ chạy khi nội dung tệp bắt đầu trong khoảng 44 ký tự đầu của thân lỗi. Trường hợp không chạy thì lỗi
   > giữ nguyên đối tượng gốc, và `upstream_code` cũng còn nguyên.
2. **AD-62, thêm vào «Bằng chứng»**: chỗ activity raise (`mcp_call.py`, kwarg `upstream_code=`) được giữ bởi
   cả 3 test của module mới (đột biến bỏ kwarg ⇒ đỏ 3/3). Test PG
   `test_mcp_call_activity::test_a_system_error_code_rides_the_step_error_details` đã thêm, **chạy trên EKS**.
   Mã nền tảng không đổi trong fix 7: không tách helper, vì test activity thật đã giữ được cả chỗ gọi, và
   `mcp_call.py` đã ở 499/500 dòng.
3. **AD-62, Why not caught before** thêm: «test ranh giới đi vòng chuỗi except của hub và activity (F-120,
   pass 5); đã bù bằng test activity thật PG-free ở fix 7».
4. T-10: G8 pass 5 xong (P2 1: F-120), fix 7 xong. Danh sách test PG cần chạy trên EKS thêm
   `test_mcp_call_activity` (test mới).
5. (Tuỳ orchestrator) Mở issue tech-debt cho ngưỡng 300 / 256 ký tự của nhánh echo (mục «Phát hiện» ở trên).

## Việc còn lại cho orchestrator

1. Đồng bộ spec theo «Quyết định cho spec» 1–4.
2. Chạy bộ test EKS (có `test_mcp_call_activity`, `test_mcp_item_actor_sso`, `test_ext_t12_retry_ownership`)
   và so danh sách đỏ với `ci`. E2E T-11 như cũ.
3. Dọn: đã xoá `fix7/out121` và thư mục tạm của compare. Scratchpad `fix7/` chỉ còn `bin/mut7.py`,
   `md5_before.txt`, `mut7.txt`, `compare.txt`, `score121.txt`.
