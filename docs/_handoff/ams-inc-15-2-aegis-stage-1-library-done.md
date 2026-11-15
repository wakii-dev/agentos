# ams-inc-15-2-aegis — Stage 1 / agent B done (T-3, library)

> Spec `docs/specs/ams-inc-15-2-aegis.html` (R-10, §Design "Tool aegis mới") · orchestrator `docs/_handoff/ams-inc-15-2-aegis.md` · issue #2055.
> Worktree `tmp/wt-2055`, branch `feat/2055-ams-inc-15-2-aegis`. Nothing committed, pushed or stashed.
> W2 pack files, `docs/specs/_tools/dwf-tool-bindings.json` and `docs/integrations/*` were not touched (they belong to Stage 2).
> Template: the 4 lc-* reads of `ams-inc-15-1-aegis-stage-1-done.md`, chiefly `mcp_lc_voucher_read_get_voucher_by_series_code` and `mcp_lc_loyalty_point_read_get_point_transactions_by_phone`.

## Contract update applied mid-stage (from the aegis stage)

- The aegis upstream is **lc-voucher-integration `POST /api/voucher/with-price/search-voucher`**, not voucher-core. ADR-020 forbids calling core directly.
- That upstream always queries voucher-core with `IsDeleted false`. So a record cancelled by `loyalty/cancel` (points returned) **never comes back**, and `isDeleted` is always `false` in real answers.
- **A returned exchange looks exactly like "no exchange"**: both answer `items: []`. Stage 2 cannot tell them apart from this tool alone.
- The mock, the pack `_comment` / mission, the catalog row and the server note all say this.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-lc.json` | pack 1.2.0 → **1.3.0**. Adds 1 `_comment` line and 1 new entry at the end (text splice). Earlier entries are byte-identical: the diff touches only the version line and adds a comma to the previous last comment. |
| `tools/mcp_mock/fixtures/lc-loyalty-exchange-read.json` | **new**, synthetic |
| `tools/mcp_mock/fixtures/lc-rsa-order-read.json` | +6 cases (…1561–…1566) + 1 `_comment` line. Existing cases unchanged (ADD only). |
| `tools/mcp_mock/fixtures/lc-rsa-order-customer-read.json` | +6 cases + 1 `_comment` line, ADD only |
| `tools/mcp_mock/fixtures/lc-loyalty-point-read.json` | +5 phone ledgers (090\*\*\*\*171–175) + 1 `_comment` line, ADD only |
| `infra/eks/mcp-mocks.yaml` | Deployment + Service `mcp-mock-lc-loyalty-exchange-read`, a copy of `mcp-mock-lc-voucher-read` (`mcp-transport: aegis`, `--server lc-loyalty-exchange-read`). Header list updated. |
| `docs/specs/_tools/dwf_catalog.py` | 1 server row, appended to the existing lc-voucher/lc-loyalty-point line. The file stays at 500 LOC (budget 500). `test_every_fixture_tool_is_in_the_catalog` requires the row. |
| `docs/specs/_tools/dwf_server_notes.py` | 1 note |
| `services/tests/test_lc_loyalty_exchange_library_defs.py` | **new**, 10 tests, 233 LOC |
| `services/tests/test_lc_order_voucher_points_library_defs.py` | `pack_version` is now 1.3.0. The 4 INC-15.1 entries are pinned at `[-5:-1]`. |
| `services/tests/test_lc_library_defs.py` | `pack_version` is now 1.3.0 |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | the aegis-shaped key sets now include `lc-loyalty-exchange-read`, as in the precedent |

## Skill

`mcp_lc_loyalty_exchange_read_get_loyalty_exchanges_by_order_code` **1.0.0**:
- published, `fetch`, L0, credential `required`
- `library_key mcp:lc-loyalty-exchange-read.getLoyaltyExchangesByOrderCode`
- id = `mcp_<server>_<tool>` in snake case, the same rule the test asserts for the other four

| | |
|---|---|
| input | `order_code`* (string, "Mã đơn hàng Long Châu, 23 chữ số") → aegis `orderCode` |
| tool input_schema | `{orderCode: string}`, required `[orderCode]`, `additionalProperties: false` |
| outputs | `items: array` |
| output_schema | `required []`. `items`: `["array","null"]` of objects (`additionalProperties false`, no required) with keys in this order:<br>• `seriesCode` str<br>• `status` int (1 Used / 2 Unused / 3 Canceled / 5 Booked)<br>• `statusName` str<br>• `voucherName` str<br>• `itemVoucherCode` str<br>• `orderCode` str<br>• `paymentCode` str<br>• `point` number<br>• `price` number<br>• `discountType` **union int / string** (unverified)<br>• `creationTime`, `fromDate`, `toDate`, `usedDate` str<br>• `isDeleted` bool<br>Every field is nullable. |
| wire | aegis: no annotations, no outputSchema, text JSON in `content[0].text`; `verified_against: null` |

**Contract notes for Stage 2**
- Every field is optional. Read them through a guard or `${ref?}`.
- `items: []` means there is no ACTIVE exchange record. That covers both "never exchanged" and "exchanged and returned".
- `isDeleted` is always false on real data. It stays in the select only because aegis selects it.
- No 404 / absent declaration: an unknown order answers `items []`. This is an assumption to confirm at T-2.
- Pack `mcp_servers` base_url for Stage 2: `http://mcp-mock-lc-loyalty-exchange-read.agentos.svc.cluster.local:8000/mcp/lc-loyalty-exchange-read`.

## Mock order codes (synthetic, `99001` + zero padding + case)

- **Deviation:** the brief suggested …1521–…1527. Those numbers are already `transactionCode`s in the 15.1 ledger fixtures (090\*\*\*\*161–163), so I used **…1561–…1566**.
- Phones 090\*\*\*\*17x were unused before this change.
- All exchange records:
  - serial `LCP_MOCK<case><n>`
  - voucherName "PHIẾU MUA HÀNG ĐỔI ĐIỂM THƯỞNG", itemVoucherCode `00041902`
  - point 1000, price 10000, discountType 1
  - isDeleted false

| Order code | getOrderHistory | phone (getOrderCustomer) | getLoyaltyExchangesByOrderCode | lc-loyalty-point-read (by that phone) |
|---|---|---|---|---|
| `99001000000000000001561` | **cancelled** (2), totalVoucher 0, `voucherSerials []` | 090\*\*\*\*171 | **booked**: 1 record, status 2 Unused | earn line of an older order …1560 only. Nothing of …1561, which matches real CI: a booking leaves no ledger line. |
| `…1562` | cancelled, totalVoucher 0, `[]` | 090\*\*\*\*172 | **returned** ⇒ `items []` (filtered upstream, same answer as none) | refund line of …1562 (type 1 / sub 6, +1000) + earn line …1560 |
| `…1563` | cancelled, totalVoucher 0, `[]` | 090\*\*\*\*173 | **mixed** ⇒ 2 active records (status 2, isDeleted false, `LCP_MOCK15631` / `…15632`) | a refund line of …1563 as well. The ledger disagrees with the exchange record, and the record decides (OQ-3). |
| `…1564` | **completed** (4), not cancelled, no reasonCancel, totalVoucher 0, `[]` | 090\*\*\*\*174 | **used**: 1 record status 1 with usedDate | earn line of …1564 (sub 2) |
| `…1565` | cancelled, totalVoucher 0, `[]` | 090\*\*\*\*175 | **booked5**: 1 record status 5 Booked | empty (totalCount 0) |
| `…1566` | cancelled, totalVoucher 0, `[]` | **no phone** (field omitted) | **none** ⇒ `items []` | — |
| any other | (existing default …1500) | (default 090\*\*\*\*150) | default ⇒ `items []` | (default) |

## Gate outputs

- **(1) EKS PG run: blocked by infra, the same blocker as INC-15.1 (OQ-1).**
  - Command: `KUBECONFIG=~/.kube/agentos-eks-dev.yaml DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <5 test files> -o addopts=''`
  - It stopped before the image build: `ECR get-authorization-token failed (profile agentos-dev) — needs ecr:GetAuthorizationToken`. The local AWS identity has no ECR permission.
  - **Local run instead** (`.venv`, `--noconftest -o addopts=''`): these tests use no PG fixture.
    - New file + `test_lc_order_voucher_points_library_defs` + `test_lc_library_defs`: **80 passed**. The new file alone: 10 passed.
    - Plus `test_mcp_mock_catalog` + `test_mcp_conformance_checker`: **589 passed**.
  - **Related suite**: the 23 files the precedent ran, plus `test_s3_w2_pack` and `test_ams_2065_inc151_monitor_sso`.
    - Branch: 13 failed / 1290 passed / 13 skipped / 27 errors.
    - Clean worktree at HEAD (same files minus the new one): 13 failed / 1275 passed / 13 skipped / 27 errors.
    - **The failing lists are identical (diffed)**, so the failures are pre-existing. The 27 errors are PG fixtures.
- **(2) pack_lint**
  - `scripts/pack_lint.py services/runtime/workforce_seed/packs/library-lc.json --json`: `ok: true`, `findings: []`.
  - All packs: 2 findings, identical to the HEAD baseline, so no new finding.
- **(3) Mock loads**
  - `tools.mcp_mock.resolve_output` answers every case as tabled.
  - `python -m tools.mcp_mock.server --selftest`, with `tools/mcp_mock/requirements.txt` installed to a scratch `--target` dir because the repo `.venv` has no `mcp`, exits rc 0:
    - `selftest OK: lc-loyalty-exchange-read — 1 tools, 1 seed rows, wire contract verified`
    - `all — 78 servers`
    - `co-hosted — 34 servers`
- **(4) ruff** on the 7 touched `.py` files: `All checks passed!`
- **secret scan** (`scripts/secret-scan.sh` on the 13 touched files): `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Left / not verified

- The real answer shape (T-2), in particular:
  - the `discountType` type
  - `point` / `price` as numbers
  - what an unknown order answers: `items []` or an error
  - whether the select keeps the `items` wrapper
- The EKS PG run, until ECR access works. To rerun: `scripts/test-eks.sh services/tests/test_lc_loyalty_exchange_library_defs.py services/tests/test_lc_order_voucher_points_library_defs.py services/tests/test_lc_library_defs.py services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_conformance_checker.py -o addopts=''`.
- **Stage 2:**
  - add the server to the W2 pack `mcp_servers` + `dwf-tool-bindings.json`
  - regenerate `docs/integrations/*`
  - add `"library-lc"` dependency handling as in 15.1
  - **spec R-4 / OQ-1 need revisiting**: "returned" can no longer be told apart from "never had an exchange", so the Bước 8 conclusion ("all cancelled ⇒ refunded") cannot come from this tool alone. It may need the ledger refund line, or the order having a loyalty payment.
