/**
 * `POST /auth/logout` — huỷ phiên BFF VÀ kết thúc user session Keycloak (R-4,
 * spec `v3-identity-access-layer` D-4). Tách khỏi `authRoutes.ts` vì ngân sách
 * kích thước file (§6.2); đăng ký từ `registerAuthRoutes`.
 *
 * Hai đường, theo cách phiên được tạo:
 *   • `oidc` (SSO): front-channel — trả `end_session_url` (`id_token_hint` +
 *     `post_logout_redirect_uri`) để trình duyệt đi qua Keycloak và xoá cookie SSO.
 *   • `password` (ROPC qua client OIDC của BFF): back-channel — BFF POST
 *     `end_session_endpoint` với `refresh_token` + xác thực client. Không có vòng
 *     redirect, người dùng không bao giờ thấy trang Keycloak.
 *
 * Thứ tự cố ý: phiên local bị xoá TRƯỚC mọi lời gọi Keycloak. Keycloak lỗi /
 * chậm (trần `IDP_LOGOUT_TIMEOUT_MS`) ⇒ log + metric `idp_logout_total`, logout
 * vẫn thành công — không bao giờ để người dùng kẹt ở trạng thái "đăng xuất lỗi".
 */

import type { FastifyInstance } from 'fastify';

import { isAuthFailure, resolveAuth, type AuthDeps } from './authenticate.js';
import { clearSessionCookies } from './cookies.js';
import { verifyCsrf } from './csrf.js';
import { endBrowserIdpSessions, endIdpSession, forgetIdpSession } from './idpSessionLedger.js';

export function registerLogoutRoute(app: FastifyInstance, deps: AuthDeps): void {
  const { config, store, metrics, oidc } = deps;

  app.post('/auth/logout', async (request, reply) => {
    const auth = await resolveAuth(request, reply, deps);
    if (isAuthFailure(auth)) {
      // Logout là idempotent: không có phiên thì vẫn xoá cookie và trả 204. Phiên
      // Keycloak mà sổ còn giữ (phiên BFF đã hết hạn) cũng kết thúc luôn (T-4b).
      if (oidc !== undefined) await endBrowserIdpSessions(request, reply, { config, store, metrics, oidc }, 'logout');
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

    if (oidc === undefined) return reply.code(204).send();
    // Phiên Keycloak kết thúc theo đường dưới ⇒ bản ghi sổ (T-4b) không còn cần.
    await forgetIdpSession(request, reply, { config, store, metrics }, auth.session);

    if (auth.session.loginMethod === 'password') {
      // Back-channel: không có vòng redirect nào để làm front-channel. Không ném.
      await endIdpSession(oidc, auth.session.refreshToken, 'logout', metrics, request.log);
      return reply.code(204).send();
    }

    try {
      const endSession = await oidc.buildLogoutUrl(auth.session.idToken);
      if (endSession !== null) return reply.code(200).send({ end_session_url: endSession });
    } catch (error) {
      // Phiên local đã xoá — đó là phần quan trọng. Không hạ cấp logout
      // thành lỗi chỉ vì Keycloak không trả lời.
      request.log.warn({ err: error }, 'không dựng được end-session URL');
    }
    return reply.code(204).send();
  });
}
