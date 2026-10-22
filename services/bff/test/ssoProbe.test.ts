/**
 * Lá chắn quanh SSO (`ssoProbe.ts`, spec `v3-identity-access-layer` D-4 sửa đổi
 * 2026-10-22 — lỗi CI "SSO tái dùng phiên tài khoản test").
 *
 * Mỗi `describe` phải đỏ khi gỡ phần tương ứng:
 *   • `/auth/oidc/start?idp=` ⇒ lượt DÒ: `prompt=none`, KHÔNG `kc_idp_hint`, tx `probe`;
 *   • callback dò có code ⇒ đổi token + back-channel kết thúc phiên đó + sang SSO thật,
 *     KHÔNG cookie phiên, KHÔNG gọi core;
 *   • callback dò `login_required` ⇒ thẳng sang SSO, không gọi Keycloak;
 *   • dò đổi code lỗi ⇒ vẫn sang SSO, metric `exchange_failed`;
 *   • callback SSO, IdP của danh tính ≠ IdP đã yêu cầu ⇒ không phiên, kết thúc phiên
 *     Keycloak, về `/login?error=sso_identity_mismatch`;
 *   • thiếu claim ⇒ cho qua + metric `idp_unverified`;
 *   • không có tx đã ký (giả `phase`) ⇒ 400, không đi đâu cả.
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { BffOidcConfig } from '../src/config.js';
import type { CoreRequest } from '../src/coreClient.js';
import { createMetrics, type BffMetrics } from '../src/metrics.js';
import { createOidcService, type OidcService, type OidcStartOptions, type OidcTransaction } from '../src/oidc.js';
import { createServer } from '../src/server.js';
import { createSessionStore } from '../src/session.js';
import { SSO_IDENTITY_MISMATCH_REDIRECT } from '../src/ssoProbe.js';
import { cookieHeader, cookieValues, fakeCore, testConfig, type FakeCore } from './helpers.js';

const TX = 'agentos_oidc_tx';
const SESSION = 'agentos_session';
const KC = 'https://kc.test/realms/ain-dev';
const PROVIDERS = {
  authority: KC,
  providers: [
    { alias: 'frt-identity', label: 'FPTShop' },
    { alias: 'frt-identity-lc', label: 'Long Châu' },
  ],
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

/** `/auth/me` trả `identity_provider` do test quy định (`undefined` ⇒ field vắng). */
function core(identityProvider: string | null | undefined): FakeCore {
  return fakeCore((request: CoreRequest) => {
    if (request.pathWithQuery === '/auth/providers') return json(PROVIDERS);
    if (request.pathWithQuery === '/auth/me') {
      return json({
        username: 'sim.fptshop',
        roles: [],
        groups: ['/chains/fptshop'],
        tenant_id: 'fptshop',
        ...(identityProvider === undefined ? {} : { identity_provider: identityProvider }),
      });
    }
    return json({ detail: 'not found' }, 404);
  });
}

/**
 * IdP giả nhưng GIỮ hành vi của `createOidcService.start` mà route dựa vào (phase/idp
 * trong tx, `prompt` + hint trên URL) — phần URL thật được chốt riêng bằng openid-client
 * thật ở describe đầu.
 */
interface FakeIdp {
  readonly service: OidcService;
  readonly starts: OidcStartOptions[];
  readonly completes: OidcTransaction[];
  readonly backChannel: string[];
  failComplete: boolean;
  failBackChannel: boolean;
}

function fakeIdp(): FakeIdp {
  let issued = 0;
  const idp: FakeIdp = {
    starts: [],
    completes: [],
    backChannel: [],
    failComplete: false,
    failBackChannel: false,
    service: {
      async start(next, options = {}) {
        idp.starts.push(options);
        const probe = options.probe === true;
        const url = new URL(`${KC}/protocol/openid-connect/auth`);
        url.searchParams.set('prompt', probe ? 'none' : 'login');
        if (!probe && options.idpHint !== undefined) url.searchParams.set('kc_idp_hint', options.idpHint);
        url.searchParams.set('n', String(idp.starts.length));
        return {
          authorizationUrl: url.href,
          transaction: {
            codeVerifier: `V${idp.starts.length}`,
            state: undefined,
            next,
            createdAt: Date.now(),
            phase: probe ? 'probe' : 'sso',
            idp: options.idpHint,
          },
        };
      },
      async complete(_url, transaction) {
        idp.completes.push(transaction);
        if (idp.failComplete) throw new Error('invalid_grant');
        issued += 1;
        return { accessToken: `AT_${issued}`, refreshToken: `RT_${issued}`, idToken: 'IDT', expiresAt: undefined };
      },
      async endSessionBackchannel(refreshToken) {
        idp.backChannel.push(refreshToken);
        if (idp.failBackChannel) return { kind: 'failed', reason: 'http_error', status: 400, oauthError: 'invalid_grant' };
        return { kind: 'ended' };
      },
      async passwordGrant() {
        throw new Error('not used');
      },
      async refresh() {
        throw new Error('not used');
      },
      async buildLogoutUrl() {
        return null;
      },
    },
  };
  return idp;
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
  vi.unstubAllGlobals();
});

interface Harness {
  readonly server: FastifyInstance;
  readonly metrics: BffMetrics;
  readonly idp: FakeIdp;
  readonly core: FakeCore;
}

/** `identityProvider` vắng trong `options` ⇒ `frt-identity`; `undefined` tường minh ⇒ field vắng ở `/auth/me`. */
function harness(options: { identityProvider?: string | null | undefined; oidc?: OidcService } = {}): Harness {
  const identityProvider = 'identityProvider' in options ? options.identityProvider : 'frt-identity';
  const oidc = options.oidc;
  const config = testConfig();
  const metrics = createMetrics();
  const idp = fakeIdp();
  const backend = core(identityProvider);
  const server = createServer(config, {
    sessionStore: createSessionStore(config),
    coreClient: backend,
    metrics,
    oidcService: oidc ?? idp.service,
  });
  active = server;
  return { server, metrics, idp, core: backend };
}

async function guardCount(metrics: BffMetrics, stage: string, result: string): Promise<number> {
  const metric = await metrics.ssoGuardTotal.get();
  return metric.values.find((sample) => {
    const labels = sample.labels as Record<string, unknown>;
    return labels.stage === stage && labels.result === result;
  })?.value ?? 0;
}

async function idpLogoutCount(metrics: BffMetrics, result: string, reason: string): Promise<number> {
  const metric = await metrics.idpLogoutTotal.get();
  return metric.values.find((sample) => {
    const labels = sample.labels as Record<string, unknown>;
    return labels.result === result && labels.reason === reason;
  })?.value ?? 0;
}

/** Tx trong cookie đã ký (đọc lại bằng chính khoá của app). */
function txFrom(server: FastifyInstance, setCookie: unknown): OidcTransaction {
  const raw = cookieValues(setCookie)[TX];
  const unsigned = server.unsignCookie(decodeURIComponent(raw ?? ''));
  expect(unsigned.valid).toBe(true);
  return JSON.parse(unsigned.value ?? '') as OidcTransaction;
}

/** start?idp= → (cookie tx dò) → callback dò với `query`. */
async function probeCallback(h: Harness, query: string) {
  const started = await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity&next=/runs' });
  const response = await h.server.inject({
    method: 'GET',
    url: `/auth/callback?${query}`,
    headers: { cookie: cookieHeader(cookieValues(started.headers['set-cookie'])) },
  });
  return { started, response };
}

describe('start?idp= ⇒ lượt dò prompt=none (openid-client thật)', () => {
  const oidcConfig: BffOidcConfig = {
    issuer: KC,
    clientId: 'agentos-bff',
    clientSecret: 'bff-test-secret',
    redirectUri: 'https://agentos.test:8443/bff/auth/callback',
    postLogoutRedirectUri: '',
    scope: 'openid profile email',
    allowInsecure: false,
    internalIssuer: undefined,
  };

  it('302 tới authorize với prompt=none, KHÔNG kc_idp_hint; tx phase=probe nhớ idp + next', async () => {
    vi.stubGlobal('fetch', async () =>
      json({
        issuer: KC,
        authorization_endpoint: `${KC}/protocol/openid-connect/auth`,
        token_endpoint: `${KC}/protocol/openid-connect/token`,
        jwks_uri: `${KC}/protocol/openid-connect/certs`,
        code_challenge_methods_supported: ['S256'],
      }),
    );
    const h = harness({ oidc: createOidcService(oidcConfig) });
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity&next=/runs' });
    const location = new URL(String(response.headers.location));

    expect(response.statusCode).toBe(302);
    expect(location.searchParams.get('prompt')).toBe('none');
    expect(location.searchParams.has('kc_idp_hint')).toBe(false);
    expect(location.searchParams.get('redirect_uri')).toBe(oidcConfig.redirectUri);
    expect(location.searchParams.get('code_challenge_method')).toBe('S256');
    expect(txFrom(h.server, response.headers['set-cookie'])).toMatchObject({
      phase: 'probe',
      idp: 'frt-identity',
      next: '/runs',
    });
  });

  it('không idp ⇒ không dò: prompt=login như cũ, tx phase=sso không idp', async () => {
    const h = harness();
    const response = await h.server.inject({ method: 'GET', url: '/auth/oidc/start' });

    expect(h.idp.starts).toEqual([{}]);
    expect(new URL(String(response.headers.location)).searchParams.get('prompt')).toBe('login');
    expect(txFrom(h.server, response.headers['set-cookie']).idp).toBeUndefined();
  });
});

describe('callback của lượt dò', () => {
  it('có code ⇒ đổi token, kết thúc phiên đó back-channel, sang SSO thật; KHÔNG phiên, KHÔNG gọi core', async () => {
    const h = harness();
    const { response } = await probeCallback(h, 'code=STALE&state=x');
    const location = new URL(String(response.headers.location));
    const cookies = cookieValues(response.headers['set-cookie']);

    expect(h.idp.completes.map((tx) => tx.phase)).toEqual(['probe']);
    expect(h.idp.backChannel).toEqual(['RT_1']);
    expect(response.statusCode).toBe(302);
    expect(location.searchParams.get('kc_idp_hint')).toBe('frt-identity');
    expect(location.searchParams.get('prompt')).toBe('login');
    expect(h.idp.starts).toEqual([{ idpHint: 'frt-identity', probe: true }, { idpHint: 'frt-identity' }]);
    expect(Object.keys(cookies)).not.toContain(SESSION);
    // Tx MỚI (PKCE mới, phase sso) cho lượt SSO thật.
    expect(txFrom(h.server, response.headers['set-cookie'])).toMatchObject({ phase: 'sso', idp: 'frt-identity', codeVerifier: 'V2', next: '/runs' });
    // Không `/auth/me`, không audit/login-check cho phiên lạ.
    expect(h.core.calls.filter((c) => c.pathWithQuery !== '/auth/providers')).toHaveLength(0);
    expect(JSON.stringify(response.headers)).not.toContain('AT_1');
    expect(await guardCount(h.metrics, 'probe', 'session_ended')).toBe(1);
    expect(await idpLogoutCount(h.metrics, 'ended', 'sso_probe')).toBe(1);
  });

  it.each(['login_required', 'interaction_required', 'consent_required'])(
    'error=%s ⇒ thẳng sang SSO, không đổi code, không back-channel',
    async (error) => {
      const h = harness();
      const { response } = await probeCallback(h, `error=${error}&state=x`);

      expect(response.statusCode).toBe(302);
      expect(new URL(String(response.headers.location)).searchParams.get('kc_idp_hint')).toBe('frt-identity');
      expect(h.idp.completes).toHaveLength(0);
      expect(h.idp.backChannel).toHaveLength(0);
      expect(await guardCount(h.metrics, 'probe', 'no_session')).toBe(1);
    },
  );

  it('đổi code lỗi ⇒ vẫn sang SSO (không chặn đăng nhập), metric exchange_failed', async () => {
    const h = harness();
    h.idp.failComplete = true;
    const { response } = await probeCallback(h, 'code=STALE&state=x');

    expect(response.statusCode).toBe(302);
    expect(new URL(String(response.headers.location)).searchParams.get('kc_idp_hint')).toBe('frt-identity');
    expect(h.idp.backChannel).toHaveLength(0);
    expect(await guardCount(h.metrics, 'probe', 'exchange_failed')).toBe(1);
  });

  it('đổi code được nhưng back-channel logout lỗi ⇒ vẫn sang SSO, metric end_failed (KHÔNG session_ended)', async () => {
    const h = harness();
    h.idp.failBackChannel = true;
    const { response } = await probeCallback(h, 'code=STALE&state=x');

    expect(response.statusCode).toBe(302);
    expect(new URL(String(response.headers.location)).searchParams.get('kc_idp_hint')).toBe('frt-identity');
    expect(h.idp.backChannel).toEqual(['RT_1']);
    expect(await guardCount(h.metrics, 'probe', 'end_failed')).toBe(1);
    expect(await guardCount(h.metrics, 'probe', 'session_ended')).toBe(0);
    expect(await idpLogoutCount(h.metrics, 'http_error', 'sso_probe')).toBe(1);
  });

  it('lỗi Keycloak khác ⇒ vẫn sang SSO, metric idp_error', async () => {
    const h = harness();
    const { response } = await probeCallback(h, 'error=temporarily_unavailable');

    expect(response.statusCode).toBe(302);
    expect(h.idp.starts).toHaveLength(2);
    expect(await guardCount(h.metrics, 'probe', 'idp_error')).toBe(1);
  });
});

describe('callback SSO — kiểm IdP của danh tính (lớp B)', () => {
  /** Đi trọn: start → dò (login_required) → callback SSO với code. */
  async function ssoCallback(h: Harness) {
    const { response: toSso } = await probeCallback(h, 'error=login_required');
    return h.server.inject({
      method: 'GET',
      url: '/auth/callback?code=SSO&state=x',
      headers: { cookie: cookieHeader(cookieValues(toSso.headers['set-cookie'])) },
    });
  }

  /** Theo cookie của `response` thêm một vòng: callback với `query`. */
  async function follow(h: Harness, response: { headers: Record<string, unknown> }, query: string) {
    return h.server.inject({
      method: 'GET',
      url: `/auth/callback?${query}`,
      headers: { cookie: cookieHeader(cookieValues(response.headers['set-cookie'])) },
    });
  }

  it('lệch IdP lần đầu ⇒ không phiên, kết thúc phiên Keycloak, thử lại MỘT lần từ bước dò (dấu retried trong cookie tx đã ký, không trên URL)', async () => {
    const h = harness({ identityProvider: 'frt-identity-lc' });
    const response = await ssoCallback(h);
    const location = new URL(String(response.headers.location));

    expect(response.statusCode).toBe(302);
    expect(location.searchParams.get('prompt')).toBe('none');
    expect(location.searchParams.has('kc_idp_hint')).toBe(false);
    expect(String(response.headers.location)).not.toMatch(/retr/i);
    expect(txFrom(h.server, response.headers['set-cookie'])).toMatchObject({
      phase: 'probe', idp: 'frt-identity', retried: true, next: '/runs',
    });
    expect(Object.keys(cookieValues(response.headers['set-cookie']))).not.toContain(SESSION);
    expect(h.idp.backChannel).toEqual(['RT_1']);
    expect(await guardCount(h.metrics, 'verify', 'mismatch_retry')).toBe(1);
    expect(await idpLogoutCount(h.metrics, 'ended', 'sso_mismatch')).toBe(1);
  });

  it('lệch IdP lần hai (sau thử lại) ⇒ fail-closed: không phiên, kết thúc phiên, về /login?error=sso_identity_mismatch', async () => {
    const h = harness({ identityProvider: 'frt-identity-lc' });
    const retry = await ssoCallback(h);
    const probe = await follow(h, retry, 'error=login_required');
    expect(txFrom(h.server, probe.headers['set-cookie'])).toMatchObject({ phase: 'sso', retried: true });
    const response = await follow(h, probe, 'code=SSO2');

    expect(response.statusCode).toBe(302);
    expect(response.headers.location).toBe(SSO_IDENTITY_MISMATCH_REDIRECT);
    expect(SSO_IDENTITY_MISMATCH_REDIRECT).toBe('/login?error=sso_identity_mismatch');
    expect(Object.keys(cookieValues(response.headers['set-cookie']))).not.toContain(SESSION);
    expect(h.idp.backChannel).toEqual(['RT_1', 'RT_2']);
    expect(await guardCount(h.metrics, 'verify', 'mismatch')).toBe(2);
    expect(await guardCount(h.metrics, 'verify', 'mismatch_retry')).toBe(1);
    expect(h.idp.starts).toHaveLength(4);
  });

  it('trùng IdP ⇒ phiên + về next, metric verified', async () => {
    const h = harness({ identityProvider: 'frt-identity' });
    const response = await ssoCallback(h);

    expect(response.headers.location).toBe('/runs');
    expect(Object.keys(cookieValues(response.headers['set-cookie']))).toContain(SESSION);
    expect(h.idp.backChannel).toHaveLength(0);
    expect(await guardCount(h.metrics, 'verify', 'verified')).toBe(1);
  });

  it.each([
    ['field vắng', undefined],
    ['null', null],
  ])('claim %s ⇒ cho qua (phiên + next), metric idp_unverified', async (_name, claim) => {
    const h = harness({ identityProvider: claim });
    const response = await ssoCallback(h);

    expect(response.headers.location).toBe('/runs');
    expect(Object.keys(cookieValues(response.headers['set-cookie']))).toContain(SESSION);
    expect(await guardCount(h.metrics, 'verify', 'idp_unverified')).toBe(1);
  });

  it('không idp (form Keycloak) ⇒ không kiểm, không metric verify', async () => {
    const h = harness({ identityProvider: 'frt-identity' });
    const started = await h.server.inject({ method: 'GET', url: '/auth/oidc/start' });
    const response = await h.server.inject({
      method: 'GET',
      url: '/auth/callback?code=FORM',
      headers: { cookie: cookieHeader(cookieValues(started.headers['set-cookie'])) },
    });

    expect(response.headers.location).toBe('/');
    expect((await h.metrics.ssoGuardTotal.get()).values).toHaveLength(0);
  });
});

describe('phase chỉ đến từ cookie tx ĐÃ KÝ', () => {
  it('callback dò giả (không cookie tx) ⇒ 400 oidc_tx_missing, không đi Keycloak', async () => {
    const h = harness();
    const response = await h.server.inject({ method: 'GET', url: '/auth/callback?error=login_required' });

    expect(response.statusCode).toBe(400);
    expect(response.json()).toEqual({ error: 'invalid_request', reason: 'oidc_tx_missing' });
    expect(h.idp.starts).toHaveLength(0);
  });

  it('cookie tx tự chế (JSON phase=probe, không chữ ký) ⇒ 400, không đổi code, không back-channel', async () => {
    const h = harness();
    const forged = JSON.stringify({ codeVerifier: 'X', next: '/', createdAt: Date.now(), phase: 'probe', idp: 'frt-identity' });
    const response = await h.server.inject({
      method: 'GET',
      url: '/auth/callback?code=ATTACKER',
      headers: { cookie: `${TX}=${encodeURIComponent(forged)}` },
    });

    expect(response.statusCode).toBe(400);
    expect(h.idp.starts).toHaveLength(0);
    expect(h.idp.completes).toHaveLength(0);
    expect(h.idp.backChannel).toHaveLength(0);
  });

  it('tx phase=sso + error=login_required ⇒ KHÔNG coi là lượt dò (không sang SSO lần nữa)', async () => {
    const h = harness();
    const { response: toSso } = await probeCallback(h, 'error=login_required');
    h.idp.failComplete = true;
    const response = await h.server.inject({
      method: 'GET',
      url: '/auth/callback?error=login_required',
      headers: { cookie: cookieHeader(cookieValues(toSso.headers['set-cookie'])) },
    });

    expect(response.statusCode).toBe(400);
    expect(response.json()).toEqual({ error: 'oidc_exchange_failed' });
    expect(h.idp.starts).toHaveLength(2);
  });
});

/**
 * Keycloak giả CÓ TRẠNG THÁI, mô phỏng đúng hàng `ii0` của ma trận
 * (`test-kc/kc-version-matrix.sh`, KC 24.0.5 và 26.3.3): trình duyệt còn phiên của user
 * local ⇒ Keycloak trả code cho user đó, KHÔNG broker, token không có `identity_provider`
 * (điều xảy ra khi `prompt=login` không có hiệu lực). Fixture tệ nhất: kể cả lượt SSO thật
 * (`prompt=login` + hint) cũng tái dùng cookie. Bản sửa vẫn không bao giờ phát phiên cho
 * user local: lượt dò kết thúc phiên đó trước.
 */
describe('Keycloak tái dùng cookie phiên local (fixture ma trận phiên bản)', () => {
  interface Kc { session: 'local' | null; readonly ended: string[]; issued: number }

  function reusingKc(kc: Kc): OidcService {
    const base = fakeIdp().service;
    return {
      ...base,
      async complete() {
        kc.issued += 1;
        // Có phiên ⇒ cookie thắng (bất kể prompt/hint); không phiên ⇒ broker sang IdP.
        const local = kc.session === 'local';
        return {
          accessToken: local ? `AT_LOCAL_${kc.issued}` : `AT_SSO_${kc.issued}`,
          refreshToken: local ? `RT_LOCAL_${kc.issued}` : `RT_SSO_${kc.issued}`,
          idToken: 'IDT',
          expiresAt: undefined,
        };
      },
      async endSessionBackchannel(refreshToken) {
        kc.ended.push(refreshToken);
        if (refreshToken.startsWith('RT_LOCAL')) kc.session = null;
        return { kind: 'ended' };
      },
    };
  }

  /** `/auth/me` theo access token: local ⇒ test account, không claim; SSO ⇒ sim.fptshop. */
  function meByToken(): FakeCore {
    return fakeCore((request: CoreRequest) => {
      if (request.pathWithQuery === '/auth/providers') return json(PROVIDERS);
      if (request.pathWithQuery === '/auth/me') {
        const local = (request.headers.authorization ?? '').includes('AT_LOCAL');
        return json(local
          ? { username: 'hr.manager', roles: [], groups: ['/chains/fptshop'], tenant_id: 'fptshop' }
          : { username: 'sim.fptshop', roles: [], groups: ['/chains/fptshop'], tenant_id: 'fptshop', identity_provider: 'frt-identity' });
      }
      return json({ detail: 'not found' }, 404);
    });
  }

  it('phiên local sẵn có ⇒ dò kết thúc nó, SSO ra sim.fptshop; KHÔNG BAO GIỜ phát phiên / gọi /auth/me cho user local', async () => {
    const kc: Kc = { session: 'local', ended: [], issued: 0 };
    const config = testConfig();
    const backend = meByToken();
    const store = createSessionStore(config);
    const server = createServer(config, { sessionStore: store, coreClient: backend, metrics: createMetrics(), oidcService: reusingKc(kc) });
    active = server;

    const started = await server.inject({ method: 'GET', url: '/auth/oidc/start?idp=frt-identity&next=/runs' });
    // Keycloak: prompt=none + cookie ⇒ code.
    const toSso = await server.inject({
      method: 'GET', url: '/auth/callback?code=P', headers: { cookie: cookieHeader(cookieValues(started.headers['set-cookie'])) },
    });
    expect(kc.ended).toEqual(['RT_LOCAL_1']);
    expect(kc.session).toBeNull();
    // Keycloak: phiên đã chết ⇒ broker ⇒ code của người SSO.
    const done = await server.inject({
      method: 'GET', url: '/auth/callback?code=S', headers: { cookie: cookieHeader(cookieValues(toSso.headers['set-cookie'])) },
    });

    expect(done.headers.location).toBe('/runs');
    const sid = decodeURIComponent(cookieValues(done.headers['set-cookie'])[SESSION] ?? '');
    const session = await store.get(server.unsignCookie(sid).value ?? '');
    expect(session?.user.username).toBe('sim.fptshop');
    expect(backend.calls.some((c) => (c.headers.authorization ?? '').includes('AT_LOCAL'))).toBe(false);
  });
});
