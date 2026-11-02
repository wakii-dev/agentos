# ams-inc-08-1-aegis (draft 3, ICT) — Stage 1 done (T-0 + T-1 + T-2)

> Spec `docs/specs/ams-inc-08-1-aegis.html` (draft 3) · orchestrator `docs/_handoff/ams-inc-08-1-aegis.md` · issue #1718
> Worktree `tmp/wt-1718`, branch `feat/1718-inc-08-1-aegis`. Nothing committed, pushed or stashed. The real index is untouched.
> Template: the draft-2 stage-1 handoff `ams-inc-08-1-aegis-stage-1-done.md` (same files, same gates). That handoff is superseded by this one.

## Files changed (Stage 1 only)

| File | Change |
|---|---|
| `docs/specs/_tools/dwf_catalog.py` | The two LC rows are replaced by one row, `ict-order-read` ("FPTShop — đọc đơn hàng và thanh toán"). Tenant `fptshop`, token `user (token người dùng, aegis kiểm lc-sso tenant fsh)`, 1 tool `getOrderByOrderCode`, R, L0. The file is 499 LOC (budget 500). The draft-2 merge of `]` / `SERVERS += [` stays: without it the file would be 501. |
| `docs/specs/_tools/dwf_server_notes.py` | `ict-order-read`: "qua aegis (server ict-order-read, ict-be-rsa-v2-service), chỉ đọc". The 2 LC notes are removed. |
| `tools/mcp_mock/fixtures/ict-order-read.json` | **new**. The 2 LC fixtures are deleted. |
| `infra/eks/mcp-mocks.yaml` | The 2 LC Deployments + Services are replaced by `mcp-mock-ict-order-read` (`--server ict-order-read`, pod label `mcp-transport: aegis`). The header list is updated. |
| `services/runtime/workforce_seed/packs/library-ict-sales.json` | **new**, 1 skill. `library-lc-sales.json` is deleted. |
| `services/runtime/workforce_seed/packs/sync/manifest.json` | the libraries entry `library-lc-sales` becomes `library-ict-sales` |
| `services/tests/test_ict_sales_library_defs.py` | **new** (7 tests). `test_lc_sales_library_defs.py` is deleted. |
| `services/tests/test_mcp_catalog_aegis.py` | the LC test becomes `test_ict_order_read_mock_publishes_the_aegis_wire` |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | the set of aegis-shaped keys now holds `ict-order-read` instead of the 2 LC keys |
| `services/tests/test_dwf_pack_from_template.py` | **outside the Stage-1 list; flagged.** Only the example literal of the generator test (`_tool_suffix` / `_skill_step`) changed: `lc-order-read` became `ict-order-read`. No logic changed. Without it the R-7 grep is never empty. No other stage owns this file. |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated; see "Generators" for why the run used a scratch copy |

## Boundary contract (fixture = aegis `response.select`), incl. the coordinator correction of 2026-11-02

`ict-order-read.getOrderByOrderCode(orderCode: string)`. `input_schema`: `required ["orderCode"]`, `additionalProperties false`. Wire = aegis's: `{mcp_path: /mcp/ict-order-read, annotations: false, output_schema: false, structured_content: false}`. `effects read`, `L0`, `idempotency none`, annotations = `expected_annotations`.

The output is one flat object.
- **`required: []`, and every field is nullable.** This comes from the aegis-side check against tidwall/gjson v1.18: a GJSON multipath **omits** a missing field; it does not return null.
- Fields, in order:
  - `orderCode`, `orderStatusName`, `orderType`, `isCOD` (string)
  - `orderStatus` (integer)
  - `totalBill`, `total`, `totalCustomerDeposit`, `totalDepositRemain`, `amountCOD` (number)
  - `payments`: array | null of `{paymentCode, isPayment:boolean, total, remainingAmount, totalCash, totalVoucher, totalCod, methods}`. Every member is nullable and `additionalProperties` is false.
  - `methods`: array | null of `{name, paymentMethodId:int, amount: [number|null] | null}`.
- `amount` is the **list** of the detail amounts (one number per detail), not a sum.
- **No order** ⇒ the tool returns `{}`: no `orderCode` key, nothing else either.
- **No payment history** ⇒ the `payments` key is absent. Absent, `null` and `[]` all mean "no payment yet".
- **Any single field may be absent.**
- There is no customer, employee (`casher`, `createByName`), bank or photo field. `totalCustomerDeposit` is an amount. The test PII list therefore leaves out the bare word "customer" and blocks `customername/code/phone`, `casher`, `createby`, `bank`, `photo` and similar.

**Library outputs.** `SkillSpecOutput` (`contracts/schemas/skill-spec.schema.json`) only has `name` / `type` / `schema`, with `additionalProperties: false`, so there is no optional or nullable flag.
- The outputs are the 11 contract fields in order, with their non-null type. `payments` has type `array`.
- They are optional through the tool `output_schema` (`required []`, nullable types). The pack `_comment` says this.
- A consumer reads a field through a guard or `${ref?}`. A missing key resolves to `None` (`refs.walk_path`).

Mock codes (`fixture_by_argument: orderCode`). All values are synthetic, and there is no 9–19-digit run:

| Code | Answer |
|---|---|
| `ICT-MOCK-0801` | paid. 1 payment `PAY-MOCK-0801`, `isPayment true`, `remainingAmount 0`, methods cash + transfer |
| `ICT-MOCK-0802` | not paid. 1 payment, `isPayment false`, `remainingAmount = total = 3120000` |
| `ICT-MOCK-0803` | no order ⇒ `{}` |
| `ICT-MOCK-0804` | the order exists and the **`payments` key is absent** (10 keys). No `[]` variant: the mock schema does not need one. `[]` and `null` are covered at the evaluator level (T-0 table). |
| `ICT-MOCK-0805` | partly paid. Deposit `PAY-MOCK-0805A` (`isPayment true`, remaining 0) + final `PAY-MOCK-0805B` (`isPayment false`, remaining 4990000) |
| any other code | default `ICT-MOCK-0800`: every key present, paid. The contract trial sees every field. |

Skill: `mcp_ict_order_read_get_order_by_order_code@1.0.0`.
- `library_key mcp:ict-order-read.getOrderByOrderCode`, credential `required`, L0, `fetch`.
- Input `order_code` → argument `orderCode`.
- Deployment `ho_shared [fptshop, long_chau]` (AD-4).
- Contract-trial signature on the mock: `469a12ccb140aba81f607acb4b8aed7da539c97532b45cb950604b29e1932901`.
- Pack base_url for Stage 2: `http://mcp-mock-ict-order-read.agentos.svc.cluster.local:8000/mcp/ict-order-read`.

## T-0 decision — aggregating `payments[]` (input of Stage 2)

**Decision: no new operator or expression is needed.** The aggregation uses two existing generic library skills in sequence, plus guards on data. This follows G0 inv. 3: no INC-08.1 branch and no platform change.

Existing mechanics used (file:line):
- `services/runtime/workflow_resolve.py:114-137`: a full-match `${ref}` returns the raw value. `${s01.payments}` is therefore the list of dicts itself, not a string. A ref that resolves to `None` (key absent, or `null`) raises `UnresolvedReferenceError` under fail-loud.
- `services/runtime/refs.py:64-109`: `walk_path`. A missing key resolves to `None`. On a list, a digit segment is an index (`payments.0`).
- `services/runtime/specs/interpreter.py:235-266`: `_records_to_frame`. A list of dicts becomes a DataFrame, and `[]` becomes an empty DataFrame.
- `services/runtime/operations/_detect_partition.py:99-105`: `emit: "summary"` returns `{total, valid, exceptions, blocked, by_check:{<check id>: count of rows that fire it}}`. Line 84: severity `info` / `warn` never blocks.
- `services/runtime/operations/_conditions_vectorised.py`:
  - :92 `!=` treats NA as True, so a null `isPayment` counts as unpaid.
  - :163 boolean `== true`.
  - :64 a 0-row frame with no column is not an error.
- Library `services/runtime/workforce_seed/packs/library-rules.json`:
  - :212 `rule_check_summary@1.1.0`: facts table + `checks` (`conditions[]` only), output `verdict` = the summary.
  - :89 `rule_table_decision@1.1.0`: facts + `rules`, output `decisions`.
- Precedent: `packs/ams-w1-ticket-coordination.json:1103` (`s03_evaluator` = `rule_check_summary`) and :1369 / :1406 (guards on `s03_evaluator.verdict.blocked`).
- `services/runtime/specs/guard.py:144`: `eval_guard`. A missing key is falsy, and `payments.0` indexes the list.

Proposed steps for Stage 2. The final step ids come from the generator.

1. `s01` = `mcp_ict_order_read_get_order_by_order_code(order_code)`.
2. `s02a` = `rule_check_summary@1.1.0` with `inputs.facts = "${s01_….payments}"` and checks:
   - `paid_row` = `isPayment == true`
   - `unpaid_row` = `isPayment != true`
   - `owing_row` = `remainingAmount > 0`

   All three are `severity info`.

   **Guard** `s01_….orderCode and s01_….payments.0`. `degrade_when_skipped.cases`:
   - `not s01_….orderCode` ⇒ "không tìm thấy đơn". This covers `{}` and an absent `orderCode`.
   - `s01_….orderCode and not s01_….payments.0` ⇒ "đơn chưa có giao dịch thanh toán". This covers `payments` absent, `null` or `[]`.
3. `s02b` = `rule_table_decision@1.1.0` with facts `[{payments: ${s02a.verdict.total}, paid: ${s02a.verdict.by_check.paid_row}, unpaid: ${…unpaid_row}, owing: ${…owing_row}}]`. The rules are exclusive and exhaustive when total > 0:
   - `paid`: `unpaid == 0` (every payment `isPayment=true`)
   - `partly_paid`: `paid > 0` and `unpaid > 0`
   - `not_paid`: `paid == 0`

   Guard: on `s02a….verdict.total` (or the same guard as s02a).

   Note: the owner wording of partly_paid is "some remainingAmount>0 and some paid". The rules above use `unpaid > 0` so that no input falls between the rules. `owing` stays a fact for the reason text. Stage 2 can add `owing > 0` if B wants that exact wording; a paid-but-not-owing mixed row would then match nothing.
4. `s03` = `workflow_handoff` (as in draft 2).

Verified by running the real interpreter, resolver and guard evaluator (scratch script, no PG):

| payments | by_check (paid/unpaid/owing) | decision |
|---|---|---|
| 1 paid | 1/0/0 | `paid` |
| 1 not paid | 0/1/1 | `not_paid` |
| paid deposit + unpaid final (0805) | 1/1/1 | `partly_paid` |
| `isPayment` null | 0/1/0 | `not_paid` |
| a row with no `isPayment` key | 1/1/1 | `partly_paid` (absent counts as unpaid) |
| a row with no `remainingAmount` key | 1/1/0 | `partly_paid` |
| `[]` | 0/0/0 | `paid; not_paid` ⇒ **must be guarded** (the guard above skips it) |
| **every** row without `remainingAmount` | — | `OperationError: column 'remainingAmount' not found` (fail loud, not silent) |
| `payments` null / absent / `s01` absent | — | `UnresolvedReferenceError` ⇒ guarded |

Guard results: `{}` ⇒ run False / no_order True. `{orderCode}`, `{…, payments: null}` and `{…, payments: []}` ⇒ run False / no_payments True. With one payment ⇒ run True.

Residual: if aegis omitted `remainingAmount` (or `isPayment`) on **every** payment, the step fails loud. It is not silent-wrong, so it is acceptable under G0 inv. 4. If B wants a degrade instead, the smallest generic change is in `_conditions_vectorised._series`: an absent column becomes all-NA for a non-empty frame **only** in `check_form: conditions`. That is not done; it is an Open Question for Stage 2 / B.

Rejected option: `${s01.payments.*.isPayment}` (projection, `refs.py:78-83, 131-140`). It returns the **distinct non-empty** values, for example `[True, False]`. Conditions only compare scalars (`_conditions.is_scalar_value`), so testing a list cell would need text-matching on its Python repr. That is fragile and could be silent-wrong.

## Gate outputs

- `ruff check` on the 7 changed `.py` files: `All checks passed!`
- `scripts/pack_lint.py services/runtime/workforce_seed/packs/library-ict-sales.json --json`: `"ok": true`, `findings: []`, exit 0.
- Fixture gate: `validate_server('ict-order-read')` OK, annotations = `expected_annotations`. Every record passes `resolve_output` + `jsonschema.validate`:
  ```
  X-MOCK-1      keys=11 orderCode='ICT-MOCK-0800' payments=[('PAY-MOCK-0800', True, 0)]
  ICT-MOCK-0801 keys=11 payments=[('PAY-MOCK-0801', True, 0)]
  ICT-MOCK-0802 keys=11 payments=[('PAY-MOCK-0802', False, 3120000)]
  ICT-MOCK-0803 keys=0  (= {})
  ICT-MOCK-0804 keys=10 payments=<absent>
  ICT-MOCK-0805 keys=11 payments=[('PAY-MOCK-0805A', True, 0), ('PAY-MOCK-0805B', False, 4990000)]
  9-19 digit runs: []
  ```
  `run_call` on 0803 returns `output={}`. The contract trial passes (signature above).
- **Generators.** They cannot run in the real tree until Stage 2 is done. `build_mcp_requirements.py` and `build_mcp_tool_contracts.py` exit 1 with `tools without a catalog entry or a contract fixture: [('lc-order-read', …), ('lc-payment-read', …)]`, because the W2 pack, draft, authoring file and bindings (Stage 2) still use the LC tools.
  - So both ran in a scratch copy of the tree in which only those 4 Stage-2 files were `origin/ci` versions. Two runs, byte-identical:
    ```
    {"systems": 41, "tools": 108, "reads": 82, "writes": 26, "deferred": 33, "external": 1, "workflows": 66}
    {"systems": 41, "tools": 117, "reads": 91, "writes": 26, "workflows": 66}
    mcp-requirements.html 7c711632f46119d352068a29c9189042
    mcp-requirements.xlsx c6622fa0b6be4afb6b11c854ebc92ebf
    mcp-tool-contracts.html fe8271e5f13020cd80c5a8eb5fb95e5c
    ```
  - The 3 outputs were copied into the worktree.
  - **Stage 2 must rerun both generators in the real tree after the W2 pack switches to ict-order-read**, because the workflow-use columns change. Stage 3 must rerun them again after editing `open-questions-hr-ams.md`, which `mcp-tool-contracts.html` embeds.
- Grep gate (`git ls-files -mo --exclude-standard`, minus `docs/_handoff/`, the spec, the 3 W2 pack files, `dwf-tool-bindings.json`, the 2 golden jsonl files and `test_s3_w2_*.py`) still lists these files, all owned by later stages:
  - `scripts/e2e/fixtures/pack_goldens.json`: lane ref text (Stage 3).
  - `services/tests/test_pack_golden_lane.py`: asserts `company_sso_servers == ["lc-order-read", "lc-payment-read"]`, derived from the W2 pack (Stage 2/3).
  - `docs/integrations/open-questions-hr-ams.md`: the AM-02 line (Stage 3).
  - `docs/integrations/mcp-tool-contracts.html`: it only embeds that open-questions line, and is clean once Stage 3 edits it and regenerates.

  Every Stage-1 file is clean.
- Offline pytest `--noconftest -o addopts=''`:
  - Touched files + `test_pack_sync_plan.py` (`test_ict_sales_library_defs`, `test_mcp_mock_catalog`, `test_mcp_conformance_checker`, `test_mcp_catalog_aegis`, `test_dwf_pack_from_template`, `test_pack_sync_plan`):
    - Real tree: **7 failed, 524 passed, 1 skipped, 15 errors**.
    - Scratch copy with the 4 Stage-2 files at `origin/ci`: **528 passed, 1 skipped, 15 errors**.
    - The 7 failures are caused by the Stage-2 files that are not yet converted:
      - `test_every_bound_tool_has_a_fixture[lc-order-read-getOrderByOrderCode | lc-payment-read-getPaymentHistory | lc-payment-read-getPaymentRequest]`: the bindings still name LC.
      - `test_dwf_pack_from_template::{test_draft_is_schema_valid_and_passes_loader_offline_checks, test_mcp_usages_carry_the_owner_credential_requirement, test_approvals_stay_human_and_gate_every_l3_write, test_every_approval_upstream_of_a_write_is_an_enforced_gate}[ams-w2-order-payment-investigation]`: KeyError on the removed LC library skill.
    - The 15 errors are only missing PG fixtures: `pg_conn` ×11 and `pg_store` ×4, all in `test_mcp_catalog_aegis.py` (`TestRefreshCatalogAegis` ×5, `TestSeedAegisServer` ×4, 6 module tests).
  - Wider set (`test_dwf_library_defs`, `test_dwf_pack_lint`, `test_mcp_mock_{catalog,contract,credentials,list_tools,multi_server,records,reflects,scan_samples,verified_against}`, `test_mcp_requirements_doc`, `test_mcp_tool_contracts_doc`, `test_pack_lint_display_labels`, `test_wf_readiness`):
    - Real tree: 4 failed, 649 passed, 8 skipped, 16 errors. The failures are the 3 `test_every_bound_tool_has_a_fixture` above + `test_builder_is_deterministic`. The errors are 7 × `pg_store` + 9 × generator `SystemExit` (the stale W2 pack).
    - Scratch copy: **659 passed, 8 skipped, 7 errors (all `pg_store`)**.
  - Net: Stage 1 adds no failure of its own. All the rest is the Stage-2 input.

## For Stage 2 (checklist)

- Bindings `INC-08.1#1` / `#2` → `ict-order-read` `[getOrderByOrderCode]`. Map #2 to the `rule_check_summary` aggregation, or keep #2 on the same tool; this is the generator's choice. Note: the generator binds MCP rows to tools, so the summary step may need to come from the overlay.
- Pack `mcp_servers`: `ict-order-read`, L0, `transport aegis`, `token_strategy user`, base_url as above. `workflow_tenants.wf_ams_inc_08_1 = ["fptshop"]`.
- `test_s3_w2_pack.py` `LIBRARIES`: `library-lc-sales` → `library-ict-sales`.
- Goldens: 0801 paid, 0802 not_paid, 0805 partly_paid, 0803 no order (`{}`), 0804 no payments (key absent).
- Rerun both generators in the real tree (two runs, check the md5s).
