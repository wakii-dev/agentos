# ams-inc-12-1-aegis — G8 fix 5, phía AgentOS (#2302)

> 2026-11-20 · User chốt mục ❓6 của fix 4: kết cục `pis_not_found` và `not_matched` là **hỏi / trả lời
> requester** ⇒ handoff W1-04 có `greeting` tag reporter (như `need_code` / `need_info`), lượt vẫn
> `succeeded`, `keep_status: true`. `lookup_error` / `no_monitor` không đổi (không greeting). Không commit /
> push, không sửa spec HTML, không đụng repo khác. Pack W3 chỉ sinh qua `rebuild.sh` của
> `~/.cache/ams-usecase-aegis/inc-12-1-scripts/` (không sửa tay). Không có dãy ≥ 9 chữ số, SĐT, IP / host
> thật hay tên / email người thật trong dòng thêm (reporter mẫu `nv.mau01`, như các golden khác).

## Thay đổi

Nguồn: `t7_overlay.py` (bước `s06e_ticket_text`). Pack thành phẩm khác bản fix 4 đúng 3 biểu thức
(`s06e_ticket_text.params.derivations[8..10]` = `reply_greeting`, `reply_result`, `reply_cause`); không
bước, input, bảng hay version nào khác đổi. `s06f_reply_handoff` (W1-04, `keep_status: true`,
`greeting: ${s06e_ticket_text.rows_derived.0.reply_greeting}`) và `degrade_when_skipped` của `s06f` /
`s06g` giữ nguyên ⇒ `pis_not_found` / `not_matched` vẫn `succeeded`, `lookup_error` vẫn `degraded`.

| Trường | Trước (fix 4) | Sau (fix 5) |
|---|---|---|
| `reply_greeting` | `need_code`, `need_info` | `need_code`, `need_info`, **`pis_not_found`, `not_matched`** ⇒ «Dear anh/chị [~<reporter_name>],». `lookup_error` vẫn "" |
| `reply_result` · `pis_not_found` | «Kết quả kiểm tra đơn <mã>: PIS không có giao dịch của đơn.» | không đổi |
| `reply_result` · `not_matched` | «Kết quả kiểm tra đơn <mã>: trạng thái đơn …, trạng thái NCC … — luật PL ICT5 của INC-12.x cần …» (lời của Monitor, lặp lại ở cause) | «Kết quả kiểm tra đơn <mã>: trạng thái đơn <trạng thái đơn \| chưa đọc được>, trạng thái nhà cung cấp <trạng thái NCC \| không có giao dịch trên PIS>.» |
| `reply_cause` · `pis_not_found` | `detail` (= «Đơn …: … — luật PL ICT5 …» + log + ghi chú cho Monitor): không nói nguyên nhân là PIS không có giao dịch | Một câu: «PIS trả «Không tìm thấy thông tin giao dịch» cho mã đơn này, tức đơn chưa phát sinh giao dịch với nhà cung cấp nên không có giao dịch treo để cập nhật.» |
| `reply_cause` · `not_matched` | `detail` (lặp result + «Log NCC: …» + ghi chú nhập mã / kênh bán cho Monitor) | Một câu theo nhánh: «Giao dịch treo chỉ được xử lý cập nhật khi đơn ở trạng thái Hoàn tất cọc (6) [INC-12.3: Cần xử lý (1) hoặc Hoàn tất cọc (6)] và nhà cung cấp ở trạng thái Đang xử lý (2); đơn này chưa đúng điều kiện đó.» |
| `reply_cause` · `lookup_error` | `detail` | không đổi (ghi chú cho Monitor) |
| `reply_action` | cột `requester_action` của `ams_w3_conclusions` (đã là câu nhờ «anh/chị») | không đổi |

`detail` / `mismatch_text` / `ticket_note` (W1-02, ảnh bằng chứng) giữ nguyên lời cho Monitor; chỉ câu
gửi requester đổi. Kiểm luật W1-04 `s01b_reply_check`: chạy `status_pattern` của W1-04 trên greeting /
result / cause / action của 11 lượt `pis_not_found` / `not_matched` / `lookup_error` trong golden ⇒ 0 khớp
(trạng thái đơn / NCC dạng «Hoàn tất (4)», không phải «4. Done»).

Câu mẫu (case `c121_order_done_ncc_done_prod_log`, W1-04 dựng `reply_text`):

```
Dear anh/chị [~nv.mau01],
Kết quả: Kết quả kiểm tra đơn 11201-MOCK-ORDER-1210003: trạng thái đơn Hoàn tất (4), trạng thái nhà cung cấp Hoàn tất (3).
Nguyên nhân: Giao dịch treo chỉ được xử lý cập nhật khi đơn ở trạng thái Hoàn tất cọc (6) và nhà cung cấp ở trạng thái Đang xử lý (2); đơn này chưa đúng điều kiện đó.
Nhờ anh/chị kiểm tra lại trạng thái đơn và trạng thái nhà cung cấp theo kết quả trên; nếu vẫn cần hỗ trợ, phản hồi lại ticket kèm ảnh mới nhất.
```

## Case golden (61 case, không thêm / bớt; `_broken` không đổi)

`t9_golden.py`: hằng `GREETING = "Dear anh/chị [~nv.mau01],"`; `outcome()` ghim `reply_greeting` = `GREETING`
cho mọi case `pis_not_found` / `not_matched` (6 case), ghim "" cho `lookup_error` (4 case, có từ fix 4).

| Case | Kết cục | Ghim thêm (fix 5) |
|---|---|---|
| `c121_order_done_ncc_done_prod_log` | `not_matched` | greeting (trước ghim ""), `reply_result` + `reply_cause` nguyên văn (INC-12.1) |
| `c121_ncc_failed_partner_http_500` | `not_matched` | greeting |
| `c121_order_status_outside_table` | `not_matched` | greeting |
| `c121_pis_zero_transactions` | `not_matched` | greeting, `reply_result` nguyên văn (NCC rỗng ⇒ «không có giao dịch trên PIS») |
| `c123_order_done_result_to_requester` | `not_matched` | greeting, `reply_cause` nguyên văn (điều kiện INC-12.3) |
| `c121_pis_not_found_403` | `pis_not_found` | greeting, `reply_result` + `reply_cause` nguyên văn |
| `c121_pis_lookup_error`, `c121_order_lookup_error`, `c123_online_order_lookup_error`, `c121_image_download_error` | `lookup_error` | greeting "" (giữ), `degraded` (giữ) |

Đột biến trên bản pack trong bộ nhớ (`fix5/mut5.py`, không ghi file repo):

```
M5_reply_greeting_drops_two_cids  golden exit 1, đỏ 6  (6 case pis_not_found / not_matched)
M6_lookup_error_greeted           golden exit 1, đỏ 4  (4 case lookup_error)
```

## File đổi (so với bản fix 4)

- Pack (sinh lại): `services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json`,
  `…/authoring/ams-w3-finance-reconciliation.json`.
- Golden: `services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl`.
- Báo cáo này.
- Script ngoài repo: `t7_overlay.py`, `t9_golden.py` (`rebuild.sh` không đổi). Bản trước fix ở scratchpad
  `fix5/scripts.before/`, file repo trước fix ở `fix5/repo.before/`.
- Không đổi: `wf_ams_inc_12_1_broken.jsonl`, test, pack W1 / W2, bảng `ams_w3_conclusions`, fixture mock.

## Quyết định cho spec (orchestrator đồng bộ vào AD / R; không mục nào cần hỏi lại)

1. **Đóng ❓6 fix 4 (user 2026-11-20)**: `pis_not_found` / `not_matched` = phản hồi kết quả **cho requester**
   ⇒ W1-04 có `greeting` «Dear anh/chị [~reporter],», `keep_status: true`, lượt `succeeded` (không
   `degraded`). Quy tắc greeting của INC-12.1: có greeting khi `check_id ∈ {need_code, need_info,
   pis_not_found, not_matched}`; không greeting khi `lookup_error` (ghi chú Monitor, `degraded`).
   `no_monitor` / `no_ticket_no_code` không handoff. Cập nhật mục checklist §8 «Handoff W1-04 theo 5.2»
   (fix 4 ghi «`greeting` chỉ `need_code` / `need_info`»).
2. **Câu phản hồi requester** của 2 nhánh (R về W1-04): result = trạng thái đơn + trạng thái nhà cung cấp đã
   đọc; cause = **một câu** nêu nguyên nhân (PIS không có giao dịch / điều kiện xử lý theo nhánh), không tên
   luật PL, không ghi chú cho Monitor; action = cột `requester_action` của bảng. Phần cho Monitor (`detail`,
   log NCC, ghi chú nhập mã) ở thẻ / ảnh bằng chứng như cũ.
3. Ghi chú nhỏ (không sửa): mã trạng thái đơn ngoài bảng hiện ra cho requester dạng «mã 103 (chưa có trong
   bảng)» (`c121_order_status_outside_table`). Nếu muốn câu khác cho requester, đổi nhãn ở `s03c` (ảnh hưởng
   cả ảnh bằng chứng).

## Output gate (chạy lại sau sửa cuối)

Worktree `wt-inc-12-1`, `PY=~/.cache/ams-usecase-aegis/venv/bin/python`, sau `rebuild.sh` cuối
(finish_one: «workflow khác lệch finish (có sẵn): []»; `t8_strategies` ghi 4 strategies như fix 4).

```
$ PY scripts/pack_lint.py …/ams-w3-finance-reconciliation.json
OK   services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json (0 finding(s))
$ PY scripts/pack_lint.py …/ams-w1-ticket-coordination.json      # đúng 4 finding có sẵn trên ci
FAIL … (4 finding(s))  voucher_code → wf_ams_inc_07_1 / 14_1 / 19_1; wf_ams_sr_05_1 thiếu shop_value
$ PY scripts/check_pack_versions.py --base 1317fcef
rc=0   (4 cảnh báo #2068: 01_1 / 05_1 / 16_1 / 16_2 đọc ams_w3_conclusions — như fix 4)
$ PY score121.py wf_ams_inc_12_1.jsonl out          # 61 case
scorer exit 0 | passed True
metrics {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0,
         "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
(dòng «LONG DIGITS?» chỉ ở output OCR đã có trước fix, không có «PII GROUPED DIGITS»)
$ PY score121.py wf_ams_inc_12_1_broken.jsonl out
rc=1 · scorer exit 1 | passed False (strict 0.0)
$ PY fix5/mut5.py fix5/mutout
M5_reply_greeting_drops_two_cids: exit 1, red 6 · M6_lookup_error_greeted: exit 1, red 4
$ plainrun services.tests.test_s1_w3_golden
passed 24 failed 0 skipped 0
$ plainrun services.tests.test_ams_2302_inc121_monitor
passed 6 failed 0 skipped 0
$ TMPDIR=<scratchpad> bash compare_tests.sh <21 module của fix 2> test_2259_w1_02_handoff_keys test_ams_2302_inc121_monitor
== đỏ MỚI trên nhánh (không có trên ci):            (trống — 0)
== đỏ có sẵn trên ci, nhánh đã hết:
test_2259_w1_02_handoff_keys: FAIL … test_the_scan_is_not_vacuous
test_s1_w3_pack: FAIL … test_the_pack_only_fills_the_generated_draft
rc=0   (worktree tạm ams-compare-* đã gỡ)
$ git diff --cached --name-only 1317fcef -- '*.py' | xargs uvx ruff@0.8.6 check
All checks passed!
$ git add -A && bash scripts/lint-guardrails.sh --staged
ALL CLEAN
$ bash scripts/secret-scan.sh
BLOCK=0  WARN=0  INFO=0
CLEAN
$ git diff --cached 1317fcef | grep '^+' | grep -cE '(^|[^0-9])[0-9]{9,}([^0-9]|$)'
0
$ git diff --cached 1317fcef | grep '^+' | grep -cE '0[0-9]{2}[ .-][0-9]{3}[ .-][0-9]{4}'   # SĐT nhóm
0
```

Ghi chú gate: `git add -A` stage 70 file (69 của fix 4 + báo cáo này); so với fix 4 chỉ 3 file repo đổi nội
dung (2 pack W3 + golden) + báo cáo này. Chưa chạy: test PG / EKS, E2E T-11.

## Việc còn lại cho orchestrator

1. Đồng bộ spec theo «Quyết định cho spec» 1–2 (cùng các ❓ còn mở của fix 4: 1, 3, 7).
2. Như fix 4: merge `origin/ci` + chạy lại toàn gate; test EKS so danh sách đỏ; E2E T-11 (thêm: ticket
   `not_matched` thật ⇒ comment W1-04 có tag reporter, ticket giữ trạng thái).
