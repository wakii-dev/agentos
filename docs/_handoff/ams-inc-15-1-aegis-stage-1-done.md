# ams-inc-15-1-aegis — Stage 1 / agent B done (T-5)

> Spec `docs/specs/ams-inc-15-1-aegis.html` (Draft 3) · orchestrator `docs/_handoff/ams-inc-15-1-aegis.md` · issue #2032.
> Worktree `tmp/wt-2032`, branch `feat/2032-ams-inc-15-1-aegis`. Nothing committed, pushed or stashed. W2 pack untouched (Stage 2).
> Template: `mcp_ict_order_read_get_order_by_order_code` + `ict-order-read.json` + `mcp-mock-ict-order-read` (ams-inc-08-1-aegis-ict-stage-1-done.md).

## Deviation: the 4 skills live in `library-lc.json`, not library-rsa / -promotion / -outbound-fsell

- `library-lc` is the existing pack of **Long Châu reads served by aegis**: lc-order-read and lc-payment-read, with `skill_id = mcp_<server>_<tool>`. Our 4 servers are LC aegis servers too.
- `library-lc` is already installed beside the W2 pack in `test_pack_catalog_reseed.py`.
- `library-rsa` / `-promotion` / `-outbound-fsell` are the mock-era "family" packs: `skill_id = mcp_<family>_<tool>`, family servers `rsa-*` / `promotion` / `outbound-fsell`.
  - `test_wl_orders_library_defs.py` pins their exact skill sets, pack_version `1.2.0` / `1.0.0`, and `FAMILY_SERVERS`. Adding aegis skills there would break those pins, and the skills would not follow the family naming rule.
- The ict precedent did the same thing: a dedicated aegis library pack (`library-ict-sales`), not `library-rsa`.
- **Stage 2:** add `"library-lc"` to `LIBRARIES` in `test_s3_w2_pack.py`. The spec §Design row "library-rsa.json, library-promotion.json, library-outbound-fsell.json" should read `library-lc.json` (orchestrator: update the spec).

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-lc.json` | pack 1.1.0 → **1.2.0**. Adds 1 `_comment` line and 4 new entries at the end (text splice). Earlier entries are byte-identical (diff: only the version line and the comment array's last line gained a comma). |
| `tools/mcp_mock/fixtures/lc-rsa-order-read.json` | **new** |
| `tools/mcp_mock/fixtures/lc-rsa-order-customer-read.json` | **new** |
| `tools/mcp_mock/fixtures/lc-voucher-read.json` | **new** |
| `tools/mcp_mock/fixtures/lc-loyalty-point-read.json` | **new** |
| `infra/eks/mcp-mocks.yaml` | 4 Deployments + Services `mcp-mock-<key>`, a copy of `mcp-mock-ict-order-read` (pod label `mcp-transport: aegis`, `--server <key>`). Header list updated. |
| `docs/specs/_tools/dwf_catalog.py` | 4 server rows in 2 lines, tenant `long_chau`, R / L0 (customer + points `L0 (PII)`). The file is now 499 LOC (budget 500). **Required:** `test_every_fixture_tool_is_in_the_catalog` fails for an aegis fixture tool that has no catalog row. |
| `docs/specs/_tools/dwf_server_notes.py` | 4 notes |
| `services/tests/test_lc_order_voucher_points_library_defs.py` | **new**, 47 tests |
| `services/tests/test_lc_library_defs.py` | pack_version 1.2.0. The INC-03.1 entries stay pinned as the prefix of the pack. |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | the set of aegis-shaped keys now includes the 4 new keys (as in the precedent) |

Not touched: `docs/integrations/mcp-requirements.{html,xlsx}` and `mcp-tool-contracts.html`.
- **Stage 2 must regenerate them** after the W2 pack switches servers, as in the precedent.
- `test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current` is already red on the `origin/ci` baseline.

## Skills (all `1.0.0`, published, `fetch`, L0, credential `required`, `library_key mcp:<server>.<tool>`)

| skill_id | inputs → aegis args | outputs (= aegis select keys, in order) |
|---|---|---|
| `mcp_lc_rsa_order_read_get_order_history` | `order_code`* → `orderCode`, `shop_code` → `shopCode` | 28 keys:<br>• order: orderCode, orderStatus:int, orderStatusName, orderType, orderChanel, shopCode, shopName<br>• times: createdDate, modifiedDate, commitTime<br>• reasonCancel, createdBy, modifiedBy<br>• amounts: total, totalDiscount, totalVoucher, totalTax, totalBill, remain, amountCOD<br>• isCOD:boolean (union boolean / string)<br>• voucherSerials:array, timeline:array, lines:array, promotions:array, employees:array<br>• payment:object, shipment:object |
| `mcp_lc_rsa_order_customer_read_get_order_customer` | `order_code`* → `orderCode` | orderCode, custCode, custName, phone |
| `mcp_lc_voucher_read_get_voucher_by_series_code` | `series_code`* → `seriesCode` | `items`:array of {name, voucherType, voucherTypeName, channelCode, channelCodeName, code, codeName, codeDiscountPercent, codePrice, codeMaxDiscountAmount, codeDiscountTypeName, sourceSeriesCode, series[{seriesCode, status, statusName, history[{typeFunction, typeFunctionName, usedDate, creationTime, orderCode, shopCode, shopName, paymentCode, note}]}]}<br>`found`:boolean |
| `mcp_lc_loyalty_point_read_get_point_transactions_by_phone` | `customer_phone`* → `customerPhone`, `skip_count` → `skipCount` (int ≥ 0), `max_result_count` → `maxResultCount` (int 1–1000) | `totalCount`:int<br>`items`:array of {transactionCode, description, fromSystem, transactionType:int, transactionCodeType:int, transactionSubType:int, transactionDate, transactionAmount, transactionPoint, actualPoint, actualExpiredDate, shopCode, details[{code, name, unitName, quantity, price, finalPrice, point, voucherAmount, voucherPoint}]} |

`*` = required. An unbound optional input is left out of the call (resolve_step, like `size` of library-ict-log).

**Contract notes for Stage 2**
- Every output is optional (GJSON omits a missing field): read it through a guard or `${ref?}`.
- **voucherSerials is ABSENT** (not `[]`) when RSA kept no serial. Fixture 1502 shows this.
- The getVoucherBySeriesCode answer is a bare array, so the hub reads `{items}`.
- **Unknown serial (upstream 404) = data, not an error.** The tool's output_schema declares `x-agentos-absent-on: [404]` and `x-agentos-presence: found`, the existing jira / confluence mechanism (`mcp_aegis_result.absent_output`). Answer: `{items: [], found: false}`. Every other answer gets `found: true`. Stage 2 builds the "không tìm thấy" row from `found`.
- **Unknown or hidden order = upstream 403 = tool error.** It is not declared absent: a 403 also means "not permitted", and the hub maps it to `not_permitted`. Stage 2 decides how the WF degrades. It could be an Open Question to declare it absent; I did not do that.
- Output types:
  - Typed from the Catalyst openapi snapshot or your contract where they type a field.
  - Unions where nothing typed them (all unverified until T-8): `isCOD` boolean / string; `timeline.status`, `lines.lineNum`, `employees.step` / `orderCancelChannel`, `payment.methods.paymentMethodId` integer / string; `timeline.enable` boolean / integer.
  - `verified_against` is `null` on all 4 tools.
- Pack `mcp_servers` base_url for Stage 2: `http://mcp-mock-<key>.agentos.svc.cluster.local:8000/mcp/<key>`. `test_kind_aegis_egress` checks this through the Service.

## Fixture cases (synthetic)

- Order codes are 23 digits starting with the fake shop `99001`: `99001` + zero padding + case number, e.g. `99001000000000000001501`. These avoid the 9–19-digit PII shape.
- Phones are masked: `090****15x`.
- Names are `Khách Mẫu …`.

| Code | getOrderHistory | getOrderCustomer → phone | lc-voucher-read | lc-loyalty-point-read (by that phone) |
|---|---|---|---|---|
| …1501 | Cancelled (2), totalVoucher 50000, `voucherSerials ["VCMOCK1501"]`, cancel step (status 2) in timeline | 090****151 | VCMOCK1501: statusName **Used**, history Created / Activated / Used (orderCode …1501) | **refund line**: transactionCode …1501, type 1, sub 6, +50, "Hoàn điểm voucher hủy đơn chưa hoàn tất", LoyaltyApp ⇒ **refunded** |
| …1502 | Cancelled, totalVoucher 8600, **voucherSerials absent** | 090****152 | — | no line of …1502 ⇒ **not refunded**. Distractors: "Hoàn điểm voucher đổi quà" (type 1 sub 6, code AAA-MOCK-0001) and "Sử dụng voucher" (Voucher-Core 2 / 1) |
| …1503 | **Completed (4)**: not cancelled, totalVoucher 0, no serial, no reasonCancel | 090****153 | — | earn line of …1503 |
| …1504 | Cancelled, serial **VCMOCK1599** | 090****154 | VCMOCK1599 ⇒ **404 VOUCHER.PORTAL:00404** ⇒ `{items: [], found: false}` | only "Trừ điểm đơn hàng trả hàng" (another order) ⇒ not refunded |
| …1505 | Cancelled, serial VCMOCK1505 (Used) | 090****155 | VCMOCK1505 Used on …1505 | **totalCount 1200 > 2 rows**, none of …1505 ⇒ "history not read to the end" |
| …1509 | **upstream 403** tool error (no such order) | 403 tool error | — | — |
| any other | default …1500: cancelled, every key present (contract trial) | 090****150 | default VCMOCK1500 | default: refund line of …1500 |

The mock ignores `skipCount` / `maxResultCount`.

## Gate outputs

- `ruff check` on the 6 touched `.py` files: `All checks passed!`
- **Fixture loads** (`json.load` on each of the 4 files): ok ×4.
- **Fixture contract checks:**
  - `validate_fixture` passes for each file.
  - Every non-error canned answer validates against its output_schema after `hub_view` + `contract_view`.
  - Each default answer has every key.
  - Contract trial passes for all 8 library-lc entries:

    | skill_id | trial signature (first 16 chars) |
    |---|---|
    | `mcp_lc_rsa_order_read_get_order_history` | `f362779e4f91fab2` |
    | `mcp_lc_rsa_order_customer_read_get_order_customer` | `90acac214b5428d7` |
    | `mcp_lc_voucher_read_get_voucher_by_series_code` | `edaebd21b103056f` |
    | `mcp_lc_loyalty_point_read_get_point_transactions_by_phone` | `c6d0cb3d88234c30` |

- **pack_lint** (`scripts/pack_lint.py services/runtime/workforce_seed/packs/*.json --json`):
  - 61 packs, 2 findings. The findings are identical to a clean `origin/ci` worktree, so there is no new finding.
  - `library-lc.json` alone: `ok: true`, `findings: []`.
- **secret scan** (`bash scripts/secret-scan.sh <12 touched files>`): `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- **Offline pytest** (`--noconftest -o addopts=''`), new test + 23 related files:
  - `test_lc_*`, `test_ict_sales_library_defs`, `test_dwf_library_defs`, `test_wl_orders_library_defs`
  - `test_mcp_mock_*` ×9, `test_mcp_conformance_checker`, `test_mcp_catalog_aegis`, `test_kind_aegis_egress`
  - `test_mcp_requirements_doc`, `test_mcp_tool_contracts_doc`, `test_pack_sync_plan`, `test_dwf_pack_from_template`, `test_wf_readiness`, `test_dwf_pack_lint`, `test_pack_catalog_reseed`

  | Tree | Failed | Passed | Skipped | Errors |
  |---|---|---|---|---|
  | Branch | 11 | 1125 | 12 | 25 |
  | Clean baseline worktree at HEAD (same files minus the new one) | 11 | 1072 | 12 | 25 |

  - The 11 failures are the **same list** in both trees, so they are pre-existing:
    - `test_dwf_pack_from_template` ×8 (w1 / w6 drafts, fifteen-drafts, use-case names)
    - `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`
    - `test_mcp_tool_contracts_doc::…committed_file_is_current`
    - `test_wl_orders_library_defs::test_every_family_row_is_answered_by_a_definition_on_its_server`
  - The 25 errors are PG fixtures only.
  - The new file plus `test_lc_library_defs`: **70 passed**.
- **EKS PG run: not done.** `KUBECONFIG=~/.kube/agentos-eks-dev.yaml DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <8 files> -n 4 -ra` stopped before building the image:
  - `ECR get-authorization-token failed (profile agentos-dev) — needs ecr:GetAuthorizationToken (OQ-1)`. The local AWS identity has no ECR permission.
  - So the 25 PG-fixture tests above have not run with this change. They include `test_dwf_library_defs` / `test_wl_orders_library_defs` publish and `test_mcp_catalog_aegis` seeding.
  - None of them reads `library-lc` or the new fixtures by name.
  - Rerun once ECR access works: `scripts/test-eks.sh … -k "library_defs or mcp_mock or mcp_catalog_aegis or pack_catalog_reseed"`.

## Not verified

- The output types of the union fields, and isCOD / timeline on real data (T-8 on CI).
- `getOrderCustomer` on aegis CI (MR !188 delivery).
- `test_kind_aegis_egress` passed. It only checks servers a pack seeds, so it says nothing about the new servers until Stage 2 adds them to the W2 pack.
