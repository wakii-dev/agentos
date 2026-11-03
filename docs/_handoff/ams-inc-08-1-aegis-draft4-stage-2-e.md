# ams-inc-08-1-aegis draft 4 — Stage 2 (e): INC-08.1 explicit result (T-11 library part, T-12)

> Spec `docs/specs/ams-inc-08-1-aegis.html` draft 4 (R-8, R-9, OQ-10/11/12, AD-16…AD-21) · reads
> `-draft4-stage-1-done.md` (+ `-b`, `-c`, `-d`) and `ams-inc-08-1-aegis-ict-stage-2-done.md` (pipeline).
> Worktree `tmp/wt-1790`. Nothing committed, pushed or stashed. No kubectl / docker / DB.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-table.json` | 1.10.0 → **1.11.0**; new `table_totals@1.0.0` "Tổng của bảng" (transform, one `aggregate` op, `group_by: []`, param `aggregations`, output `totals`, key `transform:tổng của bảng`); `_comment` line. |
| `services/runtime/workforce_seed/packs/trials/library-table.json` | contract case `table_totals@1.0.0` (a null summed = skipped, counted cells = 2) + a refuse case. |
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-08.1#1` only: `after` on `ict-order-read.getOrderByOrderCode` grows from 1 to 6 parts; note updated. |
| `packs/drafts/ams-w2-…json` | rows #1 regenerated through `_pack_from_template_build._steps` (real library/config/binding, scratch `sim.py`), spliced; `s03a_detect.depends_on` → `s01g_reconcile_summary`. |
| `packs/authoring/ams-w2-…json` | INC-08.1 overlay (below), version 1.3.0, data_purpose, `result_steps`, `_comment` line. |
| `packs/ams-w2-…json` | finished with `_dwf_finish_support._finished()` (W2 file only written). |
| `scripts/_pack_from_template_finish.py` | **outside the brief's list, required**: authored keys `result_steps` (workflow → `definition`) and step `title`; finish refused both before (AD-E8). 424 LOC. |
| golden `wf_ams_inc_08_1{,_broken}.jsonl` | 8 cases on 0801–0808; broken = 0808 expected paid with 1 290 000 counted as paid. |
| `services/tests/test_s3_w2_pack.py` | steps/refs/version/title; guards skip every later step; no-OMS test; exclusive-rules grid; null-paid test; gateway-only reconcile test; result_steps test. |
| `services/tests/test_s3_w2_golden.py` | 0801–0808 table; red-on-revert (num() wrap, reconcile removed); 0806-as-paid gate; ticket_note + result tables. |
| `services/tests/test_s2b_library_defs.py` | 2 `table_totals` tests; its stale `1.9.0` pin → `1.11.0`. |
| `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` | only the rows INC-08.1 changes (refs table, W2 + total step counts); rest of the report is stale on `origin/ci`. |
| `docs/integrations/mcp-tool-contracts.html` | regenerated (2 runs, md5 `683ee514…`); requirements html/xlsx unchanged by this stage. Also carries W1 drift from the parallel stage-2 F agent. |

## INC-08.1 v1.3.0 — final steps (ONE MCP call; all deterministic)

| Step | Skill | Inputs / params | Guard / degrade |
|---|---|---|---|
| `s01a_get_order_by_order_code` | `mcp_ict_order_read_get_order_by_order_code@1.1.0` (generator pick) | `order_code`; title "Tra RSA ICT: …(1.1)" (overlay) | — |
| `s01b_payment_summary` | `rule_check_summary@1.1.0` | unchanged | unchanged (no order / no payment cases) |
| `s01c_payment_rows` | `column_derive@1.0.1` | rows=`payments`; `paid_amount = total - remainingAmount` (no num()); `methods_text` = join_text names ' + '; `paid_dates`, `partner_txn` from `details` (map_value); `request_codes`; `online_status`/`online_partner` = `map_value('x', col)`; `paid_flag`; `remaining_unknown` | `s01b….verdict.total` |
| `s01d_payment_table` | `template_columns_select@1.0.1` | 11 columns → Mã thanh toán, Phương thức, Số tiền, Đã thu, Số đã thu, Còn phải thu, Ngày thu, Mã giao dịch đối tác, Mã yêu cầu thanh toán, Trạng thái online, Đối tác | same |
| `s01e_payment_totals` | `table_totals@1.0.0` | rows=s01c; Tổng số mã (count), Số mã đã thu, Tổng đã thu, Tổng còn thiếu, Số mã chưa có số còn phải thu (sum) | same |
| `s01f_oms_reconcile` | `keyed_reconcile@1.0.0` | left=`payments`, right=`omsPayments`, keys [paymentCode], compare [total], tol 0 | `… and s01a.omsPayments.0`; degrade "RSA ICT chưa trả … omsPayments — chưa đối chiếu … nên chưa kết luận", unless `not s01b….verdict.total` |
| `s01g_reconcile_summary` | `rule_check_summary@1.1.0` | facts=`reconciled`; oms_mismatch_row (`_match != match`), amount_mismatch_row, oms_only_row (missing_left), gateway_only_row (missing_right) | `s01f….reconciled.0` |
| `s03a_detect` | `rule_table_decision@1.1.0` | facts + paid_total, owing_total, unknown_remaining, mismatch, amount_mismatch, oms_only, gateway_only; rules `oms_gateway_mismatch` (mismatch>0) · `paid` · `partly_paid` · `not_paid` (each + `mismatch == 0`) | `s01g….verdict.total` |
| `s03b_handoff` | `workflow_handoff@1.0.0` → wf_ams_w1_02 | + `ticket_note` (embedded-template paragraph from the s03a row) | unchanged guard; reason reworded |

`result_steps: [s03a_detect, s01e_payment_totals, s01d_payment_table, s01f_oms_reconcile]`.

## Golden (fptshop, FADS-9202, pl ICT1) — observed = pinned

| Case | Code | Conclusion | Σ đã thu / Σ còn thiếu / chưa rõ | Reconcile |
|---|---|---|---|---|
| all_payments_paid | 0801 | paid | 2 390 000 / 0 / 0 | match |
| no_payment_paid | 0802 | not_paid | 0 / 3 120 000 / 0 | match |
| deposit_paid_final_owing | 0805 | partly_paid | 1 000 000 / 4 990 000 / 0 | match ×2 |
| oms_amount_differs_from_gateway | 0806 | oms_gateway_mismatch | 2 590 000 / 0 / 0 | mismatch 2 590 000 ≠ 2 500 000 |
| code_only_in_oms | 0807 | oms_gateway_mismatch | 1 500 000 / 0 / 0 | PAY-MOCK-0807X missing_left (500 000) |
| remaining_unknown_never_counted_paid | 0808 | not_paid | 0 / 0 / **1**; table Số đã thu = Còn phải thu = null | match |
| no_order_degrades / no_payments_degrades | 0803 / 0804 | — | s01b…s03b all skipped, run degraded with the reason | — |

ticket_note 0806: "Đơn ICT-MOCK-0806 (RSA ICT) — kết luận oms_gateway_mismatch: … Thanh toán: 1 mã, 1 mã đã thu; tổng đã thu 2590000 đ, tổng còn thiếu 0 đ (0 mã chưa có số còn phải thu, không tính vào tổng). OMS ↔ cổng thanh toán: 1 mã lệch (1 lệch số tiền, 0 chỉ có ở OMS, 0 chỉ có ở cổng thanh toán)."

## Gate outputs

- Golden (`run_golden`, fake engine, tenant fptshop): `wf_ams_inc_08_1 exit 0 {decision_strict 1.0, evidence_rate 1.0, pii_hits 0, unapproved_writes 0}` · `_broken exit 1 decision_strict 0.0 failed ['broken_unknown_remaining_as_paid']`.
- `scripts/pack_lint.py` W2 + library-table: `OK … (0 finding(s))` ×2, exit 0. Trial `table_totals` on its case: `True`.
- `pytest --noconftest -o addopts='' -q` test_s3_w2_pack, test_s3_w2_golden, test_s2b_library_defs, test_ict_sales_library_defs, test_run_result_tables, test_pack_result_refs: **115 passed, 1 skipped, 3 errors** (errors = `pg_store`/`pg_conn` fixtures: PG tests pending → MR pipeline / `scripts/test-eks.sh`).
- Wider set (+ dwf_pack_from_template, s1d_finish, wl_gen, s2a/dwf_s1 library defs, mcp docs, wf_readiness, s3i, project_role_groups): 451 passed, 7 failed, 8 PG errors. All 7 failures are red on an `origin/ci` git-archive too (no net-new): `test_fifteen_drafts_cover_every_template_row`, s1d_finish ×3 (W1 / W6 drift), wl_gen ×2 (INC-08.1#2 no_step list; comment_staleness 1.0.1 without 1.0.0), `test_project_role_groups` (pins library-table 1.9.0).
- `ruff check` (3 tests + finish.py): All checks passed. `secret-scan.sh` on the 13 files: CLEAN.
- `wf_readiness --workflow wf_ams_inc_08_1`: `0 missing · 4 unknown · 22 ok · exit 2` (unknowns = no endpoint export/DB).
- Canonical JSON vs `origin/ci`: `12/12 others byte-identical; differing: ['wf_ams_inc_08_1']`; pack-level diff `['_comment']`; servers unchanged.
- `_finished()` W2 == checked-in W2: True.

## Autonomous decisions (for the spec §Design)

- **E1 ids.** Steps are the generator's after-parts of the one MCP part (`s01c…s01g`), not the spec's `s01c/s01d/s02`: the binding `after` is the only generator path; row #2 is `no_step`. Table = 2 steps (derive + select: one skill, one job).
- **E2 absent fields.** Fields aegis may drop from every row (onlineStatus/Partner) read via `map_value('x', col)` ⇒ null, not a failure; isPayment/remainingAmount/total/paymentCode stay bare (s01b already fails loud without them).
- **E3 (proposed AD-22) null in totals.** `sum` skips null and an all-null sum is 0 ⇒ the totals row carries "Số mã chưa có số còn phải thu" (sum of a 0/1 flag) next to the sums; facts + ticket_note say it is not counted. No op change.
- **E4 mismatch count** = second `rule_check_summary` over `_match` (generic fold reuse).
- **E5 OQ-10.** Precedence by exclusive rules (`mismatch == 0` on the three isPayment rules): the detect op joins two firing ids into "a; b", rule order is not precedence.
- **E6 no omsPayments** ⇒ reconcile skipped with its own reason; count + conclusion skipped ⇒ no paid/not_paid without the OMS side. ⚠ Until aegis T-10 ships `omsPayments`, every real CI run degrades with no conclusion and no W1-02 hand-off. B should merge after T-10, or decide otherwise.
- **E7 ticket_note** is an embedded template in s03b `handoff_inputs` (deterministic, executor `_resolve_value`), not an s03c column_derive: the generator cannot place a step between s03a and s03b, and the overlay cannot add steps. Raw numbers ("2590000 đ").
- **E8 finish keys** `result_steps`, `title` (generic, authored values).
- **E9** library key needed: `load_library` skips keyless definitions, so `after` could not name `table_totals` without one.
- **E10** facts keep English snake_case names (as before); the totals/table columns are Vietnamese. The reconcile table shows payments fields incl. `methods` JSON (left = `payments`, as the brief asked).

## Not verified

PG tests; real aegis / EKS run (T-13); OMS-absent and gateway-only cases have no mock fixture (tools/mcp_mock off-limits) ⇒ guard-level and interpreter-level tests instead of golden cases.

## Fix P1 (orchestrator review, 2026-11-03) — supersedes E6

**Failure:** no OMS data skipped s03a + s03b ⇒ AMS lost the v1.2.0 paid/not_paid conclusion; `omsPayments: []`
was treated as "no data". **Root:** s01f guard `…omsPayments.0` (empty = absent) and s03a guarded on s01g; isPayment
rules required `mismatch == 0`, which a null never meets. **Why not caught:** no golden/test with OMS absent or empty.

**Fix (overlay only; generic, no per-order code):**
- s01f guard `s01b….verdict.total and s01a….omsPayments != None` ⇒ skipped ONLY when absent/null; reason
  "Chưa có dữ liệu ghi nhận OMS từ RSA ICT — chưa đối chiếu OMS ↔ cổng thanh toán cho đơn ${order_code} …".
  `[]` is reconciled (reconcile op already gives an empty side the key columns ⇒ every gateway code `missing_right`).
- s01g gains check `checked_row` (`_match` non-empty) ⇒ `by_check.checked_row` = codes reconciled; reasons_text never empty.
- s03a guard back to `s01b….verdict.total` (v1.2.0). Facts: `oms_checked = ${…checked_row || 0}` (codes reconciled;
  0 = not reconciled — AD-F1: a count, not a 1/0 flag, the summary has no constant; `> 0` / `== 0` in rules);
  mismatch facts `${…?}` ⇒ null when not reconciled (never a silent 0).
- Rules (AD-F2): 7 rows, exclusive by construction — `oms_gateway_mismatch` (oms_checked > 0, mismatch > 0) and two rows
  per isPayment conclusion with the SAME id (OR = rows of a rule table): reconciled (`oms_checked > 0`, `mismatch == 0`,
  "OMS khớp cổng thanh toán") / not reconciled (`oms_checked == 0`, reason says "chưa đối chiếu OMS …").
- Run level (AD-F3): the established `degrade_when_skipped` pattern (same as s03b without `pl`): the skipped s01f makes the
  run `degraded` with its reason in `run.error`, while s03a + s03b still run and succeed.
- ticket_note (AD-F4): OMS part = `${s01g….reasons_text || 'chưa đối chiếu OMS (RSA ICT chưa trả ghi nhận thanh toán OMS)'}`
  + counts with `|| 'chưa đối chiếu'` literals (embedded `||` resolves through `refs.maybe_literal`).

**Observed (mock-free engine double, synthetic order PAY-T-1 paid 700 000, pl ICT1):**
| omsPayments | run | conclusion · oms_checked · mismatch · gateway_only | s03b |
|---|---|---|---|
| absent / null | degraded, error "Chưa có dữ liệu ghi nhận OMS…" | paid · 0 · null · null | succeeded |
| `[]` | succeeded | oms_gateway_mismatch · 1 · 1 · 1 | succeeded |
| `[P1 700 000]` | succeeded | paid · 1 · 0 · 0 | succeeded |

**Tests (red on revert, checked by mutating the finished pack then restoring):** `test_s3_w2_golden.py`
`test_inc08_without_oms_data_still_concludes_and_hands_off[{}, null]` (s03a guard → s01g ⇒ 2 red) and
`test_inc08_empty_oms_payments_is_a_gateway_only_mismatch` (s01f guard → `.omsPayments.0` ⇒ red); rule grid now covers
oms_checked 0/1/2 × mismatch null/0/1/2; `test_s3_w2_pack` no-OMS guard test rewritten (absent/null skip, `[]` runs).
Golden 0801–0808 regenerated (decision rows + `oms_checked`, by_check + `checked_row`); conclusions/totals unchanged.

**Gates re-run:** golden exit 0 (strict 1.0) · `_broken` exit 1 (strict 0.0) · pack_lint W2 + library-table 0 findings ·
pytest W2/library set 118 passed, 1 skipped, 3 PG errors · wider set 310 passed, same 6 pre-existing reds (baseline) ·
canonical 12/12 other W2 workflows identical, servers unchanged · `_finished()` == checked-in True · ruff clean ·
secret-scan CLEAN · wf_readiness 0 missing · 4 unknown · 22 ok · mcp-tool-contracts.html unchanged (md5 683ee514…).
