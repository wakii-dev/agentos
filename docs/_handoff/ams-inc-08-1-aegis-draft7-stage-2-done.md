# Stage 2 (bản nháp 7) — T-28 INC-08.1 v1.7.0, 2026-11-12

Issue #2009, nhánh `feat/2009-ams-inc-08-1-aegis` (worktree `tmp/wt-2009`, gốc ci f10a17b3). Chưa commit,
chưa rebase (orchestrator rebase lên ci có #2007/#2008). Spec: `docs/specs/ams-inc-08-1-aegis.html` R-15, R-16,
AD-50…AD-57, OQ-18. Đọc cùng stage 1: `ams-inc-08-1-aegis-draft7-stage-1-shared.md`.

## Đường sản xuất pack (giống bản nháp 5/6, không sửa tay pack thành phẩm)

1. **Binding** `docs/specs/_tools/dwf-tool-bindings.json`: `INC-08.1#0.after` + `order_codes`; `#1.after` thay bằng
   15 phần (bảng dưới); `#3.after` = lookup → sort → 2 column_derive → ảnh. Ghi chú bản nháp 7 nối vào `note`.
2. **Draft**: các bước INC-08.1 do chính bộ sinh dựng (`_pack_from_template_build._steps` trên 3 dòng mẫu TT 0/1/3,
   workbook ngoài repo — OQ-17) rồi thay vào `drafts/…`. Dựng lại với binding CŨ ra giống hệt draft cũ trừ 2 pin phiên
   bản đã lệch sẵn trên ci (bộ sinh nay chọn `jira_get_issue@1.0.1`, `workflow_handoff@1.1.0`). Giữ đúng bản đang
   chạy: s00a 1.0.1 (như pack thành phẩm trên ci), handoff **1.0.0** (đổi sang 1.1.0 là đổi hành vi, ngoài phạm vi).
3. **Overlay** `authoring/…` (chỉ giá trị tác giả) → **thành phẩm** qua `pack_from_template.finished()`, bỏ 13 mục
   `shop_value` có sẵn (lệch có từ trước, như bản nháp 6). Ghi 2 lần: SHA-256 không đổi.
4. **Bộ sinh chỉ đặt được định nghĩa có library key** (`load_library` bỏ định nghĩa không key) ⇒ thêm key:
   `table_unnest@1.0.0` (mới ở stage 1, chưa phát hành), `table_sort@1.0.1` và `table_group_summary@1.0.1` = 1.0.0 +
   key, cùng op/hợp đồng (1.0.0 bất biến; ca hợp đồng chép sang 1.0.1). `library-table` vẫn 1.21.0.

## Chuỗi bước 1.6.1 → 1.7.0

| 1.6.1 | 1.7.0 | Skill | Việc |
|---|---|---|---|
| s00a, s00b | s00a, s00b | (như cũ) | đọc ticket, `has_media` |
| — | **s00c_order_codes** | column_derive | `order_codes`+`order_code` bỏ trùng giữ thứ tự; không có ⇒ `regex_findall` tiêu đề+mô tả, mẫu `\b[0-9]{20,25}\b` là DỮ LIỆU của bước (OQ-18); nhánh `if` lười ⇒ có mã nhập thì không quét; chữ > 10 000 ⇒ không quét (`text_too_long`); `count`, `run_codes` (rỗng khi > 10), `codes_phrase` |
| s01a | s01a | get_order_by_order_code | `for_each {over run_codes, as order, max_items 10, on_item_error continue}`, guard `has_media` (R-14) giữ; bỏ degrade riêng |
| — | **s01b_order_list** | column_derive | gộp items + report: mỗi đơn `resolved`/`unresolved_reason` (không tìm thấy / không thanh toán / lỗi tra), `pay_rows`, `gw_rows` (chỉ đơn có OMS), `oms_rows`, đếm; guard media+mã; 4 `cases` loại trừ nhau: chưa ảnh / 0 mã / mô tả quá dài / > 10 mã |
| — | s01c_order_rows · s01d_payments | table_unnest | bảng đơn; bảng mã thanh toán có `orderCode` (s01d: degrade "mọi đơn chưa tra được" = các lý do) |
| s01c / s01d | s01e_payment_rows / s01f_payment_table | column_derive / template_columns_select | như cũ + `unpaid_flag`, `owing_flag`; bảng thêm cột "Mã đơn" |
| s01b + s01e | s01g_payment_totals | table_group_summary | theo `orderCode` (đã thu/chưa thu/còn phải thu + các tổng) |
| — | s01h_gateway_rows · s01i_oms_rows · s01j_oms_columns | table_unnest ×2, column_derive | hai bên đối chiếu; s01j giữ đủ cột khi OMS rỗng `[]`; s01h degrade "chưa có dữ liệu OMS" khi không đơn nào có OMS |
| s01f / s01g / s01h | s01k / s01l / s01m | keyed_reconcile [orderCode, paymentCode] / column_derive (+cờ) / table_group_summary | đối chiếu, `amount_unknown` (R-11) giữ, đếm theo đơn |
| — | s01n · s01o | table_lookup | gắn tổng, gắn đối chiếu vào từng đơn (s01o bỏ qua khi không có OMS) |
| s01i + facts của s03a | s01p_order_facts | column_derive | `${s01o.rows_mapped \|\| s01n.rows_mapped}`; facts của 1.6 + câu số tiền + phần đuôi ghi chú; đơn chưa tra được: facts null |
| s03a | s03a_detect | rule_table_decision | `order_unresolved` + 10 luật cũ, theo từng dòng |
| s03b | s03b_conclusion | table_lookup | [use_case, project, check_id] → bảng |
| — | s03c_conclusion_order | table_sort | priority asc, resolved desc ⇒ dòng 0 quyết PL/đội/label |
| — | s03d_order_lines · s03e_ticket_text | column_derive ×2 | dòng ghi chú + dòng nguồn ảnh mỗi đơn (thứ tự ticket); gộp `\n` / ` ` |
| s03c / s03d | s03f_evidence / s03g_handoff | ảnh / handoff 1.0.0 | ảnh một bảng, cột đầu "Mã đơn"; MỘT chuyển giao, guard `check_id and (pl or conclusion)` |

Bảng `ams_w2_conclusions` 1.1.0 → **1.2.0**: + `priority` (integer; mismatch 1, not_paid 2, partly_paid 3, paid 4; dòng khác null).
Đầu vào: `order_code` không bắt buộc; `order_codes` (array, `items.pattern` = mẫu của `order_code`, nhãn "Các mã đơn hàng").
Thẻ kết quả: s03a (thêm `orderCode`, `unresolved_reason`, nhãn `order_unresolved`), s01g, s01f, s01l. Version **1.7.0**.
12 workflow W2 khác: canonical JSON giống hệt HEAD (đã so).

## Lệch so với thiết kế (lý do)

- **Thêm bước** ngoài AD-55: s01b (gom item None/{} thành dòng có lý do — item `None` trộn object làm `explode` lỗi), s01j
  (OMS `[]` ⇒ bảng 0 dòng không có cột khoá), s03d (`*` của ref trả giá trị KHÁC NHAU, không dùng để ghép danh sách song song).
- **Đơn tra lỗi/không thấy** làm thẳng trong s01b thay vì `table_lookup` left_only (kết quả như nhau, ít bước hơn).
- **Một đơn thiếu OMS trong ticket nhiều đơn**: không degrade cả lượt (dòng của đơn ghi "chưa đối chiếu OMS"); chỉ degrade
  khi KHÔNG đơn nào có OMS — với 1 mã y hệt 1.6.
- **Guard chuyển giao** đọc `rows_sorted.0.conclusion` thay `_join_status` (mỗi lookup trong chuỗi thêm `_join_status_N`, tên không ổn định).
- **2 lỗi chung sửa ở tầng chung** (G4.3, có test đỏ-khi-revert): `operations/merge.py::_nulls_to_none` gọi `pd.isna` trên ô
  danh sách ⇒ "truth value of an empty array" khi left join có dòng không khớp cạnh cột `labels: []`; schema `sort.group_first_seen`
  từ chối `""` trong khi op coi là "không nhóm" ⇒ mọi usage `table_sort` không đặt tham số này đều hỏng.
- **Sửa UX chat** ở `ai/chat_cards.py::row_value_text` (thẻ xác nhận): danh sách hiện "A, B" (BE, không chạm FE).

## Golden (decision_strict_min 1.0)

25 ca = 17 ca 1.6 (đường dẫn ghim lại theo id mới; script đối chiếu từng giá trị cũ ↔ mới: 0 lệch nghĩa, 4 khác hình thức:
`_join_status left_only` ↔ `conclusion null`; s01a của 3 ca chưa ảnh là `succeeded` với item `skipped`, 0 lời gọi) + 8 ca mới:
2 đơn paid+mismatch ⇒ ICT, ghi chú 2 dòng, ảnh 2 dòng · paid+not_paid ⇒ Payment · 1 không thấy + 1 paid ⇒ chuyển giao, dòng lý do ·
mọi đơn chưa tra được (0803 + 0811 lỗi) ⇒ degraded, 0 ghi · 11 mã ⇒ degraded, 0 lời gọi RSA · không nhập mã ⇒ đọc 2 mã 23 chữ
số từ mô tả · mã nhập thắng mã trong ticket · ticket đã có PL `["ICT1"]` (R-16). `_broken` ghim lại id, vẫn exit 1.
Mock: `ict-order-read` + `ICT-MOCK-0811` (`$tool_error`), `99000000000000000000801/802` (bản sao 0801/0802).

## Kết quả đã chạy (offline, `--noconftest`)

| Cổng | Kết quả |
|---|---|
| golden INC-08.1 (`test_the_golden_passes_every_r8_gate`, 14 run W2) + `_broken` (13) | 25 ca strict 1.0, evidence 1.0, 0 ghi; `_broken` exit 1 — 27 passed |
| `test_s3_w2_inc08_orders.py` (mới) · media · texts | 12 · 27 · 31 passed |
| `test_s3_w2_golden.py` (INC08) | 25 passed, 1 failed = R-16 (xem dưới, cần #2007) |
| `test_s3_w2_pack.py` | 28 passed, 1 failed `test_the_finished_pack_is_the_draft_plus_the_overlay` (có sẵn: `shop_value`), 2 error PG |
| Đỏ khi revert | golden: chỉ lấy mã đầu ⇒ 4 ca mới đỏ; bỏ priority ⇒ 3; bỏ giới hạn 10 ⇒ ca 11 mã; fold không kiểm thanh toán / bỏ guard ⇒ no_order/no_payments; `num()` ⇒ 0808; bỏ đối chiếu ⇒ 0806/0807/2 đơn; R-11 ⇒ 0809/0810; bảng đổi đội ⇒ 9 ca not_paid. `merge.py` cũ ⇒ test mới đỏ + ca "1 không thấy + 1 paid" failed ở s03b; schema cũ ⇒ test mới đỏ + mọi ca có kết luận failed ở s03c; `chat_cards.py` cũ ⇒ test thẻ xác nhận đỏ (`['A', 'B']`) |
| Bộ offline 42 file (danh sách của bản nháp 6 + stage 1, trừ `test_s1e_pack_tables_admin` cần `AGENTOS_DB_URL`), chạy cùng lệnh ở checkout chính ci f10a17b3 | ci: 47 failed / 17 error (64 mục); nhánh: 63 mục trước khi sửa 2 test kỳ vọng cũ. Chỉ có ở nhánh, sau khi sửa: **2** — `test_s3_w2_golden::…pl_the_team…` (R-16, hết khi rebase) và `test_pack_catalog_reseed::test_w2_gateway_row_older_than_its_contract_still_fails_loud` (xem "Hồi quy cần quyết"). 5 mục đỏ trên ci xanh ở nhánh (3 `test_dwf_pack_from_template[ams-w2]`, `test_inc08_reads…`, `test_only_author_data_differs…`). Đã cập nhật kỳ vọng đúng hành vi mới: `test_r3_slots` (chat điền `order_codes`, AD-51), `test_transform_explode` (key thư viện) |
| `pack_lint` W2 + library-table | 0 finding cả hai |
| `check_pack_versions --base HEAD` (W2, library-table) | rc 0 |
| 12 workflow W2 khác | canonical JSON = HEAD (chỉ `wf_ams_inc_08_1` + `tables` đổi) |
| ruff (mọi `.py` đổi/mới) · `lint-guardrails.sh` toàn repo | All checks passed · PASSED WITH WARNINGS (không cảnh báo mới ở tệp đổi — chưa so từng dòng) |
| `secret-scan.sh` trên mọi tệp đổi/mới | BLOCK 0, WARN 0 |

## Hồi quy cần quyết (owner/orchestrator)

`check_result_refs` (install) bắt được "dòng catalog cũ hơn hợp đồng thiếu `omsPayments`" vì 1.6 đọc
`${s01a.omsPayments}`. 1.7 đọc trường trong biểu thức trên `${s01a.items}` (for_each) — kiểm tĩnh không thấy nữa;
lúc chạy, đơn thiếu OMS ⇒ lượt degraded "Chưa có dữ liệu ghi nhận OMS…" (giải quyết được, không im lặng), nhưng mất cảnh báo
lúc cài. Test để đỏ, không nới. Đề xuất issue `kind::tech-debt`: `pack_checks.check_result_refs` xét cả trường của item
for_each (vd khai `for_each.reads: [...]` hoặc phân tích biểu thức đọc `items`).

## R-16 (ticket đã có PL)

Ca golden không thấy được đầu vào chuyển giao (engine giả không kiểm `check_declared_inputs`), nên R-16 được ghim trong
`test_inc08_hands_w1_02_the_pl_the_team_and_the_evidence_of_its_conclusion` (đọc đầu vào chuyển giao đã resolve, đòi `pl == "ICT1"`):
- **Không có #2007** (HEAD f10a17b3): `assert (['ICT1'], 'payment', []) == ('ICT1', 'payment', [])` — 1 failed.
- **Chép tạm từ origin/ci** `run_vars.py`, `workflow.py`, `executor.py`, `_golden_fake_engine.py`: test này + 14 golden W2 — **15 passed**.
- Đã trả lại đúng 4 tệp (`git checkout --`, xoá `run_vars.py`; `git status` sạch cho 4 tệp). ⇒ Trên nhánh CHƯA rebase test này đỏ
  (đúng là lỗi R-16); sau khi orchestrator rebase lên ci (có #2007) sẽ xanh.

## Tệp đổi (stage 2)

`docs/specs/_tools/dwf-tool-bindings.json` · `packs/drafts|authoring|(thành phẩm)/ams-w2-order-payment-investigation.json` ·
`packs/library-table.json`, `packs/trials/library-table.json` (key + 2 phiên bản) · `services/tests/fixtures/workflow_golden/wf_ams_inc_08_1{,_broken}.jsonl` ·
`tools/mcp_mock/fixtures/ict-order-read.json` · `services/runtime/operations/merge.py` · `services/runtime/specs/schemas/operation_kinds.schema.json` (sort) ·
`services/runtime/ai/chat_cards.py` · test: `test_s3_w2_golden.py`, `test_s3_w2_pack.py`, `test_s3_w2_inc08_media.py`, `test_s3_w2_inc08_texts.py`,
`test_s3_w2_inc08_orders.py` (mới, 12), `test_merge_unmatched_none.py` (+1), `test_transform_sort.py` (+1), `test_slots_pattern_list.py` (+1 thẻ xác nhận), `test_r3_slots.py` (kỳ vọng AD-51), `test_transform_explode.py` (key) ·
tệp này. Ngoài danh sách brief: bindings, library-table (+trials), merge.py, schema — lý do ở trên.

## Còn mở

- OQ-18 (AMS xác nhận thứ tự priority + mẫu mã đơn). Mẫu hiện tại không bắt mã dính chữ (`SO123…`), cố ý (word-bounded).
- OQ-17: workbook cần dòng/bước tương ứng; `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` và tài liệu sinh từ binding chưa sinh lại (cần workbook).
- Spec §Tasks T-28 + Reviewer Log chưa cập nhật ở nhánh này (spec do orchestrator giữ).
- `regex_findall` > 100 mã khác nhau trong mô tả ⇒ bước s00c lỗi có tên (fail-loud), chưa degrade.

## Chưa kiểm

- Chưa kiểm: pytest đầy đủ + test cần PG (`test_s3_w2_pack` install/publish) trên EKS (`scripts/test-eks.sh`) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: lane golden qua ingress thật, Temporal (for_each + patch), aegis/RSA ICT thật, lượt chat thật (thẻ xác nhận) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: review G8 độc lập, xem ảnh bằng chứng PNG thật.

## Rebase (orchestrator, 2026-11-12)
Đưa nhánh lên origin/ci 757faff8 (đã có #2007, #2008). `library-table` trên ci đã lên 1.21.0 (hr-07a) và 1.22.0 (comment_staleness) ⇒ phần của bản nháp 7 đổi thành **1.23.0** (ghi chú version giữ cả hai dòng của ci).
