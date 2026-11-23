# ams-approval-card-ticket-info — rebase handoff (lượt 3)

Rebase của #2310 lên `origin/ci` `8df5e280` (#2379). Upstream thắng; chỉ đặt lại các sửa riêng của #2310. Chưa commit, chưa push.

## Per-file resolution

| File | Cách xử lý |
|---|---|
| `packs/ams-w1-ticket-coordination.json` | Git đã gộp sạch phần #2310 (không có marker). Đã kiểm lại: s00 `card_title` / `card_title_run` không còn mã ticket; `s02g_card_title` đã xoá và `depends_on` đổi sang `s00_run_inputs`; `s05`, `s05c`, và `s05h_chat_approval` (mới, #2380) có `payload.title = ${s00_run_inputs.rows_derived.0.card_title_run}`; `s05t`/`s05a` bỏ `${issue_key}`; 5 khối `ticket_view` có `description`; W1-03 `s04` có `ticket_view.issue_keys`. Versions W1-02 1.38.0, W1-03 1.10.5. `_comment`: giữ dòng upstream, 2 dòng #2310 (đã sửa chữ tiêu đề theo #2361 và thêm s05h, 5 khối). |
| `packs/authoring/ams-w1-ticket-coordination.json` | Chỉ version W1-02 1.38.0 + dòng `_comment` #2310 (sửa "5 ticket_view blocks incl. s05h"). |
| `packs/ams-w2-order-payment-investigation.json` (auto-merge) | INC-15.1 1.11.4 (upstream 1.11.3), title bỏ `[${issue_key}]`, `_comment` #2310 đã đổi 1.11.3→1.11.4. |
| `wf_ams_w1_02.jsonl`, `wf_ams_w1_02_broken.jsonl` | `card_title` / `card_title_run` kỳ vọng không còn mã ticket (12 dòng + 1). So với upstream chỉ khác đúng các ô này. |
| `test_ams_2145_card_title_summary.py` | Xoá. Upstream chỉ đổi 1 dòng comment (#2361), không có assertion mới. Thay bằng `test_ams_w1_02_card_title.py` (đã chỉnh: chữ #2361, thêm s05h). |
| `test_2259`, `2054`, `2317`, `sr10_status_flow`, `s1_w1_02_pic_evidence`, `w1_02_conclusion_approval` | Lấy bản upstream, ghim W1-02 1.38.0, thêm "#2310: …". `2317`: overlay == pack == 1.38.0. `conclusion_approval`: `card_title_run == "Gắn PL và chuyển team dự án"`, bỏ assertion vào `s02g_card_title`, thay bằng "không còn s02g" và "không có mã ticket". |
| `test_2275`, `2297`, `2332`, `s3_w2_pack` | Lấy bản upstream, ghim INC-15.1 1.11.4 (2332: W1-01 1.55.0). |
| `test_ams_approval_title_rules.py` | Thêm s05h vào D-7 (title ref) và R-9 (description); `MIN_AMS_APPROVAL_STEPS` giữ 46 `>=` (đo lại = 49); sửa assertion tiêu đề s00 theo #2361; thêm `TITLE_KEY_EXCEPTIONS` (xem dưới). |
| `docs/specs/ams-approval-card-ticket-info.html` | D-7: version cell + chữ tiêu đề + s05h; Changelog thêm dòng "lượt 3". Reviewer Log không đụng. |

## Adaptations (upstream đổi hướng)

1. **#2361 bỏ nhãn chế độ và "(bước 5)" khỏi tiêu đề s00**: tiêu đề giờ là `Gắn Monitor và chuyển team dự án` / `Gắn PL và chuyển team dự án`. Giữ ý upstream, #2310 chỉ bỏ mã ticket. Các test/_comment/spec của #2310 đã sửa theo.
2. **#2335 / #2380**: bước duyệt mới `s05h_chat_approval` dùng `s02g_card_title`; đã nối lại sang `s00_run_inputs.card_title_run` và thêm `description` vào `ticket_view`.
3. **W1-01 `s06_chat_confirm`, `s06m_chat_confirm_monitor`** (#2201/#2380) có title `Chạy tiếp ticket ${ticket.key}?` và vi phạm R-1. KHÔNG sửa (sửa cần tăng W1-01 1.55.0 → 1.56.0 và 6 chỗ ghim ở test không liên quan). Đưa vào `TITLE_KEY_EXCEPTIONS` trong `test_ams_approval_title_rules.py`, có comment. **Câu hỏi cho B**: bỏ `${ticket.key}` khỏi hai tiêu đề này ở MR sau?
4. Pack W6: upstream không bump, giữ 1.26.2 / 1.0.1 của #2310 (test_s3_w6_sr10_pack 50 pass).
5. `_comment` shipped W1/W2 không sinh từ overlay: `test_s3_w6_sr10_pack::...reproduces_shipped_workflow_bytes` (W6) pass; tương đương W1/W2 (`test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay`) đã đỏ sẵn ở upstream (xem dưới).

## Final versions

wf_ams_w1_02 1.38.0 (pack + overlay) · wf_ams_w1_03 1.10.5 · wf_ams_inc_15_1 1.11.4 · wf_ams_sr_10_1 1.26.2 · wf_ams_access_grant 1.0.1 · W1-01 1.55.0 (không đổi).

## Test results (local, `--noconftest`, từng file)

Pass: test_ams_approval_title_rules (22), test_ams_w1_02_card_title (6), test_ams_w1_02_conclusion_approval (44), test_2259_w1_pack (114), test_ams_2317_w1_02_no_team (2), test_ams_2332_monitor_gate_by_route (42), test_s3_w6_sr10_pack (50), test_ams_2297_inc151_multi_order (58, 12 phút, cần `--timeout 400`), test_approval_parent_approver_offline (11), test_approval_ticket (35), test_approval_ticket_engines (6).

Đỏ, một dòng nguyên nhân; không do #2310 (các file/dòng đó không nằm trong diff của #2310 hoặc đúng trên `origin/ci`, suy luận từ đọc mã, chưa chạy lại trên worktree baseline):

- `test_ams_w1_02_ticket_view::test_no_write_step_consumes_ticket_view`: kỳ vọng chỉ `s05_approval` chứa `ticket_view`; upstream (và pack `origin/ci`) đã có ở s05h/s05t/s05a/s05c.
- `test_ams_w1_monitor_reassign` (9 test): `${s07g_chat_decided.rows_derived.0.pl_hand}` không resolve, test không dựng bước `s07g` của #2380 (W1-01, #2310 không đụng).
- `test_ams_2054_inc031_followups::test_a_monitor_only_ticket_hands_w1_02_no_pl_and_no_assignee`: kỳ vọng `pl == ${s07d_fields...pl || ''}`, pack upstream là `${s07g_chat_decided...pl_hand}` (#2380).
- `test_ams_2275_intake_block::test_the_hand_off_passes_only_w1_02_inputs_with_its_own_item_key`: input `chat_decided` (#2380) có thêm ở W1-02 mà handoff INC-15.1 không truyền.
- `test_ams_sr10_status_flow::test_w1_02_transition_only_shows_only_the_confirm_card`: `s05t.ticket_view` không có `monitor` còn `s05.ticket_view` có (upstream đã vậy từ #2144; test so bằng).
- `test_s1_w1_02_pic_evidence::test_w1_02_in_the_finished_pack_is_what_the_finisher_builds`: finisher từ overlay tạo 15 bước / 13 inputs, pack thành phẩm 76; chênh này có sẵn ở `origin/ci` (trước bump version cũng vậy).
- `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay`: `_comment` pack thành phẩm có nhiều dòng (#2213, #2218, #2260, #2287, #2332…) mà overlay không sinh; có sẵn ở upstream. Hai ERROR `fixture 'self_hosted_llm' not found` do chạy `--noconftest`.

Quét marker: `git grep -nE "^(<<<<<<<|>>>>>>>) " -- services docs` không còn kết quả (các dòng `=====` còn lại là bảng reST trong docstring). Không còn đường dẫn unmerged.

## Owner decision b (2026-11-21)
R-1 mới: tiêu đề phiếu AMS được chứa mã ticket (R-12 của `ams-use-case-contract`, #2361: "<KEY> · Gắn PL và chuyển team dự án"), không được chứa tên ticket (`summary`). Giữ sửa bỏ tên, hoàn lại sửa chỉ bỏ mã.
- Giữ: W1-02 xoá `s02g_card_title`; s05/s05c/s05h `payload.title` = `${s00_run_inputs.rows_derived.0.card_title_run}` (trên `origin/ci` `card_title_base` của s02g chính là `card_title_run`, nên chữ như cũ trừ phần " — tên"); `depends_on` nối lại; `ticket_view.description` (5 khối); W1-03 `issue_keys` (1.10.5). Version cuối: W1-02 1.38.0, W1-03 1.10.5.
- Hoàn lại về `origin/ci`: s00 `card_title` / `card_title_run` (có `cell_text(col['issue_key'])`); s05t "Kéo ticket ${issue_key} sang 1. Confirm (…)"; s05a "Gắn Assignee = Monitor cho ticket ${issue_key}"; toàn bộ W2 (`ams-w2-…json`, `blocks/ams_ticket_intake.json`, INC-15.1 1.11.3) và W6 (pack + overlay, SR-10.1 1.26.1, access_grant 1.0.0); golden `wf_ams_w1_02(.jsonl|_broken.jsonl)` (không có tên ticket ở tiêu đề kỳ vọng, đúng bản ci).
- Test: pin INC-15.1 / W6 và `test_approval_parent_approver_offline` về `origin/ci`; `test_ams_approval_title_rules` đổi luật (cấm `summary` của bước `jira_get_issue`, `ticket.summary`, `ticket_summary`, `s02g_card_title`; cho phép issue_key / ticket_key / ticket.key; bỏ `TITLE_KEY_EXCEPTIONS`; D-7 chỉ W1-02); `test_ams_w1_02_card_title` viết lại (có mã, không có tên "Lỗi thanh toán ví"); `test_ams_w1_02_conclusion_approval` kỳ vọng `KEY · Gắn PL…`. Red-when-reverted: gán `${s02a_jira_get_issue.summary}` vào một tiêu đề W1-02 (monkeypatch, không sửa pack) ⇒ test quét đỏ.
- Docs: spec (R-1, D-6, D-7, AD-26/AD-27, Changelog 2026-11-21, T-8/T-9, Pass 6), hai user-guide ("không còn lặp tên ticket" / "no longer repeats the ticket name", bỏ " — tóm tắt").
- Kết quả local (`--noconftest`, từng file): pass — title_rules 20, w1_02_card_title 6, planned_labels 15, conclusion_approval 44, 2259_w1_pack 114, 2317 2, 2360 23, 2373 16, 2380 42, s3_w6_sr10 50, parent_approver_offline 11, approval_ticket 35, 2332 42, 2297 58. Đỏ có sẵn, danh sách giống hệt `origin/ci` (đã chạy trên worktree baseline): 2335 (3), sr10_status_flow (1), 2054 (1), w1_02_ticket_view (1), pic_evidence (1), w1_monitor_reassign (9), s1_w1_pack (7), 2275 (1), s3_w2_pack (1 fail + 2 error `self_hosted_llm`). Ruff sạch.

## Rebase 2 (2026-11-21)
Rebase lên `origin/ci` `49184452` (#2396). Commit spec áp sạch; commit tính năng `df55ccb9` xung đột ở 11 file. Upstream thắng, đặt lại đúng các sửa của #2310 (quyết định owner "b").
- **Upstream mới chạm file này:** #2393 `5ef43309` (W1-02 1.38.0: cột `uc_unassigned` của s00, kết luận UC không giao ai giữ trạng thái), #2394 `03434bcf` / `ab46d517` (W1-01 1.56.0 / 1.56.1, `ams_required_fields` 1.1.x), #2321 `24209991` (W1-01 1.55.2), #2302 `03b998a8` (W1-04 1.11.0). Không có bước duyệt W1-02 mới (đã so danh sách bước 8df5e280 ↔ origin/ci), nên `test_ams_approval_title_rules` và `test_ams_w1_02_card_title` không cần sửa.
- **Pack thành phẩm:** chỉ xung đột ở `_comment[]` — giữ 5 dòng upstream (#2302, #2321, #2393, #2394, #2394 fix) + dòng #2310 với W1-02 1.39.0. Phần còn lại git gộp sạch; đã kiểm: không còn `s02g_card_title`, 5 khối `ticket_view` có `description`, W1-03 `s04` có `issue_keys`.
- **Phiên bản cuối:** wf_ams_w1_02 **1.39.0** (pack + overlay `authoring/`, `test_ams_2317` == nhau), wf_ams_w1_03 **1.10.5** (upstream giữ 1.10.4), W1-01 1.56.1 và W1-04 1.11.0 của upstream không đổi.
- **Pin test W1-02 → 1.39.0** (giữ comment upstream, thêm "#2310: W1-02 1.39.0"): test_2259_w1_pack, test_ams_2054_inc031_followups, test_ams_2335_lean_card_comment, test_ams_2360_w1_02_team_comment, test_ams_2373_w1_02_continue_w1_01, test_ams_2380_one_chat_card, test_ams_w1_02_conclusion_approval, test_s1_w1_02_pic_evidence (xung đột); test_ams_2317_w1_02_no_team, test_ams_sr10_status_flow, test_ams_2393_uc_unassigned (không xung đột, tìm bằng grep "1.38.0").
- **UI:** `ApprovalList.test.tsx` giữ cả hai khối describe (chặn quét lại ticket của upstream + dòng ticket của #2310). `vi.json` lấy bản upstream rồi sinh lại bằng `npm run i18n:extract` (6638 id); `scripts/.fe-i18n-baseline.tsv` lệnh này ghi lại được hoàn về như cũ (không đổi nội dung có nghĩa).
- **Spec:** D-7 version cell 1.38.0 → 1.39.0 (+ "cùng 1.39.0"); Changelog thêm dòng "2026-11-21 (rebase 2)". User guide không xung đột, không đổi.
- **Kết quả local** (`--noconftest`, từng file): pass — title_rules 20, w1_02_card_title 6, planned_labels 15, conclusion_approval 44, 2259_w1_pack 114, 2317 2, 2360 23, 2373 16, 2380 42, approval_ticket 35, 2393 128. Đỏ có sẵn trên `origin/ci` (đã chạy trên bản `git archive origin/ci`): 2335 (3: s06b/s06kb comment + dropped heading), sr10_status_flow (2: transition_only, normal_run — normal_run mới đỏ do #2393 `uc_unassigned`), 2054 (1), s1_w1_02_pic_evidence (1 finisher). Vitest `src/components/approvals` 14 file / 209 test pass; `npm run check:i18n` OK.
