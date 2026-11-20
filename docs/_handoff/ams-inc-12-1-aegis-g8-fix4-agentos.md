# ams-inc-12-1-aegis — G8 fix 4, phía AgentOS (#2302)

> 2026-11-20 · Sửa 3 chỗ `wf_ams_inc_12_1` lệch quy chuẩn `docs/ams-e2e-flow-standard.md` (user duyệt
> 2026-11-20): §3 quy ước 1 (đọc bằng danh tính Monitor), §3.1 (lượt chỉ ghi chú Monitor ⇒ `degraded`),
> §4.2 (đầu vào `s06g_handoff`). Không commit / push, không sửa spec HTML, không đụng agentos-mcps / aegis.
> Pack W3 chỉ sinh qua script ngoài repo `~/.cache/ams-usecase-aegis/inc-12-1-scripts/` (`rebuild.sh`:
> `t7_block` → `t7_overlay` → `finish_one` → **`t8_strategies` (mới)** → lint → `t9_golden` → `score121`).
> Không có dãy ≥ 9 chữ số, SĐT, IP / host thật hay tên / email người thật trong dòng thêm (Monitor mẫu
> `monitor.mau01`, email `…@mock.example`, như các golden khác).

## Bảng mục → cách sửa → bằng chứng

INC-03.1 làm thế nào (đọc trên pack W2, bản `2.5.0` của nhánh và `2.7.1` của `origin/ci`, giống nhau ở
phần này): `s00b_ticket_facts` nhận `monitor_email = ${s00a_jira_get_issue.monitor_email?}` (Monitor của
**ticket**, không phải input `monitor` — input đó là cách của INC-15.1 #2218), dựng `monitor`, `has_monitor`,
mỗi mục tra là `{code, monitor_email}`; bước tra là `for_each` với `actor_from: ${<as>.monitor_email}`;
`definition.mcp_server_strategies` = `item_actor_sso` cho server tra, `skill_owner_secret` cho
`jira-requester-read` / `jira-files` (ticket + ảnh đọc bằng kết nối Jira của chủ quy trình, không
`actor_from`). Thiếu Monitor ⇒ luật `no_monitor` (sau luật thiếu mã), 0 lời gọi tra, lượt `degraded` có lý
do, không handoff. `stop_to_monitor` ⇒ W1-04 không greeting + `degrade_when_skipped.cases` trên bước W1-02
(`s06i`) bị bỏ qua ⇒ lượt `degraded`. Nền tảng: `item_actor_sso` gửi lời gọi tới gateway (#2244, kể cả không
có bearer); gateway 401 ⇒ `PersonSessionExpired` ⇒ activity park `AwaitingLoginError` ⇒ `step_for_each.run_items`
**propagate** (không thành lỗi mục dù `on_item_error: continue`) ⇒ lượt `awaiting_login` cho đúng Monitor đó.
Hệ thống phía sau không bị gọi; lời gọi tới gateway vẫn có (bị từ chối).

| # | Cách sửa | Bằng chứng |
|---|---|---|
| 1. §3 quy ước 1 | `s00b`: input `monitor_email` (`${s00a_jira_get_issue.monitor_email?}`, cột input đặt `None` cuối bước), cột `monitor` (rỗng khi ticket không đọc được), `has_monitor`; tách `ready` (đủ mã shop / mã đơn) khỏi `lookup` = `ready` **và** `has_monitor`; `lookup_items` = `[{code, monitor_email}]`. `go_images` theo `lookup` ⇒ không Monitor thì không tải ảnh (như `go` của INC-03.1). `s03a` (snapshot) đổi từ gọi đơn sang `for_each` 1 mục, `s03a` / `s03b` / `s04a` thêm `actor_from: ${order.monitor_email}`, giữ `on_item_error: continue` (AD-34). `s03a` dùng skill **1.0.0 (đọc cứng)** thay 1.1.0 (đọc mềm): đọc mềm biến 401 của gateway thành `{tool_error: auth}` (`mcp_call`: `degrade_now` chạy trước `park_if_person_wait`) ⇒ sẽ không có `awaiting_login`. `s03c` đọc `items[0]` / `report[0]` của `s03a` inline (không thành cột, F-4). `s04e`: `state` thêm `no_monitor` (sau `no_ticket_no_code` / `need_code`, trước `lookup_error` — thứ tự INC-03.1), `detail` riêng. Luật `no_monitor` thêm vào `s06a`; nhãn «Chưa có Monitor». `s06f.degrade_when_skipped.cases` thêm `no_monitor` (lý do + detail). `t8_strategies.py` (mới) ghi `definition.mcp_server_strategies` = `{ict-order-read, ict-pis-read: item_actor_sso; jira-files, jira-requester-read: skill_owner_secret}` vào pack thành phẩm sau `finish_one` (overlay không có khoá này — INC-03.1 / INC-15.1 cũng chỉ có ở pack thành phẩm). Mặc định cấp pack không đổi (`user` / `runner_pat`). | Golden: mọi lượt có tra ghim `has_monitor` 1 + `lookup_items.0.monitor_email` = email Monitor ticket; case thiếu Monitor ghim 0 lời gọi (`NO_READ`), `lookup_items` [], `count` 0 của `s03a` / `s04a`, `run.error` nguyên văn. Test mới `services/tests/test_ams_2302_inc121_monitor.py` (6 test): cấu hình (strategies, `actor_from`, `over`, `continue`, skill 1.0.0, `s04c` không `actor_from`); trên lượt golden thật `child_step(step, i, item)` đóng dấu `_item_actor_sub` = email Monitor của ticket ở mọi bước tra (> 40 mục); `awaiting_login` ×3 bước (`run_items` thật, `propagate=is_awaiting_login_failure`: `AwaitingLoginError` đi qua, bước không có output, 1 lần quay số mang đúng Monitor; lỗi thường vẫn là lỗi mục). Đột biến: M1 bỏ cổng `has_monitor` ⇒ golden **đỏ 6**; M2 mục không mang `monitor_email` ⇒ **đỏ 47**; M4 đọc `monitor` thay `monitor_email` ⇒ **đỏ 47**; T1 bỏ `actor_from` ⇒ test **đỏ 5**; T2 strategies về `user` ⇒ **đỏ 1**; T3 `s03a` về 1.1.0 mềm ⇒ **đỏ 3** |
| 2. §3.1 | `s06g_handoff.degrade_when_skipped`: `cases` thêm `lookup_error` («<lý do>. <detail> — đã chuyển WF-W1-04 ghi comment cho Monitor của ticket (đứng tên Monitor, giữ nguyên trạng thái).»), `unless` = `check_id not in ['ict5', 'lookup_error']` (cơ chế `s06i` / `stop_to_monitor` của INC-03.1). Vẫn đúng 1 handoff W1-04 (`s06f`), `greeting` rỗng. Nhánh khác không đổi trạng thái | 4 case `lookup_error` (`c121_pis_lookup_error`, `c121_order_lookup_error`, `c123_online_order_lookup_error`, `c121_image_download_error`): `run.status` `degraded`, `run.error` có, `reply_greeting` "", `s06f` succeeded, `s06g` skipped; `c121_pis_lookup_error` ghim `run.error` nguyên văn. `test_inc121_every_looked_up_run_hands_off_exactly_once` sửa: `lookup_error` ⇒ `degraded` + đúng `[s06f]`. Đột biến M3 (`unless` cũ) ⇒ golden **đỏ 4** |
| 3. §4.2 | `s06g_handoff`: `monitor: ${s00a_jira_get_issue.monitor_name?}` (username Jira — tên field bước đọc ticket trả, kiểm trên `outputs` của `jira_get_issue` và #2067 / INC-03.1), `assignee_team: ${s06b_conclusion.rows_mapped.0.team?}`, `business_keys: ["assignee_team", "pl", "monitor"]`. `ams_w3_conclusions` **chưa có cột `team`** ⇒ giá trị rỗng ⇒ W1-02 gán người theo PL (`ams_assignee_by_pl` FADS · ICT5), đúng hành vi hiện tại; khi bảng có cột `team` thì tự chảy sang (W1-02 `assignee_team` có ⇒ `ams_team_pic`). Không đổi bảng (tránh nâng version bảng dùng chung với 01.1 / 05.1 / 16.x) | Test `test_the_w1_02_card_carries_monitor_team_and_business_keys`: tên input ⊂ input W1-02 1.29.0 (`monitor`, `assignee_team` có thật); trên mọi lượt ICT5 của golden (≥ 20) đầu vào đã resolve: `monitor` = `monitor_name` của ticket, `assignee_team` có mặt và rỗng, `pl` ICT5, `business_keys` đúng 3 khoá. Đột biến T4 bỏ `monitor` ⇒ **đỏ 1**; T5 `business_keys` về `["pl"]` ⇒ **đỏ 1**. Golden không ghim được đầu vào handoff (fake engine chỉ trả `target_workflow`), nên ghim ở test |

Kết quả đột biến (bản sao trong bộ nhớ `fix4/mut4.py`; đột biến test sửa file pack rồi trả lại, md5 trước =
sau `82eb7d96…` — `fix4/mut4_tests.py`):

```
M1_lookup_without_monitor_gate  golden exit 1, đỏ 6   (5 case thiếu Monitor + ticket_unreadable_typed_code_no_shop)
M2_item_without_monitor_email   golden exit 1, đỏ 47  (mọi lượt có tra)
M3_lookup_error_not_degraded    golden exit 1, đỏ 4   (4 case lookup_error)
M4_monitor_from_wrong_field     golden exit 1, đỏ 47
T1_actor_from_dropped           test đỏ 5  (awaiting_login ×3, item_names_monitor, acts_as_monitor)
T2_strategy_back_to_user        test đỏ 1
T3_snapshot_soft_read           test đỏ 3
T4_handoff_without_monitor      test đỏ 1
T5_business_keys_pl_only        test đỏ 1
```

## Case golden đổi / thêm (58 → 61)

Đổi kỳ vọng (9 case), vì sao:

| Case | Cũ | Mới | Vì sao |
|---|---|---|---|
| `c121_pis_lookup_error`, `c121_order_lookup_error`, `c123_online_order_lookup_error`, `c121_image_download_error` | `succeeded` | `degraded` + `run.error`, `reply_greeting` "" | §3.1 |
| `c121_order_lookup_error` (thêm) | cause / dòng ảnh «lỗi HTTP» | «HTTP 504» | `s03a` là đọc cứng trong `for_each`: lỗi mục mang mã HTTP (như OMS), F-45 «lỗi HTTP» chỉ còn cho đọc mềm |
| `c121_ticket_unreadable_typed_code`, `…_no_shop` | `need_info` sau khi tra (R-12 / OQ-6) | `no_monitor`, 0 lời gọi tra, `degraded` | ticket không đọc được ⇒ không biết Monitor ⇒ không đọc bằng ai khác (§3 quy ước 1). **Lệch R-12 — xem «Quyết định cho spec» 1** |
| `c121_manual_open_without_monitor_field_card`, `c121_manual_field_card_without_issue_type` | `ict5` + thẻ gắn trường | `no_monitor`: chỉ thẻ W1-02 `fields_only` (R-15), 0 lời gọi tra, `degraded` | §2.3 A / §3.1 «chưa sẵn sàng» |
| `c121_auto_from_w1_01_no_field_card` | `ict5` | `no_monitor`, không thẻ, 0 lời gọi | như trên (thực tế W1-01 không chuyển ticket chưa có Monitor) |

Thêm 3: `c121_auto_from_w1_01_with_monitor_ict5` (lượt tự động có Monitor ⇒ tra bằng Monitor, ICT5),
`c121_no_monitor_degraded_no_read` (ticket «1. Confirm» chưa có Monitor, chạy tay, không thẻ ⇒ 0 lời gọi,
`degraded` nguyên văn), `c121_no_monitor_missing_code_still_asks` (thiếu mã + thiếu Monitor ⇒ vẫn hỏi
requester qua W1-04, như INC-03.1 xếp `no_order_code` trước `no_monitor`). Case `awaiting_login`: harness
golden không mô hình phiên (fake engine gọi `child_step` không có item, không có gateway), nên ghim bằng test
`test_a_monitor_without_a_session_parks_the_run_not_the_item` (3 bước) trên `run_items` thật. `as_user:
requester` của golden giữ nguyên: đó là người khởi chạy; golden INC-03.1 cũng `as_user: requester`
(32/32 case) — danh tính Monitor đi theo từng mục, không theo người chạy. `_broken` sinh lại từ case đầu
(vẫn exit 1).

## File đổi (so với bản đã stage trước fix này)

- Pack (sinh lại): `services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json`,
  `…/authoring/ams-w3-finance-reconciliation.json`.
- Golden: `services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl` (61 case), `wf_ams_inc_12_1_broken.jsonl`.
- Test mới: `services/tests/test_ams_2302_inc121_monitor.py` (180 dòng, 6 test).
- Test sửa: `services/tests/test_s1_w3_golden.py` — (a) `…_hands_off_exactly_once` theo §3.1; (b)
  `…_the_log_note_on_the_evidence_says_what_was_read` bỏ qua lượt không có `s04b` (lượt không tra). (b) là lỗi
  có sẵn: `IndexError` mà runner thường báo thành «skipped (needs conftest fixture)» — gate fix 3 ghi
  «skipped 1» là test này (suy ra từ số skip, chưa chạy lại trên bản fix 3); pytest thật sẽ đỏ.
- Báo cáo này.
- Script ngoài repo: `t7_overlay.py`, `t9_golden.py`, `rebuild.sh` (+ `t8_strategies.py` mới). Bản trước
  fix lưu ở scratchpad `fix4/scripts.before/`, file repo trước fix ở `fix4/repo.before/`.
- Không đổi: pack W1 / W2, fixture mock, `_w3_inc121_doubles.py`, `cases121.py`, `score121.py`, `t7_block.py`.

## Quyết định cho spec (orchestrator đưa vào AD / R, hỏi user các mục có dấu ❓)

1. ❓ **R-12 / OQ-6 đổi nghĩa**: ticket không đọc được + mã đơn nhập ⇒ trước đây vẫn tra; nay `no_monitor`
   (không biết Monitor ⇒ không tra bằng danh tính nào khác, §3 quy ước 1). Nếu user muốn giữ R-12, cách tương
   thích là khuôn INC-15.1 #2218: input `monitor` (username) + bước đọc email Monitor bằng kết nối chủ quy trình
   (`jira_get_user_access`), cần thêm tool vào pack W3 — chưa làm.
2. **AD mới (§3 quy ước 1)**: `ict-order-read` / `ict-pis-read` = `item_actor_sso` chỉ cho `wf_ams_inc_12_1`
   (`definition.mcp_server_strategies`); `actor_from: ${order.monitor_email}` ở `s03a` / `s03b` / `s04a`;
   Monitor = `monitor_email` của ticket (như INC-03.1). `s03a` thành `for_each` 1 mục, skill
   `getOrderCheckSnapshot` 1.0.0 (đọc cứng) thay 1.1.0, để Monitor chưa có phiên ⇒ `awaiting_login`.
3. **Lệch có chủ ý — Jira**: `s00a` / `ib_get_issue` / `s02a` đọc bằng `skill_owner_secret` (như INC-03.1),
   **không** `actor_from`. Orchestrator liệt kê `s02a` vào nhóm phải `actor_from`; INC-03.1 không làm vậy, và
   `jira-files` dùng PAT (`X-Jira-Token`), `item_actor_sso` sẽ bỏ header này. Trước fix 4 hai server Jira chạy
   `runner_pat` (lượt tự động từ W1-01 không có người chạy — bài học #2057). Điều kiện E2E: chủ quy trình phải
   có kết nối Jira gắn cho các usage của `wf_ams_inc_12_1` (như INC-03.1). ❓ Nếu user muốn ảnh tải bằng PAT
   của Monitor thì là `item_actor_pat` + `actor_from` trên `s02a` (khuôn W1-02 ghi file), chưa làm.
4. **Lệch có chủ ý — Log Center**: `s04c` (`ict-log-read`) giữ API key của chủ quy trình (`skill_owner_secret`,
   `X-Log-Api-Key`, `log-center-ict`), không `actor_from`: Log Center không có danh tính theo người, như
   `ams-log-trace`. Không có Monitor thì `s04c` cũng không chạy (đi sau `lookup`).
5. **AD mới (§3.1)**: `lookup_error` (lỗi RSA ICT / PIS / tải ảnh / OCR) ⇒ W1-04 không greeting + lượt `degraded`
   (cơ chế `s06i` INC-03.1). `no_monitor` ⇒ không handoff (lượt chạy tay ticket Open vẫn có thẻ `fields_only`
   R-15), `degraded` có lý do. Thứ tự: `no_ticket_no_code` → `need_code` → `no_monitor` → `lookup_error` → …
   (thiếu mã vẫn hỏi requester khi chưa có Monitor, như INC-03.1; W1-04 tự cần Monitor để ghi — cùng giới hạn
   của INC-03.1).
6. ❓ **`pis_not_found` / `not_matched`** (không đổi): đi W1-04 `succeeded`, **không greeting**, `requester_action`
   lấy từ bảng là câu nhờ «anh/chị» kiểm tra (gửi người báo). Theo §3.1 đây là «phản hồi kết quả» chứ không
   phải lỗi hệ thống nên không thuộc `stop_to_monitor`; nhưng §5.2 nói «có `greeting` chỉ khi hỏi requester» —
   hai nhánh này nói với requester mà không tag reporter. Hỏi user: thêm greeting, hay coi là ghi chú cho Monitor
   (+ `degraded`)?
7. **AD mới (§4.2)**: thẻ W1-02 mang `monitor` = `monitor_name` của ticket, `assignee_team` = cột `team` của
   `ams_w3_conclusions` (bảng chưa có cột ⇒ rỗng ⇒ W1-02 gán theo PL, như cũ), `business_keys`
   `assignee_team` / `pl` / `monitor`. ❓ Có thêm cột `team` cho dòng INC-12 không (cần dòng `ams_team_pic`
   FADS + đội và nâng version bảng dùng chung).
8. **§Verification**: golden 61 case (đổi 9, thêm 3), test `test_ams_2302_inc121_monitor.py`; `awaiting_login`
   ghim bằng test vì harness golden không mô hình phiên.
9. **Tech-debt (không sửa)**: các workflow W3 khác trên `origin/ci` (`wf_ams_inc_01_1`, `05_1`, `16_1`, `16_2`,
   1.2.6) không có `actor_from` / `mcp_server_strategies` (đọc `bravo` / `fund-report` / `rsa-by-project` bằng
   `skill_owner_secret`, ticket bằng `runner_pat`) — lệch §3 quy ước 1. Cần issue `kind::tech-debt` riêng.

## Checklist §8 quy chuẩn cho INC-12.1

| Mục §8 | Trạng thái | Ghi chú |
|---|---|---|
| Issue GitLab + spec; `claim.sh` | ✅ (một phần chưa kiểm lại) | #2302, `docs/specs/ams-inc-12-1-aegis.html`; trạng thái claim không kiểm lại ở fix 4 |
| Khai 5 chỗ ở W1 (§2.4) | ✅ / lệch có chủ ý | keywords 1.12.0 (14 dòng INC-12.x), routes 1.11.0 (2), fields 1.21.0 (2, `monitor_only: false` AD-17), `s07c_action.allowed_targets` có `wf_ams_inc_12_1`, input khai đúng tên. Trường bắt buộc: pack W1 nhánh này không có bảng `ams_required_fields`; INC-12 cố ý không thêm luật «thiếu …» ở W1 (cổng của workflow hỏi lại, AD-24) |
| Đọc bằng danh tính Monitor, không tự ghi Jira | ✅ (fix 4) / lệch có chủ ý | RSA ICT / PIS: Monitor. Jira + Log Center: lệch có chủ ý (mục 3, 4). `writes` 0 ở mọi case |
| Bảng kết luận là dữ liệu; mỗi kết luận một hướng | ✅ / ❓ | `s06a` rule_table theo `state`; `no_monitor` mới. ❓ greeting của `pis_not_found` / `not_matched` (mục 6) |
| Handoff W1-02 theo 4.2 | ✅ (fix 4) | `item_key …:conclusion`, `single_card`, `business_keys` 3 khoá, `item_version`, `monitor`, `assignee_team` (rỗng, mục 7) |
| Handoff W1-04 theo 5.2 | ✅ | `keep_status: true`; `greeting` chỉ `need_code` / `need_info`; kèm `evidence_files` (R-16) |
| Câu phản hồi; lỗi hệ thống gửi Monitor | ✅ | `lookup_error` câu cho Monitor, không greeting, nay `degraded` |
| Nâng version; test pack + golden + luật + ranh giới | ✅ / lệch có chủ ý | `wf_ams_inc_12_1` vẫn 2.0.0 (chưa ship; ci 1.0.6 — `check_pack_versions` rc 0). Golden + test cấu hình + test ranh giới (`child_step` / `run_items` / handoff resolve) |
| Test EKS so danh sách đỏ với `ci` | ❌ | Chỉ chạy offline (`compare_tests.sh`, runner thường). Test PG / EKS chưa chạy |
| Sau merge: `seeding failed`; bộ ticket E2E | ❌ | Việc sau merge (T-11). Thêm vào bộ E2E: ticket không Monitor (degraded, 0 tra), Monitor chưa đăng nhập (`awaiting_login`), lỗi tra (W1-04 + degraded), chủ quy trình có kết nối Jira |

## Output gate (chạy lại sau sửa cuối)

Worktree `wt-inc-12-1`, `PY=~/.cache/ams-usecase-aegis/venv/bin/python`, sau `rebuild.sh` cuối
(finish_one: «workflow khác lệch finish (có sẵn): []»; `t8_strategies` ghi 4 strategies).

```
$ PY scripts/pack_lint.py …/ams-w3-finance-reconciliation.json
OK   services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json (0 finding(s))
$ PY scripts/pack_lint.py …/ams-w1-ticket-coordination.json      # đúng 4 finding có sẵn trên ci
FAIL … (4 finding(s))  voucher_code → wf_ams_inc_07_1 / 14_1 / 19_1; wf_ams_sr_05_1 thiếu shop_value
$ PY scripts/check_pack_versions.py --base 1317fcef
rc=0   (4 cảnh báo #2068: 01_1 / 05_1 / 16_1 / 16_2 đọc ams_w3_conclusions — như fix 3)
$ PY score121.py wf_ams_inc_12_1.jsonl out          # 61 case
rc=0 · scorer exit 0 | passed True
metrics {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0,
         "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
(không có dòng «PII GROUPED DIGITS»)
$ PY score121.py wf_ams_inc_12_1_broken.jsonl out
rc=1 · scorer exit 1 | passed False (strict 0.0)
$ plainrun services.tests.test_s1_w3_golden
passed 24 failed 0 skipped 0
$ plainrun services.tests.test_ams_2302_inc121_monitor
passed 6 failed 0 skipped 0
$ TMPDIR=<scratchpad> bash compare_tests.sh <21 module của fix 3> test_2259_w1_02_handoff_keys test_ams_2302_inc121_monitor
== đỏ MỚI trên nhánh (không có trên ci):            (trống — 0)
== đỏ có sẵn trên ci, nhánh đã hết:
test_2259_w1_02_handoff_keys: FAIL … test_the_scan_is_not_vacuous
test_s1_w3_pack: FAIL … test_the_pack_only_fills_the_generated_draft
rc=0   (worktree tạm ams-compare-* đã gỡ; trên ci test_ams_2302_inc121_monitor chưa có)
$ git diff --cached --name-only 1317fcef -- '*.py' | xargs uvx ruff@0.8.6 check      # 29 file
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

Ghi chú gate: `git add -A` stage 69 file (67 của fix 3 + test mới + báo cáo này); so với bản trước fix chỉ 5 file repo đổi
nội dung + 2 file mới (test, báo cáo này). Chưa chạy: test PG / EKS, E2E T-11.

## Việc còn lại cho orchestrator

1. Hỏi user các mục ❓ (1, 3, 6, 7) rồi đồng bộ spec theo «Quyết định cho spec».
2. Mở issue tech-debt mục 9 (W3 khác không `actor_from`).
3. Merge `origin/ci` + chạy lại toàn gate; test EKS so danh sách đỏ.
4. E2E T-11: thêm 4 ticket ở bảng §8 (không Monitor, Monitor chưa đăng nhập, lỗi tra, kết nối Jira của chủ quy trình).
