/**
 * Đăng nhập SSO qua BFF (spec `v3-sso-login` T-3 — R-3, R-4).
 *
 * Mỗi `describe` chốt một bản sửa và phải đỏ khi gỡ nó:
 *   • `/auth/providers` public + 503 khi core chết (không bao giờ "rỗng");
 *   • allow-list `idp` ở `/auth/oidc/start` (alias lạ ⇒ 400);
 *   • `kc_idp_hint` có mặt trên URL authorize THẬT (openid-client thật);
 *   • `safeNextPath` chặn mọi biến thể open-redirect;
 *   • callback: chưa gán đơn vị ⇒ redirect `NO_TENANT_REDIRECT`, không phiên;
 *   • logout: `end_session_url` mang `post_logout_redirect_uri` + `id_token_hint`;
 *   • `prompt=login` LUÔN có trên URL authorize (R-4/D-4: không tái dùng phiên SSO của người khác);
 *   • logout phiên SSO vẫn front-channel, KHÔNG gọi back-channel (R-4);
 *   • đổi code gửi đúng `redirect_uri` cấu hình, kể cả khi callback tới qua http (#1634).
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  PROVIDERS_CACHE_TTL_MS,
  createProvidersSource,
} from '../src/authProviders.js';
import { NO_TENANT_REDIRECT } from '../src/authRoutes.js';
import type { BffOidcConfig } from '../src/config.js';
import { CoreUnreachableError, type CoreRequest } from '../src/coreClient.js';
import { backchannelFetch, createOidcService, safeNextPath, type OidcService } from '../src/oidc.js';
import { createServer } from '../src/server.js';
import { createSessionStore } from '../src/session.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { cookieHeader, cookieValues, fakeCore, testConfig, type FakeCore } from './helpers.js';

const PROVIDERS = {
  authority: 'https://kc.test/realms/ain-dev',
  providers: [
    { alias: 'frt-identity', label: 'FPTShop' },
    { alias: 'frt-identity-lc', label: 'Long Châu' },
  ],
};

const ME_OK = {
  username: 'sso.user',
  email: 'sso.user@local',
  name: 'SSO User',
  roles: [],
  groups: ['/chains/fptshop'],
  capabilities: [],
  tenant_id: 'fptshop',
  identity_provider: 'frt-identity',
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

/** Core giả định tuyến theo path; `me` quyết định câu trả lời của `/auth/me`. */
function routedCore(options: { providers?: () => Response; me?: () => Response } = {}): FakeCore {
  return fakeCore((request: CoreRequest) => {
    if (request.pathWithQuery === '/auth/providers') return (options.providers ?? (() => json(PROVIDERS)))();
    if (request.pathWithQuery === '/auth/me') return (options.me ?? (() => json(ME_OK)))();
    return json({ detail: 'not found' }, 404);
  });
}

interface StartCall {
  readonly next: string;
  readonly idpHint: string | undefined;
}

/** Lượt gọi logout vào OIDC giả — để chốt đường front- vs back-channel. */
interface LogoutCalls {
  readonly frontChannel: (string | undefined)[];
  readonly backChannel: string[];
}

function fakeOidc(calls: StartCall[] = [], logout: LogoutCalls = { frontChannel: [], backChannel: [] }): OidcService {
  return {
    async start(next, options) {
      calls.push({ next, idpHint: options?.idpHint });
      return {
        authorizationUrl: 'https://kc.test/realms/ain-dev/protocol/openid-connect/auth?x=1',
        transaction: { codeVerifier: 'VERIFIER', state: 'st', next, createdAt: Date.now() },
      };
    },
    async complete() {
      return { accessToken: 'AT_SECRET', refreshToken: 'RT_SECRET', idToken: 'IDT', expiresAt: undefined };
    },
    async buildLogoutUrl(idToken) {
      logout.frontChannel.push(idToken);
      return `https://kc.test/realms/ain-dev/protocol/openid-connect/logout?id_token_hint=${idToken ?? ''}`;
    },
    async endSessionBackchannel(refreshToken) {
      logout.backChannel.push(refreshToken);
      return { kind: 'ended' };
    },
    async passwordGrant() {
      return { accessToken: 'AT_PW', refreshToken: 'RT_PW', idToken: undefined, expiresAt: undefined };
    },
    async refresh() {
      return { accessToken: 'AT_NEW', refreshToken: 'RT_NEW', idToken: undefined, expiresAt: undefined };
    },
  };
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
  vi.unstubAllGlobals();
});

/** `oidc: null` = BFF chưa cấu hình OIDC. */
function app(core: FakeCore, oidc: OidcService | null = fakeOidc()): FastifyInstance {
  const config = testConfig();
  const built = createServer(config, {
    sessionStore: createSessionStore(config),
    coreClient: core,
    ...(oidc === null ? {} : { oidcService: oidc }),
  });
  active = built;
  return built;
}

describe('GET /auth/providers (public)', () => {
  it('trả {providers:[{alias,label}]} từ core, không cần phiên, không lộ authority', async () => {
    const core = routedCore();
    const response = await app(core).inject({ method: 'GET', url: '/auth/providers' });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ providers: PROVIDERS.providers });
    expect(core.calls[0]?.headers.authorization).toBeUndefined();
  });

  it('cache ngắn: lần gọi thứ hai trong TTL không chạm core', async () => {
    const core = routedCore();
    const server = app(core);
    await server.inject({ method: 'GET', url: '/auth/providers' });
    await server.inject({ method: 'GET', url: '/auth/providers' });

    expect(core.calls.filter((c) => c.pathWithQuery === '/auth/providers')).toHaveLength(1);
  });

  it('hết TTL ⇒ đọc lại core (admin tắt IdP thì nút biến mất)', async () => {
    let clock = 0;
    const core = routedCore();
    const source = createProvidersSource(core, () => clock);
    await source.list();
    clock = PROVIDERS_CACHE_TTL_MS + 1;
    await source.list();

    expect(core.calls).toHaveLength(2);
  });

  it('gộp request đang bay: 5 list() đồng thời chỉ gọi core 1 lần, cùng một catalog', async () => {
    let release: (r: Response) => void = () => undefined;
    const gate = new Promise<Response>((resolve) => {
      release = resolve;
    });
    const core = fakeCore(() => gate);
    const source = createProvidersSource(core, () => 0);

    const results = Promise.all(Array.from({ length: 5 }, () => source.list()));
    await Promise.resolve();
    release(json(PROVIDERS));
    const catalogs = await results;

    expect(core.calls).toHaveLength(1);
    expect(catalogs[0]?.providers).toEqual(PROVIDERS.providers);
    for (const catalog of catalogs) expect(catalog).toBe(catalogs[0]);
  });

  it('lượt đọc bay bị lỗi: mọi lời gọi chờ cùng nhận lỗi, lời gọi kế tiếp gọi core lại', async () => {
    let release: (r: Response) => void = () => undefined;
    let pending: Promise<Response> = new Promise<Response>((resolve) => {
      release = resolve;
    });
    const core = fakeCore(() => pending);
    const source = createProvidersSource(core, () => 0);

    const waiting = Array.from({ length: 3 }, () => source.list());
    const settled = Promise.allSettled(waiting);
    release(json({ code: 'INTERNAL_ERROR' }, 500));
    for (const outcome of await settled) {
      expect(outcome.status).toBe('rejected');
      expect((outcome as PromiseRejectedResult).reason).toMatchObject({
        name: 'ProvidersUnavailableError',
        reason: 'core_status_500',
      });
    }
    expect(core.calls).toHaveLength(1);

    pending = Promise.resolve(json(PROVIDERS));
    const catalog = await source.list();

    expect(core.calls).toHaveLength(2);
    expect(catalog.providers).toEqual(PROVIDERS.providers);
  });

  it('sau lượt thành công, lời gọi trong TTL không chạm core', async () => {
    const core = routedCore();
    const source = createProvidersSource(core, () => 0);
    await Promise.all([source.list(), source.list()]);
    await source.list();

    expect(core.calls).toHaveLength(1);
  });

  it.each([
    ['core 500', routedCore({ providers: () => json({ code: 'INTERNAL_ERROR' }, 500) })],
    ['shape sai', routedCore({ providers: () => json({ providers: [{ alias: 'BAD ALIAS', label: 'x' }] }) })],
    [
      'core không gọi được',
      fakeCore(() => {
        throw new CoreUnreachableError(new Error('ECONNREFUSED'));
      }),
    ],
  ])('%s ⇒ 503 providers_unavailable (không bao giờ là danh sách rỗng)', async (_name, core) => {
    const response = await app(core).inject({ method: 'GET', url: '/auth/providers' });

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'providers_unavailable' });
  });

  it('lỗi không bị cache: core sống lại thì lần sau trả 200', async () => {
    let down = true;
    const core = routedCore({ providers: () => (down ? json({}, 500) : json(PROVIDERS)) });
    const server = app(core);
    expect((await server.inject({ method: 'GET', url: '/auth/providers' })).statusCode).toBe(503);
    down = false;
    expect((await server.inject({ method: 'GET', url: '/auth/providers' })).statusCode).toBe(200);
  });

  it('BFF chưa cấu hình OIDC ⇒ danh sách rỗng, không gọi core', async () => {
    const core = routedCore();
    const response = await app(core, null).inject({ method: 'GET', url: '/auth/providers' });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ providers: [] });
    expect(core.calls).toHaveLength(0);
  });
});

describe('/auth/oidc/start?idp= — allow-list', () => {
  it('alias hợp lệ ⇒ 302 và hint được chuyển cho OIDC', async () => {
    const calls: StartCall[] = [];
    const response = await app(routedCore(), fakeOidc(calls)).inject({
      method: 'GET',
      url: '/auth/oidc/start?idp=frt-identity-lc&next=/runs',
    });

    expect(response.statusCode).toBe(302);
    expect(calls).toEqual([{ next: '/runs', idpHint: 'frt-identity-lc' }]);
  });

  it.each(['evil-idp', 'FRT-IDENTITY', '', 'frt-identity%26prompt%3Dnone'])(
    'alias ngoài allow-list (%j) ⇒ 400 unknown_idp, không redirect',
    async (idp) => {
      const calls: StartCall[] = [];
      const response = await app(routedCore(), fakeOidc(calls)).inject({
        method: 'GET',
        url: `/auth/oidc/start?idp=${idp}`,
      });

      expect(response.statusCode).toBe(400);
      expect(response.json()).toEqual({ error: 'invalid_request', reason: 'unknown_idp' });
      expect(calls).toHaveLength(0);
    },
  );

  it('idp lặp (mảng) ⇒ 400', async () => {
    const response = await app(routedCore()).inject({
      method: 'GET',
      url: '/auth/oidc/start?idp=frt-identity&idp=frt-identity-lc',
    });
    expect(response.statusCode).toBe(400);
  });

  it('IdP bị admin tắt (không còn trong danh sách core) ⇒ 400', async () => {
    const core = routedCore({ providers: () => json({ authority: 'x', providers: [] }) });
    const response = await app(core).inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity' });
    expect(response.statusCode).toBe(400);
  });

  it('core chết khi kiểm idp ⇒ 503 providers_unavailable', async () => {
    const core = routedCore({ providers: () => json({}, 502) });
    const response = await app(core).inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity' });

    expect(response.statusCode).toBe(503);
    expect(response.json()).toEqual({ error: 'providers_unavailable' });
  });

  it('không có idp ⇒ không hint, không gọi core (form Keycloak như cũ)', async () => {
    const calls: StartCall[] = [];
    const core = routedCore();
    const response = await app(core, fakeOidc(calls)).inject({ method: 'GET', url: '/auth/oidc/start' });

    expect(response.statusCode).toBe(302);
    expect(calls).toEqual([{ next: '/', idpHint: undefined }]);
    expect(core.calls).toHaveLength(0);
  });

  it('next ra ngoài ⇒ bị bỏ, về /', async () => {
    const calls: StartCall[] = [];
    await app(routedCore(), fakeOidc(calls)).inject({
      method: 'GET',
      url: '/auth/oidc/start?next=https%3A%2F%2Fevil.example',
    });
    expect(calls[0]?.next).toBe('/');
  });
});

/** openid-client THẬT, discovery trả từ `fetch` giả — URL authorize/end-session là URL thật. */
describe('openid-client thật: kc_idp_hint + end-session', () => {
  const issuer = 'https://kc.test/realms/ain-dev';
  const oidcConfig: BffOidcConfig = {
    issuer,
    clientId: 'agentos-bff',
    clientSecret: 'bff-test-secret',
    redirectUri: 'https://agentos.test:8443/bff/auth/callback',
    postLogoutRedirectUri: 'https://agentos.test:8443/login',
    scope: 'openid profile email',
    allowInsecure: false,
    internalIssuer: undefined,
  };

  function stubDiscovery(): void {
    vi.stubGlobal('fetch', async () =>
      json({
        issuer,
        authorization_endpoint: `${issuer}/protocol/openid-connect/auth`,
        token_endpoint: `${issuer}/protocol/openid-connect/token`,
        end_session_endpoint: `${issuer}/protocol/openid-connect/logout`,
        jwks_uri: `${issuer}/protocol/openid-connect/certs`,
        code_challenge_methods_supported: ['S256'],
      }),
    );
  }

  it('idpHint ⇒ authorize URL có kc_idp_hint=<alias>', async () => {
    stubDiscovery();
    const started = await createOidcService(oidcConfig).start('/runs', { idpHint: 'frt-identity' });
    const url = new URL(started.authorizationUrl);

    expect(url.searchParams.get('kc_idp_hint')).toBe('frt-identity');
    expect(url.searchParams.get('code_challenge_method')).toBe('S256');
  });

  it('không idpHint ⇒ không có kc_idp_hint', async () => {
    stubDiscovery();
    const started = await createOidcService(oidcConfig).start('/');
    expect(new URL(started.authorizationUrl).searchParams.has('kc_idp_hint')).toBe(false);
  });

  it.each([
    ['có idpHint', { idpHint: 'frt-identity' }],
    ['không idpHint', {}],
  ])('%s ⇒ LUÔN prompt=login (Keycloak bỏ cookie SSO cũ, xác thực lại)', async (_name, options) => {
    stubDiscovery();
    const started = await createOidcService(oidcConfig).start('/', options);
    expect(new URL(started.authorizationUrl).searchParams.get('prompt')).toBe('login');
  });

  it('endSessionBackchannel: POST end_session_endpoint, form refresh_token + client_secret_post, có trần thời gian', async () => {
    const seen: { url: string; init: RequestInit | undefined }[] = [];
    vi.stubGlobal('fetch', async (url: string | URL, init?: RequestInit) => {
      if (String(url).endsWith('/.well-known/openid-configuration')) {
        return json({
          issuer,
          authorization_endpoint: `${issuer}/protocol/openid-connect/auth`,
          token_endpoint: `${issuer}/protocol/openid-connect/token`,
          end_session_endpoint: `${issuer}/protocol/openid-connect/logout`,
          jwks_uri: `${issuer}/protocol/openid-connect/certs`,
        });
      }
      seen.push({ url: String(url), init });
      return new Response(null, { status: 204 });
    });
    const outcome = await createOidcService(oidcConfig).endSessionBackchannel('RT_VALUE');
    const form = new URLSearchParams(String(seen[0]?.init?.body ?? ''));

    expect(outcome).toEqual({ kind: 'ended' });
    expect(seen[0]?.url).toBe(`${issuer}/protocol/openid-connect/logout`);
    expect(seen[0]?.init?.method).toBe('POST');
    expect(form.get('refresh_token')).toBe('RT_VALUE');
    expect(form.get('client_id')).toBe('agentos-bff');
    expect(form.get('client_secret')).toBe('bff-test-secret');
    expect(seen[0]?.init?.signal).toBeInstanceOf(AbortSignal);
  });

  it('endSessionBackchannel: AS không công bố end_session_endpoint ⇒ unsupported, không POST', async () => {
    const seen: string[] = [];
    vi.stubGlobal('fetch', async (url: string | URL) => {
      seen.push(String(url));
      return json({
        issuer,
        authorization_endpoint: `${issuer}/protocol/openid-connect/auth`,
        token_endpoint: `${issuer}/protocol/openid-connect/token`,
        jwks_uri: `${issuer}/protocol/openid-connect/certs`,
      });
    });
    expect(await createOidcService(oidcConfig).endSessionBackchannel('RT_VALUE')).toEqual({ kind: 'unsupported' });
    expect(seen).toHaveLength(1);
  });

  it('complete: redirect_uri của token request = redirect_uri cấu hình, dù callback tới qua http (#1634)', async () => {
    const tokenBodies: URLSearchParams[] = [];
    vi.stubGlobal('fetch', async (input: string | URL | Request, init?: RequestInit) => {
      const url = String(input instanceof Request ? input.url : input);
      if (url.endsWith('/protocol/openid-connect/token')) {
        tokenBodies.push(new URLSearchParams(String(init?.body)));
        return json({ access_token: 'AT', token_type: 'Bearer', expires_in: 300, refresh_token: 'RT' });
      }
      return json({
        issuer,
        authorization_endpoint: `${issuer}/protocol/openid-connect/auth`,
        token_endpoint: `${issuer}/protocol/openid-connect/token`,
        jwks_uri: `${issuer}/protocol/openid-connect/certs`,
        code_challenge_methods_supported: ['S256'],
      });
    });
    // TLS kết thúc ở edge ⇒ BFF dựng URL callback bằng scheme nó thấy (http) + host công khai.
    const seenByBff = new URL('http://agentos.test:8443/bff/auth/callback?code=abc&state=st');

    await createOidcService(oidcConfig).complete(seenByBff, {
      codeVerifier: 'v'.repeat(43),
      state: 'st',
      next: '/',
      createdAt: Date.now(),
    });

    expect(tokenBodies).toHaveLength(1);
    expect(tokenBodies[0]?.get('redirect_uri')).toBe(oidcConfig.redirectUri);
    expect(tokenBodies[0]?.get('code')).toBe('abc');
  });

  it('end_session_url mang post_logout_redirect_uri + id_token_hint', async () => {
    stubDiscovery();
    const raw = await createOidcService(oidcConfig).buildLogoutUrl('ID_TOKEN_VALUE');
    const url = new URL(raw ?? '');

    expect(url.pathname).toBe('/realms/ain-dev/protocol/openid-connect/logout');
    expect(url.searchParams.get('post_logout_redirect_uri')).toBe('https://agentos.test:8443/login');
    expect(url.searchParams.get('id_token_hint')).toBe('ID_TOKEN_VALUE');
  });
});

describe('kênh server→Keycloak qua issuer trong cụm (AGENTOS_BFF_OIDC_INTERNAL_ISSUER)', () => {
  const issuer = 'https://agentos.test:8443/auth/realms/agentos';
  const internal = 'http://keycloak.agentos-infra.svc.cluster.local/realms/agentos';
  const base: BffOidcConfig = {
    issuer,
    clientId: 'agentos-web',
    clientSecret: undefined,
    redirectUri: 'https://agentos.test:8443/bff/auth/callback',
    postLogoutRedirectUri: '',
    scope: 'openid profile email',
    allowInsecure: true,
    internalIssuer: internal,
  };

  it('discovery đi tới issuer trong cụm, authorize URL vẫn là issuer công khai', async () => {
    const seen: string[] = [];
    vi.stubGlobal('fetch', async (url: string | URL) => {
      seen.push(String(url));
      return json({
        issuer,
        authorization_endpoint: `${issuer}/protocol/openid-connect/auth`,
        token_endpoint: `${issuer}/protocol/openid-connect/token`,
        jwks_uri: `${issuer}/protocol/openid-connect/certs`,
        code_challenge_methods_supported: ['S256'],
      });
    });
    const started = await createOidcService(base).start('/', { idpHint: 'frt-identity' });

    expect(seen).toEqual([`${internal}/.well-known/openid-configuration`]);
    expect(started.authorizationUrl.startsWith(`${issuer}/protocol/openid-connect/auth?`)).toBe(true);
  });

  it('chỉ đổi URL nằm DƯỚI issuer — host/realm khác đi nguyên', async () => {
    const seen: string[] = [];
    vi.stubGlobal('fetch', async (url: string | URL) => {
      seen.push(String(url));
      return new Response('{}');
    });
    const route = backchannelFetch(`${issuer}/`, internal);
    const options = { body: undefined, headers: {}, method: 'GET', redirect: 'manual' } as const;
    await route(`${issuer}/protocol/openid-connect/token`, options);
    await route(`${issuer}-evil/protocol/openid-connect/token`, options);
    await route('https://other.example/x', options);

    expect(seen).toEqual([
      `${internal}/protocol/openid-connect/token`,
      `${issuer}-evil/protocol/openid-connect/token`,
      'https://other.example/x',
    ]);
  });
});

describe('safeNextPath — chống open redirect', () => {
  it.each([
    'https://evil.example',
    'http:evil.example',
    'javascript:alert(1)',
    '//evil.example',
    '/\\evil.example',
    '\\\\evil.example',
    '/\t/evil.example',
    '/\n/evil.example',
    '/%2F%2Fevil.example',
    '/%2fevil.example',
    '%2F%2Fevil.example',
    '/%5Cevil.example',
    '/%5cevil.example',
    '/%09/evil.example',
    '/%252F%252Fevil.example',
    // dot-segment ⇒ `//` sau chuẩn hoá (review Pass 1, F-R1)
    '/.//evil.example',
    '/a/..//evil.example',
    '/%2e//evil.example',
    '/./%2F/evil.example',
    // không ổn định sau 4 lần decode ⇒ fail-closed
    '/%2525252525252F%2Fevil.example',
    '/%E0%A4%A',
    'runs',
    `/${'a'.repeat(3000)}`,
  ])('%j ⇒ /', (raw) => {
    expect(safeNextPath(raw)).toBe('/');
  });

  it.each([
    ['/runs', '/runs'],
    ['/workforce/abc?tab=skills#top', '/workforce/abc?tab=skills#top'],
    ['/kb-chat?q=a%20b', '/kb-chat?q=a%20b'],
    ['/a/../b', '/b'],
  ])('%j ⇒ %j (path nội bộ giữ nguyên)', (raw, expected) => {
    expect(safeNextPath(raw)).toBe(expected);
  });
});

describe('callback — chưa gán đơn vị (R-4)', () => {
  /** start → lấy cookie tx đã ký → callback, đúng như trình duyệt làm. */
  async function callback(core: FakeCore) {
    const server = app(core);
    const started = await server.inject({ method: 'GET', url: '/auth/oidc/start?next=/runs' });
    const tx = cookieValues(started.headers['set-cookie']);
    return server.inject({
      method: 'GET',
      url: '/auth/callback?code=abc&state=st',
      headers: { cookie: cookieHeader(tx) },
    });
  }

  it.each([
    ['200 + tenant_id null', () => json({ ...ME_OK, tenant_id: null })],
    ['403 NO_TENANT (legacy detail)', () => json({ detail: { error: 'NO_TENANT', message: 'x' } }, 403)],
    ['403 NO_TENANT (problem code)', () => json({ code: 'NO_TENANT' }, 403)],
  ])('%s ⇒ 302 về trang "chưa được gán đơn vị", KHÔNG phát phiên', async (_name, me) => {
    const response = await callback(routedCore({ me }));

    expect(response.statusCode).toBe(302);
    expect(response.headers.location).toBe(NO_TENANT_REDIRECT);
    expect(NO_TENANT_REDIRECT).toBe('/login?error=no_tenant');
    expect(Object.keys(cookieValues(response.headers['set-cookie']))).not.toContain('agentos_session');
    expect(JSON.stringify(response.headers)).not.toContain('AT_SECRET');
  });

  it('có đơn vị ⇒ phiên + redirect về next như cũ', async () => {
    const response = await callback(routedCore());

    expect(response.statusCode).toBe(302);
    expect(response.headers.location).toBe('/runs');
    expect(String(response.headers['set-cookie'])).toContain('agentos_session=');
  });

  it.each([
    ['core 500', () => json({ code: 'INTERNAL_ERROR' }, 500)],
    ['403 khác NO_TENANT', () => json({ detail: { error: 'FORBIDDEN' } }, 403)],
  ])('%s ⇒ vẫn 502 profile_unavailable (lỗi core thật)', async (_name, me) => {
    const response = await callback(routedCore({ me }));

    expect(response.statusCode).toBe(502);
    expect(response.json()).toEqual({ error: 'core_error', reason: 'profile_unavailable' });
  });
});

describe('logout phiên SSO — front-channel như cũ (R-4)', () => {
  it('trả end_session_url với id_token_hint, KHÔNG gọi back-channel', async () => {
    const logout: LogoutCalls = { frontChannel: [], backChannel: [] };
    const server = app(routedCore(), fakeOidc([], logout));
    const started = await server.inject({ method: 'GET', url: '/auth/oidc/start?next=/runs' });
    const callback = await server.inject({
      method: 'GET',
      url: '/auth/callback?code=abc&state=st',
      headers: { cookie: cookieHeader(cookieValues(started.headers['set-cookie'])) },
    });
    const cookies = cookieValues(callback.headers['set-cookie']);
    const response = await server.inject({
      method: 'POST',
      url: '/auth/logout',
      headers: { cookie: cookieHeader(cookies), origin: 'http://localhost', [CSRF_HEADER]: cookies.agentos_csrf ?? '' },
    });

    expect(response.statusCode).toBe(200);
    expect(response.json().end_session_url).toContain('id_token_hint=IDT');
    expect(logout).toEqual({ frontChannel: ['IDT'], backChannel: [] });
  });
});
