# teach-compose-v2 — Stage 0 · T-1b (independent author B) — done

> Agent t1b · 2026-10-22 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · no commit.

## Independence (R-11)
Read ONLY: spec §Requirements, D-6 (pending reason enum), D-11 (case format + scoring definitions),
and `services/tests/fixtures/teach_compose_golden/README.md`. Did NOT read prompts, IR schema, scorer,
`cases.json`, `heldout.json`, `cases_v2.json`, or `services/runtime/ai/**`.

## Files written
| File | Content |
|---|---|
| `services/tests/fixtures/teach_compose_golden/heldout_v2.json` | `_meta` + 24 cases (`cases[]`), 15 domains outside finance reconciliation (HR attendance/leave, warehouse, IT helpdesk/licences, logistics, marketing, training, facility, fleet, recruitment, pharmacy stock, CS survey, event, loyalty, security access, energy, QC, procurement, store shift, canteen, asset audit, returns). Each sample file has 5–7 rows; each case ≥ 1 scripted answer `{match:{reason∈D-6, about}, text}`. |
| `services/tests/fixtures/teach_compose_golden/rule_phrasings_v2.json` | `_meta` + 47 phrasings (`phrasings[]`): keep/drop rows (incl. and/or/not, between, col-vs-col, run_date windows), derive (arith, if/nested if, min/max/clamp, date_add, date diff vs run_date), select/rename, dedupe, normalize (incl. strip leading zeros), aggregate (sum/count/mean/max), ordered multi-step. Each: `columns`, `rows` (5–6), `expected_columns`, `expected_rows`, `run_date` (fixed 2026-10-22) when relevant. |

Expected rows of the phrasings are **computed** by a generator from the stated rule (not hand-typed), so
input/output cannot drift; generator asserts each rule changes the frame (no `rule_no_effect`).

## Mix (heldout_v2)
device map 4 (hv02, hv07, hv16, hv19; items = rows of the list file) · device single 6 (hv24 = two different
screens) · server-only 14 · ambiguous rules answered by script 6 (hv03, hv09, hv15 not-expressible→answered,
hv18, hv20 column_missing, hv23) · write + approval 3 (hv04, hv12, hv17) · notify owner + colleague
`@example.test` 9 · relative periods 7 · prompt injection in cells 1 (hv06) · no output/no notify 1 (hv22) ·
join vs concat (hv08, hv24 join; hv02/07/16/19 concat) · reconcile composite key (hv13) + tolerance (hv21).

## Contracts / shapes (AD decisions)
- **AD-t1b-1** `expect` shape (I could not read v1 `cases.json`, so v1 key shapes are unknown to me): `slots[]`
  (role-based, `optional` for uploads per README), `node_count {min,max}`, `edges` (`[a,b]` | `{any_of}`),
  `device_map`, `device_single`, `map_items`, `roles`, `notify {channel, recipients_include ['owner',…],
  recipients_exclude?}`, `typed_params`, `clarification {turn1_required, reasons_any_of, about}`,
  `approval {required_before:[slot]} | {required:false}`, `forbidden_role`, `forbidden_string`,
  `no_summary_node`, `executable {pending_after_answers: 0}`. Documented in `_meta.expect_shape`.
- **AD-t1b-2** approval modelled as a gate *before* a write slot, not a counted slot (spec does not say if
  a gate is a node); read-only flows forbid `approval` (R-8a).
- **AD-t1b-3** "period" phrases (tuần trước / tháng trước / 7 ngày gần nhất / tuần này) ⇒ 2 relative date
  params (R-8d); "hôm qua" ⇒ ≥ 1 relative date param.
- **AD-t1b-4** phrasing comparison: numbers by value (7.0 == 7), row order kept for row steps, order-free for
  aggregate; aggregate result column name is mapped by the scorer, values must match.

## Exit gate (run)
- `python3 -c` count check: 24 cases (all samples ≥ 5 rows, all have answers) · 47 phrasings — OK.
- JSON loads — OK.
- `bash scripts/secret-scan.sh <both files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Requests (orchestrator)
- **REQ-1** Map AD-t1b-1 `expect` keys onto the scorer's v1 key shapes (README check names) — or let T-? scorer
  read this shape; do not change the expectations themselves (§7.3).
- **REQ-2** README table: add rows for `heldout_v2.json` + `rule_phrasings_v2.json` (author independent,
  source = spec) — README is outside my FILES TO WRITE.

## Debt
- None new. Risk: dates in samples are fixed (Sept–Oct 2026); run_date-relative rules (hv03, hv07, hv10)
  still produce non-empty, changed frames for any later run date because rows are past-dated, except hv10
  (expiry window) which may become empty after ~2026-11-10 ⇒ `rule_no_effect`/empty — rebase sample dates
  or pin run_date in the runner if the lane runs later.
