# ams-inc-15-2-aegis — Stage 2 / agent C done (T-4, T-6)

> Spec `docs/specs/ams-inc-15-2-aegis.html` (Draft 2, approved) · orchestrator `docs/_handoff/ams-inc-15-2-aegis.md` ·
> reads `ams-inc-15-2-aegis-stage-1-{aegis,library,w1}-done.md` · issue #2055 · worktree `tmp/wt-2055`,
> branch `feat/2055-ams-inc-15-2-aegis`. Nothing committed, pushed or stashed.
> Frame copied from INC-15.1 1.4.2 (`wf_ams_inc_15_1`, handoffs ams-inc-15-1-aegis-stage-2 / draft4 / fix-2047 / fix-2057 / monitor-sso).

## READ FIRST — origin/ci moved under this branch

`origin/ci` is now `f6b57976` (merge of `feat/2064-inc-03-2-aegis`, INC-03.2 2.0.1). It changed the same files as this stage:
the 3 W2 pack files, `test_s3_w2_pack.py`, `test_s3_w2_golden.py`, `test_s3_w2_inc031_pack.py`, `lc-rsa-order-read.json`,
`lc-voucher-read.json`. This branch is still based on `5636dab0`, the branch point. Every gate below ran against that
merge-base, not against today's origin/ci. `check_pack_versions --base origin/ci` also returns rc 0, with the same 5 #2068 warnings.

Before the commit, rebase onto origin/ci. Do not merge the pack JSON by hand. Regenerate it on the new base with the
same idempotent scripts (each run twice gives the same md5):

```
S=/tmp/claude-1001/-home-hungnt49-agentos/cee46802-53ba-417a-8510-78ce0a685284/scratchpad
git checkout <new base> -- docs/specs/_tools/dwf-tool-bindings.json services/runtime/workforce_seed/packs/drafts/ams-w2-order-payment-investigation.json
python3 $S/bind152.py                       # INC-15.2#0..#4 text splice into the bindings
.venv/bin/python $S/splice152.py $S         # generator _steps (sim15.py … INC-15.2) → draft 15_2 + strategies + server list
.venv/bin/python $S/overlay152.py           # authored values of 15_2 + pack server + table row/version + _comment
.venv/bin/python $S/finish_w2.py --write    # finished pack (pack_from_template.finished minus pre-existing shop_value drift)
python3 $S/fix152.py                        # ADD-only mock cases (idempotent)
.venv/bin/python $S/mkgold152.py build $S/g $GOLDEN/wf_ams_inc_15_2.jsonl && .venv/bin/python $S/mkgold152.py broken $GOLDEN/wf_ams_inc_15_2.jsonl $GOLDEN/wf_ams_inc_15_2_broken.jsonl
```

(Run from the worktree root. `GOLDEN=services/tests/fixtures/workflow_golden`. Then regenerate `docs/integrations` with
the 2 builders and re-apply the 2 test edits: `test_s3_w2_pack.py` (4 hunks) and `test_ams_2065…` (1 hunk).) INC-03.2 may also
add `item_actor_sso` to `wf_ams_inc_03_2`. If it does, `test_ams_2065…::test_every_aegis_lookup_runs_as_the_monitor_and_only_in_inc_15_1`
must list it too.

## Files (stage 2)

| File | Change |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-15.2#0` new, a copy of `INC-15.1#0` (jira, `s00b_ticket_facts` after). `#1` `lc-rsa-order-read.getOrderHistory` + `order_facts`. `#2` `lc-loyalty-exchange-read.getLoyaltyExchangesByOrderCode` + after `column_derive exchange_facts`, `column_derive exchange_rows`, `table_evidence_image exchange_evidence`; its Promotion `definitions` mapping is removed. `#3` as `INC-15.1#3` (customer + ledger chain). `#4` as `INC-15.1#4`. The skill texts are the workbook cells, unchanged. The splice touches text only, and the rest of the file is byte-identical. |
| `packs/drafts/ams-w2-…json` | `wf_ams_inc_15_2.definition.steps` = generator `_steps` on the 5 rows. Proof of method: the same call reproduces the INC-15.1 draft steps exactly. Other changes: `workflow_handoff` stays at 1.0.0, as for every W2 draft; `definition.mcp_server_strategies` = the 4 lc-* it calls → `item_actor_sso`, as #2065 did; draft `mcp_servers` + `lc-loyalty-exchange-read`, − `outbound-fsell`, whose only reader was INC-15.2. |
| `packs/authoring/ams-w2-…json` | INC-15.2 authored values, version **1.1.5 → 2.0.0**, `s04f_handoff` (→ W1-04) `omit`. Pack-level: `mcp_servers.lc-loyalty-exchange-read` (aegis, `user`, mock base_url); `ams_w2_conclusions` **1.6.0 → 1.7.0** + the INC-15.2 row; one `_comment` line. |
| `packs/ams-w2-…json` | Finished by `finish_w2.py` and never hand-edited. Two runs give identical output. Differs from HEAD in INC-15.2, `_comment`, `mcp_servers` and `tables` only. |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_15_2{,_broken}.jsonl` | Rewritten: 12 cases; the broken file holds case c expecting `no_active_exchange`. |
| `services/tests/test_ams_2055_inc152_aegis.py` | **new**, 9 tests, 256 LOC |
| `services/tests/test_s3_w2_pack.py` | Changes: the Promotion-by-phone test now covers INC-10.1 only; the PL test treats INC-15.2 like INC-15.1; table 1.7.0 + PL row INC-15.2. Still 800 LOC (the budget). |
| `services/tests/test_ams_2065_inc151_monitor_sso.py` | **Outside the brief's file list, needed for the gate.** The "only INC-15.1 / INC-03.1 are item_actor_sso" assertion now lists INC-15.2 too (1 hunk). |
| `tools/mcp_mock/fixtures/lc-{rsa-order-read,rsa-order-customer-read,loyalty-point-read,loyalty-exchange-read}.json` | ADD only, plus one `_comment` line each. New cases: `…1567` (cancelled, one **Used** record, phone `090****177` + ledger with a refund line of the order); `…1568` (cancelled, one booked record, **no phone**); `…1569` = `{}`, the aegis empty answer ⇒ order_not_found. Stage-1 cases are unchanged. |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | Regenerated with the 2 builders. Two runs give the same md5 (`5efa4808…`, `7e5ee21e…`, `807bdcd3…`). |
| `docs/integrations/open-questions-hr-ams.md` | AM-05 `[x]`, closed by data on 2026-11-14 (spec Draft 2, OQ-1). |

## INC-15.2 2.0.0 — steps (tenant `long_chau`, read-only, 0 approvals, 0 writes)

`MON` = `has_monitor == 1`. `CHK` = `s01b.check_exchange == 1` (order found ∧ cancelled). `EX` = `s02b.has_exchange == 1`.
`PH` = EX ∧ (customer_phone ∨ s03a phone). `ROWS` = PH ∧ ledger `items` non-empty.

| Step | Skill@ver | Guard | Notes |
|---|---|---|---|
| `s00a_jira_get_issue` | `mcp_jira_jira_get_issue@1.0.3` (jira, owner) | — | as 15.1 |
| `s00b_ticket_facts` | `column_derive@1.0.1` | — | as 15.1: `monitor_email`, `has_monitor`, one-item `lookup` |
| `s01a_get_order_history` | `mcp_lc_rsa_order_read_get_order_history@1.0.0` | — | `for_each` lookup, max 1, `actor_from` Monitor; 403 fails the run loudly |
| `s01b_order_facts` | `column_derive@1.0.1` | MON (degrade "chưa có Monitor") | `order_found`, `cancelled` (status == 2), `check_exchange`, cancel time (timeline, else "thời điểm sửa cuối"), reason, `status_text`, `order_sentence`. **Never reads totalVoucher / voucherSerials** |
| `s02a_get_loyalty_exchanges_by_order_code` | `mcp_lc_loyalty_exchange_read_get_loyalty_exchanges_by_order_code@1.0.0` | CHK | `for_each` lookup, max 1, `actor_from` Monitor; `order_code` |
| `s02b_exchange_facts` | `column_derive@1.0.1` | CHK | Input row = raw `items` + **step data `booked_status: [2, 5]`, `used_status: [1]`**. Fields: `erows` (8 fields + `klass`: isDeleted ⇒ other; status ∈ booked ⇒ booked; ∈ used ⇒ used; else other); ints `n_exchange/n_booked/n_used/n_other`; `has_exchange`; `exchange_sentence`. |
| `s02c_exchange_rows` | `column_derive@1.0.1` | EX | rows = `erows`; `column_formats {creationTime: ISO8601}`; `Serial`, `name_text`, `status_text` "Unused (2)", `time_text` = `dt_text(dt_in_zone(…, run_zone))`, `class_label` |
| `s02d_exchange_evidence` | `table_evidence_image@1.1.0` | EX | Columns Serial · Tên phiếu · Điểm · Mệnh giá · Trạng thái · Thời gian đổi · Lớp. Info: Mã đơn, Trạng thái đơn, Thời gian huỷ. Booked rows highlighted (Lớp = Đang giữ điểm). Source note: "Đọc từ voucher (lc-voucher-integration → voucher-core lịch sử đổi điểm) qua aegis lúc chạy lượt …, không phải ảnh chụp màn hình. Chỉ bản ghi chưa huỷ; giờ theo múi giờ của lượt." |
| `s03a_get_order_customer` | `…get_order_customer@1.0.0` | EX ∧ not customer_phone | for_each Monitor |
| `s03b_get_point_transactions_by_phone` | `…get_point_transactions_by_phone@1.0.0` | PH | max 1000; no phone ⇒ skipped, run **degraded** with the reason "kết luận … không đổi" (`unless` not EX) |
| `s03c_points_ledger` / `s03d_points_marks` | `table_unnest@1.0.0` / `column_derive@1.0.1` | ROWS | carries order_code; `date_text` (run zone), `shop_text` (15.1 text) |
| `s03e_points_rows` | `column_derive@1.0.1` | PH | read_count / total, order rows, `grid_note`, `customer_text`, `points_sentence` ("bằng chứng phụ, không dùng để kết luận"; empty ledger ⇒ "lịch sử điểm của khách trống") |
| `s03f_points_sorted` / `s03g_points_window` | `table_sort@1.0.1` / `table_row_window@1.0.0` | ROWS | as 15.1 (±5 around the order rows / the cancel time) |
| `s04a_detect` | `rule_table_decision@1.1.0` | MON | facts: use_case INC-15.2, project, order_code, order_found, cancelled, `n_* \|\| 0`, customer phone/name, source |
| `s04b_conclusion` | `table_lookup@1.0.0` | MON | `ams_w2_conclusions` by (use_case, project, conclusion) |
| `s04c_points_evidence` | `table_evidence_image@1.1.0` | ROWS | as 15.1 (header from s04b, highlight Dòng chính) |
| `s04d_ticket_text` | `column_derive@1.0.1` | check_id | ticket / order / exchange / ledger sentences + conclusion (15.1 1.4.2 null-safe `cell_text`); `evidence_files` 0/1/2 (`exchange-evidence-<run>.png`, `points-evidence-<run>.png`) |
| `s04e_handoff` | `workflow_handoff@1.0.0` → `wf_ams_w1_02` | check_id | every conclusion; `s04f` (→ W1-04) omitted |

## Rule table `s04a_detect` (exclusive; checked on every reachable fact row by test)

| id | Conditions | Direction |
|---|---|---|
| `order_not_found` | order_found == 0 | AMS checks the order code |
| `order_not_cancelled` | found ∧ cancelled == 0 | Bước 8 |
| `no_active_exchange` | found ∧ cancelled ∧ n_exchange == 0 | Bước 8. Wording: "không còn voucher đổi điểm nào đang giữ điểm (chưa từng đổi điểm cho đơn, hoặc bản ghi đã huỷ khi trả điểm)" — never claims the points were returned |
| `points_booked` | found ∧ cancelled ∧ n_booked ≥ 1 | Bước 5, PL from the table (PL2.2) |
| `exchange_other` | found ∧ cancelled ∧ n_exchange ≥ 1 ∧ n_booked == 0 | AMS concludes (no PL row) |

`ams_w2_conclusions` 1.7.0 adds `{INC-15.2, TADS, points_booked, PL2.2, in_masterdata true, labels [], team "", priority null, assignee ""}`.

## Contract to W1-02 (`wf_ams_w1_02`, declared inputs only)

The inputs are the same as INC-15.1 1.4.2:
- `issue_key`, `issue_type`, `project_key`
- `ticket_note`: `\n`-joined sentences — ticket, order, exchange, ledger if read, conclusion
- `evidence_files`: `[{ref, filename}]`, 0–2 entries
- `pl`: `PL2.2` on points_booked only (a manual `pl` wins); null otherwise
- `assignee`: always null, because the table assignee is "" (#2068)
- `monitor`: `${s00a_jira_get_issue.monitor_name?}`, the employee code (#2067)

## Golden (`wf_ams_inc_15_2.jsonl`, 12 cases, offline fake engine, all strict)

Calls are listed in this order: order / exchange / customer / ledger.

| Case | Order | Conclusion | Status | Calls | Images | Hand-off |
|---|---|---|---|---|---|---|
| a `a_not_cancelled` | …1564 completed | order_not_cancelled | succeeded | 1/0/0/0 | 0 | W1-02, no PL |
| b `b_returned_no_active_exchange` | …1562 (returned ⇒ items []) | no_active_exchange | succeeded | 1/1/0/0 | 0 | W1-02, no PL |
| b `b_never_exchanged_no_phone` | …1566 | no_active_exchange | succeeded | 1/1/0/0 | 0 | W1-02, no PL |
| c `c_booked_unused` | …1561 (1 × status 2) | points_booked | succeeded | 1/1/1/1 | 2 | PL2.2, assignee null |
| e `e_two_active_records` | …1563 (2 × status 2; the ledger even has a refund line of the order) | points_booked | succeeded | 1/1/1/1 | 2 | PL2.2 |
| f `f_used_record` | …1567 (1 × status 1) | exchange_other | succeeded | 1/1/1/1 | 2 | no PL |
| g `g_booked_status5_empty_ledger` | …1565 (1 × status 5, empty ledger) | points_booked | succeeded | 1/1/1/1 | **1** | PL2.2 |
| h `h_no_phone_booked` | …1568 (booked, no phone) | points_booked | **degraded** (ledger reason) | 1/1/1/0 | 1 | PL2.2 |
| i `i_no_monitor` | …1561, ticket without Monitor | — | degraded "chưa có Monitor" | 0/0/0/0 | 0 | none (s04e skipped) |
| k `k_order_not_found` | …1569 `{}` | order_not_found | succeeded | 1/0/0/0 | 0 | W1-02 |
| `typed_phone_booked` | …1568 + `090****171` | points_booked | succeeded | 1/1/0/1 | 2 | PL2.2 |
| `manual_pl_wins_on_points_booked` | …1561 + pl PL2.1 | points_booked | succeeded | 1/1/1/1 | 2 | PL2.1 |

Pinned per case: run status / error, 0 writes, every call count, decision facts + reason, conclusion pl/assignee,
full ticket note, hand-off pl/assignee, evidence refs, order facts, exchange facts + sentence, exchange image frame
(columns, rows, `09:06` = 02:06Z in Asia/Ho_Chi_Minh), ledger sentence + image frame, skipped steps.

## Gate outputs (2026-11-14, `.venv` of the main checkout)

```
golden wf_ams_inc_15_2.jsonl        rc 0 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_inc_15_2_broken.jsonl rc 1 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 0.9423, "decision_strict": 0.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_inc_15_1.jsonl (14 cases) rc 0 {… "decision_strict": 1.0 …}; wf_ams_inc_15_1_broken rc 1
regenerate twice (bindings, draft, authoring, finished): md5sum -c → 4 × OK; finish_w2: "file identical: True"
pack_lint packs/*.json: branch 2 findings = base 2 (ams-log-trace [rai], ams-w1 [handoff] s07c_action) → 0 new; W2 alone OK (0 findings)
check_pack_versions --base <merge-base 5636dab0> W2: rc 0 (5 #2068 warnings: other readers of ams_w2_conclusions not bumped, rows unchanged)
check_pack_versions --base origin/ci W2: rc 0 (same warnings)
pytest --noconftest -o addopts='' -n 8 on test_s3_w2_pack, test_s3_w2_golden, test_ams_2065_inc151_monitor_sso,
  test_s3_w2_inc151_evidence_images, test_check_pack_versions, test_mcp_tool_contracts_doc, test_mcp_mock_catalog,
  test_mcp_conformance_checker, test_s3_w2_inc031_pack (+ test_ams_2055_inc152_aegis on the branch):
  branch 2 failed / 633 passed / 1 skipped / 2 errors · base worktree at merge-base 2 failed / 621 passed / 1 skipped / 2 errors
  failing lists IDENTICAL: test_mcp_tool_contracts_doc::…committed_file_is_current, test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay
  (shop_value drift), + 2 PG errors (install/publish tests). The base worktree was removed afterwards.
test_ams_2055_inc152_aegis.py: 9 passed
ruff (3 changed test files): All checks passed · test LOC: new 256, test_s3_w2_pack 800 (= budget)
scripts/secret-scan.sh on the 17 stage-2 files: BLOCK=0 WARN=0 INFO=0 CLEAN
```
The EKS pytest Job was not run (ECR permission, a known issue).

## Autonomous decisions

1. **Exchange steps are `s02b` facts → `s02c` rows → `s02d` image**, not `s02b` rows → `s02c` image as the brief said.
   - The #2047 run-zone time needs a column declared `ISO8601`. A record list nested in one row cannot be declared.
   - So class + totals are computed once in `s02b`, a one-row step over the raw `items`.
   - `s02c` turns `erows` into a table for the time column.
   - A first attempt fed `${s02c.rows_derived}` back into a one-row step. That gets the table handle (a 4-key object), not a list, and silently counted 4. Caught by the golden; the design was changed.
2. **The class lists are step data in `s02b`'s input row** (`booked_status`, `used_status`), not `params`. `column_derive` has no free params; extra params would fail the "optional params only" draft test.
   - The test proves the data drives the class: changing the lists changes the class.
   - The golden goes red when `booked_status` is emptied.
   - `isDeleted == true` ⇒ `other`. The 3 Canceled ⇒ `other`. The brief has no cancelled class: the upstream never returns cancelled records (AD-1).
3. **Empty exchange list ⇒ no exchange image**, matching spec §Verification row b (0 images). The ticket note says "không còn voucher đổi điểm nào đang giữ điểm …". No placeholder image row.
4. **Ledger image steps are guarded on a non-empty ledger (`ROWS`).**
   - An empty ledger made `s03d` fail: `transactionDate` is absent after unnesting `[]`.
   - **INC-15.1 1.4.2 has the same latent bug**: an empty ledger fails its run. That needs a follow-up issue (`kind::bug`, area worker); this stage did not change 15.1.
   - Case g (…1565, whose stage-1 ledger is empty) therefore has 1 image, not the spec's 2.
5. **Server strategies on the 4 lc-* servers INC-15.2 calls.** It does not call `lc-voucher-read`, so the brief's "all 5" means 4 servers + jira (owner).
6. **`outbound-fsell` is dropped from the draft and finished servers.** INC-15.2 was its only reader, as a full generator run would also do. `library-outbound-fsell` stays in `LIBRARIES`.
7. **Order-not-found case uses `{}`** (aegis `x-aegis-empty-json`, new mock `…1569`). A real unknown RSA order is the 403 tool error (`…1509`), which fails the run loudly, as in 15.1. That path has no golden case.
8. **Cancel time stays in the 15.1 text format with " UTC"** (header info "Thời gian huỷ" and the note). Only the exchange image and ledger times are converted to the run zone. This is the same open follow-up as 15.1 #2047.
9. **Step id `s02a_get_loyalty_exchanges_by_order_code`** is the generator's id. The spec table says `s02a_get_loyalty_exchanges`.
10. **No `name` override** ("INC-15.2 - …", like 15.1 1.3.3): not asked for; the workbook name stays.

## Open points

- **T-2 (real call):** check the real answers against these assumptions:
  - `creationTime` form (Z / offset / naive — naive is read as UTC)
  - `status` as an integer
  - an unknown order answers `items []`, not an error
  - A0
- If the real call shows records with `isDeleted` true or status 3, they classify as `other` ⇒ `exchange_other` when no booked record remains.
- **T-8 (E2E):**
  - Factory admin re-binds the Jira credential for `s00a_jira_get_issue × jira` on the `wf_ams_inc_15_2` instance.
  - Publish INC-15.2 2.0.0 and W1-01 1.31.2 (stage 1 W1).
  - Expected run: TADS ticket [AI TEST] with order …204044 and Monitor hongvtx ⇒ `points_booked`, W1-02 sets PL2.2, 1–2 images + comment.
  - W1-02's note still says "chưa có cấu hình PL/Epic" on Bước 8 hand-overs (15.1 observation, unchanged).
- Spec edits for the orchestrator:
  - §Design step table: ids/steps above (s02b facts / s02c rows / s02d image)
  - R-5 image columns: Lớp instead of "Đã huỷ?"
  - Verification g: 1 image (empty ledger)
  - §Tasks T-4/T-6: ✅ offline
- `test_s3_w2_pack.py` is at the 800 LOC budget, and so is `test_s3_w2_golden.py`. New W2 tests go in their own file.

## Rebase onto origin/ci f6b57976 (2026-11-14, no commit, no stash)

The branch base is now `origin/ci` `f6b57976`, the INC-03.2 merge (#2064). HEAD was moved with `git reset --keep origin/ci`. Before that, the 5 files touched on both sides were reset to the old base. A backup of every changed or untracked file is in `/tmp/claude-1001/-home-hungnt49-agentos/cee46802-53ba-417a-8510-78ce0a685284/scratchpad/rebase152/`: `ours.tar`, `ours.diff`, and the `test_s3_w2_pack.diff` hunks. `git diff origin/ci --stat` now shows only this branch's work.

**Files touched on both sides, and how each was redone on top of origin/ci:**
- W2 draft, authoring and finished pack — regenerated:
  - `splice152` → `overlay152` → `finish_w2 --write` → `fix152` → `mkgold152 build` and `broken`.
  - The bindings were not touched upstream, so they are kept as they were.
  - The golden file came out **byte-identical** to the pre-rebase one.
  - Only `wf_ams_inc_15_2` differs from origin/ci; the other pack-level changes are `_comment`, `mcp_servers` and `tables`.
- `lc-rsa-order-read.json` — origin/ci version, plus the 9 added order codes (…1561–…1569, none overlapping upstream) and the 2 comment lines.
- `test_s3_w2_pack.py` — the 4 hunks were re-applied. The table-version hunk was resolved by hand (see below). The file is still 800 LOC.

**`ams_w2_conclusions` is now 1.7.0 → 1.8.0.** INC-03.2 had already used 1.7.0 for its own rows. The INC-15.2 row is unchanged. Version pins moved to 1.8.0 in:
- the overlay and the `_comment` line
- `test_ams_2055_inc152_aegis.py`
- `test_s3_w2_pack.py`
- `test_s3_w2_inc032_pack.py` (upstream file, 1 line)

**Other test edits:**
- `test_ams_2065…`: INC-03.2 now also uses `item_actor_sso` (`lc-payment-read`, `lc-rsa-order-read`, `lc-voucher-read`). It is added to the "only these workflows" list. This test was **red on clean origin/ci** and is green on the branch.
- `test_lc_loyalty_exchange_library_defs.py` (stage 1): this test pinned the mock to exactly the 6 stage-1 codes. It now also accepts the 2 stage-2 ADD cases (…1567, …1568).

**Stage-1 files:** none were touched by origin/ci. W1-01 (1.31.2) and `ams_use_case_fields` (1.5.0) stay as they were; upstream did not bump either.

**Gates re-run on the new base:**
```
golden 15_2 rc 0 (strict 1.0) · 15_2_broken rc 1 · 15_1 (14 cases) rc 0 · 15_1_broken rc 1
golden 03_2: passes through test_s3_w2_golden, which uses its doubles (green on the branch). The bare runner without doubles gives rc 1 on origin/ci too.
regenerate twice: draft / authoring / finished md5 identical; finish_w2 on clean origin/ci "file identical: True"; generator reproduces 15_1 draft steps exactly
docs/integrations regenerated twice, same md5 (601d05a7…, 745a65ba…, 8877fd59…)
pack_lint packs/*.json: 2 findings = baseline (ams-log-trace rai, W1 s07c_action) → 0 new
check_pack_versions --base origin/ci (W2, W1, library-lc): rc 0
pytest --noconftest -n 8, 14 files (W2 pack/golden/inc031/inc032/inc151 images, 2065, check_pack_versions, contracts doc,
  mock catalog/conformance, s1_w1, 2054 followups, lc library defs ×2) + the 2 new files:
  branch 4 failed / 2 errors: test_s1_w1_pack ×3 (golden w1_03, rai lint, generator structure), test_s3_w2_pack::finished_is_draft_plus_overlay (shop_value drift), 2 PG errors
  clean origin/ci worktree (removed afterwards): 6 failed / 2 errors, the same list plus test_ams_2065::…only_in_inc_15_1 and test_mcp_tool_contracts_doc::…current
  ⇒ branch failing list ⊂ origin/ci list (2 fewer reds)
ruff on the changed test files: clean · secret-scan on every branch file: CLEAN, except a BLOCK in docs/_handoff/ams-inc-15-2-aegis.md:18 (see below)
```

**For the orchestrator (not my file):** `scripts/secret-scan.sh` BLOCKs `docs/_handoff/ams-inc-15-2-aegis.md:18`. The rule `pii-vn-phone` matches inside the 23-digit real CI order code `…640921`. Line 17 has another real one, `…204044`, which does not trigger the rule. These are real CI test data, and P7 keeps them out of the repo. Mask them (for example `…204044` / `…640921`) before the commit.

## Rebase onto origin/ci (2026-11-15)

origin/ci moved again (SR-22.3 #2077, SR-23.x #2083/#2084, INC-11.1 #2091 took the numbers this branch used). Every
version is re-bumped above ci: `ams_w2_conclusions` 1.9.0 → **1.10.0**, `ams_use_case_fields` 1.7.0 → **1.8.0**,
`wf_ams_w1_01` 1.33.3 → **1.33.4**, library-lc 1.3.0 → **1.4.0** (the loyalty-exchange definition appended after the
invoice one). W2 regenerated with the same scripts (bind152 → splice152 → overlay152 → finish_w2: only
`wf_ams_inc_15_2`, `_comment`, `mcp_servers`, `tables` differ from ci); `docs/integrations` regenerated (twice, same md5).
Gates: golden 15_2 rc 0 strict 1.0 · broken rc 1 · 15_1 rc 0 (14) · check_pack_versions rc 0 (9 #2068 warnings, no
block) · pack_lint 0 new · offline pytest failing list ⊂ clean origin/ci list (ci 6 failed / 2 errors; branch 5 / 2 —
`test_ams_2065…only_in_inc_15_1` now lists INC-11.1 and SR-22.3 too).
