/**
 * Route phiên của BFF — nơi cookie được phát và huỷ (ADR-0068 §2, §4, §7).
 *
 * Đường công khai (ingress strip `/bff`): `/bff/auth/*` → `/auth/*` ở pod.
 *
 *   POST /auth/login    mật khẩu → core ROPC → phiên server-side + cookie
 *   POST /auth/logout   huỷ phiên + xoá cookie (+ end-session Keycloak nếu OIDC)
 *   GET  /auth/session  FE hỏi "còn phiên không" — KHÔNG trả token
 *   GET  /auth/oidc/start | /auth/callback   Authorization Code + PKCE (config-gated)
 *
 * **Bất biến số 1:** không response nào ở file này chứa access/refresh/id
 * token. `test/authRoutes.test.ts` quét body + header của mọi response để
 * chốt điều đó (đỏ-khi-gỡ).
 *
 * Làm mới token **không** là một route ở đây: nó chạy bên trong `resolveAuth`
 * (`authenticate.ts` → `refresh.ts`, TD-0436) nên mọi bề mặt — kể cả
 * `/auth/session` — thấy cùng một sự thật về "còn phiên", và trình duyệt
 * không có nút nào để tự xin token mới.
 *
 * Vì sao `/auth/login` nhận mật khẩu thay vì chỉ có PKCE: xem Autonomous
 * Decision trong handoff `v3-chang1-w1-bff-auth-done.md` §0 — Keycloak của cụm
 * chỉ có issuer nội cụm, không có ingress, nên redirect trình duyệt tới
 * `authorization_endpoint` KHÔNG tới được. Core (`services/api/auth.py::login`)
 * đã làm ROPC tới Keycloak client `agentos-web` và trả token RS256; BFF giữ
 * token đó ở server, nên bất biến "token không vào trình duyệt" vẫn đúng.
 */

import type { FastifyInstance, FastifyReply, FastifyRequest } from 'fastify';

import {
  authFailureError,
  authFailureStatus,
  isAuthFailure,
  resolveAuth,
  type AuthDeps,
} from './authenticate.js';
import type { BffConfig } from './config.js';
import { clearSessionCookies, sessionCookieName, setSessionCookies } from './cookies.js';
import { verifyCsrf, verifyOriginIfPresent } from './csrf.js';
import { CoreUnreachableError, type CoreClient } from './coreClient.js';
import {
  OIDC_TX_TTL_SECONDS,
  OidcUnavailableError,
  safeNextPath,
  type OidcService,
  type OidcTransaction,
} from './oidc.js';
import { newSession, sessionUserFrom, type SessionUser } from './session.js';

/** Cookie giữ giao dịch OIDC giữa redirect đi và callback về (HttpOnly + signed). */
const OIDC_TX_COOKIE = '__Host-agentos_oidc_tx';
const OIDC_TX_COOKIE_PLAIN = 'agentos_oidc_tx';

export interface AuthRouteDeps extends AuthDeps {
  readonly core: CoreClient;
  readonly oidc: OidcService | undefined;
}

interface LoginBody {
  readonly username?: unknown;
  readonly password?: unknown;
}

/** Hồ sơ FE cần — mapper dùng chung ở `session.ts` (một chỗ lọc field). */

function oidcTxCookieName(config: BffConfig): string {
  return config.cookieHostPrefix ? OIDC_TX_COOKIE : OIDC_TX_COOKIE_PLAIN;
}

export function registerAuthRoutes(app: FastifyInstance, deps: AuthRouteDeps): void {
  const { config, store, metrics, core, oidc } = deps;

  /**
   * Huỷ phiên cũ trước khi phát phiên mới (chống session fixation).
   *
   * Cố ý KHÔNG đi qua `resolveAuth`: hàm đó làm mới access token khi nó sắp hết
   * hạn (TD-0436), tức là một lượt gọi Keycloak + một lần ghi store cho chính
   * phiên sắp bị huỷ — tốn vô ích, và nếu refresh lỗi thì phiên cũ còn bị
   * xoá/ghi theo một nhánh khác trước khi tới đây (TD-0566). Chỉ cần đọc `sid`
   * từ cookie đã ký rồi huỷ: chữ ký sai ⇒ không phải cookie của ta, bỏ qua;
   * `destroy` một `sid` không tồn tại là no-op.
   */
  async function dropExistingSession(request: FastifyRequest, reply: FastifyReply): Promise<void> {
    const raw = request.cookies[sessionCookieName(config)];
    if (raw === undefined || raw === '') return;
    const unsigned = reply.unsignCookie(raw);
    if (!unsigned.valid || unsigned.value === null) return;
    await store.destroy(unsigned.value);
  }

  app.post('/auth/login', async (request, reply) => {
    const origin = verifyOriginIfPresent(request, config);
    if (!origin.ok) {
      metrics.authRejectionsTotal.inc({ reason: origin.reason });
      return reply.code(403).send({ error: 'forbidden', reason: origin.reason });
    }

    const body = (request.body ?? {}) as LoginBody;
    const username = typeof body.username === 'string' ? body.username : '';
    const password = typeof body.password === 'string' ? body.password : '';
    if (username === '' || password === '') {
      return reply.code(400).send({ error: 'invalid_request', reason: 'username_password_required' });
    }

    let response: Response;
    try {
      response = await core.send({
        method: 'POST',
        pathWithQuery: '/auth/login',
        headers: { 'content-type': 'application/json', accept: 'application/json' },
        body: JSON.stringify({ username, password }),
      });
    } catch (error) {
      if (error instanceof CoreUnreachableError) {
        request.log.error({ err: error.cause }, 'core không gọi được khi đăng nhập');
        return reply.code(503).send({ error: 'core_unavailable' });
      }
      throw error;
    }

    if (!response.ok) {
      // Không chuyển tiếp body của core: thông điệp lỗi đăng nhập là chỗ dễ
      // rò thông tin (user có tồn tại hay không). Giữ 401 trơn.
      metrics.sessionTotal.inc({ event: 'invalid' });
      const status = response.status === 401 || response.status === 403 ? 401 : 502;
      return reply.code(status).send({ error: status === 401 ? 'invalid_credentials' : 'core_error' });
    }

    const payload = (await response.json().catch(() => null)) as Record<string, unknown> | null;
    const accessToken = typeof payload?.access_token === 'string' ? payload.access_token : '';
    const user = sessionUserFrom(payload?.user) ?? { username };
    if (accessToken === '') {
      request.log.error('core trả 200 nhưng thiếu access_token');
      return reply.code(502).send({ error: 'core_error', reason: 'missing_access_token' });
    }
    // Refresh token + mốc hết hạn của core: giữ **ở server** để làm mới chủ
    // động (TD-0436). Thiếu chúng thì phiên 8 giờ bọc một token 5 phút và mọi
    // request dữ liệu 401 trong khi `/auth/session` vẫn nói "còn phiên".
    // `undefined` khi core chưa trả (bản cũ) ⇒ hành vi như trước, không đoán.
    const refreshToken = typeof payload?.refresh_token === 'string' && payload.refresh_token !== ''
      ? payload.refresh_token
      : undefined;
    const expiresIn = typeof payload?.expires_in === 'number' && Number.isFinite(payload.expires_in)
      ? payload.expires_in
      : undefined;

    await dropExistingSession(request, reply);
    const now = Date.now();
    const session = newSession({
      loginMethod: 'password',
      accessToken,
      refreshToken,
      accessTokenExpiresAt: expiresIn === undefined ? undefined : Math.floor(now / 1000) + expiresIn,
      user,
      now,
      config,
    });
    await store.put(session);
    setSessionCookies(reply, config, session);
    metrics.sessionTotal.inc({ event: 'login' });

    // CHỈ hồ sơ. Không `access_token`, không `csrf_token` (FE đọc cookie CSRF).
    return reply.code(200).send({ user: session.user });
  });

  app.get('/auth/session', async (request, reply) => {
    const auth = await resolveAuth(request, reply, deps);
    if (isAuthFailure(auth)) {
      // Cùng series với cổng `/api/*` (`proxy.ts::authorizeProxy`) — trước TD-0566
      // bề mặt này từ chối mà không đếm, nên `session_refresh_failed`/`store_error`
      // ở đây không bao giờ lên dashboard cảnh báo.
      metrics.authRejectionsTotal.inc({ reason: auth.reason });
      // Lỗi của ta (store chết / không làm mới được token) phải là 5xx, không
      // phải "chưa đăng nhập" — nếu không FE sẽ đẩy người dùng ra `/login` vì
      // một sự cố hạ tầng. Cùng bảng tra với `/api/*` nên hai bề mặt không
      // bao giờ nói lệch nhau (TD-0436).
      const status = authFailureStatus(auth.reason);
      if (status !== 401) return reply.code(status).send({ error: authFailureError(auth.reason) });
      // Public có chủ đích: FE phải hỏi được "tôi còn phiên không" mà không
      // tạo ra một lần 401 ồn ào ở mỗi lần tải trang.
      return reply.code(200).send({ authenticated: false });
    }
    if (auth.kind === 'bearer') return reply.code(200).send({ authenticated: true, user: null });
    return reply.code(200).send({ authenticated: true, user: auth.session.user });
  });

  app.post('/auth/logout', async (request, reply) => {
    const auth = await resolveAuth(request, reply, deps);
    if (isAuthFailure(auth)) {
      // Logout là idempotent: không có phiên thì vẫn xoá cookie và trả 204.
      clearSessionCookies(reply, config);
      return reply.code(204).send();
    }
    if (auth.kind === 'bearer') {
      // Token của native nằm ở keychain OS (ADR-0059) — BFF không sở hữu nó.
      return reply.code(204).send();
    }

    const csrf = verifyCsrf(request, config, auth.session.csrfToken);
    if (!csrf.ok) {
      metrics.authRejectionsTotal.inc({ reason: csrf.reason });
      return reply.code(403).send({ error: 'forbidden', reason: csrf.reason });
    }

    await store.destroy(auth.session.sid);
    clearSessionCookies(reply, config);
    metrics.sessionTotal.inc({ event: 'logout' });

    if (oidc !== undefined && auth.session.loginMethod === 'oidc') {
      try {
        const endSession = await oidc.buildLogoutUrl(auth.session.idToken);
        if (endSession !== null) return reply.code(200).send({ end_session_url: endSession });
      } catch (error) {
        // Phiên local đã xoá — đó là phần quan trọng. Không hạ cấp logout
        // thành lỗi chỉ vì Keycloak không trả lời.
        request.log.warn({ err: error }, 'không dựng được end-session URL');
      }
    }
    return reply.code(204).send();
  });

  if (oidc === undefined) return;

  app.get('/auth/oidc/start', async (request, reply) => {
    const query = (request.query ?? {}) as { next?: unknown };
    const next = safeNextPath(typeof query.next === 'string' ? query.next : undefined);
    let started;
    try {
      started = await oidc.start(next);
    } catch (error) {
      if (error instanceof OidcUnavailableError) {
        request.log.error({ err: error.cause }, 'discovery OIDC lỗi');
        return reply.code(503).send({ error: 'oidc_unavailable' });
      }
      throw error;
    }

    reply.setCookie(oidcTxCookieName(config), JSON.stringify(started.transaction), {
      path: '/',
      httpOnly: true,
      secure: config.cookieSecure,
      sameSite: 'lax',
      signed: true,
      maxAge: OIDC_TX_TTL_SECONDS,
    });
    return reply.redirect(started.authorizationUrl, 302);
  });

  app.get('/auth/callback', async (request, reply) => {
    const rawTx = request.cookies[oidcTxCookieName(config)];
    const unsigned = rawTx === undefined ? null : reply.unsignCookie(rawTx);
    if (unsigned === null || !unsigned.valid || unsigned.value === null) {
      metrics.authRejectionsTotal.inc({ reason: 'oidc_tx_missing' });
      return reply.code(400).send({ error: 'invalid_request', reason: 'oidc_tx_missing' });
    }
    reply.clearCookie(oidcTxCookieName(config), { path: '/' });

    let transaction: OidcTransaction;
    try {
      transaction = JSON.parse(unsigned.value) as OidcTransaction;
    } catch {
      return reply.code(400).send({ error: 'invalid_request', reason: 'oidc_tx_corrupt' });
    }
    if (Date.now() - transaction.createdAt > OIDC_TX_TTL_SECONDS * 1000) {
      return reply.code(400).send({ error: 'invalid_request', reason: 'oidc_tx_expired' });
    }

    // `authorizationCodeGrant` cần URL đầy đủ của callback để đọc `code`/`state`.
    const currentUrl = new URL(
      `${config.publicBasePath}${request.url}`,
      `${request.protocol}://${request.host}`,
    );

    let tokens;
    try {
      tokens = await oidc.complete(currentUrl, transaction);
    } catch (error) {
      metrics.sessionTotal.inc({ event: 'invalid' });
      request.log.error({ err: error }, 'đổi authorization code thất bại');
      return reply.code(400).send({ error: 'oidc_exchange_failed' });
    }

    // Hồ sơ lấy từ core (`/auth/me`) — một nguồn sự thật cho user/roles ở cả
    // hai đường đăng nhập, thay vì đọc claim của id_token ở BFF.
    let user: SessionUser = { username: '' };
    try {
      const me = await core.send({
        method: 'GET',
        pathWithQuery: '/auth/me',
        headers: { authorization: `Bearer ${tokens.accessToken}`, accept: 'application/json' },
      });
      if (me.ok) user = sessionUserFrom(await me.json().catch(() => null)) ?? user;
    } catch (error) {
      request.log.warn({ err: error }, 'không lấy được /auth/me sau OIDC');
    }
    if (user.username === '') {
      return reply.code(502).send({ error: 'core_error', reason: 'profile_unavailable' });
    }

    await dropExistingSession(request, reply);
    const session = newSession({
      loginMethod: 'oidc',
      accessToken: tokens.accessToken,
      refreshToken: tokens.refreshToken,
      idToken: tokens.idToken,
      accessTokenExpiresAt: tokens.expiresAt,
      user,
      now: Date.now(),
      config,
    });
    await store.put(session);
    setSessionCookies(reply, config, session);
    metrics.sessionTotal.inc({ event: 'login' });
    return reply.redirect(transaction.next, 302);
  });
}

export { authFailureStatus };
