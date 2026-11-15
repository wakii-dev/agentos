# ams-log-trace-sr-23-1 — Stage 1 done (design review, before code)

> Final shipped version: `wf_ams_log_trace` **2.2.2** (MR !509); 2.2.0 / 2.2.1 below were never published.

> Issue #2083 · branch `feat/2083-ams-log-trace-oms-employee` · worktree `agentos/tmp/wt-2083` ·
> spec `docs/specs/ams-log-trace-worker.html` (owner: "approve spec ams-log-trace-worker", 2026-11-14) ·
> pack `services/runtime/workforce_seed/packs/ams-log-trace.json`, workflow `wf_ams_log_trace` 2.1.0 → 2.2.0.

## Design review (ROOT, ≤10 lines)

1. **Gap + evidence (R, real env):** CI run `run_0c7fe464513940ec` (2.1.0, order 312811048811794648221253, TEST-3,
   read 14/11 via `/bff/api/runs/…`): `s07c_main_actions` = 4 rows, every `employee` = «chưa có mã NV»
   (sources rsa_ecom + payment_gateway, `employee_id_type` none). Only «Đặt đơn hàng online» has a catalog
   `process_step` (1). SOP SR-23.1 step 2 needs "user thao tác, giờ tạo / thu tiền / hoàn tất"; step 3 needs an image on
   the ticket — neither exists. OMS keeps employees per step (`StepEmployeeInfor`, OSRAPIUtilities.cs:263@51c777b9;
   used by OMS ElasticSearchService.cs:231 and rsa-v2 printers.service.ts:818) and `ict-order-read.getOrderCheckSnapshot`
   already returns `employees[{employeeCode,step,createdDate}]` — no aegis change.
   Real degrade text (run `run_4143b3d7709e4302`, `s01a_get_order_by_order_code.report[0].error`): «…chỉ nhận yêu cầu
   từ tài khoản công ty, nhưng anh chị đang đăng nhập bằng tên đăng nhập và mật khẩu…» (token_strategy user).
2. **Invariants (one source each):** action → OMS step = `log_action_catalog.process_step` (existing, code-traced; NOT
   duplicated). Step number → label + business meaning = NEW pack table `order_employee_steps` (chain, step, label,
   description, source_ref) — the only place step labels live (catalog legend text points to it). Canonical paths
   reused: library skill `mcp_ict_order_read_get_order_check_snapshot@1.0.0` in a `for_each` (on_item_error continue →
   `report[0].error`, the W2 INC-08.1 pattern); `table_evidence_image@1.1.0` (info block); `mcp_jira_files_write_jira_add_attachment`
   (file ref, W1 s06a pattern, approver_pat). No new platform/generic code. Not touched: platform runtime, library packs,
   aegis, other packs, s07_reply text (chat reply unchanged).
3. **Fix:** s01o derive (lookup list only when order_code given AND the chain has rows in `order_employee_steps`, else a
   stated reason) → s01p snapshot read (for_each) → s01q facts (by-step map, OMS note) → s01r result table «Nhân viên theo
   bước của đơn (OMS)». s07a_derive main rows gain `employee_source` («Nguồn mã NV»: log / log (theo trace) / OMS bước N –
   label [+ giờ OMS lệch log] / chưa có + reason) and `description` («Mô tả» = màn hình + nghĩa bước OMS). Employee from
   OMS only for a row whose catalog step is on the order; never blank (OMS unread ⇒ «chưa đọc được OMS (lý do)»).
   s07d header + s07e PNG of the main-actions journal (info: ticket, đơn, khoảng tra, kết luận, giờ tạo / thu tiền /
   hoàn tất + NV theo bước, nguồn). s08c attach after s08a (live only), s08b comment depends on it and names the file.
4. **Tests (red when reverted):** golden case on the real shape (ecom order, no employee code in log, OMS snapshot with
   steps 1/2/5) ⇒ s07c `employee`/`employee_source`/`description` pinned; golden case OMS tool error (real SSO text) ⇒
   «chưa đọc được OMS (…)» pinned, run succeeds; LC chain ⇒ no OMS call, reason stated; pack test: table shape, step
   labels = enum, approval→attach→comment order, result tables ≤ 8 / cols ≤ 40; live-mode golden: attach called once
   after approval with the PNG ref. **Done = measured** by those goldens + `test-eks.sh` green vs origin/ci baseline;
   the real OMS call on CI needs an FPTShop-SSO user (not verifiable with factory.admin.fpt — stated, not claimed).

## Next command
Stage 2 (build): edit the pack per §3 with a script, then
`PATH=$PWD/.venv/bin:$PATH` + `.venv/bin/ruff check` + `bash scripts/lint-guardrails.sh --staged` +
`DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k "log_trace" -n 4`.
