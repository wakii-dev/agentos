# ams-sr-22-3-aegis — Stage 2 / agent C done (T-3, T-4)

> Spec `docs/specs/ams-sr-22-3-aegis.html` (R-2…R-9, AD-1…AD-9) · orchestrator `docs/_handoff/ams-sr-22-3-aegis.md` ·
> reads `…-stage-1-done.md` (skill + invoice mock) and `…-stage-1w-done.md` (W1 routing) · issue #2077.
> Worktree `tmp/wt-sr223`, branch `feat/2077-ams-sr-22-3-aegis`. Nothing committed, pushed or stashed.
> Template: INC-15.1 1.4.2 (`wf_ams_inc_15_1`, same pack) + its handoffs (`ams-inc-15-1-aegis-stage-2-done.md`,
> `ams-inc-15-1-monitor-sso-done.md`); no-workbook path = INC-21.1 (`ams-inc-21-1-aegis-stage-4-done.md`, OQ-12).

## How the workflow was generated (no workbook offline — INC-21.1 path)

The AMS workbook is not on this machine (no SR-22.3 row available), so the precedent of INC-21.1 was followed:

1. `docs/specs/_tools/dwf-tool-bindings.json`: rows `SR-22.3#0…#3` after `SR-13.1#4` (text splice, rest byte-identical).
   #0 `jira.jira_get_issue` + after `column_derive ticket_facts`; #1 `lc-rsa-order-read.getOrderHistory` + after
   `column_derive order_facts`; #2 `lc-rsa-order-invoice-read.getOrderInvoice` + after `column_derive invoice_facts`,
   `column_derive check_table`; #3 `definition:rule_table_decision` + after `table_lookup conclusion`,
   `table_evidence_image evidence`, `column_derive ticket_text` (+ the generator's `→ WF-W1-02` hand-off). Each note
   says the workbook needs the row with the same `skill` text.
2. The REAL generator (`_pack_from_template_build.build_pack` + `_flow`) on synthesised rows (W2, `SR-22.3`, TT 0…3,
   types fetch ×3 / detect, `skill` = binding text, inputs cell "Mã đơn hàng"). **Method check:** the same call on
   INC-15.1's rows rebuilds its 20 draft steps identically except `workflow_handoff` 1.0.0 vs library-latest 1.1.0 and
   the hand-kept `mcp_server_strategies` (same result as the INC-15.1 / INC-21.1 handoffs).
   Spliced into `drafts/ams-w2-…json` after `wf_ams_sr_13_1` + `definition.mcp_server_strategies` (2 servers
   `item_actor_sso`, hand-kept draft key like INC-15.1 / 03.x) + server `lc-rsa-order-invoice-read` (union) +
   `workflow_tenants.wf_ams_sr_22_3 = ["long_chau"]` + intent label. Other draft workflows untouched.
3. Overlay `authoring/ams-w2-…json`: `wf_ams_sr_22_3` authored values; pack `mcp_servers` + `lc-rsa-order-invoice-read`
   (aegis, `token_strategy user`, mock base_url from stage 1); `ams_w2_conclusions` extension 1.7.0 → **1.8.0** (+4
   SR-22.3 rows); new table **`ams_einvoice_codes` 1.0.0**; one `_comment` line. Diff = additions only (+ 2 lines
   that gained a comma / version).
4. Finished `ams-w2-…json` = the ONE finish path (`_dwf_finish_support._finished()`) spliced for `wf_ams_sr_22_3` +
   `mcp_servers`, `tables`, `deployment`, `intent_labels`, `_comment`; every other workflow keeps its shipped bytes
   (the script asserts each differs from the finish only by the pre-existing `shop_value` widen drift).

Scratch scripts (outside the repo, `/tmp/sr223/tools/`): `add_bindings.py`, `gen_rows.py`, `splice_draft.py`,
`overlay.py`, `finish_w2.py`, `order_fixture.py`, `golden.py` (+ `golden_expect.py`).

## Files changed (stage 2)

| File | Change |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | + `SR-22.3#0…#3` (above) |
| `packs/drafts/ams-w2-order-payment-investigation.json` | + generated `wf_ams_sr_22_3` (12 steps + the W1-04 hand-back, omitted in the overlay), server, tenant scope, label |
| `packs/authoring/ams-w2-order-payment-investigation.json` | authored SR-22.3, tables, server, comment |
| `packs/ams-w2-order-payment-investigation.json` | finished (splice, above) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_22_3{,_broken}.jsonl` | **new**, 11 strict cases / 1 broken |
| `services/tests/test_ams_2077_sr223_pack.py` | **new**, 15 tests, 292 LOC |
| `tools/mcp_mock/fixtures/lc-rsa-order-read.json` | ADD-only: orders …2201…2206 + …2209 (403 copy of …1509), 1 `_comment` line. Earlier cases unchanged. |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated (2 runs, same md5) |
| `scripts/e2e/fixtures/pack_goldens.json` | + row `wf_ams_sr_22_3` / `long_chau` (the lane enumerates rows) |
| `services/tests/test_s3_w2_golden.py` | pin 14/15 → 15/16 workflows/runs (same line, still 800 LOC) |
| `services/tests/test_s3_w2_pack.py` | PL test skips SR-22.3 (own file); table 1.7.0 → 1.8.0; PL-set filter skips SR-22.3 (same lines, 800 LOC) |
| **outside the brief's list:** `services/tests/test_s3_w2_inc032_pack.py` | pin `ams_w2_conclusions` 1.7.0 → 1.8.0 (red otherwise — same pin as test_s3_w2_pack) |
| **outside:** `services/tests/test_dwf_debt_generator.py` | generated workflow count 68 → 69 (INC-21.1 did 67 → 68) |
| **outside:** `scripts/check_pack_versions.py` + `services/tests/test_check_pack_versions.py` | generic gate fix, see Decision 9 (+1 test, red on revert) |

## `wf_ams_sr_22_3` 1.0.0 — steps (tenant `long_chau`, published, read-only, 0 approvals, 0 writes)

| Step | Skill@version | Guard / for_each | Does |
|---|---|---|---|
| `s00a_jira_get_issue` | `mcp_jira_jira_get_issue@1.0.3` | — | ticket on the owner's Jira connection (as INC-15.1 after #2057) |
| `s00b_ticket_facts` | `column_derive@1.0.1` | — | `code` (input), `code_valid` (`^\d{23}$`), `has_monitor`, `can_conclude` (= Monitor OR invalid code), requester `asked_number` / `asked_date_iso` (regex on summary+description), `asks_buyer` (MST / mã số thuế / tên đơn vị / người mua), `asks_who` (log thao tác / log cấp phát / user·NV·ai … thao tác·xuất·thêm·sửa·cập nhật), `lookup` (one item when Monitor + valid code) |
| `s01a_get_order_history` | `mcp_lc_rsa_order_read_get_order_history@1.0.0` | for_each `lookup`, max 1, `actor_from` Monitor, `on_item_error: continue` | order |
| `s01b_order_facts` | `column_derive@1.0.1` | `can_conclude`; skipped ⇒ degraded "chưa có Monitor" | `order_found` (no item error and an orderCode), `completed` (orderStatus 4), `completed_raw` = originTime of the timeline step of status 4 **only** (AD-8), `created/completed/commit_text` (commit labelled "giờ chốt đơn"), `created_by_text`, `people_text` (bước: mã NV lúc …), `run_invoice`, `order_sentence` (item error ⇒ text names it, 200 chars) |
| `s02a_get_order_invoice` | `mcp_lc_rsa_order_invoice_read_get_order_invoice@1.0.0` | guard `order_found`; for_each `run_invoice`, max 1, Monitor, continue | e-invoice |
| `s02b_invoice_facts` | `column_derive@1.0.1` | `can_conclude` | `answered`, `official` (= invoiceFormType 2 AND numBill, AD-5), `status/form_type/nature_text` via `${table.ams_einvoice_codes}` (unknown ⇒ "mã n chưa có nghĩa"), `cqt_text` / `inv_type_text` raw + "(chưa có bảng nghĩa)", `date_text`, `grid` (one row, Vietnamese column names = display names), `invoice_sentence`. Never reads the answer's orderCode (AD-9). |
| `s02c_check_table` | `column_derive@1.0.1` | `can_conclude` | fact row for the rules (use_case, project, code_valid, order_found, completed, official) + `mismatch` (number without leading zeros, date as YYYY-MM-DD) + `compare_sentence` |
| `s03a_detect` | `rule_table_decision@1.1.0` | `can_conclude` | 6 exclusive rules (below) |
| `s03b_conclusion` | `table_lookup@1.0.0` | `can_conclude` | `ams_w2_conclusions` by (use_case, project, conclusion) |
| `s03c_evidence` | `table_evidence_image@1.1.0` | `order_found` | `einvoice-evidence-${run_id}.png`; header Mã đơn · Trạng thái đơn · Giờ tạo · Giờ hoàn tất · Giờ chốt đơn · Mã NV tạo; grid Mẫu · Ký hiệu · Số HĐ · Ngày HĐ · Loại · Hình thức · Trạng thái · CQT · Tính chất · Ghi chú; note "Đọc từ RSA (lc-rsa-ecom-api) qua aegis lúc chạy lượt …, không phải ảnh chụp màn hình." No customer / buyer data. |
| `s03d_ticket_text` | `column_derive@1.0.1` | `check_id` | note = ticket · missing code · order · invoice · comparison · buyer (AD-2) · who (R-9) · conclusion; `handoff_pl` / `handoff_assignee`; `evidence_files` |
| `s03e_handoff` | `workflow_handoff@1.1.0` → `wf_ams_w1_02` | `check_id` | every conclusion |

Rules (`code_valid, order_found, completed, official, mismatch`): `missing_info` (code_valid 0, Bước 8) ·
`order_not_found` (code_valid 1, order_found 0, Bước 8) · `order_not_completed` (found, completed 0) ·
`einvoice_not_read` (completed, official 0) · `mismatch_found` (completed, official, mismatch 1) · `einvoice_issued`
(completed, official, mismatch 0). Exactly one on every reachable fact row (test).

## Contract to W1-02 (`wf_ams_w1_02` 1.15.0, declared inputs only)

`issue_key`, `issue_type`, `project_key`, `ticket_note`, `evidence_files` (`[{ref, filename}]`, 0 or 1 image),
`pl` (= `PL1.1` from `ams_w2_conclusions` for the 4 Bước-5 conclusions, else null), `assignee` (null: the SR-22.3 rows
leave it empty ⇒ W1-02 `s01_mapping` reads `ams_assignee_by_pl` TADS·PL1.1 = DungDV18 — verified in W1-02:
`s02e_transform.assignee = assignee_in || s01_mapping.rows_mapped.0.assignee`), `monitor` (`monitor_name`, as INC-15.1 AD-8).

Inputs of SR-22.3: envelope `issue_key`, `project_key`, `issue_type` (required) + `order_code` (optional, generator
pattern kept) + the 40 hand-off-only inputs W1-01 `s07c_action` passes (see Decision 8).

## Decisions (self-made; for spec §Design "Autonomous Decisions")

1. **No workbook ⇒ INC-21.1 path** (bindings rows + real generator on synthesised rows + splice). Workbook still needs
   the 4 SR-22.3 rows with the same `skill` text (`pack_from_template.py --check` needs it).
2. **Ticket read with `jira` (skill_owner_secret, `mcp_jira_jira_get_issue@1.0.3`)**, not
   `jira_requester_read@1.0.1` as the brief said: INC-15.1 1.4.x moved to it (#2057) because a W1-01 hand-off has no runner.
3. **403 / item error degrades to resolvable** (`on_item_error: continue` on both for_each reads): the run concludes
   `order_not_found` (or `einvoice_not_read` for an invoice error) and the note quotes the error (200 chars); the error
   text is shown, never parsed (#1916). INC-15.1 fails loud instead; the brief preferred this.
4. **`order_not_found` covers "no order / not permitted / lookup error"** (403 is all of these at the hub) — the reason
   says so; AMS checks the code.
5. **No Monitor** = INC-15.1 R-3: degraded, 0 RSA calls, no hand-off (not AD-6's "vẫn chuyển W1-02": W1 is
   monitor_only for TADS·SR-22.3, so this only happens on a manual run). **Exception:** a missing / malformed code
   concludes `missing_info` and hands off even without a Monitor (no RSA read is needed) — `can_conclude`.
6. **Times are shown as the system's text** (`dd/MM/yyyy HH:mm` + " UTC" when the value carries Z/+00:00), the
   INC-15.1 1.4.2 `s01b` formatter, not converted to VN time: a per-employee conversion would need an unnest + ISO-8601
   column step for each list; the label keeps the value honest. Spec R-3 wording "giờ VN" — owner may want a
   follow-up.
7. **Fixture cases**: …2203 is a *completed* order (its invoice is the preview) so the preview path is tested; the
   not-completed case is a new …2206 (Confirmed; invoice = default answer). …2209 = copy of the …1509 403.
8. **W1-01 hand-off inputs authored on SR-22.3** (40 `handoff_only` entries copied from the W2 workflows that already
   carry them). `widen_contracts` adds them only for targets in the **W1 draft** route table, which has no SR-22.3 row:
   adding it (`drafts/ams-w1-ticket-coordination.json`, the INC-21.1 precedent) was **refused by this session's
   permission classifier** (W1 files belong to stage 1). Without these inputs the real W1-01 hand-off would be refused
   (#1845). **Orchestrator follow-up:** add `{"use_case": "SR-22.3", "workflow_id": "wf_ams_sr_22_3"}` after SR-13.1 in
   the W1 draft `ams_use_case_routes`; then the authored entries are redundant but harmless (finish output identical).
9. **Gate fix `check_pack_versions.stale_table_reads`**: a workflow NEW in the change counted as "not bumped", so adding
   SR-22.3 rows to the shared `ams_w2_conclusions` BLOCKED (7 readers incl. SR-22.3 itself). A new workflow has no
   published version holding old rows ⇒ it now counts as the bumped reader; the 6 existing readers only WARN (#2068
   rule, their rows unchanged). Test `test_a_new_workflow_reading_a_changed_shared_table_counts_as_bumped_2077` red on
   revert (checked).
10. Conclusion rows: PL1.1 for the 4 Bước-5 conclusions, `assignee ""` (W1-02 maps the person; OQ-3); `missing_info` /
    `order_not_found` have no row (Bước 8, no PL — INC-15.1 pattern).
11. `workflow_handoff@1.1.0` as generated (library-latest; INC-21.1 did the same), W1-04 hand-back `omit`.
12. `data_classes`: order, payment, employee_identifier, ticket_content.

## Golden — `wf_ams_sr_22_3.jsonl`, 11 cases, all strict (offline fake engine, long_chau)

| Case | Order | Conclusion | Calls (order/invoice) | Image | Hand-off |
|---|---|---|---|---|---|
| `a_missing_info` | — | missing_info | 0/0 | no | W1-02, no PL |
| `a2_bad_code_no_monitor` | `9900122`, no Monitor | missing_info | 0/0 | no | W1-02, no PL |
| `b_order_not_found` | …2209 (403) | order_not_found, note quotes the error | 1/0 | no | W1-02, no PL |
| `c_order_not_completed` | …2206 Confirmed | order_not_completed | 1/1 | yes | PL1.1 |
| `d_einvoice_issued` | …2201 (answer orderCode 24 digits), ticket "số hoá đơn 123, ngày 2/11/2026" | einvoice_issued, both "khớp" | 1/1 | yes | PL1.1 |
| `e_einvoice_not_read_reduced` | …2202 (no numBill; no status-4 time) | einvoice_not_read, "hệ thống không trả giờ hoàn tất" | 1/1 | yes | PL1.1 |
| `f_einvoice_not_read_preview` | …2203 (preview), ticket names "số HĐ 7" | einvoice_not_read, "chưa đối chiếu được" | 1/1 | yes | PL1.1 |
| `g_mismatch_found` | …2201, ticket "số HĐ: 0000456" | mismatch_found | 1/1 | yes | PL1.1 |
| `h_unknown_status_code` | …2205 status 9 | einvoice_issued, "mã 9 chưa có nghĩa" | 1/1 | yes | PL1.1 |
| `i_no_monitor` | …2201, no Monitor | — degraded "chưa có Monitor" | 0/0 | no | skipped |
| `j_buyer_and_who_asked` | …2204 (đã huỷ / thay thế), ticket asks MST, tên đơn vị, "nhân viên nào đã sửa" | einvoice_issued + AD-2 + R-9 sentences | 1/1 | yes | PL1.1 |

Pinned per case: run.status (+ error), writes 0, the 3 call counts, ticket facts, order facts (times, creator),
invoice facts (official, decoded texts, CQT), mismatch, decision check_id + reason, conclusion pl/assignee, full ticket
note, handoff pl/assignee, evidence ref present, image columns + frame + row count, hand-off target, skipped steps.
Broken: case d expected `einvoice_not_read`.

## Gate outputs

```
golden wf_ams_sr_22_3.jsonl        rc 0 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_sr_22_3_broken.jsonl rc 1 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 0.9722, "decision_strict": 0.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
```
(runner = `run_golden(golden, out, compile_workflows(load_pack_file(W2), "long_chau"), tenant="long_chau")`, the call of `test_s3_w2_golden._run`.)

- **Regenerate idempotent:** draft / overlay / finished rebuilt from HEAD twice → same md5 both runs
  (`aefcde2e…` draft, `f8dffd89…` authoring, `9e6f19da…` finished). Docs: 2 runs same md5 (`7da0fbe8…` requirements.html,
  `40094d7e…` .xlsx, `7e37ff31…` tool-contracts.html).
- **`finished()` vs file** for `wf_ams_sr_22_3`: identical (test `test_the_finished_workflow_is_the_draft_plus_the_overlay`).
- **pack_lint** (`scripts/pack_lint.py packs/*.json --json`): branch 2 findings = clean `origin/ci` 2 findings, same set
  (`ams-log-trace` rai, W1 `shop_value` to `wf_ams_sr_05_1`). The stage-1W finding "allowed target 'wf_ams_sr_22_3' is
  not a workflow" is **gone**. W2 alone: `OK (0 finding(s))`.
- **`scripts/check_pack_versions.py --base origin/ci <W1> <W2>`: rc 0** (6 warnings: the other readers of
  `ams_w2_conclusions`, #2068 rule; needs Decision 9).
- **Offline pytest** (`--noconftest -o addopts='' -n 8`), 96 related files (W1/W2 packs, golden, `test_ams_20*`,
  `test_s3i_gen*`, `test_s1c_route_handoff`, `test_s1d_*`, `test_dwf_*`, `test_mcp_mock_*`, conformance, catalog aegis,
  requirements/contracts docs, readiness, reseed, pack sync, lc libraries, version gate, golden lane), branch vs clean
  `origin/ci` worktree `/tmp/wt-base-2077c` (removed): base `34 failed, 2067 passed, 253 errors`; branch after the pin
  edits: failing list ⊂ base list (only difference: `test_mcp_tool_contracts_doc::…committed_file_is_current` now passes).
  Before the 2 pins the branch had 2 extra reds (`test_dwf_debt_generator` count, `test_s3_w2_inc032_pack` table
  version) — fixed above. Pre-existing reds touching this area (same assertion on base): `test_s3_w2_pack::
  test_the_finished_pack_is_the_draft_plus_the_overlay` (shop_value), `test_s3i_gen_platform::test_the_dispatcher_
  targets_every_published_route_workflow`, `test_s1c_route_handoff` ×3 (shop_value lint), `test_ams_2065::test_every_
  aegis_lookup_runs_as_the_monitor_and_only_in_inc_15_1` (already stale on base: 03.2), `test_pack_golden_lane::
  test_inc08_plan…`; errors = PG fixtures only.
- New file: `test_ams_2077_sr223_pack.py` 15 passed. Red on revert checked: completion falling back to `commitTime`
  (AD-8) ⇒ 10 red; the reduced-answer text saying "chưa được cấp" (AD-3) ⇒ 10 red; gate fix reverted ⇒ the new gate
  test red.
- `ruff check` on the new/edited test files + `scripts/check_pack_versions.py`: All checks passed.
- `bash scripts/secret-scan.sh <18 touched files>`: `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- **EKS PG run: not run** — `kubectl` is not installed on this machine (as stage 1).

## Not verified

- PG tests (`test_installs_per_workflow_tenant…` etc. — PG fixtures; errors on base too), the EKS Job, Temporal.
- Real data: the time format of `createdDate` / `commitTime` / timeline `originTime` / `employees[].createdDate` on CI;
  the reduced-answer key set; ticket wording for the number / date / MST / "who" regexes (synthetic tickets only);
  whether a real 403 on the Monitor's session comes back as an item error (for_each continue) or parks the run for login.
- The rendered PNG (engine stand-in ref only) and W1-02 attaching it.
- `pack_from_template.py --check` with the workbook (needs the SR-22.3 rows).
- Spec §Design / §Tasks not edited (orchestrator owns the spec): record Decisions 1–12, T-3/T-4 ✅ offline.
- Orchestrator follow-ups: W1 draft route row (Decision 8); owner view on VN-time display (Decision 6).
