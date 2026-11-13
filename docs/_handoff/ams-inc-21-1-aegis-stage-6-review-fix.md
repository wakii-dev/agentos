# ams-inc-21-1-aegis — Stage 6: senior review pass 1 fixes

> Spec `docs/specs/ams-inc-21-1-aegis.html` (Reviewer Log "Pass 1 — 2026-11-13", AD-7…AD-14) · reads
> `ams-inc-21-1-aegis-stage-5-done.md` · issue #2051 · base commit `2cf4991f`. Nothing committed, pushed or deployed.

Every fix is step DATA in the authoring overlay (P1.2, no per-case Python). The finished pack is the ONE finish
path (`_dwf_finish_support.finished_text`) with `wf_ams_inc_21_1` spliced in (same method as stage 4; the
other W2 workflows / `pack_version` keep their pre-existing drift — identical before and after this change).
Draft unchanged (the only new author key is `title`, allowed by `AUTHOR_KEYS`).

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` | `wf_ams_inc_21_1` 1.0.0 → **1.1.0**; step data below |
| `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` | finished `wf_ams_inc_21_1` = finish output (splice) |
| `services/tests/test_s3_w2_inc211.py` | version pin 1.1.0; +5 tests (15 → 20) |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_21_1.jsonl` | header comment v1.1.0; 5 cases' pins (need_info reason text ×4, SKU order in `two_skus_worst_conclusion_wins`) |
| `docs/specs/ams-inc-21-1-aegis.html` | Changelog; facts / decision table rows; AD-7…AD-14; T-9 🔄; Reviewer Log Pass 1 |
| `docs/_handoff/ams-inc-21-1-aegis-stage-6-review-fix.md` | this file |

Tables (`ams_w2_conclusions`), libraries, draft, `_broken` golden: unchanged.

## Per finding (G4.3: reproduced first with `_derive` on the shipped step params, then fixed, then reverted to prove red)

| # | Sev | Reproduced (before) | Fix (step data) | Test (red when the fix is reverted) |
|---|---|---|---|---|
| F1 | P1 | "…thông tin không có trên màn In Bom" / "thông tin trắng" ⇒ `print_symptom` 1 | `s00c_ticket_fields.print_pattern` = `(?i)(?<![\wÀ-ỹ])(in ra\|in)\s*(nhưng\s*)?(không có\|không ra\|trắng\|rỗng)\|không ra file` — engine is Python `re` (`expr_text._regex_match`), fixed-width lookbehind OK | `test_print_symptom_needs_the_word_in_not_the_tail_of_thong_tin` ("thông tin …" ⇒ 0; "in ra trắng", "In ra không có", "bấm in nhưng không ra", "in trắng" ⇒ 1) |
| F2 | P2 | "Shop 99901 kho 99901010 … SKU 99000101" ⇒ skus `[99901010, 99000101]` | `skus` (text path only) drops 8-digit numbers matching `'^' + shop`; typed SKUs untouched | `test_a_warehouse_code_of_the_shop_is_not_read_as_a_sku` |
| F3 | P2 | PIM item with only level-2 category ⇒ `required_whs` 99901010, `need_info` 0 | new `industry_known`; `need_info` also when `lookup_ok and pim_found and not industry_known`; `missing_info` "mã sản phẩm X: PIM chưa có ngành hàng (cấp 1) nên chưa biết kho cần xét 010 / 060 …"; `need_info` rule reason names the case. Decision-table flags unchanged ⇒ 176-combination exclusivity test unchanged and green | `test_a_pim_sku_without_an_industry_asks_the_requester` (facts + decision ⇒ `need_info`) |
| F4 | P2 | deviations only in stage-5 handoff | spec AD-7 (no `data_age_hours`, VN time shown), AD-8 (no-token = pack test), AD-9 (W1 exclusion on title+description+attachment text), AD-10 (no Monitor ⇒ W1-02 first), AD-11 (`ams_team_pic` unchanged) — all marked **CHỜ B KÝ**; AD-12…AD-14 record F1/F2/F3/F7/F8; facts row `data_age_hours` → `last_modified_text` | — |
| F5 | P3 | boom item present, `totalCount` 0/absent ⇒ `in_boom` 0 | `in_boom` = `totalCount > 0 or boom_item != None` | `test_a_boom_item_counts_as_in_boom_even_without_total_count` |
| F6 | P3 | price ≤ 0 + unexplained `BoomCauHinh` ⇒ reply silent about it | `price_not_positive` reply appends "Ngoài ra còn thiếu mẫu <unexplained_text> …" when `unexplained_count > 0` | `test_the_price_reply_names_the_groups_the_price_does_not_explain` |
| F7 | P3 | `s05d_sku_lines` read `s05b_conclusion.rows_mapped` (unsorted) | reads `${s05c_conclusion_order.rows_sorted}` | golden `two_skus_worst_conclusion_wins` (note / result order) + input assert in the F6 test |
| F8 | P3 | 8-digit SKU assumption undocumented | `s00c_ticket_fields.title` states it (overlay `title`) | — |

Red-on-revert run: HEAD's two pack files restored temporarily (copied back after) ⇒ `test_s3_w2_inc211.py` 6 failed
(the 5 new tests + the 1.1.0 version pin), 14 passed.

## Gate outputs

```
pack_lint W2                                   OK (0 finding(s)), rc 0
check_pack_versions.py --base origin/ci        rc 0   (also --base HEAD rc 0)
golden wf_ams_inc_21_1.jsonl                   rc 0 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_inc_21_1_broken.jsonl            rc 1 {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 0.9608, "decision_strict": 0.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
secret-scan.sh (changed files)                 BLOCK=0 WARN=0 INFO=0 CLEAN
ruff check test_s3_w2_inc211.py                All checks passed
```
Before the golden pins were updated the new pack scored `decision_strict` 0.7059 (5 cases: exactly the intended
reason-text and SKU-order changes, nothing else). Golden runner = `run_golden(..., compile_workflows(load_pack_file(W2), "fptshop"), tenant="fptshop")` (as `test_s3_w2_golden._run`).

EKS (`scripts/test-eks.sh services/tests/test_s3_w2_inc211.py services/tests/test_s3_w2_golden.py
services/tests/test_s3_w2_pack.py -n 4 -ra`, run `tmp/test-eks/20261113-132717-1638092/`):
**2 failed, 115 passed, 1 skipped** — test_s3_w2_inc211 20/20 passed, test_s3_w2_golden 64/64 passed (INC-21.1
golden + broken included). The 2 failures are both in test_s3_w2_pack
(`test_the_finished_pack_is_the_draft_plus_the_overlay`, `test_installs_per_workflow_tenant_and_publishes_only_once_bound`).
They are the same 2 test_s3_w2_pack failures as the stage-5 branch run `20261113-110036-1552139` (both pre-existing
on origin/ci per stage 5), so this change adds no new failure there.

## Not done / open

- AD-7…AD-11 wait for B's sign-off.
- `test_s3_w2_pack.py::test_the_finished_pack_is_the_draft_plus_the_overlay` is red before and after this change
  (pre-existing drift of other W2 workflows: `shop_value` hand-off input, `pack_version`); `wf_ams_inc_21_1` itself
  equals the finish output. Not chased (orchestrator checks origin/ci).
- Issue #2051 not synced; T-5…T-8 unchanged.
