# ams-sr-09-1 — Stage 2 done (exit gate đạt, trừ RAI đỏ sẵn trên base)

> Spec `docs/specs/ams-sr-09-1.html` · issue #2757 · nhánh `feat/2757-ams-sr-09-1` (base `9aeaa03b`). Chưa commit.
> Bộ sinh (scratch, không commit): `tmp/sr091/` — `build_main.py`, `build_remind.py`, `splice.py`, `build_golden.py`, `build_golden_remind.py`, `gold_lib.py`, `dbg.py`.
> Chạy lại: `python tmp/sr091/splice.py` (ghi fragment + pack + overlay) rồi `python tmp/sr091/build_golden.py` và `build_golden_remind.py`.

## Tiến độ
- [x] 1. Monitor notes (`s07_monitor_note` → W1-04, chỉ result + cause, keep_status true; remind lần 4 = ghi chú Monitor).
- [x] 2. has_role = dòng user (employeeCode == mã Inside) trên đúng ứng dụng có ≥ 1 role; roles rỗng ⇒ no_role.
- [x] a. Hand-off với W1-02 thật (kết luận cuối theo QUYẾT ĐỊNH MỚI, mục «Hợp đồng hand-off»).
- [x] b. Golden + runner — xanh cả hai tenant sau lượt gỡ chặn (mục «Gỡ chặn»).
- [x] c. `services/tests/test_ams_2757_sr091_pack.py` (24 test, xanh).
- [x] d. Pin cũ: `test_s1_w6_pack.py`, `test_s3_w6_pack.py` sửa theo sự thật mới.
- [ ] e. pack_goldens / dwf-tool-bindings / RAI — chưa làm (stage 3).
- [x] f. Exit gate: xanh, chỉ còn hai test lint `rai` đỏ sẵn trên `9aeaa03b`.

## Quyết định áp dụng trong lượt này (B, 2026-12-07)
Assignee = Monitor đặt MỘT lần lúc quét bởi W1 (`ams_use_case_fields` monitor_only = true). Bàn giao W1-02 của SR-09.1 (2.4 reply_only, to_project, has_role, granted) KHÔNG truyền `assignee` lẫn `monitor_only`. Đã gỡ derive `assignee`, khoá `assignee` khỏi `handoff_inputs` và `business_keys` của `s06_handoff`, gỡ `assignee=` khỏi kỳ vọng golden. Phát hiện cũ (truyền `monitor_only=true` phá cả bốn đường) vẫn đúng và là lý do không truyền khoá này.

## Files (lượt này)
| File | Đổi |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_09_1.json` | bỏ `assignee`; bỏ input `bot` (`${worker.owner_sub}` không phải ref hợp lệ cho data_flow); `roles_after` dùng `?` thay `|| []`; `inside_pattern` đọc theo khoá (lint user_text); inputs chung lấy từ SR-18.1 ĐÃ SHIP (đủ `channel`, `customer_phone`, `message_content`, `message_date` mà W1-01 `s07c_action` truyền) |
| `.../fragments/wf_ams_sr_09_1_remind.json` | intent 8 ví dụ / 4 phản ví dụ; `mcp_servers` khai `jira` nới `jira_search` (finisher `_merge_servers`) |
| `services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json` | splice lại |
| `.../authoring/ams-w6-access-config-admin.json` | `pack.tenant_params` (remind đọc `${tenant.ams_projects}`); `pack._comment` có dòng SR-09.1 (pack đã finish lấy `_comment` từ đây) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_09_1{,_broken,_remind,_remind_broken}.jsonl` | sinh lại |
| `services/tests/test_ams_2757_sr091_pack.py` | MỚI, 24 test |
| `services/tests/test_s1_w6_pack.py` | pin 1.1.7 → 2.0.0 (xem bước d) |
| `services/tests/test_s3_w6_pack.py` | pin 1.1.7 → 2.0.0, 9 workflow |

## Bước của từng workflow

### wf_ams_sr_09_1 2.0.0
| Bước | Skill@version | Guard |
|---|---|---|
| s00_entry | column_derive@1.0.1 | — |
| s00a_jira_get_issue | mcp_jira_requester_read_jira_get_issue@1.1.0 | — |
| s00v_requester_version | ams_requester_version@1.1.0 | — |
| s00b_ticket_facts | column_derive@1.0.1 | — |
| s01a_apps | mcp_iam_catalog_list_iam_applications@1.0.0 | `s00b_ticket_facts.lookup.0` (đủ Monitor + một mã Inside) |
| s01b_app_pick | column_derive@1.0.1 | như trên |
| s01c_app_card | approval (ams.approver) | `s01b_app_pick.need_pick == 1` |
| s01d_app_final | column_derive@1.0.1 | `s00b_ticket_facts.lookup.0` |
| s01e_user | mcp_iam_user_access_find_iam_user_access@1.0.0 | `s01d_app_final.lookup.0` |
| s01f_iam_state | column_derive@1.0.1 | — |
| s02a_confirm_facts | column_derive@1.0.1 | — |
| s02c_confirm_approval | approval (ams.approver) | `need_card == 1` (no_role, chưa kết luận, PIC chưa đồng ý) |
| s03a_roles | mcp_iam_catalog_list_iam_roles@1.0.0 | `grant_due == 1` (đã to_project + dự án đã comment) |
| s03b_grant_card_facts | column_derive@1.0.1 | `grant_due == 1` |
| s04_grant_approval | approval (ams.approver) | `grant_due == 1` |
| s04b_user_after | mcp_iam_user_access_find_iam_user_access@1.0.0 | `grant_due == 1` |
| s04c_reread_state | column_derive@1.0.1 | `grant_due == 1` |
| s05a_outcome | column_derive@1.0.1 | — |
| s05b_evidence_job | column_derive@1.0.1 | — |
| s05c_evidence | table_evidence_image@1.1.0 | outcome ∈ {has_role, granted} |
| s05d_ticket_text | column_derive@1.0.1 | — |
| s06_handoff | workflow_handoff@1.3.0 → W1-02 | `to_w102 == 1` (has_role, granted, to_project, ask_requester) |
| s07_monitor_note | workflow_handoff@1.3.0 → W1-04 | `monitor_note == 1` (cannot_check trừ ticket_unread/no_monitor; not_granted) |

Trigger: `chat` + `ticket` (jira.jira_search, 180 s, `labels = "ams-sr-09-1-awaiting-project" AND status = "1. Confirm"`).

### wf_ams_sr_09_1_remind 1.0.0
| Bước | Skill@version | Guard |
|---|---|---|
| s01_jira_search | mcp_jira_jira_search@1.0.0 | — (`labels = "ams-sr-09-1-awaiting-confirm" AND status = "0. OPEN"`) |
| s02_get_issue | mcp_jira_jira_get_issue@1.0.3 | `total > 0` |
| s03_stale | comment_staleness@1.5.0 | `total > 0` |
| s04_facts | column_derive@1.0.1 | `total > 0` |
| s05_1…s05_5_remind | workflow_handoff@1.3.0 → W1-04 | `s04_facts.todo.<i>.key` (tối đa 5 ticket/lượt) |

Trigger: `chat` + `schedule` `0 8-17 * * 1-6` (Asia/Ho_Chi_Minh).

## Pha → nhánh
| Pha (suy từ ticket) | outcome | Bàn giao |
|---|---|---|
| IAM: user có ≥ 1 role | has_role | W1-02 reply_only + reply_to_testing, PL/Epic, ảnh |
| no_role, PIC (bảng owner / tên đã nêu ở 2.4) đồng ý | to_project | W1-02 nhãn awaiting-project, PL/Epic, ticket_note, skip_narrative |
| no_role, chưa có đồng ý của PIC | phiếu 2.3 → «Đã có» ⇒ to_project; «Chưa có» ⇒ ask_requester | W1-02 reply_only + pl_classify_only, nhãn awaiting-confirm |
| phiếu 2.3 / thẻ 6.1 bị từ chối | rejected | không bàn giao |
| đã to_project, dự án chưa comment | waiting | không bàn giao |
| đã to_project, dự án đã comment ⇒ thẻ 6.1 ⇒ đọc lại đủ role | granted | W1-02 reply_only + reply_to_testing, ảnh |
| đọc lại thiếu role | not_granted | W1-04 ghi chú Monitor (degraded) |
| không đọc được ticket / IAM / không mã Inside … | cannot_check | W1-04 ghi chú Monitor (trừ ticket_unread, no_monitor: chỉ degrade) |
| 2.4 im lặng 24 h | remind (lần 1–3) / monitor-note (lần 4) | W1-04 keep_status |

## Hợp đồng hand-off
| Bước | Đích | Khoá truyền | Không truyền |
|---|---|---|---|
| s06_handoff | wf_ams_w1_02 | epic, evidence_files, issue_key, issue_type, labels, monitor, pl, pl_classify_only, project_key, reply_action, reply_cause, reply_greeting, reply_only, reply_result, reply_text, reply_to_testing, skip_narrative, ticket_note · item_key `<key>:conclusion` | assignee, monitor_only |
| s07_monitor_note | wf_ams_w1_04 | issue_key, keep_status=true, result, cause · item_key `<key>:monitor-check` / `:monitor-reread` | greeting, reply_body |
| s05_i_remind | wf_ams_w1_04 | issue_key, keep_status=true, reply_body (trống ở lần 4), result, cause · item_key `<key>:remind` / `:monitor-note` | — |

Mọi khoá đều là input khai báo của đích (kiểm trong `test_ams_2757_sr091_pack.py`). W1-01 `s07c_action` → SR-09.1: mọi khoá W1-01 truyền đều là input khai báo (test_s1c_route_handoff, test_s1d_handoff_contract xanh).

## Golden
| File | Số ca | Kết quả (`run_and_score`, fptshop / long_chau) |
|---|---|---|
| wf_ams_sr_09_1.jsonl | 27 | exit 0 / exit 0 (decision_strict 1.0, evidence 1.0) |
| wf_ams_sr_09_1_broken.jsonl | 2 | exit 1 / exit 1 (đúng) |
| wf_ams_sr_09_1_remind.jsonl | 8 | exit 0 / exit 0 (decision_strict 1.0) |
| wf_ams_sr_09_1_remind_broken.jsonl | 2 | exit 1 / exit 1 (đúng) |

## Chặn (lượt trước — ĐÃ GỠ, xem «Gỡ chặn»)
1. **Mock IAM không có user rỗng role.** Với has_role = «≥ 1 role» (mục 2), mọi ca cần no_role (2.3, 2.4, to_project, waiting, 6.1, rejected, not_granted) dùng mã 90002 (có Mock Viewer) nên ra has_role. `tools/mcp_mock/fixtures/iam-user-access.json` (cấm sửa trong lượt này) cần thêm một mã (vd 90006) có `roles: []`.
2. **Ca granted không dựng được bằng mock tĩnh.** Lần đọc đầu phải no_role, lần đọc lại phải có role, mà fixture `fixture_by_argument = searchText` trả cùng một kết quả cho hai lần gọi. Cần một trong hai: fixture có `reflects`/chuỗi theo lần gọi, hoặc chuyển ca granted sang test đơn vị trên `s04c_reread_state` + `s05a_outcome`.
3. **IAM lỗi 500 làm run `failed`, không phải `degraded`.** Nền tảng giữ mọi bàn giao sau một lỗi hệ thống trong run (`services/runtime/run_faults.py`: «handoff held after a system fault»), nên ghi chú Monitor của `iam_failed` không bao giờ đi. Muốn degrade phải khai `on_tool_error: "degrade"` trên định nghĩa thư viện `mcp_iam_user_access_find_iam_user_access` (`library-lc-iam.json`, cấm sửa lượt này). Hiện là fail-loud, không sai âm thầm.

## Gỡ chặn (lượt gỡ, B quyết 2026-12-07)
1. **User không role:** `tools/mcp_mock/fixtures/iam-user-access.json` thêm searchText `90006` = total 1, NV Mau 06, roles / permissions / functions `[]` (`_comment` + bảng ca ở `ams-sr-09-1-stage-1-done-a.md`). Mọi ca «có user, không role» của golden (2.3, 2.4, to_project, waiting, rejected, thẻ dự án) dùng 90006. Ca `two_users_keep_only_the_code_asked` (90004, chỉ giữ dòng đúng mã, role Mock Viewer) giờ kết luận has_role, không thẻ. `test_lc_iam_library_defs.py` assert 90006.
2. **granted — sửa thiết kế:** has_role của 2.2 chỉ xét TRƯỚC 5.1. Khi ticket đã ở pha dự án (`conclusion_exists == 1`, đã to_project) thì `grant_due = iam_state != cannot_check AND conclusion_exists AND project_commented` (không còn đòi no_role), và `s05a_outcome` xét pha dự án trước has_role: dự án chưa comment ⇒ waiting; đã comment ⇒ thẻ 6.1 ⇒ đọc lại ⇒ granted / not_granted theo role khai trên thẻ so với role đọc lại. Golden: granted = 90001 + thẻ khai «Mock Editor»; not_granted = 90002 (chỉ Mock Viewer) + thẻ khai «Mock Editor» ⇒ ghi chú Monitor W1-04 (`s07_monitor_note`, item `:monitor-reread`), run degraded.
3. **IAM 500 ⇒ degraded:** `library-lc-iam.json` thêm `params.on_tool_error = "degrade"` (cùng chỗ với `library-ict-product.json` / `mcp_jira_jira_get_issue@1.1.0`) cho `listIamApplications`, `listIamRoles`, `findIamUserAccess`; `listIamTenants` giữ cứng. `pack_version` giữ 1.0.0 (pack mới, `check_pack_versions` rc 0). Bước đọc mềm trả `items[0] = {tool_error, degraded}` với `status succeeded`, nên `lookup_ok` / `read_ok` (fragment) đọc thêm `items.0.tool_error` của `s01a_apps`, `s01e_user`, `s04b_user_after`. Ca `cannot_check_iam_500`: reason `iam_failed`, ghi chú Monitor W1-04 đi, run degraded. `test_lc_iam_library_defs.py` ghim `on_tool_error` theo tool.
4. **Remind fptshop 0.0:** nguyên nhân = JQL quét `project in (${tenant.ams_projects})` (fptshop `FADS`, long_chau `TADS, VADS, LADS, ADS247`) mà mock lọc bản ghi theo trường `project`; golden chỉ gieo `TADS` ⇒ fptshop thấy 0 ticket. Sửa golden: mỗi ticket gieo dưới project AMS của cả hai tenant (FADS, TADS), cùng key ⇒ một file chạy được ở cả hai tenant. long_chau 0.875 = ca `after_three_reminders_one_note_to_the_monitor` còn kỳ vọng `reply_body` có chữ trong khi AD-4 đã chốt lần 4 `reply_body` trống ⇒ golden kỳ vọng `""` + `result` có mặt.

## Tests (lượt gỡ, `--noconftest`)
- Golden runner (fake engine, `run_golden`): `wf_ams_sr_09_1.jsonl` + `wf_ams_sr_09_1_remind.jsonl` exit 0 ở fptshop và long_chau; hai `_broken` exit 1 ở cả hai tenant.
- `test_lc_iam_library_defs.py` + `test_ams_2757_sr091_pack.py` + `test_mcp_mock_catalog.py`: 442 pass.
- `test_s1_w6_pack.py` + `test_s3_w6_pack.py` + `test_s3_w6_golden.py` + `test_lc_iam_library_defs.py`: 131 pass, 1 skip, 2 fail (hai test lint `rai`, đỏ sẵn trên `9aeaa03b`), 2 error (fixture PG khi `--noconftest`, chạy trên EKS).
- `scripts/pack_lint.py`: W6 1 finding `rai` (như base); `library-lc-iam.json` 0 finding. `scripts/check_pack_versions.py --base 9aeaa03b` (pack W6, overlay, 2 fragment, library-lc-iam): rc 0.

## Files (lượt gỡ)
| File | Đổi |
|---|---|
| `tools/mcp_mock/fixtures/iam-user-access.json` | + searchText 90006 (không role), `_comment` |
| `services/runtime/workforce_seed/packs/library-lc-iam.json` | `on_tool_error: degrade` trên 3 tool đọc, `_comment` |
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_09_1.json` + pack W6 (splice) | `grant_due`, `s05a_outcome` (pha dự án trước has_role), `tool_error` vào `lookup_ok` / `read_ok` |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_09_1{,_broken,_remind}.jsonl` | sinh lại (90006, granted/not_granted thật, ghi chú Monitor, gieo FADS + TADS) |
| `services/tests/test_lc_iam_library_defs.py` | assert 90006 + ghim `on_tool_error` |
| `docs/_handoff/ams-sr-09-1-stage-1-done-a.md` | bảng ca + 90006 |

## Tests (lượt trước, `--noconftest`)
- `test_ams_2757_sr091_pack.py` 24 pass.
- Bộ exit gate + file pin (13 file: test_ams_2757_sr091_pack/_w1, test_lc_iam_library_defs, test_s1_w6_pack, test_s3_w6_pack, test_s3_w6_golden, test_s1c_route_handoff, test_s1d_handoff_contract, test_s1c_golden_levels, test_s1d_gen, test_dwf_s1_library_defs, test_mcp_mock_contract, test_wl_config_library_defs): **611 pass, 3 fail, 11 error, 1 skip**.
  - fail `test_s1_w6_pack::test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci` và `test_s3_w6_pack::test_the_pack_lints_with_zero_findings`: chỉ còn finding `rai` (A chưa ký 1.2.0); **đỏ y hệt trên `9aeaa03b`** (đã chạy trong worktree tạm, đã xoá).
  - fail `test_s1_w6_pack::test_golden_passes_and_the_broken_set_exits_non_zero`: golden (mục «Chặn»).
  - 11 error = fixture PG (`pg_store`) không có khi `--noconftest`; chạy trên EKS (`scripts/test-eks.sh`).
- `scripts/pack_lint.py` W6: 1 finding `rai` (như base). `scripts/check_pack_versions.py --base 9aeaa03b` (pack, overlay, 2 fragment): exit 0.

## Bước d — pin cũ đã sửa
- `test_s3_w6_pack.py::test_sr_09_1_changed_only_with_a_bumped_version`: version `2.0.0`, không input bắt buộc (trigger ticket chỉ giao `ticket`), có issue_key/project_key/issue_type/ticket.
- `test_s3_w6_pack.py::test_all_eight_workflows_ship_in_their_template_tenants`: thêm `wf_ams_sr_09_1_remind`, SR-09.1 + remind ở fptshop + long_chau.
- `test_s1_w6_pack.py`: draft-vs-pack của pilot → «fragment thay draft, draft deploy:false»; 8 → 9 workflow + nhãn remind; «IAM write sau 2 phê duyệt» → «không ghi IAM, chỉ 3 tool đọc iam-*, đọc lại sau thẻ 6.1, role approver có thật»; «trả W1-04» → «kết luận W1-02 kèm evidence_files, ghi chú Monitor W1-04, hai tenant»; finisher giữ option_exclusions ghim trên `wf_ams_sr_10_1` (draft của SR-09.1 đã bị fragment thay).
- Các file khác trong `git grep` (test_dwf_s1_library_defs, test_mcp_mock_contract, test_s1c_*, test_s1d_*, test_wl_config_library_defs, fixtures intent_golden) xanh, không cần sửa.

## Autonomous Decisions
1. has_role theo sheet 2.2: user có ≥ 1 role trên đúng ứng dụng là đủ, không so role cụ thể. Rủi ro: user có role khác role cần vẫn bị báo «đã có quyền»; AMS/requester thấy role trong comment kết quả.
2. Ô «Người confirm» một dòng, điền sẵn PIC theo bảng owner (prefill), AMS sửa.
3. Workflow nhắc xử lý tối đa 5 ticket mỗi lượt (5 bước hand-off cố định).
4. Nhắc 3 lần rồi lần 4 là ghi chú Monitor (reply_body trống), không nhắc tiếp.
5. Comment của AgentOS nhận ra bằng khuôn chữ (comment 2.4, ghi chú to_project, «Em đã hỗ trợ phân quyền», «Đã nhắc 3 lần»), không theo tài khoản bot. Lượt này gỡ luôn so khớp `${worker.owner_sub}` (không phải ref hợp lệ trong input, data_flow chặn). Rủi ro: comment AgentOS không theo khuôn có thể bị tính là comment của dự án ⇒ thẻ 6.1 sớm; AMS vẫn phải duyệt thẻ.
6. So ảnh với thời điểm comment 2.4 bằng chuỗi ISO (cùng định dạng Jira, cùng múi giờ).
7. Bảng owner `ams_system_owners` 1.0.0 nằm trong pack W6 (W1 giữ nguyên).
8. Assignee = Monitor đặt một lần ở bước quét của W1; SR-09.1 không truyền `assignee` / `monitor_only`.
9. Inputs chung của W1-01 sao từ SR-18.1 đã ship trong pack W5 (bản fragment trong nhánh này thiếu 4 khoá W1-01 đang truyền).
10. **has_role chỉ xét trước 5.1** (B 2026-12-07): khi ticket đã to_project, lượt chạy không kết luận has_role từ lần đọc đầu; đi 6.1 (thẻ khi dự án đã comment, không thì waiting) và lần đọc lại sau thẻ quyết định granted / not_granted bằng cách so role khai trên thẻ với role đọc lại. Rủi ro: user đã có role trước khi dự án comment vẫn phải qua thẻ 6.1 (AMS duyệt một lần, không ghi IAM).
11. Golden remind gieo mỗi ticket dưới project AMS của cả hai tenant (FADS, TADS) cùng key, vì mock chỉ lọc theo danh sách project của JQL.

## Chưa kiểm (unverified)
- `pageIndex` của findIamUserAccess bắt đầu 0 hay 1 (chưa gọi thật).
- Hành vi W1-02 với `monitor` + không `assignee` trên luồng thật (chỉ đo bằng `tmp/sr091/w102scen.py` trên định nghĩa W1-02).

## Còn lại cho stage 3
- Mục e: pack_goldens, dwf-tool-bindings, RAI (A ký W6 1.2.0 — đỏ sẵn từ base).
- Test PG trên EKS (`scripts/test-eks.sh`) cho các test install/publish.
- Spec §Tasks / issue #2757 cập nhật trạng thái.

## Lượt quyết định 2026-12-07 (B): has_role theo role nêu, lỗi như SR-18.1, hai phiếu
Các mục này THAY các mục cũ cùng chủ đề ở trên (bảng «Pha → nhánh», «Hợp đồng hand-off», s07_monitor_note, AD-10/13/14/15, «Gỡ chặn» mục 3 và «Autonomous» 1, 4, 10).
**Quyết định**
1. `has_role` (2.2, chỉ trước 5.1) khi ticket nêu role cần xin (tên role của `listIamRoles` của ứng dụng xuất hiện trong chữ requester, không LLM, khớp không phân biệt hoa thường/khoảng trắng) VÀ dòng user (employeeCode == mã Inside) đã giữ role đó. Ngược lại ⇒ `no_role` ⇒ 2.3. Sau 5.1 giữ nguyên. Đọc `listIamRoles` đã đưa lên trước 2.2 (`s03a_roles`, guard bỏ qua khi đang waiting để không đọc thừa); roles lỗi + user đã có role ⇒ `cannot_check` (`roles_failed`).
2. Bỏ `s07_monitor_note` và mọi đích W1-04 trong workflow chính. `cannot_check` / `not_granted` / `unresolved` không bàn giao, run `degraded` kèm lý do qua `degrade_when_skipped.cases` của `s06_handoff` (khuôn SR-18.1 `s02e_handoff`). IAM đọc dùng `for_each.on_item_error: continue` (như `s01a_get_person_by_lcv`); bỏ `on_tool_error: degrade` khỏi `library-lc-iam.json` (về dạng stage 1) và ghim tương ứng trong `test_lc_iam_library_defs.py` (nay assert KHÔNG có `on_tool_error`). Golden: IAM 500 ⇒ run `degraded` (không `failed`), giống SR-18.1. Remind lần 4: dừng nhắc, `s04b_stop_check` (guard `stopped_count == 0`) có `degrade_when_skipped`, lý do «Đã nhắc 3 lần, requester chưa phản hồi (ticket: …)…».
3. Đúng hai phiếu: «Cần confirm của» (`s02c_confirm_approval`, ô `confirmers` điền sẵn PIC, trống khi hệ thống ngoài bảng; duyệt ⇒ comment 2.4 qua W1-02 reply_only; từ chối ⇒ dừng) và «Đã nhận confirm của: <tên>» (`s02b_received_approval`, không ô; tên + trích dẫn hoặc «Đã nhận confirm qua ảnh đính kèm» + tên tệp; duyệt ⇒ to_project; từ chối ⇒ phiếu «Cần confirm của»). PIC (bảng owner hoặc tên trong comment 2.4) đồng ý ⇒ không phiếu. Bỏ `confirm_state`. Phiếu 6.1 giữ nguyên.
**Cách làm từ chối phiếu «Đã nhận»:** `on_reject_steps` của `s02b` = [`s02d_ask_approval_r` (phiếu «Cần confirm của» bản chạy sau từ chối), `s05ar_outcome`, `s05dr_ticket_text`, `s06r_handoff`] — bản sao của chuỗi outcome → chữ → bàn giao (validator `reject_steps` buộc cả chuỗi nằm trong danh sách vì bước chỉ-chạy-khi-từ-chối không được cấp cho bước thường). Hai bước bàn giao W1-02 (`s06_handoff`, `s06r_handoff`) loại trừ nhau.
**Rủi ro cần biết (chưa thể kiểm bằng engine thật):** một `approval` làm bước trong `on_reject_steps` chưa có tiền lệ trong repo; fake engine của golden không chạy được (KeyError 'config'), nên tôi mở rộng harness (dưới). Engine thật (DAGScheduler / Temporal frontier) coi nó là bước thường; cần kiểm trên EKS ở stage 3. Run kết thúc với `outcome = rejected` dù phiếu thứ hai được duyệt và đã bàn giao.
**Files lượt này**
| File | Đổi |
|---|---|
| `tmp/sr091/build_main.py`, `build_remind.py`, `build_golden*.py`, `gold_lib.py` (scratch) | sinh lại theo 3 quyết định; fragment + pack + overlay đã splice lại (`python tmp/sr091/splice.py`) |
| `services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json` + `authoring/fragments/wf_ams_sr_09_1{,_remind}.json` | main: bỏ `s07_monitor_note`, `monitor_note/note_key/note_result`, `confirm_state`; thêm `s02b_received_approval`, `s02d_ask_approval_r`, chuỗi `*_r`; `s03a_roles` lên trước 2.2; `s01f_iam_state` thêm role nêu/đã giữ; remind: bỏ `monitor-note`, thêm `s04b_stop_check`. Bỏ ref `tool_error` của IAM (thư viện không còn khai) |
| `services/runtime/workforce_seed/packs/library-lc-iam.json` | bỏ `on_tool_error` (3 tool), sửa `_comment` |
| `services/tests/_golden_fake_reject.py`, `_golden_fake_engine.py` | harness: bước `approval` trong `on_reject_steps` đỗ run, `_advance` tiếp tục các bước từ chối sau khi duyệt (chỉ kích hoạt khi có bước approval trong danh sách; không ảnh hưởng pack khác) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_09_1{,_broken,_remind}.jsonl` | sinh lại: 31 ca chính (+4: role nêu khác hoa thường, user có role nhưng ticket không nêu, thiếu role đã nêu, phiếu «Đã nhận» bị từ chối), remind 7 ca |
| `services/tests/test_ams_2757_sr091_pack.py` | ghim: không `s07_monitor_note`, không đích W1-04 ở workflow chính, đúng hai phiếu + field, has_role chỉ khi nêu role (5 ca), roles_failed, remind dừng degraded |
| `services/tests/test_lc_iam_library_defs.py`, `test_s1_w6_pack.py` | bỏ ghim `on_tool_error` / `s07_monitor_note` |
| `docs/specs/ams-sr-09-1.html` | R-2, R-3, R-4, R-6, R-7, R-14, AD-10, AD-13, AD-15, bỏ AD-14, changelog 2026-12-07; sửa `</td>` thiếu ở bảng so sánh chuỗi |
**Kết quả (`--noconftest`)**
- Golden runner (`run_golden`, tmp/sr091/runall.py), 4 file × 2 tenant: `wf_ams_sr_09_1` exit 0 / 0 (31 ca), `wf_ams_sr_09_1_remind` exit 0 / 0 (7 ca), hai `_broken` exit 1 / 1.
- `test_ams_2757_sr091_pack.py` + `test_lc_iam_library_defs.py`: 54 pass. `test_s1_w6_pack.py` + `test_s3_w6_pack.py`: chỉ còn 2 test lint `rai` đỏ sẵn trên base (A chưa ký W6 1.2.0) + 2 error fixture PG (như trước).
- `scripts/pack_lint.py`: W6 1 finding `rai` (như base); `library-lc-iam.json` 0 finding. `scripts/check_pack_versions.py --base 9aeaa03b` (pack W6, overlay, library-lc-iam): rc 0.
- Spec HTML: parser html.parser không còn thẻ lệch.
## Lượt 2026-12-07 (B): từ chối phiếu «Đã nhận confirm» không mở phiếu thứ hai
- Bỏ `s02d_ask_approval_r`; `s02b.on_reject_steps` = [`s05ar_outcome`, `s05dr_ticket_text`, `s06r_handoff`] (không bước approval; `s05ar` phụ thuộc `s02b`, ép outcome `ask_requester`, tên = PIC theo bảng owner, hệ thống ngoài bảng ⇒ «trưởng bộ phận» không tên). Nhãn `ams-sr-09-1-awaiting-confirm` + W1-02 `reply_only` như phiếu «Cần confirm của».
- `_golden_fake_reject.py`, `_golden_fake_engine.py` về base `9aeaa03b` (diff rỗng). Golden ca `received_card_rejected_comments_the_pic_names_no_second_card` (1 phiếu); 4 file × 2 tenant: main + remind exit 0, hai `_broken` exit 1.
- `test_ams_2757_sr091_pack.py` ghim lại (không s02d, on_reject_steps không approval). Ba file test W6: 66 pass, chỉ còn 2 lint `rai` + 2 error fixture PG như base. `check_pack_versions --base` rc 0.
- Spec `ams-sr-09-1.html`: R-3, AD-15, bảng phiếu 2.3, dòng changelog 2026-12-07; HTML parse sạch.
- Chưa kiểm: engine thật (EKS) với chuỗi reject-only không approval; generator ở `tmp/sr091/` (patch11–14).
