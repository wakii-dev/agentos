/**
 * Sổ phiên Keycloak của trình duyệt (spec `v3-identity-access-layer` R-4/D-4, T-4b —
 * R-6a ca 5 `DIFFERENT_USER_AUTHENTICATED`).
 *
 * Mỗi `describe` phải đỏ khi gỡ phần tương ứng của bản sửa:
 *   • đăng nhập (SSO + mật khẩu) ghi sổ + cookie riêng; refresh luân chuyển ⇒ cập nhật sổ;
 *   • `/auth/oidc/start` có bản ghi ⇒ back-channel với ĐÚNG refresh token đó, rồi xoá bản ghi + cookie;
 *   • không bản ghi ⇒ không gọi Keycloak, không đụng cookie;
 *   • chỉ xoá cookie phiên (phiên BFF mất, cookie sổ còn) ⇒ vẫn dọn;
 *   • back-channel lỗi ⇒ start vẫn 302 (log + metric);
 *   • logout xoá sổ (SSO: không back-channel; không còn phiên: back-channel bằng sổ);
 *   • hiện thực redis: khoá có tiền tố + TTL = phần còn lại của SSO session max.
 */

import type { FastifyInstance } from 'fastify';
import type { Redis } from 'ioredis';
import { afterEach, describe, expect, it } from 'vitest';

import type { CoreRequest } from '../src/coreClient.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { idpLedgerKey, ledgerTtlSeconds } from '../src/idpSessionLedger.js';
import { createMetrics, type BffMetrics } from '../src/metrics.js';
import type { IdpLogoutOutcome, OidcService } from '../src/oidc.js';
import { createServer } from '../src/server.js';
import { createSessionStore, type SessionStore } from '../src/session.js';
import { cookieHeader, cookieValues, fakeCore, setCookieFor, testConfig, type FakeCore } from './helpers.js';

const LEDGER = 'agentos_idp_session';
const SESSION = 'agentos_session';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

function core(tenant: string | null = 'fptshop'): FakeCore {
  return fakeCore((request: CoreRequest) => {
    if (request.pathWithQuery === '/auth/me') {
      return json({ username: 'sim.fptshop', roles: [], groups: [], tenant_id: tenant });
    }
    if (request.pathWithQuery.startsWith('/internal/bff/login/')) return json({ ok: true });
    return json({ detail: 'not found' }, 404);
  });
}

interface FakeIdp {
  readonly service: OidcService;
  readonly backChannel: string[];
  /** Kết cục back-channel kế tiếp. */
  outcome: IdpLogoutOutcome;
  /** `expires_in` của token phát ra (giây) — nhỏ ⇒ phiên cần refresh ngay. */
  expiresIn: number;
}

function fakeIdp(): FakeIdp {
  let issued = 0;
  const idp: FakeIdp = {
    backChannel: [],
    outcome: { kind: 'ended' },
    expiresIn: 300,
    service: {
      async start(next) {
        return {
          authorizationUrl: 'https://kc.test/auth?x=1',
          transaction: { codeVerifier: 'V', state: 'st', next, createdAt: Date.now() },
        };
      },
      async complete() {
        issued += 1;
        return { accessToken: `AT_SSO_${issued}`, refreshToken: `RT_SSO_${issued}`, idToken: 'IDT', expiresAt: expiresAt() };
      },
      async passwordGrant() {
        issued += 1;
        return { accessToken: `AT_PW_${issued}`, refreshToken: `RT_PW_${issued}`, idToken: undefined, expiresAt: expiresAt() };
      },
      async refresh() {
        return { accessToken: 'AT_ROTATED', refreshToken: 'RT_ROTATED', idToken: 'IDT2', expiresAt: undefined };
      },
      async buildLogoutUrl(idToken) {
        return `https://kc.test/logout?id_token_hint=${idToken ?? ''}`;
      },
      async endSessionBackchannel(refreshToken) {
        idp.backChannel.push(refreshToken);
        return idp.outcome;
      },
    },
  };
  function expiresAt(): number {
    return Math.floor(Date.now() / 1000) + idp.expiresIn;
  }
  return idp;
}

interface Harness {
  readonly server: FastifyInstance;
  readonly store: SessionStore;
  readonly metrics: BffMetrics;
  readonly idp: FakeIdp;
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
});

function harness(tenant: string | null = 'fptshop'): Harness {
  const config = testConfig();
  const store = createSessionStore(config);
  const metrics = createMetrics();
  const idp = fakeIdp();
  const server = createServer(config, { sessionStore: store, coreClient: core(tenant), metrics, oidcService: idp.service });
  active = server;
  return { server, store, metrics, idp };
}

/** start → callback như trình duyệt; trả mọi cookie trình duyệt đang giữ sau đó. */
async function ssoLogin(h: Harness, jar: Record<string, string> = {}): Promise<Record<string, string>> {
  const started = await h.server.inject({ method: 'GET', url: '/auth/oidc/start', headers: { cookie: cookieHeader(jar) } });
  const afterStart = { ...jar, ...cookieValues(started.headers['set-cookie']) };
  const callback = await h.server.inject({
    method: 'GET',
    url: '/auth/callback?code=abc&state=st',
    headers: { cookie: cookieHeader(afterStart) },
  });
  expect(callback.statusCode).toBe(302);
  return { ...afterStart, ...cookieValues(callback.headers['set-cookie']) };
}

/** Giá trị đã ký của cookie ⇒ id thô (định dạng `@fastify/cookie`: `<value>.<sig>`). */
function ledgerIdOf(jar: Record<string, string>): string {
  const raw = decodeURIComponent(jar[LEDGER] ?? '');
  return raw.slice(0, raw.lastIndexOf('.'));
}

async function idpLogoutCount(metrics: BffMetrics, result: string, reason: string): Promise<number | undefined> {
  const metric = await metrics.idpLogoutTotal.get();
  return metric.values.find((sample) => {
    const labels = sample.labels as Record<string, unknown>;
    return labels.result === result && labels.reason === reason;
  })?.value;
}

/** Cookie bị xoá = `Set-Cookie` cùng tên với `Expires` ở quá khứ. */
function cleared(setCookie: unknown, name: string): boolean {
  return /Expires=Thu, 01 Jan 1970/.test(setCookieFor(setCookie, name) ?? '');
}

describe('đăng nhập ghi sổ phiên Keycloak (cookie riêng, không phải cookie phiên)', () => {
  it('SSO callback ⇒ bản ghi có refresh token + cookie HttpOnly/SameSite=Lax/Path=/bff/auth/Max-Age=SSO max', async () => {
    const h = harness();
    const started = await h.server.inject({ method: 'GET', url: '/auth/oidc/start' });
    const callback = await h.server.inject({
      method: 'GET',
      url: '/auth/callback?code=abc&state=st',
      headers: { cookie: cookieHeader(cookieValues(started.headers['set-cookie'])) },
    });
    const attributes = setCookieFor(callback.headers['set-cookie'], LEDGER) ?? '';
    const jar = cookieValues(callback.headers['set-cookie']);
    const record = await h.store.idpLedger.get(ledgerIdOf(jar));

    expect(record?.refreshToken).toBe('RT_SSO_1');
    expect(attributes).toContain('HttpOnly');
    expect(attributes).toContain('SameSite=Lax');
    expect(attributes).toContain('Path=/bff/auth');
    expect(attributes).toContain(`Max-Age=${testConfig().idpSsoSessionMaxSeconds}`);
    // Không token nào trong cookie/header: cookie chỉ mang id opaque.
    expect(JSON.stringify(callback.headers)).not.toContain('RT_SSO_1');
  });

  it('đăng nhập mật khẩu (client OIDC của BFF) ⇒ cũng ghi sổ', async () => {
    const h = harness();
    const login = await h.server.inject({
      method: 'POST',
      url: '/auth/login',
      payload: { username: 'hr.approver', password: 'pw' },
    });
    expect(login.statusCode).toBe(200);
    const record = await h.store.idpLedger.get(ledgerIdOf(cookieValues(login.headers['set-cookie'])));

    expect(record?.refreshToken).toBe('RT_PW_1');
  });

  it('refresh luân chuyển refresh token ⇒ sổ giữ token MỚI (token cũ đã bị thu hồi)', async () => {
    const h = harness();
    h.idp.expiresIn = 10; // < REFRESH_SKEW ⇒ lượt kế tiếp phải làm mới
    const jar = await ssoLogin(h);
    const probe = await h.server.inject({ method: 'GET', url: '/auth/session', headers: { cookie: cookieHeader(jar) } });
    expect(probe.json()).toMatchObject({ authenticated: true });

    expect((await h.store.idpLedger.get(ledgerIdOf(jar)))?.refreshToken).toBe('RT_ROTATED');
  });
});

describe('/auth/oidc/start dọn phiên Keycloak cũ của trình duyệt (R-6a ca 5)', () => {
  it('có bản ghi ⇒ back-channel với ĐÚNG refresh token đó, rồi xoá bản ghi + cookie sổ', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    const id = ledgerIdOf(jar);
    const start = await h.server.inject({ method: 'GET', url: '/auth/oidc/start', headers: { cookie: cookieHeader(jar) } });

    expect(start.statusCode).toBe(302);
    expect(h.idp.backChannel).toEqual(['RT_SSO_1']);
    expect(await h.store.idpLedger.get(id)).toBeNull();
    expect(cleared(start.headers['set-cookie'], LEDGER)).toBe(true);
    expect(await idpLogoutCount(h.metrics, 'ended', 'account_switch')).toBe(1);
  });

  it('CHỈ xoá cookie phiên (phiên BFF mất, cookie sổ còn) ⇒ vẫn kết thúc phiên Keycloak của A', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    const onlyLedger = { [LEDGER]: jar[LEDGER] ?? '' };
    const start = await h.server.inject({ method: 'GET', url: '/auth/oidc/start', headers: { cookie: cookieHeader(onlyLedger) } });

    expect(start.statusCode).toBe(302);
    expect(h.idp.backChannel).toEqual(['RT_SSO_1']);
  });

  it('phiên BFF hết hạn idle (bản ghi phiên đã mất) ⇒ sổ vẫn dọn được', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    const sid = decodeURIComponent(jar[SESSION] ?? '');
    await h.store.destroy(sid.slice(0, sid.lastIndexOf('.')));
    await h.server.inject({ method: 'GET', url: '/auth/oidc/start', headers: { cookie: cookieHeader(jar) } });

    expect(h.idp.backChannel).toEqual(['RT_SSO_1']);
  });

  it('không có bản ghi, không phiên ⇒ không gọi Keycloak, không đụng cookie sổ (như cũ)', async () => {
    const h = harness();
    const start = await h.server.inject({ method: 'GET', url: '/auth/oidc/start' });

    expect(start.statusCode).toBe(302);
    expect(h.idp.backChannel).toEqual([]);
    expect(setCookieFor(start.headers['set-cookie'], LEDGER)).toBeUndefined();
  });

  it('cookie sổ giả mạo (sai chữ ký) ⇒ bỏ qua, không gọi Keycloak', async () => {
    const h = harness();
    await ssoLogin(h);
    h.idp.backChannel.length = 0;
    await h.server.inject({ method: 'GET', url: '/auth/oidc/start', headers: { cookie: `${LEDGER}=forged.bad` } });

    expect(h.idp.backChannel).toEqual([]);
  });

  it('back-channel lỗi ⇒ start VẪN 302 (không chặn đăng nhập), metric http_error{account_switch}', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    h.idp.outcome = { kind: 'failed', reason: 'http_error', status: 400, oauthError: 'invalid_grant' };
    const start = await h.server.inject({ method: 'GET', url: '/auth/oidc/start', headers: { cookie: cookieHeader(jar) } });

    expect(start.statusCode).toBe(302);
    expect(await idpLogoutCount(h.metrics, 'http_error', 'account_switch')).toBe(1);
    expect(await h.store.idpLedger.get(ledgerIdOf(jar))).toBeNull();
  });

  it('phiên BFF còn sống của người trước ⇒ kết thúc phiên Keycloak + huỷ phiên BFF, một lượt cho mỗi token', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    await h.server.inject({ method: 'GET', url: '/auth/oidc/start', headers: { cookie: cookieHeader(jar) } });
    const probe = await h.server.inject({ method: 'GET', url: '/auth/session', headers: { cookie: cookieHeader(jar) } });

    // Sổ + phiên giữ CÙNG refresh token ⇒ khử trùng: Keycloak chỉ bị gọi một lần.
    expect(h.idp.backChannel).toEqual(['RT_SSO_1']);
    expect(probe.json()).toEqual({ authenticated: false });
  });
});

describe('/auth/login (mật khẩu) cũng dọn phiên Keycloak cũ', () => {
  it('cookie sổ của phiên SSO trước ⇒ back-channel trước khi đăng nhập người mới', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    const login = await h.server.inject({
      method: 'POST',
      url: '/auth/login',
      headers: { cookie: cookieHeader({ [LEDGER]: jar[LEDGER] ?? '' }) },
      payload: { username: 'hr.approver', password: 'pw' },
    });

    expect(login.statusCode).toBe(200);
    expect(h.idp.backChannel).toEqual(['RT_SSO_1']);
    expect((await h.store.idpLedger.get(ledgerIdOf(cookieValues(login.headers['set-cookie']))))?.refreshToken)
      .toBe('RT_PW_2');
  });
});

describe('đăng nhập bị từ chối sau khi Keycloak đã phát token ⇒ phiên Keycloak đó kết thúc ngay', () => {
  // Không có phiên BFF, không có bản ghi sổ ⇒ nếu không kết thúc ở đây, phiên Keycloak
  // (+ cookie SSO) của người chưa có đơn vị chặn người kế tiếp: DIFFERENT_USER_AUTHENTICATED.
  it('SSO: chưa gán đơn vị ⇒ back-channel bằng refresh token vừa phát, không ghi sổ', async () => {
    const h = harness(null);
    const started = await h.server.inject({ method: 'GET', url: '/auth/oidc/start' });
    const callback = await h.server.inject({
      method: 'GET',
      url: '/auth/callback?code=abc&state=st',
      headers: { cookie: cookieHeader(cookieValues(started.headers['set-cookie'])) },
    });

    expect(callback.statusCode).toBe(302);
    expect(callback.headers.location).toBe('/login?error=no_tenant');
    expect(h.idp.backChannel).toEqual(['RT_SSO_1']);
    expect(await idpLogoutCount(h.metrics, 'ended', 'login_refused')).toBe(1);
    expect(setCookieFor(callback.headers['set-cookie'], LEDGER)).toBeUndefined();
  });

  it('mật khẩu: chưa gán đơn vị ⇒ 403 no_tenant + back-channel bằng refresh token vừa phát', async () => {
    const h = harness(null);
    const response = await h.server.inject({
      method: 'POST',
      url: '/auth/login',
      payload: { username: 'sim.nounit', password: 'pw' },
    });

    expect(response.statusCode).toBe(403);
    expect(h.idp.backChannel).toEqual(['RT_PW_1']);
    expect(await idpLogoutCount(h.metrics, 'ended', 'login_refused')).toBe(1);
  });
});

describe('logout xoá sổ', () => {
  it('SSO: bản ghi + cookie sổ bị xoá, vẫn front-channel (không back-channel)', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    const id = ledgerIdOf(jar);
    const logout = await h.server.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader(jar), origin: 'http://localhost', [CSRF_HEADER]: jar.agentos_csrf ?? '' },
    });

    expect(logout.statusCode).toBe(200);
    expect(await h.store.idpLedger.get(id)).toBeNull();
    expect(cleared(logout.headers['set-cookie'], LEDGER)).toBe(true);
    expect(h.idp.backChannel).toEqual([]);
  });

  it('mật khẩu: back-channel reason=logout, bản ghi bị xoá', async () => {
    const h = harness();
    const login = await h.server.inject({ method: 'POST', url: '/auth/login', payload: { username: 'u', password: 'p' } });
    const jar = cookieValues(login.headers['set-cookie']);
    const logout = await h.server.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader(jar), origin: 'http://localhost', [CSRF_HEADER]: jar.agentos_csrf ?? '' },
    });

    expect(logout.statusCode).toBe(204);
    expect(h.idp.backChannel).toEqual(['RT_PW_1']);
    expect(await idpLogoutCount(h.metrics, 'ended', 'logout')).toBe(1);
    expect(await h.store.idpLedger.get(ledgerIdOf(jar))).toBeNull();
  });

  it('không còn phiên BFF nhưng còn cookie sổ ⇒ logout kết thúc phiên Keycloak bằng sổ', async () => {
    const h = harness();
    const jar = await ssoLogin(h);
    const logout = await h.server.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader({ [LEDGER]: jar[LEDGER] ?? '' }) },
    });

    expect(logout.statusCode).toBe(204);
    expect(h.idp.backChannel).toEqual(['RT_SSO_1']);
    expect(await idpLogoutCount(h.metrics, 'ended', 'logout')).toBe(1);
  });
});

describe('sổ redis — cùng client với session store', () => {
  function fakeRedis(): Redis & { readonly entries: Map<string, { value: string; ttl: number }> } {
    const entries = new Map<string, { value: string; ttl: number }>();
    return {
      entries,
      async get(key: string) {
        return entries.get(key)?.value ?? null;
      },
      async set(key: string, value: string, _mode: string, ttl: number) {
        entries.set(key, { value, ttl });
        return 'OK';
      },
      async del(key: string) {
        return entries.delete(key) ? 1 : 0;
      },
      async quit() {
        return 'OK';
      },
      on() {
        return this;
      },
    } as unknown as Redis & { readonly entries: Map<string, { value: string; ttl: number }> };
  }

  it('khoá `agentos:bff:idp:` + TTL = phần còn lại của SSO session max kể từ lúc đăng nhập', async () => {
    const config = testConfig({ sessionStore: 'redis', idpSsoSessionMaxSeconds: 36_000 });
    const client = fakeRedis();
    const store = createSessionStore(config, { redisClient: client });
    const loginAt = Date.now() - 3_600_000;
    await store.idpLedger.put('L1', { refreshToken: 'RT', loginAt });

    const entry = client.entries.get(idpLedgerKey('L1'));
    expect(idpLedgerKey('L1')).toBe('agentos:bff:idp:L1');
    expect(entry?.ttl).toBeGreaterThanOrEqual(32_399);
    expect(entry?.ttl).toBeLessThanOrEqual(32_400);
    expect((await store.idpLedger.get('L1'))?.refreshToken).toBe('RT');
    await store.idpLedger.delete('L1');
    expect(client.entries.has(idpLedgerKey('L1'))).toBe(false);
    await store.close();
  });

  it('quá SSO max ⇒ không ghi; bản ghi rác ⇒ null + xoá', async () => {
    const config = testConfig({ sessionStore: 'redis', idpSsoSessionMaxSeconds: 60 });
    const client = fakeRedis();
    const store = createSessionStore(config, { redisClient: client });
    const stale = { refreshToken: 'RT', loginAt: Date.now() - 120_000 };
    expect(ledgerTtlSeconds(stale, config, Date.now())).toBeLessThanOrEqual(0);
    await store.idpLedger.put('OLD', stale);
    expect(client.entries.has(idpLedgerKey('OLD'))).toBe(false);

    client.entries.set(idpLedgerKey('BAD'), { value: '{"x":1}', ttl: 60 });
    expect(await store.idpLedger.get('BAD')).toBeNull();
    expect(client.entries.has(idpLedgerKey('BAD'))).toBe(false);
    await store.close();
  });
});
