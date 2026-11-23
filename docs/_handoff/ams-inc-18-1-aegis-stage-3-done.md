# ams-inc-18-1-aegis — Stage 3 (pack W4 / W1, golden, test, G8)

> Spec `docs/specs/ams-inc-18-1-aegis.html` (bản nháp 10, AD-29 = lệch khi code) · Issue #2307 · nhánh
> `feat/2307-ams-inc-18-1-aegis` (merge local `origin/ci` 7430cc81, chưa push). Chưa commit phần Stage 3 — chờ owner test.

## Quyết định

- Owner 2026-11-23 chọn (a): kết luận INC-18.1 ở bảng riêng `ams_w4_inc_18_1_conclusions` 1.0.0, không mở rộng
  `ams_w4_conclusions` ⇒ không phụ thuộc code / tool của !571; còn lại chỉ xung đột version pack W4 khi !571 merge sau
  (gỡ bằng merge + `jmerge.py` + finish, nâng patch).
- Lệch khác khi code: spec AD-29.1–.11.

## File đổi (Stage 3)

| File | Việc |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-18.1#0..#3` (TT 0 mới — workbook cần thêm dòng; #1 ict-order-read, #2 ict-pos-order-read + facts, #3 đuôi) |
| `packs/drafts/ams-w4-channel-integration-check.json` | `sim_rows --write`; `mcp_servers`: + `ict-pos-order-read`, − `pos`, `ict-order-read` + `getOrderCheckSnapshot` |
| `packs/authoring/ams-w4-channel-integration-check.json` | overlay `wf_ams_inc_18_1` 1.2.0 + 3 bảng + server wire + `_comment` |
| `packs/ams-w4-channel-integration-check.json` | `finish_one --write` + `definition.mcp_server_strategies` |
| `packs/ams-w1-ticket-coordination.json` | `ams_use_case_fields` 1.26.0 + FADS · INC-18.1; W1-01 1.60.3; `_comment` |
| `tools/mcp_mock/fixtures/ict-order-read.json`, `ict-pos-order-read.json` | ADD-only (đơn INC-18.1, 403, 422, không có đơn) |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_18_1{,_broken}.jsonl` | 27 case / 1 case |
| `services/tests/test_ams_2307_inc181_{pack,rules,boundary}.py` | mới |
| 12 test W1 + `test_ict_pos_order_library_defs.py` | pin version / mã mock mới |
| `test_s3_w4_golden.py`, `test_s3_w4_pack.py`, `test_s1_w1_inc12.py` | test cũ ghim INC-18.1 1.1.x (keyed_reconcile, mock `pos`, 3 case) ⇒ theo thiết kế 1.2.0; overlay được THÊM param (như `test_s1_w3_pack`) |
| spec | Changelog, AD-29, Tasks, Reviewer Log Pass 12 |

Script tái tạo (ngoài repo, chạy từ gốc worktree): `~/Workspaces/work/agentos/tmp-2307-scripts/`
`t4_bindings.py`, `t6_draft.sh`, `t7_overlay.py`, `t8_finish.sh`, `t9_w1.py`, `t10_golden.py`, `t11_order_mock.py`,
`t12_spec.py`, `run_all.sh` (overlay → finish → golden → score).

## wf_ams_inc_18_1 1.2.0

`s00a_jira_get_issue` (1.1.0, skill_owner_secret) → `s00b_ticket_facts` (cổng: mã đơn nhập thắng / regex 20–32 chữ-số,
shop, ảnh / clip, Monitor, `lookup_items`) → `s01_get_order_check_snapshot` (1.0.0 cứng, for_each actor_from Monitor) →
`s02a_get_pos_order_status` (1.0.0, for_each actor_from Monitor, chỉ `orderCode`) → `s02b_facts` (state theo AD-26 / AD-29.2)
→ `s03a_detect` (11 luật) → `s03b_conclusion` (bảng riêng) → `s03c_result` → `s03d_evidence` (`order-pos-check-${run_id}.png`)
→ `s03e_ticket_text` → `s03f_reply_handoff` (W1-04) | `s03g_handoff` (W1-02 §4.2).

## Gate (2026-11-23)

```
pack_lint W4                         OK (0 finding)
check_pack_versions --base origin/ci rc 0 (base 114be6a)
score golden wf_ams_inc_18_1          27/27 strict 1.0, evidence 1.0, writes 0, pii 0, exit 0
score golden _broken                  exit 1
plainrun 7 module (inc181 pack/rules/boundary, library, s3_w4_golden, s3_w4_pack, s1_w1_inc12)   74 passed, 1 failed (cần workbook ngoài repo — đỏ cả trên ci), 1 skip (PG)
plainrun test_s3_w4_golden / test_s3_w4_pack / test_s1_w1_inc12    xanh (trừ test cần workbook, như ci; 1 test cần PG)
ruff (py đổi)                         All checks passed
secret-scan --staged                  BLOCK=0 WARN=0 INFO=0 CLEAN
lint-guardrails --staged              ALL CLEAN
dãy ≥ 9 chữ số trong dòng thêm        0
compare_tests (103 module) vs origin/ci   lần 1: 7 đỏ mới (test cũ của INC-18.1 1.1.x + mã mock) ⇒ sửa;
                                      lần 2 trên 12 module chạm: đỏ MỚI = 0
                                      (test_s3_w4_pack reproducible_from_generator cần workbook ngoài repo — đỏ cả trên ci)
agentos-mcps servers/ict-pos-order    109 passed, ruff sạch, uv lock --check ok
aegis kong-routes                     lint ok; build ci / prod ok; data_class + ict_pos_order_read test ok;
                                      deliver_in_cluster / egress_access / proxy_catalog đỏ — đỏ y hệt trên origin/main sạch
```

## Đột biến (đỏ khi gỡ)

| Đột biến | Đỏ |
|---|---|
| bỏ `actor_from` ở s02a | test pack 3 |
| strategies `ict-pos-order-read` = user | test pack 1 |
| bỏ `monitor` / `item_version` thẻ W1-02 | test pack 1 / 1 |
| greeting cho lượt lỗi hệ thống | test pack 3 |
| bỏ input `voucher_code` | test pack 1 (P0) |
| gỡ dòng POS F của `ams_w4_status_map` | test luật 2 |
| gỡ nhánh `has_sync_4` / `rsa_not_completed` / 422 / luật `matched` | test luật 1 / 9 / 1 / 3 |
| gửi `created_after`, đổi tên tham số `order_code` | test ranh giới 2 / 3 |
| bỏ `evidence_files` (W1-04) | golden strict 0.28 |
| golden `_broken` (02 kết luận matched) | exit 1 |

## G8 pass 1 (reviewer độc lập) → đã sửa

P0 W1-01 gửi `voucher_code` ⇒ khai input + test. P2-1 mRSA không trả đơn ⇒ câu riêng + golden 26 + test luật.
P2-2 không đọc được gì ⇒ không ảnh + golden 27. P2-3 giờ hai múi ⇒ `dt_in_zone(run_zone)` + test luật.
P3-1 / P3-2 ⇒ AD-29.9 / .10. P1 (ngoài phạm vi): `test_s1d_handoff_contract` đỏ sẵn trên ci (`shop_value` của
`wf_ams_sr_05_1`) — cần một issue riêng.

## G8 pass 2 → đã sửa

Pass 1 sửa đủ (reviewer xác nhận). P2 `sync_text` khi thiếu / sai giờ ⇒ «không rõ thời điểm» + test luật (4 giá trị).
P3 giờ không múi / sai định dạng ⇒ AD-29.12. P3 test cũ bị nới ⇒ `test_s3_w4_pack` chỉ cho INC-18.1 thêm param;
`test_s3_w4_golden` ghim đúng 19 case đỏ khi bỏ guard W1-02. Kết quả: 0 P0–P2 còn mở theo đánh giá của tôi (chưa chạy pass 3).

## Chưa làm / chặn

- pytest PG trên EKS (`scripts/test-eks.sh`): chưa chạy (phiên này không kiểm quyền cluster).
- E2E T-10: sau merge + deploy; guide `review/ams-inc-18-1-test-guide.md` (gitignored).
- Route Kong CI `/ict-pos-order-api` (ICT tạo) — chặn aegis deliver CI. OQ-20 login DB POS prod — chặn prod.
- !571 vẫn mở: merge sau sẽ xung đột version / `_comment` pack W4, không xung đột bảng.
- Workbook cần dòng TT 0 INC-18.1 (ngoài MR).
