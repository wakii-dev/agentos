# ams-inc-12-1-aegis — đồng bộ `origin/ci` (#2302)

> 2026-11-20 · Worktree `wt-inc-12-1`, nhánh `feat/2302-ams-inc-12-1-aegis`. Base cũ `1317fcef`, ci mới
> `8df5e280` (đi trước 164 commit). **CHƯA COMMIT**: còn một chặn do luật mới của ci (mục «Chặn»).
> Commit SHA: — (chưa có).

## Cách làm

- Nhánh chưa có commit nào, nên phần đã stage được đưa lên ci thành **một thay đổi** (không merge commit).
- Không dùng stash, vì stack stash dùng chung với các phiên khác. Index được chụp thành commit treo
  `23684065` (`git write-tree` + `commit-tree -p 1317fcef`) và giữ bằng ref `refs/sync2302/wip`.
  Trước khi reset đã kiểm `git apply --cached --check -R backup-2302/staged.patch`: OK.
- `git reset --hard origin/ci`, rồi `git cherry-pick -n refs/sync2302/wip` (merge 3 chiều có stage
  xung đột). Kết quả: 11 file xung đột. Platform, `mcp-mocks`, `dwf_*`, test còn lại tự merge được.
- Backup `backup-2302/staged.patch` và `backup-2302/scripts/` vẫn giữ nguyên.

## Xung đột và cách giải

| File | Cách giải |
|---|---|
| `packs/ams-w1-ticket-coordination.json`, `packs/authoring/ams-w1-ticket-coordination.json`, golden `wf_ams_w1_01.jsonl`, `wf_ams_w1_04{,_broken}.jsonl` | Không sửa tay. `w1_inc12_patch.py` đổi `BASE` sang `8df5e280`, assert theo version ci, nâng version mới và chữ mô tả theo. Chạy lại script để áp lên W1 của ci. Đối chứng trước: script cũ (BASE `1317fcef`) tái tạo đúng từng byte 5 file đã stage trước đó, nên bản stage cũ = đầu ra script, không có sửa tay nào bị mất |
| `docs/integrations/mcp-requirements.{html,xlsx}` | Lấy bản ci rồi sinh lại bằng `build_mcp_requirements.py` (75 hệ thống, 205 tool). Đã kiểm generator tái tạo đúng từng byte file của ci trên cây ci |
| `test_2259_w1_pack.py`, `test_ams_2054_inc031_followups.py`, `test_ams_2126_sr231_pack.py`, `test_ams_2132_sr221_pack.py`, `test_ams_2190_handoff_version_rsa_403.py` | Lấy phía ci, đổi version ghim sang version mới, thêm ghi chú `#2302` vào đầu comment |
| `test_s1_w1_pack.py` | Hợp hai bên: ticket ci `FADS-9142..9149` cộng ticket của ta `FADS-9161..9166`. Bảng fields mong đợi gồm dòng INC-12.1 / INC-12.3 rồi đến SR-24.01 của ci. Version bảng theo version mới |
| Tự merge: `mcp_call.py` (499/500), `mcp_client_hub.py` (500/500), `mcp_file_input.py` (262), `workflow_step_policy.py` (261) | Giữ cả hai bên. Phía ci: `store=store, actor=principal_sub` (#2374), `drop_undeclared` (#2348), `MAX_CHAIN_DEPTH` (#2373), `step_error_text` (#2327). Phía ta: `UPSTREAM_CODE_RE`, `upstream_code`, `_BOUNDED`, `scrub_secrets`, `mask_content_echo`. Nằm trong ngân sách; `lint-guardrails --staged` sạch |
| Pack W3 (ci không đụng) | Chạy lại `rebuild.sh`. Chỉ đổi 1 dòng: khối `ams_ticket_fields` chép từ `ams_ticket_intake` của ci, nên `ams_ticket_fields_plan` 1.0.0 → 1.1.0 (ci #2332 nâng cho intake và W2). Golden W3 và overlay giống hệt trước |

## Version (ci → của ta)

| Mục | ci `8df5e280` | Của ta |
|---|---|---|
| `ams_use_case_routes` | 1.11.0 | **1.12.0** |
| `ams_use_case_fields` | 1.21.0 | **1.22.0** |
| `ams_use_case_keywords` | 1.13.0 | **1.14.0** |
| `wf_ams_w1_01` | 1.55.0 | **1.55.1** (bind bảng mới, #2066) |
| `wf_ams_w1_04` | 1.10.1 | **1.11.0** |
| `wf_ams_w1_02`, `ams_required_fields` 1.0.0, `ams_reopen_statuses` 1.0.0 | — | giữ như ci |
| `wf_ams_inc_12_1` | (chưa có) | 2.0.0 |

## Các workflow khác giống ci (script `sync2302/same_as_ci.py`)

- W1 thành phẩm: chỉ `wf_ams_w1_01` và `wf_ams_w1_04` khác ci. W1-01 chỉ khác `version`.
  Ba bảng routes / fields / keywords: mọi dòng không phải INC-12.x giống hệt ci; cột và meta giống
  hệt; mô tả = mô tả ci + phần đuôi #2302. `_comment` giữ nguyên ci, thêm 1 dòng.
- W1 authoring: chỉ `wf_ams_w1_04` khác ci.
- W3 thành phẩm / authoring / draft: chỉ `wf_ams_inc_12_1` khác ci. Các bảng W3 (`ams_w3_conclusions`
  1.1.0, `ams_w3_order_status`, `ams_w3_pis_status`, `ams_w3_pis_type`) và `mcp_servers` khác ci, đều
  là thay đổi #2302 đã có từ `1317fcef` (ci không đụng W3). Pack W3 so với bản trước khi sync chỉ đổi
  1 dòng `ams_ticket_fields_plan`.

## Gate (đã chạy)

| Gate | Kết quả |
|---|---|
| `pack_lint` W3 | **FAIL 8 finding, đều mới do luật ci** (xem «Chặn»). Trên ci: W3 0 finding, vì ci chưa có `wf_ams_inc_12_1` |
| `pack_lint` W1 | 4 finding, trùng với 4 finding có sẵn trên ci (`voucher_code` ×3, `shop_value`). Không có finding mới |
| `check_pack_versions.py --base origin/ci` | rc 0. Chỉ có cảnh báo không chặn #2068 (`ams_w3_conclusions`), không có lỗi «same version already ships». `--base HEAD` cũng rc 0 |
| `score121.py wf_ams_inc_12_1.jsonl` | rc 0, `passed True`, strict 1.0, lenient 1.0, evidence 1.0, `pii_hits` 0, `unapproved_writes` 0, `case_errors` 0 (63 case). `_broken` ⇒ rc 1 |
| Golden W1-01 (`test_s1_w1_pack::test_golden_passes_offline[wf_ams_w1_01]`, có double model) | Xanh (assert strict 1.0). Chỉ `[wf_ams_w1_03]` đỏ, đỏ có sẵn trên ci. `score_golden.py` trần không dùng được cho W1-01, vì `s02_detect` cần double model |
| Golden W1-04 (`score_golden.py --tenant long_chau`) | rc 0, strict 1.0. `_broken` ⇒ rc 1 |
| plainrun | `test_s1_w3_golden` 24/0 · `test_ams_2302_inc121_monitor` 6/0 · `_pis_403` 22/0 · `_upstream_code_path` 3/0 · `test_s1_w1_inc12` 3/0 · `test_s1_w1_pack` 27/7 (7 đỏ có sẵn trên ci) · `test_2259_w1_pack` 114/0 · `test_ams_2190…` 12/0 · `test_ams_2084…` 21/0 · `test_ams_2158…` 60/0 · `test_mcp_mock_catalog` 346/0 · `test_mcp_wire` 39/0 · `test_mcp_call_activity` 4/0 (+14 cần PG) |
| `compare_tests.sh` (bản không `fetch`, base ghim `8df5e280`), 31 module: mọi test chạm hoặc xung đột + `test_mcp_wire`, `test_mcp_call_activity`, `test_mcp_item_actor_sso`, `test_ams_2082_item_errors` | **Đỏ MỚI: 0.** Trên ci đỏ còn nhánh hết: `test_s1_w3_pack::test_the_pack_only_fills_the_generated_draft` |
| `compare_tests.sh test_pack_lint_user_text test_ams_2335_lean_card_comment` | **Đỏ MỚI: 2** (do 8 finding ở «Chặn»): `test_every_shipped_pack_matches_the_baseline_exactly`, `test_no_ams_pack_adds_a_ticket_note_violation_and_the_baseline_is_current` |
| `uvx ruff@0.8.6 check` (file `.py` đổi so với ci) | `All checks passed!` |
| `lint-guardrails.sh --staged` | `ALL CLEAN` |
| `secret-scan.sh --staged` | `BLOCK=0 WARN=0 INFO=0 CLEAN` |
| Dãy ≥ 9 chữ số / SĐT VN trong dòng thêm | 0 / 0 |
| `check-status-sync.sh` | OK |

## Chặn: luật mới của ci (#2335 ticket_note, #2361 user_text)

Ci ngày 2026-11-20 thêm hai kiểm tra vào `pack_lint` (ratchet `scripts/.ticket-note-baseline.tsv`,
`scripts/.user-text-baseline.tsv`; mọi use case AMS đã ship có tên trong baseline). `wf_ams_inc_12_1`
được viết trước luật này, nên vướng:

- `s06g_handoff` `ticket_note`: «OMS», «RSA», «aegis», «tiêu đề kết quả kiểm tra», «đọc từ ảnh».
- `s06d_evidence` (chữ người dùng thấy): «RSA», «run_id», «tên tool / trường».
- Có thêm `s06e_ticket_text` chứa «Kết quả kiểm tra của nhân viên số AgentOS» (mục bị bỏ ở #2335). Test
  `test_no_ams_pack_text_carries_a_dropped_section_heading` đã đỏ sẵn trên ci, nên không tính là đỏ mới.

Hai cách đã cân nhắc mà **không làm**:

- Thêm 8 dòng vào baseline: lần thử đã bị chặn vì làm yếu một cổng kiểm. Việc này cần B quyết rõ.
- Viết lại chữ ticket_note / ảnh bằng chứng theo R-6 / R-12 của ci: đây là đổi thiết kế (spec, overlay
  `t7_overlay.py`, golden, G8), ngoài phạm vi lượt sync.

Cần B chọn: (a) cho phép ghi 8 dòng baseline làm nợ, kèm issue `kind::tech-debt`; hoặc (b) mở một lượt
sửa chữ theo #2335 / #2361 (overlay → finish → golden → G8) rồi commit.

## Trạng thái để lại

- HEAD = `origin/ci` `8df5e280`. Toàn bộ thay đổi đã stage (không còn file chưa stage). Spec chỉ thêm
  1 dòng T-10 + 1 dòng Changelog, Reviewer Log không đổi.
- Script đã sửa: `~/.cache/ams-usecase-aegis/inc-12-1-scripts/w1_inc12_patch.py` (BASE, version, chữ).
  Bản cũ ở `backup-2302/scripts/`.
- Ref `refs/sync2302/wip` = ảnh chụp trước khi sync (xoá sau khi commit xong: `git update-ref -d refs/sync2302/wip`).

## Viết lại chữ theo #2335 / #2361 (2026-11-20)

B chọn cách (b): viết lại chữ, **không** ghi dòng nào vào `scripts/.ticket-note-baseline.tsv` /
`scripts/.user-text-baseline.tsv`, không nới lint / test. Chỉ sửa qua `t7_overlay.py` + `t9_golden.py`
(bản trước ở scratchpad `lint2302/scripts.before/`), rồi chạy `rebuild.sh`. Không sửa tay pack, authoring
hay golden. Khuôn: `note_lines` của INC-08.1 (dòng ngắn, nối `\n`, không tiêu đề).

| Finding | Trước | Sau |
|---|---|---|
| `s06g_handoff` «tiêu đề kết quả kiểm tra», «RSA», «aegis» | `ticket_note` mở đầu «Kết quả kiểm tra của nhân viên số AgentOS (RSA ICT, PIS, Log Center ICT qua aegis): <lý do luật>.» | «Đã kiểm: trạng thái đơn, giao dịch PIS, log gọi nhà cung cấp và ảnh requester gửi.» Câu kết luận viết riêng: «Kết luận: giao dịch của đơn đang chờ nhà cung cấp trả kết quả, đúng điều kiện cập nhật giao dịch treo; ảnh requester gửi đạt.» (không còn đọc lý do luật, vì câu đó có «chuyển WF-W1-02») |
| `s06g_handoff` «RSA», «OMS», «đọc từ ảnh» (qua `detail`) | Note đọc `s04e.detail`. Cột này nối cả câu hỏi requester («màn chi tiết đơn trên mRSA / RSA Ecom», «trên ảnh»), lỗi tra («tra đơn trên RSA Ecom / OMS lỗi») và ghi chú kênh bán (literal `'RSA'`) | Cột mới `s04e.note_facts` = «Đơn <mã>: <trạng thái đơn / NCC + luật của nhánh>. Log gọi nhà cung cấp: <lỗi log> hoặc «không thấy lỗi».» + ghi chú lệch trạng thái / mã nhập. `detail` giữ nguyên cho W1-04 / lý do degraded |
| `s06g_handoff` «đọc từ ảnh» | «Kết quả đối tác trên ảnh: …» | «Đối tác phản hồi: ….» |
| (chữ có mã lượt) | « Ảnh bằng chứng: pis-check-<run_id>.png.» | «Ảnh bằng chứng đính kèm ticket.» (tên tệp đính kèm giữ `pis-check-${run_id}.png`, như INC-08.1) |
| `s06d_evidence` «RSA», «run_id» | `source_note` «Đọc từ RSA ICT (ict-order-read), PIS (ict-pis-read) và Log Center ICT (log lời gọi NCC) qua aegis lúc chạy lượt ${run_id} — …» | «Nguồn: dữ liệu đơn hàng, giao dịch PIS và log gọi nhà cung cấp, đọc lúc kiểm tra — không phải ảnh chụp màn hình; không có thông tin khách, thẻ cào, SIM, key phần mềm.» |
| `s06d_evidence` «tên tool / trường» | Tiêu đề ảnh dựng từ `s00b.branch`, cột này kéo theo literal `'order_code'` của `shop_source` | `shop_source` ∈ `typed` / `ticket` / `prefix` / `''` (`order_code` → `prefix`; golden 2 case theo) |
| Nhãn bảng ảnh (không thuộc lint, theo brief) | «Nhánh» = «INC-12.1 — mRSA, đơn tại shop» / «INC-12.3 — RSA Ecom, đơn online»; «Kênh bán (PIS)» | «INC-12.1 — đơn tại shop» / «INC-12.3 — đơn online»; «Kênh bán» (giá trị dữ liệu giữ nguyên) |
| `s06e_ticket_text`: tiêu đề bị bỏ ở #2335 | «Kết quả kiểm tra của nhân viên số AgentOS» | Không còn ở đâu trong pack W3 |

Che số không đổi (AD-39 / AD-48 / AD-62): note chỉ ghép các cột đã có. Log NCC chỉ nêu lỗi, như
`detail` trước đây, nên khi log sạch note không mang mã giao dịch PIS (kể cả mã toàn số). Golden ghim
nguyên văn note và dòng «Nhánh» ở `c121_ict5_table_star` và `c123_ict5_status_1_table_no_star`.
Spec: R-3, R-8, AD-44, AD-63 (ghi «đồng bộ ci #2335 / #2361»), Changelog, Reviewer Log Pass 13.

## Đồng bộ #2352 D-2: lỗi tra = lỗi hệ thống (2026-11-20)

Luật mới của ci (`origin/ci` c093297d, spec `approvals-rejected-block-failed-runs` D-2):
sau một lỗi lớp hệ thống trong run cha, `activities/handoff.py::_hold_system_fault` từ chối mọi
chuyển giao (`SpawnRefused`, mã `SystemFaultHeld`) và ghi thẻ bị giữ (`run_held_writes.held_handoff`).
Lượt `failed`, hiện ở tab «Chạy lỗi» để chạy lại. Tiền lệ: ci chỉ đổi golden INC-03.1 (pack giữ nguyên).

**Quyết định:** làm như INC-03.1. Chỉ đổi golden (qua `t9_golden.py`, bản trước ở scratchpad
`hold2302/scripts.before/`, rồi `rebuild.sh`); pack không đổi (rebuild ra đúng pack cũ), không đi vòng
luật giữ; `s06f` vẫn thử chuyển giao để nền tảng ghi lại thẻ W1-04 bị giữ. Spec: AD-64 + ghi chú R-6,
R-12, AD-14, AD-32, AD-58, AD-62, dòng đối chiếu quy chuẩn (lệch do nền tảng, báo người giữ
`docs/ams-e2e-flow-standard.md`), T-11 (d)(e), Changelog, Reviewer Log Pass 14.

| Case | Trước | Sau |
|---|---|---|
| `c121_pis_lookup_error`, `c121_order_lookup_error`, `c123_online_order_lookup_error`, `c121_image_download_error` | `run.status` `degraded`; `s06f_reply_handoff` `succeeded`, đích `wf_ams_w1_04`; `s06g_handoff` `skipped` | `failed`; `s06f` `failed`, đích `{"$present": false}`; `s06g` `{"$present": false}` (lượt dừng ở `s06f`) |
| `c121_pis_lookup_error` `run.error` | lý do degraded «… đã chuyển WF-W1-04 ghi comment cho Monitor …» | nguyên văn lỗi nền tảng `s06f_reply_handoff: SpawnRefused: SystemFaultHeld: … s04a_get_transaction_status_by_order_code … lỗi hệ thống (http).` |
| 59 case còn lại (`no_monitor`, `need_code`, `need_info`, `pis_not_found`, `not_matched`, `ict5`, `c121_log_tool_error_still_ict5`, ticket 404) | — | không đổi |

Không bị giữ (đã kiểm): 403 / `PISCoreAPI:00404` dưới `item_actor_sso` = `reason not_permitted`,
`code upstream_forbidden` ⇒ `run_faults.classify` = `business`; ticket 404 = `not_found`; log NCC là bản
đọc mềm (item `degraded: true`, OQ-3). Test ranh giới 403 ghim thêm `classify(...) == BUSINESS` +
`s06f_reply_handoff.target_workflow == wf_ams_w1_04`; đột biến bỏ `upstream_forbidden` / `not_permitted`
khỏi lớp nghiệp vụ ⇒ test ranh giới đỏ (`c121_pis_not_found_403` mất chuyển giao), khôi phục ⇒ xanh.

Test đổi (chỉ chỗ ghim `degraded` + W1-04 cho lỗi hệ thống):
`test_s1_w3_golden::test_inc121_every_looked_up_run_hands_off_exactly_once` (nhánh `lookup_error`:
`failed`, 0 chuyển giao đi ra, `s06f` `failed`, lỗi có `SystemFaultHeld`); docstring
`test_ams_2302_inc121_monitor`; `test_ams_2302_inc121_pis_403` thêm 2 assert (không nới gì).

Gate: `pack_lint` W3 0 finding, W1 4 finding như ci; `check_pack_versions --base origin/ci` rc 0 (4 cảnh
báo #2068 như trước); `score121` 63 case strict 1.0, `pii_hits` 0, `_broken` rc 1; plainrun và
`compare_tests` ở báo cáo của lượt này (đỏ mới 0).
