/**
 * Cổng xác thực DUY NHẤT của BFF — **một hàm cho cả hai cách** (ADR-0068 §6).
 *
 *   • **cookie** (web) — cookie phiên đã ký → tra store → lấy token ra để gọi
 *     core. Request ghi phải qua CSRF (xem `csrf.ts`).
 *   • **bearer** (Cowork/native, token từ keychain OS) — chuyển tiếp nguyên
 *     văn; không có cookie nên không có CSRF.
 *
 * Vì sao phải dùng chung: ADR-0068 ghi rõ rủi ro "hai đường xác thực lệch
 * logic". Hai nhánh ở đây là hai cách **đọc credential**, còn mọi thứ sau đó
 * (gắn Bearer, gọi core, relay) là một đường.
 *
 * Bất biến: BFF **không tự quyết quyền**. Hàm này chỉ trả lời "request này
 * mang credential nào", không bao giờ "được phép làm gì" — RBAC/tenant vẫn
 * do core kiểm trên chính token đó (ADR-0068 §5).
 *
 * Default DENY: thiếu/không hợp lệ ⇒ `AuthFailure`, không bao giờ "coi như
 * khách" rồi đi tiếp.
 */

import type { FastifyReply, FastifyRequest } from 'fastify';

import type { BffConfig } from './config.js';
import type { CoreClient } from './coreClient.js';
import type { OidcService } from './oidc.js';
import { sessionCookieName } from './cookies.js';
import type { BffMetrics } from './metrics.js';
import { ensureFreshSession, accessTokenExpired } from './refresh.js';
import type { BffSession, SessionStore } from './session.js';

export interface CookieAuth {
  readonly kind: 'cookie';
  readonly session: BffSession;
  readonly accessToken: string;
}

export interface BearerAuth {
  readonly kind: 'bearer';
  readonly accessToken: string;
}

export type AuthContext = CookieAuth | BearerAuth;

export type AuthFailureReason =
  | 'no_credentials'
  | 'cookie_unsigned'
  | 'session_unknown'
  | 'session_expired'
  /**
   * Access token đã chết và **không làm mới được** (refresh token bị AS từ
   * chối, hoặc phiên không có refresh token) ⇒ phiên đã bị xoá. Phân biệt với
   * `session_expired` (TTL của phiên) để log/FE biết vì sao mình bị ra.
   */
  | 'session_refresh_failed'
  /** Ta không gọi được core/Keycloak để làm mới. Phiên CÒN — 503, thử lại. */
  | 'refresh_unavailable'
  | 'store_error';

export interface AuthFailure {
  readonly kind: 'failure';
  readonly reason: AuthFailureReason;
}

export type AuthResult = AuthContext | AuthFailure;

export function isAuthFailure(result: AuthResult): result is AuthFailure {
  return result.kind === 'failure';
}

/**
 * Chỉ ghi lại phiên khi `lastSeenAt` đã cũ hơn mốc này. Không có ngưỡng thì
 * mỗi request là một lệnh ghi Redis — sliding TTL không cần chính xác tới giây.
 */
const TOUCH_INTERVAL_MS = 60_000;

export interface AuthDeps {
  readonly config: BffConfig;
  readonly store: SessionStore;
  readonly metrics: BffMetrics;
  /** Để làm mới access token trước khi nó hết hạn (`refresh.ts`, TD-0436). */
  readonly core: CoreClient;
  /** Client OIDC của BFF — có thì refresh đi thẳng Keycloak bằng nó (`refresh.ts`). */
  readonly oidc?: OidcService | undefined;
}

function bearerFrom(request: FastifyRequest): string | null {
  const raw = request.headers.authorization;
  if (typeof raw !== 'string') return null;
  const match = /^Bearer\s+(.+)$/i.exec(raw.trim());
  const token = match?.[1]?.trim();
  return token === undefined || token === '' ? null : token;
}

/**
 * Đọc credential của request.
 *
 * Thứ tự: cookie trước, rồi bearer. Lý do: trình duyệt của ta chỉ gửi cookie;
 * một request mang CẢ hai là client native tự thêm cookie (không xảy ra) hoặc
 * một nỗ lực lẫn lộn ngữ cảnh — ưu tiên cookie để CSRF luôn được áp.
 */
export async function resolveAuth(
  request: FastifyRequest,
  reply: FastifyReply,
  deps: AuthDeps,
): Promise<AuthResult> {
  const { config, store, metrics, core, oidc } = deps;
  const raw = request.cookies[sessionCookieName(config)];

  if (raw !== undefined && raw !== '') {
    // Cookie phiên được ký: chữ ký sai ⇒ ai đó sửa cookie. Không tra store.
    const unsigned = reply.unsignCookie(raw);
    if (!unsigned.valid || unsigned.value === null) {
      metrics.sessionTotal.inc({ event: 'invalid' });
      return { kind: 'failure', reason: 'cookie_unsigned' };
    }

    let session: BffSession | null;
    try {
      session = await store.get(unsigned.value);
    } catch (error) {
      // Redis chết: nói thật (503 ở call-site), không âm thầm hạ xuống "chưa
      // đăng nhập" — người dùng sẽ bị đẩy ra trang login dù phiên còn sống.
      metrics.sessionTotal.inc({ event: 'store_error' });
      request.log.error({ err: error }, 'đọc session store lỗi');
      return { kind: 'failure', reason: 'store_error' };
    }

    if (session === null) {
      metrics.sessionTotal.inc({ event: 'expired' });
      return { kind: 'failure', reason: 'session_expired' };
    }

    // Làm mới access token TRƯỚC khi trả nó ra — ở đúng một chỗ này, nên
    // `/auth/session` và `/api/*` không thể nói lệch nhau về "còn phiên"
    // (TD-0436). `ensureFreshSession` không gọi gì khi token còn tươi.
    const now = Date.now();
    const fresh = await ensureFreshSession(session, { store, metrics, core, oidc }, now, request.log);
    if (fresh.kind === 'dead') return { kind: 'failure', reason: 'session_refresh_failed' };
    if (fresh.kind === 'unavailable') {
      if (accessTokenExpired(session, now)) {
        // Token đã chết và ta không làm mới được: 503 (lỗi của ta), KHÔNG 401
        // — phiên vẫn còn, người dùng không phải đăng nhập lại.
        return { kind: 'failure', reason: 'refresh_unavailable' };
      }
      // Chưa chết: đi tiếp bằng token hiện có, lượt sau thử lại.
      request.log.warn('chưa làm mới được access token, token hiện tại vẫn còn hiệu lực');
    } else {
      session = fresh.session;
    }

    if (now - session.lastSeenAt >= TOUCH_INTERVAL_MS) {
      try {
        await store.put({ ...session, lastSeenAt: now });
      } catch (error) {
        // Không chặn request vì một lần gia hạn TTL thất bại.
        request.log.warn({ err: error }, 'gia hạn phiên thất bại');
      }
    }

    return { kind: 'cookie', session, accessToken: session.accessToken };
  }

  const bearer = bearerFrom(request);
  if (bearer !== null) return { kind: 'bearer', accessToken: bearer };

  return { kind: 'failure', reason: 'no_credentials' };
}

/**
 * HTTP status cho một thất bại xác thực.
 *
 * 503 = **lỗi của ta** (store chết, không gọi được core để làm mới) ⇒ phiên
 * vẫn còn, client thử lại. 401 = **phiên hết** ⇒ đăng nhập lại. FE chỉ đẩy ra
 * `/login` ở 401, nên xếp sai cột là tự tạo ra một lượt đăng xuất oan.
 */
export function authFailureStatus(reason: AuthFailureReason): number {
  return reason === 'store_error' || reason === 'refresh_unavailable' ? 503 : 401;
}

/**
 * Mã lỗi ổn định cho body — để một 401 "phiên hết hạn" phân biệt được với một
 * 401 "chưa đăng nhập" ở cả log lẫn FE (TD-0436 yêu cầu phân biệt được).
 */
export function authFailureError(reason: AuthFailureReason): string {
  switch (reason) {
    case 'store_error':
      return 'session_store_unavailable';
    case 'refresh_unavailable':
      return 'session_refresh_unavailable';
    case 'session_refresh_failed':
      return 'session_refresh_failed';
    default:
      return 'unauthorized';
  }
}
