/**
 * Cookie `tenantId` cho trang SSO công ty (spec `v3-sso-login` R-9, GitLab #1885).
 *
 * Bấm nút SSO ⇒ `/auth/oidc/start?idp=<alias>`. Nếu admin gắn cho IdP đó một mã đơn vị
 * (`tenant_hint`, core `GET /auth/providers.tenant_hints`), BFF đặt cookie `tenantId` trên
 * miền cha cấu hình (`AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN`, vd `.frt.vn`) TRƯỚC khi 302
 * sang Keycloak; server của IdP công ty đọc cookie đó ⇒ HttpOnly. IdP không có mã ⇒ xoá
 * cookie cũ, để đơn vị của IdP trước không đi theo sang IdP khác.
 *
 * Fail-loud: có mã mà BFF thiếu domain ⇒ caller trả 503, KHÔNG đặt cookie host-only (cookie
 * đó không bao giờ tới host của IdP — người dùng đăng nhập sai đơn vị mà không ai biết).
 *
 * Mã đã kiểm pattern ở `authProviders.ts::providersFrom` — không ký tự nào tiêm được
 * thuộc tính cookie. Mã không phải bí mật (ai bấm nút cũng nhận), nên không ký.
 */

import type { FastifyBaseLogger, FastifyReply } from 'fastify';

import type { BffConfig } from './config.js';
import type { BffMetrics } from './metrics.js';

export const SSO_TENANT_COOKIE = 'tenantId';
/** Một ngày: đủ cho một lượt đăng nhập, không bám trình duyệt mãi (owner 2026-11-06). */
export const SSO_TENANT_COOKIE_MAX_AGE_SECONDS = 86_400;

export type TenantCookieResult = 'ok' | 'unconfigured';

/**
 * Thuộc tính chung cho đặt VÀ xoá: `clearCookie` mang cùng `domain`/`path`/`secure`/`sameSite`
 * với lúc đặt (quy ước `cookies.ts::clearSessionCookies`). Luôn `Secure` (không `'auto'`):
 * trang IdP công ty chỉ chạy HTTPS.
 */
function tenantCookieScope(domain: string) {
  return { domain, path: '/', httpOnly: true, secure: true, sameSite: 'lax' } as const;
}

/**
 * Đặt / xoá / bỏ qua cookie `tenantId` cho một lượt SSO. `'unconfigured'` ⇒ caller trả
 * 503 `sso_tenant_cookie_unconfigured` và KHÔNG redirect; reply chưa bị đụng tới.
 */
export function applySsoTenantCookie(
  reply: FastifyReply,
  tenantHint: string | undefined,
  deps: { readonly config: BffConfig; readonly metrics: BffMetrics; readonly log: FastifyBaseLogger },
): TenantCookieResult {
  const domain = deps.config.ssoTenantCookieDomain;
  if (tenantHint === undefined) {
    // Không mã + không domain = hành vi trước R-9: không có cookie nào để quản.
    if (domain === undefined) return 'ok';
    reply.clearCookie(SSO_TENANT_COOKIE, tenantCookieScope(domain));
    deps.metrics.ssoTenantCookieTotal.inc({ outcome: 'cleared' });
    return 'ok';
  }
  if (domain === undefined) {
    deps.log.error('IdP có tenant_hint nhưng AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN chưa cấu hình');
    deps.metrics.ssoTenantCookieTotal.inc({ outcome: 'unconfigured' });
    return 'unconfigured';
  }
  reply.setCookie(SSO_TENANT_COOKIE, tenantHint, {
    ...tenantCookieScope(domain),
    maxAge: SSO_TENANT_COOKIE_MAX_AGE_SECONDS,
  });
  deps.metrics.ssoTenantCookieTotal.inc({ outcome: 'set' });
  return 'ok';
}
