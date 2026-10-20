/**
 * TD-0562 — biến thể sinh tự động cho denylist của proxy `/api/*`.
 *
 * Bảng cố định trong `proxy.test.ts` chỉ phủ vài cách viết. Ở đây ta SINH biến thể
 * (percent-encode từng ký tự / `/`, hoa-thường escape, mã hoá kép, hoa-thường path,
 * `//`, `/./`, `%2e`, `..`, `/` cuối, query) cho mọi path bị cấm và chốt MỘT bất
 * biến, đo trên chính đường ra thật:
 *
 *   Hoặc BFF không gọi core, hoặc path mà core sẽ nhận — URL `fetch` gửi đi (WHATWG
 *   giải `.`/`..`/`%2e`) rồi uvicorn giải mã một lần — KHÔNG phải path bị cấm.
 *
 * Kiểm cả hai phía của hợp đồng: phía BFF (`app.inject`) và phía dây (mô phỏng
 * `fetch` + `unquote`), không phải chỉ so chuỗi.
 */

import { request as httpRequest } from 'node:http';
import type { AddressInfo } from 'node:net';

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it } from 'vitest';

import { coreUrl } from '../src/coreClient.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { DENIED_CORE_PATHS, coreTargetPath, normalizedCorePath } from '../src/proxy.js';
import { createServer } from '../src/server.js';
import { createSessionStore } from '../src/session.js';
import { CORE_LOGIN_OK, cookieHeader, cookieValues, fakeCore, testConfig, type FakeCore } from './helpers.js';

const ORIGIN = 'http://localhost';

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
});

function echoCore(): FakeCore {
  return fakeCore((request) =>
    new Response(
      JSON.stringify(request.pathWithQuery === '/auth/login' ? CORE_LOGIN_OK : { ok: true }),
      { status: 200, headers: { 'content-type': 'application/json' } },
    ),
  );
}

const hex = (ch: string, lower: boolean): string => {
  const h = ch.charCodeAt(0).toString(16).padStart(2, '0');
  return `%${lower ? h : h.toUpperCase()}`;
};

/** Mọi cách viết một path bị cấm mà một client tự chế (curl --path-as-is) gửi được. */
export function denylistVariants(path: string): string[] {
  const segs = path.split('/').filter(Boolean);
  const bodies = new Set<string>();
  const enc = (fn: (ch: string, i: number) => string) => [...path].map(fn).join('');
  for (const lower of [false, true]) {
    bodies.add(enc((c) => (c === '/' ? hex(c, lower) : c)));
    bodies.add(enc((c) => hex(c, lower)));
    bodies.add(enc((c, i) => (i === 1 ? hex(c, lower) : c)));
    bodies.add(enc((c, i) => (i === path.length - 1 ? hex(c, lower) : c)));
    bodies.add(`/${segs.map((s) => [...s].map((c) => hex(c, lower)).join('')).join('/')}`);
    bodies.add(enc((c) => (c === '/' ? `%25${hex(c, lower).slice(1)}` : c))); // mã hoá kép
  }
  bodies.add(path);
  bodies.add(path.toUpperCase());
  bodies.add(`/${segs.map((s) => s[0]!.toUpperCase() + s.slice(1)).join('/')}`);

  const shapes: ((body: string) => string)[] = [
    (b) => b,
    (b) => `/${b}`,
    (b) => b.replace(/\//g, '//'),
    (b) => `/.${b}`,
    (b) => `/%2e${b}`,
    (b) => `/%2E${b}`,
    (b) => `/x/..${b}`,
    (b) => `/x/%2e%2e${b}`,
    (b) => `/x/%2E%2e${b}`,
    (b) => `/x/.%2e${b}`,
    (b) => b.replace(/\/([^/]*)$/, '/./$1'),
    (b) => b.replace(/\/([^/]*)$/, '/%2e/$1'),
    (b) => b.replace(/\/([^/]*)$/, '/zz/../$1'),
    (b) => b.replace(/\/([^/]*)$/, '/zz/%2e%2e/$1'),
    (b) => b.replace(/\/([^/]*)$/, '\\$1'), // WHATWG đọc `\` thành `/` (scheme http)
    (b) => b.replace(/\/([^/]*)$/, '/zz\\..\\$1'),
  ];
  const tails = ['', '/', '//', '/.', '/%2e', '?x=1', '/?x=1'];
  const out = new Set<string>();
  for (const body of bodies) for (const shape of shapes) for (const tail of tails) {
    out.add(`${shape(body)}${tail}`);
  }
  return [...out];
}

/**
 * Oracle ĐỘC LẬP với code đang kiểm: path core thật sự khớp route — URL mà `fetch`
 * gửi (WHATWG giải `.`/`..`/`%2e`, `\`→`/`), uvicorn `unquote` một lần; so rộng tay
 * (gộp `//`, bỏ `/` cuối, hạ chữ) để nghiêng về phía báo động.
 */
function wirePath(pathWithQuery: string): string | null {
  const sent = new URL(coreUrl(testConfig(), pathWithQuery)).pathname;
  const base = new URL(testConfig().coreBaseUrl).pathname.replace(/\/$/, '');
  let decoded: string;
  try {
    decoded = decodeURIComponent(sent.slice(base.length) || '/');
  } catch {
    return null;
  }
  const collapsed = decoded.replace(/\/{2,}/g, '/').replace(/\/+$/, '');
  return (collapsed === '' ? '/' : collapsed).toLowerCase();
}

/** Biến thể mà cổng CHO QUA nhưng core lại nhận thành path bị cấm (hợp đồng thuần). */
function contractLeaks(): string[] {
  const leaks: string[] = [];
  for (const denied of DENIED_CORE_PATHS) {
    for (const variant of denylistVariants(denied)) {
      const forwarded = coreTargetPath(`/api${variant}`);
      const gate = normalizedCorePath(forwarded);
      if (gate === null || DENIED_CORE_PATHS.has(gate)) continue; // BFF chặn
      const wire = wirePath(forwarded);
      if (wire === null || DENIED_CORE_PATHS.has(wire)) leaks.push(`${variant} → ${wire}`);
    }
  }
  return leaks;
}

describe('TD-0562 — denylist không lách được bằng biến thể sinh tự động', () => {
  it('bộ sinh phủ đủ các lớp: %2F, %2f, mã hoá kép, //, /./, %2e, .., / cuối', () => {
    const all = denylistVariants('/auth/login').join(' ');
    for (const needle of ['%2F', '%2f', '%252F', '%252f', '//', '/./', '%2e', '%2E', '/..', '?x=1']) {
      expect(all, needle).toContain(needle);
    }
  });

  /**
   * Hợp đồng thuần, không qua `app.inject` (light-my-request tự giải dot-segment nên
   * che mất lỗ hổng): cổng đọc path bằng ĐÚNG cách `fetch` + uvicorn sẽ đọc nó.
   * ĐỎ khi gỡ bước giải dot-segment / `\` trong `normalizedCorePath`.
   */
  it('cổng và đường ra đọc path giống nhau cho MỌI biến thể (kể cả `..`, `%2e`, `\\`)', () => {
    expect(contractLeaks()).toEqual([]);
  });

  /** Socket thật (path gửi nguyên văn như `curl --path-as-is`), không qua inject. */
  it('socket thật: path chứa dot-segment / `\\` không đưa được tới path bị cấm của core', async () => {
    const core = echoCore();
    const config = testConfig();
    const app = createServer(config, { sessionStore: createSessionStore(config), coreClient: core });
    active = app;
    await app.listen({ port: 0, host: '127.0.0.1' });
    const { port } = app.server.address() as AddressInfo;
    const raw = (path: string) =>
      new Promise<number>((resolve, reject) => {
        const req = httpRequest({ host: '127.0.0.1', port, path, method: 'POST',
          headers: { origin: ORIGIN, 'content-type': 'application/json' } }, (res) => {
          res.resume();
          resolve(res.statusCode ?? 0);
        });
        req.on('error', reject);
        req.end('{}');
      });
    for (const path of ['/api/x/../auth/login', '/api/x/%2e%2e/auth/login', '/api/%2e/metrics',
      '/api/auth/./refresh', '/api/zz\\..\\metrics', '/api/x/%2E%2E/auth/refresh/']) {
      expect([400, 404], path).toContain(await raw(path));
    }
    expect(core.calls).toHaveLength(0);
  });

  it('mọi biến thể của mọi path bị cấm: BFF chặn, hoặc core không nhận path bị cấm', async () => {
    const core = echoCore();
    const config = testConfig();
    const app = createServer(config, { sessionStore: createSessionStore(config), coreClient: core });
    active = app;
    const login = await app.inject({
      method: 'POST',
      url: '/auth/login',
      headers: { origin: ORIGIN },
      payload: { username: 'finance.lead', password: 'demo' },
    });
    expect(login.statusCode).toBe(200);
    const cookies = cookieValues(login.headers['set-cookie']);
    const leaks: string[] = [];
    let tried = 0;
    let forwarded = 0;

    for (const denied of DENIED_CORE_PATHS) {
      for (const variant of denylistVariants(denied)) {
        tried += 1;
        const before = core.calls.length;
        const response = await app.inject({
          method: 'POST',
          url: `/api${variant}`,
          headers: {
            cookie: cookieHeader(cookies),
            origin: ORIGIN,
            [CSRF_HEADER]: cookies.agentos_csrf ?? '',
            'content-type': 'application/json',
          },
          payload: {},
        });
        const reached = core.calls.slice(before);
        forwarded += reached.length;
        for (const call of reached) {
          const wire = wirePath(call.pathWithQuery);
          if (wire === null || DENIED_CORE_PATHS.has(wire)) {
            leaks.push(`${variant} → core ${call.pathWithQuery} (HTTP ${response.statusCode})`);
          }
        }
      }
    }
    expect(tried).toBeGreaterThan(500);
    // Không rỗng nghĩa: phiên hợp lệ, nên các biến thể KHÔNG trỏ về path cấm (mã hoá
    // kép, hoa-thường) thật sự tới được core — bất biến được đo trên đường ra thật.
    expect(forwarded).toBeGreaterThan(0);
    expect(leaks).toEqual([]);
  });
});
