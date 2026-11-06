/**
 * Cookie `tenantId` theo IdP (spec `v3-sso-login` R-9, GitLab #1885).
 *
 * Fastify + `@fastify/cookie` thật; chỉ core (`fakeCore`) và OIDC (start giả) được thay.
 * Mỗi ca chốt một bản sửa và phải đỏ khi gỡ nó:
 *   • IdP có mã + domain ⇒ 302 kèm `Set-Cookie tenantId` đúng TỪNG thuộc tính;
 *   • IdP không mã + domain ⇒ cookie cũ bị xoá (Max-Age=0), đúng Domain;
 *   • có mã + thiếu domain ⇒ 503, không Location, không bắt đầu OIDC;
 *   • core gửi mã sai dạng / alias lạ ⇒ 503 providers_unavailable (không tiêm thuộc tính cookie);
 *   • core cũ không có `tenant_hints` ⇒ như không mã;
 *   • `/auth/providers` public vẫn chỉ `{alias,label}`.
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it } from 'vitest';

import type { BffConfig } from '../src/config.js';
import { createMetrics, type BffMetrics } from '../src/metrics.js';
import type { OidcService } from '../src/oidc.js';
import { createServer } from '../src/server.js';
import { createSessionStore } from '../src/session.js';
import { SSO_TENANT_COOKIE } from '../src/ssoTenantCookie.js';
import { fakeCore, logCollector, setCookieFor, testConfig, type FakeCore } from './helpers.js';

const DOMAIN = '.frt.vn';
const LC_CODE = '7f3c2a10-0b1d-4e5f-9a8b-123456789abc';

const PROVIDERS = [
  { alias: 'frt-identity', label: 'FPTShop' },
  { alias: 'frt-identity-lc', label: 'Long Châu' },
];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

function providersCore(body: unknown): FakeCore {
  return fakeCore((request) =>
    request.pathWithQuery === '/auth/providers' ? json(body) : json({ detail: 'not found' }, 404),
  );
}

const WITH_HINTS = { authority: 'https://kc.test/realms/ain-dev', providers: PROVIDERS, tenant_hints: { 'frt-identity-lc': LC_CODE } };

function fakeOidc(starts: string[]): OidcService {
  const unused = async (): Promise<never> => {
    throw new Error('không được gọi trong test này');
  };
  return {
    async start(next, options) {
      starts.push(options?.idpHint ?? '');
      return {
        authorizationUrl: 'https://kc.test/realms/ain-dev/protocol/openid-connect/auth?x=1',
        transaction: { codeVerifier: 'VERIFIER', state: 'st', next, createdAt: Date.now() },
      };
    },
    complete: unused,
    passwordGrant: unused,
    refresh: unused,
    buildLogoutUrl: async () => null,
    endSessionBackchannel: async () => ({ kind: 'ended' }),
  };
}

interface Harness {
  readonly server: FastifyInstance;
  readonly metrics: BffMetrics;
  readonly starts: string[];
  readonly logs: string[];
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
});

function harness(core: FakeCore, overrides: Partial<BffConfig> = {}): Harness {
  const config = testConfig({ ssoTenantCookieDomain: DOMAIN, ...overrides });
  const metrics = createMetrics();
  const starts: string[] = [];
  const { lines, stream } = logCollector();
  const server = createServer(
    { ...config, logLevel: 'error' },
    { sessionStore: createSessionStore(config), coreClient: core, oidcService: fakeOidc(starts), metrics, logStream: stream },
  );
  active = server;
  return { server, metrics, starts, logs: lines };
}

async function outcomes(metrics: BffMetrics): Promise<Record<string, number>> {
  const out: Record<string, number> = {};
  for (const v of (await metrics.ssoTenantCookieTotal.get()).values) out[String(v.labels.outcome)] = v.value;
  return out;
}

/** Thuộc tính của một `Set-Cookie`, khoá chữ thường. */
function attributes(raw: string): Map<string, string> {
  const [, ...parts] = raw.split(';');
  return new Map(parts.map((part) => {
    const [key = '', ...rest] = part.trim().split('=');
    return [key.toLowerCase(), rest.join('=')] as const;
  }));
}

describe('/auth/oidc/start?idp= — cookie tenantId (R-9)', () => {
  it('IdP có mã + domain ⇒ 302 kèm Set-Cookie tenantId đúng mọi thuộc tính', async () => {
    const h = harness(providersCore(WITH_HINTS));
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity-lc' });

    expect(response.statusCode).toBe(302);
    const raw = setCookieFor(response.headers['set-cookie'], SSO_TENANT_COOKIE);
    expect(raw?.split(';')[0]).toBe(`${SSO_TENANT_COOKIE}=${LC_CODE}`);
    const attrs = attributes(raw ?? '');
    expect(attrs.get('domain')).toBe(DOMAIN);
    expect(attrs.get('path')).toBe('/');
    expect(attrs.get('max-age')).toBe('86400');
    expect(attrs.has('httponly')).toBe(true);
    // `Secure` luôn có, kể cả khi request tới qua http (inject) — không `'auto'`.
    expect(attrs.has('secure')).toBe(true);
    expect(attrs.get('samesite')).toBe('Lax');
    expect(h.starts).toEqual(['frt-identity-lc']);
    expect(await outcomes(h.metrics)).toEqual({ set: 1 });
  });

  it('IdP không mã + domain ⇒ xoá cookie tenantId cũ (Max-Age=0, cùng Domain/Path)', async () => {
    const h = harness(providersCore(WITH_HINTS));
    const response = await h.server.inject({
      method: 'GET',
      url: '/auth/oidc/start?idp=frt-identity',
      headers: { cookie: `${SSO_TENANT_COOKIE}=${LC_CODE}` },
    });

    expect(response.statusCode).toBe(302);
    const raw = setCookieFor(response.headers['set-cookie'], SSO_TENANT_COOKIE);
    expect(raw?.split(';')[0]).toBe(`${SSO_TENANT_COOKIE}=`);
    const attrs = attributes(raw ?? '');
    expect(attrs.get('max-age')).toBe('0');
    expect(attrs.get('domain')).toBe(DOMAIN);
    expect(attrs.get('path')).toBe('/');
    // Cùng Secure/SameSite với lúc đặt (quy ước cookies.ts) — trình duyệt coi là cùng cookie.
    expect(attrs.has('secure')).toBe(true);
    expect(attrs.get('samesite')).toBe('Lax');
    expect(await outcomes(h.metrics)).toEqual({ cleared: 1 });
  });

  it('IdP có mã + thiếu domain ⇒ 503 sso_tenant_cookie_unconfigured, không Location, không bắt đầu OIDC', async () => {
    const h = harness(providersCore(WITH_HINTS), { ssoTenantCookieDomain: undefined });
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity-lc' });

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'sso_tenant_cookie_unconfigured' });
    expect(response.headers.location).toBeUndefined();
    // Không cookie host-only nào lọt ra (kể cả cookie tx của OIDC).
    expect(response.headers['set-cookie']).toBeUndefined();
    expect(h.starts).toHaveLength(0);
    expect(await outcomes(h.metrics)).toEqual({ unconfigured: 1 });
    expect(h.logs.join('\n')).toContain('AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN');
  });

  it('không mã + không domain ⇒ như trước R-9: 302, không Set-Cookie tenantId, không metric', async () => {
    const h = harness(providersCore(WITH_HINTS), { ssoTenantCookieDomain: undefined });
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity' });

    expect(response.statusCode).toBe(302);
    expect(setCookieFor(response.headers['set-cookie'], SSO_TENANT_COOKIE)).toBeUndefined();
    expect(await outcomes(h.metrics)).toEqual({});
  });

  it('không có idp ⇒ không đụng cookie tenantId', async () => {
    const h = harness(providersCore(WITH_HINTS));
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start' });

    expect(response.statusCode).toBe(302);
    expect(setCookieFor(response.headers['set-cookie'], SSO_TENANT_COOKIE)).toBeUndefined();
  });

  it.each([
    ['mã tiêm thuộc tính cookie', { 'frt-identity-lc': 'x;Domain=evil' }],
    ['mã rỗng', { 'frt-identity-lc': '' }],
    ['mã quá 64 ký tự', { 'frt-identity-lc': 'a'.repeat(65) }],
    ['mã không phải chuỗi', { 'frt-identity-lc': 42 }],
    ['alias không có trong providers', { 'evil-idp': 'abc' }],
    ['tenant_hints là mảng', ['abc']],
    ['tenant_hints là null', null],
  ])('core gửi %s ⇒ 503 providers_unavailable, không Set-Cookie', async (_name, hints) => {
    const h = harness(providersCore({ ...WITH_HINTS, tenant_hints: hints }));
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity-lc' });

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'providers_unavailable' });
    expect(response.headers['set-cookie']).toBeUndefined();
    expect(h.starts).toHaveLength(0);
  });

  it('core cũ không có khoá tenant_hints ⇒ như IdP không mã (xoá cookie), vẫn 302', async () => {
    const oldCore: Record<string, unknown> = { ...WITH_HINTS };
    delete oldCore.tenant_hints;
    const h = harness(providersCore(oldCore));
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity-lc' });

    expect(response.statusCode).toBe(302);
    const raw = setCookieFor(response.headers['set-cookie'], SSO_TENANT_COOKIE);
    expect(attributes(raw ?? '').get('max-age')).toBe('0');
    expect(await outcomes(h.metrics)).toEqual({ cleared: 1 });
  });

  it('allow-list và cookie dùng CHUNG một lượt đọc core', async () => {
    const core = providersCore(WITH_HINTS);
    const h = harness(core);
    await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity-lc' });

    expect(core.calls.filter((c) => c.pathWithQuery === '/auth/providers')).toHaveLength(1);
  });
});

describe('GET /auth/providers (public) — R-9 không đổi response', () => {
  it('chỉ trả {alias,label}, không lộ tenant_hints', async () => {
    const h = harness(providersCore(WITH_HINTS));
    const response = await h.server.inject({ method: 'GET', url: '/auth/providers' });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ providers: PROVIDERS });
    expect(response.body).not.toContain(LC_CODE);
  });
});
