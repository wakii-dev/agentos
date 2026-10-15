/**
 * Khung HTTP của BFF (Fastify 5).
 *
 * Phạm vi của file này là **khung chạy được**: `/healthz`, `/metrics`, logger
 * đã bịt token/cookie, và đo mỗi request. Toàn bộ token-handler — PKCE với
 * Keycloak qua `openid-client`, cookie `__Host-` HttpOnly/Secure/SameSite,
 * CSRF double-submit + kiểm `Origin`, session Redis, endpoint ghép dữ liệu
 * theo màn hình, relay SSE — là **T-36** (ADR-0068). Đừng thêm vào đây trước.
 *
 * Ranh giới không được vượt (ADR-0068 §5, SDD ch.11.2): BFF không có logic
 * nghiệp vụ, không gọi LLM, không tự quyết quyền, không có DB nghiệp vụ.
 *
 * CORS: **không** đăng ký plugin CORS nào. BFF cùng origin với FE (đi cùng
 * host/ingress — ADR-0068 §2) nên CORS là thứ không cần; ngày nào cần thì
 * phải là allowlist origin tường minh, không bao giờ `*` (rules §6.5).
 * `test/server.test.ts` chốt việc không có header `Access-Control-Allow-*`.
 */

import Fastify, { type FastifyInstance } from 'fastify';
import type { Writable } from 'node:stream';

import { BFF_SERVICE_NAME, type BffConfig } from './config.js';
import { UNMATCHED_ROUTE, createMetrics, type BffMetrics } from './metrics.js';

/**
 * Đường dẫn bị che trong log (pino `redact`).
 *
 * Lớp phòng vệ thứ hai: serializer bên dưới vốn đã không log header nào cả.
 * Nhưng một `log.info({ headers })` viết thêm sau này là chuyện sẽ xảy ra, và
 * lúc đó token phải tự động biến thành `[redacted]` — chứ không phụ thuộc vào
 * việc người viết có nhớ hay không (ADR-0068 §8: không log token/cookie/PII).
 */
export const REDACTED_LOG_PATHS: readonly string[] = [
  // Header, ở mọi chỗ nó có thể xuất hiện trong object log.
  'authorization',
  'cookie',
  'set-cookie',
  'req.headers.authorization',
  'req.headers.cookie',
  'res.headers.authorization',
  'res.headers.cookie',
  'res.headers["set-cookie"]',
  '*.authorization',
  '*.cookie',
  '*.set-cookie',
  '*.headers.authorization',
  '*.headers.cookie',
  '*.headers["set-cookie"]',
  // Thân/trường chứa bí mật của đường OIDC (T-36) + CSRF.
  'token',
  'access_token',
  'refresh_token',
  'id_token',
  'code',
  'code_verifier',
  'client_secret',
  'csrf_token',
  'password',
  '*.token',
  '*.access_token',
  '*.refresh_token',
  '*.id_token',
  '*.code_verifier',
  '*.client_secret',
  '*.csrf_token',
  '*.password',
];

export const LOG_CENSOR = '[redacted]';

/** Bỏ query string khỏi URL trước khi log. */
function logSafeUrl(url: string): string {
  const [path] = url.split('?');
  return path ?? '';
}

export interface CreateServerOptions {
  /** Đích ghi log; test truyền stream để kiểm chính xác những gì được ghi. */
  readonly logStream?: Writable;
  /** Cho phép test/host chia sẻ một registry; mặc định mỗi app một registry. */
  readonly metrics?: BffMetrics;
}

export interface HealthzResponse {
  readonly status: 'ok';
  readonly service: typeof BFF_SERVICE_NAME;
}

/**
 * Dựng app (chưa listen) — tách khỏi `main.ts` để test `inject()` được mà
 * không mở socket.
 */
export function createServer(config: BffConfig, options: CreateServerOptions = {}): FastifyInstance {
  const metrics = options.metrics ?? createMetrics();

  const app = Fastify({
    logger: {
      level: config.logLevel,
      redact: { paths: [...REDACTED_LOG_PATHS], censor: LOG_CENSOR },
      serializers: {
        // Whitelist tường minh. Quan trọng nhất: **không** log query string —
        // callback OIDC của T-36 mang `?code=…&state=…` trên URL, và một dòng
        // access-log bình thường là đủ để rò authorization code.
        //
        // Tham số ở đây là *raw request* của Node (kiểu `RawRequest` trong
        // fastify/types/logger.d.ts), không phải `FastifyRequest` — nên chỉ
        // dùng được `method`/`url`; nhãn route nằm ở hook đo metric bên dưới.
        req(request) {
          return {
            method: request.method,
            url: logSafeUrl(request.url ?? ''),
          };
        },
        res(reply) {
          return { statusCode: reply.statusCode };
        },
      },
      ...(options.logStream === undefined ? {} : { stream: options.logStream }),
    },
    // Thân request lớn không phải việc của BFF (upload đi thẳng tới core /
    // presigned URL). 1 MiB đủ cho payload ghép dữ liệu.
    bodyLimit: 1024 * 1024,
  });

  app.addHook('onResponse', async (request, reply) => {
    const labels = {
      method: request.method,
      route: request.routeOptions.url ?? UNMATCHED_ROUTE,
      status_code: String(reply.statusCode),
    };
    metrics.httpRequestsTotal.inc(labels);
    // `reply.elapsedTime` tính bằng ms; Prometheus quy ước đơn vị giây.
    metrics.httpRequestDurationSeconds.observe(labels, reply.elapsedTime / 1000);
  });

  // Probe của k8s. Không auth (probe không mang token) và không chạm DB/core —
  // liveness phải nói về CHÍNH process này, không về phụ thuộc của nó.
  app.get('/healthz', async (): Promise<HealthzResponse> => {
    return { status: 'ok', service: BFF_SERVICE_NAME };
  });

  // Prometheus scrape. Không auth (scrape nội cụm), vì thế ingress/overlay
  // PHẢI không publish đường này ra ngoài — xem README §Bảo mật.
  app.get('/metrics', async (_request, reply) => {
    const body = await metrics.registry.metrics();
    return reply.header('content-type', metrics.registry.contentType).send(body);
  });

  return app;
}
