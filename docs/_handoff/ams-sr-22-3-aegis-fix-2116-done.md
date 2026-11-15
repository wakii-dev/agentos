# ams-sr-22-3-aegis — fix #2116 done (SR-22.3 1.2.2, giờ VN)

> Spec `docs/specs/ams-sr-22-3-aegis.html` (Changelog #2116, AD-16, T-12) · issue #2116 · B 2026-11-15: "Sử dụng giờ VN".
> Worktree `tmp/wt-2116`, branch `fix/2116-ams-sr-22-3-aegis` (cut from origin/ci 69f47302, SR-22.3 1.2.1).
> Nothing committed, pushed or stashed. Pack data only — no runtime code.

## Fact the change rests on (Log Center CI 2026-11-15, given)

`getOrderHistory`, 7 days, 140 calls: RSA times (`createdDate`, `modifiedDate`, `commitTime`, `timeline[].originTime`,
`employees[].createdDate`) carry NO offset and are already Vietnam wall-clock time (read as UTC, half the orders were
"modified" after the log's own UTC timestamp of the read, by at most exactly 7.00 h). Shapes: `2026-11-13T10:05:23.123`,
`.12`, `.1234567`. `invoiceDate` is date-only. ⇒ an offset-less RSA time must never go through `dt_in_zone`.

## Display rule (s01b `pay_text`, `created_text`, `completed_text`, `commit_text`, `people_text`)

One regex `^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(:\d{2}(\.\d+)?)?(\+07:00)?$`:

| Source value | Shown |
|---|---|
| offset-less (any fraction) or `+07:00` | as is, `dd/MM/yyyy HH:mm` |
| `Z` / `+00:00` / any other offset / not ISO | **raw text, offset included** (no silent shift) |

**Recorded choice (Z ⇒ raw, not converted):** no clean primitive exists. These are texts in nested lists
(`employees`, `timeline`) or plain inputs; the expression language cannot turn a text into a moment (`coerce_scalar`
refuses text, `dt_of` takes literals only), and a column declared `ISO8601` normalises offset-less AND `Z` values both
as UTC, so it cannot tell the two apart (and an unreadable value would fail the whole step). Same conclusion as
`test_s3_w2_inc08_texts` documents. Real RSA never sent `Z` in the 140 calls, so this branch is defensive.
`invoiceDate` (`date_text`, date only) unchanged.

## Labels

- Ticket note: `Đơn <code> trên RSA (giờ VN): trạng thái …` (once per note).
- Evidence form rows: `Giờ tạo đơn (giờ VN)`, `Giờ hoàn tất (giờ VN)`, `Người theo bước (giờ VN)` (the last carries
  "lúc …" times). Every `' UTC'` suffix removed (no "UTC" left anywhere in `wf_ams_sr_22_3`, test).

## Before / after (golden)

| Case | Field | 1.2.1 | 1.2.2 |
|---|---|---|---|
| d (…2201, offset-less now) | created / commit / completed | `02/11/2026 02:05 UTC` / `02:10 UTC` / `03:00 UTC` | `02/11/2026 02:05` / `02/11/2026 02:10` / `02/11/2026 03:00` |
| d | note | `Đơn 9900…2201 trên RSA: trạng thái …, tạo lúc 02/11/2026 02:05 UTC …` | `Đơn 9900…2201 trên RSA (giờ VN): trạng thái …, tạo lúc 02/11/2026 02:05 …` |
| o (…2210) | people_text | `tạo đơn: NV-MOCK-2201 lúc 02/11/2026 02:05 UTC; …` | `tạo đơn: NV-MOCK-2201 lúc 02/11/2026 02:05; …` |
| p (…2211, keeps `Z`) | completed_text | `xác nhận thu tiền lúc 02/11/2026 02:45 UTC` | `xác nhận thu tiền lúc 2026-11-02T02:45:00Z` |
| p | form "Giờ tạo đơn (giờ VN)" | `02/11/2026 02:05 UTC` | `2026-11-02T02:05:00Z` |
| unit (real shapes) | created `2026-11-13T23:58:10.123`, timeline `2026-11-14T00:30:00.1234567`, commit `…23:59:00+07:00` | — | `13/11/2026 23:58`, `14/11/2026 00:30`, `13/11/2026 23:59` (no +7 h, no day roll) |

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` | `wf_ams_sr_22_3`: 5 s01b time expressions (rule above), `order_sentence` "(giờ VN)", s02e `form` 3 labels, version 1.2.1 → **1.2.2** |
| `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` | finished through the ONE finish path (`_dwf_finish_support.finished_text`), only `wf_ams_sr_22_3` spliced |
| `tools/mcp_mock/fixtures/lc-rsa-order-read.json` | SR-22.3 orders …2201…2206, …2208, …2210: `Z` dropped from every time (digits kept); …2211 keeps `Z`; + 1 `_comment` line. No other use case's case touched |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_22_3{,_broken}.jsonl` | same 19 cases / inputs; expectations regenerated; diff checked = only " UTC" removed, "(giờ VN)" labels, …2211 raw `Z` (script compares old→new with those three rewrites: all 19 + broken "only intended"); config `_comment` v1.2.2 + #2116 note |
| `services/tests/test_ams_2108_sr223_rev2.py` | + 3 tests (#2116), `ORDER_ROWS` labels, R-13 pins without UTC, `_order_facts(created=, commit=)` (281 LOC) |
| `services/tests/test_ams_2077_sr223_pack.py` | version pin 1.2.2; AD-8 pins without UTC |
| `docs/integrations/mcp-tool-contracts.html` | regenerated: only the #2110 SR-22.3 name (stale on origin/ci — fixes the baseline red `test_build_is_deterministic_and_committed_file_is_current`); fixture times are not in it |
| `docs/specs/ams-sr-22-3-aegis.html` | Changelog #2116, AD-16, T-12 (Reviewer Log untouched) |

Scratch (outside the repo, idempotent): `/tmp/sr2116/patch2116.py` (overlay) → `finish_w2.py` (finish path) →
`fixtures2116.py` → `golden2116.py write` (probe diff + write + run both).

## New tests (red on revert: finished W2 replaced by origin/ci's ⇒ all 3 FAILED, restored ⇒ pass)

- `test_2116_no_expression_or_output_of_sr223_says_utc` — no "UTC" in the workflow definition, nor in any golden case's note / image frame / s01b row.
- `test_2116_an_offset_less_rsa_time_is_vietnam_time_shown_unchanged` — real derive_column on s01b with the real RSA shapes (fractions 2/3/7, +07:00, 23:58 near midnight) ⇒ unchanged; note "trên RSA (giờ VN): " exactly once; form labels.
- `test_2116_an_offset_0_or_other_offset_time_is_shown_raw_never_shifted_silently` — `Z`, `+00:00`, `+08:00`, "hôm qua" ⇒ raw; golden …2211 raw on the form and in the note.

## Gates

```
golden wf_ams_sr_22_3.jsonl        rc 0 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_sr_22_3_broken.jsonl rc 1 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 0.9787, "decision_strict": 0.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
  (runner = run_golden(golden, out, compile_workflows(load_pack_file(W2), "long_chau"), tenant="long_chau"))
idempotent (whole chain run twice, md5): authoring 4d696ac7 · finished 5b10ffc1 · order fixture 402e5436 ·
  golden 2786018f · broken c935ea93 (identical both runs)
finished == finish output for SR-22.3: test_the_finished_workflow_is_the_draft_plus_the_overlay PASSED
check_pack_versions.py --base origin/ci <W2>: rc 0
pack_lint packs/*.json --json: branch 2 findings = origin/ci baseline 2 findings, same set (ams-log-trace rai,
  ams-w1 handoff shop_value) — 0 new, 0 gone
offline pytest (--noconftest -o addopts='' -n 8), 33 files (SR-22.3 ×4, test_ams_2082_item_errors, test_s3_w2_pack,
  test_s3_w2_golden, test_mcp_mock_* ×10, test_lc_* ×6, mcp contracts/requirements docs, check_pack_versions,
  dwf_pack_lint, pack_golden_lane, + every test file naming lc-rsa-order-read):
  branch   4 failed, 1259 passed, 11 skipped, 3 errors
  origin/ci worktree /tmp/wt-base-2116 (removed after): 5 failed, 1255 passed, 11 skipped, 3 errors
  branch list ⊂ baseline list (branch-only: none; baseline-only: test_mcp_tool_contracts_doc::
  test_build_is_deterministic_and_committed_file_is_current, fixed by the regenerated HTML). Common, pre-existing:
  test_lc_library_defs::test_every_canned_history_answer_carries_the_four_new_keys, test_mcp_requirements_doc::
  test_no_deferred_tool_is_asked_for, test_pack_golden_lane::test_inc08_plan_…, test_s3_w2_pack::
  test_the_finished_pack_is_the_draft_plus_the_overlay (shop_value), + 3 PG errors (need a DB)
ruff (2 test files): All checks passed
scripts/secret-scan.sh <8 touched files>: BLOCK=0 WARN=0 INFO=0 — CLEAN
```

## Not verified

- No EKS run (kubectl not installed): no CI E2E of 1.2.2, no PG pytest. The real-RSA shapes are covered by the unit
  test, not by a real call.
- No real `Z` RSA value has been seen; the raw-display branch is only exercised by the mock (…2211) and the unit test.

## Observations (not changed — out of scope)

- **INC-15.1** (`s03d_points_marks.date_text = dt_text(dt_in_zone(col['transactionDate'], run_zone), …)`, column
  declared `ISO8601`): correct only if loyalty sends offset-0 times. The mock sends `Z` everywhere; the real shape is
  not recorded anywhere in the repo (INC-15.1 T-8 "kiểm định dạng ngày RSA vs sổ điểm" and T-14 still ⬜, #2047 handoff
  "check on the first CI run"). If loyalty, like RSA, sends offset-less local time, the ledger is +7 h wrong. The same
  step also declares RSA `created` / `cancel_time` `ISO8601` and uses `cancel_time` as the nearest-row anchor against
  `transactionDate` — with RSA offset-less VN time vs a loyalty `Z` time the anchor is off by 7 h. Needs one real
  loyalty answer from Log Center.
- **SR-23.2** applies `dt_in_zone` to RSA `getOrderHistory` `created` / `commit` / `modified` and employees
  `createdDate` (`s01b_order_facts.*_vn`, `s01c_step_people.ts_vn`) — by the measurement above that is +7 h wrong.
  **SR-02.1** (`s01c_step_people` createdDate `ISO8601`) follows owner decision AD-S3-15 ("giờ ở api là timezone +0"),
  which contradicts this RSA measurement for RSA fields. Candidate issue for B.
