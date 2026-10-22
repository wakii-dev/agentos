/**
 * Route phiên của BFF — nơi cookie được phát và huỷ (ADR-0068 §2, §4, §7).
 *
 * Đường công khai (ingress strip `/bff`): `/bff/auth/*` → `/auth/*` ở pod.
 *
 *   POST /auth/login    mật khẩu → ROPC bằng client OIDC của BFF (hoặc core khi
 *                       chưa cấu hình OIDC) → phiên server-side + cookie
 *   POST /auth/logout   huỷ phiên + kết thúc phiên Keycloak (`logoutRoute.ts`, R-4)
 *   GET  /auth/session  FE hỏi "còn phiên không" — KHÔNG trả token
 *   GET  /auth/providers  IdP đang bật cho nút SSO (public — `authProviders.ts`)
 *   GET  /auth/oidc/start?idp=&next=  Authorization Code + PKCE (config-gated);
 *        `idp` ∈ allow-list ⇒ `kc_idp_hint` · `next` chỉ path nội bộ
 *   GET  /auth/callback   đổi code; người chưa gán đơn vị ⇒ `NO_TENANT_REDIRECT`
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
 * Mật khẩu bên cạnh SSO: tài khoản nội bộ không có IdP công ty. Có OIDC ⇒ BFF
 * tự làm ROPC bằng CHÍNH client của nó (một client cho mọi đường web,
 * fix/v3-login-single-client); throttle + audit vẫn do core (`loginGuard.ts`).
 */

import type { FastifyInstance, FastifyReply, FastifyRequest } from 'fastify';

import {
  authFailureError,
  authFailureStatus,
  isAuthFailure,
  resolveAuth,
  type AuthDeps,
} from './authenticate.js';
import {
  ProvidersUnavailableError,
  registerProvidersRoute,
  type ProvidersSource,
} from './authProviders.js';
import type { BffConfig } from './config.js';
import { sessionCookieName, setSessionCookies } from './cookies.js';
import { verifyOriginIfPresent } from './csrf.js';
import { CoreUnreachableError, type CoreClient } from './coreClient.js';
import {
  OIDC_TX_TTL_SECONDS,
  OidcUnavailableError,
  classifyGrantError,
  safeNextPath,
  type OidcService,
  type OidcTokens,
  type OidcTransaction,
} from './oidc.js';
import { endBrowserIdpSessions, endIdpSession, recordIdpSession } from './idpSessionLedger.js';
import { LoginGuard, type LoginFailureReason } from './loginGuard.js';
import { registerLogoutRoute } from './logoutRoute.js';
import { newSession, sessionUserFrom, type BffSession, type SessionUser } from './session.js';

/** Cookie giữ giao dịch OIDC giữa redirect đi và callback về (HttpOnly + signed). */
const OIDC_TX_COOKIE = '__Host-agentos_oidc_tx';
const OIDC_TX_COOKIE_PLAIN = 'agentos_oidc_tx';

/**
 * Trang Portal báo "Tài khoản chưa được gán đơn vị — liên hệ quản trị" (R-4).
 * Hợp đồng với ui-v2 (`pages/Login.tsx`) — handoff `v3-sso-login-s2-c.md`.
 */
export const NO_TENANT_REDIRECT = '/login?error=no_tenant';

/**
 * `/auth/me` nói "người này chưa có đơn vị": 200 + `tenant_id: null` (hợp đồng
 * `AuthMe`, s1-b), hoặc 403 `NO_TENANT` nếu core đổi sang từ chối. Body 403 có
 * thể là dạng legacy `{detail:{error}}` hoặc problem `{code}` — nhận cả hai.
 */
function isNoTenant(status: number, body: unknown): boolean {
  if (typeof body !== 'object' || body === null) return false;
  const record = body as Record<string, unknown>;
  if (status === 200) return record.tenant_id === null;
  if (status !== 403) return false;
  const detail = record.detail;
  const legacy = typeof detail === 'object' && detail !== null
    ? (detail as Record<string, unknown>).error
    : undefined;
  return record.code === 'NO_TENANT' || legacy === 'NO_TENANT';
}

type ProfileResult =
  | { readonly kind: 'user'; readonly user: SessionUser }
  | { readonly kind: 'no_tenant' }
  | { readonly kind: 'unavailable' };

/** Core (dev auth / chưa có OIDC) báo 503 `{detail:{error:'login_misconfigured'}}` — `auth_keycloak.py`. */
async function isLoginMisconfigured(response: Response): Promise<boolean> {
  const body: unknown = await response.json().catch(() => null);
  if (typeof body !== 'object' || body === null) return false;
  const detail = (body as Record<string, unknown>).detail;
  return typeof detail === 'object' && detail !== null
    && (detail as Record<string, unknown>).error === 'login_misconfigured';
}

export interface AuthRouteDeps extends AuthDeps {
  readonly core: CoreClient;
  readonly oidc: OidcService | undefined;
  /** Allow-list IdP từ core; `undefined` khi chưa cấu hình OIDC. */
  readonly providers: ProvidersSource | undefined;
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
  const { config, store, metrics, core, oidc, providers } = deps;
  const guard = new LoginGuard(core, config);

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
    // R-13 (kb-faq-admin-restore): cắt khoảng trắng hai đầu TRƯỚC khi kiểm rỗng/độ dài — người dùng
    // dán "hr.manager.lc " từ tài liệu thì vẫn là đúng tài khoản đó (cùng bucket throttle + audit);
    // chuỗi chỉ có khoảng trắng ⇒ rỗng ⇒ 400. Mật khẩu KHÔNG cắt: khoảng trắng là ký tự hợp lệ.
    const username = typeof body.username === 'string' ? body.username.trim() : '';
    const password = typeof body.password === 'string' ? body.password : '';
    if (username === '' || password === '') {
      return reply.code(400).send({ error: 'invalid_request', reason: 'username_password_required' });
    }
    if (username.length > 256) return reply.code(400).send({ error: 'invalid_request', reason: 'username_too_long' });

    if (oidc !== undefined) return passwordLoginViaOidc(oidc, username, password, request, reply);
    return passwordLoginViaCore(username, password, request, reply);
  });

  /**
   * Đăng nhập mật khẩu bằng CHÍNH client OIDC của BFF (ROPC tới Keycloak) —
   * một client cho cả SSO lẫn mật khẩu (quyết định B 2026-10-21). Hồ sơ + chặn
   * người chưa có đơn vị: cùng `fetchProfile` với callback SSO.
   *
   * TD-0801: core vẫn là nơi quyết throttle + audit (`loginGuard.ts`). Hỏi core
   * TRƯỚC grant; báo core SAU grant (mọi kết cục). Core không trả lời ⇒ 503,
   * không bao giờ grant/phát phiên khi chưa throttle hoặc chưa audit được.
   */
  async function passwordLoginViaOidc(
    service: OidcService,
    username: string,
    password: string,
    request: FastifyRequest,
    reply: FastifyReply,
  ): Promise<FastifyReply> {
    const gate = await guard.check(username);
    if (gate.kind === 'throttled') {
      metrics.authRejectionsTotal.inc({ reason: 'rate_limited' });
      return reply.code(429).header('retry-after', gate.retryAfter).send({ error: 'rate_limited' });
    }
    if (gate.kind === 'unavailable') {
      request.log.error({ detail: gate.detail }, 'core không throttle được đăng nhập ⇒ từ chối (fail-closed)');
      metrics.authRejectionsTotal.inc({ reason: 'login_guard_unavailable' });
      return reply.code(503).send({ error: 'login_guard_unavailable' });
    }
    // T-4b: phiên Keycloak cũ của trình duyệt này (người trước) kết thúc TRƯỚC khi đổi người.
    await endBrowserIdpSessions(request, reply, { config, store, metrics, oidc: service }, 'account_switch');
    const attempt = { username, clientIp: request.ip, userAgent: request.headers['user-agent'] ?? '' };
    const fail = async (reason: LoginFailureReason, status: number, body: object): Promise<FastifyReply> => {
      if (!(await guard.audit(attempt, reason))) request.log.error({ reason }, 'core không ghi được audit login_failed');
      return reply.code(status).send(body);
    };

    let tokens: OidcTokens;
    try {
      tokens = await service.passwordGrant(username, password);
    } catch (error) {
      const grant = classifyGrantError(error);
      if (grant.failure === 'rejected') {
        metrics.sessionTotal.inc({ event: 'invalid' });
        return fail('invalid_credentials', 401, { error: 'invalid_credentials' });
      }
      if (grant.failure === 'misconfigured') {
        // Lỗi cấu hình của TA: nói to ở log (mã OAuth, không mật khẩu), mã riêng cho UI.
        request.log.error({ oauthError: grant.oauthError }, 'CẤU HÌNH ĐĂNG NHẬP SAI: Keycloak từ chối client OIDC của BFF');
        metrics.authRejectionsTotal.inc({ reason: 'login_misconfigured' });
        return fail('login_misconfigured', 503, { error: 'login_misconfigured' });
      }
      request.log.error({ err: grant.cause }, 'không gọi được Keycloak khi đăng nhập mật khẩu');
      return fail('idp_unavailable', 503, { error: 'idp_unavailable' });
    }

    const profile = await fetchProfile(tokens.accessToken, request);
    // Từ chối SAU grant ⇒ phiên Keycloak vừa tạo không được sống tiếp (D-4: BFF sở hữu nó).
    const refuse = () => endIdpSession(service, tokens.refreshToken, 'login_refused', metrics, request.log);
    if (profile.kind === 'no_tenant') {
      metrics.authRejectionsTotal.inc({ reason: 'no_tenant' });
      metrics.sessionTotal.inc({ event: 'invalid' });
      await refuse();
      return fail('no_tenant', 403, { error: 'no_tenant' });
    }
    if (profile.kind === 'unavailable') {
      await refuse();
      return fail('profile_unavailable', 502, { error: 'core_error', reason: 'profile_unavailable' });
    }
    if (!(await guard.audit(attempt, null))) {
      request.log.error('core không ghi được audit login ⇒ không phát phiên (fail-closed)');
      metrics.authRejectionsTotal.inc({ reason: 'login_guard_unavailable' });
      await refuse();
      return reply.code(503).send({ error: 'login_guard_unavailable' });
    }
    const session = await issueSession(request, reply, {
      loginMethod: 'password',
      accessToken: tokens.accessToken,
      refreshToken: tokens.refreshToken,
      accessTokenExpiresAt: tokens.expiresAt,
      user: profile.user,
    });
    // CHỈ hồ sơ. Không `access_token`, không `csrf_token` (FE đọc cookie CSRF).
    return reply.code(200).send({ user: session.user });
  }

  /**
   * BFF chưa cấu hình OIDC (dev auth / cụm không có Keycloak) ⇒ core `/auth/login`.
   * Refresh của phiên này cũng đi core (`refresh.ts`) — cùng nguồn phát token.
   */
  async function passwordLoginViaCore(
    username: string,
    password: string,
    request: FastifyRequest,
    reply: FastifyReply,
  ): Promise<FastifyReply> {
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
      // rò thông tin (user có tồn tại hay không). Giữ 401 trơn — trừ mã cấu
      // hình sai (core `auth_keycloak.py`), vốn không nói gì về người dùng.
      metrics.sessionTotal.inc({ event: 'invalid' });
      if (response.status === 503 && await isLoginMisconfigured(response)) {
        request.log.error('CẤU HÌNH ĐĂNG NHẬP SAI: core báo login_misconfigured');
        metrics.authRejectionsTotal.inc({ reason: 'login_misconfigured' });
        return reply.code(503).send({ error: 'login_misconfigured' });
      }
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
    // động (TD-0436). `undefined` khi core không trả (dev auth) ⇒ không đoán.
    const refreshToken = typeof payload?.refresh_token === 'string' && payload.refresh_token !== ''
      ? payload.refresh_token
      : undefined;
    const expiresIn = typeof payload?.expires_in === 'number' && Number.isFinite(payload.expires_in)
      ? payload.expires_in
      : undefined;

    const session = await issueSession(request, reply, {
      loginMethod: 'password',
      accessToken,
      refreshToken,
      accessTokenExpiresAt: expiresIn === undefined ? undefined : Math.floor(Date.now() / 1000) + expiresIn,
      user,
    });
    // CHỈ hồ sơ. Không `access_token`, không `csrf_token` (FE đọc cookie CSRF).
    return reply.code(200).send({ user: session.user });
  }

  /** Huỷ phiên cũ, tạo phiên mới, đặt cookie — chung cho mọi đường đăng nhập. */
  async function issueSession(
    request: FastifyRequest,
    reply: FastifyReply,
    fields: Omit<Parameters<typeof newSession>[0], 'now' | 'config'>,
  ): Promise<BffSession> {
    await dropExistingSession(request, reply);
    const now = Date.now();
    // Token do client OIDC của BFF phát ⇒ BFF tự kết thúc được phiên Keycloak này
    // về sau, kể cả khi phiên BFF đã mất (T-4b). Token của core (chưa OIDC): không.
    const idpLedgerId = oidc === undefined || fields.refreshToken === undefined
      ? undefined
      : await recordIdpSession(request, reply, { config, store, metrics }, {
        refreshToken: fields.refreshToken,
        idToken: fields.idToken,
        loginAt: now,
      });
    const session = newSession({ ...fields, idpLedgerId, now, config });
    await store.put(session);
    setSessionCookies(reply, config, session);
    metrics.sessionTotal.inc({ event: 'login' });
    return session;
  }

  /**
   * Hồ sơ từ core `/auth/me` bằng access token mới — MỘT nguồn sự thật cho
   * user/roles/tenant ở mọi đường đăng nhập (thay vì đọc claim ở BFF). Chưa gán
   * đơn vị là trạng thái của NGƯỜI DÙNG, không phải lỗi hạ tầng.
   */
  async function fetchProfile(accessToken: string, request: FastifyRequest): Promise<ProfileResult> {
    try {
      const me = await core.send({
        method: 'GET',
        pathWithQuery: '/auth/me',
        headers: { authorization: `Bearer ${accessToken}`, accept: 'application/json' },
      });
      const body: unknown = await me.json().catch(() => null);
      if (isNoTenant(me.status, body)) return { kind: 'no_tenant' };
      const user = me.ok ? sessionUserFrom(body) : null;
      if (!me.ok) request.log.error({ status: me.status }, '/auth/me sau đăng nhập trả lỗi');
      return user === null ? { kind: 'unavailable' } : { kind: 'user', user };
    } catch (error) {
      request.log.warn({ err: error }, 'không lấy được /auth/me sau đăng nhập');
      return { kind: 'unavailable' };
    }
  }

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

  registerLogoutRoute(app, deps);
  registerProvidersRoute(app, oidc === undefined ? undefined : providers);
  if (oidc === undefined) return;

  app.get('/auth/oidc/start', async (request, reply) => {
    const query = (request.query ?? {}) as { next?: unknown; idp?: unknown };
    // `next` xấu bị BỎ (về `/`), không báo lỗi: người dùng vẫn đăng nhập được.
    const next = safeNextPath(typeof query.next === 'string' ? query.next : undefined);
    let idpHint: string | undefined;
    if (query.idp !== undefined) {
      // `?idp=a&idp=b` ra mảng — không đoán cái nào, từ chối.
      const idp = typeof query.idp === 'string' ? query.idp : '';
      let allowed;
      try {
        allowed = providers === undefined ? [] : await providers.list();
      } catch (error) {
        if (error instanceof ProvidersUnavailableError) {
          request.log.error({ err: error.cause, reason: error.reason }, 'không kiểm được idp');
          return reply.code(503).send({ error: 'providers_unavailable' });
        }
        throw error;
      }
      if (!allowed.some((provider) => provider.alias === idp)) {
        metrics.authRejectionsTotal.inc({ reason: 'unknown_idp' });
        return reply.code(400).send({ error: 'invalid_request', reason: 'unknown_idp' });
      }
      idpHint = idp;
    }
    // T-4b (R-6a ca 5): Keycloak 26 từ chối broker người B khi trình duyệt còn user
    // session của A (`DIFFERENT_USER_AUTHENTICATED`, kể cả `prompt=login`) ⇒ kết thúc
    // phiên Keycloak cũ phía server TRƯỚC khi đưa trình duyệt sang Keycloak.
    await endBrowserIdpSessions(request, reply, { config, store, metrics, oidc }, 'account_switch');
    let started;
    try {
      started = await oidc.start(next, { idpHint });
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

    // Hồ sơ + chặn người chưa có đơn vị: cùng `fetchProfile` với đăng nhập mật khẩu.
    const profile = await fetchProfile(tokens.accessToken, request);
    // Không phát phiên ⇒ kết thúc luôn phiên Keycloak (và cookie SSO của nó) vừa tạo,
    // nếu không người kế tiếp trên trình duyệt này gặp DIFFERENT_USER_AUTHENTICATED.
    if (profile.kind !== 'user') await endIdpSession(oidc, tokens.refreshToken, 'login_refused', metrics, request.log);
    if (profile.kind === 'no_tenant') {
      metrics.authRejectionsTotal.inc({ reason: 'no_tenant' });
      metrics.sessionTotal.inc({ event: 'invalid' });
      return reply.redirect(NO_TENANT_REDIRECT, 302);
    }
    if (profile.kind === 'unavailable') {
      return reply.code(502).send({ error: 'core_error', reason: 'profile_unavailable' });
    }
    await issueSession(request, reply, {
      loginMethod: 'oidc',
      accessToken: tokens.accessToken,
      refreshToken: tokens.refreshToken,
      idToken: tokens.idToken,
      accessTokenExpiresAt: tokens.expiresAt,
      user: profile.user,
    });
    return reply.redirect(transaction.next, 302);
  });
}

export { authFailureStatus };
