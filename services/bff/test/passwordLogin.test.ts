/**
 * Đăng nhập mật khẩu + làm mới token bằng CHÍNH client OIDC của BFF
 * (fix/v3-login-single-client — quyết định B 2026-10-21: một client Keycloak,
 * `agentos-bff`, cho cả SSO lẫn mật khẩu).
 *
 * Sự cố đóng: core làm ROPC với client cứng `agentos-web`, không có trên realm
 * CI ⇒ Keycloak `invalid_client` ⇒ UI nói "sai mật khẩu" (silent-wrong).
 *
 * openid-client là code THẬT; chỉ `fetch` (Keycloak) và core là giả. Mỗi test
 * đỏ khi gỡ bản sửa tương ứng:
 *   • password grant đi client OIDC của BFF (không qua core `/auth/login`);
 *   • CHỈ `invalid_grant` = sai mật khẩu (401);
 *   • `invalid_client` / `unauthorized_client` / `unsupported_grant_type` ⇒ 503 `login_misconfigured`;
 *   • phiên mật khẩu làm mới bằng cùng client (không qua core `/auth/refresh`);
 *   • chưa gán đơn vị ⇒ 403 `no_tenant`, không phát phiên;
 *   • core báo `login_misconfigured` (đường không-OIDC) ⇒ 503, không phải 502/401;
 *   • logout phiên mật khẩu ⇒ back-channel end-session Keycloak với refresh_token +
 *     client auth; Keycloak lỗi/treo ⇒ logout vẫn 204 + metric (R-4, D-4).
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { BffOidcConfig } from '../src/config.js';
import type { CoreRequest } from '../src/coreClient.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { createMetrics, type BffMetrics } from '../src/metrics.js';
import { createOidcService, type OidcService } from '../src/oidc.js';
import { ensureFreshSession } from '../src/refresh.js';
import { createServer } from '../src/server.js';
import { createSessionStore, newSession } from '../src/session.js';
import { cookieHeader, cookieValues, fakeCore, testConfig, type FakeCore } from './helpers.js';

const ISSUER = 'https://kc.test/realms/ain-dev';
const TOKEN_ENDPOINT = `${ISSUER}/protocol/openid-connect/token`;
const END_SESSION_ENDPOINT = `${ISSUER}/protocol/openid-connect/logout`;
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
const ME_OK = { username: 'finance.lead', email: 'fl@local', name: 'FL', roles: ['x'], groups: [], tenant_id: 'fptshop' };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

interface TokenCall {
  readonly params: URLSearchParams;
  readonly authorization: string | null;
}

/**
 * Keycloak giả: discovery + token endpoint do `token` quyết định. `endSession`
 * (tuỳ chọn) trả lời end_session_endpoint; lượt gọi ghi vào `logoutCalls`.
 */
function stubKeycloak(
  token: (params: URLSearchParams) => Response,
  endSession?: (params: URLSearchParams) => Response | Promise<Response>,
  logoutCalls: TokenCall[] = [],
): TokenCall[] {
  const calls: TokenCall[] = [];
  vi.stubGlobal('fetch', async (url: string | URL, init?: RequestInit) => {
    const href = String(url);
    if (href.endsWith('/.well-known/openid-configuration')) {
      return json({
        issuer: ISSUER,
        authorization_endpoint: `${ISSUER}/protocol/openid-connect/auth`,
        token_endpoint: TOKEN_ENDPOINT,
        end_session_endpoint: END_SESSION_ENDPOINT,
        jwks_uri: `${ISSUER}/protocol/openid-connect/certs`,
        code_challenge_methods_supported: ['S256'],
      });
    }
    if (href === END_SESSION_ENDPOINT && endSession !== undefined) {
      const params = new URLSearchParams(String(init?.body ?? ''));
      logoutCalls.push({ params, authorization: new Headers(init?.headers).get('authorization') });
      return endSession(params);
    }
    if (href === TOKEN_ENDPOINT) {
      const params = new URLSearchParams(String(init?.body ?? ''));
      calls.push({ params, authorization: new Headers(init?.headers).get('authorization') });
      return token(params);
    }
    throw new Error(`fetch không mong đợi: ${href}`);
  });
  return calls;
}

/** client_id của lượt gọi — body (client_secret_post) hoặc Basic auth (client_secret_basic). */
function clientIdOf(call: TokenCall | undefined): string | undefined {
  if (call === undefined) return undefined;
  const fromBody = call.params.get('client_id');
  if (fromBody !== null) return fromBody;
  const basic = Buffer.from((call.authorization ?? '').replace(/^Basic /, ''), 'base64').toString();
  return decodeURIComponent(basic.split(':')[0] ?? '');
}

function meCore(me: (request: CoreRequest) => Response = () => json(ME_OK)): FakeCore {
  return fakeCore((request) => {
    if (request.pathWithQuery === '/auth/me') return me(request);
    // Cổng throttle + audit của core (TD-0801) — `loginGuard.test.ts` kiểm riêng.
    if (request.pathWithQuery.startsWith('/internal/bff/login/')) return json({ ok: true });
    return json({ detail: "không được gọi" }, 500);
  });
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
  vi.unstubAllGlobals();
});

function app(core: FakeCore, withOidc = true, metrics?: BffMetrics): FastifyInstance {
  const config = testConfig();
  const built = createServer(config, {
    sessionStore: createSessionStore(config),
    coreClient: core,
    ...(metrics === undefined ? {} : { metrics }),
    ...(withOidc ? { oidcService: createOidcService(OIDC) } : {}),
  });
  active = built;
  return built;
}

function login(server: FastifyInstance) {
  return server.inject({
    method: 'POST',
    url: '/auth/login',
    payload: { username: 'finance.lead', password: 'pw-123' },
  });
}

describe('POST /auth/login — password grant bằng client OIDC của BFF', () => {
  it('thành công: grant=password tới Keycloak với client agentos-bff, hồ sơ từ core /auth/me', async () => {
    const calls = stubKeycloak(() => json({ access_token: 'AT_PW', refresh_token: 'RT_PW', expires_in: 300, token_type: 'Bearer' }));
    const core = meCore();
    const response = await login(app(core));

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ user: expect.objectContaining({ username: 'finance.lead' }) });
    expect(response.body).not.toContain('AT_PW');
    expect(response.body).not.toContain('RT_PW');
    expect(calls).toHaveLength(1);
    expect(calls[0]?.params.get('grant_type')).toBe('password');
    expect(calls[0]?.params.get('username')).toBe('finance.lead');
    // Client của BFF (openid-client mặc định client_secret_post), KHÔNG phải agentos-web.
    expect(clientIdOf(calls[0])).toBe('agentos-bff');
    // Core chỉ throttle/audit + trả hồ sơ, KHÔNG làm ROPC.
    expect(core.calls.map((call) => call.pathWithQuery)).toEqual([
      '/internal/bff/login/check', '/auth/me', '/internal/bff/login/audit',
    ]);
    expect(core.calls[1]?.headers.authorization).toBe('Bearer AT_PW');
  });

  it('invalid_grant ⇒ 401 invalid_credentials (sai mật khẩu thật)', async () => {
    stubKeycloak(() => json({ error: 'invalid_grant', error_description: 'Invalid user credentials' }, 401));
    const response = await login(app(meCore()));

    expect(response.statusCode).toBe(401);
    expect(response.json()).toEqual({ error: 'invalid_credentials' });
  });

  it.each(['invalid_client', 'unauthorized_client', 'unsupported_grant_type'])(
    '%s ⇒ 503 login_misconfigured (KHÔNG phải "sai mật khẩu")',
    async (code) => {
      stubKeycloak(() => json({ error: code }, code === 'invalid_client' ? 401 : 400));
      const core = meCore();
      const response = await login(app(core));

      expect(response.statusCode).toBe(503);
      expect(response.json()).toEqual({ error: 'login_misconfigured' });
      expect(response.headers['set-cookie']).toBeUndefined();
      // Không hỏi hồ sơ: chỉ throttle trước + audit thất bại sau (TD-0801).
      expect(core.calls.map((call) => call.pathWithQuery)).toEqual([
        '/internal/bff/login/check', '/internal/bff/login/audit',
      ]);
    },
  );

  it.each([
    [503, 'temporarily_unavailable'],
    [500, 'unknown_error'],
    [400, 'server_error'],
  ])('Keycloak hỏng (%i %s) ⇒ 503 idp_unavailable, KHÔNG phải login_misconfigured', async (status, code) => {
    stubKeycloak(() => json({ error: code }, status));
    const response = await login(app(meCore()));

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'idp_unavailable' });
  });

  it('chưa gán đơn vị ⇒ 403 no_tenant, không phát phiên', async () => {
    stubKeycloak(() => json({ access_token: 'AT_PW', expires_in: 300, token_type: 'Bearer' }));
    const response = await login(app(meCore(() => json({ ...ME_OK, tenant_id: null }))));

    expect(response.statusCode).toBe(403);
    expect(response.json()).toEqual({ error: 'no_tenant' });
    expect(response.headers['set-cookie']).toBeUndefined();
  });
});

describe('làm mới phiên mật khẩu — cùng client đã phát token', () => {
  async function loginWithShortToken(refresh: (params: URLSearchParams) => Response) {
    const calls = stubKeycloak((params) =>
      params.get('grant_type') === 'password'
        // 30 s < REFRESH_SKEW_SECONDS ⇒ lượt kế tiếp phải làm mới.
        ? json({ access_token: 'AT_OLD', refresh_token: 'RT_OLD', expires_in: 30, token_type: 'Bearer' })
        : refresh(params),
    );
    const core = meCore();
    const server = app(core);
    const logged = await login(server);
    expect(logged.statusCode).toBe(200);
    const cookie = cookieHeader(cookieValues(logged.headers['set-cookie']));
    return { calls, core, server, cookie };
  }

  it('refresh_token grant đi Keycloak bằng agentos-bff, không qua core /auth/refresh', async () => {
    const { calls, core, server, cookie } = await loginWithShortToken(() =>
      json({ access_token: 'AT_NEW', refresh_token: 'RT_NEW', expires_in: 300, token_type: 'Bearer' }),
    );
    const session = await server.inject({ method: 'GET', url: '/auth/session', headers: { cookie } });

    expect(session.statusCode).toBe(200);
    expect(session.json()).toMatchObject({ authenticated: true });
    const refreshCall = calls.find((call) => call.params.get('grant_type') === 'refresh_token');
    expect(refreshCall?.params.get('refresh_token')).toBe('RT_OLD');
    expect(clientIdOf(refreshCall)).toBe('agentos-bff');
    expect(core.calls.some((call) => call.pathWithQuery === '/auth/refresh')).toBe(false);
  });

  it('refresh bị invalid_client ⇒ giữ phiên, 503 (lỗi cấu hình của ta, không đăng xuất oan)', async () => {
    const { server, cookie } = await loginWithShortToken(() => json({ error: 'invalid_client' }, 401));
    const first = await server.inject({ method: 'GET', url: '/auth/session', headers: { cookie } });
    // Token cũ còn sống (30 s) ⇒ đi tiếp bằng nó, phiên KHÔNG bị xoá.
    expect(first.json()).toMatchObject({ authenticated: true });
  });

  it('refresh bị invalid_grant ⇒ phiên chết thật', async () => {
    const { server, cookie } = await loginWithShortToken(() => json({ error: 'invalid_grant' }, 400));
    const first = await server.inject({ method: 'GET', url: '/auth/session', headers: { cookie } });
    expect(first.json()).toEqual({ authenticated: false });
  });
});

describe('ensureFreshSession qua client OIDC', () => {
  it('lưu id_token mới của refresh (id_token_hint lúc đăng xuất không dùng token cũ)', async () => {
    const config = testConfig();
    const store = createSessionStore(config);
    const now = Date.now();
    const session = newSession({
      loginMethod: 'oidc',
      accessToken: 'AT_OLD',
      refreshToken: 'RT_OLD',
      idToken: 'ID_OLD',
      accessTokenExpiresAt: Math.floor(now / 1000) + 10,
      user: { username: 'finance.lead' },
      now,
      config,
    });
    await store.put(session);
    const oidc = {
      async refresh() {
        return { accessToken: 'AT_NEW', refreshToken: 'RT_NEW', idToken: 'ID_NEW', expiresAt: undefined };
      },
    } as unknown as OidcService;
    const log = { warn: () => undefined, error: () => undefined };

    const outcome = await ensureFreshSession(
      session, { store, metrics: createMetrics(), core: meCore(), oidc }, now, log);

    expect(outcome.kind).toBe('session');
    expect((await store.get(session.sid))?.idToken).toBe('ID_NEW');
    expect((await store.get(session.sid))?.refreshToken).toBe('RT_NEW');
  });
});

describe('BFF chưa cấu hình OIDC ⇒ core /auth/login', () => {
  it('core 503 login_misconfigured ⇒ 503 login_misconfigured', async () => {
    const core = fakeCore(() => json({ detail: { error: 'login_misconfigured' } }, 503));
    const response = await login(app(core, false));

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'login_misconfigured' });
  });

  it('core 401 ⇒ 401 invalid_credentials (không đổi)', async () => {
    const core = fakeCore(() => json({ detail: 'invalid credentials' }, 401));
    const response = await login(app(core, false));
    expect(response.statusCode).toBe(401);
  });
});

describe('POST /auth/logout — phiên mật khẩu kết thúc user session Keycloak (R-4, D-4)', () => {
  const TOKENS = { access_token: 'AT_PW', refresh_token: 'RT_PW', expires_in: 300, token_type: 'Bearer' };

  async function loginThenLogout(
    endSession: (params: URLSearchParams) => Response | Promise<Response>,
  ) {
    const logoutCalls: TokenCall[] = [];
    stubKeycloak(() => json(TOKENS), endSession, logoutCalls);
    const metrics = createMetrics();
    const server = app(meCore(), true, metrics);
    const logged = await login(server);
    expect(logged.statusCode).toBe(200);
    const cookies = cookieValues(logged.headers['set-cookie']);
    const response = await server.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader(cookies), origin: 'http://localhost', [CSRF_HEADER]: cookies.agentos_csrf ?? '' },
    });
    const probe = await server.inject({ method: 'GET', url: '/auth/session', headers: { cookie: cookieHeader(cookies) } });
    return { response, probe, logoutCalls, metrics };
  }

  async function idpLogoutCount(metrics: BffMetrics, result: string): Promise<number | undefined> {
    const metric = await metrics.idpLogoutTotal.get();
    return metric.values.find((sample) => {
      const labels = sample.labels as Record<string, unknown>;
      return labels.result === result && labels.reason === 'logout';
    })?.value;
  }

  it('POST end_session_endpoint phía server với refresh_token + client agentos-bff ⇒ 204', async () => {
    const { response, probe, logoutCalls, metrics } = await loginThenLogout(() => new Response(null, { status: 204 }));

    expect(response.statusCode).toBe(204);
    // Không có URL cho trình duyệt: không bao giờ đưa người dùng tới trang Keycloak.
    expect(response.body).toBe('');
    expect(logoutCalls).toHaveLength(1);
    expect(logoutCalls[0]?.params.get('refresh_token')).toBe('RT_PW');
    expect(clientIdOf(logoutCalls[0])).toBe('agentos-bff');
    expect(logoutCalls[0]?.params.get('client_secret')).toBe('bff-test-secret');
    expect(probe.json()).toEqual({ authenticated: false });
    expect(await idpLogoutCount(metrics, 'ended')).toBe(1);
  });

  it.each([
    ['Keycloak 400 invalid_grant', 'http_error', () => json({ error: 'invalid_grant' }, 400)],
    ['Keycloak 500', 'http_error', () => new Response('boom', { status: 500 })],
    ['mạng lỗi', 'unavailable', () => Promise.reject(new TypeError('fetch failed'))],
  ])('%s ⇒ logout VẪN 204, phiên local đã xoá, metric idp_logout_total{result=%s}', async (_name, result, reply) => {
    const { response, probe, logoutCalls, metrics } = await loginThenLogout(reply);

    expect(response.statusCode).toBe(204);
    expect(logoutCalls).toHaveLength(1);
    expect(probe.json()).toEqual({ authenticated: false });
    expect(await idpLogoutCount(metrics, result)).toBe(1);
    expect(await idpLogoutCount(metrics, 'ended')).toBeUndefined();
  });
});

describe('POST /auth/login — cắt khoảng trắng hai đầu username (R-13, kb-faq-admin-restore)', () => {
  it('"hr.manager.lc " ⇒ gửi đi "hr.manager.lc" (Keycloak + throttle/audit của core)', async () => {
    const calls = stubKeycloak(() => json({ access_token: 'AT_PW', refresh_token: 'RT_PW', expires_in: 300, token_type: 'Bearer' }));
    const guardUsernames: string[] = [];
    const core = fakeCore((request) => {
      if (request.pathWithQuery === '/auth/me') return json(ME_OK);
      if (request.pathWithQuery.startsWith('/internal/bff/login/')) {
        guardUsernames.push((JSON.parse(String(request.body)) as { username: string }).username);
        return json({ ok: true });
      }
      return json({ detail: 'không được gọi' }, 500);
    });
    const response = await app(core).inject({
      method: 'POST',
      url: '/auth/login',
      payload: { username: 'hr.manager.lc ', password: 'pw-123' },
    });

    expect(response.statusCode).toBe(200);
    expect(calls[0]?.params.get('username')).toBe('hr.manager.lc');
    // Cùng bucket throttle + audit với "hr.manager.lc" (check TRƯỚC grant, audit SAU).
    expect(guardUsernames).toEqual(['hr.manager.lc', 'hr.manager.lc']);
  });

  it('username chỉ có khoảng trắng ⇒ 400 username_password_required, không gọi Keycloak/core', async () => {
    const calls = stubKeycloak(() => json({ error: 'không được gọi' }, 500));
    const core = meCore();
    const response = await app(core).inject({
      method: 'POST',
      url: '/auth/login',
      payload: { username: '   ', password: 'pw-123' },
    });

    expect(response.statusCode).toBe(400);
    expect(response.json()).toEqual({ error: 'invalid_request', reason: 'username_password_required' });
    expect(calls).toHaveLength(0);
    expect(core.calls).toHaveLength(0);
  });
});
