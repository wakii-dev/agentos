/**
 * Route Authorization Code + PKCE của BFF (config-gated): tách khỏi `authRoutes.ts`
 * vì ngân sách kích thước file (§6.2); đăng ký từ `registerAuthRoutes`.
 *
 *   GET /auth/oidc/start?idp=&next=  `idp` ∈ allow-list ⇒ lượt DÒ phiên trước
 *        (`prompt=none`, `ssoProbe.ts`), rồi SSO thật (`kc_idp_hint` + `prompt=login`).
 *        Không `idp` ⇒ form Keycloak (`prompt=login`) như cũ. Có `idp` ⇒ cookie
 *        `tenantId` theo IdP (R-9, `ssoTenantCookie.ts`) trước redirect.
 *   GET /auth/callback  tx `probe` ⇒ dọn phiên, sang SSO; tx `sso` ⇒ đổi code, kiểm
 *        IdP của danh tính, phát phiên. Chưa gán đơn vị ⇒ `NO_TENANT_REDIRECT`.
 *
 * Không response nào ở đây chứa token (`test/authRoutes.test.ts` quét).
 */

import type { FastifyInstance, FastifyReply, FastifyRequest } from 'fastify';

import { ProvidersUnavailableError, type ProvidersSource } from './authProviders.js';
import type { BffConfig } from './config.js';
import { endBrowserIdpSessions, endIdpSession } from './idpSessionLedger.js';
import type { BffMetrics } from './metrics.js';
import { OidcUnavailableError, safeNextPath, type OidcService, type OidcStartOptions } from './oidc.js';
import type { BffSession, SessionStore } from './session.js';
import {
  SSO_IDENTITY_MISMATCH_REDIRECT,
  oidcTxCookieName,
  readOidcTx,
  setOidcTxCookie,
  settleProbe,
  verifyBrokeredIdentity,
  type ProfileResult,
} from './ssoProbe.js';
import { applySsoTenantCookie } from './ssoTenantCookie.js';

/**
 * Trang Portal báo "Tài khoản chưa được gán đơn vị — liên hệ quản trị" (R-4).
 * Hợp đồng với ui-v2 (`pages/Login.tsx`) — handoff `v3-sso-login-s2-c.md`.
 */
export const NO_TENANT_REDIRECT = '/login?error=no_tenant';

export interface OidcRouteDeps {
  readonly config: BffConfig;
  readonly store: SessionStore;
  readonly metrics: BffMetrics;
  readonly oidc: OidcService;
  readonly providers: ProvidersSource | undefined;
  /** `authRoutes.ts` — một nguồn hồ sơ cho mọi đường đăng nhập. */
  fetchProfile(accessToken: string, request: FastifyRequest): Promise<ProfileResult>;
  issueSession(
    request: FastifyRequest,
    reply: FastifyReply,
    fields: {
      readonly loginMethod: 'oidc';
      readonly accessToken: string;
      readonly refreshToken: string | undefined;
      readonly idToken: string | undefined;
      readonly accessTokenExpiresAt: number | undefined;
      readonly user: BffSession['user'];
    },
  ): Promise<BffSession>;
}

export function registerOidcRoutes(app: FastifyInstance, deps: OidcRouteDeps): void {
  const { config, store, metrics, oidc, providers } = deps;

  /** Dựng URL authorize + đặt cookie tx + 302; discovery lỗi ⇒ 503. */
  async function redirectToAuthorize(
    reply: FastifyReply,
    request: FastifyRequest,
    next: string,
    options: OidcStartOptions,
    retried = false,
  ): Promise<FastifyReply> {
    let started;
    try {
      started = await oidc.start(next, options);
    } catch (error) {
      if (error instanceof OidcUnavailableError) {
        request.log.error({ err: error.cause }, 'discovery OIDC lỗi');
        return reply.code(503).send({ error: 'oidc_unavailable' });
      }
      throw error;
    }
    // Dấu thử lại chỉ đi trong cookie tx đã ký, không bao giờ trên URL.
    setOidcTxCookie(reply, config, retried ? { ...started.transaction, retried: true } : started.transaction);
    return reply.redirect(started.authorizationUrl, 302);
  }

  app.get('/auth/oidc/start', async (request, reply) => {
    const query = (request.query ?? {}) as { next?: unknown; idp?: unknown };
    // `next` xấu bị BỎ (về `/`), không báo lỗi: người dùng vẫn đăng nhập được.
    const next = safeNextPath(typeof query.next === 'string' ? query.next : undefined);
    let idpHint: string | undefined;
    if (query.idp !== undefined) {
      // `?idp=a&idp=b` ra mảng — không đoán cái nào, từ chối.
      const idp = typeof query.idp === 'string' ? query.idp : '';
      let catalog;
      try {
        catalog = providers === undefined ? undefined : await providers.list();
      } catch (error) {
        if (error instanceof ProvidersUnavailableError) {
          request.log.error({ err: error.cause, reason: error.reason }, 'không kiểm được idp');
          return reply.code(503).send({ error: 'providers_unavailable' });
        }
        throw error;
      }
      if (catalog === undefined || !catalog.providers.some((provider) => provider.alias === idp)) {
        metrics.authRejectionsTotal.inc({ reason: 'unknown_idp' });
        return reply.code(400).send({ error: 'invalid_request', reason: 'unknown_idp' });
      }
      // R-9: cookie `tenantId` từ CÙNG lượt đọc allow-list; TRƯỚC mọi tác dụng phụ bên dưới,
      // để 503 (thiếu domain) không để lại phiên Keycloak đã kết thúc nửa chừng.
      const tenantCookie = applySsoTenantCookie(reply, catalog.tenantHints.get(idp), {
        config, metrics, log: request.log,
      });
      if (tenantCookie === 'unconfigured') {
        return reply.code(503).send({ error: 'sso_tenant_cookie_unconfigured' });
      }
      idpHint = idp;
    }
    // T-4b (R-6a ca 5): kết thúc phía server các phiên Keycloak mà BFF BIẾT (sổ + phiên
    // BFF) TRƯỚC khi đưa trình duyệt sang Keycloak. Phiên nó không biết ⇒ lượt dò bên dưới.
    await endBrowserIdpSessions(request, reply, { config, store, metrics, oidc }, 'account_switch');
    // Có IdP ⇒ dò trước (ssoProbe.ts): bắt MỌI phiên Keycloak còn lại của trình duyệt,
    // bất kể client nào tạo. Sổ đã kết thúc phiên ⇒ lượt dò thấy `login_required`, không gọi lại.
    return redirectToAuthorize(reply, request, next, idpHint === undefined ? {} : { idpHint, probe: true });
  });

  app.get('/auth/callback', async (request, reply) => {
    const read = readOidcTx(request, reply, config);
    if (read.kind === 'invalid') {
      if (read.reason === 'oidc_tx_missing') metrics.authRejectionsTotal.inc({ reason: 'oidc_tx_missing' });
      reply.clearCookie(oidcTxCookieName(config), { path: '/' });
      return reply.code(400).send({ error: 'invalid_request', reason: read.reason });
    }
    const transaction = read.transaction;

    // `authorizationCodeGrant` cần URL đầy đủ của callback để đọc `code`/`state`.
    const currentUrl = new URL(
      `${config.publicBasePath}${request.url}`,
      `${request.protocol}://${request.host}`,
    );

    if (transaction.phase === 'probe' && transaction.idp !== undefined) {
      // Lượt dò KHÔNG BAO GIỜ phát phiên, không gọi core (audit/login-check): chỉ dọn.
      await settleProbe(currentUrl, transaction, { oidc, metrics }, request.log);
      // Cookie tx mới (PKCE/state mới, phase `sso`) ghi đè cookie của lượt dò.
      return redirectToAuthorize(reply, request, transaction.next, { idpHint: transaction.idp }, transaction.retried === true);
    }
    reply.clearCookie(oidcTxCookieName(config), { path: '/' });

    let tokens;
    try {
      tokens = await oidc.complete(currentUrl, transaction);
    } catch (error) {
      metrics.sessionTotal.inc({ event: 'invalid' });
      request.log.error({ err: error }, 'đổi authorization code thất bại');
      return reply.code(400).send({ error: 'oidc_exchange_failed' });
    }

    // Hồ sơ + chặn người chưa có đơn vị: cùng `fetchProfile` với đăng nhập mật khẩu.
    const profile = await deps.fetchProfile(tokens.accessToken, request);
    // Kiểm IdP (lớp B): danh tính khác IdP đã yêu cầu ⇒ fail-closed, phiên Keycloak lạ chết luôn.
    if (transaction.idp !== undefined && profile.kind !== 'unavailable') {
      const check = verifyBrokeredIdentity(transaction.idp, profile.identityProvider, { metrics }, request.log);
      if (check === 'mismatch') {
        await endIdpSession(oidc, tokens.refreshToken, 'sso_mismatch', metrics, request.log);
        if (transaction.retried !== true) {
          // Phiên lạ đã chết ⇒ thử lại ĐÚNG MỘT lần từ bước dò (cùng IdP, cùng next).
          // Keycloak 24 có thể tái dùng cookie dù `prompt=login` + `kc_idp_hint` (Pass 4).
          metrics.ssoGuardTotal.inc({ stage: 'verify', result: 'mismatch_retry' });
          return redirectToAuthorize(reply, request, transaction.next, { idpHint: transaction.idp, probe: true }, true);
        }
        metrics.authRejectionsTotal.inc({ reason: 'sso_identity_mismatch' });
        metrics.sessionTotal.inc({ event: 'invalid' });
        return reply.redirect(SSO_IDENTITY_MISMATCH_REDIRECT, 302);
      }
    }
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
    await deps.issueSession(request, reply, {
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
