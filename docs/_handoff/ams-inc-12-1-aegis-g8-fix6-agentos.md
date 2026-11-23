# ams-inc-12-1-aegis — G8 fix 6, phía AgentOS (#2302)

> 2026-11-20 · Sửa F-100, F-101, F-102, F-104 của G8 pass 4 theo quyết định user cùng ngày. F-103
> (agentos-mcps) do agent khác làm. Không commit / push, không sửa spec HTML, không đụng agentos-mcps / aegis.
> Pack W3 chỉ sinh qua `rebuild.sh` của `~/.cache/ams-usecase-aegis/inc-12-1-scripts/` (không sửa tay).
> Dòng thêm không có IP / host / SĐT / dãy ≥ 9 chữ số thật. Các SĐT mẫu của case F-102 được dựng lúc chạy
> (`PHONE_FORMS` trong `_w3_inc121_doubles.py`). Bản script trước khi sửa nằm ở scratchpad `fix6/scripts.before/`.

## F-x → cách sửa → bằng chứng

Đột biến chạy bằng `fix6/bin/mut6.py`. Script thay chữ trong file repo, chạy test hoặc golden, rồi trả file về
như cũ. md5 của pack W3 trước và sau khi chạy giống nhau: `534ad0c3…`.

| # | Sửa ở đâu (tầng) | Cách sửa | Bằng chứng · đột biến |
|---|---|---|---|
| F-101 (P1) | **Nền tảng, tầng generic** (Tool + Validation): `workflow_step_policy.py`, `tools/mcp_aegis_result.py`, `tools/mcp_client_hub.py` (`McpCallError`), `tools/mcp_item_actor_sso.py`, `activities/mcp_call.py`, `tools/mcp_credentials_call.py`, `tools/mcp_file_input.py`. Pack: `s04b_pis_facts` | (1) Regex đặt **một chỗ**: `workflow_step_policy.UPSTREAM_CODE_RE = ^[A-Za-z]{1,32}:[0-9]{5}$`. Module này thuần nên chạy được trong sandbox workflow; parser aegis import hằng từ đây. (2) Thêm `mcp_aegis_result.upstream_code(text)` vào module vốn là chỗ duy nhất parse chữ lỗi aegis. Hàm đọc thân JSON sau `response:` và lấy `code` hoặc `error.code` (khuôn ABP). Mã chỉ được giữ khi khớp nguyên regex. Message, details và validationErrors không bao giờ được lấy. `tool_error_hook` (401 / 403) ghi mã vào trường mới `McpCallError.upstream_code`. (3) Trường đi theo **đường có cấu trúc sẵn có của #2082**, không mở đường thứ hai: `McpCallActivityError` thêm `upstream_code` vào details (chỉ khi có mã, nên details cũ vẫn là `{"reason","code"}`) ⇒ `item_error_fields` (thêm khoá vào `_BOUNDED`, kiểm bằng regex) ⇒ `report[].upstream_code`. (4) `refused_for_item_actor` **giữ** câu trung tính và `final.code` như #2082. Chỉ khi `code == upstream_forbidden`, hàm mới chép `upstream_code` sang lỗi cuối. Gateway 403, 401 và các lời chờ phiên không mang mã. (5) `scrub_secrets` và `mask_content_echo` là hai chỗ dựng lại `McpCallError` trước bước (4); cả hai nay giữ trường này. (6) `s04b.not_found` = 1 khi `report[0].upstream_code == 'PISCoreAPI:00404'`, hoặc khi chữ lỗi khớp như trước (giữ tương thích strategy `user`). `error_text` (`err_label`) ưu tiên `upstream_code` | Test mới `services/tests/test_ams_2302_inc121_pis_403.py`, 22 test. **(a) Đơn vị:** 9 dạng thân lỗi không ra trường (`PISCoreAPI:404`, mã có đuôi thừa, `PIS Core:00404`, mã kiểu số, mã chỉ nằm trong message / details / validationErrors, mảng). Thêm 4 chữ lỗi không parse được. Hook thật giữ mã, và `item_error_fields` không bao giờ trả message. **(b) #2082:** `test_ams_2082_item_errors` không sửa dòng nào, kết quả như ci (xem gate). Test mới kiểm thêm: câu trung tính không có `PISCoreAPI`, «Monitor», «không có quyền». **(c) Ranh giới** (`test_boundary_pis_403_under_item_actor_sso_concludes_pis_not_found`): chạy **cả golden 63 case** trên pack đã biên dịch (thư viện skill → interpreter → op). Mọi server khai `item_actor_sso` đi qua `tool_error_hook` thật rồi `refused_for_item_actor` thật ⇒ rc 0. Ở `c121_pis_not_found_403`: `report[0].error` là câu trung tính «… mã 403 của chính hệ thống …», `report[0].upstream_code = PISCoreAPI:00404`, `s04b.not_found = 1`, `check_id = pis_not_found`. `c121_order_and_pis_not_found` ra `need_info`. Ở pass 4, cả hai case này đỏ. **Golden** ghim `report.0.upstream_code` và `report.0.code` của `c121_pis_not_found_403`. Fake engine không chạy `refused_for_item_actor`, nên câu trung tính được ghim ở test ranh giới. **Đột biến:** bỏ dòng chép mã ở `refused_for_item_actor` ⇒ đỏ 2 · hook không ghi mã ⇒ đỏ 3 · bỏ khoá khỏi `_BOUNDED` ⇒ đỏ 4 · details không mang mã ⇒ đỏ 1 · `s04b` chỉ đọc chữ lỗi ⇒ đỏ 1 (test ranh giới) |
| F-100 (P2) | Pack (`t7_overlay.py`: `s00b`, `s04e.detail`, lý do luật `no_monitor`) | `s00b` nhận `${ib_fields_plan.rows_derived.0.monitor_reassign?}`, là cột của skill `ams_ticket_fields_plan` (đúng định nghĩa §2.3 A'), và ra cột `reassign`. `has_monitor = 1` chỉ khi có email Monitor **và** `reassign == 0`. Khi đó `lookup = 0`: 0 lời gọi RSA ICT / PIS / log NCC, 0 lần tải ảnh, kết luận `no_monitor`, lượt `degraded`, **không** có thẻ kết luận W1-02, nên không thẻ nào mang Monitor cũ. Lượt MANUAL vẫn gửi thẻ `fields_only` (`monitor` = ''). Ở lượt AUTO, block bị guard bỏ qua nên `reassign = 0`, hành vi không đổi. `detail` ghi rõ «Monitor của ticket ngoài đội AMS, cần gắn lại (thẻ gắn trường WF-W1-02)». Lý do của luật `no_monitor` có thêm «Monitor ngoài đội AMS cần gắn lại» | Golden mới `c121_manual_open_monitor_outside_team_no_read` (MANUAL, Open, Monitor mẫu `monitor.ngoai01`) ghim: `reassign 1`, `monitor_reassign true`, mọi lời gọi tra = 0, `ib_fields_handoff` succeeded tới `wf_ams_w1_02`, `s06g` / `s06f` skipped, `degraded`, `run.error` nguyên văn. Đột biến cho `has_monitor` bỏ qua `reassign` ⇒ đỏ 1 (đúng case này) |
| F-102 (P2) | Pack (`t7_overlay.py`: `DSEP`, `OPEN`, `ANY_RUN`, `LONE_GROUPS`, `digits`), `score121.py` (`GROUPS`), double `_w3_inc121_doubles.py` | Dấu phân cách giữa các nhóm số có thêm `/` và `,`, chỉ khi đứng sát số (danh sách viết «a, b» không bị nối thành một nhóm). Thêm `)` đóng nhóm đầu. Dấu `(` mở nhóm đầu được che cùng nhóm. Dạng được che: ngoặc quanh nhóm đầu, gạch chéo, dấu phẩy. `LONE_GROUPS` (`s02c`) nhận thêm SĐT 2 nhóm: nhóm đầu là `0` + 2–3 số hoặc `84` + 1–3 số, nhóm sau 5–8 số (dạng 4 + 6 và 3 + 7). Mã shop 5 số không bắt đầu như SĐT nên không bị gộp. `LONE_GROUPS` bỏ lookahead 9 số vì engine giới hạn pattern 200 ký tự. Mọi chỗ gọi vẫn chỉ giữ nhóm ≥ 9 chữ số, tức đúng điều lookahead từng kiểm. `digits()` bỏ mọi ký tự phân cách. Gate `PII GROUPED DIGITS` của `score121` và `_grounded` của double dùng cùng luật | Golden mới `c121_partner_phone_forms_masked` có 5 dạng SĐT trong câu đối tác. `s02c.read_items.1.text`, `s02e.images.1.result`, `s04e.partner_text` và `evidence_rows.16` đều ra «… gọi lại số ***; ***; ***; ***; *** (mẫu)». Quét output: chữ số của SĐT chỉ còn ở `s02b_image_ocr` (OCR thô, tech-debt đã chấp nhận). Các case golden cũ (ngày giờ, số tiền, mã SO, ticket) cho kết quả như trước, 0 dòng «PII GROUPED DIGITS». Đột biến dùng lại bộ phân cách cũ ⇒ đỏ 1; bỏ dạng 2 nhóm ⇒ đỏ 1. Che thừa chấp nhận: số tiền ≥ 9 chữ số viết bằng `,` (dạng viết bằng `.` đã bị che từ F-81), và hai ngày `dd/mm/yyyy` đứng cạnh nhau chỉ cách bằng khoảng trắng |
| F-104 (P3) | Pack (`t7_overlay.py`: `reply_cause` nhánh `need_code`, lý do luật `RULES`) | `reply_cause` của `need_code` nay bắt đầu bằng «Để kiểm tra giao dịch treo cần mã shop, mã đơn hàng, …». Đã rà mọi câu requester / Monitor đọc: bỏ «(Bước 2.1)», «(Bước 8)», «Bước 5:» khỏi lý do của `need_code`, `need_info`, `ict5`, `not_matched`. Các lý do này đi vào ticket note W1-02, ảnh bằng chứng và lý do degrade. Quét pack: «Bước \d» chỉ còn ở `title` bước và `description` workflow, là chỗ không gửi tới requester / Monitor | Golden ghim câu mới ở `c121_missing_shop_and_order_code` (12.1, có «ảnh check với đối tác») và `c123_missing_order_code` (12.3). Test `test_no_sheet_step_number_reaches_a_requester_or_monitor` quét lý do luật của `s06a`, biểu thức `s06e_ticket_text` và `degrade_when_skipped` của `s06f` / `s06g`. Đột biến đưa «Bước 2.1» trở lại ⇒ golden đỏ 2, test đỏ 2 |

## Caller / tool dùng `item_actor_sso` đã kiểm

Thay đổi chỉ **thêm** một trường (`upstream_code`), và chỉ khi đủ cả ba điều kiện: transport aegis, upstream
trả 401 / 403, thân lỗi có `code` / `error.code` khớp nguyên `UPSTREAM_CODE_RE`. Chữ lỗi, `reason`, `code`,
`retryable` / `final`, lời chờ đăng nhập và hướng đi của mọi lời gọi giữ nguyên. Ở `report[]`, khoá
`upstream_code` chỉ xuất hiện trên mục lỗi đủ điều kiện, các khoá cũ giữ nguyên. Không biểu thức pack nào duyệt
toàn bộ khoá của một mục `report`: grep `report…keys|items()|== {` trên mọi pack ra 0. Khi không có mã, details của
`McpCallActivityError` vẫn đúng `{"reason","code"}`: `test_ext_t12_retry_ownership` ghim điều này, và test mới kiểm
lại qua failure converter.

| Nơi dùng | Hành vi sau sửa |
|---|---|
| `mcp_client_hub._resolve_token` → `item_actor_sso_identity` | Không đổi (không chạm) |
| `mcp_client_hub.call_tool` → `refused_for_item_actor` (chỗ duy nhất gọi hàm này) | 401 ⇒ `PersonSessionExpired`. Gateway 403 «token exchange failed» ⇒ chờ đăng nhập. Gateway 403 khác ⇒ câu R-4. Ba nhánh này **không đổi và không mang mã** (test `…gives_no_code_to_a_gateway_refusal`). Upstream 403 ⇒ câu trung tính và `code` như cũ, **thêm** `upstream_code` khi có |
| `_dial` → `mcp_wire.call_tool(anonymous_ok=…)` | Không đổi |
| `approval_preview` (nhãn strategy), `mcp_schema_ddl` (enum), `mcp_person_session` / `mcp_user_token` / `mcp_actor_token_refresh` (phiên) | Không chạm |
| Workflow khai `item_actor_sso` trong `mcp_server_strategies`: W2 `wf_ams_inc_03_1`, `03_2`, `07_1`, `11_1`, `14_1`, `15_1`, `15_2`, `19_1`, `sr_22_1`, `sr_22_3` (server `lc-*`, `vac-order-read`); W3 `wf_ams_inc_12_1` (`ict-order-read`, `ict-pis-read`). Không server nào khai `item_actor_sso` làm mặc định | Câu lỗi, `reason` và `code` không đổi, nên mọi biểu thức đang đọc `report[].error` / `.reason` / `.code` cho cùng kết quả. Lời đáp 403 nào có mã dạng `Chữ:5 số` sẽ có thêm `report[].upstream_code`, mà các pack này chưa đọc. Golden và test pack W2 trong danh sách so với ci: không có đỏ mới (xem gate) |
| Strategy khác (`user`, PAT, `skill_owner_secret`) | `refused_for_item_actor` trả nguyên `exc` (test `test_other_strategies_are_unchanged`). Hook aegis vẫn ghi trường lên lỗi, chữ lỗi giữ nguyên như trước |

## File đổi (so với bản fix 5)

- Nền tảng: `services/runtime/workflow_step_policy.py`, `services/runtime/tools/mcp_aegis_result.py`,
  `…/tools/mcp_client_hub.py` (vẫn 500 dòng: chỉ đổi chữ ký và docstring), `…/tools/mcp_item_actor_sso.py`,
  `…/tools/mcp_credentials_call.py`, `…/tools/mcp_file_input.py`, `services/runtime/activities/mcp_call.py`
  (500 → 499 dòng: gộp dòng 2 đoạn docstring để giữ ngân sách kích thước).
- Pack (sinh lại): `…/packs/ams-w3-finance-reconciliation.json`, `…/packs/authoring/ams-w3-finance-reconciliation.json`.
  `wf_ams_inc_12_1` vẫn 2.0.0 (đã nâng so với `1317fcef` từ fix trước).
- Golden: `services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl`, 61 → 63 case. 6 case cũ đổi kỳ vọng:
  `c121_pis_not_found_403` thêm 2 khoá `report.0.*`; 2 case `need_code` thêm `reply_cause`; 3 case `no_monitor`
  đổi `run.error` theo lý do mới. `attachment_id` mẫu được đánh số lại do chèn case mới. `_broken.jsonl` không đổi.
- Test: mới `services/tests/test_ams_2302_inc121_pis_403.py`. Sửa `services/tests/_w3_inc121_doubles.py`: thêm
  `PHONE_FORMS`, ảnh `doi-tac-sdt-dang-khac.png`, regex `_grounded`.
- Báo cáo này.
- Script ngoài repo: `t7_overlay.py`, `t9_golden.py`, `score121.py`. `rebuild.sh` và `t8_strategies.py` không đổi.
- Không đổi: spec HTML (dòng `AM docs/specs/ams-inc-12-1-aegis.html` có từ trước), pack W1 / W2, mock fixture,
  `_golden_fake_engine.py`, test #2082.

## Quyết định cho spec (orchestrator đồng bộ; không mục nào cần hỏi lại)

1. **F-101 (user 2026-11-20, nền tảng).** Lỗi upstream 401 / 403 qua aegis mang thêm **mã lỗi nghiệp vụ có cấu
   trúc** `upstream_code`. Mã chỉ được giữ khi khớp `^[A-Za-z]{1,32}:[0-9]{5}$` (hằng
   `workflow_step_policy.UPSTREAM_CODE_RE`), lấy từ `code` / `error.code` của thân lỗi, không bao giờ lấy từ message,
   details hay validationErrors. Trường đi theo đường của #2082: `McpCallActivityError` details →
   `item_error_fields` → `report[].upstream_code`. Dưới `item_actor_sso`, câu trung tính và
   `code = upstream_forbidden` giữ như #2082. Pack nhận biết «không có giao dịch» bằng
   `report[0].upstream_code == 'PISCoreAPI:00404'`; khớp chữ lỗi chỉ còn là đường tương thích cho strategy `user`.
   Cần ghi vào AD-5 / R-6, và thêm ghi chú ở mục #2082 của nền tảng. T-11 vẫn cần một ticket PIS «không có giao
   dịch» thật, đọc bằng phiên Monitor.
2. **F-100.** Mở rộng R-15 / AD-58: lượt MANUAL mà Monitor **ngoài đội AMS** (`monitor_reassign` của
   `ams_ticket_fields_plan`, §2.3 A') được xử lý như chưa có Monitor. Chỉ có thẻ `fields_only`, 0 lời gọi tra,
   kết luận `no_monitor`, lượt `degraded`, không thẻ kết luận.
3. **F-102.** AD về che PII nhóm số (F-81) thêm: phân cách `/` và `,` khi đứng sát số, ngoặc quanh nhóm đầu, và
   dạng SĐT 2 nhóm (0 / 84 + 1–3 số, rồi 5–8 số). Che thừa chấp nhận: số tiền ≥ 9 chữ số viết bằng `,`.
4. **F-104.** Câu gửi requester / Monitor không dùng số bước nội bộ của sheet AMS («Bước x.y»). Chỉ `title` bước và
   `description` workflow còn giữ số bước để truy vết.

## Gate (chạy lại sau sửa cuối)

Worktree `wt-inc-12-1`, `PY=~/.cache/ams-usecase-aegis/venv/bin/python`. Các lệnh chạy sau `rebuild.sh` cuối.
Kết quả của `rebuild.sh`: finish_one «workflow khác lệch finish (có sẵn): []», `t8_strategies` ghi đủ 4 strategies.

```
$ PY scripts/pack_lint.py …/ams-w3-finance-reconciliation.json
OK   … (0 finding(s))
$ PY scripts/pack_lint.py …/ams-w1-ticket-coordination.json       # đúng 4 finding có sẵn trên ci
FAIL … (4 finding(s))  voucher_code → wf_ams_inc_07_1 / 14_1 / 19_1; wf_ams_sr_05_1 thiếu shop_value
$ PY scripts/check_pack_versions.py --base 1317fcef
rc=0   (cảnh báo #2066 / #2068 cho 01_1 / 05_1 / 16_1 / 16_2, như fix 5)
$ PY score121.py wf_ams_inc_12_1.jsonl out            # 63 case
scorer exit 0 | passed True
metrics {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0,
         "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
(«LONG DIGITS?» chỉ ở s02b / s02c / s02d của các case serial đã biết; 0 dòng «PII GROUPED DIGITS»)
$ PY score121.py wf_ams_inc_12_1_broken.jsonl out
broken rc=1
$ PY fix6/bin/mut6.py                                   # 10 đột biến, đều đỏ (bảng trên)
$ plainrun services.tests.test_s1_w3_golden             passed 24 failed 0
$ plainrun services.tests.test_ams_2302_inc121_monitor  passed 6 failed 0
$ plainrun services.tests.test_ams_2302_inc121_pis_403  passed 22 failed 0
$ plainrun services.tests.test_ams_2082_item_errors     passed 10 failed 6   (6 đỏ giống hệt ci: plainrun không chạy
                                                        fixture autouse; compare_tests bên dưới không báo đỏ mới)
$ pytest --noconftest test_ams_2082_item_errors.py test_ams_2302_inc121_pis_403.py
1 failed, 37 passed   (đỏ: test_unusable_sign_in_parks_for_that_person — chờ chữ «đăng xuất» mà câu #2207
                       đã bỏ; có từ trước, không do fix này)
$ plainrun services.tests.test_mcp_item_actor_sso       passed 0 skipped 16 (cần PG)
$ plainrun …test_mcp_wire 39 passed · test_for_each_item_cause 4 · test_mcp_aegis_transport 18 (+26 cần PG)
          · test_mcp_call_activity 4 (+13 cần PG) · test_ext_t12_retry_ownership 0 (+2 cần PG); không đỏ
$ TMPDIR=<scratchpad> bash compare_tests.sh <23 module của fix 5> test_ams_2302_inc121_pis_403
      test_ams_2082_item_errors test_mcp_item_actor_sso test_mcp_wire test_ext_t12_retry_ownership
      test_for_each_item_cause test_mcp_aegis_transport test_mcp_call_activity
== đỏ MỚI trên nhánh (không có trên ci):            (trống — 0)
== đỏ có sẵn trên ci, nhánh đã hết:
test_2259_w1_02_handoff_keys: FAIL … test_the_scan_is_not_vacuous
test_s1_w3_pack: FAIL … test_the_pack_only_fills_the_generated_draft
rc=0   (worktree tạm ams-compare-* đã gỡ; mcp_gateway_deny không có module test riêng: phần test của nó
       nằm trong test_mcp_wire + test_ams_2082_item_errors, cả hai đều trong danh sách)
```

```
$ git add -A && git diff --cached --name-only 1317fcef -- '*.py' | xargs uvx ruff@0.8.6 check
All checks passed!
$ bash scripts/lint-guardrails.sh --staged          # gồm size budget (mcp_client_hub 500, mcp_call 499)
ALL CLEAN
$ bash scripts/secret-scan.sh
BLOCK=0  WARN=0  INFO=0
CLEAN
$ git diff --cached 1317fcef | grep '^+' | grep -cE '(^|[^0-9])[0-9]{9,}([^0-9]|$)'
0
$ git diff --cached 1317fcef | grep '^+' | grep -cE '0[0-9]{2}[ .-][0-9]{3}[ .-][0-9]{4}'   # SĐT nhóm (regex fix 5)
0
```

Ghi chú gate:
- `git add -A` stage 81 file so với `1317fcef`: 70 file của fix 5, 7 file nền tảng, test mới, báo cáo này,
  và 2 báo cáo **không phải của fix này** đang untracked trong worktree: `ams-inc-12-1-aegis-g8-pass4.md`
  (review pass 4) và `ams-inc-12-1-aegis-g8-fix6-mcps.md` (agent F-103).
- Grep SĐT theo **luật mới** của F-102 (thêm `/`, `,`, `)` và dạng 2 nhóm) trên dòng thêm: 1 dòng khớp, nằm trong
  `ams-inc-12-1-aegis-g8-pass4.md` (bảng F-102 ghi lại các dạng SĐT mẫu mà reviewer đã dùng để probe). Fix này
  không sửa file đó. Orchestrator quyết định có viết lại câu đó theo dạng dựng lúc chạy trước khi commit hay không.
- Đĩa: bản copy lớn trong scratchpad (`out121` đột biến, `tmp/` của compare) đã xoá, chỉ giữ `fix6/scripts.before/`
  và `fix6/bin/mut6.py`.
- Chưa chạy: test PG / EKS (`test_mcp_item_actor_sso` 16 test cần `pg_conn`), E2E T-11.

## Việc còn lại cho orchestrator

1. Đồng bộ spec theo «Quyết định cho spec» 1–4 (kèm các mục còn mở của fix 4 / fix 5).
2. Merge `origin/ci` rồi chạy lại toàn bộ gate. Chạy test EKS và so danh sách đỏ, có `test_mcp_item_actor_sso`,
   `test_mcp_call_activity`, `test_ext_t12_retry_ownership` (phần cần PG). E2E T-11: thêm ticket PIS «không có
   giao dịch» thật đọc bằng phiên Monitor (kỳ vọng `pis_not_found`, W1-04 có greeting), và một lượt MANUAL có
   Monitor ngoài đội.
