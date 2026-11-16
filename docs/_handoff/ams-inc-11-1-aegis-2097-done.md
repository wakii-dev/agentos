# ams-inc-11-1-aegis — #2097 done (nghĩa thật của `orderPayments[].paymentStatus`)

> Spec: `docs/specs/ams-inc-11-1-aegis.html` (OQ-2, AD-16, T-9, Reviewer Log Pass 3) · Issue #2097 · nhánh `feat/2097-ams-inc-11-1-aegis`. Không commit, không push. Đổi thuần dữ liệu/pack, không đụng `services/runtime` code, `infra/`.

## Gốc lỗi và bản sửa

`orderPayments[]` = `data.orderPaymentCreate[]` của RSA VAC. Nghĩa thật (enum `PaymentStatus` của nguồn): **1 = chờ thanh toán, 2 = đã huỷ, 4 = đã xác nhận (đã trả)**. 2.0.0 lấy `'2'` = đã trả (quy ước mock) ⇒ trên dữ liệu thật mã đã huỷ bị coi là đã trả và mã đã trả bị coi là còn mở ⇒ chọn nhầm mã của đợt (silent-wrong).

s01b (`s01b_order_facts`, `column_derive`), MỘT nguồn nghĩa trạng thái = derivation `status_roles`; không còn `paid_status`.

Trước (2.0.0):
```
paid_status = '2'
open_codes  = [code for p in pay_list if code != '' and cell_text(p.paymentStatus) != col['paid_status']]
payment_code = typed … else (open_codes[0] if len(pay_codes) == 1 and len(open_codes) == 1 else '')
```
Sau (2.0.1):
```
status_roles = {'2': 'canceled', '4': 'paid'}            # trạng thái khác (kể cả 1) = 'open'
role(p)      = map_value(cell_text(p.paymentStatus), col['status_roles'], 'open')
open_codes   = [code … if code != '' and role(p) == 'open']
live_codes   = [code … if code != '' and role(p) != 'canceled']   # mã đã huỷ không là ứng viên
live_text    = join_text(live_codes, ', ')
payment_code = typed … else (open_codes[0] if len(live_codes) == 1 and len(open_codes) == 1 else '')
pick_reason  : thêm nhánh "tất cả mã đã huỷ" (len(live_codes) == 0); nhánh "chỉ có mã đã trả" dùng live_codes/live_text
               (câu chữ cho ca 1102 giữ nguyên từng byte); nhánh nhiều mã giữ nguyên.
```
**Lệch có lý do so với gợi ý trong task** (task gợi ý `closed_statuses = ['2','4']` + `open_codes` không thuộc closed): chỉ làm vậy thì `VAC-MOCK-1112` (1 mã huỷ + 1 mã mở, không nhập mã) vẫn rơi vào "2 mã, chưa biết mã nào" vì điều kiện cũ `len(pay_codes) == 1`; task đòi round = `PC-MOCK-1122`. Nên mã đã huỷ ra khỏi tập ứng viên (`live_codes`) — vẫn một nguồn (`status_roles`), không `if` theo ca. Đơn "1 mã đã trả + 1 mã mở" (1103) **giữ nguyên** hành vi hỏi AMS (OQ-3, golden `two_codes_without_payment_code_lists_both` không đổi). Trạng thái ngoài 1/2/4 coi là còn mở (3 không có trong enum nguồn) — ghi trong spec, chưa kiểm trên dữ liệu thật.

Version `wf_ams_inc_11_1` 2.0.0 → **2.0.1** (chỉ ghim ở overlay `authoring/…json` `workflows.wf_ams_inc_11_1.version`; `pack_version` 0.4.0 không đổi). Finished pack sinh lại bằng `pack_from_template.finished()` trên `drafts/*.json` + overlay (không có workbook ở máy này, như Stage 2); kết quả chỉ khác bản commit ở `wf_ams_inc_11_1` + `_comment`; bỏ `shop_value` khỏi workflow nào bản commit không có (đúng cách Stage 2). Không sửa tay thành phẩm. Comment INC-11.1 (dòng 44 overlay) giữ nguyên + thêm đoạn 2.0.1 ghi nghĩa thật và 3 dòng bằng chứng, không host nội bộ.

## Files changed (`git diff --stat`: 11 file, +188/−36)

| File | Việc |
|---|---|
| `…/packs/authoring/ams-w2-order-payment-investigation.json` | s01b: `status_roles`, `open_codes`, `live_codes`, `live_text`, `payment_code`, `pick_reason`; note của input `payment_code`; comment INC-11.1; version 2.0.1. |
| `…/packs/ams-w2-order-payment-investigation.json` | Thành phẩm sinh lại (xem trên). |
| `tools/mcp_mock/fixtures/vac-order-read.json` | mã đã trả 2 → 4 (default `PC-MOCK-1100`, `PC-MOCK-1102`, `PC-MOCK-1131`); 1 = mở giữ nguyên; `_comment` + mô tả `paymentStatus` nói nghĩa thật; thêm `VAC-MOCK-1112\|TK-MOCK-1112` (PC-MOCK-1121 đã huỷ status 2 + PC-MOCK-1122 mở status 1, số tiền như 1101). |
| `tools/mcp_mock/fixtures/lc-payment-read.json` | thêm `PC-MOCK-1122` (bản sao hình `PC-MOCK-1101`) + câu `_comment`. Mã đã huỷ 1121 không có bản ghi (không bao giờ được đọc). |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_11_1.jsonl` | + ca `canceled_code_is_never_the_round` (24 → 25 ca; không nhập mã; round `PC-MOCK-1122`; cùng kết luận ca biên 1101 `within_remaining`); `_comment` v2.0.1. `_broken` **không đổi** (schema không cần). |
| `services/tests/test_vac_sales_library_defs.py` | hằng `PENDING/CANCELED/PAID`; 1102/1103/default = 4; assert 1112. |
| `services/tests/test_s3_w2_inc11.py` | test `test_a_canceled_code_is_never_the_round_and_the_status_meaning_has_one_source` (ca 1112 = ca 1101 trừ mã; đúng 1 `status_roles`, không `paid_status`, nội dung `{2: canceled, 4: paid}`) + 3 mutation đỏ-khi-gỡ (đọc lại như 2.0.0 / bỏ nửa "đã huỷ" / bỏ nửa "đã trả"). 288 dòng (≤ 800). |
| `docs/specs/ams-inc-11-1-aegis.html` | OQ-2 chốt (đáp án + 3 dòng bằng chứng), Changelog 2026-11-16, AD-3/AD-16/s01b, §Tasks T-9, Reviewer Log `Pass 3 — 2026-11-16` (thêm trên Pass 2, theo thứ tự trang hiện có). |
| `docs/integrations/mcp-tool-contracts.html` | sinh lại (`build_mcp_tool_contracts.py`): 1 dòng (`paymentStatus` ví dụ 2 → 4). `build_mcp_requirements.py` chạy: html không đổi; xlsx chỉ đổi mốc thời gian zip (giải nén so từng file = giống hệt) ⇒ đã `git checkout` lại. |
| `scripts/e2e/fixtures/pack_goldens.json` | `ref` của hàng `wf_ams_inc_11_1`: 2.0.1 + #2097. |
| `docs/guide/digital-worker-team-test-guide.html` | hàng `wf_ams_inc_11_1`: ghi "mã đã huỷ không tính" + ca 1112. |
| `docs/_handoff/ams-inc-11-1-aegis-2097-done.md` | file này. |

## Red-on-revert (đã chạy)

Thay thành phẩm W2 bằng bản `HEAD` (2.0.0, `paid_status '2'`), giữ nguyên mock/golden/test mới; sau đó trả bản mới (`git diff --stat` khớp).
```
FAILED services/tests/test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_inc_11_1-long_chau]
   ✗ canceled_code_is_never_the_round  (payment_code '' thay vì PC-MOCK-1122, getPaymentHistory 0 thay vì 1)
   ✗ single_code_already_paid_is_not_the_round  (pick 1 thay vì 0: mã đã trả status 4 bị coi là mở, gọi cổng thanh toán)
FAILED services/tests/test_s3_w2_inc11.py::test_a_canceled_code_is_never_the_round_and_the_status_meaning_has_one_source
2 failed, 26 passed
```
Trong trạng thái đã sửa, ba mutation trong bộ nhớ (`_was_two_is_paid` → đỏ `canceled_code_is_never_the_round` + `single_code_already_paid_is_not_the_round`; `_canceled_unknown` → đỏ `canceled_code_is_never_the_round`; `_paid_unknown` → đỏ `single_code_already_paid_is_not_the_round`) xanh = golden thật sự đỏ khi bị phá. Ghi chú: ca 1112 một mình **không** đỏ khi chỉ đổi `'2'` thành `paid_status` cũ (cả hai cách đều coi 2 là đóng) — đỏ ở đó đến từ điều kiện chọn mã (`live_codes`); nửa "mã đã trả = 4" được ghim bởi ca 1102 + mock.

## Kết quả kiểm

- `~/.local/bin/ruff check` (2 file test đổi): All checks passed. `scripts/lint-guardrails.sh` không nhận danh sách file (chỉ `--staged`/toàn repo) — bỏ qua, ghi rõ; cả hai file test đều dưới ngân sách 800 dòng.
- `scripts/pack_lint.py` W2: 0 finding. `scripts/check_pack_versions.py --base origin/ci` W2: rc 0. `scripts/secret-scan.sh` các file đổi: CLEAN.
- EKS (`scripts/test-eks.sh`, 13 file: `test_s3_w2_inc11`, `test_vac_sales_library_defs`, `test_ams_w1_inc111_monitor_first`, `test_mcp_mock_catalog`, `test_s3_w2_golden`, `test_s3_w2_inc08_media`, `test_s3_w2_pack`, `test_ams_2065_inc151_monitor_sso`, `test_s3_w2_inc031_pack`, `test_mcp_tool_contracts_doc`, `test_pack_golden_lane`, `test_lc_library_defs`, `test_mcp_requirements_doc`; `-n 4`): **594 passed, 5 failed, 1 skipped** (173,85 s). 5 đỏ đều đỏ sẵn trên baseline sạch (HEAD, chạy lại từng test; `installs_per_workflow…` chạy lại trên EKS ở HEAD cũng đỏ):
  `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay` · `test_s3_w2_pack::test_installs_per_workflow_tenant_and_publishes_only_once_bound` · `test_pack_golden_lane::test_inc08_plan_derives_instance_handoff_target_and_company_sso_servers` · `test_lc_library_defs::test_every_canned_history_answer_carries_the_four_new_keys` · `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`. Không còn test đỏ mới.
- Golden `wf_ams_inc_11_1` (25 ca): `test_the_golden_passes_every_r8_gate[wf_ams_inc_11_1-long_chau]` xanh, `test_the_deliberately_broken_case_exits_non_zero[wf_ams_inc_11_1]` xanh.

## Không làm / chưa kiểm

- Chưa chạy lane `pack_goldens` trên EKS, chưa chạy thật trên CI với đơn có mã đã huỷ (T-8). Bằng chứng nghĩa `paymentStatus` lấy từ đọc mã nguồn RSA VAC (task nêu), em chưa tự đối chiếu lại repo VAC.
- OQ-2 trong spec gốc hỏi một câu khác (khi truyền `ticketCode`, `orders/es` trả riêng phiếu hay cả đơn) — em thêm câu `paymentStatus` vào OQ-2 và chốt phần này; phần `ticketCode` vẫn mở (dev VAC).
- Trạng thái ngoài 1/2/4 coi là còn mở (chưa có bằng chứng về giá trị khác).
- `docs/project/factory-onboarding-plan.html` không đụng (không ghim version/trạng thái này). Chưa rà G8 độc lập; chưa commit/push.

---

## Round 2 (rà độc lập: P2-a, P2-b, P3)

Không dùng `git stash`; bằng chứng "đỏ khi gỡ" chạy bằng bản sao `HEAD` của thành phẩm (đã trả lại, `git diff --stat` khớp) và mutation trong bộ nhớ.

### P2-a — trạng thái không rõ không bao giờ được tự chọn
Trước (vòng 1): `map_value(status, status_roles, 'open')` ⇒ 3 / null / vắng khoá / `" 4"` đều là "mở" ⇒ một mã đã trả vắng trạng thái có thể bị chọn làm mã của đợt, cổng thanh toán đọc còn lại 0, kết luận "vượt" sai.
Sau (s01b, vẫn MỘT nguồn, không `if` theo ca):
```
status_roles   = {'1': 'open', '2': 'canceled', '4': 'paid'}
pay_rows       = [{'code', 'status' (cell_text), 'role': map_value(status, status_roles, 'unknown')} …]   # mặc định 'unknown'
pay_codes / open_codes (role open) / live_codes (role != canceled) / canceled_codes / unknown_text ("PC (giá trị)" hoặc "PC (không có trạng thái)")
typed_ok       = typed != '' and typed in pay_codes and typed not in canceled_codes
payment_code   = typed (nếu typed_ok) … else open_codes[0] nếu len(live_codes) == 1 and len(open_codes) == 1   # chỉ role open; mã unknown là ứng viên sống nên chặn luôn mã mở bên cạnh
pick_reason    : typed đã huỷ → lý do riêng · typed không thuộc đơn · 0 mã · toàn mã đã huỷ · có mã unknown (nêu mã + giá trị, "không tự chọn mã") · 1 mã sống đã trả (live_text) · nhiều mã (đếm + liệt kê live_codes)
```
Spec: AD-16 và s01b viết lại theo quy tắc này; thêm OQ-20 (hỏi dev VAC còn giá trị `paymentStatus` nào khác / khoá có thể vắng); Pass 3 có phụ lục (thêm vào, không sửa nội dung cũ — dòng cũ "trạng thái 3 coi là còn mở" được phụ lục ghi là bị thay).

### P2-b — ca cho mọi nhánh mới (golden 25 → 31 ca; mock `vac-order-read` thêm 5 đơn)
| Ca golden | Đơn mock (mã) | Kỳ vọng (viết tay, không đọc ngược) |
|---|---|---|
| `all_codes_canceled_stops` | 1113: PC-MOCK-1141, 1142 đều status 2 | "…nhưng tất cả đã huỷ…" |
| `canceled_and_paid_names_only_the_paid_code` | 1114: 1143 (2) + 1144 (4) | "chỉ có mã thanh toán PC-MOCK-1144 và mã này đã thanh toán xong" (không có 1143) |
| `code_without_a_status_is_never_picked` | 1115: PC-MOCK-1145, khoá `paymentStatus` vắng | "…không rõ cho PC-MOCK-1145 (không có trạng thái)…, nên không tự chọn mã" |
| `status_outside_the_enum_blocks_the_pick_of_its_sibling` | 1116: 1146 (1, mở) + 1147 (3) | "…không rõ cho PC-MOCK-1147 (3)…" — mã mở 1146 KHÔNG bị tự chọn |
| `several_live_codes_list_only_the_live_ones` | 1117: 1148 (2) + 1149 (4) + 1150 (1) | "có 2 mã thanh toán (PC-MOCK-1149, PC-MOCK-1150)…" (không có 1148) |
| `typed_canceled_code_stops_with_its_own_reason` (P3) | 1112 + `payment_code` PC-MOCK-1121 | "Mã thanh toán PC-MOCK-1121 của đơn VAC-MOCK-1112 đã huỷ trên RSA VAC nên không phải mã của đợt…" |
Mỗi ca: `pick 0`, `pay_items []`, `calls.lc-payment-read.getPaymentHistory 0`, một câu (không ` · `). Không có bản ghi `lc-payment-read` cho các mã này (không bao giờ đọc). Mã dùng 1141–1150, tránh 1131/1132 hiện có.

Test: `test_s3_w2_inc11.py` — 5 ca mới vào danh sách "dừng một lý do, 0 gọi cổng thanh toán"; `test_the_pick_never_passes_a_doubt_and_never_lists_a_canceled_code` ghim nội dung từng lý do; `status_roles` = `{1: open, 2: canceled, 4: paid}`; 6 mutation mới (mỗi nhánh gãy một lần) — mỗi mutation làm golden đỏ đúng ca của nhánh đó: `_unknown_is_open` (1115, 1116) · `_no_all_canceled_stop` (1113) · `_paid_stop_names_all` (1114) · `_typed_canceled_accepted` (typed đã huỷ) · `_several_stop_lists_all` (1117) · `_no_unknown_stop` (1115, 1116); ba mutation cũ viết lại cho `status_roles` mới. `test_vac_sales_library_defs.py` ghim 5 đơn mới (kể cả khoá `paymentStatus` vắng ở 1115).

Đỏ-khi-gỡ trên thành phẩm `HEAD` (2.0.0), golden `wf_ams_inc_11_1`: `all_codes_canceled_stops`, `canceled_and_paid_names_only_the_paid_code`, `canceled_code_is_never_the_round`, `code_without_a_status_is_never_picked`, `several_live_codes_list_only_the_live_ones`, `single_code_already_paid_is_not_the_round`, `status_outside_the_enum_blocks_the_pick_of_its_sibling`, `typed_canceled_code_stops_with_its_own_reason` đều ✗.

### Files đổi thêm / đổi lại trong vòng 2
overlay `authoring/…json` (derivations s01b, comment, note input) · thành phẩm W2 (sinh lại bằng `finished()`, chỉ `wf_ams_inc_11_1` + `_comment` khác; sinh lại lần 2 không còn khác biệt) · `vac-order-read.json` (+1113–1117, `_comment`) · golden `.jsonl` (+6 ca, `_comment`) · 2 file test · spec · `mcp-tool-contracts.html` (sinh lại, vẫn 1 dòng đổi; xlsx chỉ đổi mốc zip ⇒ `git checkout` lại) · handoff này. `lc-payment-read.json` không đổi thêm.

### Kết quả kiểm vòng 2
- EKS (`test_s3_w2_inc11`, `test_vac_sales_library_defs`, `test_s3_w2_golden`, `test_mcp_mock_catalog`, `test_ams_w1_inc111_monitor_first`, `-n 4`): **435 passed, 0 failed** (130,83 s). 5 test đỏ sẵn (đã liệt kê ở vòng 1) nằm ngoài các file này nên không xuất hiện.
- `pack_lint` W2: 0 finding · `check_pack_versions --base origin/ci`: rc 0 · `ruff` 2 file test: sạch · `secret-scan` các file đổi: CLEAN. `git diff --stat`: 11 file đổi + handoff mới, chỉ trong danh sách cho phép.
- Chưa làm: lane `pack_goldens` trên EKS, chạy thật trên CI (T-8), OQ-20 chờ dev VAC.
