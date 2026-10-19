/**
 * Test làm mới access token của phiên web (O-6 · TD-0436 / TD-0502).
 *
 * Bất biến được chốt ở đây — gỡ bản sửa thì những test này đỏ:
 *
 *   1. **Hai bề mặt không bao giờ bất đồng.** `GET /auth/session` và
 *      `GET /api/*` luôn nói cùng một điều về "còn phiên". Chính cái bất đồng
 *      đó (200 `{authenticated:true}` cạnh 401 `Signature has expired`) là
 *      TD-0436.
 *   2. **Một lượt refresh cho mỗi phiên tại một thời điểm**, kể cả khi một
 *      trang bắn 10 request song song.
 *   3. **Hết đường thì 401 phân biệt được** (`session_refresh_failed`) và
 *      phiên bị xoá; **lỗi của ta** thì 503 và phiên còn nguyên.
 *   4. **Refresh token không bao giờ xuất hiện** trong response hay log.
 *
 * Core là tiến trình khác nên được thay bằng `fakeCore` (giao kèo
 * `test/helpers.ts`); toàn bộ phần còn lại — Fastify, cookie đã ký, store,
 * `resolveAuth`, `refresh.ts` — là code thật.
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it } from 'vitest';

import type { BffConfig } from '../src/config.js';
import type { CoreRequest } from '../src/coreClient.js';
import { accessTokenExpired, accessTokenStale, inflightCount } from '../src/refresh.js';
import { createServer } from '../src/server.js';
import { createSessionStore, type BffSession, type SessionStore } from '../src/session.js';
import { cookieHeader, cookieValues, fakeCore, logCollector, testConfig, type FakeCore } from './helpers.js';

const ORIGIN = 'http://localhost';

/** Token của core — không giá trị nào trong nhóm này được phép ra trình duyệt. */
const ACCESS_1 = 'CORE_ACCESS_1_SHOULD_NEVER_REACH_BROWSER';
const ACCESS_2 = 'CORE_ACCESS_2_AFTER_REFRESH';
const REFRESH_1 = 'CORE_REFRESH_1_SHOULD_NEVER_REACH_BROWSER';
const REFRESH_2 = 'CORE_REFRESH_2_ROTATED';

const USER = {
  username: 'finance.lead',
  email: 'finance.lead@local',
  name: 'Finance Lead',
  roles: ['finance.operator'],
  groups: [],
} as const;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface CoreScript {
  /** Phản hồi `/auth/refresh`; mặc định 200 + token mới đã luân chuyển. */
  readonly refresh?: (call: number) => Response | Promise<Response>;
  /** `expires_in` của lượt đăng nhập. 5 giây ⇒ nằm trong skew ⇒ cần làm mới. */
  readonly loginExpiresIn?: number | undefined;
  /** Bỏ `refresh_token` khỏi phản hồi đăng nhập (mô phỏng core bản cũ). */
  readonly loginWithoutRefresh?: boolean;
  /**
   * Phản hồi cho mọi path khác. Mặc định vọng lại header `authorization` để
   * test chốt "token NÀO được gắn" — nên test quét rò token phải tắt nó đi
   * (một core vọng token không phải là BFF rò token).
   */
  readonly data?: () => Response;
  /**
   * Core chỉ nhận access token mới nhất (Keycloak thật trả 401
   * `Signature has expired`). Dùng để tái hiện đúng hình dạng TD-0436.
   */
  readonly rejectStaleBearer?: boolean;
}

interface Harness {
  readonly app: FastifyInstance;
  readonly store: SessionStore;
  readonly core: FakeCore;
  readonly config: BffConfig;
  readonly logLines: string[];
  refreshCalls(): number;
}

let active: FastifyInstance | undefined;
afterEach(async () => {
  await active?.close();
  active = undefined;
});

function build(script: CoreScript = {}, overrides: Partial<BffConfig> = {}): Harness {
  let refreshCalls = 0;
  /** Token mà core giả còn chấp nhận — đổi mỗi lần refresh. */
  let liveAccess = ACCESS_1;
  const core = fakeCore((request: CoreRequest) => {
    if (request.pathWithQuery === '/auth/login') {
      return json({
        access_token: ACCESS_1,
        ...(script.loginWithoutRefresh === true ? {} : { refresh_token: REFRESH_1 }),
        ...(script.loginExpiresIn === undefined ? {} : { expires_in: script.loginExpiresIn }),
        user: USER,
      });
    }
    if (request.pathWithQuery === '/auth/refresh') {
      refreshCalls += 1;
      liveAccess = ACCESS_2;
      return (
        script.refresh?.(refreshCalls) ??
        json({ access_token: ACCESS_2, refresh_token: REFRESH_2, expires_in: 300, user: USER })
      );
    }
    if (script.rejectStaleBearer === true && request.headers.authorization !== `Bearer ${liveAccess}`) {
      return json({ detail: 'invalid token: Signature has expired' }, 401);
    }
    // Core thật từ chối token đã hết hạn; ở đây mọi path khác chỉ vọng lại
    // token nó nhận được để test chốt "token nào được gắn".
    return (
      script.data?.() ??
      json({ echo: request.pathWithQuery, bearer: request.headers.authorization ?? null })
    );
  });

  const config = testConfig({ ...overrides });
  const store = createSessionStore(config);
  const { lines, stream } = logCollector();
  const app = createServer(config, { sessionStore: store, coreClient: core, logStream: stream });
  active = app;
  return { app, store, core, config, logLines: lines, refreshCalls: () => refreshCalls };
}

/** Đăng nhập thật (route thật) → cookie jar + sid đã giải ký. */
async function login(harness: Harness): Promise<{ cookies: Record<string, string>; sid: string }> {
  const response = await harness.app.inject({
    method: 'POST',
    url: '/auth/login',
    headers: { origin: ORIGIN },
    payload: { username: 'finance.lead', password: 'demo' },
  });
  expect(response.statusCode).toBe(200);
  const cookies = cookieValues(response.headers['set-cookie']);
  const raw = cookies.agentos_session;
  expect(raw).toBeDefined();
  const unsigned = harness.app.unsignCookie(raw as string);
  expect(unsigned.valid).toBe(true);
  return { cookies, sid: unsigned.value as string };
}

async function stored(harness: Harness, sid: string): Promise<BffSession> {
  const session = await harness.store.get(sid);
  expect(session).not.toBeNull();
  return session as BffSession;
}

/** Ghi đè mốc hết hạn của access token (epoch giây) — không cần đợi thật. */
async function setExpiry(harness: Harness, sid: string, expiresAtSeconds: number | undefined): Promise<void> {
  const session = await stored(harness, sid);
  await harness.store.put({ ...session, accessTokenExpiresAt: expiresAtSeconds });
}

const nowSeconds = (): number => Math.floor(Date.now() / 1000);

describe('mốc cần làm mới', () => {
  const base = {
    sid: 's',
    loginMethod: 'password',
    accessToken: 'a',
    csrfToken: 'c',
    user: { username: 'u' },
    createdAt: 0,
    lastSeenAt: 0,
    absoluteExpiresAt: 0,
  } as const satisfies Omit<BffSession, 'accessTokenExpiresAt'>;

  it('không biết hạn (phiên cũ / core không trả expires_in) ⇒ KHÔNG coi là chết', () => {
    // Đoán "đã chết" khi không biết sẽ biến một bản deploy thành một lượt
    // đăng xuất toàn bộ — chính xác cái mà fail-loud KHÔNG được phép làm.
    const session: BffSession = { ...base, accessTokenExpiresAt: undefined };
    expect(accessTokenStale(session, Date.now())).toBe(false);
    expect(accessTokenExpired(session, Date.now())).toBe(false);
  });

  it('còn 30 giây ⇒ stale (trong skew) nhưng chưa expired', () => {
    const session: BffSession = { ...base, accessTokenExpiresAt: nowSeconds() + 30 };
    expect(accessTokenStale(session, Date.now())).toBe(true);
    expect(accessTokenExpired(session, Date.now())).toBe(false);
  });

  it('còn 10 phút ⇒ chưa cần làm gì', () => {
    const session: BffSession = { ...base, accessTokenExpiresAt: nowSeconds() + 600 };
    expect(accessTokenStale(session, Date.now())).toBe(false);
  });
});

describe('làm mới chủ động', () => {
  it('token sắp hết hạn ⇒ làm mới TRƯỚC khi core kịp trả 401, và gắn token mới', async () => {
    const harness = build({ loginExpiresIn: 5 });
    const { cookies } = await login(harness);

    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(200);
    expect(harness.refreshCalls()).toBe(1);
    // Request dữ liệu mang token MỚI — không phải token sắp chết.
    expect(response.json().bearer).toBe(`Bearer ${ACCESS_2}`);
  });

  it('token còn lâu ⇒ KHÔNG gọi /auth/refresh lần nào', async () => {
    const harness = build({ loginExpiresIn: 3600 });
    const { cookies } = await login(harness);

    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(200);
    expect(response.json().bearer).toBe(`Bearer ${ACCESS_1}`);
    expect(harness.refreshCalls()).toBe(0);
  });

  it('luân chuyển: refresh token mới được ghi lại, token cũ không dùng nữa', async () => {
    const harness = build({ loginExpiresIn: 5 });
    const { cookies, sid } = await login(harness);
    expect((await stored(harness, sid)).refreshToken).toBe(REFRESH_1);

    await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    const session = await stored(harness, sid);
    expect(session.refreshToken).toBe(REFRESH_2);
    expect(session.accessToken).toBe(ACCESS_2);
    expect(session.accessTokenExpiresAt).toBeGreaterThan(nowSeconds() + 200);
  });

  it('AS không trả refresh token mới ⇒ giữ token cũ (Keycloak không bật luân chuyển)', async () => {
    const harness = build({
      loginExpiresIn: 5,
      refresh: () => json({ access_token: ACCESS_2, expires_in: 300, user: USER }),
    });
    const { cookies, sid } = await login(harness);

    await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    const session = await stored(harness, sid);
    expect(session.accessToken).toBe(ACCESS_2);
    expect(session.refreshToken).toBe(REFRESH_1);
  });
});

describe('một lượt một lần (single-flight theo sid)', () => {
  it('10 request song song ⇒ đúng 1 lượt refresh, cả 10 đều dùng token mới', async () => {
    // Cổng: giữ lượt refresh đầu tiên lại cho tới khi cả 10 request đã đi qua
    // chỗ kiểm single-flight. Không có cổng này thì lượt đầu có thể xong trước
    // khi request thứ hai tới, và test sẽ xanh cả khi single-flight bị gỡ.
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const harness = build({
      loginExpiresIn: 5,
      refresh: async () => {
        await gate;
        return json({ access_token: ACCESS_2, refresh_token: REFRESH_2, expires_in: 300, user: USER });
      },
    });
    const { cookies } = await login(harness);

    const pending = Array.from({ length: 10 }, () =>
      harness.app.inject({
        method: 'GET',
        url: '/api/auth/me',
        headers: { cookie: cookieHeader(cookies) },
      }),
    );
    // Cho 10 request chạy tới cổng refresh (mỗi request có vài await: parse
    // cookie, đọc store...). Lượt refresh đang bị giữ, nên nếu single-flight
    // hỏng thì các lượt kia cũng gọi core và `refreshCalls` sẽ > 1.
    for (let tick = 0; tick < 20; tick += 1) await new Promise((r) => setImmediate(r));
    expect(inflightCount()).toBe(1);
    release();

    const responses = await Promise.all(pending);
    expect(harness.refreshCalls()).toBe(1);
    expect(inflightCount()).toBe(0);
    for (const response of responses) {
      expect(response.statusCode).toBe(200);
      expect(response.json().bearer).toBe(`Bearer ${ACCESS_2}`);
    }
  });
});

describe('hai bề mặt không bao giờ bất đồng (TD-0436)', () => {
  it('core từ chối token đã hết hạn (như Keycloak thật) ⇒ vẫn không bề mặt nào nói lệch', async () => {
    // Đây là hình dạng NGUYÊN BẢN của TD-0436: core chỉ nhận token còn hiệu
    // lực, nên trước bản sửa `/auth/session` trả 200 {authenticated:true} còn
    // `/api/*` trả 401 "Signature has expired" — và FE đẩy người dùng ra
    // `/login` mỗi ~5 phút. Core giả ở đây hành xử đúng như vậy.
    const harness = build({
      loginExpiresIn: 5,
      data: () => json({ ok: true }),
      rejectStaleBearer: true,
    });
    const { cookies } = await login(harness);
    const headers = { cookie: cookieHeader(cookies) };

    const session = await harness.app.inject({ method: 'GET', url: '/auth/session', headers });
    const data = await harness.app.inject({ method: 'GET', url: '/api/auth/me', headers });

    expect(session.json().authenticated).toBe(true);
    // Không có làm mới, lời gọi này là 401 trong khi bề mặt trên nói "còn".
    expect(data.statusCode).toBe(200);
    expect(harness.refreshCalls()).toBe(1);
  });

  it('phiên làm mới được: /auth/session nói "còn" VÀ /api/* trả 200', async () => {
    const harness = build({ loginExpiresIn: 5 });
    const { cookies } = await login(harness);
    const headers = { cookie: cookieHeader(cookies) };

    const session = await harness.app.inject({ method: 'GET', url: '/auth/session', headers });
    const data = await harness.app.inject({ method: 'GET', url: '/api/auth/me', headers });

    expect(session.statusCode).toBe(200);
    expect(session.json().authenticated).toBe(true);
    expect(data.statusCode).toBe(200);
  });

  it('refresh hết hạn: /auth/session nói "hết" VÀ /api/* trả 401 — không cái nào nói "còn"', async () => {
    // Đây là hình dạng chính xác của TD-0436, đảo chiều: trước bản sửa,
    // /auth/session trả 200 {authenticated:true} trong khi /api/* trả 401.
    const harness = build({
      loginExpiresIn: 5,
      refresh: () => json({ detail: 'invalid refresh token' }, 401),
    });
    const { cookies, sid } = await login(harness);
    const headers = { cookie: cookieHeader(cookies) };

    const session = await harness.app.inject({ method: 'GET', url: '/auth/session', headers });
    expect(session.statusCode).toBe(200);
    expect(session.json().authenticated).toBe(false);
    // Phiên đã bị xoá ở lượt trên ⇒ lượt dữ liệu thấy phiên không còn.
    expect(await harness.store.get(sid)).toBeNull();

    const data = await harness.app.inject({ method: 'GET', url: '/api/auth/me', headers });
    expect(data.statusCode).toBe(401);
  });

  it('core không gọi được: CẢ HAI bề mặt trả 503, phiên GIỮ nguyên (không đăng xuất oan)', async () => {
    const harness = build({
      loginExpiresIn: 5,
      refresh: () => {
        throw new Error('core down');
      },
    });
    const { cookies, sid } = await login(harness);
    // Token đã chết hẳn: không còn đường nào đi tiếp bằng token cũ.
    await setExpiry(harness, sid, nowSeconds() - 1);
    const headers = { cookie: cookieHeader(cookies) };

    const session = await harness.app.inject({ method: 'GET', url: '/auth/session', headers });
    const data = await harness.app.inject({ method: 'GET', url: '/api/auth/me', headers });

    expect(session.statusCode).toBe(503);
    expect(session.json().error).toBe('session_refresh_unavailable');
    expect(data.statusCode).toBe(503);
    expect(data.json().error).toBe('session_refresh_unavailable');
    // Quan trọng: phiên vẫn còn — một nhịp lỗi hạ tầng không bắt đăng nhập lại.
    expect(await harness.store.get(sid)).not.toBeNull();
  });
});

describe('hết đường thì nói thẳng', () => {
  it('refresh bị từ chối ⇒ 401 session_refresh_failed + phiên bị huỷ', async () => {
    const harness = build({
      loginExpiresIn: 5,
      refresh: () => json({ detail: 'invalid refresh token' }, 401),
    });
    const { cookies, sid } = await login(harness);

    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(401);
    expect(response.json().error).toBe('session_refresh_failed');
    expect(await harness.store.get(sid)).toBeNull();
    // Phân biệt được với "chưa đăng nhập": không cookie ⇒ `unauthorized`.
    const anonymous = await harness.app.inject({ method: 'GET', url: '/api/auth/me' });
    expect(anonymous.statusCode).toBe(401);
    expect(anonymous.json().error).toBe('unauthorized');
  });

  it('phiên không có refresh token + token đã chết ⇒ 401, không gọi core', async () => {
    const harness = build({ loginWithoutRefresh: true, loginExpiresIn: 300 });
    const { cookies, sid } = await login(harness);
    expect((await stored(harness, sid)).refreshToken).toBeUndefined();
    await setExpiry(harness, sid, nowSeconds() - 1);

    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(401);
    expect(response.json().error).toBe('session_refresh_failed');
    expect(harness.refreshCalls()).toBe(0);
    expect(await harness.store.get(sid)).toBeNull();
  });

  it('phiên không có refresh token nhưng token CÒN sống ⇒ đi tiếp bình thường', async () => {
    const harness = build({ loginWithoutRefresh: true, loginExpiresIn: 30 });
    const { cookies } = await login(harness);

    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(200);
    expect(response.json().bearer).toBe(`Bearer ${ACCESS_1}`);
    expect(harness.refreshCalls()).toBe(0);
  });

  it('core trả 404 (chưa deploy route refresh) ⇒ giữ phiên, không đăng xuất', async () => {
    const harness = build({
      loginExpiresIn: 5,
      refresh: () => json({ detail: 'Not Found' }, 404),
    });
    const { cookies, sid } = await login(harness);

    // Token vẫn còn 5 giây ⇒ request này đi tiếp bằng token hiện có.
    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    expect(response.statusCode).toBe(200);
    expect(await harness.store.get(sid)).not.toBeNull();
  });

  it('một replica khác vừa luân chuyển token ⇒ dùng phiên mới, KHÔNG xoá phiên', async () => {
    // Đua giữa hai pod BFF (single-flight chỉ trong MỘT tiến trình): pod kia
    // làm mới xong trong lúc lượt này còn đang bay, nên refresh token ta vừa
    // gửi bị từ chối — đúng, nhưng phiên thì vẫn sống. Không có bước đọc lại
    // store trước khi kết luận "hết đường", một cuộc đua = một lượt đăng xuất.
    const OTHER_ACCESS = 'CORE_ACCESS_FROM_OTHER_REPLICA';
    let sid = '';
    const harness: Harness = build({
      loginExpiresIn: 5,
      refresh: async () => {
        const current = await harness?.store.get(sid);
        if (current !== null && current !== undefined) {
          await harness?.store.put({
            ...current,
            accessToken: OTHER_ACCESS,
            refreshToken: REFRESH_2,
            accessTokenExpiresAt: nowSeconds() + 300,
          });
        }
        return json({ detail: 'invalid refresh token' }, 401);
      },
    });
    const jar = await login(harness);
    sid = jar.sid;

    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(jar.cookies) },
    });

    expect(response.statusCode).toBe(200);
    expect(response.json().bearer).toBe(`Bearer ${OTHER_ACCESS}`);
    expect(await harness.store.get(sid)).not.toBeNull();
  });
  it('làm mới KHÔNG đẩy được hạn tuyệt đối của phiên, và giữ nguyên sid + token CSRF', async () => {
    // Hai thứ phải bất biến qua một lượt làm mới:
    //   • `absoluteExpiresAt` — nếu refresh đẩy được mốc này thì một phiên
    //     sống mãi chỉ cần người dùng mở tab, và TTL tuyệt đối thành vô nghĩa;
    //   • `sid` + `csrfToken` — cookie trong trình duyệt không được phát lại,
    //     nên đổi chúng ở server là làm chết CSRF double-submit của phiên đang
    //     chạy (mọi request ghi sau đó 403).
    const harness = build({ loginExpiresIn: 5 });
    const { cookies, sid } = await login(harness);
    // Phiên đã dùng gần hết hạn tuyệt đối (còn 1 phút) nhưng access token thì
    // sắp hết hạn ⇒ nếu bản sửa tính lại mốc tuyệt đối từ config (8 giờ), con
    // số dưới sẽ nhảy và test đỏ.
    const fresh = await stored(harness, sid);
    const cappedAt = Date.now() + 60_000;
    await harness.store.put({ ...fresh, absoluteExpiresAt: cappedAt });
    const before = await stored(harness, sid);
    expect(before.absoluteExpiresAt).toBe(cappedAt);

    const response = await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });
    expect(response.statusCode).toBe(200);

    const after = await stored(harness, sid);
    expect(after.absoluteExpiresAt).toBe(before.absoluteExpiresAt);
    expect(after.sid).toBe(before.sid);
    expect(after.csrfToken).toBe(before.csrfToken);

    // ... và vì thế một request GHI sau khi làm mới vẫn qua được cổng CSRF.
    const write = await harness.app.inject({
      method: 'POST',
      url: '/api/teach/anything',
      headers: {
        cookie: cookieHeader(cookies),
        origin: ORIGIN,
        'x-csrf-token': cookies.agentos_csrf as string,
      },
      payload: { ok: true },
    });
    expect(write.statusCode).toBe(200);
  });
});

describe('bất biến: refresh token không ra khỏi server', () => {
  it('không response nào (body hay header) chứa refresh/access token', async () => {
    // `data` trả JSON trung tính: core giả vọng Bearer lại là tiện cho test
    // khác, nhưng ở đây nó sẽ làm phép quét vô nghĩa.
    const harness = build({ loginExpiresIn: 5, data: () => json({ ok: true }) });
    const { cookies, sid } = await login(harness);
    const headers = { cookie: cookieHeader(cookies) };

    const responses = [
      await harness.app.inject({ method: 'POST', url: '/auth/login', headers: { origin: ORIGIN }, payload: { username: 'finance.lead', password: 'demo' } }),
      await harness.app.inject({ method: 'GET', url: '/auth/session', headers }),
      await harness.app.inject({ method: 'GET', url: '/api/auth/me', headers }),
      await harness.app.inject({ method: 'GET', url: '/metrics' }),
    ];

    for (const response of responses) {
      const haystack = `${response.body} ${JSON.stringify(response.headers)}`;
      for (const secret of [REFRESH_1, REFRESH_2, ACCESS_1, ACCESS_2]) {
        expect(haystack).not.toContain(secret);
      }
    }
    // ... và token vẫn thực sự nằm trong bản ghi phiên ở server (nếu không,
    // test trên xanh một cách vô nghĩa).
    const session = await harness.store.get(sid);
    expect(session?.refreshToken).toBe(REFRESH_2);
  });

  it('log không chứa refresh token, kể cả ở nhánh refresh thất bại', async () => {
    const harness = build(
      {
        loginExpiresIn: 5,
        data: () => json({ ok: true }),
        refresh: () => {
          throw new Error('core down');
        },
      },
      // `info` để nhánh warn/error thực sự có dòng log để soi.
      { logLevel: 'info' },
    );
    const { cookies } = await login(harness);
    await harness.app.inject({
      method: 'GET',
      url: '/api/auth/me',
      headers: { cookie: cookieHeader(cookies) },
    });

    const logs = harness.logLines.join('\n');
    expect(logs.length).toBeGreaterThan(0);
    for (const secret of [REFRESH_1, REFRESH_2, ACCESS_1, ACCESS_2]) {
      expect(logs).not.toContain(secret);
    }
  });

  it('trình duyệt không tự xin được token: /api/auth/refresh bị proxy từ chối', async () => {
    const harness = build({ loginExpiresIn: 3600 });
    const { cookies } = await login(harness);
    const csrf = cookies.agentos_csrf as string;

    const response = await harness.app.inject({
      method: 'POST',
      url: '/api/auth/refresh',
      headers: { cookie: cookieHeader(cookies), origin: ORIGIN, 'x-csrf-token': csrf },
      payload: { refresh_token: REFRESH_1 },
    });

    expect(response.statusCode).toBe(404);
    expect(response.json().reason).toBe('core_path_not_proxied');
    expect(harness.refreshCalls()).toBe(0);
  });
});

describe('đếm trên counter đã có', () => {
  it('sessionTotal{event="refreshed"} và {event="refresh_failed"} — không counter mới', async () => {
    const ok = build({ loginExpiresIn: 5 });
    const okJar = await login(ok);
    await ok.app.inject({ method: 'GET', url: '/api/auth/me', headers: { cookie: cookieHeader(okJar.cookies) } });
    const okMetrics = await ok.app.inject({ method: 'GET', url: '/metrics' });
    expect(okMetrics.body).toContain('agentos_bff_session_total{event="refreshed"} 1');
    await ok.app.close();

    const dead = build({
      loginExpiresIn: 5,
      refresh: () => json({ detail: 'invalid refresh token' }, 401),
    });
    const deadJar = await login(dead);
    await dead.app.inject({ method: 'GET', url: '/api/auth/me', headers: { cookie: cookieHeader(deadJar.cookies) } });
    const deadMetrics = await dead.app.inject({ method: 'GET', url: '/metrics' });
    expect(deadMetrics.body).toContain('agentos_bff_session_total{event="refresh_failed"} 1');
    // Lý do bị từ chối cũng vào series từ chối đã có của cổng auth.
    expect(deadMetrics.body).toContain('agentos_bff_auth_rejections_total{reason="session_refresh_failed"} 1');
  });
});
