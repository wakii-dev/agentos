/**
 * #2207 — sau đăng nhập SSO, BFF trao refresh token cho core (`refreshTokenHandoff.ts`)
 * để bước `item_actor_sso` giữ được phiên của người đứng tên theo phiên SSO.
 *
 * Mỗi test đỏ khi gỡ phần tương ứng:
 *   • callback SSO ⇒ POST `/internal/bff/session/refresh-token`, Bearer nội bộ, đúng cặp
 *     token của lượt đăng nhập đó; không token nào lọt ra response;
 *   • core lỗi / không gọi được / thiếu token nội bộ ⇒ đăng nhập VẪN thành công + metric;
 *   • đăng nhập mật khẩu (ROPC) không gửi gì;
 *   • đường này không bao giờ đi qua proxy `/api/*`.
 */

import type { FastifyBaseLogger, FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { CoreUnreachableError, type CoreRequest } from '../src/coreClient.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { createMetrics, type BffMetrics } from '../src/metrics.js';
import type { OidcService } from '../src/oidc.js';
import { DENIED_CORE_PATHS } from '../src/proxy.js';
import { RefreshTokenHandoff, SESSION_REFRESH_TOKEN_PATH } from '../src/refreshTokenHandoff.js';
import { createServer } from '../src/server.js';
import { createSessionStore } from '../src/session.js';
import { cookieHeader, cookieValues, fakeCore, testConfig, type FakeCore } from './helpers.js';

const INTERNAL = 'Bearer bff-internal-test-token';
const ME_OK = {
  username: 'monitor.sub',
  roles: [],
  groups: ['/chains/fptshop'],
  tenant_id: 'fptshop',
  identity_provider: 'frt-identity',
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

interface Recorded extends FakeCore {
  readonly handoffs: { authorization: string | undefined; body: unknown }[];
}

/** Core giả: `/auth/me` + cổng trao token do test quyết. */
function recordingCore(handoff: () => Response = () => new Response(null, { status: 204 })): Recorded {
  const handoffs: Recorded['handoffs'] = [];
  const core = fakeCore((request: CoreRequest) => {
    if (request.pathWithQuery === '/auth/me') return json(ME_OK);
    if (request.pathWithQuery === SESSION_REFRESH_TOKEN_PATH) {
      handoffs.push({ authorization: request.headers.authorization, body: JSON.parse(String(request.body)) });
      return handoff();
    }
    return json({ ok: true });
  });
  return Object.assign(core, { handoffs });
}

function fakeOidc(): OidcService {
  return {
    async start(next) {
      return {
        authorizationUrl: 'https://kc.test/realms/ain-dev/protocol/openid-connect/auth?x=1',
        transaction: { codeVerifier: 'VERIFIER', state: 'st', next, createdAt: Date.now() },
      };
    },
    async complete() {
      return { accessToken: 'AT_SSO_SECRET', refreshToken: 'RT_SSO_SECRET', idToken: 'IDT', expiresAt: undefined };
    },
    async buildLogoutUrl() {
      return null;
    },
    async endSessionBackchannel() {
      return { kind: 'ended' };
    },
    async passwordGrant() {
      return { accessToken: 'AT_PW_SECRET', refreshToken: 'RT_PW_SECRET', idToken: undefined, expiresAt: undefined };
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

function app(core: FakeCore, metrics: BffMetrics, token: string | null = 'bff-internal-test-token'): FastifyInstance {
  const config = testConfig({ coreInternalToken: token ?? undefined });
  active = createServer(config, {
    sessionStore: createSessionStore(config),
    coreClient: core,
    metrics,
    oidcService: fakeOidc(),
  });
  return active;
}

/** start → cookie tx đã ký → callback, đúng như trình duyệt làm. */
async function ssoLogin(server: FastifyInstance) {
  const started = await server.inject({ method: 'GET', url: '/auth/oidc/start?next=/runs' });
  return server.inject({
    method: 'GET',
    url: '/auth/callback?code=abc&state=st',
    headers: { cookie: cookieHeader(cookieValues(started.headers['set-cookie'])) },
  });
}

async function outcomes(metrics: BffMetrics): Promise<Record<string, number>> {
  const out: Record<string, number> = {};
  for (const v of (await metrics.refreshTokenHandoffTotal.get()).values) out[String(v.labels.outcome)] = v.value;
  return out;
}

describe('callback SSO ⇒ trao refresh token cho core (#2207)', () => {
  it('gửi đúng cặp token của lượt đăng nhập, Bearer nội bộ; response không chứa token', async () => {
    const core = recordingCore();
    const metrics = createMetrics();
    const response = await ssoLogin(app(core, metrics));

    expect(response.statusCode).toBe(302);
    expect(response.headers.location).toBe('/runs');
    expect(String(response.headers['set-cookie'])).toContain('agentos_session=');
    expect(core.handoffs).toEqual([
      { authorization: INTERNAL, body: { access_token: 'AT_SSO_SECRET', refresh_token: 'RT_SSO_SECRET' } },
    ]);
    expect(JSON.stringify(response.headers) + response.body).not.toMatch(/AT_SSO_SECRET|RT_SSO_SECRET/);
    expect(await outcomes(metrics)).toEqual({ stored: 1 });
  });

  it.each([
    ['core 500', () => json({ detail: 'x' }, 500), 'core_refused'],
    ['core không gọi được', () => { throw new CoreUnreachableError(new Error('ECONNREFUSED')); }, 'core_unreachable'],
  ])('%s ⇒ đăng nhập VẪN thành công, metric %s', async (_label, handoff, outcome) => {
    const metrics = createMetrics();
    const response = await ssoLogin(app(recordingCore(handoff), metrics));

    expect(response.statusCode).toBe(302);
    expect(String(response.headers['set-cookie'])).toContain('agentos_session=');
    expect(await outcomes(metrics)).toEqual({ [outcome]: 1 });
  });

  it('BFF thiếu AGENTOS_BFF_INTERNAL_TOKEN ⇒ không gọi core, đăng nhập vẫn thành công', async () => {
    const core = recordingCore();
    const metrics = createMetrics();
    const response = await ssoLogin(app(core, metrics, null));

    expect(response.statusCode).toBe(302);
    expect(core.handoffs).toEqual([]);
    expect(await outcomes(metrics)).toEqual({ internal_token_missing: 1 });
  });

  it('đăng nhập mật khẩu (ROPC) ⇒ không trao token', async () => {
    const core = fakeCore((request: CoreRequest) => {
      if (request.pathWithQuery === '/auth/me') return json({ ...ME_OK, identity_provider: undefined });
      return json({ allowed: true, recorded: true });
    });
    const metrics = createMetrics();
    const response = await app(core, metrics).inject({
      method: 'POST',
      url: '/auth/login',
      payload: { username: 'finance.lead', password: 'pw-test' },
    });

    expect(response.statusCode).toBe(200);
    expect(core.calls.map((call) => call.pathWithQuery)).not.toContain(SESSION_REFRESH_TOKEN_PATH);
    expect(await outcomes(metrics)).toEqual({});
  });
});

describe('RefreshTokenHandoff', () => {
  it('không bao giờ ném và không log giá trị token', async () => {
    const warn = vi.fn();
    const log = { warn } as unknown as FastifyBaseLogger;
    const core = fakeCore(() => {
      throw new CoreUnreachableError(new Error('down'));
    });
    const handoff = new RefreshTokenHandoff(core, testConfig(), createMetrics());

    await expect(handoff.send({ accessToken: 'AT_X_SECRET', refreshToken: 'RT_X_SECRET' }, log))
      .resolves.toBe('core_unreachable');
    expect(warn).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(warn.mock.calls)).not.toMatch(/AT_X_SECRET|RT_X_SECRET/);
  });
});

describe('cổng trao token không đi qua /api/* proxy', () => {
  it('nằm trong DENIED_CORE_PATHS và một phiên web gọi ⇒ 404 core_path_not_proxied', async () => {
    expect(DENIED_CORE_PATHS.has(SESSION_REFRESH_TOKEN_PATH)).toBe(true);
    expect(DENIED_CORE_PATHS.has('/auth/company-sign-in')).toBe(true); // #3310
    const core = recordingCore();
    const server = app(core, createMetrics());
    const cookies = cookieValues((await ssoLogin(server)).headers['set-cookie']);
    const csrf = Object.entries(cookies).find(([name]) => name.includes('csrf'))?.[1] ?? '';
    const before = core.calls.length;

    const proxied = await server.inject({
      method: 'POST',
      url: `/api${SESSION_REFRESH_TOKEN_PATH}`,
      headers: { cookie: cookieHeader(cookies), [CSRF_HEADER]: csrf, 'content-type': 'application/json' },
      payload: { access_token: 'x', refresh_token: 'y' },
    });

    expect(proxied.statusCode).toBe(404);
    expect(proxied.json()).toMatchObject({ reason: 'core_path_not_proxied' });
    expect(core.calls.length).toBe(before);
  });
});
