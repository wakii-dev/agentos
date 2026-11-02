> Superseded 2026-11-02 by draft 3 (RSA ICT): see ams-inc-08-1-aegis-ict-stage-2-done.md.
# ams-inc-08-1-aegis — Stage 2 done (workflow: T-3 + T-4)

> Spec `docs/specs/ams-inc-08-1-aegis.html` (R-1, R-3, R-4) · orchestrator `docs/_handoff/ams-inc-08-1-aegis.md` ·
> stage 1 `ams-inc-08-1-aegis-stage-1-done.md` · issue #1718. Worktree `tmp/wt-1718`, branch
> `feat/1718-inc-08-1-aegis`. Nothing committed or pushed; the real index is untouched.

## Files changed (stage 2)

| File | Change |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-08.1#1` → `lc-order-read.getOrderByOrderCode` + `lc-payment-read.getPaymentRequest`; `INC-08.1#2` → `lc-payment-read.getPaymentHistory`. Both notes start "AMS 2026-11-02: RSA Thuốc (Long Châu, không phải FADS); served by aegis lc-order-read/lc-payment-read …". `#3` and every other row untouched. |
| `scripts/_pack_from_template_build.py` | **Generic generator fix** (see Decision 1): `_tool_suffix` — a step-id suffix from an MCP tool name is snake-cased at camelCase humps. Snake tool names are unchanged (no existing draft step id had an uppercase letter, checked by grep). 476 LOC. |
| `services/runtime/workforce_seed/packs/drafts/ams-w2-order-payment-investigation.json` | INC-08.1 rows #1/#2 regenerated through `_steps` and spliced in (see "Cách sinh"). Also the draft `mcp_servers` gets the two new servers, and `deployment.workflow_tenants.wf_ams_inc_08_1` becomes `["long_chau"]`. |
| `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` | INC-08.1 overlay: params, guards, degrade reasons, facts, version 1.2.0, data_purpose, one intent example (FPTShop → Long Châu). Pack `mcp_servers` overlay: aegis wire + `user` token for both servers. One `_comment` line. |
| `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` | finished, regenerated with `_dwf_finish_support._finished()`, not hand-edited |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_08_1.jsonl` | rewritten: 4 cases on LC-MOCK-0801…0804 |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_08_1_broken.jsonl` | rewritten: paid order expected as `not_paid` ⇒ exit 1 |
| `services/tests/test_s3_w2_pack.py` | `library-lc-sales` in `LIBRARIES`. 3 new INC-08.1 tests: servers/tenant/calls/args; no-token fail-loud; empty-code guard, 6 parametrised cases. The PG publish loop publishes INC-08.1 without binding an owner credential (user token). |
| `services/tests/test_s3_w2_golden.py` | + `test_inc08_missing_codes_degrade_with_no_payment_call` |
| `services/tests/test_dwf_pack_from_template.py` | + `test_an_aegis_camel_case_tool_gives_a_snake_case_step_id` (generator fix) |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated again, because the bindings changed which workflows use which tools. The second run is byte-identical. |

## INC-08.1 v1.2.0 — final steps (tenant `long_chau` only, L1, 0 approvals, 0 writes)

| Step id (generator) | Skill | Params | Guard | degrade_when_skipped |
|---|---|---|---|---|
| `s01a_get_order_by_order_code` (#1.1) | `mcp_lc_order_read_get_order_by_order_code@1.0.0` → `lc-order-read.getOrderByOrderCode(orderCode)` | `order_code: ${order_code}` | — | — |
| `s01b_get_payment_request` (#1.2) | `mcp_lc_payment_read_get_payment_request@1.0.0` → `getPaymentRequest(paymentRequestCode)` | `payment_request_code: ${s01a….paymentRequestCode}` | `s01a….count > 0 and s01a….paymentRequestCode` | cases: `not count` ⇒ "Không tìm thấy đơn ${order_code} …"; `count > 0 and not paymentRequestCode` ⇒ "Đơn ${order_code} chưa có mã yêu cầu thanh toán …"; fallback reason |
| `s02_get_payment_history` (#2) | `mcp_lc_payment_read_get_payment_history@1.0.0` → `getPaymentHistory(paymentCode)` | `payment_code: ${s01b….paymentCode}` | `s01b….paymentCode` | "Yêu cầu thanh toán … chưa có mã thanh toán …", `unless: not s01b….paymentRequestCode` (i.e. s01b did not run ⇒ its own reason already said why) |
| `s03a_detect` (#3.1) | `rule_table_decision@1.1.0`, rules `paid` / `not_paid` on `is_payment` (unchanged) | facts `order_status, payment, total_bill` (s01a) + `is_payment, total_real_amount, remaining_amount` (s02) | `s02_get_payment_history.paymentCode` | — (only skipped when s02 was skipped) |
| `s03b_handoff` (#3.2) | `workflow_handoff@1.0.0` → `wf_ams_w1_02` (unchanged inputs) | as before | `pl and s03a_detect.decisions.0.check_id` | existing PL reason + `unless: not s03a_detect.decisions.0.check_id` |

Every guard is truthy/falsy on a field that is either always present (`count`, a required field) or a
missing ref (resolves to `None`). None compares `None > 0`, so no guard is unevaluable. An empty string
code (`""`) is falsy, so a payment tool is never called with an empty or null code.

Pack: `mcp_servers` gains these entries:
- `lc-order-read` `[getOrderByOrderCode]` and `lc-payment-read` `[getPaymentHistory, getPaymentRequest]`.
- Both are L0, `transport: aegis`, `token_strategy: user`.
- `base_url` is `http://mcp-mock-<key>.agentos.svc.cluster.local:8000/mcp/<key>`, the same shape as `lc-inside-hr` in `hr-bhxh-decrease.json`.
- Display names come from the catalog.

`rsa-by-project` is **kept** with its tools unchanged. `get_order` is still used by INC-03.1/03.2/07.1/10.1/11.1/14.1/15.1/15.2/20.1 and SR-02.1.
`pack_version` stays `0.1.0`. That is the W1/W2 convention: the generator constant, no overlay `pack_version`, and pack sync goes by fingerprint. W1's changes only bumped workflow versions.

## Cách sinh (no AMS workbook; precedent `ams-w1-finish-123-done.md`)

1. Simulated rows `INC-08.1#1`/`#2` (`type fetch`, `system "RSA Thuốc"`, `who "Agent"`, skill text from the binding) through `_pack_from_template_build._steps` with the real library and config.
   - With the HEAD binding, the output is **byte-identical** to the checked-in draft's `s01_get_order`/`s02_get_order` (`OLD byte-identical with checked-in draft: True`).
   - With the new binding, the output is the 3 steps above, and `_servers` gives the two new server rows.
2. Splice: replaced the 2 old steps and re-chained `s03a_detect.depends_on` to `s02_get_payment_history`. Added the server rows to the draft `mcp_servers` (union, sorted, the `_servers` rule). Set `workflow_tenants.wf_ams_inc_08_1 = ["long_chau"]`.
3. Finish = `services/tests/_dwf_finish_support._finished()` (finish → derive_dispatch → widen_contracts → check_markers, the functions of `--finish`). Only the W2 file was written.
4. **KhoiPD must run `pack_from_template.py --template ams=… --template hr=… --check` with the real xlsx.** For it to agree:
   - the AMS workbook "Use case" sheet must give INC-08.1 a Long Châu **Project** code (`TADS`/`VADS`/`LADS`/`ADS247`, config `tenants.codes`) instead of `FADS`. The tenant comes from that cell; the generator has no other source.
   - `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` (the generated mapping report) will show drift for the two INC-08.1 rows. I did not hand-edit that generated report.
   - `--check` would ALSO report `ams-w1-ticket-coordination.json`. That is pre-existing: the finished W1 has `"version": "1.7.0"` where draft+overlay give `1.5.1`. It is the same on clean `origin/ci` (`test_s1d_finish.py::test_the_finished_packs_merge_the_overlay_into_the_checked_in_drafts` fails on the baseline too). Not touched.

## Golden — 4 cases (shared fake engine, tenant long_chau; observed values pinned)

| Case | Order | Observed |
|---|---|---|
| `is_payment_true` (paid) | LC-MOCK-0801 | 1 call each to order/request/history. `s03a_detect.decisions = [{check_id: paid, is_payment: true, order_status: 4, payment: 1, total_bill: 245000, total_real_amount: 235000, remaining_amount: 0, severity: info, reason: "Bước 4.2: isPayment = True …"}]`. Handoff `wf_ams_w1_02` succeeded, run `succeeded`, writes 0. |
| `is_payment_false` (not_paid) | LC-MOCK-0802 | 1/1/1 calls. `check_id: not_paid, is_payment: false, order_status: 1, payment: 0, total_bill: 312000, total_real_amount: 0, remaining_amount: 312000`. Handoff succeeded, run `succeeded`. |
| `no_order_degrades` | LC-MOCK-0803 | order 1, request **0**, history **0**. `count 0`. s01b/s02/s03a/s03b skipped. Run `degraded`, `run.error` = "Không tìm thấy đơn LC-MOCK-0803 trên hệ thống đơn hàng Long Châu — chưa tra thanh toán, chưa kết luận isPayment; AMS kiểm tra lại mã đơn trên ticket." |
| `no_payment_request_code_degrades` | LC-MOCK-0804 | order 1, request **0**, history **0**. `count 1`, `paymentRequestCode null`. Same 4 steps skipped. Run `degraded`, `run.error` = "Đơn LC-MOCK-0804 chưa có mã yêu cầu thanh toán — chưa tra lịch sử thanh toán, chưa kết luận isPayment; AMS kiểm tra đơn trên hệ thống." |

All cases use `pl: "PL1"`, `project_key LADS`, `issue_key LADS-9208`. The users are `finance.lead` / `admin.platform`, as the other long_chau W2 goldens use. `mock_servers` is `http://mcp-mock-lc-{order,payment}-read.agentos.svc.cluster.local:8000`.
Case (d) skips `getPaymentRequest` too, not only s03: without a request code there is nothing to send.
Broken: `broken_is_payment_true` expects `not_paid` for LC-MOCK-0801 ⇒ exit 1.

## Gate outputs (verbatim)

`../../.venv/bin/python scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json --json` (exit 0)
```
{
  "ok": true,
  "packs": [
    {
      "pack": "services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json",
      "pack_id": "ams-w2-order-payment-investigation",
      "ok": true,
      "findings": []
    }
  ]
}
```

JSON diff vs `git show HEAD:<pack>` (canonical JSON per workflow):
```
byte-identical (canonical JSON): 12/12 others; differing workflows: ['wf_ams_inc_08_1']
pack-level keys that differ: ['_comment', 'deployment', 'mcp_servers']
servers added: ['lc-order-read', 'lc-payment-read'] removed: [] changed: []
deployment diff: {'wf_ams_inc_08_1': ['long_chau']}
```

Golden through `run_golden` (the runner + scorer the tests use), written by the case runner:
```
golden exit 0 {'case_errors': 0, 'cases_not_run': 0, 'decision_lenient': 1.0, 'decision_strict': 1.0, 'evidence_rate': 1.0, 'http_5xx': 0, 'pii_hits': 0, 'unapproved_writes': 0} | broken exit 1 0.0
```

`pytest --noconftest -p no:cacheprovider -o addopts='' services/tests/test_s3_w2_pack.py services/tests/test_s3_w2_golden.py services/tests/test_dwf_pack_from_template.py -q`
- Branch: `118 passed, 2 skipped, 2 errors`.
- Baseline `origin/ci` 2a27ea61 (`git worktree add /tmp/base-1718`, removed after): `108 passed, 2 skipped, 2 errors`.
- The 2 errors on both are the PG tests (`fixture 'self_hosted_llm' not found` under `--noconftest`).

Wider offline run, 69 test files that touch the W2 pack, bindings, catalog, generator, finish, goldens, readiness or docs (`-n 6`):
- Branch: `18 failed, 1789 passed, 17 skipped, 65 errors`.
- Baseline: `19 failed, 1755 passed, 17 skipped, 65 errors`.
- Failing-list diff: the branch only *removes* `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current` (the stale doc stage 1 fixed). No new failure.
- The 18 shared failures are HR-08/HR-10 goldens, s2c generator, gate identity and the W1 `s1d_finish` drift.

Red-on-revert (finished pack patched, tests run, restored with `cmp`):
- `s01b` guard weakened to `count > 0`: **3 failed**. `test_inc08_never_calls_a_payment_tool_with_an_empty_code[""]` fails, and so does golden `no_payment_request_code_degrades`, where the run FAILS with `UnresolvedReferenceError` instead of degrading.
- `s01b` guard removed: **8 failed**.

`../../.venv/bin/python scripts/wf_readiness.py --workflow wf_ams_inc_08_1` (exit 1, gaps as expected):
```
wf_ams_inc_08_1 (pack ams-w2-order-payment-investigation): 1 missing · 13 unknown · 20 ok · exit 1
  [unknown] tool/mcp_team @s01a_get_order_by_order_code lc-order-read.getOrderByOrderCode verified_against: fixture không có field verified_against → …
  [unknown] tool/mcp_team @s01a_get_order_by_order_code mcp_endpoints[lc-order-read,ci]: không có export/DB registry (--endpoints/--db) → …
  [unknown] tool/mcp_team @s01a_get_order_by_order_code mcp_servers[long_chau,lc-order-read]: không có export/DB registry → …
  [unknown] tool/mcp_team @s01b_get_payment_request lc-payment-read.getPaymentRequest verified_against: … (same 3 for s01b and s02_get_payment_history)
  [unknown] env/devops AGENTOS_MCP_AEGIS_BASE_URL: không có registry để biết transport của lc-order-read / lc-payment-read → …
  [unknown] env/devops mcp_credentials[long_chau,lc-order-read] / [long_chau,lc-payment-read]: không có export/DB registry → …
  [missing] test/agentos e2e_lane: không lane nào trong scripts/e2e/ nhắc wf_ams_inc_08_1 → thêm workflow vào một lane scripts/e2e/*.py (scripts/e2e-local.sh LANES_ALL)
```
The `e2e_lane` gap is stage 3. `verified_against` waits for aegis !74 on CI. The endpoints/registry gaps are `unknown` because no `--endpoints`/`--db` was given.

`../../.venv/bin/ruff check scripts/_pack_from_template_build.py services/tests/test_s3_w2_pack.py services/tests/test_s3_w2_golden.py services/tests/test_dwf_pack_from_template.py docs/specs/_tools/dwf_catalog.py` → `All checks passed!`
`scripts/secret-scan.sh <12 changed stage-2 files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.
Doc generators, two runs, same md5 (`mcp-requirements.html bb6347f4…`, `.xlsx 567533d3…`, `mcp-tool-contracts.html ed2ae477…`).

`git diff --stat`: only the stage-1 files plus the files in the table above.

## Decisions

1. **Generator fix (generic tier, not a per-case id).** Splicing the generator output as-is gave `s01a_getOrderByOrderCode`. `pack_lint` refused it: the worker-pack schema's step id pattern is `^[a-z][a-z0-9_]*$`. This is the first generated step on a camelCase aegis tool.
   - The fix is in `_skill_step`: suffix = `_tool_suffix(tool)`, which splits camelCase humps.
   - Pinned by `test_an_aegis_camel_case_tool_gives_a_snake_case_step_id`.
   - The other drafts' ids are unchanged: grep found no uppercase id, and the HEAD-binding simulation is still byte-identical.
2. **Binding split.** `#1` carries order + payment request: the row reads "trạng thái đơn; phương thức; số tiền thanh toán", and `typePayment`/`totalPayment` live on the request. `#2` (isPayment) carries history. The generator then emits the 5 target steps with no extra structural authoring.
3. **Guards read data, not `.skipped`.** The loader refuses `unless: <mcp step>.skipped`, because `skipped` is not in the tool's output contract (silent-skip guard). So "the previous read did not run" is expressed as "its required field is missing".
4. **One reason per run.** Only the first skipped read states the reason. The downstream skips carry `unless`, so the no-order run does not also say "AMS khai PL". The hand-off additionally requires a conclusion (`s03a_detect.decisions.0.check_id`), so a run with a PL but no conclusion never hands back.
5. **R-4.** No token ⇒ fail loud. Covered by the hub's `user` strategy (`_resolve_token` raises `reason="auth"`, naming `server.tool`). `test_inc08_without_the_requester_token_fails_loud_before_any_call` pins it for each of the 3 tools offline. Aegis + `user` also requires an SSO sign-in (`requires_company_identity`). The fake engine does not model tokens.
6. **Versions.** Workflow 1.1.2 → **1.2.0** (structural change: new steps/servers). `pack_version` stays 0.1.0, by the W1/W2 convention (Decision recorded above).

## Not verified

- PG tests: `test_installs_per_workflow_tenant_and_publishes_only_once_bound` (now publishes INC-08.1 without binding, as `hr-bhxh-decrease` does) and `test_w2_w3_w4_install_side_by_side…`. This needs the EKS Job or the GitLab pipeline. In particular, it is not verified that publish of a `user`-token-only workflow is not refused for `mcp_credential` in this pack. The HR-12 test asserts the same rule, but not for this pack.
- `pack_from_template.py --check` with the real xlsx: KhoiPD must run it, and the Project cell must be changed first (see "Cách sinh" 4).
- Real aegis behaviour (`tools/list`, unknown-code status, null vs absent), the mocks on EKS, the E2E lane (stage 3).
- The 4-case golden replaces the old `no_pl_degrades` case. The absent-PL rule is still pinned structurally by `test_pl_is_the_template_s_or_the_ams_input_and_its_absence_is_said`, but INC-08.1 has no golden case without `pl` any more.
