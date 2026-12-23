/**
 * CSRF cho bề mặt dùng cookie (ADR-0068 §4).
 *
 * Ba lớp, cả ba đều phải qua với request **đổi trạng thái** xác thực bằng
 * cookie:
 *   1. **double-submit** — header `X-CSRF-Token` phải khớp `session.csrfToken`
 *      (so sánh timing-safe). Kẻ tấn công cross-site gửi được cookie nhưng
 *      KHÔNG đọc được giá trị để đặt header.
 *   2. **`Origin`** — phải thuộc allowlist, hoặc khớp chính host của request
 *      khi allowlist rỗng (same-origin thuần).
 *   3. **`Sec-Fetch-Site`** — nếu trình duyệt gửi thì phải là `same-origin`.
 *
 * `SameSite` là lớp **thứ tư**, không phải lớp duy nhất: nó phụ thuộc hành vi
 * trình duyệt và có ngoại lệ, nên không được dùng một mình.
 *
 * **Fail-closed:** thiếu cả `Origin` lẫn `Sec-Fetch-Site` trên một request ghi
 * bằng cookie ⇒ TỪ CHỐI. Một client hợp lệ trong trình duyệt luôn gửi ít nhất
 * một trong hai; thiếu cả hai là dấu hiệu request không đến từ trang của ta.
 *
 * Request xác thực bằng **Bearer** (Cowork/native, ADR-0068 §6) KHÔNG cần
 * CSRF: không có cookie thì không có ambient credential để lợi dụng.
 */

import { timingSafeEqual } from 'node:crypto';

import type { FastifyRequest } from 'fastify';

import type { BffConfig } from './config.js';

/** Method không đổi trạng thái — chỉ những method này được miễn CSRF. */
const SAFE_METHODS: ReadonlySet<string> = new Set(['GET', 'HEAD', 'OPTIONS']);

/**
 * Header mà FE gửi lại giá trị cookie CSRF (double-submit). Node hạ chữ mọi
 * tên header, nên hằng số này là dạng lower-case và dùng được trực tiếp để
 * index `request.headers`.
 */
export const CSRF_HEADER = 'x-csrf-token';

export function isSafeMethod(method: string): boolean {
  return SAFE_METHODS.has(method.toUpperCase());
}

export type CsrfRejection =
  | 'origin_missing'
  | 'origin_mismatch'
  | 'fetch_site_cross_origin'
  | 'csrf_token_missing'
  | 'csrf_token_mismatch';

export type CsrfOutcome = { readonly ok: true } | { readonly ok: false; readonly reason: CsrfRejection };

const OK: CsrfOutcome = { ok: true };

/** So sánh không rò thời gian. Độ dài lệch ⇒ false (không ném). */
export function constantTimeEquals(a: string, b: string): boolean {
  const left = Buffer.from(a, 'utf8');
  const right = Buffer.from(b, 'utf8');
  if (left.length !== right.length) return false;
  return timingSafeEqual(left, right);
}

/**
 * Chuẩn hoá một origin để so sánh.
 *
 * `URL.origin` bỏ port mặc định của scheme, nên `http://x:80` và `http://x`
 * (hay `https://x:443` và `https://x`) so khớp được. Không chuẩn hoá thì một
 * trình duyệt/proxy gửi Host có port tường minh sẽ bị coi là cross-site và
 * mọi request ghi bị 403 — một lỗi "an toàn nhưng app không chạy".
 */
export function normalizeOrigin(value: string): string | null {
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

/**
 * Origin mà request này được coi là "cùng nguồn".
 *
 * Sau ingress, `request.protocol` chỉ đúng khi `trustProxy` bật (đọc
 * `X-Forwarded-Proto`) — xem `CONFIG_DEFAULTS.trustProxy`. `request.host` giữ
 * nguyên port, nên `https://agentos.test:8443` so khớp được.
 */
export function selfOrigin(request: FastifyRequest): string | null {
  const host = request.host;
  if (host === undefined || host === '') return null;
  return normalizeOrigin(`${request.protocol}://${host}`);
}

function originAllowed(origin: string, request: FastifyRequest, config: BffConfig): boolean {
  const candidate = normalizeOrigin(origin);
  if (candidate === null) return false;
  if (config.allowedOrigins.length > 0) {
    return config.allowedOrigins.some((allowed) => normalizeOrigin(allowed) === candidate);
  }
  const self = selfOrigin(request);
  return self !== null && self === candidate;
}

/**
 * Kiểm `Origin` + `Sec-Fetch-Site`. Tách khỏi `verifyCsrf` để đường OIDC
 * callback (GET, không có token CSRF) vẫn dùng được phần kiểm nguồn.
 */
export function verifyRequestOrigin(request: FastifyRequest, config: BffConfig): CsrfOutcome {
  const fetchSite = request.headers['sec-fetch-site'];
  if (typeof fetchSite === 'string' && fetchSite !== '' && fetchSite !== 'same-origin') {
    return { ok: false, reason: 'fetch_site_cross_origin' };
  }

  const originHeader = request.headers.origin;
  if (typeof originHeader === 'string' && originHeader !== '' && originHeader !== 'null') {
    return originAllowed(originHeader, request, config) ? OK : { ok: false, reason: 'origin_mismatch' };
  }

  // Không có `Origin`: chấp nhận CHỈ KHI trình duyệt đã khẳng định
  // `Sec-Fetch-Site: same-origin`. Thiếu cả hai ⇒ fail-closed.
  if (typeof fetchSite === 'string' && fetchSite === 'same-origin') return OK;
  return { ok: false, reason: 'origin_missing' };
}

/**
 * Biến thể cho endpoint **trước khi có phiên** (đăng nhập).
 *
 * Luật: *nếu* request có `Origin`/`Sec-Fetch-Site` thì phải same-origin; nếu
 * KHÔNG có cả hai thì cho qua. Vì sao điều này vẫn an toàn: một request
 * cross-site do trình duyệt phát ra **luôn** mang `Origin` (bắt buộc với POST
 * cross-origin), nên "có thì phải khớp" bắt đủ 100% CSRF từ trình duyệt. Còn
 * client không-trình-duyệt (curl, Cowork native) không có ambient cookie để
 * lợi dụng, nên chặn chúng chỉ làm hỏng đường đăng nhập của native.
 *
 * Endpoint ĐÃ có cookie phiên thì dùng `verifyRequestOrigin` (fail-closed)
 * chứ không phải hàm này.
 */
export function verifyOriginIfPresent(request: FastifyRequest, config: BffConfig): CsrfOutcome {
  const fetchSite = request.headers['sec-fetch-site'];
  const originHeader = request.headers.origin;
  const hasOrigin = typeof originHeader === 'string' && originHeader !== '' && originHeader !== 'null';
  const hasFetchSite = typeof fetchSite === 'string' && fetchSite !== '';
  if (!hasOrigin && !hasFetchSite) return OK;
  return verifyRequestOrigin(request, config);
}

/**
 * Kiểm đầy đủ cho request ghi bằng cookie: nguồn + double-submit token.
 *
 * `expectedToken` là `session.csrfToken` — nguồn sự thật ở server. So header
 * với *cookie* thôi là không đủ: kẻ tấn công ghi được cookie (subdomain,
 * MITM trên HTTP) sẽ tự khớp được cả hai.
 */
export function verifyCsrf(
  request: FastifyRequest,
  config: BffConfig,
  expectedToken: string,
): CsrfOutcome {
  const origin = verifyRequestOrigin(request, config);
  if (!origin.ok) return origin;

  const header = request.headers[CSRF_HEADER];
  const provided = Array.isArray(header) ? header[0] : header;
  if (provided === undefined || provided === '') return { ok: false, reason: 'csrf_token_missing' };
  return constantTimeEquals(provided, expectedToken) ? OK : { ok: false, reason: 'csrf_token_mismatch' };
}
