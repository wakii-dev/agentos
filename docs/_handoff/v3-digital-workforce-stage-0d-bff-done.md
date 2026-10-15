# v3-digital-workforce — Chặng 0d / agent `bff` (T-35, phần BFF) — DONE

> Task: skeleton `services/bff/` bằng Node + Fastify (ADR-0067 §1 bảng tầng · ADR-0068) · Ngày: 2026-10-15
> Đọc trước: `docs/roadmap/decisions/0067-polyglot-language-placement.md` · `0068-bff-token-handler-fastify.md` · `contracts/README.md` · SDD ch.11.2/11.3/11.6 · rules §6
> **Phạm vi:** CHỈ khung chạy được + test. Token-handler đầy đủ (OIDC/PKCE, cookie, CSRF, session Redis, endpoint ghép dữ liệu, relay SSE) là **T-36**.
> Stage sau (T-36, T-39, phần infra của T-35) đọc mục **5. Hợp đồng ở biên** + **7. Việc còn mở** trước khi code.
> **Chưa commit** (theo yêu cầu).

## 1. Exit gate — đã chạy, có bằng chứng

```
$ cd services/bff && npm install && npx tsc --noEmit && npx eslint . --max-warnings=0 && npx vitest run && npm run build
added 1 package, and audited 197 packages in 780ms
found 0 vulnerabilities
 RUN  v4.1.11 /Users/koi/Documents/workspaces/agentos/services/bff
 ✓ test/contracts.test.ts (5 tests) 2ms
 ✓ test/config.test.ts (16 tests) 3ms
 ✓ test/server.test.ts (10 tests) 70ms
 Test Files  3 passed (3)
      Tests  31 passed (31)
> agentos-bff@0.1.0 build
> tsc -p tsconfig.build.json
────────── GATE_EXIT=0 ──────────
```

`npx tsc --noEmit` và `npx eslint . --max-warnings=0` im lặng (exit 0). ESLint quét **10 file** thật
(`npx eslint . --format json` ⇒ `eslint.config.js`, 5 × `src/*.ts`, 3 × `test/*.ts`, `vitest.config.ts`) —
không phải "0 file matched" đi qua cổng.

### Smoke trên artifact đã build (không chỉ `inject()`)

```
$ AGENTOS_BFF_PORT=18081 AGENTOS_BFF_HOST=127.0.0.1 node dist/main.js
{"level":30,...,"msg":"Server listening at http://127.0.0.1:18081"}
healthz=200 {"status":"ok","service":"agentos-bff"}
metrics=200
agentos_bff_ lines: 91          # 91/91 dòng sample đều mang tiền tố
non-comment lines: 91           # ⇒ 0 series thiếu prefix (ADR-0069)
{"level":30,...,"signal":"SIGTERM","msg":"đang tắt"}     # SIGTERM đóng có trật tự

$ AGENTOS_BFF_ENV=production node dist/main.js
[agentos-bff] Cấu hình AGENTOS_BFF_* không hợp lệ:
  - AGENTOS_BFF_CORE_BASE_URL là BẮT BUỘC khi AGENTOS_BFF_ENV=production (dạng: http(s)://host[:port][/path]) — không có default ở production
exit=1                           # fail-loud thật, không phải chỉ test

$ npx tsx src/main.ts            # npm run dev
{"status":"ok","service":"agentos-bff"} <- /healthz 200
```

### Cổng của repo

```
$ bash scripts/secret-scan.sh <10 file mới>
BLOCK=0  WARN=0  INFO=3          # CLEAN
# 3 INFO đều là fixture cố ý trong test (sk-ant-notarealkey…, SUPER_SECRET_*) — whitelist "test/fixture"
$ python3 scripts/legacy_name_gate.py <10 file mới>    # exit 0, 0 token brand v2
$ npm audit                                            # found 0 vulnerabilities
```

Kích thước file (budget §6.2: `.ts` 500 · test 800): lớn nhất `test/server.test.ts` **198**,
`src/config.ts` **181**, `src/server.ts` **150**. Không file nào chạm budget.

### Test đỏ-khi-gỡ (đã chứng minh từng cái, không phải tin lời)

| Gỡ gì khỏi code | Test đỏ | Số test đỏ |
|---|---|---|
| `redact` của pino | `redact che authorization/cookie/token…` | 1/10 |
| `logSafeUrl()` (bỏ query string) | `KHÔNG ghi query string (…?code=…)` | 1/10 |
| `prefix: METRIC_PREFIX` ở `collectDefaultMetrics` | `MỌI series đều mang tiền tố agentos_bff_` | 1/10 |
| nhãn `UNMATCHED_ROUTE` → `request.url` | `request không khớp route dùng nhãn __unmatched__` | 1/10 |
| một lần `process.env` ngoài `src/config.ts` | `eslint` exit 1 (`no-restricted-syntax`) | — |

Mỗi lần chỉ đúng test của nó đỏ (không collateral); file đã khôi phục, `diff` sạch, 31/31 xanh lại.

## 2. Version đã verify (`npm view`, 2026-10-15) — pin **exact**, lockfileVersion 3

| Package | Pin | Latest | Vì sao không lấy latest |
|---|---|---|---|
| `fastify` | **5.12.7** | 5.12.7 | — (khớp ADR-0067 §3 / ADR-0068) |
| `@platformatic/prom-client` | **1.0.0** | 1.0.0 | — (xem §6 D-1: `prom-client` **đã deprecated**) |
| `typescript` | **5.9.3** | 7.0.2 | `typescript-eslint@8.71.2` peer `typescript >=4.8.4 <6.1.0` ⇒ TS 7 chưa dùng được |
| `eslint` · `@eslint/js` | **10.12.0** · **10.0.1** | idem | — (9.39.5 in `npm warn deprecated … no longer supported` ⇒ phải lên 10) |
| `typescript-eslint` | **8.71.2** | 8.71.2 | — (peer `eslint ^8.57 \|\| ^9 \|\| ^10`) |
| `vitest` | **4.1.11** | 5.0.4 | 5.0.4 engines `^22.12 \|\| ^24 \|\| >=26` ⇒ phá `engines node>=20`. 4.1.11 là **bản vá** của advisory (`@vitest/mocker 2.1.0–4.1.10`, `tinypool <=2.1.1` RCE critical) và engines `^20 \|\| ^22 \|\| >=24` |
| `@types/node` | **20.19.43** | 26.6.5 | khớp sàn `engines node>=20`; cùng pin với `services/ui-v2` |
| `tsx` | **4.23.15** | 4.23.15 | — |

Đã kiểm `deprecated` cho **cả 9** package: tất cả rỗng. `npm audit` = 0.
Verify cho **T-36** (chưa cài vì chưa dùng — không đưa dep chết vào cây): `@fastify/cookie` **11.1.3**,
`openid-client` **6.8.8** (ADR-0068), `openapi-typescript` **7.13.0** (ADR-0067).

**Không** dùng `fastify-metrics@14.1.0`: engines `node>=22.19.0` (phá `node>=20`) + peer
`@platformatic/prom-client ^1.0.0` (tức vẫn là client bên dưới) ⇒ dùng trực tiếp client, khai metric
tường minh như `services/infra/metrics.py` của tầng Python.

## 3. Files đã viết (đúng danh sách được phép: `services/bff/**` + handoff này)

```
services/bff/package.json          33   pin exact, engines node>=20, scripts dev/build/start/lint/check:ts/test/check
services/bff/tsconfig.json         34   strict + noUncheckedIndexedAccess/noImplicitOverride/verbatimModuleSyntax; noEmit; include src+test+vitest.config.ts
services/bff/tsconfig.build.json   27   rootDir src → dist/main.js; loại src/contracts.ts khỏi emit (lý do ghi trong file)
services/bff/eslint.config.js      54   flat config; no-undef off cho TS; guardrail "chỉ config.ts đọc process.env"
services/bff/vitest.config.ts      14   environment node, include test/**/*.test.ts
services/bff/README.md            112   ranh giới BFF, lệnh, bảng env, endpoint, bảo mật khi deploy, metric
services/bff/src/config.ts        181   module DUY NHẤT đọc process.env; fail-loud; gom mọi lỗi; không echo giá trị
services/bff/src/metrics.ts        75   Registry riêng mỗi instance + 2 series agentos_bff_* + default metrics có prefix
services/bff/src/server.ts        150   Fastify: /healthz, /metrics, logger redact + bỏ query, hook onResponse đo
services/bff/src/main.ts           53   entrypoint: listen + SIGINT/SIGTERM đóng có trật tự
services/bff/src/contracts.ts      31   re-export TYPE từ contracts/generated/ts (không copy)
services/bff/test/config.test.ts  119   16 test: default, fail-loud production, 8 dạng sai, gom lỗi, không rò giá trị
services/bff/test/server.test.ts  198   10 test: healthz, metrics (content-type/prefix/đếm/cardinality), CORS, 3 test log
services/bff/test/contracts.test.ts 68   5 test: re-export không copy, nguồn tồn tại, bất biến "chỉ export type", type dùng được
services/bff/package-lock.json          sinh ra, giữ lại cho stage sau (`npm ci`)
```

Không tạo `.gitignore` riêng: root `.gitignore` đã phủ `node_modules/` (dòng 5), `dist/` (15),
`*.tsbuildinfo` (133) — đã kiểm.

## 4. Deliverables

| Deliverable | ✅ | Bằng chứng |
|---|---|---|
| `package.json` pin exact, `engines node>=20` | ✅ | §2 (bảng lockfile: spec == installed cho cả 9 dep) |
| `tsconfig` strict | ✅ | `npx tsc --noEmit` exit 0 trên src+test+vitest.config.ts |
| `src/config.ts` — module duy nhất đọc env, prefix `AGENTOS_BFF_*`, fail-loud ở production | ✅ | 16 test + eslint guardrail + chạy thật `node dist/main.js` exit 1 |
| `src/server.ts` — `GET /healthz` | ✅ | `{"status":"ok","service":"agentos-bff"}` 200 (inject + curl thật) |
| `src/server.ts` — `GET /metrics` Prometheus, metric `agentos_bff_*` | ✅ | 200 `text/plain; version=0.0.4`; 91/91 dòng mang prefix |
| logger không log token/cookie | ✅ | 3 test (request header · log object tay · query string), đỏ-khi-gỡ |
| `src/contracts.ts` re-export, KHÔNG copy | ✅ | 5 test (có cả bất biến "chỉ `export type`") |
| eslint config | ✅ | `eslint . --max-warnings=0` exit 0, quét 10 file |
| vitest cho /healthz + /metrics + config fail-loud | ✅ | 31/31 |
| README ngắn | ✅ | `services/bff/README.md` |
| Không CORS wildcard | ✅ | không đăng ký plugin CORS nào; test chốt 4 header `Access-Control-Allow-*` đều `undefined` |

## 5. Hợp đồng ở biên (stage sau đọc mục này)

| Biên | Hình dạng | Chủ sở hữu |
|---|---|---|
| `GET /healthz` | `{ status: 'ok', service: 'agentos-bff' }` — superset của core (`{"status":"ok"}`, `services/api/app.py:357`); thêm `service` vì BFF và core **cùng host** (ADR-0069) nên phải phân biệt được ai trả lời | file này |
| `GET /metrics` | `text/plain; version=0.0.4`; `agentos_bff_http_requests_total{method,route,status_code}` · `agentos_bff_http_request_duration_seconds{…}` · `agentos_bff_process_*` · `agentos_bff_nodejs_*` | file này |
| `createServer(config, { logStream?, metrics? })` | trả `FastifyInstance` **chưa listen** ⇒ T-36 thêm plugin/route vào đây, test bằng `inject()` | file này |
| `loadConfig(source = process.env)` | `BffConfig { environment, host, port, logLevel, coreBaseUrl }`; ném `BffConfigError { problems[] }` | T-36 thêm biến **vào đây**, không đọc env ở nơi khác |
| `src/contracts.ts` | `BffFrame`, `BffFrameEventName`, `CorePaths` (= `paths`), `CoreComponents` (= `components`) — type-only | `contracts/` (sinh bằng `make contracts-gen`) |
| route không có tiền tố `/api/` | ingress rewrite `/api(/|$)(.*)` → `/$2` (rules §5.6) | phần infra của T-35 |

`BffFrame` bắt buộc có `event` · `data` · `ts` (`run_id`/`trace_id` optional) — đã đọc
`contracts/generated/ts/schemas.ts:145`; test dựng frame thật nên lệch shape là đỏ ở `tsc`.

## 6. Quyết định tự chọn (ghi để §Design/SDD cập nhật)

| # | Quyết định | Vì sao |
|---|---|---|
| D-1 | Client Prometheus = **`@platformatic/prom-client`**, không `prom-client`, không `@prometheus-io/client` | `npm view prom-client deprecated` ⇒ *"has been replaced by @prometheus-io/client"* (G3 cấm deprecated trong code mới); nhưng `@prometheus-io/client@0.16.1` engines `^22 \|\| ^24 \|\| >=26` **phá `engines node>=20`**. `@platformatic/prom-client@1.0.0` engines `^20 \|\| ^22 \|\| >=24`, không deprecated, và chính là peer dep mà `fastify-metrics@14` yêu cầu ⇒ là client của hệ sinh thái Fastify |
| D-2 | **Default metrics cũng mang prefix** `agentos_bff_` | ADR-0069 MUST: v2 + v3 chạy song song và cùng bị scrape ⇒ `process_cpu_seconds_total` phát ra từ cả hai là lỗi im lặng. Đánh đổi: dashboard Node sẵn có cần biến prefix |
| D-3 | **Chưa** khai `agentos_bff_requests_total{screen,status}` / `…_core_latency_seconds{endpoint}` / `…_session_total{event}` (SDD ch.11.6) | chưa có screen/session/lời gọi core nào ⇒ khai bây giờ là chốt label trước khi biết hình, và series luôn bằng 0 còn tệ hơn không có. Thuộc T-36 |
| D-4 | `Registry` **riêng cho mỗi instance**, không dùng global register | hai instance trong một process (test, hoặc app thứ hai) sẽ ném "metric already registered" |
| D-5 | Port mặc định **8081** | core local 8080, ui-v2 dev 5273; không tìm thấy quyết định port cho BFF trong docs ⇒ chọn và ghi lại ở đây + README |
| D-6 | Biến bắt buộc ở production = **`AGENTOS_BFF_CORE_BASE_URL`** (chỉ 1) | là thứ duy nhất BFF **không được đoán**; đủ để "fail-loud ở production" có nghĩa mà không vẽ thêm cờ chưa dùng. Biến OIDC/cookie/Redis/Origin do T-36 thêm |
| D-7 | Serializer log chỉ `method` + **path đã bỏ query** + `statusCode` | callback OIDC của T-36 mang `?code=…&state=…` trên URL ⇒ một dòng access-log bình thường là đủ để rò authorization code. Cũng bỏ luôn `remoteAddress` của serializer mặc định (IP là PII) |
| D-8 | Tham số serializer `req` là **raw request của Node**, không phải `FastifyRequest` | `fastify/types/logger.d.ts:87` khai `req?: (req: RawRequest)` ⇒ **không có** `routeOptions` ở đó (bản nháp đầu dùng sai, `tsc` bắt được). Nhãn route lấy ở hook `onResponse` (nơi có `FastifyRequest.routeOptions.url`, `request.d.ts:103`) |
| D-9 | `src/contracts.ts` bị **loại khỏi emit** của `tsconfig.build.json` | file chỉ `export type` ⇒ không có giá trị runtime. Giữ lại thì tsc phải emit cả `contracts/generated/*` (ngoài `rootDir: src`) ⇒ TS6059, hoặc để tsc tự suy rootDir thì output thành `dist/services/bff/src/main.js`. Typecheck vẫn chạy ở `tsc --noEmit`, và test chốt bất biến "chỉ export type" để việc loại trừ không bao giờ che được code runtime |
| D-10 | Đường dẫn re-export là `../../../contracts/generated/ts/*` | prompt ghi `../../contracts/...` nhưng từ `services/bff/src/` thì `../../` = `services/`; đúng phải lùi 3 cấp. Đã có test đọc file nguồn nên sai đường dẫn là đỏ |
| D-11 | Tên file là `src/contracts.ts`, **không** `src/contracts.gen.ts` như SDD ch.11.3 | đây là file **viết tay** (re-export), không phải output của generator; đặt `.gen.ts` sẽ bị `scripts/lint-guardrails.sh:59` coi là generated và bị gate drift của `make contracts-check` hiểu sai. Nếu B/SDD muốn giữ tên cũ ⇒ đổi tên là 1 dòng |
| D-12 | eslint: dùng package hợp nhất `typescript-eslint` thay cặp plugin+parser rời như `services/ui-v2` | là cách cài hiện hành của v8; 1 dep thay 2. Phần còn lại giữ nguyên khuôn của ui-v2 (flat config, `no-undef` off cho TS) |
| D-13 | `engines.node >= 20` là sàn **runtime**; toolchain dev cần cao hơn | `eslint@10` cần `^20.19 \|\| ^22.13 \|\| >=24`, `vitest@4.1.11` cần `^20 \|\| ^22 \|\| >=24` ⇒ dev/CI nên dùng node 20.19+ (máy chạy gate: **node v26.0.0**, npm 11.12.1). Runtime (fastify + client metric) chỉ cần node 20 |

## 7. Việc còn mở (giao stage sau)

| # | Việc | Giao cho |
|---|---|---|
| O-1 | **Pre-commit/CI chưa lint cây BFF.** `.githooks/pre-commit:65` chạy `cd services/ui && npx eslint …` ⇒ file staged ở `services/bff/**` (và cả `services/ui-v2/**`) **không** được lint. Cần thêm nhánh theo cây cho `services/{bff,ui-v2}` + job `eslint`/`vitest` của BFF trong `.gitlab-ci.yml`. Đây chính là O-3/O-4 còn mở từ chặng 0a; ngoài `FILES TO WRITE` của task này | T-35 (phần CI) |
| O-2 | `npm -w services/bff test` trong SDD ch.11.3 cần **root `package.json` có `workspaces`** — chưa tồn tại, và root không nằm trong file scope của task này. Hiện chạy bằng `cd services/bff && npm …` | T-35 (phần repo) |
| O-3 | `infra/helm/agentos-bff/` (≥2 replica, PDB, probe `/healthz`, Service port 8081, same-origin ingress với FE) + `infra/docker/bff.Dockerfile` (multi-stage: `npm ci` → `npm run build` → chạy `dist/main.js`, `readOnlyRootFilesystem`, non-root) + `AGENTOS_BFF_*` trong `env.ci` | T-35 (phần infra) |
| O-4 | **Ingress phải không publish `/metrics`** ra ngoài (rules §5.6 ghi đúng lớp lỗi này ở v2). `/healthz` + `/metrics` hiện **không auth** — đúng cho probe/scrape nội cụm, sai nếu lộ ra internet | T-35 (phần infra) |
| O-5 | T-36: `@fastify/cookie` 11.1.3 (`signed`, `secure:'auto'`, `__Host-`), `openid-client` 6.8.8 (Auth Code + PKCE), session Redis, CSRF double-submit + `Origin`/`Sec-Fetch-Site`, endpoint ghép dữ liệu + relay SSE (`BffFrame`, resume `last_event_id`), 3 series metric của §6 D-3, OTel `traceparent` sang core. Thêm biến mới **vào `src/config.ts`** | T-36 |
| O-6 | Khi `/metrics` có nhiều series hơn, cân nhắc test dán ngưỡng số series để một lần xoá `collectDefaultMetrics` không lọt qua im lặng (hiện test chỉ chốt `> 5` + 100% prefix) | T-36 |
| O-7 | `scripts/lint-guardrails.sh` chưa có luật cho TS (budget size + config scatter chỉ áp `.py`). Guardrail `process.env` hiện do eslint của riêng BFF giữ ⇒ cây TS khác không được bảo vệ | T-35 (phần CI) |

## 8. Lệnh cho stage sau

```bash
cd services/bff
npm ci                       # lockfile đã pin exact
npm run check                # tsc --noEmit && eslint && vitest run
npm run dev                  # tsx watch, :8081
npm run build && npm start   # dist/main.js

# chạy một test
npx vitest run test/server.test.ts
# cổng trước commit (file untracked ⇒ truyền path tường minh)
bash ../../scripts/secret-scan.sh $(git ls-files --others --exclude-standard services/bff | grep -v node_modules)
```

Env tối thiểu để chạy: không cần gì (dev). Ở production **bắt buộc**
`AGENTOS_BFF_ENV=production` + `AGENTOS_BFF_CORE_BASE_URL=https://…`; tuỳ chọn
`AGENTOS_BFF_HOST` (0.0.0.0) · `AGENTOS_BFF_PORT` (8081) · `AGENTOS_BFF_LOG_LEVEL` (info).
