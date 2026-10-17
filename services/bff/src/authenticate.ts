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
import { sessionCookieName } from './cookies.js';
import type { BffMetrics } from './metrics.js';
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
  const { config, store, metrics } = deps;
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

    const now = Date.now();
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

/** HTTP status cho một thất bại xác thực. `store_error` là lỗi của ta, không của client. */
export function authFailureStatus(reason: AuthFailureReason): number {
  return reason === 'store_error' ? 503 : 401;
}
