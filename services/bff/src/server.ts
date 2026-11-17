/**
 * Khung HTTP của BFF (Fastify 5) + token-handler (T-36, ADR-0068).
 *
 * Gồm: `/healthz`, `/metrics`, logger đã bịt token/cookie, đo mỗi request,
 * và đường phiên — cookie `__Host-` HttpOnly/Secure/SameSite (`cookies.ts`),
 * CSRF double-submit + kiểm `Origin` (`csrf.ts`), session store Redis/memory
 * (`session.ts`), PKCE với Keycloak (`oidc.ts`), proxy `/api/*` gắn Bearer
 * server-side + relay SSE (`proxy.ts`).
 *
 * Ranh giới không được vượt (ADR-0068 §5, SDD ch.11.2): BFF không có logic
 * nghiệp vụ, không gọi LLM, không tự quyết quyền, không có DB nghiệp vụ.
 *
 * CORS: **không** đăng ký plugin CORS nào. BFF cùng origin với FE (đi cùng
 * host/ingress — ADR-0068 §2) nên CORS là thứ không cần; ngày nào cần thì
 * phải là allowlist origin tường minh, không bao giờ `*` (rules §6.5).
 * `test/server.test.ts` chốt việc không có header `Access-Control-Allow-*`.
 */

import cookie from '@fastify/cookie';
import Fastify, { type FastifyInstance } from 'fastify';
import type { Writable } from 'node:stream';

import { createProvidersSource } from './authProviders.js';
import { trustProxyOption } from './clientIp.js';
import { registerAuthRoutes } from './authRoutes.js';
import { BFF_SERVICE_NAME, type BffConfig } from './config.js';
import { createCoreClient, type CoreClient } from './coreClient.js';
import { maybeCreateOidcService, type OidcService } from './oidc.js';
import { registerProxyRoutes } from './proxy.js';
import { createSessionStore, type SessionStore } from './session.js';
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
  // ioredis gắn `command: {name, args}` vào lỗi của lệnh hỏng (ReplyError, AbortError khi
  // rớt kết nối). Với session store / sổ phiên Keycloak, `args` là KHOÁ (mang sid / id
  // capability) và GIÁ TRỊ (JSON chứa refresh/access token) — `log.error({ err })` sẽ chép
  // nguyên văn qua serializer `err` của pino. Che tại đây, một chỗ cho mọi lỗi store.
  'err.command.args',
  '*.err.command.args',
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
  /** Mặc định theo `config.sessionStore`; test tiêm bản memory/giả. */
  readonly sessionStore?: SessionStore;
  /** Mặc định gọi core thật; test tiêm `fetch` giả qua đây. */
  readonly coreClient?: CoreClient;
  /**
   * Mặc định theo `config.oidc` (undefined ⇒ không đăng ký route OIDC). Test
   * tiêm bản giả để kiểm PKCE mà không cần Keycloak.
   */
  readonly oidcService?: OidcService;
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
    // presigned URL). 1 MiB đủ cho payload ghép dữ liệu. Proxy `/api/*` KHÔNG
    // bị giới hạn này vì nó không đọc body (stream đi qua — xem proxy.ts).
    bodyLimit: 1024 * 1024,
    // `cookieSecure: 'auto'` so `request.protocol === 'https'`; sau ingress
    // TLS-terminating pod chỉ thấy HTTP, nên không đọc `X-Forwarded-Proto` thì
    // cookie `__Host-` không bao giờ có `Secure` và bị trình duyệt loại.
    // Số hop (T-3) ⇒ hàm tin N mắt đầu (Fastify 5 coi number là fail-closed).
    trustProxy: trustProxyOption(config.trustProxy),
  });

  // Cookie: secret để ký cookie phiên (`signed: true`). `parseOptions` để
  // trống có chủ đích — thuộc tính bảo mật của từng cookie sống ở `cookies.ts`
  // (một chỗ duy nhất), không rải vào default của plugin.
  app.register(cookie, { secret: config.cookieSecret });

  const store = options.sessionStore ?? createSessionStore(config, {
    onError: (error) => app.log.error({ err: error }, 'session store (redis) lỗi'),
  });
  const core = options.coreClient ?? createCoreClient(config, metrics);
  const oidc = options.oidcService ?? maybeCreateOidcService(config);
  if (oidc !== undefined && config.coreInternalToken === undefined) {
    // KHÔNG chặn boot: SSO không cần cổng này. Đăng nhập mật khẩu thì fail-closed
    // (503 `login_guard_unavailable`) cho tới khi có token — TD-0801.
    app.log.error('AGENTOS_BFF_INTERNAL_TOKEN chưa đặt ⇒ đăng nhập mật khẩu sẽ bị từ chối (503)');
  }

  // Đóng store khi app đóng — nếu không, process không thoát (kết nối Redis
  // còn mở) và `vitest` treo ở cuối file test.
  app.addHook('onClose', async () => {
    await store.close();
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

  // Đường phiên + proxy. Thứ tự đăng ký không quan trọng (path rời nhau):
  // `/auth/*` do BFF sở hữu, `/api/*` chuyển tiếp sang core.
  // `oidc` vào cả proxy: refresh token phải đi đúng client đã phát nó (`refresh.ts`).
  const routeDeps = { config, store, metrics, core, oidc };
  // Allow-list IdP: một nguồn (core), cache ngắn trong process (`authProviders.ts`).
  const providers = oidc === undefined ? undefined : createProvidersSource(core);
  registerAuthRoutes(app, { ...routeDeps, providers });
  registerProxyRoutes(app, routeDeps);

  return app;
}
