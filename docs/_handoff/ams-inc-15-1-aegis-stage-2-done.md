# ams-inc-15-1-aegis — Stage 2 / agent C done (T-6, T-7)

> Spec `docs/specs/ams-inc-15-1-aegis.html` (Draft 3) · orchestrator `docs/_handoff/ams-inc-15-1-aegis.md` ·
> reads `ams-inc-15-1-aegis-stage-1-done.md` · issue #2032. Worktree `tmp/wt-2032`, branch
> `feat/2032-ams-inc-15-1-aegis`. Nothing committed, pushed or stashed.
> Template: INC-08.1 (`wf_ams_inc_08_1`) + its handoffs `ams-inc-08-1-aegis-ict-stage-2-done.md`,
> `ams-inc-08-1-require-media-done.md` (binding `#0`, finish recipe, shop_value drift).

## Files changed (stage 2)

| File | Change |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | **outside the brief's file list, needed** (the draft is generator output; the requirements docs read it). `INC-15.1#0` new (`jira-requester-read.jira_get_issue`, as `INC-08.1#0`); `#1` → `lc-rsa-order-read.getOrderHistory` + after `column_derive order_facts`; `#2` → `lc-voucher-read.getVoucherBySeriesCode` + after `column_derive voucher_rows`, `table_evidence_image voucher_evidence`; `#3` → `lc-rsa-order-customer-read.getOrderCustomer` + `lc-loyalty-point-read.getPointTransactionsByPhone` + after `table_unnest points_ledger`, `column_derive points_marks`, `column_derive points_rows`, `table_evidence_image points_evidence`; `#4` + after `table_lookup conclusion`, `column_derive ticket_text`. Skill texts of `#1…#4` unchanged (workbook cells). |
| `packs/drafts/ams-w2-order-payment-investigation.json` | `wf_ams_inc_15_1.definition.steps` rebuilt by the generator's own `_pack_from_template_build._steps` on the 5 rows (proof: with the `origin/ci` bindings the same call reproduces the old 6 steps byte-for-byte except `workflow_handoff` 1.0.0 → library-latest 1.1.0). `workflow_handoff` kept at 1.0.0 like every other W2 draft hand-off (1.1.0 = a pack-wide regeneration, not this change). Draft `mcp_servers` + the 4 `lc-*` servers (generator defaults). Nothing else changes (canonical JSON). |
| `packs/authoring/ams-w2-order-payment-investigation.json` | INC-15.1 authored values (below), version **1.1.5 → 1.2.0**; `s04e_handoff` (→ W1-04) `omit: true`; pack `mcp_servers` + 4 aegis servers (`transport aegis`, `token_strategy user`, mock base_url); `ams_w2_conclusions` extension **1.2.0 → 1.3.0** + column `assignee` (default `""`) + row INC-15.1; one `_comment` line. Other 12 workflows untouched. |
| `packs/ams-w2-order-payment-investigation.json` | finished by `pack_from_template.finished()` (never hand-edited) minus the pre-existing `shop_value` widen drift (same rule as the require-media precedent). Differs from HEAD only in `wf_ams_inc_15_1`, `_comment`, `mcp_servers`, `tables`. |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_15_1{,_broken}.jsonl` | rewritten: 10 cases on the 4 aegis mocks + `jira-requester-read` records; broken = case (d) expected `refunded`. |
| `services/tests/test_s3_w2_pack.py` | `library-lc` in `LIBRARIES`; INC-15.1 in `USER_TOKEN_ONLY`; author-data test honours `omit`; promotion-by-phone test no longer lists 15_1; PL test: INC-15.1 branch + table 1.3.0 / assignee row; 2 new tests (servers + steps + inputs; rules conclude exactly once on every reachable fact row). 726 → 797 LOC (budget 800). |
| `services/tests/test_s3_w2_golden.py` | INC-15.1: account/PL never in a step; dates parsed once as declared ISO (no `dt_` elsewhere); 3 red-on-revert cases (refund line of any code, "not read far enough" without dates, voucher line from serials only). 718 → 794 LOC. |
| `tools/mcp_mock/fixtures/lc-{rsa-order-read,rsa-order-customer-read,loyalty-point-read}.json` | ADDED cases only: orders …1506 (cancelled, totalVoucher 20000, no serial), …1507 (cancelled, 10000, no serial), …1508 (cancelled, totalVoucher 0); customers …1506 → `090****156`, …1507 → no phone, …1508 → `090****158`; ledger `090****156` (totalCount 1300, 2 rows both newer than the order). One `_comment` line each. Stage-1 cases untouched (stage-1 tests green). |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated (deterministic, offline; 2 runs identical md5). Also carries the generator drift already on `origin/ci` (requirements: 6 lines `eWallets/eWalletsOnline/payoo/qr`; contracts: ~98 lines — `test_mcp_tool_contracts_doc::…committed_file_is_current` was red on `origin/ci`, now green). |
| `docs/specs/ams-inc-15-1-aegis.html` | §Design Autonomous Decisions (+9 stage-2 items), §Tasks T-6/T-7 ✅ offline with evidence. |

## INC-15.1 v1.2.0 — steps (tenant `long_chau`, read-only, 0 approvals, 0 writes)

| Step | Skill@version | Guard | Notes |
|---|---|---|---|
| `s00_jira_get_issue` | `mcp_jira_requester_read_jira_get_issue@1.0.1` | — | 2.1, runner PAT (`issuetype` used in the note) |
| `s01a_get_order_history` | `mcp_lc_rsa_order_read_get_order_history@1.0.0` | — | `order_code`; 403 = tool error ⇒ run fails loud |
| `s01b_order_facts` | `column_derive@1.0.1` | — | `order_found`, `cancelled` (orderStatus == 2), `voucher_line` (totalVoucher > 0 or a serial), `check_vouchers`, `run_serials`, cancel time (timeline step status 2, else modifiedDate "thời điểm sửa cuối…"), `order_sentence` |
| `s02a_get_voucher_by_series_code` | `mcp_lc_voucher_read_get_voucher_by_series_code@1.0.0` | check_vouchers and serial_count > 0 | `for_each` over `run_serials`, max 20, `on_item_error: continue` |
| `s02b_voucher_rows` | `column_derive@1.0.1` | check_vouchers | `vrows` (Mã voucher/Tên/Serial/Trạng thái/Thời gian sử dụng/Ghi chú): found=false ⇒ "không tìm thấy"; item error ⇒ "Chưa tra được serial"; no serial ⇒ one row "RSA không trả serial voucher của đơn"; `voucher_sentence` |
| `s02c_voucher_evidence` | `table_evidence_image@1.0.0` | check_vouchers | `voucher-evidence-${run_id}.png`, note "Đọc từ Promotion (lc-voucher-integration) qua aegis lúc chạy lượt …, không phải ảnh chụp màn hình." |
| `s03a_get_order_customer` | `mcp_lc_rsa_order_customer_read_get_order_customer@1.0.0` | check_vouchers and not customer_phone | phone + custName |
| `s03b_get_point_transactions_by_phone` | `mcp_lc_loyalty_point_read_get_point_transactions_by_phone@1.0.0` | check_vouchers and (customer_phone or s03a.phone) | `customer_phone || s03a.phone`, `max_result_count 1000`; skipped with no phone ⇒ degraded, reason names the order |
| `s03c_points_ledger` | `table_unnest@1.0.0` | as s03b | one row per transaction, carries order_code / created / cancel_time |
| `s03d_points_marks` | `column_derive@1.0.1` | as s03b | `column_formats` ISO8601 for transactionDate / created / cancel_time; `newer` (yes/no/unknown), `near_key` (±3 days of the cancel) |
| `s03e_points_rows` | `column_derive@1.0.1` | as s03b | refund rows (code == order, type 1, sub 6, point > 0), `history_short`, grid, `customer_text`, `points_sentence` |
| `s03f_points_evidence` | `table_evidence_image@1.0.0` | as s03b | title "Lịch sử tích / tiêu điểm — khách … · SĐT …" (OQ-4, unmasked), `points-evidence-${run_id}.png` |
| `s04a_detect` | `rule_table_decision@1.1.0` | — | 7 exclusive rules: `order_not_found`, `order_not_cancelled`, `no_voucher_line`, `no_phone`, `refunded`, `history_incomplete`, `not_refunded` |
| `s04b_conclusion` | `table_lookup@1.0.0` | — | `ams_w2_conclusions` by (use_case, project, conclusion) |
| `s04c_ticket_text` | `column_derive@1.0.1` | check_id | `ticket_note`, `evidence_files`, `handoff_pl` (= manual pl or table pl, only when the table row has a PL), `handoff_assignee` |
| `s04d_handoff` | `workflow_handoff@1.0.0` → `wf_ams_w1_02` | check_id | every conclusion |

## Contract to W1-02 (`wf_ams_w1_02` 1.12.4, declared inputs only)

`issue_key`, `issue_type`, `project_key`, `ticket_note` (one sentence per check + the conclusion, words, `\n`-joined),
`evidence_files` = `[{ref, filename}]` of the images built in this run (0, 1 or 2; names fixed per run, never equal),
`pl` + `assignee` = `null` except on a conclusion whose `ams_w2_conclusions` row names a PL (INC-15.1: `not_refunded`
⇒ `PL2.2` + `CuongVD14`, a manual `pl` wins). W1-02 `s02d_evidence_check` reads `evidence_files` (`ref` + `filename`).

## Decisions (also in spec §Design Autonomous Decisions)

1. **Assignee = new `ams_w2_conclusions.assignee` column**, passed as W1-02 `assignee` — not a team in `ams_team_pic`:
   that table lives in the W1 pack (outside this stage's files; W1 finished pack already drifts from the generator).
   Project `TADS` (W1 places Long Châu PL2.2 there). Spec R-8 wording ("assignee là dữ liệu bảng") holds.
2. Every conclusion hands over to W1-02; the generated W1-04 hand-back is `omit`ted (OQ-3).
3. Dates compared ONLY in `s03d` with declared ISO8601 (the `dt_*` primitives read a text date as null — a first
   draft compared nested strings and silently concluded "chưa đọc đủ" for every case; caught by the golden).
   Display times are text-formatted (as INC-08.1). `${…rows_derived.*.col}` projects DISTINCT non-empty values,
   so the summary reads only `newer` (yes/no/unknown set) and `near_key`; order / refund rows come from raw items.
4. "Chưa đọc đủ" ⇔ no row of the order ∧ totalCount > rows read ∧ (every row read newer than the order's
   createdDate ∨ createdDate unknown ∨ nothing read).
5. A display column named like its field needs no `column_map` entry: the interpreter's fuzzy column grounding
   remapped `Serial` onto `serial`/`serial_code`; the field is now `Serial` itself.
6. 403 on `getOrderHistory` fails the run loud (not declared absent — stage 1); an empty order ⇒ `order_not_found`.

## Golden (offline fake engine, tenant long_chau) — `wf_ams_inc_15_1.jsonl`, 10 cases, all strict

| Case | Order | Conclusion | Calls (order/voucher/customer/points) | Images | Hand-off |
|---|---|---|---|---|---|
| (a) `a_not_cancelled` | …1503 | order_not_cancelled (Bước 8) | 1/0/0/0 | 0 | W1-02, no pl |
| (b) `b_cancelled_no_voucher_line` | …1508 | no_voucher_line (Bước 8) | 1/0/0/0 | 0 | W1-02, no pl |
| (c) `c_cancelled_refunded` | …1501 | refunded (Bước 8) | 1/1/1/1 | 2 | W1-02, no pl |
| (d) `d_cancelled_not_refunded_no_serial` | …1502 | not_refunded | 1/0/1/1 | 2 (voucher row "RSA không trả serial") | PL2.2 + CuongVD14 |
| (e) `e_no_phone_anywhere` | …1507 | no_phone, run **degraded** with reason | 1/0/1/0 | 1 | W1-02, no pl |
| (f) `f_unknown_serial_not_refunded` | …1504 | not_refunded, row "không tìm thấy" | 1/1/1/1 | 2 | PL2.2 + CuongVD14 |
| (g) `g_ledger_newer_than_order` | …1506 | history_incomplete | 1/0/1/1 | 2 | W1-02, no pl |
| `long_ledger_covers_order` | …1505 | not_refunded (1200 > 2 read, but rows older than the order) | 1/1/1/1 | 2 | PL2.2 |
| `typed_phone_refunded` | …1501 + `090****151` | refunded, no customer call, "tên khách chưa có" | 1/1/0/1 | 2 | no pl |
| `manual_pl_wins_on_not_refunded` | …1502 + pl PL2.1 | not_refunded | 1/0/1/1 | 2 | PL2.1 + CuongVD14 |

Pinned per case: run.status, writes 0, every call count, decision facts + reason, conclusion row pl/assignee,
the full ticket note, handoff pl/assignee, evidence refs present (file names carry the run id), order facts,
voucher rows + image columns/row count, ledger summary + grid + image columns/row count, skipped image steps.

## Gate outputs

```
golden wf_ams_inc_15_1.jsonl        rc 0 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_inc_15_1_broken.jsonl rc 1 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 0.9333, "decision_strict": 0.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
```
(runner = `services.tests._golden_fake_engine.run_golden(golden, out, compile_workflows(load_pack_file(W2), "long_chau"), tenant="long_chau")`, the call of `test_s3_w2_golden._run`.)

- Regenerate idempotent: draft splice + finish run twice from HEAD → same md5 for draft and finished pack;
  `finished()` vs file: `workflows differing: [] · pack keys differing: [] · file identical: True`.
- `scripts/pack_lint.py packs/*.json --json`: 2 findings on branch, 2 on clean `origin/ci` worktree, same set (0 new).
  W2 alone: `OK … (0 finding(s))`. `scripts/check_pack_versions.py --base origin/ci <W2>`: rc 0.
- `test_s3_w2_pack.py` + `test_s3_w2_golden.py` offline (`--noconftest -o addopts='' -n 8`):
  branch `1 failed, 92 passed, 1 skipped, 2 errors`; `origin/ci` `1 failed, 85 passed, 1 skipped, 2 errors`;
  same list: `test_the_finished_pack_is_the_draft_plus_the_overlay` (shop_value drift) + 2 PG errors.
- Wider set (37 files: W2–W7 packs, dwf generator/lint, mcp mock/catalog/conformance, lc libraries, readiness,
  reseed, s1d finish, handoff-only, golden lane, requirements/contracts docs, W1-02 evidence):
  branch `28 failed, 1490 passed, 30 errors`; `origin/ci` `29 failed, 1425 passed, 30 errors`;
  branch failing list ⊂ base list (only difference: `test_mcp_tool_contracts_doc::…committed_file_is_current` now passes).
- `ruff check services/tests/test_s3_w2_pack.py services/tests/test_s3_w2_golden.py`: All checks passed.
- `scripts/secret-scan.sh <touched files>`: see final message.

## Not verified

- PG tests (`test_installs_per_workflow_tenant…` — now expects INC-15.1 to publish with no owner credential;
  `test_w2_w3_w4…`): EKS Job blocked (ECR `GetAuthorizationToken`). `LIBRARIES` gained `library-lc` only;
  `library-atlassian-aegis` (jira-requester-read skill, used by 08.1 and now 15.1) is not in that tuple on `origin/ci` either.
- Real data shapes (T-8): date format of `createdDate` / `transactionDate` / `originTime` (ISO assumed; a value
  without offset is read as UTC — if RSA is local +07 and loyalty is UTC the "newer than the order" test is off by 7 h);
  numeric `transactionType/SubType` (compared as text); `items` absent on an empty ledger (table_unnest would fail loud);
  an empty ledger (`items: []`) path through `s03d` not exercised by a golden.
- The images themselves (engine stand-in ref only, no PNG rendered), Temporal, aegis tokens, W1-02 attaching them.
- `pack_from_template.py --check` with the workbook: needs a TT 0 row for INC-15.1 (`INC-15.1#0`), as OQ-17 of INC-08.1.
- `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` (generated report) not regenerated (needs workbook).
- Spec §Design "Bước (dự kiến)" table and the "library-rsa…" file row are the orchestrator's: step ids are now
  `s00_jira_get_issue`, `s03c…s03f` (4 ledger steps), `s04d_handoff`; library = `library-lc.json`.
- Observation for W1-02 (not changed): a hand-over with no `pl` makes W1-02's note say "chưa có cấu hình PL/Epic
  cho project …" — true for a project without PLs, misleading for a deliberate Bước 8 hand-over (follow-up issue).
- Both W2 test files are now within 6 lines of the 800 budget: the next INC-15.1 test needs its own file.
