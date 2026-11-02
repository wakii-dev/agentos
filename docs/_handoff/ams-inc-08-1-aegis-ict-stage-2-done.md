# ams-inc-08-1-aegis (draft 3, ICT) — Stage 2 done (workflow: T-3 + T-4)

> Spec `docs/specs/ams-inc-08-1-aegis.html` (R-1, R-3, R-4) · orchestrator `docs/_handoff/ams-inc-08-1-aegis.md` ·
> reads `ams-inc-08-1-aegis-ict-stage-1-done.md` · issue #1718. Worktree `tmp/wt-1718`, branch
> `feat/1718-inc-08-1-aegis`. Nothing committed, pushed or stashed.
> Template: draft-2 `ams-inc-08-1-aegis-stage-2-done.md` (same mechanics, LC tools; superseded by this file).

## Files changed (stage 2)

| File | Change |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-08.1#1` → `{"ict-order-read": ["getOrderByOrderCode"]}` + `after` `rule_check_summary` (suffix `payment_summary`); note "RSA ICT (FPTShop), đội vận hành xác nhận 02/11 …". `INC-08.1#2` → `tools {}` + `no_step: true`, note "isPayment nằm trong payments[] của … (#1) — trùng lời gọi #1". `#3` untouched. See Decision 1. |
| `packs/drafts/ams-w2-order-payment-investigation.json` | rebuilt from the **`origin/ci` draft**: rows #1/#2 regenerated through `_steps` and spliced; `s03a_detect.depends_on` → `s01b_payment_summary`; `mcp_servers` + `ict-order-read` (union, sorted); `workflow_tenants.wf_ams_inc_08_1` stays `["fptshop"]`. No LC server left. |
| `packs/authoring/ams-w2-order-payment-investigation.json` | rebuilt from the `origin/ci` overlay: INC-08.1 steps (below), data_purpose (FPTShop/RSA ICT), version 1.2.0, intent examples = `origin/ci` (FPTShop). Pack `mcp_servers` overlay = only `ict-order-read` (aegis, `user`, mock base_url). One `_comment` line (draft 3). |
| `packs/ams-w2-order-payment-investigation.json` | finished with `_dwf_finish_support._finished()`, never hand-edited (`restored == finish: True`). |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_08_1{,_broken}.jsonl` | 5 cases on ICT-MOCK-0801…0805 + 1 broken |
| `services/tests/test_s3_w2_pack.py` | `library-ict-sales` in `LIBRARIES`; INC-08.1 tests rewritten for ICT (server/tenant/one call/steps; no-token fail-loud; guard table, 8 cases) |
| `services/tests/test_s3_w2_golden.py` | `test_inc08_concludes_over_every_payment_and_degrades_without_one` + `test_inc08_golden_is_red_when_the_degrade_guard_is_reverted` (2 cases) |
| `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` | **flagged, outside the stage list.** The generated mapping report: added the `INC-08.1#2` "Không sinh bước" row (exactly what `_pack_from_template_report.render` writes for the no_step binding), W2 dropped 0→1 + `ict-order-read` in its server list, total dropped 5→6, `mcp_rsa_get_order` 27→25, `+ mcp_ict_order_read_get_order_by_order_code@1.0.0 \| 1 \| INC-08.1#1.1`, `rule_check_summary` 1→2 (`INC-08.1#1.2`). Needed because `test_fifteen_drafts_cover_every_template_row` reads the dropped rows from it (red otherwise: ams 219 ≠ 220). The rest of that report is stale on `origin/ci` already; KhoiPD's `pack_from_template.py --check` with the xlsx regenerates it. |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated in the real tree (2 runs, identical md5) |

## INC-08.1 v1.2.0 — final steps (tenant `fptshop`, L1, 0 approvals, 0 writes, ONE MCP call)

| Step (generator id) | Skill | Inputs / params | Guard | degrade_when_skipped |
|---|---|---|---|---|
| `s01a_get_order_by_order_code` (#1.1) | `mcp_ict_order_read_get_order_by_order_code@1.0.0` → `ict-order-read.getOrderByOrderCode(orderCode)` | `order_code: ${order_code}` | — | — |
| `s01b_payment_summary` (#1.2, binding `after`) | `rule_check_summary@1.1.0` | `facts: ${s01a….payments}`; checks `paid_row` (`isPayment == true`), `unpaid_row` (`isPayment != true`), `owing_row` (`remainingAmount > 0`), all `info` | `s01a….orderCode and s01a….payments.0` | cases: `not s01a….orderCode` ⇒ "Không tìm thấy đơn ${order_code} trên RSA ICT — chưa tra thanh toán, chưa kết luận isPayment; AMS kiểm tra lại mã đơn trên ticket."; `s01a….orderCode and not s01a….payments.0` ⇒ "Đơn ${order_code} chưa có giao dịch thanh toán trên RSA ICT — chưa kết luận isPayment; AMS kiểm tra đơn trên hệ thống."; fallback reason |
| `s03a_detect` (#3.1) | `rule_table_decision@1.1.0` | facts = 1 row `{payments: verdict.total, paid/unpaid/owing: verdict.by_check.*, order_status: ${s01a….orderStatusName?}, total_bill: ${s01a….totalBill?}}`; rules `paid` (`unpaid == 0`), `partly_paid` (`paid > 0` and `unpaid > 0`), `not_paid` (`paid == 0`), reasons cite isPayment / remainingAmount + "AMS kết luận PL" (AM-02) | `s01b_payment_summary.verdict.total` | — (skipped only when s01b was) |
| `s03b_handoff` (#3.2) | `workflow_handoff@1.0.0` → `wf_ams_w1_02` | as `origin/ci` | `pl and s03a_detect.decisions.0.check_id` | PL reason, `unless: not s03a_detect.decisions.0.check_id` |

Pack `mcp_servers` + `ict-order-read` `[getOrderByOrderCode]`, L0, `transport aegis`, `token_strategy user`,
`base_url http://mcp-mock-ict-order-read.agentos.svc.cluster.local:8000/mcp/ict-order-read`, display name from the
catalog. `rsa-by-project` kept (other W2 use cases). `pack_version` 0.1.0 (AD-6).

## Cách sinh (no AMS workbook; precedent `ams-w1-finish-123-done.md`)

1. `sim3.py` (scratch): rows `INC-08.1#1/#2` (`type fetch`, `system "RSA Thuốc"`, `who "Agent"`) through
   `_pack_from_template_build._steps`, real library + config. With the `origin/ci` binding the output is
   **byte-identical** to the `origin/ci` draft's `s01_get_order`/`s02_get_order` (`OLD byte-identical with
   checked-in draft: True`). With the new binding: `s01a_get_order_by_order_code`, `s01b_payment_summary`
   (`checks: TODO_AUTHOR`); #2 dropped (no_step); `_servers` = `ict-order-read` only.
2. Splice into the `origin/ci` draft (replace the 2 old steps, re-chain `s03a_detect`, union servers).
3. Overlay from the `origin/ci` overlay + the values above; finish = `_dwf_finish_support._finished()`, W2 file only
   written (`ams-w1-ticket-coordination` would also change: pre-existing W1 drift, untouched).
4. Golden: `mkgolden3.py` (scratch) probes the 3 concluding codes on the shared fake engine, asserts the intended
   decision, pins the observed values.

## Golden — 5 cases (tenant fptshop, `FADS-9202`, `pl ICT1`, users finance.lead / admin.platform)

| Case | Code | Observed |
|---|---|---|
| `all_payments_paid` (paid) | ICT-MOCK-0801 | 1 call. by_check paid 1 / unpaid 0 / owing 0 ⇒ `paid`, order_status "Hoàn tất", total_bill 2490000. Handoff succeeded. |
| `no_payment_paid` (not_paid) | ICT-MOCK-0802 | 1 call. 0/1/1 ⇒ `not_paid`, "Chờ thanh toán", 3120000. Handoff succeeded. |
| `deposit_paid_final_owing` (partly_paid) | ICT-MOCK-0805 | 1 call. 1/1/1, payments 2 ⇒ `partly_paid`, "Đã cọc", 5990000. Handoff succeeded. |
| `no_order_degrades` | ICT-MOCK-0803 | 1 call, `outputs.s01a… == {}`; s01b/s03a/s03b skipped; run `degraded`, error = no-order reason. |
| `no_payments_degrades` | ICT-MOCK-0804 | 1 call, orderCode present, `payments` absent; same 3 skipped; run `degraded`, error = no-payment reason. |

Broken: `broken_partly_paid_as_paid` (0805 expected `paid`) ⇒ exit 1.

## Gate outputs (verbatim)

`../../.venv/bin/python scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json --json` → `"ok": true`, `"findings": []`.

Canonical JSON vs `git show origin/ci:<pack>`:
```
byte-identical (canonical JSON): 12/12 others; differing workflows: ['wf_ams_inc_08_1']
pack-level keys that differ: ['_comment', 'mcp_servers']
servers added: ['ict-order-read'] removed: [] changed: []
deployment diff: {}
```

Golden through `run_golden` (same runner/scorer as draft 2 and the tests):
```
golden exit 0 {'case_errors': 0, 'cases_not_run': 0, 'decision_lenient': 1.0, 'decision_strict': 1.0, 'evidence_rate': 1.0, 'http_5xx': 0, 'pii_hits': 0, 'unapproved_writes': 0} | broken exit 1 0.0
```

Offline pytest `--noconftest -o addopts='' -n 6` on test_s3_w2_*, test_dwf_pack_from_template, test_mcp_mock_catalog,
test_mcp_conformance_checker, test_mcp_catalog_aegis, test_ict_sales_library_defs, test_pack_sync_plan,
test_mcp_tool_contracts_doc: **586 passed, 2 skipped, 17 errors, 0 failed**. Errors = fixtures only:
`pg_conn` ×11, `pg_store` ×4, `self_hosted_llm` ×2.
Wider set (library defs, pack lint, all `test_mcp_mock_*`, requirements/contracts docs, readiness, s1d finish, usage
token strategy): 683 passed, 9 skipped, 10 PG errors, 1 failed = `test_s1d_finish…merge_the_overlay…`
on `ams-w1-ticket-coordination` (pre-existing on `origin/ci`, draft-2 handoff).

Red-on-revert (finished pack's s01b guard → `s01a….orderCode`, restored, `restored == finish: True`): **5 failed** —
golden `no_payments_degrades` (run FAILS with `UnresolvedReferenceError` on `${…payments}` instead of degrading), the
3 no-payment rows of the guard table, and draft+overlay=finished. The golden test pins the same for "guard
weakened" and "guard removed".

Generators (real tree, 2 runs, identical):
```
{"systems": 41, "tools": 108, "reads": 82, "writes": 26, "deferred": 33, "external": 1, "workflows": 66}
{"systems": 41, "tools": 117, "reads": 91, "writes": 26, "workflows": 66}
mcp-requirements.html 47709b6361d1968145524456a95fba4d · .xlsx ffbd0a8f7a1cf887007eb20a8ccbd98e · mcp-tool-contracts.html 70a0f83612fe47aaba60630d8ef074e3
```
`ruff check` test_s3_w2_pack.py test_s3_w2_golden.py → `All checks passed!` · `secret-scan.sh` on the 9 changed
files → `CLEAN`. `wf_readiness --workflow wf_ams_inc_08_1` → `0 missing · 5 unknown · 16 ok` (the unknowns are
verified_against / registry, as expected; `e2e_lane` already satisfied by the draft-2 lane row — Stage 3 points it
at ICT).

## Decisions

1. **One call, not two (binding shape).** The brief bound both #1 and #2 to `getOrderByOrderCode`. The generator
   then emits two identical MCP steps (`s01_…`, `s02_…`) and the overlay cannot change a step's skill (structure
   belongs to the generator) nor omit a step another depends on. So: #1 carries the tool + the reviewed binding's
   `after` (`rule_check_summary`, the generic fold — T-0); #2 is `no_step` with the reviewer's note (precedent
   SR-01.1#5 "Trùng bước…"). Step ids are therefore `s01a_…`/`s01b_payment_summary` (part ids), not `s01_…`.
2. `partly_paid` = `paid > 0 and unpaid > 0` (T-0): exclusive + exhaustive for a non-empty order. `owing` stays a
   fact for the reason text.
3. The decision guard reads the fold's `verdict.total` (a data field, AD-3); a skipped fold leaves it missing ⇒ the
   decision and hand-off skip with no second reason.
4. Optional order fields in the facts use `${…?}` (any field may be absent — stage-1 contract).

## Not verified

- PG tests (`test_installs_per_workflow_tenant…`, `test_w2_w3_w4…`) — pipeline / EKS Job.
- `pack_from_template.py --check` with the xlsx (KhoiPD): should reproduce the draft and the report rows above.
- Real aegis, mocks on EKS, lane run (Stage 3 / T-5).
