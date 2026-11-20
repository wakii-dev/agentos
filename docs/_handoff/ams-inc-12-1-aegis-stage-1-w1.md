# ams-inc-12-1-aegis — stage 1 (S1-W1) · T-5 + T-8 · #2302

Chưa commit. Spec `docs/specs/ams-inc-12-1-aegis.html` (AD-17, AD-18, R-10, R-15, R-16). Script tái tạo (chạy lại
được, đọc bản gốc từ git `1317fcef`): `/private/tmp/claude-501/-Users-nguyenduytoai-Workspaces-work-agentos/70c7398e-fad3-4c84-ac93-faa5b4318339/scratchpad/w1_inc12_patch.py`
(`--check` = so với worktree, hiện `same` cả 5 tệp).

## Tệp đổi (phần của S1-W1 trong `git status --short`)

| Tệp | Đổi |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` | W1-04 1.10.1 → **1.11.0** (input + 3 bước + `s04` depends + strategy + mô tả); bảng `ams_use_case_routes` 1.10.0 → **1.11.0**, `ams_use_case_keywords` 1.11.0 → **1.12.0**, `ams_use_case_fields` 1.20.0 → **1.21.0**; W1-01 1.46.1 → **1.46.2**; dòng `_comment` #2302 |
| `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json` | W1-04 `version` 1.11.0 + input `evidence_files`; dòng `pack._comment` #2302 (khuôn #2266) |
| `services/tests/fixtures/workflow_golden/wf_ams_w1_04.jsonl` | dòng 1 (`golden_config`): + mock `jira-files-write`, + câu `_comment`; 10 case cũ giữ nguyên văn; + 5 case |
| `services/tests/fixtures/workflow_golden/wf_ams_w1_04_broken.jsonl` | dòng 1 như trên; 2 case cũ nguyên văn; + 1 case đột biến |
| `services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl` | 37 case cũ nguyên văn; + 3 case |
| `services/tests/test_s1_w1_pack.py` | `MODEL` + FADS-9161/9162/9163; bảng fields mong đợi + 2 dòng INC-12; pin version bảng; test mới `test_inc12_3_routes_by_30298_to_the_inc_12_1_workflow`, `test_w1_04_evidence_files_attach_after_approval_before_comment_as_w1_02`, `test_only_inc_12_hands_evidence_files_to_w1_04` |
| `services/tests/test_ams_sr10_status_flow.py` | pin W1-04 1.11.0; `mcp_server_strategies` + `jira-files-write` |
| `test_2259_w1_pack.py`, `test_ams_2054_inc031_followups.py`, `test_ams_2132_sr221_pack.py`, `test_ams_2190_handoff_version_rsa_403.py`, `test_ams_2158_inc03_unviewable_order_code.py`, `test_approval_parent_approver_offline.py`, `test_ams_2126_sr231_pack.py` | chỉ pin version (W1-01 1.46.2, W1-04 1.11.0, bảng 1.11.0/1.12.0/1.21.0) + chú thích #2302, như #2293 làm |

Không đụng: library, mock, `dwf-tool-bindings.json`, pack W3, spec, handoff orchestrator, `drafts/`.

## G4.1

- Thành phần: Orchestration (handoff/route) + Governance (ghi sau duyệt, đứng tên Monitor). Mẫu: W1-02 1.29.0
  `s02d_evidence_check` / `s04d_evidence_items` / `s06a_jira_add_attachment`; bảng theo #2293 (INC-13.1) / #2055.
- **Đường finish:** `finish_one.py --wf wf_ams_w1_04` KHÔNG dùng được cho W1: finish của draft + overlay lệch xa pack
  đang ship (W1-01 ra 1.31.0, W1-03 1.6.2, `tables`, `mcp_servers`, `_comment` đều khác — kiểm bằng
  `_dwf_finish_support._finished()`), và `finish_one.py` lấy `tables`/`_comment` từ finish ⇒ `--write` sẽ lùi W1.
  Theo tiền lệ W1 (#2158 / #2266 / #2285 / #2293, ghi trong `_comment` của pack): sửa pack thành phẩm bằng script,
  overlay chỉ mirror version + input. (Ngoài ra `finish_one.py` crash `KeyError: 'inputs'` vì W1-03 không có inputs.)

## T-5 — W1-04 1.11.0 (AD-18, R-16)

- Input `evidence_files` (array, advanced, handoff_only, không bắt buộc), sau `greeting`.
- `s01d_evidence_check` (column_derive 1.0.1) sau `s01c_actor`, depends `s01_jira_get_issue`, **guard `evidence_files`**;
  biểu thức chép W1-02 `s02d` (bỏ nhánh `evidence_ref` / `evidence_attached`): `attached_names`, `wanted`,
  `wanted_unique`, `incomplete`, `name_conflicts`, `evidence_problem`, `evidence_due`.
- `s03a_evidence_items` (column_derive 1.0.1) depends `s03_approval, s01c_actor, s01d_evidence_check`, **guard
  `evidence_files`**; params = W1-02 `s04d` nguyên văn (email Monitor từ `s01c_actor`).
- `s03b_jira_add_attachment` (`mcp_jira_files_write_jira_add_attachment` 1.0.0), depends `s03a`, **guard
  `evidence_files and s01b_reply_check.rows_derived.0.ready == 1`** (ngụ ý guard của `s03_approval` ⇒ mcp_gate
  `enforced_approval_upstream` = True), for_each `over ${s03a_evidence_items.rows_derived.0.evidence_items}`,
  `actor_from ${item.monitor_email}`, max_items 20, on_item_error fail; params = W1-02 `s06a` nguyên văn.
- `s04_jira_add_comment.depends_on` = `[s03_approval, s03b_jira_add_attachment]`.
- `mcp_server_strategies` + `"jira-files-write": "item_actor_pat"` (như W1-02) — không thêm server (pack đã có `jira-files-write`).
- Không truyền / `[]`: `s01d`, `s03a` skipped; `s03b` là for_each nên engine đánh giá guard theo từng item ⇒
  "succeeded" 0 item, 0 lời gọi (giống W1-02 `s06a`) ⇒ lời gọi + ghi y như 1.10.1 (10 case cũ xanh nguyên văn).

## T-8 — W1-01 1.46.2 (AD-2, AD-17, R-10)

- `ams_use_case_routes` + `{INC-12.3, wf_ams_inc_12_1, needs_confirmation 0}` (sau INC-12.1).
- `ams_use_case_keywords` + 7 dòng INC-12.3 = mỗi từ khoá INC-12.1 CÙNG `(?<![0-9])30298`, trọng số 2, project `''`
  ⇒ ticket nêu shop/SO 30298 ⇒ INC-12.3 (điểm gấp đôi), không có ⇒ INC-12.1; một SĐT có chứa dãy 30298 không tính. Mô tả bảng thêm 1 câu.
- `ams_use_case_fields` + FADS · INC-12.1 và FADS · INC-12.3: `pl ''`, `epic ''`, `assignee 'monitor'`, **`monitor_only false`**
  (quyết định orchestrator 2026-11-19, khuôn TADS SR-10.1 — xem mục "Cập nhật P1"), `monitor_ams_required false` (sau SR-23.3).
- `s03_evaluator`: không thêm luật "thiếu …" (xem quyết định). `s07c_action`: không đổi — đã có `wf_ams_inc_12_1`
  trong `allowed_targets` và `shop_code`, `order_code`, `monitor` trong `handoff_inputs`.

## Golden mới

W1-04: `evidence_one_file_attached_before_comment` (1 đính kèm, item mang email Monitor, 1 comment, keep_status ⇒ 0 transition) ·
`evidence_file_already_on_ticket_comment_only` (0 đính kèm, 1 comment) · `evidence_missing_filename_fails_no_comment`
(run failed, `s03b` failed, 0 đính kèm, 0 comment) · `evidence_two_files_same_name_fails_no_comment` · `evidence_files_empty_same_as_before`.
W1-04 broken: `broken_evidence_attach_step_dropped` (mong 0 đính kèm khi có tệp ⇒ đỏ).
W1-01: `route_inc12_3_shop_30298_no_monitor_fields_first` (INC-12.3 → `wf_ams_inc_12_1`, s07e → W1-02, `monitor_only false`, `assignee_from_monitor true`, s07c skipped) ·
`route_inc12_3_has_ams_monitor_hands_to_inc_12_1` (Monitor AMS + Assignee ⇒ `assignee 70480`, không assign_pending, s07c → `wf_ams_inc_12_1`) ·
`route_inc12_3_ams_monitor_no_assignee_assigns_monitor` (Monitor AMS, chưa Assignee ⇒ s07e `assign_only` W1-02 với `assignee 70480`, PL/Epic `''`, và s07c → `wf_ams_inc_12_1`) ·
`route_inc12_1_other_shop_stays_inc_12_1`.

Đột biến (pack tạm trong scratchpad): bỏ `s03b` ⇒ golden W1-04 strict 0.667 rc 1; bỏ dòng route INC-12.3 /
bỏ 7 dòng từ khoá / bỏ 2 dòng fields ⇒ golden W1-01 strict 0.95 / 0.95 / 0.925 (< 1.0 ⇒ `test_golden_passes_offline` đỏ;
lưu ý ngưỡng golden_config W1-01 là 0.9 nên scorer vẫn rc 0 — test mới là chốt).

## Gate (output)

- `pack_lint.py` W1: **4 finding, đều có sẵn** (trùng hệt trước khi sửa, worktree HEAD 1317fcef): `s07c_action → wf_ams_inc_07_1 / 14_1 / 19_1`
  truyền `voucher_code` không khai; `→ wf_ams_sr_05_1` thiếu `shop_value`. Không finding mới. Mục tiêu "0 finding" không đạt được nếu không sửa
  input của workflow khác (ngoài phạm vi).
- `check_pack_versions.py --base origin/ci` ⇒ **rc 0**. (Thử âm: để W1-01 1.46.1 với bảng đã đổi vẫn rc 0 — script không bắt
  trường hợp này ở base 9abfb8f; bump W1-01 theo tiền lệ #2066/#2293.)
- Golden (scorer + double LLM/OCR của `test_s1_w1_pack`): W1-04 rc 0 strict 1.0 evidence 1.0 unapproved_writes 0 pii 0 (15 case);
  W1-04_broken rc 1 strict 0.0; W1-01 rc 0 strict 1.0 evidence 1.0 writes 0 pii 0 (41 case); W1-01_broken rc 1 strict 0.0.
- plainrun `test_s1_w1_pack`: 37 pass / 4 fail — 4 đỏ có sẵn trước khi sửa (baseline cùng worktree 34/4):
  `test_golden_passes_offline[wf_ams_w1_03]`, `test_monitor_and_field_tables_are_data_usernames_only` (thiếu INC-13.1 / SR-05.1 từ #2293/#2263),
  `test_the_only_lint_finding_is_the_rai_checklist`, `test_the_pack_keeps_the_generator_structure`.
- compare_tests (đỏ MỚI so với origin/ci): xem mục dưới.

## Hồi quy use case chuyển W1-04

36 workflow có `allowed_targets` chứa `wf_ams_w1_04` (W2: INC-03.1/03.2/14.1/15.1/20.1, SR-02.1/03.1/13.1; W4: INC-02.1/02.2/02.3/04.1/04.2/06.1/18.1;
W5: SR-01.1/01.2/04.1/04.2/11.1/14.1/15.1/16.1/18.1/18.2/19.1; W6: INC-17.1/17.2, SR-05.1/09.1/12.1/17.1, access_grant; W7: SR-06.1/07.1/08.1).
**Không cái nào truyền `evidence_files`** (grep + test `test_only_inc_12_hands_evidence_files_to_w1_04`). Fake engine ghi handoff, không chạy W1-04 ⇒
golden của chúng bất biến theo cấu trúc; chạy qua module test của chúng trong compare_tests (dưới).

## compare_tests (60 module: W1 + mọi module test của use case chuyển W1-04 + routing/finish/golden-score)

`bash ~/.claude/skills/ams-usecase-aegis/scripts/compare_tests.sh <60 module>` (nhánh so origin/ci 9abfb8f) ⇒ đỏ MỚI:
- `test_s3_w6_pack` — cùng 1 finding W6 có sẵn trên ci (chỉ khác đường dẫn tuyệt đối worktree ⇒ tool đếm là "mới" lẫn "đã hết"); không phải đỏ mới.
- `test_s1e_conclusions::test_the_w3_pack_ships_the_generated_table_and_a_lookup_before_each_hand_back` — assert bảng `ams_w3_conclusions` của **pack W3**
  (đang được S1-W3 sửa song song); không đụng tệp nào của S1-W1. Chuyển S1-W3.
- `test_s1c_data_flow::test_the_shipped_pilots_are_bound_so_no_unbound_input_is_left` — đỏ trong lượt compare (lúc W3 đang ghi), chạy lại riêng
  (`pytest --noconftest -k shipped_pilots`) ⇒ **pass**.
⇒ đỏ MỚI do S1-W1 = **0**. Mọi module của use case chuyển W1-04 (test_s3_w2_*, test_s3_w4_*, test_s3_w5_*, test_s3_w6_*, test_s1_w6/w7, test_ams_2054/2065/2158/2171/2212/2218/2266/2275 …) không đỏ mới.

## Quyết định tự chọn (chép vào spec §Autonomous Decisions)

1. **W1 sửa pack thành phẩm, không finish_one** (lý do ở G4.1); overlay mirror version + input như #2266.
2. **`monitor_ams_required: false`** (+ `monitor_only: false` theo quyết định orchestrator) cho 2 dòng INC-12: mọi dòng FADS/ICT (INC-21.1, SR-23.1/2/3) và INC-03.1/14.1/15.2 là false; true chỉ
   cho use case nhận `monitor` (username) bắt buộc và tra aegis bằng phiên của Monitor (INC-15.1/19.1/13.1/07.1, SR-22.2). INC-12 2.0.0 dùng W1-04 đứng tên Monitor của ticket.
3. **Từ khoá INC-12.3 = từ khoá INC-12.1 ∧ `(?<![0-9])30298`, trọng số 2** (không thêm từ mới; cùng workflow nên route sai giữa 12.1/12.3 vô hại — workflow tự rẽ nhánh).
4. **Không thêm luật "thiếu …" ở `s03_evaluator`** cho INC-12.x: spec R-3/R-12 giao cổng của `wf_ams_inc_12_1` (regex bảng + văn, đọc mềm) hỏi lại qua W1-04
   kèm bằng chứng; luật ở W1-01 dựa trích LLM sẽ chặn sớm và bỏ mất bước tra + ảnh. (Test chốt: `s03_evaluator` không nhắc INC-12.)
5. **`mcp_server_strategies.jira-files-write = item_actor_pat`** cho W1-04 (spec không ghi; cần để đính kèm đứng tên Monitor như W1-02).
6. `s03a` guard chỉ `evidence_files` (như W1-02 `s04d`); `s03b` thêm `ready == 1` đúng spec.

## Cập nhật P1 — quyết định orchestrator (a): `monitor_only: false` (2026-11-19)

Đổi trong `w1_inc12_patch.py` (chạy lại, `--check` = same); bảng giữ 1.21.0, W1-01 giữ 1.46.2 (chỉ đổi giá trị); test
`test_s1_w1_pack.py` (bảng fields mong đợi + `test_inc12_3_routes_…`) + MODEL `FADS-9164`; golden W1-01 3 case INC-12 cập nhật + 1 case mới.

**Kiểm W1-01 (golden, `ams_ticket_fields_plan` 1.0.0):** `assignee = monitor` khi `not monitor_only` và dòng có `assignee 'monitor'` ⇒
ticket có Monitor AMS: `s07d.assignee = Monitor`; chưa có Assignee ⇒ `assign_pending` ⇒ `s07e_fields_handoff` (`assign_only true`, `assignee`=Monitor)
và s07c vẫn chuyển `wf_ams_inc_12_1`; đã có Assignee ⇒ không thẻ gắn trường. Ticket chưa Monitor ⇒ s07e (fields_only, `assignee_from_monitor true`,
Monitor AMS chọn trên phiếu W1-02, Assignee = Monitor đó qua `s00_run_inputs.assignee_in`). `s07d.pl` = PL thật đang có trên ticket (không có ⇒ `''`), `epic ''`.

**Kiểm W1-02 lượt quét (probe scratch `w102_inc12_probe.jsonl` + `probe_w102.py`, fake engine, pack nhánh; không đưa vào repo):**
input như W1-01 s07e gửi (`fields_only`, `monitor_only false`, `monitor/assignee 70480`, `assignee_from_monitor`, `pl`, `epic ''`), ticket FADS `0. OPEN`:
- ticket không PL ⇒ `s02e_transform.fields = {assignee: 70480, customfield_11114 (Monitor): 70480, duedate: <SLA>}`; skip_note "chưa có cấu hình PL/Epic cho project FADS — không ghi PL, Epic";
- ticket đã có PL ICT5 ⇒ fields thêm `customfield_10530: [ICT5]` = **ghi lại đúng PL đang có** (không đổi giá trị); Chuỗi không ghi (chưa có ánh xạ FADS/ICT5).
- **Không ghi PL / Epic rỗng** (dict `fields` lọc giá trị rỗng; `epic_ok` false) ⇒ không chạm điều kiện dừng.
- Lời gọi ghi mỗi lượt: `jira_update_issue` 1, `jira_transition` 1 (**Open → «1. Confirm»**, `s07a/b/c` guard `status_open and not monitor_only_run …`), comment 0.
- ⚠ So với `monitor_only true`, lượt quét nay ghi thêm **Due date (theo SLA)** và **chuyển «1. Confirm»** (đúng hành vi đang ship của SR-10.1 / INC-21.1 FADS),
  ngoài Monitor + Assignee. Không phải ghi rỗng; nếu AMS không muốn chuyển trạng thái / ghi hạn lúc quét cho INC-12 thì cần quyết thêm (không sửa thư viện).

**Kiểm W1-02 nhánh PL = ICT5 sau kết luận (đọc code):** `s00_run_inputs.assignee_in` = `assignee` input, hoặc Monitor chỉ khi `assignee_from_monitor` được
truyền; `s02e_transform.assignee_final = assignee or pl_assignee` (khi không monitor_only), `fields.assignee` = người của đội nếu `assignee_team`, không thì
`assignee_final`; lượt kết luận (`s02h_ticket_state.conclusion_lane`) ghi qua `s06kc_jira_update_issue` cùng `s02e_transform.fields`. Thẻ W3 (b) không truyền
`assignee_from_monitor` (kiểm pack W3 hiện tại, `wf_ams_inc_12_1` 2.0.0: `s06g_handoff` → W1-02 chỉ truyền `evidence_files, issue_key, issue_type, labels, pl, project_key, ticket_note`; `assignee_from_monitor` chỉ có ở `ib_fields_handoff` cho lượt tiếp nhận) ⇒ Assignee lúc kết luận = người phụ trách PL ICT5 (`ams_assignee_by_pl`) / đội,
Monitor-assignee lúc quét không chặn chuyển team. (S1-W3 phải giữ: thẻ ICT5 không đặt `assignee_from_monitor`.)

**Gate sau đổi:** golden W1-01 rc 0 strict 1.0 (41 case), W1-01_broken rc 1; W1-04 rc 0 strict 1.0, broken rc 1; plainrun `test_s1_w1_pack` 37/4 (4 đỏ có sẵn);
`compare_tests.sh test_s1_w1_pack test_ams_sr10_status_flow` ⇒ đỏ MỚI: **0**; `check_pack_versions` rc 0; pack_lint W1 cùng 4 finding có sẵn (lúc chạy chưa thấy finding `wf_ams_inc_12_1 … voucher_code` — tuỳ lúc S1-W3 ghi pack W3).

## Phát hiện (lịch sử)

- **[P1 — đã quyết (a), xem trên] AD-17/R-15 mâu thuẫn với code:** `ams_ticket_fields_plan` 1.0.0 tính `assignee = monitor if not monitor_only …` ⇒ với
  `monitor_only: true`, cột `assignee: monitor` bị bỏ qua: lúc quét W1-01 chỉ gắn Monitor, KHÔNG gắn Assignee, và ticket có Monitor mà chưa
  Assignee không sinh `assign_only` (golden `route_inc12_3_shop_30298_no_monitor_fields_first` ghim `assignee ''`). R-15 "W1-01 đã gắn Monitor + Assignee" không
  đạt với dòng như spec. Lựa chọn: (a) `monitor_only: false` (W1-02 khi đó ghi Assignee = Monitor nhưng cũng tra PL/chuyển trạng thái như INC-21.1), (b) giữ và để
  bước `ib_*` / handoff của W3 gắn Assignee cả với lượt từ W1-01, (c) sửa thư viện (version mới). Đã làm đúng chữ spec, chờ quyết.
- W3 2.0.0 phải vẫn khai mọi input `s07c_action` truyền (lint `[handoff]`), kể cả khi bỏ `customer_phone` bắt buộc.
