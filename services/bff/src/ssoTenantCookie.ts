/**
 * Cookie `tenantId` cho trang SSO công ty (spec `v3-sso-login` R-9, GitLab #1885, #1902).
 *
 * Bấm nút SSO ⇒ `/auth/oidc/start?idp=<alias>`. Nếu admin gắn cho IdP đó một mã đơn vị
 * (`tenant_hint`, core `GET /auth/providers.tenant_hints`), BFF đặt cookie `tenantId` trên
 * miền cha `.frt.vn` TRƯỚC khi 302 sang Keycloak; server của IdP công ty đọc cookie đó ⇒
 * HttpOnly. IdP không có mã ⇒ xoá cookie cũ, để đơn vị của IdP trước không đi theo sang IdP khác.
 *
 * Domain cố định trong code (owner 2026-11-06, #1902): FRT ID chỉ sống dưới `.frt.vn`, không có
 * môi trường nào cần miền khác ⇒ không có biến env để cấu hình sai / quên đặt.
 *
 * Mã đã kiểm pattern ở `authProviders.ts::providersFrom` — không ký tự nào tiêm được
 * thuộc tính cookie. Mã không phải bí mật (ai bấm nút cũng nhận), nên không ký.
 */

import type { FastifyReply } from 'fastify';

import type { BffMetrics } from './metrics.js';

export const SSO_TENANT_COOKIE = 'tenantId';
/** Miền cha mà trang FRT ID (frt-identity / frt-identity-lc) đọc được cookie. */
export const SSO_TENANT_COOKIE_DOMAIN = '.frt.vn';
/** Một ngày: đủ cho một lượt đăng nhập, không bám trình duyệt mãi (owner 2026-11-06). */
export const SSO_TENANT_COOKIE_MAX_AGE_SECONDS = 86_400;

/**
 * Thuộc tính chung cho đặt VÀ xoá: `clearCookie` mang cùng `domain`/`path`/`secure`/`sameSite`
 * với lúc đặt (quy ước `cookies.ts::clearSessionCookies`). Luôn `Secure` (không `'auto'`):
 * trang IdP công ty chỉ chạy HTTPS.
 */
const TENANT_COOKIE_SCOPE = {
  domain: SSO_TENANT_COOKIE_DOMAIN,
  path: '/',
  httpOnly: true,
  secure: true,
  sameSite: 'lax',
} as const;

/** Đặt (IdP có mã) hoặc xoá (IdP không mã) cookie `tenantId` cho một lượt SSO. */
export function applySsoTenantCookie(
  reply: FastifyReply,
  tenantHint: string | undefined,
  deps: { readonly metrics: BffMetrics },
): void {
  if (tenantHint === undefined) {
    reply.clearCookie(SSO_TENANT_COOKIE, TENANT_COOKIE_SCOPE);
    deps.metrics.ssoTenantCookieTotal.inc({ outcome: 'cleared' });
    return;
  }
  reply.setCookie(SSO_TENANT_COOKIE, tenantHint, {
    ...TENANT_COOKIE_SCOPE,
    maxAge: SSO_TENANT_COOKIE_MAX_AGE_SECONDS,
  });
  deps.metrics.ssoTenantCookieTotal.inc({ outcome: 'set' });
}
