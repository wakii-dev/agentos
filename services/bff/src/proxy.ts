/**
 * Proxy `/api/*` → core, gắn Bearer **ở phía server** (ADR-0068 §5a).
 *
 * Đường công khai: `/bff/api/<path core>` (ingress strip `/bff`) → BFF lấy
 * token của phiên từ store, gắn `Authorization: Bearer …`, chuyển tiếp. Trình
 * duyệt chỉ gửi cookie; token không bao giờ đi qua nó.
 *
 * Ranh giới (ADR-0068 §5): file này **không** có logic nghiệp vụ, không đọc
 * nội dung body để quyết định gì, không tự kiểm RBAC. Nó chỉ đổi credential và
 * chuyển tiếp. Core vẫn là nơi duy nhất kiểm quyền trên chính token đó.
 *
 * Ba thứ dễ sai, nên làm tường minh ở đây:
 *   1. **Không chuyển tiếp endpoint phát token, cũng không chuyển tiếp bề mặt
 *      hạ tầng mà edge đã cố ý đóng.** `/auth/login` của core trả
 *      `access_token`; proxy nó = đưa token thẳng vào trình duyệt, tức phá
 *      đúng bất biến mà cả ADR này tồn tại để giữ. `/metrics` của core là
 *      scrape nội cụm **không auth** — ingress trả 403 cho `/api/metrics`
 *      đúng vì thế; proxy nó = mở lại đường đó cho **mọi** phiên web, kể cả
 *      các series mang nhãn `tenant` của tenant khác. ⇒ `DENIED_CORE_PATHS`.
 *   2. **Không đệm body.** Request đi qua dưới dạng stream (upload lớn không
 *      ngốn RAM của pod), và `text/event-stream` được relay nguyên dòng — nếu
 *      đọc hết body mới trả thì SSE biến thành "một cục ở cuối".
 *   3. **Không chuyển tiếp `Set-Cookie` của core.** Core không sở hữu phiên
 *      web; để nó set cookie qua BFF là một đường cookie-injection.
 */

import { Readable } from 'node:stream';

import type { FastifyInstance, FastifyReply, FastifyRequest } from 'fastify';

import {
  authFailureError,
  authFailureStatus,
  isAuthFailure,
  resolveAuth,
  type AuthDeps,
  type AuthResult,
} from './authenticate.js';
import {
  ClientGoneError,
  CoreUnreachableError,
  coreAuthHeaders,
  type CoreClient,
} from './coreClient.js';
import { LOGIN_AUDIT_PATH, LOGIN_CHECK_PATH } from './loginGuard.js';
import { SESSION_REFRESH_TOKEN_PATH } from './refreshTokenHandoff.js';
import { isSafeMethod, verifyCsrf } from './csrf.js';

/**
 * Path của core mà proxy TỪ CHỐI chuyển tiếp (so **khớp chính xác** sau khi
 * chuẩn hoá — không phải so tiền tố).
 *
 * `/auth/login` phát `access_token`; phiên web phải đi qua `/auth/login` của
 * **BFF** (`authRoutes.ts`), nơi token được giữ lại ở server.
 *
 * `/auth/refresh` cũng phát `access_token` + `refresh_token` (TD-0436): nó là
 * đường **server-to-server** mà `refresh.ts` gọi bằng refresh token nằm trong
 * bản ghi phiên. Để nó proxy được nghĩa là có một response mang token tới được
 * trình duyệt — đúng cái bất biến 1 của ADR-0068 cấm.
 *
 * `/metrics` là endpoint Prometheus **không auth** của core, dành cho scraper
 * nội cụm; ingress vì thế trả **403** cho `/api/metrics` (xem README §Bảo mật).
 * Không có dòng này thì `/bff/api/metrics` đi vòng qua đúng chính sách đó và
 * trả toàn bộ bản kết xuất cho bất kỳ phiên web nào — gồm cả series mang nhãn
 * `tenant`/`tenant_id` của tenant khác (`agentos_issues_per_100_runs{tenant=…}`).
 * Khớp chính xác nên `/metrics/value/*` — API nghiệp vụ có RBAC thật
 * (`services/api/routes_metrics.py`) — **vẫn** đi qua proxy bình thường.
 */
export const DENIED_CORE_PATHS: ReadonlySet<string> = new Set([
  '/auth/login',
  '/auth/refresh',
  '/metrics',
  // TD-0801: cổng throttle + audit đăng nhập — chỉ BFF gọi, server-to-server
  // (`loginGuard.ts`). Proxy được thì một phiên web tự ghi audit giả/đốt quota người khác.
  LOGIN_CHECK_PATH,
  LOGIN_AUDIT_PATH,
  // #2207: trao refresh token SSO cho core — chỉ BFF gọi (`refreshTokenHandoff.ts`).
  // Proxy được thì một phiên web tự cất refresh token vào kho của người đứng tên.
  SESSION_REFRESH_TOKEN_PATH,
  // #3310: "vừa đăng nhập công ty xong", dành cho client tự đăng nhập (Cowork). Portal báo
  // việc này qua đường trên; phiên web gọi được thì mở lượt chờ bằng chính phiên đã hết.
  '/auth/company-sign-in',
]);

/** Header hop-by-hop + header do BFF tự quyết — không chuyển tiếp từ client. */
const STRIPPED_REQUEST_HEADERS: ReadonlySet<string> = new Set([
  'host',
  'connection',
  'keep-alive',
  'proxy-authenticate',
  'proxy-authorization',
  'te',
  'trailer',
  'transfer-encoding',
  'upgrade',
  'content-length',
  // Credential: cookie phiên là của BFF, không phải của core; và
  // `authorization` được BFF tự đặt từ token trong phiên.
  'cookie',
  'authorization',
]);

/** Header của core không được chuyển tiếp về client. */
const STRIPPED_RESPONSE_HEADERS: ReadonlySet<string> = new Set([
  'connection',
  'keep-alive',
  'transfer-encoding',
  'upgrade',
  // undici đã giải nén; giữ lại hai header này là mô tả sai body.
  'content-encoding',
  'content-length',
  // Xem lý do 3 ở đầu file.
  'set-cookie',
]);

const SSE_CONTENT_TYPE = 'text/event-stream';

/** Bỏ `/api` ở đầu và chuẩn hoá `//` → `/`. */
export function coreTargetPath(rawUrl: string): string {
  const withoutPrefix = rawUrl.replace(/^\/api(?=\/|$|\?)/, '');
  const path = withoutPrefix === '' ? '/' : withoutPrefix;
  return path.startsWith('/') ? path : `/${path}`;
}

/**
 * Path (không query, không `/` cuối) để so với denylist — **đã giải mã**.
 *
 * Phải giải mã vì **core giải mã**: uvicorn đặt
 * `scope["path"] = unquote(raw_path)` (`uvicorn/protocols/http/h11_impl.py:205`,
 * `httptools_impl.py:260`) nên `%2F` thành `/` TRƯỚC khi Starlette khớp route —
 * `/auth%2Flogin` tới core đúng bằng `/auth/login`. So trên chuỗi chưa giải mã
 * là để ngỏ một đường lách: `/bff/api/auth%2Flogin` không khớp denylist, đi qua
 * proxy, và trả `access_token` + `refresh_token` về **trình duyệt** — đúng cái
 * bất biến 1 của ADR-0068 cấm; `/bff/api/%6Detrics` thì trả toàn bộ kết xuất
 * Prometheus (gồm series mang nhãn `tenant` của tenant khác) cho bất kỳ phiên
 * web nào. Hai phía của một hợp đồng phải đọc path theo CÙNG một cách.
 *
 * `null` = không giải mã được ⇒ call-site chặn (fail-closed). Fastify đã trả
 * 400 `FST_ERR_BAD_URL` cho những path như vậy trước khi tới handler, nhưng một
 * bất biến bảo mật không nên dựa vào chi tiết nội bộ của router.
 *
 * Path **chuyển tiếp** vẫn là chuỗi nguyên văn của client: chỉ phép SO SÁNH đổi,
 * nên không có id nào bị viết lại trên đường ra core.
 */
export function normalizedCorePath(pathWithQuery: string): string | null {
  const [pathOnly = ''] = pathWithQuery.split('?');
  let decoded: string;
  try {
    decoded = decodeURIComponent(pathOnly);
  } catch {
    return null;
  }
  // TD-0562: `fetch` gửi path qua bộ phân tích WHATWG, nó GIẢI dot-segment (`.`, `..`,
  // cả `%2e`) và đọc `\` thành `/` — `/x/%2e%2e/auth/login` tới core là `/auth/login`.
  // Không client nào của ta gửi dot-segment (trình duyệt đã giải trước), nên một path
  // còn chứa nó là path đòi một chỗ KHÁC chỗ nó gọi tên ⇒ chặn (fail-closed), không đoán.
  if (decoded.split(/[/\\]/).some((segment) => segment === '.' || segment === '..')) {
    return null;
  }
  const collapsed = decoded.replace(/[/\\]{2,}|\\/g, '/').replace(/\/+$/, '');
  return collapsed === '' ? '/' : collapsed.toLowerCase();
}

/**
 * Cửa gọi (spec teach-recorded-workflow-e2e R-1, OpenAPI `AgentOSDoor`): một
 * request mang cookie phiên chỉ có thể đến từ Portal, nên BFF tự đặt `portal`
 * (ghi đè giá trị client gửi); request Bearer của native (Cowork) giữ nguyên
 * header nó tự gửi. Chỉ là nhãn quan sát, không bao giờ là đầu vào phân quyền.
 */
const DOOR_HEADER = 'x-agentos-door';

function forwardedRequestHeaders(
  request: FastifyRequest,
  accessToken: string,
  viaCookie: boolean,
): Record<string, string> {
  const headers: Record<string, string> = {};
  for (const [name, value] of Object.entries(request.headers)) {
    if (value === undefined) continue;
    if (STRIPPED_REQUEST_HEADERS.has(name)) continue;
    headers[name] = Array.isArray(value) ? value.join(', ') : String(value);
  }
  Object.assign(headers, coreAuthHeaders(accessToken));
  if (viaCookie) headers[DOOR_HEADER] = 'portal';
  return headers;
}

function applyResponseHeaders(reply: FastifyReply, response: Response): void {
  for (const [name, value] of Object.entries(forwardableHeaders(response))) {
    reply.header(name, value);
  }
}

/** Header của core được phép đi về client, dạng object (dùng cho `writeHead`). */
function forwardableHeaders(response: Response): Record<string, string> {
  const out: Record<string, string> = {};
  response.headers.forEach((value, name) => {
    if (STRIPPED_RESPONSE_HEADERS.has(name.toLowerCase())) return;
    out[name] = value;
  });
  return out;
}

export interface ProxyDeps extends AuthDeps {
  readonly core: CoreClient;
}

/**
 * Cổng auth + CSRF dùng chung cho proxy. Trả `null` khi đã gửi response lỗi.
 */
async function authorizeProxy(
  request: FastifyRequest,
  reply: FastifyReply,
  deps: ProxyDeps,
): Promise<AuthResult | null> {
  const auth = await resolveAuth(request, reply, deps);
  if (isAuthFailure(auth)) {
    deps.metrics.authRejectionsTotal.inc({ reason: auth.reason });
    const status = authFailureStatus(auth.reason);
    // Mã lỗi theo bảng tra dùng chung: một 401 "phiên hết hạn" phải phân biệt
    // được với một 401 "chưa đăng nhập" (TD-0436), và 503 của ta không được
    // trông như "đăng nhập lại đi".
    await reply.code(status).send({ error: authFailureError(auth.reason) });
    return null;
  }
  // CSRF chỉ áp cho credential kiểu cookie (ambient). Bearer của native không
  // bị trình duyệt tự gửi nên không có gì để lợi dụng (ADR-0068 §6).
  if (auth.kind === 'cookie' && !isSafeMethod(request.method)) {
    const csrf = verifyCsrf(request, deps.config, auth.session.csrfToken);
    if (!csrf.ok) {
      deps.metrics.authRejectionsTotal.inc({ reason: csrf.reason });
      await reply.code(403).send({ error: 'forbidden', reason: csrf.reason });
      return null;
    }
  }
  return auth;
}

export function registerProxyRoutes(app: FastifyInstance, deps: ProxyDeps): void {
  app.register(async (scope) => {
    // Parser "đi qua": KHÔNG đọc body thành buffer/JSON. `payload` là stream
    // thô của Node, nên upload lớn chảy thẳng sang core (không đệm vào RAM) và
    // body được chuyển tiếp **nguyên văn** — proxy không được phép đổi byte.
    scope.removeAllContentTypeParsers();
    scope.addContentTypeParser('*', (_request, payload, done) => {
      done(null, payload);
    });

    scope.all('/api/*', async (request, reply) => {
      const pathWithQuery = coreTargetPath(request.url);
      const normalized = normalizedCorePath(pathWithQuery);
      // `null` (không chuẩn hoá được) cũng chặn: một path cổng này không đọc
      // được là một path nó không chuyển tiếp.
      if (normalized === null || DENIED_CORE_PATHS.has(normalized)) {
        deps.metrics.authRejectionsTotal.inc({ reason: 'core_path_denied' });
        return reply.code(404).send({
          error: 'not_found',
          reason: 'core_path_not_proxied',
        });
      }

      const auth = await authorizeProxy(request, reply, deps);
      if (auth === null) return reply;
      if (isAuthFailure(auth)) return reply;

      const hasBody = !isSafeMethod(request.method);
      let response: Response;
      try {
        response = await deps.core.send({
          method: request.method,
          pathWithQuery,
          headers: forwardedRequestHeaders(request, auth.accessToken, auth.kind === 'cookie'),
          ...(hasBody && request.body instanceof Readable
            ? {
                body: Readable.toWeb(request.body) as unknown as RequestInit['body'],
                // Bắt buộc khi body là stream (undici): nửa song công.
                duplex: 'half',
              }
            : {}),
          stream: request.headers.accept?.includes(SSE_CONTENT_TYPE) === true,
          signal: clientAbortSignal(reply),
        });
      } catch (error) {
        // Client bỏ đi: không còn ai nghe phản hồi, và đây KHÔNG phải sự cố.
        // Log `info` + 499 ("client closed request", quy ước của nginx) để
        // dòng này không lẫn vào tín hiệu lỗi của core.
        if (error instanceof ClientGoneError) {
          request.log.info({ path: pathWithQuery }, 'proxy: client đóng kết nối trước khi core trả lời');
          if (reply.raw.writableEnded) return reply;
          return reply.code(499).send();
        }
        if (error instanceof CoreUnreachableError) {
          request.log.error({ err: error.cause }, 'proxy: core không gọi được');
          return reply.code(502).send({ error: 'core_unavailable' });
        }
        throw error;
      }

      applyResponseHeaders(reply, response);
      reply.code(response.status);

      const contentType = response.headers.get('content-type') ?? '';
      if (contentType.includes(SSE_CONTENT_TYPE) && response.body !== null) {
        relaySse(request, reply, response, deps);
        return reply;
      }

      if (response.body === null) return reply.send();
      // Không-stream: đọc hết rồi gửi. Body của core ở đây là JSON/file nhỏ.
      return reply.send(Buffer.from(await response.arrayBuffer()));
    });
  });
}

/**
 * Relay một stream SSE, **gửi header ngay** rồi nối ống.
 *
 * Vì sao phải `hijack()` + `writeHead` + `flushHeaders` thay vì
 * `reply.send(stream)`: Node chỉ đẩy header ra dây khi có chunk đầu tiên. Với
 * một event stream đang rỗng (chưa có việc gì xảy ra), `reply.send(stream)`
 * làm client **không nhận được gì cả** — kể cả dòng status. Đo thật qua ingress
 * (`curl -N` vào `/bff/api/runs/stream`, 8s): core trả header ngay với 0 byte
 * body, còn BFF không trả gì. Client không phân biệt được "đã kết nối, đang
 * chờ" với "treo", và proxy trung gian có thể cắt vì tưởng hỏng.
 *
 * `hijack()` bỏ qua hook `onResponse`, nên metric HTTP được ghi tay ở đây —
 * nếu không, mọi request SSE sẽ biến mất khỏi `agentos_bff_http_requests_total`.
 */
function relaySse(
  request: FastifyRequest,
  reply: FastifyReply,
  response: Response,
  deps: ProxyDeps,
): void {
  deps.metrics.httpRequestsTotal.inc({
    method: request.method,
    route: request.routeOptions.url ?? '/api/*',
    status_code: String(response.status),
  });

  reply.hijack();
  reply.raw.writeHead(response.status, {
    ...forwardableHeaders(response),
    // nginx đã tắt buffering ở ingress; header này để mọi proxy khác cũng không đệm.
    'cache-control': 'no-cache, no-transform',
    'x-accel-buffering': 'no',
    connection: 'keep-alive',
  });
  reply.raw.flushHeaders();

  const upstream = Readable.fromWeb(response.body as Parameters<typeof Readable.fromWeb>[0]);
  upstream.pipe(reply.raw);
  upstream.on('error', (error) => {
    request.log.warn({ err: error }, 'stream SSE từ core lỗi');
    reply.raw.end();
  });
  // Client đóng tab ⇒ ngắt luôn ống từ core, không để stream chạy mồ côi.
  reply.raw.on('close', () => {
    upstream.destroy();
  });
}

/**
 * Hủy lượt gọi core khi **client** đóng kết nối sớm, để request không chạy mồ
 * côi (quan trọng với SSE: đóng tab không được giữ stream ở core mãi).
 *
 * Phải nghe trên `reply.raw`, KHÔNG phải `request.raw`. Lần đầu tôi viết nhầm
 * sang `request.raw.once('close')` và nó **phá mọi request có body**: với POST,
 * stream request đóng ngay khi body được đọc hết — tức giữa lúc đang gửi sang
 * core — nên signal abort và proxy trả 502 `core_unavailable`. Bug chỉ hiện khi
 * chạy thật qua ingress (`app.inject` không dựng vòng đời socket), nên nó là
 * một ví dụ đúng của việc tại sao E2E thật là cổng bắt buộc.
 *
 * `writableFinished === false` tại thời điểm `close` nghĩa là response chưa gửi
 * xong mà kết nối đã mất ⇒ client thật sự đã rời đi.
 */
function clientAbortSignal(reply: FastifyReply): AbortSignal {
  const controller = new AbortController();
  reply.raw.once('close', () => {
    if (!reply.raw.writableFinished) controller.abort(new Error('client closed'));
  });
  return controller.signal;
}
