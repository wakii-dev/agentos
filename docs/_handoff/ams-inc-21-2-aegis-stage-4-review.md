# ams-inc-21-2-aegis — Stage 4: rà độc lập (G8)

## Reviewer Log

Pass 1 — 2026-12-14

- Phạm vi: `git diff origin/ci...HEAD` trên worktree `tmp/wt-3068`, HEAD `6e7397f28`, nền `origin/ci` `5ba02eb8b` (không fetch). Chỉ đọc; file duy nhất tạo ra là file này.
- Cách rà: đọc spec §Design / AD / OQ, đọc fragment `wf_ams_inc_21_2.json` đến từng biểu thức, so JSON hai pack với `origin/ci` bằng script (không đọc cả file 3 MB), tự chạy lại các test mới offline (gọi hàm test trực tiếp và `pytest --noconftest`, vì conftest đòi Postgres), tự dựng phép đối chiếu độc lập cho `sku_scope` / `boom_kind` / `excluded_by_hotsale` trên 400 dòng ngẫu nhiên (0 lệch), thử vé lạ qua `s00c` thật, chạy `pack_lint` và `check_pack_versions` cho cả nhánh lẫn ci.
- Không tin kết luận trong handoff Stage 1–3; mọi số dưới đây là số tự đo.

## Verdict: PASS (0 P0, 0 P1). Chưa đạt mục tiêu 0 P0–P3: còn 5 P2 và 8 P3.

Không có finding chặn merge ở mức code / dữ liệu. Năm P2 là rủi ro hành vi cần owner quyết hoặc sửa dữ liệu trước E2E (Stage 5); không cái nào đòi sửa code nền tảng.

## Kết quả theo trọng tâm

| # | Trọng tâm | Kết quả |
|---|---|---|
| 1 | Đúng spec: 10 luật + `lookup_failed`, ưu tiên, PL / câu phản hồi | Khớp. `s06a_detect` có 11 id luật / 13 phần tử (`unexplained` ba dòng, điều kiện loại trừ nhau). Bảng độc lập `_expected` trong test + 3072 tổ hợp cờ + 1408 dòng `s05e` thật: mỗi dòng đúng một luật. Tôi chạy lại: xanh. Không tìm được tổ hợp cờ ngoài lưới (xem F-1…F-3 cho lệch ngữ nghĩa, không phải lệch bảng). 10 dòng `ams_w2_conclusions` khớp bảng spec (priority 1…10, PL Data, `pl_classify_only` đúng, `boom_missing` PL trống); câu `Loại KM này không lên boom theo quy định hiện hành.` đúng nguyên văn |
| 2 | Harness P1 / G4 | Đạt. 0 file `.py` production mới / sửa (chỉ test); `git diff --name-status` không có `services/runtime/**` ngoài pack. W1-01 chỉ đổi số phiên bản (pack W1 sinh: duy nhất `wf_ams_w1_01.version`). Không `if` theo mã UC |
| 3 | Rò rỉ + token | Đạt. `mcp_server_strategies` = `{ict-boom-read, ict-promotion-read: item_actor_sso}` chỉ ở workflow này; chiến lược mặc định hai server vẫn `user`; 4 bước đọc có `actor_from` = Monitor. Quét dòng `+` của toàn diff: không host nội bộ, không `Bearer` / JWT / mật khẩu; `updateBy` chỉ ở mock (`NV-MOCK-9xx`), doc và test. Còn F-8 (P3) |
| 4 | Bàn giao / vòng lặp | Đạt. `s07e_handoff` cùng khoá với `s05h_handoff` của INC-21.1 (`single_card`, `item_key` `${issue_key}:conclusion`, `allowed_targets` `["wf_ams_w1_02"]`, cùng tập `handoff_inputs`, đều nằm trong input khai báo của W1-02). Không vòng: W1-01 chấm UC trên tiêu đề + mô tả + tệp văn bản (`s01c` chỉ đọc `text/*`), không đọc comment và không OCR ảnh, nên comment / ảnh bằng chứng do AMS ghi không làm vé đổi UC |
| 5 | Hành vi W1 đổi | Xem F-2, F-9. Dữ liệu đúng thiết kế; rủi ro nằm ở độ phủ bằng chứng |
| 6 | Chữ người dùng + lint | `pack_lint`: 16 finding (W2) và 3 (W1), **giống hệt `origin/ci`**; 0 finding mới; baseline `.user-text-baseline.tsv` / `.ticket-note-baseline.tsv` không đổi. Lint không quét chữ sinh bằng biểu thức nên bỏ sót F-4, F-6, F-7 |
| 7 | Phiên bản | Không chung số với ci: W1-01 1.142.0→1.143.0, `ams_use_case_fields` 1.58.0→1.59.0, `ams_required_fields` 1.49.0→1.50.0, `ams_use_case_routes` 1.23.0→1.24.0, `ams_use_case_keywords` 1.46.0→1.47.0, W2 `pack_version` 0.7.75→0.7.76, `ams_w2_conclusions` 1.62.0→1.63.0, `ams_boom_promo_outputs` mới 1.0.0. `check_pack_versions --base origin/ci` rc 0. Pack W2 so với ci: 0 workflow khác đổi; chỉ thêm `wf_ams_inc_21_2`, 1 bảng, 10 dòng kết luận, `intent_labels`, `deployment.workflow_tenants` (`fptshop`), `_comment` (thêm cuối, giữ nguyên các mục cũ), `pack_version` |
| 8 | Test | Xem mục «Test» dưới |
| 9 | Chuỗi «INC-21.1» ở `s00c` | Còn nguyên: F-12 (P3, đã biết) |

## Finding

### P2

**F-1 (P2, likely) — Cửa sổ giờ của CTKM đọc là UTC có thể cho câu «đúng thiết kế» sai, gửi thẳng requester.**
`services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_inc_21_2.json:1104` (`ct`), `:1434` (`fh`), `:1450` (`hour_ok`); luật `promo_not_in_effect` ở `:1717`; câu nói với requester ở dòng `promo_not_in_effect` của `ams_w2_conclusions`.
Đường chạy: `fromHour` / `toHour` của Promotion được so với giờ tạo ticket **tính theo UTC** (AD-13, «như SR-23.2»), trong khi ngày được so theo giờ VN (`cv`). Nếu ICT lưu giờ theo giờ địa phương thì CTKM có cửa sổ giờ, vé tạo trong khoảng lệch 7 giờ, sẽ ra `promo_not_in_effect` và requester nhận «chưa tới hoặc đã hết hiệu lực… đây là thiết kế của hệ thống» khi thực tế đang hiệu lực. Golden `c14…c20` ghim đúng giả thiết UTC nên không phát hiện được nếu giả thiết sai; chưa có response thật của aegis.
Vì sao quan trọng: đây là kết luận tự tin sai, đi thẳng ra requester (nhánh `reply_only`, tự duyệt theo chính sách khi Monitor thuộc AMS), và là loại sai khó thấy.
Đề xuất: ở Stage 5, lấy một CTKM có `fromHour` / `toHour` thật (vd. KM-1126-0810) và đối chiếu bằng response thật trước khi tin luật; tới lúc đó, hoặc (a) hạ nhánh «hết hiệu lực chỉ do giờ» về `unexplained` (thêm cờ `hour_only_out` vào `s05e`, luật vẫn là dữ liệu), hoặc (b) ghi vào mô tả MR là điểm AMS phải xác nhận trước go-live.

**F-2 (P2, likely) — Bằng chứng hồi quy định tuyến W1 không đại diện cho vé INC-21.1 thật; INC-21.2 bế tắc với vé «boom không in được» có nhắc KM.**
`docs/_handoff/ams-inc-21-2-aegis-stage-1-b-scoring.md:115` (mục 6), dữ liệu W1 trong `packs/ams-w1-ticket-coordination.json` (bốn bảng; các dòng `INC-21.2` ở 447, 1997, 5182, 6723…6765; hai dòng INC-21.1 thêm `none_of` KM nằm trong bảng `ams_use_case_keywords`); fragment `:1658` (`boom_missing`).
Đường chạy: vé INC-21.1 điển hình («không in được boom hotsale… shop đã áp mã KM / CTKM hotsale») nay thành INC-21.2 (đúng hai chuỗi AD-12). INC-21.2 kiểm `boom_ok` trước, boom chưa hiện ⇒ `boom_missing`: PL trống, không câu cho requester, ghi chú «thuộc lỗi không in được boom, nhờ kiểm tra lại»; không có đường sang INC-21.1. Vé từng được INC-21.1 kết luận tự động (hướng dẫn chọn lý do in, chuyển Data, trả lời requester) nay chỉ còn ghi chú cho người.
Bằng chứng đo: 327 chuỗi có «boom» trong 101 856, toàn bộ là chuỗi trong test / golden tổng hợp; **0 vé thật**. Số 0 «gained» và 5 «lost» (cả 5 là hai chuỗi AD-12) không nói được tỷ lệ vé thật bị chuyển. Spec R-9 yêu cầu chấm lại 143 vé mẫu, đã thay bằng corpus này theo quyết định owner (AD-10), nhưng corpus thay thế không có vé nào do người dùng viết.
Vì sao quan trọng: đổi hành vi của UC đã DONE, quy mô chưa biết.
Đề xuất: trước go-live (không cần trước E2E) lấy 20–30 vé FADS đã đóng của INC-21.1 (Jira search, chỉ đọc) và đếm bao nhiêu có `bo+m` và KM/CTKM/khuyến mãi; ghi số đó vào mô tả MR cho chủ W1. Nếu cao, cân nhắc cho `boom_missing` có một câu cho requester hoặc siết luật chữ cho cụm «không in được».

**F-3 (P2, likely) — Ticket nêu cả «boom giá» lẫn «hotsale» đòi đủ cả hai nhóm boom, nếu thiếu một nhóm thì `boom_missing` dù câu hỏi là «vì sao thiếu dòng KM».**
`wf_ams_inc_21_2.json:1342` (`boom_group_ok`), `:873` / `:881` (`groups_asked` / `groups_named` ở `s00c`).
Đường chạy: tên sub use case của sheet là «boom giá thường / boom giá hotsale»; FADS-53212 viết «boom giá & boom giá hotsale». `groups_asked` ra cả `BoomGia` và `BoomGia_Hotsale`, `groups_named = 1` ⇒ phải có đủ cả hai trong `groups_present`; SKU chỉ có một loại boom ra `boom_missing` (không kết luận, không câu cho requester). Golden `a3` / `a4` ghim hành vi này cho trường hợp nêu một nhóm; không ca nào ghim «nêu hai nhóm, SKU có một».
Đề xuất: owner / AMS chọn «đủ cả hai» hay «có một trong các nhóm đã nêu». Nếu chọn «một trong», đổi `boom_group_ok` ở `s05e` (một biểu thức) và thêm hai ca golden.

**F-4 (P2, confirmed) — Câu xin bổ sung của `need_info` sai khi vượt trần SKU / mã KM và thừa khi chỉ thiếu một trường.**
Bảng `ams_w2_conclusions`, dòng `INC-21.2 · need_info`, cột `requester_reply_cause` (`packs/ams-w2-order-payment-investigation.json`, 10 dòng INC-21.2 ở khoảng dòng 1160–1295; bản nguồn nằm trong overlay `authoring/`); `wf_ams_inc_21_2.json:2207` (`reply_parts`), `:2215` (`comment_actions`), `:929` (`missing`).
Golden `x06_eleven_skus_asks_requester` ghim reply: «Ticket chưa đủ thông tin để kiểm tra: **thiếu quá 10 mã sản phẩm một lượt** (ticket có 11 mã). Nhờ anh/chị bổ sung mã shop, mã sản phẩm, mã chương trình khuyến mãi và ảnh màn hình boom.» Vé có 11 SKU bị bảo «bổ sung» cả bốn thứ (nên chia vé); `x03` (chỉ thiếu mã KM) cũng bị xin cả bốn. `thiếu quá …` là câu lỗi ngữ pháp. W1-01 hỏi trước các trường thiếu nhưng không kiểm trần 10 / 5 nên nhánh trần vào được W2.
Đề xuất: bỏ câu hành động cứng ở cột `requester_reply_cause` (chỉ giữ câu «thiếu …» sinh từ `missing_text`), và khi `missing` có «quá …» thì diễn đạt «ticket có X mã, tối đa Y mã mỗi lượt; anh/chị tách thành nhiều ticket». Sửa dữ liệu + biểu thức `missing`, không đụng code nền tảng.

**F-5 (P2, confirmed) — Hợp nhất phải đi cùng Stage 5; hiện W1-01 đã chọn INC-21.2 nhưng đích chưa nằm trong `allowed_targets` và workflow còn `tested`.**
`ams-w1-ticket-coordination.json` (`s07c_action.params.allowed_targets`, không có `wf_ams_inc_21_2`); `test_ams_3068_inc212_w1_routing.py:155`.
Đường chạy: nếu MR hợp nhất ở trạng thái HEAD, vé boom + KM đi INC-21.2 rồi bị từ chối ở bước chuyển; vé đang chạy ngon ở INC-21.1 hỏng. Owner đã biết (AD-11) và test W1 cố ý ghim «allow-list ⊆ published».
Đề xuất: ghi thành điều kiện MR (không merge trước khi `status: published`, `allowed_targets` đã thêm, `TESTED` ở `test_s3_w2_pack.py:48` đã bỏ, và test `test_the_finished_workflow_…` xanh). Nhớ sau khi thêm vào `allowed_targets`, bump W1-01 lần nữa (hiện 1.143.0 chỉ bump vì bảng).

### P3

**F-6 (P3, confirmed) — Mã kiểu thô của API đi vào ghi chú.** `wf_ams_inc_21_2.json:1566` (`excl_type`), `:2188` (`team_line` «kiểu loại trừ: …»). Giá trị `promotionExcludeType` (golden: `ByOrder`) in nguyên văn trong `ticket_note` cho PL Data; test `bad` của ghi chú không có `ByOrder`. Chấp nhận được với đội Data nhưng khác chuẩn «chữ người dùng»; đề xuất map qua bảng nhãn (dữ liệu) hoặc bỏ cụm này khỏi `ticket_note`, giữ ở cột thẻ kết quả.

**F-7 (P3, confirmed) — Mã nhóm boom / mã quy trình hiện ra cho người dùng; lint không bắt.** `ticket_note` ghi «nhóm boom có: BoomGia, BoomCauHinh; cần: BoomGia_Hotsale» (golden `a3`); nhãn thẻ kết quả «… (8)» ở `:596` và các `value_labels` khác; ảnh bằng chứng lấy `reason` của luật nên mở đầu «Bước 8: …» / «Bước 5/6 (Data): …» (`:1636…1797`); tiêu đề ghi chú «(đọc qua API lúc chạy)» ở `:2394`. Tất cả **kế thừa y nguyên từ INC-21.1** (đếm trong cùng workflow: `đọc qua API` 1/1, `Bước 8` 8/8) và regex `user_text` chỉ bắt `(bước N)` có ngoặc + chữ theo literal, không bắt chữ sinh bằng biểu thức. Không vi phạm ratchet; ghi lại để dọn chung một lần cho cả hai UC.

**F-8 (P3, likely) — `updateBy` còn nằm trong dữ liệu trung gian của lượt chạy.** Nguyên bản trả về của `getPromotionRulesByCode` (có `updateBy`) bị `s05c_gather` (`:1223`, cột `rules`) mang tiếp qua `s05d`, `s05e`, `s07a`. Đầu ra bước `s04` thì không tránh được; ba bước sau thì tránh được nếu `pairs` chỉ giữ các trường cần (`outputs`, `promotionExcludes`, `creationTime`). Ghi chú / ảnh / thẻ đều sạch (test `…never_reads_the_staff_code…` quét `steps` + `result_steps` chỉ tìm chữ `updateBy` literal, không chứng minh được dữ liệu không đi qua cột). Nếu «log» trong yêu cầu gồm nhật ký bước của run thì cần thu hẹp; nếu aegis `response.select` đã bỏ trường này ở môi trường thật thì không cần.

**F-9 (P3, likely) — Dòng từ khoá INC-21.2 để `project = ''` nên chạy ở TADS / VADS.** `ams-w1-ticket-coordination.json` dòng từ khoá INC-21.2 (`KEYWORD_ROW` ở `test_ams_3068_inc212_w1_routing.py:42`). Scoring doc dòng 14/17/20/23 và `:117`: ở VADS vé boom + KM nay hoà 2–2 với `SR-02.2-VAC` (trước: SR-02.2-VAC 2 thắng INC-21.1 1) ⇒ «mơ hồ». Chuỗi thử là chuỗi tổng hợp, và VAC ít khi nhắc boom, nên rủi ro thấp; sửa gọn là `project: FADS` cho dòng INC-21.2 (UC chỉ có ở FADS, `ams_use_case_fields` cũng chỉ FADS). Lưu ý hai dòng INC-21.1 mang `none_of` KM ở mọi project, nên nếu giới hạn INC-21.2 thì vé Long Châu boom + KM sẽ không khớp UC nào; chọn cách nào là quyết định của chủ W1.

**F-10 (P3, confirmed) — Test ghim `len(rows) == 50` mất vế giải thích.** `test_ams_2841_w102_ack_comment.py:82`: chú thích mới «+ INC-21.2; + SR-16.1; + SR-02.3-VAC; 46 on ci» cộng ra 49, đã bỏ vế `+ FADS · INC-09.1 (#3060)` của ci. Số đúng, lời giải thích sai.

**F-11 (P3, confirmed) — Sửa ghim không thuộc phạm vi.** `test_s3_w2_golden.py:45` (`== 31 and == 32`, kèm chú «ghim của ci đã lệch một workflow»): sửa ghim đang đỏ sẵn trên ci; nếu nhánh khác cũng sửa dòng này thì xung đột. Giữ được vì đúng số, nhưng nên nêu ở mô tả MR.

**F-12 (P3, confirmed, đã biết) — Hai chuỗi lỗi cấu hình của `s00c` còn ghi «INC-21.1».** `wf_ams_inc_21_2.json:738` (`shop_index`) và `:754` (`sku_index`); dòng mã KM (`promo_index`) đã ghi «INC-21.2». Sửa chữ cùng lúc nếu phải sinh lại pack.

**F-13 (P3, confirmed) — Một khẳng định test vô nghĩa.** `test_ams_3068_inc212_pack.py:426`: `assert text[0].isupper() or text[0].islower() and where.endswith(":result")` luôn đúng với mọi chữ cái (`islower` hoặc `isupper`, riêng chữ số / dấu mới đỏ). Không ảnh hưởng độ phủ vì `INTERNAL` mới là phép kiểm chính; xoá hoặc sửa thành kiểm đúng ý (câu `:cause` phải viết hoa).

## Test (mục tiêu 8)

Chạy cục bộ không cần Postgres (hàm test gọi trực tiếp / `pytest --noconftest`): xem mục kết quả ở cuối file. Tóm tắt phân loại:

- **Thật sự đỏ khi gỡ phần sửa** (đã đọc nội dung; mutation tự kiểm một phần): bộ ba `…golden_is_red_when_a_rule_or_the_unknown_kind_guard_is_reverted` (bỏ luật hotsale / hết hiệu lực / đảo AD-6), `…without_the_trial_row_the_same_cases_do_not_reach_rule_7`, `…each_rule_is_needed` (gỡ từng luật đổi kết quả), `…without_the_data_the_branch_is_gone` (gỡ dòng từ khoá / `none_of` / route), `…reads_run_as_the_monitor_only_in_this_workflow` (đổi chiến lược), `…one_hand_over…` (`single_card`, `allowed_targets`, khai báo input), PII (`updateBy` thêm vào bước / thẻ).
- **Phụ thuộc chính cách viết lại bảng spec** (đủ, nhưng không độc lập với người viết): `_expected` ở `test_ams_3068_inc212_pack.py:113` lặp thứ tự luật; đã bù bằng golden và 0 lệch ở phép đối chiếu độc lập của tôi trên 400 dòng ngẫu nhiên cho `sku_scope`, `boom_kind`, `excluded_by_hotsale`.
- **Vô nghĩa / luôn xanh:** F-13; `test_every_other_golden_ticket_has_a_monitor` và `test_the_mock_data_does_carry_a_staff_code…` là điều kiện tiên quyết chứ không phải hành vi, chấp nhận được.
- **Độ phủ biên:** quá 10 SKU (`x06`), quá 5 mã (`x07`), đúng 10 × 5 (`x08`), không Monitor (`x01`, và test mọi bước sau `s05a` bị guard), 403 một dòng (`k3`) / mọi dòng (`k6`), một dòng lỗi (`k1…k4`), mọi dòng lỗi (`k5`, `k7`, `k8`), mã lặp (`j4`), mã chữ thường (`b3`), ngày trần / giờ biên (`c01…c20`). **Thiếu:** ticket nêu cả hai nhóm boom mà SKU chỉ có một (F-3); vé có nhiều SKU × nhiều mã mà một cặp bị loại ở giữa danh sách (mô phỏng `for_each` bỏ mục giữa, golden chỉ lỗi ở mục đầu / cuối); trường `fromHour` / `toHour` ở định dạng khác `H:mm` / `HH:mm(:ss)` (`fh` / `th` trả rỗng ⇒ cả ngày, im lặng); `itemInputs` có cả `itemCode` lẫn `categoryCode` trong cùng một phần tử (hiện coi là `not_listed`).
- Ba ca `k1`, `k2`, `k4` chạy `failed` do `SystemFaultHeld`, và test `…fragment_and_runs_for_fptshop_only` đỏ do `FinishError` có sẵn trên ci: theo quyết định owner, không tính là lỗi. Hệ quả cần nhớ: phép kiểm «bản sinh = fragment» đang không chạy được; phải xanh lại trước khi publish.

## Việc tôi KHÔNG kiểm được

- Kết quả chạy `pytest --noconftest` cho `test_ams_3068_inc212_w1_routing.py` (≈ 60 ca tham số, mỗi ca nạp lại pack W1) và `test_ams_2084_sr232_routing.py`: tôi bật tiến trình nền nhưng nó chưa kết thúc khi viết báo cáo, nên **chưa xác nhận xanh / đỏ** hai file này; chỉ rà bằng mắt (khớp bảng chấm `stage-1-b-scoring.md`). Kết quả nằm ở `C:\Users\revit\AppData\Local\Temp\a3068\tests2-out.txt` nếu chạy xong.
- Chạy `pytest` đầy đủ qua `conftest` (cần Postgres: `AGENTOPS_TEST_PG_URL`); không chạy EKS, không chạy 55 test đỏ chung với ci, không tự dựng lại danh sách đỏ của ci.
- Hành vi trên response thật của aegis: ánh xạ loại KM (`ams_boom_promo_outputs`, mọi dòng `verified_against` null), nghĩa của `fromHour` / `toHour`, `promotionExcludeType`, `lastModificationTime` của boom có thật sự là mốc cập nhật dữ liệu boom hay không (luật `boom_data_stale`, OQ-2), `itemInputs` thật theo ngành / thương hiệu (OQ-4). Tất cả thuộc E2E Stage 5.
- Ci có đi tiếp sau `5ba02eb8b` không (không fetch ⇒ không biết có va chạm phiên bản mới; `check_pack_versions` chỉ so với bản `origin/ci` đã có trên máy).
- Quyền Promotion của Monitor test, token thật, đường `item_actor_sso` chạy thật.
- Tác động lên vé thật của INC-21.1 (F-2) vì không có quyền / không được gọi Jira.
- `docs/integrations/mcp-*.html` không sinh lại (theo T-6, owner đồng ý); tôi không kiểm builder.
- Hiển thị thật của ảnh bằng chứng và thẻ kết quả (không dựng ảnh); chỉ rà chữ nguồn.

## Kết quả chạy test cục bộ (tự đo)

- `test_ams_3068_inc212_pack.py`, gọi trực tiếp 27 hàm test không tham số (không cần conftest): 26 xanh, 1 đỏ là `test_the_finished_workflow_is_the_fragment_and_runs_for_fptshop_only` với `FinishError … step 's03r_required_values' is not a step of the draft` (đúng ngoại lệ owner đã nêu). Các test brute force, golden trial-row, golden đỏ-khi-gỡ-luật, `_broken` đều xanh.
- Phép đối chiếu độc lập của tôi (400 dòng `s05e` ngẫu nhiên: `itemInputs` / `itemInputExcludes` / `outputs` / `installmentConditions` / `promotionExcludes` / `hotSalePromotionCode` với chữ hoa-thường lẫn lộn): `sku_scope`, `boom_kind`, `excluded_by_hotsale` khớp 400/400.
- Vé lạ qua `s00c` thật (8 mẫu, mã KM dính liền SKU, xuống dòng, chữ thường, không dấu cách…): mã KM không rò vào danh sách SKU, SKU không lẫn vào mã KM.
- `pack_lint`: W2 16 finding, W1 3 finding, trùng từng dòng với ci. `check_pack_versions --base origin/ci`: rc 0.
