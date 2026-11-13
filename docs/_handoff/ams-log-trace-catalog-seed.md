# Action Catalog seed: log-trace worker (T-R, scope SR-02.1 "kiểm tra đơn")

File: `ams-log-trace-catalog-seed.json`. 56 rows: rsa_order 24 · rsa_ecom 16 · payment_gateway 11 · einvoice 5.
Every row has `confidence=high`: each route decorator was read in source at the sha in `source_ref`, and each line was checked by script.
`reviewed_by` is empty and waits for a human reviewer.

## How it was built
1. Downloaded the repo trees with `glab api` (rsa-v2 1018 `main`@1b1b5729, rsa-ecom 1661 `main`@d968e7eb,
   einvoice-integration 6357 `main`@c8b603db, payment-gateway 629 `ci`@0481dfc5) and read the order, cart,
   payment, e-invoice, deposit-cancel and fulfillment controllers.
2. Path = global prefix + controller path + method path. NestJS `:param` is written as `{param}`. .NET uses the `[Route]` + `[Http*]` attributes as written (case kept).
3. `action_vi` comes from `@ApiOperation summary` / `SwaggerOperation`. Where the summary was wrong or duplicated, it was rewritten from the handler name.
4. `screen_vi` comes from the FE ict-rsa-web (695 `ci`@fb196f97): `.ai/architecture/{rsa,rsaecom}/developer-guide.md`,
   `libs/rsa/order/.../actionButtons.config.ts` and `libs/rsa/sell/src/api/*.ts`. Left empty when no FE caller was found.
5. `process_step` was not guessed from the endpoint name. It was traced to the place where OMS (`ict-oms-service` 617 `main`@3ea99c9a,
   `src/FRTTMO.OMSAPI.Application/OMSService/OrderService.cs`) writes `StepEmployeeInfor`:
   - L1935 `CreateOrder` → 1, called by `POST /order` (rsa-v2 / rsa-ecom).
   - L1053–1074 `FinishOrderAsync` → 2, or 6 (Packing) for a hub order, called by `PUT /order/finish-order/{orderId}`. The seed records 2.
   - L1544 `CancelOrderAsync` → 4, called by `POST /order/cancel`.
   - L2849 deposit-update path → 5, called by `PUT /order/finish-deposit/{orderId}` (rsa-v2 → `omsService.updateOrderDeposited`).
   - L2922 `UpdateOrderAssign` → 3, called by `POST /order/update-assign` (rsa-v2 → `omsService.updateAssign`).
   - Step 6 has no separate endpoint (it is a branch of finish-order). Step 7 was not found in this scope.
   - The ict-nest-oms lib (1135) only reads `step`; it never writes it.
6. The dev script `ict-rsa-web/.ai/skills/bug-trace/` holds no endpoint list. It gives only the ES index per service and the query
   `fields.fields.url:"<endpoint>"`. The keyword map links business keywords → modules (carts, promotions, payments, e-invoices, deposit-cancel).

## Global prefixes found
- rsa-v2: `setGlobalPrefix('api')` (`src/constants/app.constant.ts:1`) + `VersioningType.URI`. Controllers declare `version:'1'` → `/api/v1/...`.
  Some methods use `@Version('2')` → `/api/v2/...`.
- rsa-ecom: `api` + URI versioning with `defaultVersion:'1'` → `/api/v1/...`. payments-v2 → `/api/v2/payment/...`.
- Both exclude `GET /health` from the prefix.
- einvoice: `api/fis/e-invoice`, `api/fis-callback/e-invoice`.
- payment-gateway: `api/PaymentGateway/core[/deposit]`, `api/PaymentGateway/integration/{ewallets,transfer,VNPay,webhook}`,
  `api/PaymentIntegration/banktransfer`, `api/payment-gateway/qr-history` (casing differs between controllers).
- FE base paths: `pathUrl` = RSA + `/api/v1` · `pathUrlV2` = `/api/v2` · `pathPayment` + `/PaymentGateway/*` (the gateway may strip `/api`; check the real URL in ES).

## Gaps (not located or not confirmed)
- The FE calls `${pathUrlV2}/cart/*` (selected-promotion, add-voucher, delete-voucher, add-list-item, update-list-item) and `/promotion/*` v2.
  rsa-v2/rsa-ecom only have cart **v1**, so v2 is served by another backend (probably RCA `cart-v2`, out of scope). Only v1 is in the seed.
- `POST /order/cancel-deposit` and `POST /order/refund-deposit` appear in FE comments (mRSA action names). They are not routes in rsa-v2/rsa-ecom. The real calls are `/deposit-cancel/*`.
- `POST /payment/calculate-vouchers` and `POST PaymentGateway/core/deposit/method-name` (rsaecom guide) were not found in the 4 repos.
- `bug-trace/config/services.json` maps `payment-gateway` → repo `retail-platform/paymentgateway`, not project 629. Need to confirm which repo actually runs in prod.
- rsa-ecom has a separate "online" deployment (index `…-online`). The same routes are logged in two indexes.
- Not checked: whether `{orderId}` in finish-order/finish-deposit/status-fulfillment-detail is a GUID or the orderCode (the controller passes it straight into the DTO).
- einvoice is called server-to-server (`is_user_action=false`). Which service calls it (einvoice-data-service or rsa) was not traced.

## Endpoints whose path carries the order code (anchor)
- rsa_order: `GET|PUT /api/v1/order/{orderCode}`, `GET /api/v1/order/continue-buying/{orderCode}`,
  `DELETE /api/v1/order/{orderCode}/promotion`, `PUT /api/v1/order/{orderCode}/payment/{paymentRequestId}/status/{paymentStatus}`.
- rsa_ecom: the same 4 shapes (`GET|PUT /order/{orderCode}`, `DELETE …/promotion`, `PUT …/payment/…/status/…`).
- Possible anchors: `finish-order|finish-deposit|status-fulfillment-detail/{orderId}`; `GET /api/v1/e-invoices?orderCode=` (query).
- payment_gateway: anchored by `{paymentRequestCode}` (`GET /api/PaymentGateway/core/{paymentRequestCode}`). Join to the order through
  `PUT /order/{orderCode}/payment/{paymentRequestId}/status/...`.
