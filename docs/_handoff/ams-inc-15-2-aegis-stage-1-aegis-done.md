# ams-inc-15-2-aegis — stage 1 (aegis tool, T-1) — done (files + gates; NOT committed)

> Spec: `docs/specs/ams-inc-15-2-aegis.html` R-10 / T-1 · Date: 2026-11-14 · No commit, no push, no MR.

## DEVIATION FROM THE BRIEF (read first)

The brief asked for `kong-routes/apis/lc-voucher-core/` → voucher-core `POST /api/loyalty/history-exchange`.
**aegis lint refuses it** (accepted ADR-020 point 1, enforced in `platform/base.yaml kinds.business.core: "*-core"`,
which names `lc-voucher-core` as its own example):

```
ERROR apis/lc-voucher-core/api.yaml: upstream ci '<ci-kong-gw>/lc-voucher-core' matches the core
service pattern '*-core' (platform/base.yaml kinds.business.core); a business API calls the application tier (ADR-020 point 1)
```

The only way through is a platform + security ADR exception (only `lc-inside-service` has one) — not ours to grant.
Log Center (CI, `logs-ci-lc-voucher.service-*`, 14/11) showed that the 16 voucher-core history-exchange calls logged
there are made **by the app-tier `lc-voucher-integration`** on behalf of its inbound
`POST /api/voucher/with-price/search-voucher` (`lc-voucher-integration.service-application.svc…`), with
`searchBy: phoneNumber | orderCode | paymentCode`. So the tool now goes there, **in the existing folder
`apis/lc-voucher-integration/`** (one folder = one service). Server / tool / arg / output contract unchanged.

**Semantic consequence for R-4:** this endpoint always asks voucher-core with `IsDeleted false` (seen on every
correlated call). Cancelled records (points returned) are **never** returned — "no record" = "order never had a
loyalty exchange" OR "it was cancelled / points returned". `isDeleted` stays in the output but will be `false`.
If R-4 must tell those two apart, it needs another signal (e.g. the order's loyalty ledger / RSA), or an ADR-020
exception for voucher-core. **Orchestrator/B decide** before commit.

## Worktree / branch

- `/home/hungnt49/agentos/tmp/wt-aegis-loyalty`, branch `feat/lc-loyalty-exchange-read` from `origin/main` (f10ad60).
- The aegis main checkout (`connectors/aegis`) was not touched.

## Files (all uncommitted)

| File | Change |
|---|---|
| `kong-routes/apis/lc-voucher-integration/tools.yaml` | `server:` → `servers:` (lc-voucher-read unchanged, its tool gets `server: lc-voucher-read`); new server `lc-loyalty-exchange-read` + tool |
| `kong-routes/apis/lc-voucher-integration/openapi.yaml` | header block for the 2nd operation (source, real shape, PII, A0 NOT YET CHECKED); path `POST /api/voucher/with-price/search-voucher`; schemas `SearchVoucherWithPriceRequestDto`, `VoucherWithPricePaginationResultDto`, `VoucherWithPriceDto` (names made up, written from CI traffic) |
| `kong-routes/apis/lc-voucher-integration/api.yaml` | timeout comment: search-voucher p95 1615 ms, max 2008 ms → 4 s kept (2× max) |
| `kong-routes/README.md` | `lc-voucher-integration` row: adds `lc-loyalty-exchange-read` |

Upstream/auth unchanged: CI `<ci-kong-gw>/lc-voucher-integration`, `auth: lc-sso-user`,
`tenants: [lc]`, `ratePerMinute: 60`, `readMs: 4000`, `kind: business`.

## Tool contract

- Server: `lc-loyalty-exchange-read` (MCP path `/mcp/lc-loyalty-exchange-read`), delegation `readOnly: true`, credential `user-token`.
- Tool: `getLoyaltyExchangesByOrderCode` — operation `POST /api/voucher/with-price/search-voucher`, `readOnly:` justification (search by POST).
- Args: `orderCode` (string, required; body field `orderCode`; "23 chữ số, bắt đầu bằng mã nhà thuốc").
- Built request body: `{"orderCode":<arg>,"voucherType":"2","searchBy":"orderCode","skipCount":0,"maxResultCount":20}`
  (voucherType as a string, as every CI caller sends it; "2" is the value that routes to history-exchange).
  The service itself adds `IsDeleted false` + `Sorting {SortType: Desc, ColumnName: CreationTime}` toward voucher-core.
- `response.select` keys, in order: `seriesCode, status, statusName, voucherName, itemVoucherCode, orderCode,
  paymentCode, point, price, discountType, creationTime, fromDate, toDate, usedDate, isDeleted`.
- Output shape: `{"items": [ {<the 15 keys>} ... ]}` (empty → `{"items": []}` or `{}`; header `x-aegis-empty-json`).
  Dropped: paging (`totalCount` always 1000), product fields (`productCode/Name, quantity, unit, unitName, mainImage`, null in CI).
- Note on `fixed` with an object value: supported by `build.py` (body `fixed` → `json.dumps(value)`); not needed any more.

## Gate outputs (worktree, 2026-11-14)

```
$ python3 scripts/build.py lint
lint: 25 API(s), 103 tool(s), 1 existing MCP server(s), ok
$ python3 scripts/build.py build ci --out <scratchpad>/kr-build
build ci: 26 Kong service(s), 41 MCP server(s), 1 existing MCP server(s) -> …/kr-build/ci
$ python3 -I tests/mcp_tool_test.py
Ran 11 tests in 0.056s — OK
$ python3 deploy/ci/mr_lint.py "$(git merge-base origin/main HEAD)"
mr:lint: ok, no whitespace errors, 0 JSON/YAML file(s) parsed      (exit 0)
```
mr_lint diffs `base..HEAD` (committed only), so it saw nothing; equivalent on the working tree: `git diff --check`
clean, the 3 changed YAML files parse. **Re-run mr_lint after the commit.**

Leak check (real CI bodies, no `--show`):
```
$ python3 -I …/select_check.py kong-routes/apis/lc-voucher-integration/tools.yaml getLoyaltyExchangesByOrderCode …/hx/bodies.json
bodies 16 | avg chars raw -> selected: 1642 -> 1548   (each of the 15 keys present in 31% of bodies = the non-empty ones; usedDate 12%)
leak check: 0 PII-key values in raw bodies, 0 found in output
phone-like numbers in output: 0
```
(bodies.json are voucher-core answers; the app-tier answer has the same item keys plus the 6 null product fields.)

Diff PII/secret grep (phones `(0|84)[35789]\d{8}`, 23-digit codes, `LCP_<chars>`, ≥9-digit numbers, JWT/glpat/sk-/AKIA/PEM/password): no hits.
`scripts/secret-scan.sh` on the 4 files: `BLOCK=0 WARN=0 INFO=0 CLEAN`. Only the literal prefix `LCP_` (no serial) appears in the description.

## Open points

1. **IsDeleted / R-4** (above): app-tier search always filters `IsDeleted false` → cancelled ≡ none. Decide before commit.
2. **A0 not checked** for `search-voucher` (GET by serial on the same service does NOT check the token) — check on the first CI call (T-2).
3. **Catalyst not re-checked** (not reachable 14/11): operation absent from the 12/11 snapshot; schema/DTO names from CI traffic; `tech-insights get-api-pii` not run. Re-check when Catalyst is back.
4. `voucherType "2"` meaning is inferred (every logged call with "2" went to history-exchange); `discountType` 2/3 undocumented.
5. Scratch `…/scratchpad/hx/{bodies,raw}.json` hold real data — delete when the stage is closed (not deleted by me, owned by the orchestrator).

## Proposed commit (after the decision on point 1)

```
kong-routes: lc-loyalty-exchange-read, lịch sử đổi điểm của một đơn Long Châu theo mã đơn (chỉ đọc)

- Server mới trong lc-voucher-integration: getLoyaltyExchangesByOrderCode → POST /api/voucher/with-price/search-voucher
  (searchBy orderCode, voucherType "2"; service gọi voucher-core history-exchange, IsDeleted false). voucher-core bị
  chặn bởi ADR-020 mục 1 (tầng core).
- select: serial, trạng thái, tên phiếu, điểm, mệnh giá, mã đơn / thanh toán, ngày, isDeleted; bỏ phân trang
  (totalCount luôn 1000) và trường sản phẩm. Response không có SĐT / tên khách; input SĐT không bao giờ gửi.
- A0 chưa kiểm; Catalyst chưa kiểm lại (14/11), schema theo log CI.
```
