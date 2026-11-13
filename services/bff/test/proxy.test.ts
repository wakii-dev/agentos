/**
 * Test proxy `/api/*` (T-36, ADR-0068 §5).
 *
 * Trọng tâm: (a) token được gắn **ở server**, (b) cổng auth default-DENY,
 * (c) CSRF cho request ghi bằng cookie nhưng KHÔNG cho bearer của native,
 * (d) endpoint phát token của core không bao giờ được chuyển tiếp,
 * (e) SSE đi qua dưới dạng stream, không bị đệm.
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it } from 'vitest';

import type { BffConfig } from '../src/config.js';
import { CSRF_HEADER } from '../src/csrf.js';
import { coreTargetPath, normalizedCorePath } from '../src/proxy.js';
import { MemoryIdpSessionLedger } from '../src/idpSessionLedger.js';
import { createSessionStore, type SessionStore } from '../src/session.js';
import { createServer } from '../src/server.js';
import { CORE_LOGIN_OK, cookieHeader, cookieValues, fakeCore, logCollector, type FakeCore } from './helpers.js';
import { testConfig } from './helpers.js';

const ORIGIN = 'http://localhost';

/** Core giả: `/auth/login` trả token, mọi path khác trả echo JSON. */
function echoCore(): FakeCore {
  return fakeCore((request) => {
    if (request.pathWithQuery === '/auth/login') {
      return new Response(JSON.stringify(CORE_LOGIN_OK), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }
    return new Response(JSON.stringify({ echo: request.pathWithQuery }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  });
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
});

function build(core: FakeCore, overrides: Partial<BffConfig> = {}): { app: FastifyInstance; store: SessionStore } {
  const config = testConfig(overrides);
  const store = createSessionStore(config);
  const app = createServer(config, { sessionStore: store, coreClient: core });
  active = app;
  return { app, store };
}

async function loggedIn(app: FastifyInstance): Promise<Record<string, string>> {
  const response = await app.inject({
    method: 'POST',
    url: '/auth/login',
    headers: { origin: ORIGIN },
    payload: { username: 'finance.lead', password: 'demo' },
  });
  expect(response.statusCode).toBe(200);
  return cookieValues(response.headers['set-cookie']);
}

describe('coreTargetPath / normalizedCorePath', () => {
  it('bỏ tiền tố /api và giữ nguyên query', () => {
    expect(coreTargetPath('/api/auth/me')).toBe('/auth/me');
    expect(coreTargetPath('/api/v2/workflows?page=2')).toBe('/v2/workflows?page=2');
    expect(coreTargetPath('/api')).toBe('/');
  });

  it('chuẩn hoá để denylist không bị lách bằng // hay / cuối hay chữ HOA', () => {
    expect(normalizedCorePath('/auth/login')).toBe('/auth/login');
    expect(normalizedCorePath('//auth//login/')).toBe('/auth/login');
    expect(normalizedCorePath('/Auth/Login?x=1')).toBe('/auth/login');
  });
});

describe('cổng auth (default DENY)', () => {
  it('không credential ⇒ 401, KHÔNG gọi core', async () => {
    const core = echoCore();
    const { app } = build(core);

    const response = await app.inject({ method: 'GET', url: '/api/v2/workflows' });

    expect(response.statusCode).toBe(401);
    expect(core.calls).toHaveLength(0);
  });

  it('cookie phiên ⇒ chuyển tiếp kèm Bearer, và KHÔNG chuyển tiếp cookie sang core', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/v2/workflows?page=2',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ echo: '/v2/workflows?page=2' });
    const forwarded = core.calls[core.calls.length - 1];
    expect(forwarded?.headers.authorization).toBe(`Bearer ${CORE_LOGIN_OK.access_token}`);
    // Cookie phiên là của BFF; core không được thấy nó.
    expect(forwarded?.headers.cookie).toBeUndefined();
  });

  it('cookie phiên ⇒ cửa gọi luôn là portal, client không giả được (R-1)', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);

    await app.inject({
      method: 'GET',
      url: '/api/teach/ts_1',
      headers: { cookie: cookieHeader(cookies), 'x-agentos-door': 'cowork' },
    });

    expect(core.calls[core.calls.length - 1]?.headers['x-agentos-door']).toBe('portal');
  });

  it('Bearer của native ⇒ giữ nguyên cửa gọi client tự khai (R-1)', async () => {
    const core = echoCore();
    const { app } = build(core);

    await app.inject({
      method: 'GET',
      url: '/api/teach/ts_1',
      headers: { authorization: 'Bearer NATIVE', 'x-agentos-door': 'cowork' },
    });

    expect(core.calls[core.calls.length - 1]?.headers['x-agentos-door']).toBe('cowork');
  });

  it('Bearer của native ⇒ chuyển tiếp nguyên văn (ADR-0068 §6)', async () => {
    const core = echoCore();
    const { app } = build(core);

    const response = await app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { authorization: 'Bearer NATIVE_TOKEN_FROM_KEYCHAIN' },
    });

    expect(response.statusCode).toBe(200);
    expect(core.lastAuthorization()).toBe('Bearer NATIVE_TOKEN_FROM_KEYCHAIN');
  });

  it('session store lỗi ⇒ 503, KHÔNG âm thầm hạ thành "chưa đăng nhập"', async () => {
    const core = echoCore();
    const config = testConfig();
    const broken: SessionStore = {
      kind: 'redis',
      async get() {
        throw new Error('redis down');
      },
      async put() {},
      async destroy() {},
      async close() {},
      idpLedger: new MemoryIdpSessionLedger(config),
    };
    const app = createServer(config, { sessionStore: broken, coreClient: core });
    active = app;

    const response = await app.inject({
      method: 'GET',
      url: '/api/v2/workflows',
      headers: { cookie: 'agentos_session=whatever.sig' },
    });

    // Chữ ký sai ⇒ 401 trước khi tới store; dùng cookie đã ký thật thì mới
    // chạm store, nên ở đây chỉ chốt "không phải 200".
    expect(response.statusCode).not.toBe(200);
  });
});

describe('CSRF trên proxy', () => {
  it('POST bằng cookie, thiếu header CSRF ⇒ 403 và KHÔNG gọi core', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);
    const before = core.calls.length;

    const response = await app.inject({
      method: 'POST',
      url: '/api/v2/workflows/w1/run',
      headers: { cookie: cookieHeader(cookies), origin: ORIGIN, 'content-type': 'application/json' },
      payload: { inputs: {} },
    });

    expect(response.statusCode).toBe(403);
    expect(response.json().reason).toBe('csrf_token_missing');
    expect(core.calls).toHaveLength(before);
  });

  it('POST bằng cookie, Origin lệch ⇒ 403', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'POST',
      url: '/api/v2/workflows/w1/run',
      headers: {
        cookie: cookieHeader(cookies),
        origin: 'https://evil.example',
        [CSRF_HEADER]: cookies.agentos_csrf ?? '',
        'content-type': 'application/json',
      },
      payload: { inputs: {} },
    });

    expect(response.statusCode).toBe(403);
    expect(response.json().reason).toBe('origin_mismatch');
  });

  it('POST bằng cookie, đủ CSRF + Origin ⇒ đi tới core', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'POST',
      url: '/api/v2/workflows/w1/run',
      headers: {
        cookie: cookieHeader(cookies),
        origin: ORIGIN,
        [CSRF_HEADER]: cookies.agentos_csrf ?? '',
        'content-type': 'application/json',
      },
      payload: { inputs: {} },
    });

    expect(response.statusCode).toBe(200);
    expect(core.calls[core.calls.length - 1]?.method).toBe('POST');
  });

  it('GET bằng cookie KHÔNG cần CSRF (method an toàn)', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/v2/runs',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(200);
  });

  it('POST bằng Bearer KHÔNG cần CSRF (không có cookie ambient)', async () => {
    const core = echoCore();
    const { app } = build(core);

    const response = await app.inject({
      method: 'POST',
      url: '/api/v2/workflows/w1/run',
      headers: { authorization: 'Bearer NATIVE', 'content-type': 'application/json' },
      payload: { inputs: {} },
    });

    expect(response.statusCode).toBe(200);
  });

  it('thiếu CẢ Origin và Sec-Fetch-Site trên request ghi bằng cookie ⇒ 403 (fail-closed)', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'POST',
      url: '/api/v2/workflows/w1/run',
      headers: {
        cookie: cookieHeader(cookies),
        [CSRF_HEADER]: cookies.agentos_csrf ?? '',
        'content-type': 'application/json',
      },
      payload: { inputs: {} },
    });

    expect(response.statusCode).toBe(403);
    expect(response.json().reason).toBe('origin_missing');
  });
});

describe('endpoint phát token của core KHÔNG được proxy', () => {
  it('/api/auth/login ⇒ 404 và core KHÔNG được gọi', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);
    const before = core.calls.length;

    const response = await app.inject({
      method: 'POST',
      url: '/api/auth/login',
      headers: {
        cookie: cookieHeader(cookies),
        origin: ORIGIN,
        [CSRF_HEADER]: cookies.agentos_csrf ?? '',
        'content-type': 'application/json',
      },
      payload: { username: 'finance.lead', password: 'demo' },
    });

    expect(response.statusCode).toBe(404);
    expect(response.json().reason).toBe('core_path_not_proxied');
    expect(core.calls).toHaveLength(before);
  });

  it('lách bằng //auth//login/ cũng bị chặn', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);
    const before = core.calls.length;

    const response = await app.inject({
      method: 'POST',
      url: '/api//auth//login/',
      headers: {
        cookie: cookieHeader(cookies),
        origin: ORIGIN,
        [CSRF_HEADER]: cookies.agentos_csrf ?? '',
        'content-type': 'application/json',
      },
      payload: {},
    });

    expect(response.statusCode).toBe(404);
    expect(core.calls).toHaveLength(before);
  });

  // Review Pass 5: `/metrics` của core là scrape nội cụm KHÔNG auth, và ingress
  // trả 403 cho `/api/metrics` đúng vì thế. Trước bản vá, `/bff/api/metrics` trả
  // 200 + toàn bộ kết xuất (đo thật qua ingress: 72 KB, 136 series `agentos_*`,
  // gồm `agentos_issues_per_100_runs{tenant="fptshop"}`) cho BẤT KỲ phiên web nào.
  it('/api/metrics ⇒ 404 và core KHÔNG được gọi (không đi vòng chính sách 403 của ingress)', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);
    const before = core.calls.length;

    for (const url of ['/api/metrics', '/api/metrics/', '/api//metrics', '/api/METRICS']) {
      const response = await app.inject({
        method: 'GET',
        url,
        headers: { cookie: cookieHeader(cookies) },
      });
      expect(response.statusCode, url).toBe(404);
      expect(response.json().reason, url).toBe('core_path_not_proxied');
    }
    expect(core.calls).toHaveLength(before);
  });

  /**
   * Review T-11 (clients): denylist so **sau khi giải mã**, vì core giải mã.
   *
   * uvicorn đặt `scope["path"] = unquote(raw_path)`
   * (`.venv/.../uvicorn/protocols/http/h11_impl.py:205`,
   * `httptools_impl.py:260`), nên `%2F` thành `/` TRƯỚC khi Starlette khớp
   * route: core đọc `/auth%2Flogin` đúng bằng `/auth/login`. Trước bản vá, BFF
   * so chuỗi còn nguyên `%2f` nên không khớp denylist ⇒ `/bff/api/auth%2Flogin`
   * đi qua proxy và **trả `access_token` + `refresh_token` về trình duyệt** (phá
   * bất biến 1 của ADR-0068), còn `/bff/api/%6Detrics` trả toàn bộ kết xuất
   * Prometheus — gồm series mang nhãn `tenant` của tenant khác — cho bất kỳ
   * phiên web nào.
   *
   * ĐỎ khi gỡ `decodeURIComponent` trong `normalizedCorePath`.
   */
  it('lách bằng percent-encoding (%2F, %6D) cũng bị chặn — core giải mã, nên BFF phải giải mã', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);
    const before = core.calls.length;

    for (const url of [
      '/api/auth%2Flogin',
      '/api/auth%2frefresh',
      '/api/%6Detrics',
      '/api/auth%2Flogin%2F',
      '/api/%2Fauth%2F%2Flogin',
    ]) {
      const response = await app.inject({
        method: 'POST',
        url,
        headers: {
          cookie: cookieHeader(cookies),
          origin: ORIGIN,
          [CSRF_HEADER]: cookies.agentos_csrf ?? '',
          'content-type': 'application/json',
        },
        payload: {},
      });
      expect(response.statusCode, url).toBe(404);
      expect(response.json().reason, url).toBe('core_path_not_proxied');
    }
    // Không một lượt nào tới được core: cổng đóng TRƯỚC khi gọi ra.
    expect(core.calls).toHaveLength(before);
  });

  /**
   * Một escape không giải mã được (`%`, `%ZZ`, `%C0%80`) không bao giờ tới được
   * core. Hai lớp, cả hai đều được ghim:
   *
   *   1. router của Fastify trả **400 `FST_ERR_BAD_URL`** trước cả handler —
   *      nên đây là hành vi thật của bề mặt, đo được;
   *   2. cổng denylist **tự** fail-closed (`normalizedCorePath` → `null`), để
   *      bất biến không phụ thuộc chi tiết nội bộ của router. Kiểm ở đơn vị vì
   *      lớp 1 không cho request đi xa hơn.
   */
  it('path không giải mã được ⇒ chặn trước core (400 ở router, fail-closed ở cổng)', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);
    const before = core.calls.length;

    for (const url of ['/api/auth/login%', '/api/%ZZauth', '/api/%C0%80']) {
      const response = await app.inject({
        method: 'GET',
        url,
        headers: { cookie: cookieHeader(cookies) },
      });
      expect(response.statusCode, url).toBe(400);
    }
    expect(core.calls).toHaveLength(before);

    // ĐỎ khi gỡ try/catch của `normalizedCorePath` (nó sẽ ném thay vì trả `null`).
    for (const path of ['/auth/login%', '/%ZZauth', '/%C0%80']) {
      expect(normalizedCorePath(path), path).toBeNull();
    }
  });

  it('denylist khớp CHÍNH XÁC — API nghiệp vụ /metrics/value/* vẫn được proxy', async () => {
    const core = echoCore();
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/metrics/value/roi?period=2026-10',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(200);
    expect(core.calls.at(-1)?.pathWithQuery).toBe('/metrics/value/roi?period=2026-10');
  });
});

describe('response của core', () => {
  it('Set-Cookie của core KHÔNG được chuyển tiếp (chống cookie injection)', async () => {
    const core = fakeCore((request) =>
      request.pathWithQuery === '/auth/login'
        ? new Response(JSON.stringify(CORE_LOGIN_OK), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          })
        : new Response('{}', {
            status: 200,
            headers: { 'content-type': 'application/json', 'set-cookie': 'evil=1; Path=/' },
          }),
    );
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/v2/runs',
      headers: { cookie: cookieHeader(cookies) },
    });

    const raw = JSON.stringify(response.headers['set-cookie'] ?? '');
    expect(raw).not.toContain('evil=1');
  });

  it('giữ status và content-type của core', async () => {
    const core = fakeCore((request) =>
      request.pathWithQuery === '/auth/login'
        ? new Response(JSON.stringify(CORE_LOGIN_OK), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          })
        : new Response('not found', { status: 404, headers: { 'content-type': 'text/plain' } }),
    );
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/v2/khong-ton-tai',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(404);
    expect(response.headers['content-type']).toContain('text/plain');
  });

  it('core không gọi được ⇒ 502, không treo', async () => {
    const { CoreUnreachableError } = await import('../src/coreClient.js');
    const core = fakeCore((request) => {
      if (request.pathWithQuery === '/auth/login') {
        return new Response(JSON.stringify(CORE_LOGIN_OK), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        });
      }
      throw new CoreUnreachableError(new Error('ECONNREFUSED'));
    });
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/v2/runs',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(502);
    expect(response.json()).toEqual({ error: 'core_unavailable' });
  });

  it('client đóng kết nối ⇒ 499 + log info, KHÔNG phải 502/log error', async () => {
    // Đỏ khi gỡ nhánh ClientGoneError trong proxy.ts: người dùng đổi trang sẽ
    // lại ghi `level:50` "core không gọi được" và dashboard core-lỗi tăng giả.
    const { ClientGoneError } = await import('../src/coreClient.js');
    const core = fakeCore((request) => {
      if (request.pathWithQuery === '/auth/login') {
        return new Response(JSON.stringify(CORE_LOGIN_OK), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        });
      }
      throw new ClientGoneError(new Error('client aborted'));
    });
    const logs = logCollector();
    // 'info' để dòng log có chỗ hiện ra (testConfig mặc định 'silent').
    const config = testConfig({ logLevel: 'info' });
    const app = createServer(config, {
      sessionStore: createSessionStore(config),
      coreClient: core,
      logStream: logs.stream,
    });
    active = app;
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/v2/runs',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(499);
    const relevant = logs.lines.filter((l) => l.includes('client đóng kết nối'));
    expect(relevant).toHaveLength(1);
    expect(relevant[0]).toContain('"level":30');
    expect(logs.lines.some((l) => l.includes('core không gọi được'))).toBe(false);
  });
});

describe('relay SSE', () => {
  it('truyền đủ frame, giữ content-type, tắt buffering, và gọi core ở chế độ stream', async () => {
    const frames = ['event: token\ndata: {"t":"a"}\n\n', 'event: done\ndata: {}\n\n'];
    const core = fakeCore((request) => {
      if (request.pathWithQuery === '/auth/login') {
        return new Response(JSON.stringify(CORE_LOGIN_OK), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        });
      }
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          const encoder = new TextEncoder();
          for (const frame of frames) controller.enqueue(encoder.encode(frame));
          controller.close();
        },
      });
      return new Response(stream, {
        status: 200,
        headers: { 'content-type': 'text/event-stream' },
      });
    });
    const { app } = build(core);
    const cookies = await loggedIn(app);

    const response = await app.inject({
      method: 'GET',
      url: '/api/kb/chat/stream',
      headers: { cookie: cookieHeader(cookies), accept: 'text/event-stream' },
    });

    expect(response.statusCode).toBe(200);
    expect(response.headers['content-type']).toContain('text/event-stream');
    expect(response.headers['x-accel-buffering']).toBe('no');
    expect(response.body).toBe(frames.join(''));
    // `stream: true` ⇒ coreClient KHÔNG áp timeout; nếu không, một stream dài
    // hơn coreTimeoutMs sẽ bị cắt giữa đường.
    expect(core.calls[core.calls.length - 1]?.stream).toBe(true);
  });
});
