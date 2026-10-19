/**
 * Cookie của phiên web — **một chỗ duy nhất** dựng `Set-Cookie`.
 *
 * Vì sao tập trung: mọi thuộc tính bảo mật (`HttpOnly`, `Secure`, `SameSite`,
 * `__Host-`, `signed`) đều là thứ "quên một lần là mất". Nếu route nào cũng tự
 * gọi `reply.setCookie` với options riêng thì một route thiếu `HttpOnly` là đủ
 * để XSS đọc được phiên. Ở đây chỉ có hai hàm đặt cookie và một hàm xoá, và
 * `test/cookies.test.ts` chốt từng thuộc tính (ADR-0068 §3).
 *
 * Hai cookie, hai vai trò khác nhau:
 *   • **phiên** — `HttpOnly`, `signed`: JS của trang KHÔNG đọc được. Đây là
 *     credential. `SameSite=Lax` (không Strict) vì luồng đăng nhập OIDC quay
 *     về bằng điều hướng top-level từ Keycloak, và Strict sẽ chặn cookie ở
 *     đúng cái request callback đó.
 *   • **CSRF** — KHÔNG `HttpOnly` (double-submit cần JS đọc để gắn vào
 *     header), `SameSite=Strict`. Nó không phải credential: biết nó mà không
 *     có cookie phiên thì không làm được gì.
 *
 * `__Host-` prefix: trình duyệt chỉ nhận khi cookie có `Secure`, `Path=/` và
 * KHÔNG có `Domain` — chống cookie-tossing từ subdomain. Vì thế prefix và
 * `Secure` phải đi cùng nhau; `cookieAttributes` tự kiểm bất biến đó.
 */

import type { CookieSerializeOptions } from '@fastify/cookie';
import type { FastifyReply } from 'fastify';

import type { BffConfig } from './config.js';

const SESSION_COOKIE_BASE = 'agentos_session';
const CSRF_COOKIE_BASE = 'agentos_csrf';
const HOST_PREFIX = '__Host-';

export function sessionCookieName(config: BffConfig): string {
  return config.cookieHostPrefix ? `${HOST_PREFIX}${SESSION_COOKIE_BASE}` : SESSION_COOKIE_BASE;
}

export function csrfCookieName(config: BffConfig): string {
  return config.cookieHostPrefix ? `${HOST_PREFIX}${CSRF_COOKIE_BASE}` : CSRF_COOKIE_BASE;
}

/**
 * Thuộc tính chung. `path:'/'` và không `domain` là **yêu cầu** của `__Host-`,
 * không phải lựa chọn — nên chúng ở đây chứ không ở từng call-site.
 */
function baseAttributes(config: BffConfig): CookieSerializeOptions {
  return {
    path: '/',
    secure: config.cookieSecure,
    // Cookie phiên là non-persistent (không `expires`/`maxAge`): đóng trình
    // duyệt là mất dấu phiên ở client, còn TTL thật do server giữ. Một cookie
    // persistent chỉ làm bề mặt rò dài hơn mà không thêm gì.
  };
}

/** Cookie phiên: HttpOnly + signed. */
export function sessionCookieAttributes(config: BffConfig): CookieSerializeOptions {
  return {
    ...baseAttributes(config),
    httpOnly: true,
    sameSite: 'lax',
    signed: true,
  };
}

/** Cookie CSRF: JS đọc được (double-submit), SameSite=Strict, KHÔNG signed. */
export function csrfCookieAttributes(config: BffConfig): CookieSerializeOptions {
  return {
    ...baseAttributes(config),
    httpOnly: false,
    sameSite: 'strict',
    // Không `signed`: FE phải so sánh được giá trị cookie với header, nên nó
    // phải là đúng giá trị thô. Tính toàn vẹn của CSRF đến từ việc so với
    // `session.csrfToken` ở server, không từ chữ ký cookie.
    signed: false,
  };
}

/** Đặt cả hai cookie của một phiên vừa tạo. */
export function setSessionCookies(
  reply: FastifyReply,
  config: BffConfig,
  session: { readonly sid: string; readonly csrfToken: string },
): void {
  reply.setCookie(sessionCookieName(config), session.sid, sessionCookieAttributes(config));
  reply.setCookie(csrfCookieName(config), session.csrfToken, csrfCookieAttributes(config));
}

/**
 * Xoá cả hai cookie.
 *
 * `clearCookie` phải mang **cùng** `path`/`secure`/`sameSite` với lúc đặt, nếu
 * không trình duyệt coi là cookie khác và cookie cũ vẫn còn — logout "thành
 * công" mà phiên client vẫn còn dấu là đúng loại silent-wrong phải tránh.
 */
export function clearSessionCookies(reply: FastifyReply, config: BffConfig): void {
  reply.clearCookie(sessionCookieName(config), sessionCookieAttributes(config));
  reply.clearCookie(csrfCookieName(config), csrfCookieAttributes(config));
}
