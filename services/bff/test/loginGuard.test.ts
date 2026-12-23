/**
 * TD-0801 — đăng nhập mật khẩu qua OIDC vẫn bị CORE throttle + audit.
 *
 * Từ fix/v3-login-single-client, BFF tự làm password grant ⇒ core `/auth/login`
 * không thấy gì. Quyết định B 2026-10-21: BFF hỏi core `/internal/bff/login/check`
 * TRƯỚC grant và báo `/internal/bff/login/audit` SAU grant; core không trả lời ⇒
 * 503, không bao giờ cho qua. Mỗi test đỏ khi gỡ phần tương ứng:
 *   • check trước grant, có Bearer nội bộ; 429 của core ⇒ 429 + Retry-After, không grant;
 *   • core chết / thiếu token / core 5xx ⇒ 503 `login_guard_unavailable`, không grant;
 *   • audit thành công (ip + header User-Agent, KHÔNG mật khẩu) trước khi phát phiên;
 *     audit hỏng ⇒ 503, không cookie;
 *   • sai mật khẩu ⇒ audit `failure` + `invalid_credentials`;
 *   • `/bff/api/internal/bff/login/*` không bao giờ được proxy;
 *   • thiếu `AGENTOS_BFF_INTERNAL_TOKEN` ⇒ đăng nhập mật khẩu 503 (SSO vẫn chạy).
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { loadConfig, type BffOidcConfig } from '../src/config.js';
import { CoreUnreachableError, type CoreRequest } from '../src/coreClient.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { LOGIN_AUDIT_PATH, LOGIN_CHECK_PATH } from '../src/loginGuard.js';
import { createOidcService } from '../src/oidc.js';
import { createServer } from '../src/server.js';
import { createSessionStore } from '../src/session.js';
import { cookieHeader, cookieValues, fakeCore, testConfig, type FakeCore } from './helpers.js';

const ISSUER = 'https://kc.test/realms/ain-dev';
const TOKEN_ENDPOINT = `${ISSUER}/protocol/openid-connect/token`;
const OIDC: BffOidcConfig = {
  issuer: ISSUER,
  clientId: 'agentos-bff',
  clientSecret: 'bff-test-secret',
  redirectUri: 'https://agentos.test:8443/bff/auth/callback',
  postLogoutRedirectUri: '',
  scope: 'openid profile email',
  allowInsecure: false,
  internalIssuer: undefined,
};
const ME_OK = { username: 'finance.lead', roles: ['x'], groups: [], tenant_id: 'fptshop' };
const INTERNAL = 'Bearer bff-internal-test-token';

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json', ...headers } });
}

/** Keycloak giả; trả số lượt password grant để chốt "không grant khi bị chặn". */
function stubKeycloak(token: () => Response): { grants: number } {
  const counter = { grants: 0 };
  vi.stubGlobal('fetch', async (url: string | URL) => {
    const href = String(url);
    if (href.endsWith('/.well-known/openid-configuration')) {
      return json({
        issuer: ISSUER,
        authorization_endpoint: `${ISSUER}/protocol/openid-connect/auth`,
        token_endpoint: TOKEN_ENDPOINT,
        jwks_uri: `${ISSUER}/protocol/openid-connect/certs`,
      });
    }
    if (href === TOKEN_ENDPOINT) {
      counter.grants += 1;
      return token();
    }
    throw new Error(`fetch không mong đợi: ${href}`);
  });
  return counter;
}
const GRANT_OK = () => json({ access_token: 'AT_PW', refresh_token: 'RT_PW', expires_in: 300, token_type: 'Bearer' });

interface Guarded extends FakeCore {
  readonly bodies: Record<string, unknown>[];
}

/** Core giả: `/auth/me` + hai cổng guard do test quyết. */
function guardedCore(opts: { check?: () => Response; audit?: () => Response } = {}): Guarded {
  const bodies: Record<string, unknown>[] = [];
  const core = fakeCore(async (request: CoreRequest) => {
    if (request.pathWithQuery === '/auth/me') return json(ME_OK);
    bodies.push({ path: request.pathWithQuery, ...JSON.parse(String(request.body)) });
    if (request.pathWithQuery === LOGIN_CHECK_PATH) return (opts.check ?? (() => json({ allowed: true })))();
    if (request.pathWithQuery === LOGIN_AUDIT_PATH) return (opts.audit ?? (() => json({ recorded: true })))();
    return json({ ok: true });
  });
  return Object.assign(core, { bodies });
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
  vi.unstubAllGlobals();
});

/** `token: null` = BFF chưa có `AGENTOS_BFF_INTERNAL_TOKEN`. */
function app(
  core: FakeCore,
  token: string | null = 'bff-internal-test-token',
  trustProxy: boolean | number = true,
): FastifyInstance {
  const config = testConfig({ coreInternalToken: token ?? undefined, trustProxy });
  active = createServer(config, {
    sessionStore: createSessionStore(config),
    coreClient: core,
    oidcService: createOidcService(OIDC),
  });
  return active;
}

function login(server: FastifyInstance) {
  return server.inject({
    method: 'POST',
    url: '/auth/login',
    headers: { 'user-agent': 'UA-test/1.0', 'x-forwarded-for': '203.0.113.7' },
    payload: { username: 'finance.lead', password: 'pw-SECRET-123' },
  });
}

describe('POST /auth/login (OIDC) — throttle + audit ở core (TD-0801)', () => {
  it('thành công: check → grant → /auth/me → audit success, Bearer nội bộ, không lộ mật khẩu', async () => {
    const kc = stubKeycloak(GRANT_OK);
    const core = guardedCore();
    const response = await login(app(core));

    expect(response.statusCode).toBe(200);
    expect(kc.grants).toBe(1);
    const guardCalls = core.calls.filter((call) => call.pathWithQuery.startsWith('/internal/'));
    expect(guardCalls.map((call) => call.headers.authorization)).toEqual([INTERNAL, INTERNAL]);
    expect(core.bodies).toEqual([
      { path: LOGIN_CHECK_PATH, username: 'finance.lead' },
      { path: LOGIN_AUDIT_PATH, username: 'finance.lead', outcome: 'success',
        client_ip: '203.0.113.7', user_agent: 'UA-test/1.0' },
    ]);
    expect(JSON.stringify(core.bodies)).not.toContain('pw-SECRET-123');
  });

  it('core 429 ⇒ 429 + Retry-After của core, KHÔNG gọi Keycloak, không cookie', async () => {
    const kc = stubKeycloak(GRANT_OK);
    const core = guardedCore({ check: () => json({ detail: {} }, 429, { 'retry-after': '42' }) });
    const response = await login(app(core));

    expect(response.statusCode).toBe(429);
    expect(response.headers['retry-after']).toBe('42');
    expect(response.json()).toEqual({ error: 'rate_limited' });
    expect(response.headers['set-cookie']).toBeUndefined();
    expect(kc.grants).toBe(0);
  });

  it.each([
    ['core không gọi được', () => { throw new CoreUnreachableError(new Error('ECONNREFUSED')); }],
    ['core 500', () => json({}, 500)],
    ['core 401 (token nội bộ sai)', () => json({}, 401)],
  ])('%s ⇒ 503 login_guard_unavailable, KHÔNG grant (fail-closed)', async (_label, check) => {
    const kc = stubKeycloak(GRANT_OK);
    const response = await login(app(guardedCore({ check })));

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'login_guard_unavailable' });
    expect(kc.grants).toBe(0);
  });

  it('BFF thiếu AGENTOS_BFF_INTERNAL_TOKEN ⇒ 503, không gọi core lẫn Keycloak', async () => {
    const kc = stubKeycloak(GRANT_OK);
    const core = guardedCore();
    const response = await login(app(core, null));

    expect(response.statusCode).toBe(503);
    expect(core.calls).toHaveLength(0);
    expect(kc.grants).toBe(0);
  });

  it('audit thành công không ghi được ⇒ 503, KHÔNG phát phiên', async () => {
    stubKeycloak(GRANT_OK);
    const response = await login(app(guardedCore({ audit: () => json({}, 500) })));

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'login_guard_unavailable' });
    expect(response.headers['set-cookie']).toBeUndefined();
  });

  it('sai mật khẩu ⇒ 401 + audit failure invalid_credentials', async () => {
    stubKeycloak(() => json({ error: 'invalid_grant' }, 401));
    const core = guardedCore();
    const response = await login(app(core));

    expect(response.statusCode).toBe(401);
    expect(core.bodies.at(-1)).toEqual({
      path: LOGIN_AUDIT_PATH, username: 'finance.lead', outcome: 'failure', reason: 'invalid_credentials',
      client_ip: '203.0.113.7', user_agent: 'UA-test/1.0',
    });
  });
});

describe('cổng guard không đi qua /api/* proxy', () => {
  it.each([LOGIN_CHECK_PATH, LOGIN_AUDIT_PATH])('%s ⇒ 404 core_path_not_proxied', async (path) => {
    stubKeycloak(GRANT_OK);
    const core = guardedCore();
    const server = app(core);
    const logged = await login(server);
    const cookies = cookieValues(logged.headers['set-cookie']);
    const csrf = Object.entries(cookies).find(([name]) => name.includes('csrf'))?.[1] ?? '';
    const before = core.calls.length;

    const proxied = await server.inject({
      method: 'POST',
      url: `/api${path}`,
      headers: { cookie: cookieHeader(cookies), [CSRF_HEADER]: csrf, 'content-type': 'application/json' },
      payload: { username: 'victim', outcome: 'success' },
    });

    expect(proxied.statusCode).toBe(404);
    expect(proxied.json()).toMatchObject({ reason: 'core_path_not_proxied' });
    expect(core.calls.length).toBe(before);
  });
});

describe('config', () => {
  it('AGENTOS_BFF_INTERNAL_TOKEN ⇒ coreInternalToken; vắng ⇒ undefined (đăng nhập mật khẩu fail-closed)', () => {
    expect(loadConfig({ AGENTOS_BFF_INTERNAL_TOKEN: ' tok ' }).coreInternalToken).toBe('tok');
    expect(loadConfig({}).coreInternalToken).toBeUndefined();
  });
});

describe('audit client_ip sau Envoy (prod-istio-routing T-3)', () => {
  /** Envoy NỐI THÊM IP thật vào XFF client tự đặt ⇒ entry trái nhất là đồ giả. */
  function loginVia(server: FastifyInstance) {
    return server.inject({
      method: 'POST',
      url: '/auth/login',
      headers: { 'user-agent': 'UA-test/1.0', 'x-forwarded-for': '1.2.3.4, 203.0.113.7' },
      payload: { username: 'finance.lead', password: 'pw-SECRET-123' },
    });
  }
  const auditIp = (core: Guarded) =>
    core.bodies.find((body) => body.path === LOGIN_AUDIT_PATH)?.client_ip;

  it('trustProxy = 1 hop ⇒ audit ghi IP thật (phải nhất), không phải IP giả', async () => {
    stubKeycloak(GRANT_OK);
    const core = guardedCore();
    expect((await loginVia(app(core, undefined, 1))).statusCode).toBe(200);
    expect(auditIp(core)).toBe('203.0.113.7');
  });

  it('chưa đặt hops (trustProxy true) ⇒ giữ hành vi cũ: entry trái nhất', async () => {
    stubKeycloak(GRANT_OK);
    const core = guardedCore();
    expect((await loginVia(app(core))).statusCode).toBe(200);
    expect(auditIp(core)).toBe('1.2.3.4');
  });
});
