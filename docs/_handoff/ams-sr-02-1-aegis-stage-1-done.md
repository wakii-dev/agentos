# ams-sr-02-1-aegis — stage 1 done (T-0, T-1, T-2, T-3; AgentOS side only)

> Spec `docs/specs/ams-sr-02-1-aegis.html` (B approved 2026-11-06) · issue #1871 · branch
> `feat/1871-ams-sr-02-1-aegis` (worktree `tmp/wt-1871`, from `origin/ci` `d4e509d4`).
> No commit or push. aegis MRs T-A / T-B come AFTER this AgentOS consumer contract lands (order AgentOS → aegis).

## Files changed

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/ict-order-read.json` | +2 tools `getOrderCheckSnapshot`, `getEInvoiceByOrderCode` (+4 `_comment` lines). `getOrderByOrderCode` byte-identical (checked by JSON equality vs HEAD). |
| `tools/mcp_mock/fixtures/ict-payment-read.json` | NEW server `ict-payment-read`, aegis wire (`/mcp/ict-payment-read`), 1 tool `getPaymentByTransCode`. |
| `infra/eks/mcp-mocks.yaml` | +Deployment/Service `mcp-mock-ict-payment-read` (copy of the ict-log-read block, label `mcp-transport: aegis`); header list updated. |
| `docs/specs/_tools/dwf_catalog.py` | 3 catalog tools (2 on `ict-order-read`, new server `ict-payment-read` on the same line); still 500 lines. |
| `docs/specs/_tools/dwf_server_notes.py` | note for `ict-payment-read`; `ict-order-read` note widened. |
| `services/runtime/workforce_seed/packs/library-ict-sales.json` | `pack_version` 1.1.0 → **1.2.0**; +3 definitions @1.0.0 APPENDED; the 2 published entries byte-identical (checked vs HEAD). Manifest unchanged (pack already listed). |
| `services/tests/test_ict_sr021_library_defs.py` | NEW contract test (18 tests). |
| `services/tests/test_ict_sales_library_defs.py` | picks the tool by name; pack 1.2.0, the first two entries pinned. |
| `services/tests/test_mcp_mock_catalog.py` | `ict-payment-read` in the aegis-shaped set. |
| `services/tests/test_mcp_catalog_aegis.py`, `test_s3_w2_pack.py` | exact tool set of `ict-order-read` now includes the 2 new reads (line counts unchanged; catalog_aegis stays at 800). |
| `docs/integrations/mcp-tool-contracts.html` | regenerated (`build_mcp_tool_contracts.py`: 43 systems, 128 tools). |
| `docs/specs/ams-sr-02-1-aegis.html` | Changelog row; §Design "Kết quả T-0" table; contract table refined; AD-8…AD-10; T-0…T-3 ✅; OQ-6/7/8 partly answered; OQ-15 new. |

## Contracts (boundary = mock fixture = future aegis `response.select`)

| Skill (library-ict-sales @1.0.0) | Tool | Inputs → args | Outputs |
|---|---|---|---|
| `mcp_ict_order_read_get_order_check_snapshot` | `ict-order-read.getOrderCheckSnapshot` | `order_code` → `orderCode` | orderCode, orderStatus (int), orderStatusName, orderType (**string**), createdDate, modifiedDate, commitTime, reasonCancel, createdBy, modifiedBy (employee CODES), subTotal, totalDiscount, totalTax, totalBill (**net of vouchers**), totalBillWithoutVoucher, lines[13 fields; isPromotion **string**, lineNum number], promotions[10; isRatio **string**], employees[employeeCode, step int, createdDate, orderCancelChannel number] |
| `mcp_ict_order_read_get_e_invoice_by_order_code` | `ict-order-read.getEInvoiceByOrderCode` | `order_code` → `orderCode` | version (`invoice`/`preview`), invoice{transactionCode, numBill, symBill, form num, typeBill, invoiceDate, invoiceType num, invoiceTypeName, status **string**, delaySign num, delaySignName, taxNumber, creationTime, lastModificationTime}. No invoice + no preview ⇒ TOOL ERROR (upstream 400 `RSA_EINVOICE_PREVIEW_NOT_FOUND`), not `{}` (AD-10). |
| `mcp_ict_payment_read_get_payment_by_trans_code` | `ict-payment-read.getPaymentByTransCode` | `payment_trans_code` → `paymentTransCode` (string), `partner_id` → `partnerId` (integer 1–255) | partnerId int, partnerName, orderCode, shopCode, amount, status int, paymentCode, paymentRequestCode, paymentMethodId int, paymentTransCode, requestTransCode, resultTransCode, installment bool, createdDate, modifiedDate. Not found ⇒ `{}`. |

All outputs optional + nullable, `additionalProperties:false` at every level, `required: []`, `verified_against: null`.
Golden records (synthetic): ICT-MOCK-0201 completed / 2 lines / KM-MOCK-01 / invoice issued (personal); 0202 confirmed,
no promotions, invoice preview without numBill; 0203 no order (`{}` + invoice tool error); 0204 cancelled (step 4,
channel 2) + invoice tool error; 0205 completed 2026-10-01 (older than 7-day retention), company invoice with taxNumber.
TXN-MOCK-0201 → ICT-MOCK-0201; TXN-MOCK-0202 → another order ICT-MOCK-0299; TXN-MOCK-0203 → `{}`.

## T-0 findings (details + file:line in spec §Design "Kết quả T-0")

- createdBy/modifiedBy = employee CODE (names in separate `*Name`, cut). totalBill from rsa-v2 = OMS totalBill − Σ totalVoucher.
- **e-invoice GET has side effects**: print-center draft render when numBill empty; S3 upload (overwrite) of the PDF on
  EVERY call when issued. ⇒ step `s01c` stays OFF behind a data flag until OQ-6 (line-ict). `creationBy` of the invoice
  could not be proven a code ⇒ cut (AD-8, OQ-15).
- **payment-gateway endpoint has no `[Authorize]`** (anonymous at the app; Kong/aegis is the only gate). Returns phone,
  secureHash, ipAddress, paymentUrl… — all cut by the allowlist.
- `EnmPartnerId` / `EnmMerchantRequestStatus`: NuGet `ICT.FRTTMO.PaymentShared.EnumType` 6.0.42 source not reachable;
  two partial copies agree only on 1–13 and 15 (3 VNpay, 8 Momo, 11 Zalopay, 7 ShopeePay); status numbers unknown (fixture
  value 3 is a placeholder). Show `partnerName`; partner → id table is data in T-4, only agreed ids.
- Interpreter checks (spec 6 points): (1) no "one of two required" input ⇒ order_code optional + fail-loud step;
  (2) no `??` (only `${ref?}`) ⇒ coalesce in a `column_derive` expr; (3) VN time / day diff exist (`dt_add(..., hours=7)`,
  `dt_text`, `dt_days_between`) ⇒ **T-3 not needed**; (4) `rule_table_decision` emits every matching rule ⇒ priority by
  mutually exclusive conditions (pattern `ams-log-trace` `s01b_scope`); (5) `join_text` over a comprehension builds
  multi-line text; (6) aegis `kong-routes/scripts/build.py` (main `a5411a25`) checks duplicate tool NAMES and one server per
  API folder only — two tools on one operation pass build (deliver untested).

## aegis `response.select` for T-A / T-B (GJSON; keys = the fixtures' output_schema, in order)

T-A — `kong-routes/apis/ict-be-rsa-v2-service/tools.yaml` (both `operation:` lines; snapshot = `GET /api/v1/order/{orderCode}` +
`fixed: isReal=true`, args `orderCode` in path; e-invoice = `GET /api/v1/e-invoices`, arg `orderCode` in **query** — check
the operation is in that folder's `openapi.yaml`, snapshot it from Catalyst if missing):

```
getOrderCheckSnapshot:
{orderCode:data.orderData.orderCode,orderStatus:data.orderData.orderStatus,orderStatusName:data.orderData.orderStatusName,orderType:data.orderData.orderType,createdDate:data.orderData.createdDate,modifiedDate:data.orderData.modifiedDate,commitTime:data.orderData.commitTime,reasonCancel:data.orderData.reasonCancel,createdBy:data.orderData.createdBy,modifiedBy:data.orderData.modifiedBy,subTotal:data.orderData.subTotal,totalDiscount:data.orderData.totalDiscount,totalTax:data.orderData.totalTax,totalBill:data.orderData.totalBill,totalBillWithoutVoucher:data.orderData.totalBillWithoutVoucher,lines:data.orderData.details.#.{itemCode:itemCode,itemName:itemName,quantity:quantity,unitName:unitName,price:price,discount:discount,discountPromotion:discountPromotion,isPromotion:isPromotion,priceAfterDiscount:priceAfterDiscount,total:total,totalBill:totalBill,lineNum:lineNum,comboSKU:comboSKU},promotions:data.orderData.promotions.#.{promotionCode:promotionCode,promotionName:promotionName,discountCode:discountCode,discount:discount,isRatio:isRatio,programType:programType,itemCode:itemCode,quantity:quantity,comboSKU:comboSKU,createdDate:createdDate},employees:data.orderData.employees.#.{employeeCode:employeeCode,step:step,createdDate:createdDate,orderCancelChannel:orderCancelChannel}}

getEInvoiceByOrderCode:
{version:data.version,invoice:data.invoiceData.{transactionCode:transactionCode,numBill:numBill,symBill:symBill,form:form,typeBill:typeBill,invoiceDate:invoiceDate,invoiceType:invoiceType,invoiceTypeName:invoiceTypeName,status:status,delaySign:delaySign,delaySignName:delaySignName,taxNumber:taxNumber,creationTime:creationTime,lastModificationTime:lastModificationTime}}
```

T-B — new folder `kong-routes/apis/ict-new-payment-gw/` (server `ict-payment-read`, auth lc-sso user like ict-order-read;
`GET /api/PaymentGateway/integration/merchant-request/payment-trans-code/{paymentTransCode}/partner-id/{partnerId}`, both
args in path, `partnerId` integer):

```
getPaymentByTransCode:
{partnerId:partnerId,partnerName:partnerName,orderCode:orderCode,shopCode:shopCode,amount:amount,status:status,paymentCode:paymentCode,paymentRequestCode:paymentRequestCode,paymentMethodId:paymentMethodId,paymentTransCode:paymentTransCode,requestTransCode:requestTransCode,resultTransCode:resultTransCode,installment:installment,createdDate:createdDate,modifiedDate:modifiedDate}
```

UNVERIFIED (check in the aegis MR, do not assume): the `data.` envelope for e-invoices (copied from the order route) and
its ABSENCE for payment-gateway (ABP returns the DTO raw unless a wrapper is configured); GJSON `path.{…}` on a single
object (`data.invoiceData.{…}`) — if aegis's gjson does not accept it, flatten with `invoice:{transactionCode:data.invoiceData.transactionCode,…}`;
how aegis answers a 204/empty body (must end as `{}`).

## Exit gate (run 2026-11-06, local, no infra)

- `json.tool` on the 3 JSON files: ok. `ruff check` on touched py: All checks passed.
- `pytest test_ict_sales_library_defs.py test_mcp_mock_catalog.py test_mcp_tool_contracts_doc.py test_ict_sr021_library_defs.py
  test_mcp_catalog_aegis.py -k ict_ test_s3_w2_pack.py::test_inc08_reads…` (`--noconftest`): 294 passed + 2 passed.
- Wider set (134 test files touching catalog/mocks/library) `--noconftest` vs a clean HEAD worktree: the failing LIST is identical
  (135 DB/conftest-dependent or pre-existing reds) after fixing the one regression it found (`test_s3_w2_pack` exact tool set).
- `scripts/secret-scan.sh` on touched files: clean. Sizes: all within budget (`dwf_catalog.py` 500/500, `test_mcp_catalog_aegis.py` 800/800).

Chưa kiểm: `scripts/test-eks.sh` (PG-backed tests) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
Chưa kiểm: pod mock `mcp-mock-ict-payment-read` trên EKS (chưa deploy).

## Open questions for later stages

- OQ-6 (line-ict): accept the e-invoice GET side effects, or a read-only endpoint? Until then `s01c` OFF.
- OQ-7 (line-ict): official `EnmPartnerId` + `EnmMerchantRequestStatus` numbers; what "mã GD" requesters give.
- OQ-8 (line-ict): payment-gateway reachable on Kong CI? (A0 answered: none at the app.)
- OQ-15 (line-ict): invoice `creationBy` code or name.
- T-4 must decide which total R-3 compares the requester's amount against (`totalBill` net of vouchers vs `totalBillWithoutVoucher`).
- T-4 depends on MR !302 (OQ-5).
