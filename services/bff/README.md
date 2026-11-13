# services/bff — AgentOS BFF (token-handler)

Lớp cùng origin với FE, giữ token **ở phía server** để trình duyệt không bao
giờ phải giữ access/refresh token (ADR-0068). Viết bằng TypeScript · Node ·
Fastify vì lớp này phải nằm cạnh trình duyệt (cookie `__Host-` + SameSite) và
nói cùng kiểu với FE (type sinh từ `contracts/`) — ADR-0067.

**Trạng thái: khung (T-35).** Hiện có `/healthz`, `/metrics`, cấu hình
fail-loud và logger đã bịt token. **Chưa** có OIDC/cookie/CSRF/ghép dữ liệu —
đó là **T-36**.

## Ranh giới (ADR-0068 §5 · SDD ch.11.2)

| Là việc của BFF | **KHÔNG** phải việc của BFF |
|---|---|
| Authorization Code + PKCE với Keycloak ở phía server; giữ token trong session server | Kiểm quyền thay core — core là SoT của RBAC/tenant/delegation |
| Đặt cookie phiên `HttpOnly`/`Secure`/`SameSite`, CSRF double-submit + kiểm `Origin` | Logic nghiệp vụ, biên dịch quy trình, tính toán đối soát |
| Ghép dữ liệu theo màn hình (1 request UI = N request core, cùng trace) | Gọi LLM — mọi lượt LLM đi qua harness ở core |
| Relay SSE nguyên văn frame | DB nghiệp vụ riêng (chỉ store phiên: Redis, TTL ngắn) |
| Chuyển mã lỗi của core nguyên vẹn | Che lỗi, retry âm thầm, fallback dữ liệu cũ |

## Lệnh

```bash
cd services/bff
npm install
npm run dev        # tsx watch, mặc định http://127.0.0.1:8081 khi HOST=127.0.0.1
npm run check      # tsc --noEmit && eslint && vitest run
npm run build      # tsc -p tsconfig.build.json → dist/
npm start          # node dist/main.js
```

Chạy riêng từng cổng: `npx tsc --noEmit` · `npx eslint . --max-warnings=0` ·
`npx vitest run`.

## Cấu hình

Tất cả biến đi qua **một** module: `src/config.ts` (rules §6.3). `process.env`
ở file khác là lỗi eslint. Tiền tố `AGENTOS_BFF_*` (ADR-0069).

| Biến | Bắt buộc | Default (dev/test) | Ghi chú |
|---|---|---|---|
| `AGENTOS_BFF_ENV` | không | `development` | `development` \| `test` \| `production` |
| `AGENTOS_BFF_HOST` | không | `0.0.0.0` | bind address |
| `AGENTOS_BFF_PORT` | không | `8081` | 1..65535 |
| `AGENTOS_BFF_LOG_LEVEL` | không | `info` | mức của pino |
| `AGENTOS_BFF_CORE_BASE_URL` | **có, khi `ENV=production`** | `http://localhost:8080` | base URL core API, không `/` cuối |

Sai dạng hoặc thiếu biến bắt buộc ở `production` ⇒ **ném lỗi lúc boot**, không
rơi về default. Thông điệp lỗi chỉ nêu tên biến, không in giá trị.

T-36 sẽ thêm (chưa có ở đây): issuer/client id/client secret của Keycloak,
cookie secret, Redis URL, allowlist `Origin`.

## Endpoint hiện có

| Đường dẫn | Dùng để | Auth |
|---|---|---|
| `GET /healthz` | probe k8s. Chỉ nói về chính process — không chạm core/DB | không |
| `GET /metrics` | Prometheus scrape | không |

Đăng ký route **không** mang tiền tố `/api/`: ingress rewrite `/api(/|$)(.*)`
→ `/$2` (rules §5.6).

## Bảo mật cần biết khi deploy

- `/healthz` và `/metrics` **không có auth** (probe và scrape không mang
  token). Overlay/ingress **phải không** publish `/metrics` ra ngoài — rules
  §5.6 đã ghi đúng lớp lỗi này ở v2 (`/api/metrics` lộ ra ngoài).
- **Không có plugin CORS** và sẽ không có `*`: BFF cùng origin với FE. Nếu một
  ngày thật sự cần, phải là allowlist origin tường minh.
- Logger: serializer chỉ ghi `method` + **path đã bỏ query** + route + status;
  thêm `redact` cho `authorization`/`cookie`/`set-cookie`/`*_token`/
  `code_verifier`/`client_secret`/`csrf_token`. Bỏ query là có chủ đích —
  callback OIDC của T-36 mang `?code=…` trên URL.
- Auth default DENY áp cho các route nghiệp vụ của T-36; khung này chưa có
  route nghiệp vụ nào.

## Metric

Mọi series mang tiền tố **`agentos_bff_`** (ADR-0069: v2 và v3 chạy song song
và cùng bị scrape, nên series trùng tên là lỗi im lặng). Kể cả default metrics
của runtime Node — đánh đổi: dashboard Node sẵn có cần biến prefix.

- `agentos_bff_http_requests_total{method,route,status_code}`
- `agentos_bff_http_request_duration_seconds{method,route,status_code}`
- `agentos_bff_process_*`, `agentos_bff_nodejs_*` (default metrics)

Route không khớp được gắn nhãn `__unmatched__` thay vì URL của client (chống
nổ cardinality). Series của biên BFF↔core (`…_requests_total{screen,status}`,
`…_core_latency_seconds{endpoint}`, `…_session_total{event}` — SDD ch.11.6)
thuộc T-36.

## Hợp đồng ở biên

`src/contracts.ts` **re-export** type từ `contracts/generated/ts/*` — không
copy. Nguồn sự thật là `contracts/openapi/agentos-core.yaml` +
`contracts/schemas/*.schema.json`; sinh lại bằng `make contracts-gen`, lệch thì
`make contracts-check` đỏ. File đó chỉ chứa `export type` (có test chốt), nên
không mang gì ra runtime.

## Cây file

```
services/bff/
  src/config.ts      # module DUY NHẤT đọc process.env
  src/metrics.ts     # registry + series agentos_bff_*
  src/server.ts      # Fastify app: /healthz, /metrics, logger, hook đo
  src/main.ts        # entrypoint: listen + tắt có trật tự
  src/contracts.ts   # re-export type từ contracts/generated (type-only)
  test/              # vitest: config fail-loud, healthz, metrics, redaction
```
