> Superseded 2026-11-02 by draft 3 (RSA ICT): see ams-inc-08-1-aegis-ict-stage-1-done.md.
# ams-inc-08-1-aegis — Stage 1 done (tool layer: T-1 + T-2)

> Spec `docs/specs/ams-inc-08-1-aegis.html` · orchestrator `docs/_handoff/ams-inc-08-1-aegis.md` · issue #1718
> Worktree `tmp/wt-1718`, branch `feat/1718-inc-08-1-aegis`. Nothing committed or pushed; the real index is untouched.
> Template: commit `4b532fc7` (WF-HR-12 v2.1 on aegis `lc-inside-hr`).

## Files changed

| File | Change |
|---|---|
| `docs/specs/_tools/dwf_catalog.py` | `SERVERS` + `lc-order-read` (1 tool) and `lc-payment-read` (2 tools), after `lc-inside-hr`. Two `]` / `SERVERS += [` lines merged so the file stays at **500 LOC** (budget 500, no baseline row). No behaviour change: `SERVERS` is the same list either way. `SYSTEM_MAP` untouched (the template did not change it; "RSA" / "RSA Thuốc" stay mapped as they are, the binding rows are stage 2). |
| `docs/specs/_tools/dwf_server_notes.py` | `SERVER_NOTES` for both servers. `lc-inside-hr` has one, and catalog display names must not carry "aegis" (`_pack_lint_labels`, test `test_pack_lint_display_labels.py`). |
| `tools/mcp_mock/fixtures/lc-order-read.json` | new |
| `tools/mcp_mock/fixtures/lc-payment-read.json` | new |
| `infra/eks/mcp-mocks.yaml` | Deployment + Service `mcp-mock-lc-order-read` and `mcp-mock-lc-payment-read` (one pod each, `--server <key>`, pod label `mcp-transport: aegis`), copied from `mcp-mock-lc-inside-hr`; the header list is updated. |
| `services/runtime/workforce_seed/packs/library-lc-sales.json` | new library pack, 3 published skills |
| `services/tests/test_lc_sales_library_defs.py` | new (180 LOC) |
| `services/tests/test_mcp_catalog_aegis.py` | + `test_lc_sales_mocks_publish_the_aegis_wire` (parametrised over both servers) |
| `services/tests/test_mcp_mock_catalog.py` | the set of aegis-shaped mocks (outside the contract) gets both servers |
| `services/tests/test_mcp_conformance_checker.py` | same set, conformance side |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated (see "Generators") |

## Server and skill ids

| Server | Tool | Argument (required) | skill_id | library_key |
|---|---|---|---|---|
| `lc-order-read` | `getOrderByOrderCode` | `orderCode` | `mcp_lc_order_read_get_order_by_order_code` | `mcp:lc-order-read.getOrderByOrderCode` |
| `lc-payment-read` | `getPaymentRequest` | `paymentRequestCode` | `mcp_lc_payment_read_get_payment_request` | `mcp:lc-payment-read.getPaymentRequest` |
| `lc-payment-read` | `getPaymentHistory` | `paymentCode` | `mcp_lc_payment_read_get_payment_history` | `mcp:lc-payment-read.getPaymentHistory` |

Every skill has `version 1.0.0`, `status published`, `credential required`, `delegation_level L0`, `skill_type fetch`, and one op `kind fetch`, `source mcp`, `idempotency none`. Inputs are snake case and map to the aegis camelCase argument: `order_code → orderCode`, `payment_request_code → paymentRequestCode`, `payment_code → paymentCode`. This is how `mcp_lc_inside_hr_get_resigned_employees` maps `from_date → fromDate`. Outputs are every property of the tool's `output_schema`, in order, with the non-null type. Contract signatures from `trial()` on the mock:

```
mcp_lc_order_read_get_order_by_order_code ff325cac4e1934277d88976b3fc02fd260f48fc6dceed563e824f63dfa4ee035
mcp_lc_payment_read_get_payment_request 118af0760b1cd70f94ee3643190c4e3f01eee9ac7b10a6a11096376351f7e8b8
mcp_lc_payment_read_get_payment_history 7725b829a84ec1b38cabc4db61afe44e5bd5443c717cd02237eea58e2e0bdcc3
```

## Output schemas as written (platform contract = aegis `response.select`, MR !74 @ b45137d)

All three tools: `effects read`, `delegation_level L0`, `idempotency none`, `annotations {readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true}` (= `contract.expected_annotations`), `input_schema` with `additionalProperties: false`. The wire is aegis's: `{mcp_path: /mcp/<server>, annotations: false, output_schema: false, structured_content: false}`. There is no `credential_headers`, same as `lc-inside-hr`.

- **getOrderByOrderCode**: `required ["count"]`, `additionalProperties false`.
  - `count`: integer ≥ 0.
  - Nullable, not required (`["<t>", "null"]`): `orderCode`, `orderStatusName`, `orderType`, `orderChanel`, `shopCode`, `shopName`, `createdDate`, `modifiedDate`, `commitTime`, `paymentRequestCode` (string); `orderStatus`, `payment`, `fulfilment`, `shipment` (integer); `totalBill`, `total`, `totalDiscount` (number).
  - `count` 0 means no order, and the other fields are absent.
- **getPaymentRequest**: `required ["paymentRequestCode", "paymentCode"]`, `additionalProperties false`.
  - `paymentRequestCode`: string.
  - `paymentCode`: string | null. A missing code is the R-3 degrade.
  - Nullable: `orderCode`, `createdDate`, `modifiedDate` (string); `totalPayment` (number); `typePayment`, `status`, `paymentRequestStatus` (integer); `isRepayment` (boolean).
- **getPaymentHistory**: `required ["paymentCode", "isPayment", "remainingAmount"]`, `additionalProperties false`.
  - `paymentCode`: string. `isPayment`: boolean, never null (it is the verdict). `remainingAmount`: number.
  - Nullable: `paymentRequestCode`, `paymentDate`, `createdDate`, `shopCode` (string); `isPaymentRequest`, `status` (boolean); `type` (integer); `total`, `totalRealAmount` (number).
  - `methods`: object | null, `additionalProperties false`, with `{cash, card, transfer, eWallet, eWalletOnline, voucher, cod, installment, debtSale, qr}`, each integer | null.

There is no customer, receiver, employee, card-number or bank field anywhere. `methods.card` is a transaction **count**, as the boundary contract defines it. The test `test_no_personal_card_or_bank_field_crosses_the_boundary` checks this.

## Fixture records → golden cases (stage 2)

Each tool uses `fixture_by_argument` = its one argument.

| Golden case | order (`lc-order-read`) | request (`lc-payment-read`) | history (`lc-payment-read`) |
|---|---|---|---|
| (a) paid | `LC-MOCK-0801`: count 1, `orderStatus 4 "Hoàn tất"`, `payment 1`, totalBill 245000, total 235000, discount 10000, `paymentRequestCode PR-MOCK-0801` | `PR-MOCK-0801` → `paymentCode PC-MOCK-0801`, totalPayment 235000 | `PC-MOCK-0801`: `isPayment true`, totalRealAmount 235000, `remainingAmount 0`, methods cash 1 + qr 1 |
| (b) not paid | `LC-MOCK-0802`: count 1, `orderStatus 1 "Chờ thanh toán"`, `payment 0`, totalBill 312000, `PR-MOCK-0802` | `PR-MOCK-0802` → `PC-MOCK-0802`, totalPayment 312000 | `PC-MOCK-0802`: `isPayment false`, totalRealAmount 0, `remainingAmount 312000`, paymentDate null |
| (c) no order | `LC-MOCK-0803`: `{"count": 0}` only | — | — |
| (d) no request code | `LC-MOCK-0804`: count 1, `paymentRequestCode null` | — | — |
| default (any other code) | `LC-MOCK-0800`: paid, `PR-MOCK-0800` | `PR-MOCK-0800` → `PC-MOCK-0800` | `PC-MOCK-0800`: paid by card |

The default exists so the contract trial (argument `X-MOCK-1`) sees every declared output. A golden must name one of the 0801–0804 codes. The `_comment` of each fixture documents the codes. The integer codes (`orderStatus`, `payment` …) are placeholders, not the system's enumeration.

## Decisions

1. **Token strategy.** The catalog token column is `"user (token người dùng, aegis đổi sang lc-sso)"`, verbatim from `lc-inside-hr` / `lc-leave`. Library `credential: "required"`, as `mcp_lc_inside_hr_get_resigned_employees`. Tenant hint `long_chau` (already in the catalog vocabulary). The pack-level `mcp_servers` row (`transport: aegis`, base_url → mock Service) belongs to the worker pack and is stage 2. Its base_url should be `http://mcp-mock-lc-order-read.agentos.svc.cluster.local:8000/mcp/lc-order-read` (and the same shape for payment), following `hr-bhxh-decrease.json`.
2. **`x-agentos-absent-on`: not declared** on any of the three tools.
   - `absent_output` (`services/runtime/tools/mcp_aegis_result.py`) only answers a contract whose required fields are all arrays. Our required fields are scalars, so a declaration would never fire.
   - The jira pattern for scalar objects (`jira_get_user_access`: no required fields + `x-agentos-presence: found`) would add a `found` field that is not in aegis's `response.select`.
   - aegis's answer to an unknown code (404? 200 empty?) cannot be known before a probe.
   - Result: an unknown payment code stays a tool error (fail loud). Stage 2 never calls payment with an empty or null code (R-3 degrade). The order tool needs no absent contract, because `count 0` is its own "not found".
3. **Pack name `library-lc-sales`** (the name the brief suggested). Library packs are named per system family (`library-inside`, `library-atlassian-aegis`, `library-rsa`). Both servers are Long Châu sales back-office reads (order + payment), and spec T-8 will add more LC sales-tier aegis servers.
4. **Deployment `ho_shared` `[fptshop, long_chau]`**, like every one of the 40 shipped library packs, including HR-12's `library-inside`, whose `lc-inside-hr` is also Long Châu-only.
   - A definition is inert in a tenant without a server row.
   - The INC-08.1 tenant scope is the worker pack's `deployment.workflow_tenants` (stage 2: `wf_ams_inc_08_1: [long_chau]`).
   - A long_chau-only library could break an `ho_shared` worker pack that resolves library rows per deployment tenant. That risk is not verified, so the convention was kept.
5. **Mock pods: one per server**, as for `lc-inside-hr`. Not one shared pod like `mcp-mock-atlassian`: no read here reflects a write of the same run, so there is no shared-state reason to put them together.
6. **Fixture descriptions are ours, not verbatim aegis.** There has been no `tools/list` probe (aegis !74 is not delivered on CI). Tool names and input schemas follow the MR. `verified_against` stays absent (never verified). This is noted in each `_comment`.
7. **Catalog file size.** It was exactly 500 LOC. I merged the redundant `]` / `SERVERS += [` boundary before the `fptshop-web` block (−2 lines) and wrote each new server on one line (+2), so the file stays at 500. The commit hook would block 501.

## `lc-inside-hr` places, mirrored or not

| Place | Mirrored? | Why |
|---|---|---|
| `dwf_catalog.SERVERS` | yes | T-1 |
| `dwf_server_notes.SERVER_NOTES` | yes | the internal note lives here, not in the display label |
| `tools/mcp_mock/fixtures/<server>.json` | yes | T-1 |
| `infra/eks/mcp-mocks.yaml` Deployment + Service | yes | T-1 |
| `infra/helm/agentos-api/values-{local,dev-eks}.yaml` egress | **no change needed** | The rule selects pods by the label `mcp-transport: aegis` on port 8000, not by name. The new pods carry the label. |
| `infra/helm/agentos-mcp-gateway/values-local.yaml` targets | **no** | `lc-inside-hr` is not there. Aegis servers are dialled directly, not through the gateway (`test_the_gateway_registers_every_mock_server` covers only contract keys). |
| `library-inside.json` skill | yes, as the new pack | T-2 |
| `test_mcp_mock_catalog` / `test_mcp_conformance_checker` / `test_mcp_catalog_aegis` | yes | template tests |
| `test_s2a_library_defs.py` | no | HR-12 removed its old skill there. Not applicable here, the new test file covers ours. |
| `test_wf_readiness.py`, `hr-bhxh-decrease.json`, golden, spec `hr-12-…`, `inside-hr-api-requests.md` | no | workflow / pack / HR-specific (stage 2 or not ours) |
| `docs/integrations/*` | regenerated | T-1/T-2 docs |

## Gate outputs (verbatim)

`../../.venv/bin/ruff check docs/specs/_tools/dwf_catalog.py docs/specs/_tools/dwf_server_notes.py services/tests/test_lc_sales_library_defs.py services/tests/test_mcp_catalog_aegis.py services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_conformance_checker.py`
```
All checks passed!
```

`../../.venv/bin/python scripts/pack_lint.py services/runtime/workforce_seed/packs/library-lc-sales.json --json` (exit 0)
```
{
  "ok": true,
  "packs": [
    {
      "pack": "services/runtime/workforce_seed/packs/library-lc-sales.json",
      "pack_id": "library-lc-sales",
      "ok": true,
      "findings": []
    }
  ]
}
```

Fixture gate: `validate_server` + every record through `run_call` + `jsonschema.validate` against `output_schema` + annotations = `expected_annotations` + no 9–19-digit runs:
```
OK lc-order-read.getOrderByOrderCode(orderCode=X-MOCK-1) -> count=1, paymentRequestCode='PR-MOCK-0800'
OK lc-order-read.getOrderByOrderCode(orderCode=LC-MOCK-0801) -> count=1, paymentRequestCode='PR-MOCK-0801'
OK lc-order-read.getOrderByOrderCode(orderCode=LC-MOCK-0802) -> count=1, paymentRequestCode='PR-MOCK-0802'
OK lc-order-read.getOrderByOrderCode(orderCode=LC-MOCK-0803) -> count=0
OK lc-order-read.getOrderByOrderCode(orderCode=LC-MOCK-0804) -> count=1, paymentRequestCode=None
OK lc-payment-read.getPaymentRequest(paymentRequestCode=X-MOCK-1) -> paymentRequestCode='PR-MOCK-0800', paymentCode='PC-MOCK-0800'
OK lc-payment-read.getPaymentRequest(paymentRequestCode=PR-MOCK-0801) -> paymentRequestCode='PR-MOCK-0801', paymentCode='PC-MOCK-0801'
OK lc-payment-read.getPaymentRequest(paymentRequestCode=PR-MOCK-0802) -> paymentRequestCode='PR-MOCK-0802', paymentCode='PC-MOCK-0802'
OK lc-payment-read.getPaymentHistory(paymentCode=X-MOCK-1) -> paymentRequestCode='PR-MOCK-0800', paymentCode='PC-MOCK-0800', isPayment=True, remainingAmount=0
OK lc-payment-read.getPaymentHistory(paymentCode=PC-MOCK-0801) -> paymentRequestCode='PR-MOCK-0801', paymentCode='PC-MOCK-0801', isPayment=True, remainingAmount=0
OK lc-payment-read.getPaymentHistory(paymentCode=PC-MOCK-0802) -> paymentRequestCode='PR-MOCK-0802', paymentCode='PC-MOCK-0802', isPayment=False, remainingAmount=312000
fixtures valid
```
Contract trial (`contract_trial.trial` on `tools.mcp_mock`): the three signatures above, no error.

`python -c "import ast,sys; …" <4 changed/new test files>` → `ast ok 4`

Generators, two runs. The second run prints the same counts and gives byte-identical md5s:
```
{"systems": 42, "tools": 110, "reads": 84, "writes": 26, "deferred": 33, "external": 1, "workflows": 66}
{"systems": 42, "tools": 119, "reads": 93, "writes": 26, "workflows": 66}
MD5 (docs/integrations/mcp-requirements.html) = 6709694b723d117d4f1bf2e02cc60d2d
MD5 (docs/integrations/mcp-requirements.xlsx) = 05252b17781d37503f53c9491c3ccf35
MD5 (docs/integrations/mcp-tool-contracts.html) = 93abf86698c7c8c4146e3a530436a032
```
After run 2, `git status --short docs/integrations` shows the same 3 `M` files and nothing else.

**Pre-existing drift.** On a clean `HEAD` worktree (2a27ea61), the generators already change all three files. The causes are the shortened catalog labels of `66c88e5a` (e.g. "Jira (aegis, đọc)" → "Jira (đọc)") and a W1-02 comment template. On HEAD, `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current` **fails**; on this branch it passes. So the regenerated docs also carry that drift fix. It is unavoidable: the generator writes whole files.

`bash scripts/lint-guardrails.sh --staged`, run on a **temporary index** (`GIT_INDEX_FILE` = a copy in the scratchpad; the real index is untouched): size, config scatter, CORS, SQLite, path traversal, error handling, D-1, D-2, db_pool, T-20 legacy names all PASS, `ALL CLEAN`. `scripts/secret-scan.sh <changed files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

Offline pytest (`pytest --noconftest -o addopts=''`) on 23 related files: mock catalog/contract/list-tools/multi-server/credentials/verified-against, conformance, aegis catalog, display labels, requirements + tool-contracts docs, dwf library defs, s1 defs, pack_from_template, dwf pack_lint, s1c route support, wf_readiness, image tool contracts, worker-pack schema, atlassian aegis defs, wl orders defs, s2a defs, usage token strategy, and the new file.
- Branch: `1037 passed, 10 skipped, 28 errors`. All 28 errors are missing PG/LLM fixtures (`pg_conn` 11, `pg_store` 14, `self_hosted_llm` 3).
- Clean HEAD: `1 failed, 1024 passed, 10 skipped, 28 errors`. The 1 failure is the stale-doc test above, and the error list is identical.
- Net: no new failure, one fixed.

`git diff --stat`: only the files listed above. New files: `library-lc-sales.json`, `test_lc_sales_library_defs.py`, two fixtures, and this handoff. The spec and orchestrator file were already untracked before the stage.

## Not verified

- The full pytest suite on PG (EKS Job / GitLab pipeline): the PG-backed tests of the touched files did not run here (`test_mcp_catalog_aegis` seed/refresh, the library install lifecycle).
- aegis MR !74's real `tools/list` (descriptions, exact nullability, which fields aegis omits vs sends null, the status for an unknown code): aegis is not delivered on CI.
- The mock pods on dev EKS (no EKS access from this machine). The YAML parses, and each Deployment carries `mcp-transport: aegis`.
- Whether a long_chau-only library deployment would also have worked (decision 4).

## For stage 2

- Bind `INC-08.1#1/#2` to `lc-order-read.getOrderByOrderCode`, `lc-payment-read.getPaymentRequest` and `lc-payment-read.getPaymentHistory` in `dwf-tool-bindings.json`. The catalog rows exist.
- The worker pack `mcp_servers` rows need `transport: aegis` and the mock base_urls above.
- Treat `paymentRequestCode` / `paymentCode` `""` and `null` as missing (degrade, R-3). Never call payment with them.
- `count == 0` means no order. Every other order field is then absent, so a step that reads `${s01.paymentRequestCode}` must be guarded by `count`.
