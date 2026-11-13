# ams-inc-21-1-aegis — Stage 2 done (T-1: catalog + 2 fixtures + 2 mock pods)

> Spec `docs/specs/ams-inc-21-1-aegis.html` R-1 / R-9 · reads `ams-inc-21-1-aegis-stage-1-done.md` · issue #2051.
> Template: SR-02.1 `ict-payment-read` (fixture, pod, catalog row on the ICT line, aegis key sets). Nothing committed.

## Files changed

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/ict-boom-read.json` | **new** — server `ict-boom-read`, aegis wire (`/mcp/ict-boom-read`, no annotations / outputSchema), tools `getBoomStatus`, `getShopStock` |
| `tools/mcp_mock/fixtures/ict-pim-category-read.json` | **new** — server `ict-pim-category-read`, aegis wire, tool `getProductCategories` |
| `infra/eks/mcp-mocks.yaml` | + Deployment/Service `mcp-mock-ict-boom-read`, `mcp-mock-ict-pim-category-read` (copy of the `ict-payment-read` block: own pod, label `mcp-transport: aegis`, `--server <key>`); header list updated |
| `docs/specs/_tools/dwf_catalog.py` | the two servers appended on the ICT line (fptshop, user token via aegis, R, L0) — file stays 500 LOC (budget) |
| `docs/specs/_tools/dwf_server_notes.py` | notes for both servers (upstream service, read only, PIM A0) |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | the two keys join the aegis-shaped (outside-contract) key sets |

## Contract (fixture = aegis `response.select`, field for field; types = source DTOs)

| Tool (input) | Output (all optional + nullable, `additionalProperties: false`, top `required: []`) | DTO (aegis `openapi.yaml`) |
|---|---|---|
| `getBoomStatus(shopCode, itemCode)` | `totalCount` number · `items[]{itemCode, itemName, industryCode, industryName, productTypeCode, productTypeName` strings, `price, finalPrice, finalPriceHotSale` numbers, `hotSalePromotionCode` string (`promotionActiveDate.promotionCode`), `priceChangeDate, lastModificationTime` strings, `isDemo` boolean, `templates[]{groupCode, code, typePrintBoomCode}` strings} | `ict-be-rsa-v2-service/openapi.yaml` `GetBoomDataV2Response` / `BoomData` / `BoomTemplate` (lines 1510–1543) |
| `getShopStock(shopCode, itemCode)` | `inventories[]{itemCode, whsCode, whsName` strings, `onHand, qtyAvailable, onOrder, qtyOrder` numbers} | same file `GetListStockLibResponse` / `StockLib` (1545–1557) |
| `getProductCategories(sku)` | `items[]{skuCode, skuName` strings, `categories[]{level` number, `code` (`uniqueId`), `name` (`categoryName`) strings}}` | `ict-pim-product-v2-node/openapi.yaml` `GetRootCategoriesBySkusRes` / `CategoryBySkusDto` |

Cut at aegis and absent here (R-9): template `attributes`, installments, promotion texts, coupons, brand, model,
`displayName`, `rootCategories`, `screenSize`; no customer / employee field anywhere. `verified_against: null`
(no call on the aegis CI gateway yet — T-7).

## Synthetic records (`fixture_by_argument`: boom/stock `[shopCode, itemCode]`, PIM `sku`)

| Key | getBoomStatus | getShopStock | getProductCategories |
|---|---|---|---|
| `99901` · `99000101` | 3 templates, price 5 990 000, promo `KM-HS-MOCK-01` | 010: 5 | 02 / 202 (level 2 first) |
| `99000102` | totalCount 0 | 010: 3 | 02 |
| `99000103` | only BoomCauHinh, price 0, no promo | 010: 2 | 02 |
| `99000104` | BoomCauHinh + BoomGia, no promo | 010: 4, 051: 1 | 02 |
| `99000105` | BoomGia + BoomGia_Hotsale (no BoomCauHinh), price, promo | 010: 6 | 03 / 303 |
| `99000106` | 3 templates (industry 04 Máy cũ) | 060: 1 only | 04 / 404 |
| `99000107` | totalCount 0 | `[]` | 02 |
| `99000108` | only BoomCauHinh | 010: 0, 051: 1 | 02 |
| `99000109` | default | tool error 404 `RSA_ADJUST_ORDER_SHOP_CODE_WRONG` | 02 |
| shop `99909` (any SKU) | default | tool error 404 | — |
| `99000110` | default | default | `items: []` (not on PIM) |
| any other | every field (contract trial) | every field | every field |

Pod base URLs: `http://mcp-mock-<key>.agentos.svc.cluster.local:8000/mcp/<key>` (in-cluster only; api egress rule for
`mcp-transport: aegis` allows both — checked with the `test_kind_aegis_egress` helpers, see stage-5).

## Gate outputs

- `validate_fixture` OK for both; every canned non-error answer validates against its `output_schema` (run).
- Offline `pytest --noconftest -o addopts='' test_mcp_mock_catalog.py test_mcp_catalog_aegis.py test_mcp_conformance_checker.py`:
  **515 passed, 15 errors** (the 15 = `pg_conn` / `pg_store` fixtures, PG-only) — EKS run: stage-5 handoff.
- `ruff check` touched `.py`: All checks passed. `dwf_catalog.py` 500 LOC (= budget).
