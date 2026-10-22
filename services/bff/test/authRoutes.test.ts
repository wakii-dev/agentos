/**
 * Test đường phiên của BFF (T-36, ADR-0068).
 *
 * Bất biến quan trọng nhất của cả task nằm ở `describe('bất biến: token không
 * bao giờ ra trình duyệt')`: nếu ai đó "tiện tay" trả `access_token` về cho FE
 * (vì FE cần nó cho một màn hình nào đó), những test đó phải đỏ.
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it } from 'vitest';

import { createServer } from '../src/server.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { createMetrics } from '../src/metrics.js';
import { createSessionStore, type SessionStore } from '../src/session.js';
import {
  CORE_LOGIN_OK,
  cookieHeader,
  cookieValues,
  fakeCore,
  jsonCore,
  setCookieFor,
  testConfig,
} from './helpers.js';
import type { BffConfig } from '../src/config.js';

const ORIGIN = 'http://localhost';

interface Harness {
  readonly app: FastifyInstance;
  readonly store: SessionStore;
}

function harness(
  options: {
    core?: ReturnType<typeof jsonCore>;
    config?: Partial<BffConfig>;
    metrics?: ReturnType<typeof createMetrics>;
  } = {},
): Harness {
  const config = testConfig(options.config ?? {});
  const store = createSessionStore(config);
  const app = createServer(config, {
    sessionStore: store,
    coreClient: options.core ?? jsonCore(CORE_LOGIN_OK),
    ...(options.metrics === undefined ? {} : { metrics: options.metrics }),
  });
  return { app, store };
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
});

/** Đăng nhập và trả về cookie jar + response. */
async function login(app: FastifyInstance, headers: Record<string, string> = {}) {
  const response = await app.inject({
    method: 'POST',
    url: '/auth/login',
    headers: { origin: ORIGIN, ...headers },
    payload: { username: 'finance.lead', password: 'demo' },
  });
  return { response, cookies: cookieValues(response.headers['set-cookie']) };
}

describe('POST /auth/login', () => {
  it('đăng nhập đúng ⇒ 200, phát cookie phiên + cookie CSRF', async () => {
    const h = harness();
    active = h.app;

    const { response, cookies } = await login(h.app);

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ user: CORE_LOGIN_OK.user });
    expect(cookies.agentos_session).toBeTruthy();
    expect(cookies.agentos_csrf).toBeTruthy();
  });

  it('cookie phiên có HttpOnly + SameSite, và KHÔNG phải là token', async () => {
    const h = harness();
    active = h.app;

    const { response, cookies } = await login(h.app);
    const raw = setCookieFor(response.headers['set-cookie'], 'agentos_session') ?? '';

    expect(raw).toContain('HttpOnly');
    expect(raw).toContain('SameSite=Lax');
    expect(raw).toContain('Path=/');
    // Giá trị cookie là sid opaque đã ký — không được chứa access token.
    expect(cookies.agentos_session).not.toContain(CORE_LOGIN_OK.access_token);
  });

  it('cookie CSRF KHÔNG HttpOnly (double-submit cần JS đọc) và SameSite=Strict', async () => {
    const h = harness();
    active = h.app;

    const { response } = await login(h.app);
    const raw = setCookieFor(response.headers['set-cookie'], 'agentos_csrf') ?? '';

    expect(raw).not.toContain('HttpOnly');
    expect(raw).toContain('SameSite=Strict');
  });

  it('bật cookieHostPrefix ⇒ tên cookie mang __Host- và có Secure', async () => {
    const h = harness({ config: { cookieHostPrefix: true, cookieSecure: true } });
    active = h.app;

    const { response } = await login(h.app);
    const raw = setCookieFor(response.headers['set-cookie'], '__Host-agentos_session') ?? '';

    // __Host- chỉ hợp lệ khi có Secure + Path=/ + KHÔNG có Domain.
    expect(raw).toContain('Secure');
    expect(raw).toContain('Path=/');
    expect(raw).not.toContain('Domain=');
  });

  it('sai mật khẩu ⇒ 401, không phát cookie, không lộ thông điệp của core', async () => {
    const h = harness({ core: jsonCore({ detail: 'user finance.lead not found' }, 401) });
    active = h.app;

    const { response } = await login(h.app);

    expect(response.statusCode).toBe(401);
    expect(response.headers['set-cookie']).toBeUndefined();
    expect(response.body).not.toContain('not found');
  });

  it('thiếu username/password ⇒ 400 (không gọi core)', async () => {
    const core = jsonCore(CORE_LOGIN_OK);
    const h = harness({ core });
    active = h.app;

    const response = await h.app.inject({
      method: 'POST',
      url: '/auth/login',
      headers: { origin: ORIGIN },
      payload: { username: 'finance.lead' },
    });

    expect(response.statusCode).toBe(400);
    expect(core.calls).toHaveLength(0);
  });

  it('Origin lệch ⇒ 403 (CSRF đăng nhập), KHÔNG gọi core', async () => {
    const core = jsonCore(CORE_LOGIN_OK);
    const h = harness({ core });
    active = h.app;

    const response = await h.app.inject({
      method: 'POST',
      url: '/auth/login',
      headers: { origin: 'https://evil.example' },
      payload: { username: 'finance.lead', password: 'demo' },
    });

    expect(response.statusCode).toBe(403);
    expect(core.calls).toHaveLength(0);
  });

  it('client không-trình-duyệt (không Origin, không Sec-Fetch-Site) vẫn đăng nhập được', async () => {
    const h = harness();
    active = h.app;

    const response = await h.app.inject({
      method: 'POST',
      url: '/auth/login',
      payload: { username: 'finance.lead', password: 'demo' },
    });

    expect(response.statusCode).toBe(200);
  });

  it('core 200 nhưng thiếu access_token ⇒ 502, KHÔNG tạo phiên (fail-loud)', async () => {
    const h = harness({ core: jsonCore({ user: CORE_LOGIN_OK.user }) });
    active = h.app;

    const { response } = await login(h.app);

    expect(response.statusCode).toBe(502);
    expect(response.headers['set-cookie']).toBeUndefined();
  });

  it('đăng nhập lại huỷ phiên cũ (chống session fixation)', async () => {
    const h = harness();
    active = h.app;

    const first = await login(h.app);
    const firstSid = first.cookies.agentos_session ?? '';
    await login(h.app, { cookie: cookieHeader(first.cookies) });

    // Gửi lại cookie phiên CŨ: phiên đó phải không còn dùng được.
    const probe = await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: `agentos_session=${firstSid}` },
    });
    expect(probe.json()).toEqual({ authenticated: false });
  });
});

/**
 * TD-0566 — huỷ phiên cũ KHÔNG được làm mới token của chính phiên đó trước.
 * Đỏ khi `dropExistingSession` quay lại đi qua `resolveAuth`: token của phiên cũ
 * đã "sắp hết hạn" (expires_in < REFRESH_SKEW) nên `resolveAuth` sẽ gọi
 * `/auth/refresh` một lần chỉ để rồi xoá phiên.
 */
describe('đăng nhập lại — huỷ phiên cũ không làm mới token', () => {
  it('cookie phiên cũ có token sắp hết hạn ⇒ không gọi /auth/refresh, phiên cũ vẫn bị huỷ', async () => {
    const core = fakeCore((request) => {
      const body = request.pathWithQuery === '/auth/refresh'
        ? { access_token: 'REFRESHED', refresh_token: 'R2', expires_in: 300, user: CORE_LOGIN_OK.user }
        : { ...CORE_LOGIN_OK, refresh_token: 'R1', expires_in: 30 };
      return new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });
    });
    const h = harness({ core });
    active = h.app;

    const first = await login(h.app);
    const firstSid = first.cookies.agentos_session ?? '';
    await login(h.app, { cookie: cookieHeader(first.cookies) });

    expect(core.calls.filter((call) => call.pathWithQuery === '/auth/refresh')).toHaveLength(0);
    const probe = await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: `agentos_session=${firstSid}` },
    });
    expect(probe.json()).toEqual({ authenticated: false });
  });
});

describe('bất biến: token không bao giờ ra trình duyệt (ADR-0068 §1)', () => {
  it('không response nào của đường phiên chứa access_token', async () => {
    const h = harness();
    active = h.app;

    const { response: loginResponse, cookies } = await login(h.app);
    const session = await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: cookieHeader(cookies) },
    });
    const logout = await h.app.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: {
        cookie: cookieHeader(cookies),
        origin: ORIGIN,
        [CSRF_HEADER]: cookies.agentos_csrf ?? '',
      },
    });

    for (const response of [loginResponse, session, logout]) {
      const everything = `${response.body}${JSON.stringify(response.headers)}`;
      expect(everything).not.toContain(CORE_LOGIN_OK.access_token);
      expect(everything).not.toContain('access_token');
      expect(everything).not.toContain('refresh_token');
    }
  });

  it('token vẫn được gắn ở phía server khi gọi core', async () => {
    const core = fakeCore((request) =>
      request.pathWithQuery === '/auth/login'
        ? new Response(JSON.stringify(CORE_LOGIN_OK), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          })
        : new Response(JSON.stringify({ username: 'finance.lead' }), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          }),
    );
    const config = testConfig();
    const app = createServer(config, { sessionStore: createSessionStore(config), coreClient: core });
    active = app;

    const { cookies } = await login(app);
    await app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(core.lastAuthorization()).toBe(`Bearer ${CORE_LOGIN_OK.access_token}`);
  });
});

describe('GET /auth/session', () => {
  it('chưa đăng nhập ⇒ 200 { authenticated: false } (không 401 ồn ào)', async () => {
    const h = harness();
    active = h.app;

    const response = await h.app.inject({ method: 'GET', url: '/auth/session' });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ authenticated: false });
  });

  it('đã đăng nhập ⇒ trả hồ sơ, không trả token', async () => {
    const h = harness();
    active = h.app;

    const { cookies } = await login(h.app);
    const response = await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.json()).toEqual({ authenticated: true, user: CORE_LOGIN_OK.user });
  });

  it('cookie bị sửa (chữ ký sai) ⇒ coi như chưa đăng nhập', async () => {
    const h = harness();
    active = h.app;

    const { cookies } = await login(h.app);
    const tampered = `${(cookies.agentos_session ?? '').slice(0, -2)}xx`;
    const response = await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: `agentos_session=${tampered}` },
    });

    expect(response.json()).toEqual({ authenticated: false });
  });

  /**
   * TD-0566 — `/auth/session` từ chối phải lên CÙNG series với cổng `/api/*`.
   * Đỏ khi gỡ dòng `authRejectionsTotal.inc` trong nhánh lỗi của route này.
   */
  it('cookie bị sửa ⇒ đếm vào bff_auth_rejections_total{reason="cookie_unsigned"}', async () => {
    const metrics = createMetrics();
    const h = harness({ metrics });
    active = h.app;

    const { cookies } = await login(h.app);
    const tampered = `${(cookies.agentos_session ?? '').slice(0, -2)}xx`;
    await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: `agentos_session=${tampered}` },
    });

    const metric = await metrics.authRejectionsTotal.get();
    const value = metric.values.find((sample) => sample.labels.reason === 'cookie_unsigned')?.value;
    expect(value).toBe(1);
  });
});

describe('POST /auth/logout', () => {
  it('đúng CSRF ⇒ 204, xoá phiên server-side + xoá cookie', async () => {
    const h = harness();
    active = h.app;

    const { cookies } = await login(h.app);
    const sid = cookies.agentos_session ?? '';
    const response = await h.app.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader(cookies), origin: ORIGIN, [CSRF_HEADER]: cookies.agentos_csrf ?? '' },
    });

    expect(response.statusCode).toBe(204);
    // Cookie bị xoá (Max-Age=0 / Expires quá khứ).
    const cleared = setCookieFor(response.headers['set-cookie'], 'agentos_session') ?? '';
    expect(cleared).toMatch(/Max-Age=0|Expires=Thu, 01 Jan 1970/);

    // Phiên server-side mất thật, không chỉ cookie bị xoá ở client.
    const probe = await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: `agentos_session=${sid}` },
    });
    expect(probe.json()).toEqual({ authenticated: false });
  });

  it('thiếu header CSRF ⇒ 403, phiên VẪN còn (không cho phá phiên bằng CSRF)', async () => {
    const h = harness();
    active = h.app;

    const { cookies } = await login(h.app);
    const response = await h.app.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader(cookies), origin: ORIGIN },
    });

    expect(response.statusCode).toBe(403);
    expect(response.json().reason).toBe('csrf_token_missing');

    const probe = await h.app.inject({
      method: 'GET',
      url: '/auth/session',
      headers: { cookie: cookieHeader(cookies) },
    });
    expect(probe.json().authenticated).toBe(true);
  });

  it('CSRF token sai ⇒ 403', async () => {
    const h = harness();
    active = h.app;

    const { cookies } = await login(h.app);
    const response = await h.app.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader(cookies), origin: ORIGIN, [CSRF_HEADER]: 'không-phải-token' },
    });

    expect(response.statusCode).toBe(403);
    expect(response.json().reason).toBe('csrf_token_mismatch');
  });

  it('chưa có phiên ⇒ 204 (idempotent)', async () => {
    const h = harness();
    active = h.app;

    const response = await h.app.inject({ method: 'POST', url: '/auth/logout', headers: { origin: ORIGIN } });

    expect(response.statusCode).toBe(204);
  });
});

describe('OIDC', () => {
  it('chưa cấu hình ⇒ route OIDC không tồn tại (404), đường mật khẩu vẫn chạy', async () => {
    const h = harness();
    active = h.app;

    const start = await h.app.inject({ method: 'GET', url: '/auth/oidc/start' });

    expect(start.statusCode).toBe(404);
    expect((await login(h.app)).response.statusCode).toBe(200);
  });

  it('có OIDC ⇒ /auth/oidc/start redirect tới Keycloak và lưu tx trong cookie HttpOnly', async () => {
    const config = testConfig();
    const app = createServer(config, {
      sessionStore: createSessionStore(config),
      coreClient: jsonCore(CORE_LOGIN_OK),
      oidcService: {
        async start(next) {
          return {
            authorizationUrl: 'http://keycloak.test/realms/agentos/protocol/openid-connect/auth?x=1',
            transaction: { codeVerifier: 'VERIFIER_SECRET', state: 'st', next, createdAt: Date.now() },
          };
        },
        async complete() {
          throw new Error('không dùng trong test này');
        },
        async buildLogoutUrl() {
          return null;
        },
        async endSessionBackchannel() {
          throw new Error('không dùng trong test này');
        },
        async passwordGrant() {
          throw new Error('không dùng trong test này');
        },
        async refresh() {
          throw new Error('không dùng trong test này');
        },
      },
    });
    active = app;

    const response = await app.inject({ method: 'GET', url: '/auth/oidc/start?next=/runs' });

    expect(response.statusCode).toBe(302);
    expect(response.headers.location).toContain('keycloak.test');
    const raw = setCookieFor(response.headers['set-cookie'], 'agentos_oidc_tx') ?? '';
    // code_verifier không được để JS của trang đọc.
    expect(raw).toContain('HttpOnly');
  });

  it('callback không có cookie tx ⇒ 400 (không đổi code bừa)', async () => {
    const config = testConfig();
    const app = createServer(config, {
      sessionStore: createSessionStore(config),
      coreClient: jsonCore(CORE_LOGIN_OK),
      oidcService: {
        async start() {
          throw new Error('không dùng');
        },
        async complete() {
          throw new Error('KHÔNG được gọi khi thiếu tx');
        },
        async buildLogoutUrl() {
          return null;
        },
        async endSessionBackchannel() {
          throw new Error('không dùng trong test này');
        },
        async passwordGrant() {
          throw new Error('không dùng trong test này');
        },
        async refresh() {
          throw new Error('không dùng trong test này');
        },
      },
    });
    active = app;

    const response = await app.inject({ method: 'GET', url: '/auth/callback?code=abc&state=st' });

    expect(response.statusCode).toBe(400);
    expect(response.json().reason).toBe('oidc_tx_missing');
  });
});
