/**
 * Helper dùng chung cho test của BFF.
 *
 * Nguyên tắc: **không** mock thứ đang được kiểm. Fastify, `@fastify/cookie`,
 * session store `memory`, CSRF, proxy đều là code thật; chỉ **core API** được
 * thay bằng `fakeCore` (một `CoreClient`), vì core là tiến trình khác — và E2E
 * thật qua ingress là một cổng riêng (xem handoff §E2E).
 */

import { Writable } from 'node:stream';

import type { CoreClient, CoreRequest } from '../src/coreClient.js';
import { CONFIG_DEFAULTS, type BffConfig } from '../src/config.js';

/**
 * Config cho test. `cookieHostPrefix: false` là mặc định ở đây vì `app.inject`
 * nói HTTP (không có `X-Forwarded-Proto`), nên `secure:'auto'` sẽ không gắn
 * `Secure` và một cookie `__Host-` thiếu `Secure` là cookie không hợp lệ.
 * Test nào cần chốt hành vi `__Host-` thì bật prefix + `cookieSecure: true`.
 */
export function testConfig(overrides: Partial<BffConfig> = {}): BffConfig {
  return {
    environment: 'test',
    host: '127.0.0.1',
    port: 0,
    logLevel: 'silent',
    coreBaseUrl: 'http://core.test',
    cookieSecret: 'test-cookie-secret-0123456789abcdef',
    cookieHostPrefix: false,
    cookieSecure: 'auto',
    sessionStore: 'memory',
    redisUrl: CONFIG_DEFAULTS.redisUrl,
    sessionTtlSeconds: CONFIG_DEFAULTS.sessionTtlSeconds,
    sessionIdleTtlSeconds: CONFIG_DEFAULTS.sessionIdleTtlSeconds,
    idpSsoSessionMaxSeconds: CONFIG_DEFAULTS.idpSsoSessionMaxSeconds,
    allowedOrigins: [],
    publicBasePath: '/bff',
    oidc: undefined,
    trustProxy: true,
    coreTimeoutMs: 1_000,
    coreInternalToken: 'bff-internal-test-token',
    ssoTenantCookieDomain: undefined,
    ...overrides,
  };
}

export interface FakeCoreCall {
  readonly method: string;
  readonly pathWithQuery: string;
  readonly headers: Readonly<Record<string, string>>;
  readonly stream: boolean;
}

export interface FakeCore extends CoreClient {
  readonly calls: FakeCoreCall[];
  /** Header `authorization` của lượt gọi gần nhất (hoặc `undefined`). */
  lastAuthorization(): string | undefined;
}

/** `CoreClient` giả: ghi lại lượt gọi và trả response do test quy định. */
export function fakeCore(handler: (request: CoreRequest) => Response | Promise<Response>): FakeCore {
  const calls: FakeCoreCall[] = [];
  return {
    calls,
    lastAuthorization() {
      return calls[calls.length - 1]?.headers.authorization;
    },
    async send(request: CoreRequest): Promise<Response> {
      calls.push({
        method: request.method,
        pathWithQuery: request.pathWithQuery,
        headers: { ...request.headers },
        stream: request.stream === true,
      });
      return handler(request);
    },
  };
}

/** Core trả JSON 200 cố định. */
export function jsonCore(body: unknown, status = 200): FakeCore {
  return fakeCore(
    () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { 'content-type': 'application/json' },
      }),
  );
}

export const CORE_LOGIN_OK = {
  access_token: 'CORE_ACCESS_TOKEN_SHOULD_NEVER_REACH_BROWSER',
  user: {
    username: 'finance.lead',
    email: 'finance.lead@local',
    name: 'Finance Lead',
    roles: ['finance.operator'],
    groups: [],
  },
} as const;

/** Thu log pino vào mảng để kiểm chính xác những gì được ghi. */
export function logCollector(): { readonly lines: string[]; readonly stream: Writable } {
  const lines: string[] = [];
  const stream = new Writable({
    write(chunk, _encoding, callback) {
      lines.push(String(chunk));
      callback();
    },
  });
  return { lines, stream };
}

/** Giá trị cookie từ các header `set-cookie` của một response inject. */
export function cookieValues(setCookie: unknown): Record<string, string> {
  const list = Array.isArray(setCookie) ? setCookie : setCookie === undefined ? [] : [setCookie];
  const out: Record<string, string> = {};
  for (const raw of list) {
    const text = String(raw);
    const [pair = ''] = text.split(';');
    const index = pair.indexOf('=');
    if (index > 0) out[pair.slice(0, index)] = pair.slice(index + 1);
  }
  return out;
}

/** Toàn bộ chuỗi `set-cookie` của một cookie theo tên (để soi thuộc tính). */
export function setCookieFor(setCookie: unknown, name: string): string | undefined {
  const list = Array.isArray(setCookie) ? setCookie : setCookie === undefined ? [] : [setCookie];
  return list.map(String).find((text) => text.startsWith(`${name}=`));
}

/** Header `cookie` cho request tiếp theo, từ các cookie vừa nhận. */
export function cookieHeader(values: Record<string, string>): string {
  return Object.entries(values)
    .map(([name, value]) => `${name}=${value}`)
    .join('; ');
}
