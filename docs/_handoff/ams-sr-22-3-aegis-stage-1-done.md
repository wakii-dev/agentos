# ams-sr-22-3-aegis — Stage 1 / agent B done (T-1)

> Spec `docs/specs/ams-sr-22-3-aegis.html` (R-4, AD-3/4/5/9) · orchestrator `docs/_handoff/ams-sr-22-3-aegis.md` · issue #2077.
> Worktree `tmp/wt-sr223`, branch `feat/2077-ams-sr-22-3-aegis`. Nothing committed, pushed or stashed. W1 / W2 packs untouched.
> Template: INC-15.1 stage 1 (`docs/_handoff/ams-inc-15-1-aegis-stage-1-done.md`): `mcp_lc_rsa_order_customer_read_get_order_customer` + `lc-rsa-order-customer-read.json` + `mcp-mock-lc-rsa-order-customer-read`.
> Contract source: `connectors/aegis` `origin/main:kong-routes/apis/lc-rsa-ecom-api/tools.yaml` (tool `getOrderInvoice`, `response.select`) + `openapi.yaml` (`InvoiceIntegrationResponse200`), read 2026-11-14.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-lc.json` | pack 1.2.0 → **1.3.0**. Adds 1 `_comment` line and 1 new entry at the end, by text splice. Earlier entries are byte-identical: the diff's only `-` lines are the version line and the last comment line, which gained a comma. The contract-trial signatures of the 8 earlier entries are unchanged (see the gates below). |
| `tools/mcp_mock/fixtures/lc-rsa-order-invoice-read.json` | **new** |
| `infra/eks/mcp-mocks.yaml` | adds Deployment + Service `mcp-mock-lc-rsa-order-invoice-read`. It is a copy of `mcp-mock-lc-rsa-order-customer-read`: pod label `mcp-transport: aegis`, `--server lc-rsa-order-invoice-read`. The header list is updated. 62 YAML documents (was 60). |
| `docs/specs/_tools/dwf_catalog.py` | 1 server row: tenant `long_chau`, R / L0. It goes on the same line as the lc-rsa-order-read / -customer-read rows, so the file stays at **500 LOC** (budget 500, `-le`, no baseline needed). `test_every_fixture_tool_is_in_the_catalog` requires this row. |
| `docs/specs/_tools/dwf_server_notes.py` | 1 note |
| `services/tests/test_lc_order_invoice_library_defs.py` | **new**, 12 tests, 231 LOC |
| `services/tests/test_lc_library_defs.py` | pins pack_version 1.3.0 (docstring names the new test file) |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | the set of aegis-shaped keys now includes `lc-rsa-order-invoice-read` |
| `services/tests/test_lc_order_voucher_points_library_defs.py` | **Outside the brief's list. This edit was required.** The test pinned `pack_version == "1.2.0"` and `skills[-4:]`, so it went red once 1.3.0 appended an entry. It now finds the 4 INC-15.1 entries by index and checks they are still contiguous. The version pin lives in `test_lc_library_defs.py` + the new file. |

Not touched (they belong to Stage 2):
- `docs/integrations/mcp-requirements.{html,xlsx}` and `mcp-tool-contracts.html`.
- `docs/specs/_tools/dwf-tool-bindings.json`.
- the W2 pack.

## Skill (`1.0.0`, published, `fetch`, L0, credential `required`, `library_key mcp:lc-rsa-order-invoice-read.getOrderInvoice`)

`mcp_lc_rsa_order_invoice_read_get_order_invoice`. Input: `order_code`* (string) → aegis `orderCode` (path).

Outputs = the aegis select keys, in order. Types come from the openapi snapshot, which types every field, so there are no unions:

| # | output | type | aegis source |
|---|---|---|---|
| 1 | orderCode | string | datas.orderCode (**may be 24 digits**) |
| 2 | searchCode | string | datas.searchCode |
| 3 | shopCode | string | datas.shopCode |
| 4 | typeBill | string | datas.typeBill (CI: 01GTKT, 01/MTT) |
| 5 | form | string | datas.form |
| 6 | symBill | string | datas.symBill |
| 7 | numBill | string | datas.numBill |
| 8 | invoiceDate | string | datas.invoiceDate (YYYY-MM-DD) |
| 9 | invoiceType | integer | datas.invoiceType (raw code, AD-4) |
| 10 | nature | integer | datas.nature |
| 11 | invoiceFormType | integer | datas.invoiceFormType |
| 12 | transType | string | datas.transType |
| 13 | status | integer | datas.status |
| 14 | statusCQT | integer | **datas.status_CQT** (raw code, AD-4) |
| 15 | paymentMethod | string | datas.paymentMethod |
| 16 | currency | string | datas.currency |
| 17 | totalBeforVAT | number | datas.totalBeforVAT (upstream spelling) |
| 18 | vatAmount | number | datas.vatAmount |
| 19 | totalBill | number | datas.totalBill |
| 20 | lines | array of {lineNum:int, itemCode, itemName, quantity:num, unit, price:num, vat:num, vatAmount:num, total:num} | datas.items |
| 21 | tax | array of {vat, totalBeforVAT, vatAmount, total} (numbers) | datas.tax |

## Contract notes for Stage 2

- **Every output is optional.** GJSON omits a missing field, and the tool's output_schema has `required: []` with nullable types. Read every field through a guard or `${ref?}`.
- **No official invoice = a 200 REDUCED answer, not an error.**
  - The backend answers 403 `EInvoiceIntegrationAPI:008`, and the service swallows it.
  - The reduced answer has no `numBill` / `symBill` / `invoiceDate` / `invoiceFormType` / `status`. Those keys are **absent**, not null.
  - Absent `numBill` ⇒ "chưa đọc được HĐ chính thức", never "chưa cấp" (AD-3).
  - Fixture …2202 is shaped exactly like this.
- **"Official" = `invoiceFormType == 2` AND `numBill` present** (AD-5). The answer can be a preview (`invoiceFormType 1`, no numBill): fixture …2203.
- **Unknown order = upstream 403 = tool error.** The schema does not declare it absent (no `x-agentos-absent-on`), because 403 also means "not permitted". The hub maps it to `not_permitted`, same as lc-rsa-order-read …1509. Fixture …2209.
- **24-digit orderCode (AD-9).** Fixture …2201 answers `orderCode` = path code + `"1"` (24 digits). Match on the code you sent, never on the answer's `orderCode`.
- **Codes are raw integers.**
  - Decode `status`, `invoiceFormType` and `nature` with a table (data).
  - Show `statusCQT` and `invoiceType` as raw codes.
  - Fixture …2205 has `status 9`, which is not in the status table ⇒ "mã chưa có nghĩa".
- The tool carries no buyer field. The buyer server is not used (OQ-7). A test pins this.
- Pack `mcp_servers` base_url for Stage 2: `http://mcp-mock-lc-rsa-order-invoice-read.agentos.svc.cluster.local:8000/mcp/lc-rsa-order-invoice-read`.
- `verified_against` is `null`. The wire is aegis (no annotations / outputSchema / structured content).

## Fixture cases (synthetic)

Order code = `99001` + zero padding + case, 23 digits, e.g. `99001000000000000002201`.

| Case | Answer |
|---|---|
| …2201 | **official**:<br>• invoiceFormType 2, status 3, nature 1, statusCQT 0, invoiceType 1<br>• typeBill 01GTKT, form "1", symBill C26MLC, numBill **0000123**, invoiceDate 2026-11-02, searchCode MOCK2201ABC<br>• totals 140000 / 8200 / 148200, 2 lines (5 % and 8 %), 2 tax rows<br>• **orderCode = path code + "1" (24 digits)** |
| …2202 | **reduced**: only orderCode, shopCode, currency, totalBill. No numBill. |
| …2203 | **preview**: invoiceFormType 1, status 1, no numBill / invoiceDate, the other keys present |
| …2204 | official, **status 4 (đã huỷ), nature 2 (thay thế)**, numBill 0002204 |
| …2205 | official with **unknown status 9**, numBill 0002205 |
| …2209 | **upstream 403 tool error**: `call failed, status: 403, … OMS_ORDER_NOT_FOUND …` |
| any other | default …2200: official, **every key present** (contract trial) |

## Gate outputs

- **ruff** on the 7 touched `.py` files: `All checks passed!`
- **Fixture loads:** `json.load` ok.
- **`validate_fixture(expected_key="lc-rsa-order-invoice-read")`:** ok.
- **Canned answers:** all 6 non-error answers validate against output_schema after `hub_view` + `contract_view`. The default answer has every key: True.
- **Contract trial, all 9 library-lc entries.** The 8 earlier signatures match the INC-15.1 handoff (unchanged).

  | skill_id@version | signature (16) |
  |---|---|
  | mcp_lc_order_read_get_order_by_order_code@1.0.0 | deaf6d840051c322 |
  | mcp_lc_payment_read_get_payment_request@1.0.0 | 1891eda114c8d96c |
  | mcp_lc_payment_read_get_payment_history@1.0.0 | 01a7f06390fb6e07 |
  | mcp_lc_payment_read_get_payment_history@1.1.0 | fc716849e05998cc |
  | mcp_lc_rsa_order_read_get_order_history@1.0.0 | f362779e4f91fab2 |
  | mcp_lc_rsa_order_customer_read_get_order_customer@1.0.0 | 90acac214b5428d7 |
  | mcp_lc_voucher_read_get_voucher_by_series_code@1.0.0 | edaebd21b103056f |
  | mcp_lc_loyalty_point_read_get_point_transactions_by_phone@1.0.0 | c6d0cb3d88234c30 |
  | **mcp_lc_rsa_order_invoice_read_get_order_invoice@1.0.0** | **61bdce7cc7839954** |

- **pack_lint** (`scripts/pack_lint.py services/runtime/workforce_seed/packs/*.json --json`):
  - Branch: 61 packs, 3 findings. Clean origin/ci baseline: 61 packs, 2 findings.
  - The 1 extra finding is in `ams-w1-ticket-coordination`: *"allowed target 'wf_ams_sr_22_3' is not a workflow of this worker nor of any known worker pack"*.
  - That finding comes from agent W's parallel W1 edit. It goes away when Stage 2 adds `wf_ams_sr_22_3`, and it is **not from this slice**.
  - `library-lc.json`: `ok: true`, `findings: []`.
- **`scripts/check_pack_versions.py --base origin/ci services/runtime/workforce_seed/packs/library-lc.json`:** rc 0.
- **secret scan** (`bash scripts/secret-scan.sh <10 touched files>`): `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- **Offline pytest** (`--noconftest -o addopts=''`), new file + 26 related files:
  - `test_lc_*`, `test_ict_sales_library_defs`, `test_dwf_library_defs`, `test_wl_orders_library_defs`
  - `test_mcp_mock_*` ×9, `test_mcp_conformance_checker`, `test_mcp_catalog_aegis`, `test_kind_aegis_egress`
  - `test_mcp_requirements_doc`, `test_mcp_tool_contracts_doc`, `test_pack_sync_plan`, `test_dwf_pack_from_template`, `test_wf_readiness`, `test_dwf_pack_lint`, `test_pack_catalog_reseed`

  | Tree | Failed | Passed | Skipped | Errors |
  |---|---|---|---|---|
  | Branch | 11 | 1254 | 13 | 25 |
  | Clean `origin/ci` worktree (`/tmp/wt-base-2077`, same files minus the new one; removed after) | 11 | 1239 | 13 | 25 |

  - The FAILED + ERROR lists are **identical** (`diff` empty), so they are pre-existing:
    - `test_dwf_pack_from_template` ×8
    - `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`
    - `test_mcp_tool_contracts_doc::…committed_file_is_current`
    - `test_wl_orders_library_defs::test_every_family_row_is_answered_by_a_definition_on_its_server`
  - The 25 errors are PG fixtures only.
  - The new file plus the 2 lc library files: **80 passed**.
- **EKS PG run: not run.** `KUBECONFIG=~/.kube/agentos-eks-dev.yaml DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <8 files> -n 4 -ra` stopped at once with `✗ kube context eks-agentos-dev not found (KUBECONFIG=/home/hungnt49/.kube/agentos-eks-dev.yaml)`.
  - `kubectl` is not installed on this machine (`kubectl: command not found`).
  - Rerun once the tooling is there:
    ```
    scripts/test-eks.sh services/tests/test_lc_order_invoice_library_defs.py services/tests/test_lc_library_defs.py services/tests/test_lc_order_voucher_points_library_defs.py services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_conformance_checker.py services/tests/test_dwf_library_defs.py services/tests/test_wl_orders_library_defs.py services/tests/test_mcp_catalog_aegis.py -n 4 -ra
    ```

## Not verified

- The real CI answer through AgentOS (`verified_against` null). The types are from the openapi snapshot, which was written from Log Center answers.
- The reduced answer's exact key set on CI: the fixture assumes orderCode, shopCode, currency, totalBill. Stage 2 must rely only on `numBill` / `invoiceFormType` being absent.
- The 25 PG-fixture tests with this change (EKS run blocked, above).
- The mock pod on EKS: it is not deployed. `install-all.sh` applies `mcp-mocks.yaml` at Stage 3.
