# ams-inc-12-1-aegis — G8 fix 3, phía AgentOS (#2302)

> 2026-11-20 · Sửa F-80, F-81, F-82 của `ams-inc-12-1-aegis-g8-pass3.md` theo quyết định của user
> (2026-11-20). F-83 (agentos-mcps / aegis) do agent khác làm. Không commit / push, không sửa spec
> HTML, không đụng agentos-mcps / aegis. Mọi sửa pack W3 đi qua script ngoài repo
> `~/.cache/ams-usecase-aegis/inc-12-1-scripts/` (`t7_overlay.py` → `finish_one` → `t9_golden.py`, qua
> `rebuild.sh`), không sửa tay pack thành phẩm. Không có dãy ≥ 9 chữ số hay SĐT trong file repo: mã PIS
> dạng số và SĐT nhóm đều dựng lúc chạy trong double.

## Bảng F-x → cách sửa → bằng chứng

Đột biến chạy trên bản sao pack W3 trong bộ nhớ (`mut3.py` trong scratchpad, không ghi file repo), chấm
bằng golden chính. «đỏ n» = số case strict hỏng, scorer exit 1.

| # | Cách sửa | Bằng chứng |
|---|---|---|
| F-80 (P1) | `s04e` nhận thêm input `ocr` = `${s02b_image_ocr.items?}` và `imgs` = `${s00b….image_items}`, cả hai đặt `None` cuối bước (giống `read` / `ex`). Cột mới `pis_digits` = các `transactionCode` PIS của đơn là dãy số thuần ≥ 9 chữ số (sau khi bỏ khoảng trắng). Trong `part_check`, với từng ảnh `partner_check`, biểu thức inline lấy chữ OCR thô của **đúng ảnh đó** (vị trí `k` của ảnh trong `image_items` có `filename` = `file` của ảnh. Đây cũng là cách `s02c` ghép `s02b.items[k]` với ảnh, vì chuỗi `s02a` → `s02b` là for_each theo `image_items`). Chữ được chuẩn hoá: bỏ marker, bỏ xuống dòng, khoảng trắng, tab, `.`, `-`. `rw` = có mã trong `pis_digits` là chuỗi con của chữ đã chuẩn hoá. **Luật kết hợp:** `ii` (có mã pending) = extractor trả mã khác rỗng **hoặc** `rw`. `ii_ok` = `rw` **hoặc** luật cũ (mã extractor trả, sau `norm`, nằm trong `keys_all` = mã đơn + mã PIS). Luật cũ giữ nguyên cho mã có chữ (`PIS-MOCK-…`, mã đơn). Extractor vẫn nhận chữ đã che (F-5). Chữ OCR thô không thành cột, không ra output nào | Double: `PIS_DIGIT_ORDERS` dựng lúc chạy 2 đơn (`…-1210014` → mã PIS 23 chữ số, `…-1210015` → 32 chữ số). `doubles()` bọc `tools.mcp_mock.load_fixture` để thêm snapshot đơn, giao dịch PIS và log NCC của mã 23 số lên fixture thật. File fixture JSON không đổi vì không được chứa literal ≥ 9 số. Golden mới: `c121_partner_txn_pis_digits_23` (ICT5, `images_ok` 1, `asks` [], `part_check.0.ii_ok` true, `txn` `***`, chữ gửi extractor «Mã giao dịch: ***», `s04e.ocr` / `imgs` `$present: false`); `c121_partner_txn_pis_digits_32_grouped` (mã 32 số in thành nhóm 4 ⇒ ICT5); `c121_partner_txn_pis_digits_mismatch` (dãy 23 số khác mã PIS ⇒ need_info, asks «… (***) không trùng …»). Câu «(***) không trùng» không xuất hiện ở 2 case khớp (`asks` = []). Đột biến bỏ phép so thô (về luật cũ) ⇒ **đỏ 2** (`…_23`, `…_32_grouped`). Đột biến «so trên giá trị đã che» (lấy chữ `s02c.read_items` đã che thay cho OCR thô) ⇒ **đỏ 2** (cùng hai case). Các case (ii) cũ vẫn xanh: `c121_partner_txn_is_the_pis_code`, `c121_partner_txn_mismatch`, `c121_partner_txn_is_a_serial_masked`, `c121_partner_txn_lettered_serial_masked` |
| F-81 (P2) | Một luật nhóm số cho mọi lớp che (`t7_overlay.py`): dấu phân cách `DSEP` = một khoảng trắng, hoặc `.` / `-` có tối đa một khoảng trắng mỗi bên. (a) **Giá trị trích ra** (`masked()` ở `s02e` cho `handler`, `txn`, `result`; câu `part_problems` ở `s04e`): `ANY_RUN` = chuỗi chữ số nối bằng `DSEP`, ở bất kỳ đâu (kể cả dính chữ). Chỉ che khi tổng ≥ 9 chữ số. Nhóm dừng trước giờ dạng `HH:MM` (`(?!:[0-9])`), nên «18-11-2026 10:15» (8 số) không bị che. `result` chuyển từ `mask(res0, lr)` sang `masked()`. (b) **Chữ OCR trước extractor** (`s02c.read_items`): xử lý theo từng dòng OCR. Bước 1 là `mask_text` cũ (dãy liền ≥ 9 đứng riêng, theo token). Bước 2 là `mask_groups`: `LONE_GROUPS` = nhóm 1–4 chữ số nối bằng `DSEP`, tổng ≥ 9, không dính chữ / số / `_`, không nằm trong `keep` (mã đơn ticket). Dòng dài quá trần regex 10.000 ký tự thì che cả dòng. Mỗi nhóm tối đa 4 chữ số nên mã SO 23 số hay 7 số đơn cạnh số khác **không** bị gộp, vì một nhóm > 4 số không phải nhóm SĐT. Các chỗ dùng: `partner_text`, dòng ảnh «Kết quả đối tác» (`s06d`), comment `s06e` đều lấy từ `handler` / `result` của `s02e` nên đã che | Double: ảnh `doi-tac-sdt-nhom.png`, `partner_result` có SĐT nhóm cách trên ảnh, `partner_handler` có SĐT nhóm chấm dính chữ («ĐT…»; extractor trả ra dù ảnh không có). Cả hai dựng lúc chạy. `_grounded` của double che theo cùng luật `LONE_GROUPS`. Golden `c121_partner_phone_grouped_masked` (ICT5): `s02c.read_items.1.text` «… gọi lại số *** (mẫu)», `s02e.images.1.handler` «Đối tác mẫu ĐT***», `images.1.result`, `s04e.partner_text`, `evidence_rows.16` «Kết quả đối tác». score121 thêm phát hiện «PII GROUPED DIGITS» (nhóm ≥ 9 chữ số có phân cách) ở mọi output trừ `s02b_image_ocr` / `s02d_image_fields`, có thì exit 1. Golden chính: 0 hit. Test `test_inc121_no_run_of_nine_digits_outside_the_ocr_step` mở rộng: (1) bỏ qua mã PIS số của đơn (`PIS_DIGIT_CODES`, không phải PII); (2) tập chỗ còn nhóm số có phân cách = đúng `{phone: s02b, s02d; 32_grouped: s02b}`. Đột biến tắt `mask_groups` ở `s02c` ⇒ **đỏ 2** (`…_phone_grouped_masked`, `…_32_grouped`); `masked()` về `[0-9]{9,}` ⇒ **đỏ 1** (`…_phone_grouped_masked`). Golden cũ vẫn xanh (mã SO, ticket, ngày giờ, số tiền 100.000đ không bị che) |
| F-82 (P2) | Không đổi code (thứ tự ô nhập > ticket > SO đã đúng). Thêm golden ghim R-3 | `c121_typed_shop_differs_from_ticket_shop`: ticket ghi 11202, ô `shop_code` = 11203, 1 SO ⇒ `s00b.shop` 11203, `ticket_shop` 11202, `shop_source` `typed`, dòng ảnh «Mã shop» = 11203, ICT5. Đột biến «ticket thắng ô nhập» ⇒ **đỏ 1** (case này). Pass 3 ghi đột biến này xanh |

Tổng golden W3 `wf_ams_inc_12_1`: 53 → 58 case (thêm F-80 ×3, F-81 ×1, F-82 ×1).

Kết quả `mut3.py` (mỗi dòng exit 1):

```
F80_raw_compare_dropped     đỏ 2  c121_partner_txn_pis_digits_23, c121_partner_txn_pis_digits_32_grouped
F80_compare_on_masked_text  đỏ 2  c121_partner_txn_pis_digits_23, c121_partner_txn_pis_digits_32_grouped
F81_s02c_groups_unmasked    đỏ 2  c121_partner_phone_grouped_masked, c121_partner_txn_pis_digits_32_grouped
F81_s02e_runs_only          đỏ 1  c121_partner_phone_grouped_masked
F82_ticket_beats_typed      đỏ 1  c121_typed_shop_differs_from_ticket_shop
```

## File đổi (so với bản đã stage trước fix này)

- Pack (sinh lại): `services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json`,
  `…/authoring/ams-w3-finance-reconciliation.json`.
- Golden: `services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl` (58 case),
  `wf_ams_inc_12_1_broken.jsonl` (chép case đầu, đổi theo).
- Test: `services/tests/_w3_inc121_doubles.py` (mã PIS số + SĐT nhóm dựng lúc chạy, 5 ảnh, bọc
  `load_fixture`, `_grounded` che nhóm), `services/tests/test_s1_w3_golden.py` (mở rộng 1 test).
- Báo cáo này.
- Script ngoài repo: `t7_overlay.py`, `t9_golden.py`, `cases121.py` (thêm `P23` / `P32`, chỉ mã SO có
  chữ), `score121.py` (phát hiện nhóm số có phân cách, bỏ qua mã PIS số). Bản trước fix lưu ở scratchpad
  `scripts.before/`.
- Không đổi: fixture `tools/mcp_mock/fixtures/*.json`, `t4_mocks.py`, `mcp-mocks.yaml`, pack W1, `t7_block.py`.

Lưu ý: lệnh gate `git add -A` cũng stage file của agent khác trong worktree: `docs/specs/ams-inc-12-1-aegis.html`
(agent đồng bộ spec) và `docs/_handoff/ams-inc-12-1-aegis-g8-pass3.md`. Fix này không sửa hai file đó.

## Quyết định cho spec (orchestrator đưa vào AD / R)

1. **R-11 (ii) / AD-53, bổ sung (F-80, user chọn 2026-11-20)**: mã giao dịch PIS thật là dãy số liền 23–32
   chữ số. F-5 che dãy này trước extractor, nên `s04e` còn so trên **chữ OCR thô của chính ảnh đối tác**
   (output `s02b_image_ocr`, ảnh xác định theo vị trí của nó trong `image_items`). Chữ chỉ đọc inline trong
   biểu thức: input `ocr` / `imgs` của `s04e` đặt `None`, không có cột hay output nào giữ. Luật chuẩn hoá:
   bỏ khoảng trắng, tab, `.`, `-` trong chữ OCR. Mã PIS được xét là `transactionCode` dạng số thuần ≥ 9 chữ
   số (bỏ khoảng trắng). Khớp = mã là chuỗi con của chữ đã chuẩn hoá. Luật kết hợp:
   (ii) có = extractor trả mã **hoặc** khớp thô; (ii) đúng = khớp thô **hoặc** mã extractor (đã chuẩn hoá
   `norm`) thuộc mã đơn / mã PIS (luật cũ, cho mã có chữ). Extractor vẫn chỉ đọc chữ đã che. Giới hạn: phép
   so chuỗi con trên chữ đã bỏ phân cách có thể ghép số kề nhau. Với mã ≥ 23 chữ số của chính đơn, khả năng
   trùng ngẫu nhiên là không đáng kể, nhưng mã PIS số ngắn (9–12 số) có rủi ro cao hơn. Đưa vào ledger E2E
   T-11 cùng F-63 (kiểm dạng mã PIS thật trên ảnh đối tác thật).
2. **AD-39 / AD-53, bổ sung (F-81)**: «dãy ≥ 9 chữ số» gồm cả **nhóm chữ số có phân cách**: khoảng trắng,
   hoặc `.` / `-` có tối đa một khoảng trắng mỗi bên, tổng ≥ 9 chữ số. Giá trị extractor trả ra khỏi `s02e`
   che mọi nhóm như vậy, kể cả dính chữ. Chữ OCR trước extractor che nhóm đứng riêng gồm các cụm 1–4 chữ
   số (dạng SĐT), xử lý theo từng dòng, giữ mã đơn của ticket. Nhóm dừng trước giờ `HH:MM`. Che thừa chấp
   nhận được: số tiền ≥ 9 chữ số («100.000.000») và ngày + giờ viết bằng dấu chấm. Đồng hướng với mcps F-62.
3. **R-3 (F-82)**: golden ghim thứ tự ô nhập > ticket (`c121_typed_shop_differs_from_ticket_shop`).
4. **§Verification**: golden 58 case (thêm F-80 ×3, F-81 ×1, F-82 ×1). Mã PIS số và SĐT nhóm dựng lúc
   chạy trong `services/tests/_w3_inc121_doubles.py` (`PIS_DIGIT_ORDERS` thêm 2 đơn lên mock lúc chạy),
   không nằm trong fixture.
5. **Đề nghị (chưa làm)**: chưa có mock mã SO dạng số thuần (pass 3 có gợi ý). Mã SO số thuần thuộc `keep`
   của `s02c`, còn phép so `code_ok` của `s02e` đi qua `norm` nên không phụ thuộc che. Nếu cần ghim thì
   thêm một đơn SO số thuần theo cùng cách dựng lúc chạy.

## Output gate (chạy lại sau sửa cuối)

Chạy trên worktree `wt-inc-12-1`, `PY=~/.cache/ams-usecase-aegis/venv/bin/python`, sau `rebuild.sh` cuối
(finish_one: «workflow khác lệch finish (có sẵn): []»).

```
$ PY scripts/pack_lint.py …/ams-w3-finance-reconciliation.json
OK   services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json (0 finding(s))
$ PY scripts/pack_lint.py …/ams-w1-ticket-coordination.json      # đúng 4 finding có sẵn trên ci
FAIL … (4 finding(s))  voucher_code → wf_ams_inc_07_1 / 14_1 / 19_1; wf_ams_sr_05_1 thiếu shop_value
$ PY scripts/check_pack_versions.py --base 1317fcef
rc=0   (4 cảnh báo #2068: 01_1 / 05_1 / 16_1 / 16_2 đọc ams_w3_conclusions — như pass 2 / 3)
$ PY score121.py wf_ams_inc_12_1.jsonl out          # 58 case
rc=0 · scorer exit 0 | passed True
metrics {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0,
         "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
LONG DIGITS? c121_partner_txn_is_a_serial_masked … in ['s02b_image_ocr']
LONG DIGITS? c121_partner_txn_lettered_serial_masked … in ['s02b_image_ocr', 's02c_image_text', 's02d_image_fields']
LONG DIGITS? c121_partner_txn_pis_digits_mismatch … in ['s02b_image_ocr']
LONG DIGITS? c121_partner_result_digits_masked … in ['s02b_image_ocr']
(không có dòng «PII GROUPED DIGITS»; mã PIS số của đơn được bỏ qua — không phải PII)
$ PY score121.py wf_ams_inc_12_1_broken.jsonl out
rc=1 · scorer exit 1 | passed False (strict 0.0)
$ plainrun services.tests.test_s1_w3_golden
passed 23 failed 0 skipped(needs conftest fixture) 1
$ TMPDIR=<scratchpad> bash compare_tests.sh <21 module như fix 2>
== đỏ MỚI trên nhánh (không có trên ci):            (trống — 0)
== đỏ có sẵn trên ci, nhánh đã hết:
test_s1_w3_pack: FAIL services.tests.test_s1_w3_pack test_the_pack_only_fills_the_generated_draft
rc=0   (worktree tạm ams-compare-* đã gỡ)
$ git diff --cached --name-only 1317fcef -- '*.py' | xargs uvx ruff@0.8.6 check      # 28 file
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

`rebuild.sh` chạy lại lần cuối sau khi sửa comment script: pack và golden giống hệt bản đã chấm (md5).

Ghi chú gate:
- Đột biến (`mut3.py`) xem bảng trên. Mỗi sửa đều có đột biến đỏ. Pack thật không bị ghi.
- Scratchpad dùng chung với agent F-83: `mut.py` cũ của fix 2 đã bị ghi đè, nên fix 3 dùng thư mục riêng `fix3/`.
- Chưa chạy: test PG (`pg_store`, chỉ chạy trên EKS), E2E T-11 (kèm điểm kiểm dạng mã PIS thật trên ảnh đối tác, mục 1 «Quyết định cho spec»).

## Việc còn lại cho orchestrator

1. Đồng bộ spec theo «Quyết định cho spec» 1–4 (R-11 / AD-39 / AD-53 bổ sung, R-3 ghim, §Verification 58 case).
2. Merge `origin/ci` + chạy lại toàn gate (như fix 2).
3. E2E T-11: kiểm dạng mã PIS thật trên ảnh đối tác (rủi ro chuỗi con với mã PIS số ngắn).
