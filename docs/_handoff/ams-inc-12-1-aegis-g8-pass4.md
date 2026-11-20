# ams-inc-12-1-aegis — G8 senior review, pass 4 (#2302)

> 2026-11-20 · CHỈ BÁO CÁO. Pass này chỉ ghi một file repo là file này. Không commit / push / issue / MR, không gọi
> API ghi, không chạy `rebuild.sh`. Đột biến và probe chạy trên bản pack trong bộ nhớ hoặc trên golden / fixture
> chép vào scratchpad `pass4/`. md5 của pack W3 trước và sau đột biến là một: `f00d7aef…`.
> Phạm vi: diff đã stage của `wt-inc-12-1` so với `1317fcef` (pack W3 sinh từ `~/.cache/ams-usecase-aegis/inc-12-1-scripts/`),
> `agentos-mcps/servers/ict-log-center`, aegis A (`feat/ict-pis-read`), aegis B (phần thêm trên `2123fccf`).
> Coi là đã chấp nhận (không báo lại): các quyết định user và ledger trong đề bài, trong đó có R-12 đổi nghĩa, AD-60
> (`s02a` / `s04c`), không cột `team`, greeting cho `pis_not_found` / `not_matched`, thẻ `fields_only` trong lượt MANUAL
> (R-15) cùng các lệch có chủ ý của spec, F-26 / F-46 / F-63 / `_WORD_DIGIT` / chuỗi con mã PIS ngắn (T-11), tech-debt
> OCR thô, tech-debt W3 khác thiếu `actor_from`, test PG / EKS chưa chạy.
> Số dòng `t7_overlay.py:N` là dòng trong script overlay, tức chỗ cần sửa. Pack thành phẩm sinh lại từ script.

## Tổng số

| Mức | Số | Finding |
|---|---|---|
| P0 | 0 | — |
| P1 | 1 | F-101 |
| P2 | 3 | F-100, F-102, F-103 |
| P3 | 1 | F-104 |

F-80..F-83 cùng 3 mục fix 4 và mục fix 5 đều **đóng**: 11/11 đột biến đỏ. Không thấy hồi quy trên golden và trên
23 module so với ci. Cần lưu ý F-101: đây là hồi quy **ở runtime** do fix 4 gây ra (đổi strategy đọc PIS), và golden
không mô hình được tầng này.

## F-80..F-83, fix 4, fix 5 → trạng thái

| # | Trạng thái | Bằng chứng (pass 4 tự chạy, `pass4/bin/mut_p4.py` = đột biến của mut3 + mut4 + mut5 chạy lại) |
|---|---|---|
| F-80 | **Đóng** | `F80_raw_compare_dropped` ⇒ đỏ 2 (`…pis_digits_23`, `…_32_grouped`); `F80_compare_on_masked_text` ⇒ đỏ 2. OCR thô không ra output: `s04e.ocr` / `imgs` / `read` / `ex` = `None` ở `…pis_digits_23` và `…phone_grouped_masked`. score121 không báo `LONG DIGITS?` ngoài `s02b` / `s02c` / `s02d` (`s02c` / `s02d` chỉ ở case serial dính chữ, đã biết từ pass 3) |
| F-81 | **Đóng** (với dạng đã khai) | `F81_s02c_groups_unmasked` ⇒ đỏ 2; `F81_s02e_runs_only` ⇒ đỏ 1. Còn lỗ với dạng phân cách khác: xem **F-102** |
| F-82 | **Đóng** | `F82_ticket_beats_typed` ⇒ đỏ 1 (`c121_typed_shop_differs_from_ticket_shop`) |
| F-83 | **Đóng** (mục tiêu chẩn đoán) | Probe `mask_segments`: `GetTransactionStatus`, `CreateTransaction`, `VNPAYQR` giữ nguyên; `aBcDeFgHiJ`, `ZXCVBNMQ` ⇒ `{id}`. mcps 336 passed. Chiều che thiếu mới: xem **F-103** |
| fix 4 §3 quy ước 1 | **Đóng** | Pack: `mcp_server_strategies` = `ict-order-read` / `ict-pis-read`: `item_actor_sso`; `jira-files` / `jira-requester-read`: `skill_owner_secret`. `s03a` / `s03b` / `s04a` là `for_each` với `actor_from: ${order.monitor_email}`, `over` = `lookup_items` = `[{code, monitor_email: s00a.monitor_email}]`. `s04c` không có `actor_from`, chạy `skill_owner_secret` cấp pack (AD-60). Đột biến M1 ⇒ đỏ 6, M2 ⇒ đỏ 47, M4 ⇒ đỏ 47. Thiếu Monitor ⇒ 0 lời gọi tra và 0 lần tải ảnh (`go_images` theo `lookup`). `test_ams_2302_inc121_monitor` 6/6 (gồm `awaiting_login` ×3 trên `run_items` thật). `s03a` 1.0.0 = đọc cứng (không `on_tool_error`), `s03b` 1.1.0 và `s04a` 1.0.0 cũng đọc cứng, nên lỗi 401 của gateway thành `awaiting_login` ở cả 3 bước. AUTO (`c121_auto_from_w1_01_with_monitor_ict5`) và MANUAL đều tra bằng email Monitor của ticket. Ngoại lệ: Monitor ngoài đội, xem **F-100** |
| fix 4 §3.1 | **Đóng** | M3 ⇒ đỏ 4. `degraded` chỉ ở `no_ticket_no_code` / `no_monitor` (qua `s06f.degrade_when_skipped`), `lookup_error` (qua `s06g.degrade_when_skipped.cases`) và ICT5 không tra được PL. `need_code` / `need_info` / `pis_not_found` / `not_matched` vẫn `succeeded`. Đã đọc `unless` của cả hai bước trên pack |
| fix 4 §4.2 | **Đóng** | `s06g`: `item_key ${issue_key}:conclusion`, `item_version ${s00a….updated?}`, `single_card`, `business_keys [assignee_team, pl, monitor]`, `monitor ${s00a….monitor_name?}`. Mọi khoá `handoff_inputs` (`issue_key`, `project_key`, `issue_type`, `pl`, `labels`, `monitor`, `assignee_team`, `ticket_note`, `evidence_files`) có trong input của W1-02 1.29.0. Ô bắt buộc `issue_type` được truyền (F-40) |
| fix 5 | **Đóng** | M5 ⇒ đỏ 6, M6 ⇒ đỏ 4. Đã chạy `status_pattern` của W1-04 `s01b_reply_check` trên greeting / result / cause / action của **32** lượt có W1-04 trong golden (mọi nhánh, không chỉ 11 lượt như fix 5) ⇒ 0 khớp. Câu cho requester của `pis_not_found` / `not_matched` không có tên luật PL, «Monitor», «WF-W1», mã `PISCoreAPI`. Riêng `need_code` còn chữ «Bước 2.1», xem **F-104** |

## Checklist §8 quy chuẩn (kiểm trên pack thật)

| Mục §8 | Trạng thái | Kiểm trên pack / golden |
|---|---|---|
| Issue + spec; claim | ✅ (không kiểm lại claim) | #2302, `docs/specs/ams-inc-12-1-aegis.html` |
| Khai 5 chỗ ở W1 (§2.4) | ✅ / lệch có chủ ý | `ams_use_case_keywords` 1.12.0 (14 dòng INC-12), `ams_use_case_routes` 1.11.0 (2 dòng → `wf_ams_inc_12_1`, `needs_confirmation 0`), `ams_use_case_fields` 1.21.0 (2 dòng FADS, `monitor_only false`: AD-17), `s07c_action.allowed_targets` có `wf_ams_inc_12_1` (W1-01 1.46.2), pack_lint W1 không có finding nào cho 12_1. Không có `ams_required_fields` (AD-24) |
| Đọc bằng danh tính Monitor, không tự ghi Jira | ✅ / lệch có chủ ý / ❌ một nhánh | `actor_from` đúng field ở cả 3 bước tra; `writes 0` ở 61 case. Lệch có chủ ý: AD-60. ❌ **F-101**: dưới `item_actor_sso`, lời đáp 403 «không có giao dịch» của PIS bị nền tảng đổi câu, nên kết luận sai. ⚠ **F-100**: Monitor ngoài đội |
| Bảng kết luận là dữ liệu; mỗi kết luận một hướng (§3.1) | ✅ | `s06a` rule_table 8 luật theo `state`. Hướng đi: ICT5 → W1-02; `need_code` / `need_info` / `pis_not_found` / `not_matched` → W1-04 có greeting; `lookup_error` → W1-04 không greeting + `degraded`; `no_monitor` / `no_ticket_no_code` → không handoff + `degraded` |
| Handoff W1-02 §4.2 | ✅ / lệch có chủ ý | Như dòng fix 4 §4.2. `assignee_team` rỗng (AD-59). MANUAL có thêm thẻ `fields_only` (R-15) |
| Handoff W1-04 §5.2 | ✅ / lệch có chủ ý | `keep_status: true`; greeting đúng 4 nhánh hỏi requester; `evidence_files` (W1-04 1.11.0, AD-18) |
| Câu phản hồi; lỗi hệ thống gửi Monitor | ✅ (trên golden) / ❌ runtime | `lookup_error` gửi Monitor. Ở runtime, F-101 đẩy `pis_not_found` (vốn trả lời requester) sang `lookup_error` |
| Nâng version; test pack + golden + luật + ranh giới | ✅ / thiếu ranh giới | `wf_ams_inc_12_1` 2.0.0, `check_pack_versions` rc 0. Thiếu test ranh giới cho lời đáp lỗi của hub dưới `item_actor_sso` (F-101). Bài học #2323 |
| Test EKS so danh sách đỏ với ci | ❌ (ledger) | Chỉ offline |
| Sau merge: `seeding failed`; bộ ticket E2E | ❌ (ledger T-11) | Nên thêm vào T-11 ticket PIS «không có giao dịch» thật, đọc bằng Monitor (F-101) |

## Finding mới

| # | Mức | Repo · file : dòng | Vấn đề | Kịch bản lỗi (đã chạy) | Sửa ở đâu |
|---|---|---|---|---|---|
| F-101 | **P1** | AgentOS · pack W3 `wf_ams_inc_12_1.definition.mcp_server_strategies["ict-pis-read"] = item_actor_sso` (do `t8_strategies.py` ghi, fix 4) × `s04b_pis_facts.not_found` (regex `PISCoreAPI:00404` trên `report[0].error`, `t7_overlay.py` bước `s04b`) × nền tảng `services/runtime/tools/mcp_item_actor_sso.py:137-152` (`refused_for_item_actor`) | Fix 4 chuyển `ict-pis-read` từ `user` sang `item_actor_sso`. Khi đơn không có giao dịch, PIS trả HTTP 403 kèm `PISCoreAPI:00404` (AD-5, aegis A cố ý giữ body). Hook aegis biến lời đáp này thành `McpCallError(reason=not_permitted, code=upstream_forbidden)`. Với `item_actor_sso`, `refused_for_item_actor` thay **toàn bộ message** bằng câu trung tính «… từ chối trả dữ liệu cho yêu cầu này (mã 403 của chính hệ thống) …». Mã `PISCoreAPI:00404` và «status: 403» biến mất khỏi `report[].error`, nên `s04b.not_found` = 0 và `pis_error` = 1. Hệ quả: mọi ticket «PIS không có giao dịch» trên môi trường thật ra `lookup_error`, lượt `degraded`, comment W1-04 cho Monitor «tra giao dịch PIS lỗi», không trả lời requester (R-7 / AD-61). Đây là kết luận sai. Golden xanh vì fake engine không chạy `refused_for_item_actor`. `test_ams_2302_inc121_monitor` chỉ giả lập lỗi bằng `RuntimeError("upstream 403")` | (1) Probe trực tiếp hook thật: `mcp_aegis_result.tool_error_hook` với lời đáp «call failed, status: 403, response: {"code":"PISCoreAPI:00404",…}», rồi `refused_for_item_actor`. Strategy `user` ⇒ message còn `PISCoreAPI:00404`; `item_actor_sso` ⇒ câu trung tính, **mất** `PISCoreAPI:00404`. (2) `pass4/bin/run_neutral403.py` thay `$tool_error` 403 của fixture PIS bằng đúng câu đó, chạy golden 61 case ⇒ **đỏ 2**: `c121_pis_not_found_403` (`check_id` `lookup_error` thay `pis_not_found`, `run.status` `degraded`, `reply_greeting` "", `reply_cause` «tra giao dịch PIS lỗi (lỗi HTTP)») và `c121_order_and_pis_not_found` (`need_info` ⇒ `lookup_error`) | Cần B chọn hướng. (a) **Nền tảng** (khuyến nghị, cần spec / B duyệt vì không thuộc pack): với `upstream_forbidden`, `refused_for_item_actor` giữ phần đầu body upstream đã làm sạch (vd mã lỗi dạng `[A-Za-z]+:[0-9]{5}`) trên một thuộc tính để `describe_item_error` ghi vào `report[].error`; hoặc cho phép contract khai mã 403 nghiệp vụ «không có bản ghi». (b) **Pack / thư viện** (không đụng nền tảng): aegis A map 403 + `PISCoreAPI:00404` thành 404, rồi skill `mcp_ict_pis_read_get_transaction_status_by_order_code` bản mới khai `x-agentos-absent-on: [404]` + `x-agentos-presence`, `s04b` đọc `found`. Cách này cần một mode mới ở aegis (fix2 đã ghi là chưa có). (c) Tạm thời: `s04b` coi `report[0].code == 'upstream_forbidden'` là «PIS từ chối / không có giao dịch» với câu trung tính cho Monitor. Cách này không phân biệt được với lỗi nghiệp vụ 403 khác của pis-core. Dù chọn hướng nào: thêm test ranh giới đi qua `tool_error_hook` → `refused_for_item_actor` → `run_items` → biểu thức `s04b` thật (khuôn #2323), và thêm vào T-11 một ticket PIS không có giao dịch thật, đọc bằng phiên Monitor. Áp tương tự cho `s03a` / `s03b` (403 của RSA ICT mất chữ «HTTP 403» trong câu ghi chú, mức nhẹ hơn) |
| F-100 | **P2** | AgentOS · `t7_overlay.py` bước `s00b_ticket_facts` (`has_monitor` / `lookup`: chỉ xét `monitor_email` khác rỗng) × block `ams_ticket_fields` (`ib_fields_plan.monitor_reassign`); golden `t9_golden.py` (thiếu case) | Lượt MANUAL, ticket Open, Monitor **ngoài đội AMS** (không có trong `ams_monitors`) ⇒ `ib_fields_plan.monitor_reassign` = true và thẻ W1-02 `fields_only` với `monitor` = '' (AMS chọn lại Monitor, §2.3 A'). Cùng lượt đó `s00b.has_monitor` = 1 vì chỉ xét email, nên RSA ICT / PIS được đọc bằng **phiên của Monitor sắp bị thay**. Thẻ kết luận W1-02 cũng mang `monitor` = Monitor ngoài đội (thuộc `business_keys`). Kết quả là hai thẻ W1-02 trong một lượt nói hai điều trái nhau về Monitor. Spec R-15 / AD-58 chỉ xét trường hợp «chưa có Monitor». Quy chuẩn §2.3 A' nói «không vào use case ở lượt này» | `pass4/g_outside.jsonl`: chép `c121_manual_open_without_monitor_field_card`, gắn ticket `monitor` / `monitor_name` / `monitor_email` = `monitor.ngoai01` (mẫu) ⇒ `ib_fields_plan.monitor_reassign` true, `ib_fields_handoff` succeeded, `lookup_items` = `[{…, monitor_email: monitor.ngoai01@mock.example}]`, `getOrderCheckSnapshot` 1 lời gọi, `check_id` `ict5`, `s06g_handoff` succeeded, `run.status` succeeded | `t7_overlay.py` `s00b`: nhận thêm `${ib_fields_plan.rows_derived.0.monitor_reassign?}`, rồi `has_monitor` = 0 khi `monitor_reassign` (⇒ `no_monitor`, `degraded`, chỉ thẻ `fields_only`, như case chưa có Monitor). Lượt AUTO không bị ảnh hưởng vì block bị guard bỏ qua và W1-01 đã xử lý A'. `t9_golden.py`: thêm case Monitor ngoài đội (MANUAL, Open) ghim 0 lời gọi tra. Ghi bổ sung vào R-15 / AD-58 |
| F-102 | **P2** (cùng mức F-81, cần B xác nhận) | AgentOS · `t7_overlay.py` `DSEP` / `ANY_RUN` / `LONE_GROUPS` (`masked()` của `s02e`, `mask_groups` của `s02c`); `score121.py` `GROUPS`; `_w3_inc121_doubles.py` (thiếu dạng) | Luật nhóm số F-81 chỉ nhận dấu phân cách là khoảng trắng, `.` hoặc `-`. SĐT viết `(0xx) xxx-xxxx`, `0xx/xxx/xxxx` hoặc `0xx,xxx,xxxx` (dựng lúc chạy) lọt nguyên văn qua `s02e` tới `s04e.partner_text`, `s06d_evidence` (ảnh bằng chứng) và `s06e_ticket_text` (comment Jira qua W1-02). Ngoài ra `s02c.read_items` (output bước, extractor đọc) giữ nguyên SĐT dạng 4 + 6 (`0xxx xxxxxx`) và 3 + 7 (`0xx xxxxxxx`), vì mỗi nhóm của `LONE_GROUPS` tối đa 4 chữ số; `s02e` che lại được hai dạng này. Gate `PII GROUPED DIGITS` của score121 dùng cùng regex nên không bắt | `pass4/bin/probe_phone.py` (case `c121_partner_phone_grouped_masked`, thay `partner_result`): `paren` / `slash` / `comma` ⇒ chữ số của SĐT có ở `s02b … s02e, s04e, s06a, s06b, s06d_evidence, s06e_ticket_text`, `s06e` = «gọi lại số (0xx) xxx-xxxx (mẫu)». `4_6` / `3_7` ⇒ còn ở `s02c_image_text`, đã che ở `s06e` («***»). `+84 xx xxx xxxx` ⇒ che đúng | `t7_overlay.py`: `DSEP` thêm `/`, `,` và cho phép ngoặc quanh nhóm đầu (`\(?[0-9]{2,4}\)?`). Ở `s02c`, cho phép nhóm cuối dài tới 7 chữ số khi tổng từ 9 đến 11 và nhóm đầu bắt đầu bằng `0` / `84` (dạng SĐT), để không gộp mã SO. Cập nhật `score121.py` `GROUPS` và `_grounded` của double theo cùng luật. `t9_golden.py`: thêm 1 case nhiều dạng SĐT, ghim `partner_text` / `evidence_rows` có `***` |
| F-103 | **P2** (nghi ngờ mức; chưa có path NCC thật) | agentos-mcps · `servers/ict-log-center/src/ict_log_center/pis_partner.py:232-250` (`_is_letter_token`, luật theo từ CamelCase của F-83) | F-83 bỏ luật «≥ 16 chữ liền», nên **họ tên viết liền dạng CamelCase ≥ 16 chữ** nay được giữ nguyên, trong khi trước F-83 bị che. Ví dụ: `/api/customer/NguyenThiMinhKhai` (17 chữ), `HoangThiThuHuong` (16). Fix3-mcps chỉ đo tỉ lệ lọt của token ngẫu nhiên. Phần «tên người ≤ 15 chữ lọt» là giới hạn đã ghi từ fix 2. Phần tên CamelCase ≥ 16 chữ là chiều che thiếu **mới**, trái hướng «chiều an toàn: che thừa» của AD-48. Chưa thấy path NCC thật nào chứa tên, nên chưa xếp P0 | Probe `mask_segments(…, 'TXN-TEST-0001')`: `NguyenThiMinhKhai`, `HoangThiThuHuong`, `TranVanBinh`, `LeThiHongNhung`, `Nguyen_Thi_Minh_Khai` ⇒ giữ nguyên. `nguyenthiminhkhai` ⇒ `{id}` | `pis_partner.py`: với phần ≥ 16 chữ, coi là token khi ≥ 3 từ và mọi từ ≤ 6 chữ (dạng họ tên Việt), hoặc dùng allowlist động từ API (`Get` / `Check` / `Create` / `Update` / `Cancel` / `Query` …) cho từ đầu. Thêm case `NguyenThiMinhKhai` ⇒ `{id}` và `GetTransactionStatus` giữ nguyên vào `test_partner_path_mask_keys_and_codes`. Ghi vào AD-48 và ledger T-11 (mẫu path NCC PROD) |
| F-104 | P3 | AgentOS · `t7_overlay.py:862` (`reply_cause` nhánh `need_code`) | Câu gửi **requester** (W1-04, có greeting) bắt đầu bằng «Bước 2.1 cần mã shop, mã đơn hàng, …». «Bước 2.1» là số bước nội bộ của sheet AMS-Top20, requester không biết. Quy chuẩn §5.3 yêu cầu nêu thẳng nguyên nhân. Fix 5 đã bỏ tên luật nội bộ khỏi `pis_not_found` / `not_matched`, nhưng nhánh này chưa. Đây là chữ có từ trước fix 3, không phải hồi quy | Quét `reply_*` của 32 lượt W1-04 trong golden: 7 lượt `need_code` có «Bước 2.1». Không lượt nào khớp `status_pattern` | Đổi thành «Để kiểm tra giao dịch treo cần mã shop, mã đơn hàng, …». Golden `need_code` ghim câu mới |

### Đã soát, không có finding

- **`s03a` đổi sang 1.0.0 đọc cứng**: chỉ khác 1.1.0 ở `on_tool_error: degrade`. Đơn không có ⇒ `{}`, như cũ. Lỗi công cụ
  nay là lỗi mục trong `for_each` (`on_item_error: continue`), nên `s03c` vẫn ra `lookup_error`, kèm «HTTP 504» thay cho
  «lỗi HTTP» (đã ghi ở fix 4). 401 ⇒ `awaiting_login`. 403 của gateway / R-4 ⇒ lỗi mục cuối. Không thấy nhánh nào đổi
  ngoài dự kiến, trừ lời đáp 403 nghiệp vụ (F-101, phía PIS).
- **Thư viện**: `library-ict-sales` 1.8.0, `library-atlassian-aegis` 1.13.0 và `library-log-center` 1.1.0 chỉ **thêm**
  skill (PIS 1.0.0, `jira_get_issue` 1.1.0, log NCC 1.0.0). Không sửa hay xoá bản cũ nào (so khoá
  `(skill_id, version)` với `1317fcef`). Block `ams_ticket_fields` chỉ `wf_ams_inc_12_1` dùng. 4 workflow W3 khác vẫn
  1.2.6. Strategy mới khai ở cấp workflow nên không ảnh hưởng workflow khác.
- **Che PII thừa**: ngày giờ, số tiền dưới 9 chữ số và mã SO dạng có chữ không bị che trên golden.
- **aegis A**: `auth: lc-sso-user`, tenant `fsh`, không dùng `upstreamErrors: status-only`. Đúng với `item_actor_sso`
  (gateway kiểm phiên SSO của chính Monitor).
- **W1**: `test_ams_w1_monitor_reassign` 44 passed. `test_ams_w1_access_confirmation` đỏ 1, nhưng ci cũng đỏ y hệt (lệnh 12), nên không phải hồi quy.

## Lệnh đã chạy

`PY=~/.cache/ams-usecase-aegis/venv/bin/python`, `D=~/.cache/ams-usecase-aegis/inc-12-1-scripts`, `S` = scratchpad `pass4/`.

1. Trạng thái trước của 4 checkout (`git branch --show-current`, `git rev-parse --short HEAD`, `git status --short`,
   `git diff --cached --stat`, `git diff --stat`) ⇒ `S/before.txt`. wt: 70 file stage, +10957 / −712, **`AM`
   `docs/specs/ams-inc-12-1-aegis.html`** (+3 / −3 chưa stage, có từ trước pass này).
2. `$PY scripts/pack_lint.py …/ams-w3-finance-reconciliation.json` ⇒ `OK (0 finding(s))`.
3. `$PY scripts/pack_lint.py …/ams-w1-ticket-coordination.json` ⇒ `FAIL (4 finding(s))`: `voucher_code` →
   `wf_ams_inc_07_1` / `14_1` / `19_1`, `wf_ams_sr_05_1` thiếu `shop_value`. Đúng 4 finding có sẵn trên ci.
4. `$PY scripts/check_pack_versions.py --base 1317fcef` ⇒ **rc=0** (4 cảnh báo #2066 / #2068 cho `01_1` / `05_1` / `16_1` / `16_2`).
5. `$PY $D/score121.py services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl S/out_main` ⇒ rc 0, 61 case,
   `decision_strict 1.0, decision_lenient 1.0, evidence_rate 1.0, unapproved_writes 0, pii_hits 0, http_5xx 0,
   case_errors 0`. `LONG DIGITS?` chỉ ở `s02b` (4 case), cùng `s02c` / `s02d` của case serial dính chữ.
6. `$PY $D/score121.py …/wf_ams_inc_12_1_broken.jsonl S/out_broken` ⇒ **rc=1**, `passed False`, strict 0.0.
7. `$PY ~/.claude/skills/ams-usecase-aegis/scripts/plainrun.py services.tests.test_s1_w3_golden` ⇒ `passed 24 failed 0 skipped 0`;
   `… services.tests.test_ams_2302_inc121_monitor` ⇒ `passed 6 failed 0 skipped 0`.
8. `TMPDIR=S/tmp bash ~/.claude/skills/ams-usecase-aegis/scripts/compare_tests.sh` với 23 module (21 module của fix 2,
   cộng `test_2259_w1_02_handoff_keys` và `test_ams_2302_inc121_monitor`) ⇒ **rc=0**; «đỏ MỚI trên nhánh (không có trên ci)»: **trống (0)**; «đỏ có sẵn trên ci, nhánh đã hết»: `test_2259_w1_02_handoff_keys test_the_scan_is_not_vacuous`, `test_s1_w3_pack test_the_pack_only_fills_the_generated_draft` (giống fix 5), cộng `test_ams_2132_sr221_pack …covers_every_branch…` và 2 test của `test_ams_log_trace_golden` (đỏ ở phía ci lần chạy này; nhánh xanh). Worktree tạm đã gỡ.
9. `git diff --cached --name-only 1317fcef -- '*.py' | xargs uvx ruff@0.8.6 check` (29 file) ⇒ `All checks passed!`.
   `bash scripts/lint-guardrails.sh --staged` ⇒ `ALL CLEAN`. `bash scripts/secret-scan.sh --staged` ⇒ `BLOCK=0 WARN=0
   INFO=0 CLEAN`. `git diff --cached 1317fcef | grep '^+'` với dãy ≥ 9 chữ số ⇒ 0, với SĐT nhóm ⇒ 0.
10. agentos-mcps: `uv run --frozen ruff check servers/ict-log-center` ⇒ `All checks passed!`;
    `uv run --frozen pytest servers/ict-log-center -q` ⇒ **336 passed**; sinh lại `openapi.json` rồi `diff -q` ⇒ không lệch.
    Probe `mask_segments` (F-83, F-103).
11. aegis A `kong-routes`: `uv run --no-project --with pyyaml python scripts/build.py lint` ⇒ `lint: 32 API(s), 152 tool(s),
    1 existing MCP server(s), ok`; `tests/ict_pis_read_test.py`, `data_class_test.py`, `upstream_errors_test.py` ⇒ OK.
    aegis B: `build.py lint` ⇒ `lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok`; có
    `AGENTOS_MCPS_OPENAPI=…/agentos-mcps/servers/ict-log-center/openapi.json`: `ict_log_pis_partner_calls_test.py`
    (8), `log_center_multi_chain_test.py` (11), `ict_log_errors_test.py` (5) ⇒ OK.
12. W1 ngoài danh sách 23 module: `plainrun services.tests.test_ams_w1_monitor_reassign` ⇒ 44 passed;
    `plainrun services.tests.test_ams_w1_access_confirmation` ⇒ 25 passed, **1 failed**
    (`test_confirmation_feeds_the_existing_ask_back_and_writes_follow_one_approval`, assert thứ tự bước dòng 162).
    So với ci: cùng test này **đỏ y hệt** trên checkout `agentos` ở `ci` `1fb2713d` (có `1317fcef` là tổ tiên; `origin/ci` = `c2fa1f3d`). Không dựng được worktree `origin/ci` mới vì đĩa đầy (`No space left on device`), `git worktree prune` đã dọn bản dở. Kết luận: đỏ có sẵn, không phải hồi quy của nhánh. `git status` của checkout `agentos` trước = sau (0 dòng).
13. Đột biến `S/bin/mut_p4.py` (bản pack trong bộ nhớ, chấm golden chính; md5 pack trước = sau `f00d7aef…`):
    F80_raw_compare_dropped đỏ 2 · F80_compare_on_masked_text đỏ 2 · F81_s02c_groups_unmasked đỏ 2 ·
    F81_s02e_runs_only đỏ 1 · F82_ticket_beats_typed đỏ 1 · M1 đỏ 6 · M2 đỏ 47 · M3 đỏ 4 · M4 đỏ 47 · M5 đỏ 6 · M6 đỏ 4.
14. Probe F-101: hook thật `tool_error_hook` + `refused_for_item_actor` (`user` và `item_actor_sso`); `S/bin/run_neutral403.py`
    ⇒ golden đỏ 2. Probe F-100: `S/g_outside.jsonl`. Probe F-102: `S/bin/probe_phone.py` (6 dạng SĐT, dựng lúc chạy).
    Quét câu requester: `status_pattern` W1-04 trên 32 lượt W1-04.
15. Trạng thái sau: chạy lại lệnh 1 rồi so với `before.txt` ⇒ `diff before.txt after.txt` chỉ khác **1 dòng**: `?? docs/_handoff/ams-inc-12-1-aegis-g8-pass4.md` (báo cáo này). HEAD, nhánh, `git status --short`, `git diff --cached --stat`, `git diff --stat` của cả 4 checkout giống hệt. Dòng `AM docs/specs/ams-inc-12-1-aegis.html` đã có từ trước pass này và không đổi.

Chưa chạy: test PG / EKS, E2E T-11.
