# ams-log-trace-2123 — Stage 1 (SR-23.1 MR-A: the OMS is the main source, the order table in the answer) — MR opened

> Issue #2123 · branch `feat/2123-ams-log-trace-worker` (from origin/ci `782d9011`) · pack `ams-log-trace` wf 2.3.2 → **2.4.0**,
> `order_employee_steps` 1.0.0 → 1.1.0 · spec `ams-log-trace-worker` (bản 2.33, T-30). Owner decisions: D-2, D-9 (2026-11-15, `decisions-sr23-2026-11-15.md`);
> design: `design-sr231.md` §MR-A (A1, A2), (b), (g). Only `ams-log-trace.json`: W1 / W2 / library-* / aegis untouched (another worker is on W2).

## Design (≤10 lines)
1. **A1 (D-2).** The one declaration that degrades a log-trace run is `s04_identify.degrade_when_skipped` (skipped when the search found 0 log rows).
   `unless` gets `or s01q_oms_facts.rows_derived.0.read_ok == 1`: order read + 0 log rows ⇒ `succeeded` (the log's own conclusion — no action / expired /
   source unavailable — stays in the reply, unchanged); order NOT read + 0 log rows ⇒ still `degraded`; an unevaluable `read_ok` degrades too (tristate, R-18).
2. **A2 (B4 + D-9).** ONE derivation `s01q.order_rows` (state, creation time, the time of the step that stands in for «hoàn tất», commit time if any, cancel reason if any,
   creator, last editor; unread ⇒ one row with the reason) → `s01u1_order_rows` (table_unnest) → `s01u2_order_vn` (ISO-8601 → VN time) → `s01u_order_table`
   (template_columns_select, `result_steps` position 3). `s07d.order_head` is built from `s01u2_order_vn` (no second read of the snapshot fields).
3. **The step that stands for the finish is data.** New column `order_employee_steps.finish_substitute` (step 2 = «xác nhận thu tiền», others empty). The label is
   «Giờ hoàn tất (thay thế: giờ xác nhận thu tiền — OMS không lưu giờ hoàn tất)»; no such step on the order ⇒ «chưa có»; a chain with no such column value has no
   finish rows. The `orderStatus` 4 / [1, 6] enum is gone from `s07d` (design-sr231 gap (b)).
4. **One ISO-8601 check.** `s01q.iso_times` validates creation time, commit time and the finish-step time with the single regex that `created_at` already used;
   `created_at` reads it (test_ams_2102b pins its behaviour; unchanged and green).
5. **Golden.** `o3_no_action_in_log` drops `run.status` (see "Golden / lane note"); keeps conclusion + reply + `s04_identify: skipped`, adds `s01u_order_table: succeeded`.

## Items → where → evidence
| Item | Fix | Test (red when reverted) |
|---|---|---|
| A1 order read + 0 log rows | `s04_identify.degrade_when_skipped.unless` | `test_a_read_order_stands_for_the_missing_log_rows`, `test_o3_an_order_read_with_no_log_rows_is_a_succeeded_run…`, `test_live_mode_attaches_the_order_image_when_the_log_is_empty` |
| A1 fail-loud half | same declaration | `test_no_log_rows_and_no_order_read_still_degrade_the_run`, `test_an_unevaluable_oms_read_never_passes_as_read`, `test_an_order_the_oms_refused_with_no_log_rows_is_still_degraded` (full engine, OMS refused), scopes that never search ×4 |
| A2 order table | `s01q.order_rows`, `s01u1/s01u2/s01u_order_table`, `result_steps` | `test_the_order_rows_are_…`, `test_the_times_of_the_table_are_vietnam_time`, `test_the_order_table_is_a_result_step_fed_from_the_one_derivation`, `test_the_chat_gets_the_order_table_with_the_substitute_time_said_so`, golden `o3` (`s01u_order_table`) |
| A2 finish step = a column | `order_employee_steps.finish_substitute` | `test_the_step_that_stands_for_the_finish_is_a_column_of_the_steps_table` (moves it to step 3 in DATA), `test_a_chain_with_no_finish_step_has_no_finish_rows…` |
| A2 no step 2 ⇒ «chưa có» | `order_rows` fallback | `test_an_order_with_no_step_two_says_chua_co_for_the_finish_rows`, `test_an_online_order_without_step_two_says_chua_co_in_the_run` (0009: steps 1 + 5) |
| A2 header = the table rows | `s07d.order_head` from `s01u2_order_vn` | `test_the_image_header_is_the_rows_of_the_order_table`, `test_the_order_header_comes_from_the_snapshot…` (changed), `test_an_unread_order_header_is_still_the_reason…` |
| A2 no enum | `s07d` | `test_no_order_status_enum_decides_that_an_order_is_finished` |

Changed existing tests (pinned the old text / the old header / versions): `test_ams_log_trace_oms_steps` (table 1.1.0, `result_steps` first four, `_head` takes the order table),
`test_ams_log_trace_pack` (versions), `test_ams_2102_log_trace_followups` (H-4 header text; spilled-table board).

## Red / green (offline = `pytest --noconftest` per file, no PG; EKS = `scripts/test-eks.sh … -k 'log_trace or 2102' -n 8`)
- New tests on the clean-ci pack: 12 failed + 4 errors of 23 (the 7 that pass pin what A1 / A2 must NOT change: scopes that never search, the fail-loud half, the golden o3 shape).
- Head: the new file 23 passed; all 12 `test_ams_log_trace_*` / `test_ams_2102*` files green offline, same as clean ci (0 red on both).
- EKS: head 379 passed / 2 skipped / 0 failed; clean ci 356 passed / 2 skipped / 0 failed (+23 = the new file). Red lists identical (empty).
- Single-revert mutations of the head pack on a throwaway worktree (restored, `git status` clean): see the report `report-sr231-a.md`.

## Golden / lane note
`scripts/e2e/fixtures/pack_goldens.json` runs this golden on the CI lane WITHOUT a declared `ict-order-read` mock (a user-token server would skip the whole file without an
SSO persona). On that lane a synthetic code is no order of the real OMS and a persona without SSO is refused ⇒ `read_ok = 0` ⇒ o3 stays `degraded` there, and
`succeeded` offline where the fake engine answers the order. So a `run.status` in the golden would be red in one place or the other: the golden pins what holds in both
(conclusion, reply, `s04_identify` skipped, `s01u_order_table` runs) and the two statuses live in `test_ams_log_trace_order_first`. **Not run:** the pack_goldens lane itself.

## Not done, with the reason
- SR-23.1 in W2 / W1 (workflow `wf_ams_sr_23_1`, routes, keywords): MR-B, after the gapfix merge (T-6).
- D-9 for SR-23.2 / 23.3 («giờ cập nhật cơ cấu» → time + user of the promotion): MR-B (T-5). The wording of the finish row here is the one MR-B should copy.
- Payment time as its own value (`getOrderByOrderCode`, +1 read): still OQ-2102a; the table says plainly that the finish row is the payment-confirmation step's time.
- Real run on ci-agentos (an order with no step 2; the order table in the chat card): not run.
