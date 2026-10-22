/**
 * Phiên web của BFF — **nơi duy nhất** access/refresh token được giữ.
 *
 * Bất biến của ADR-0068 §1: trình duyệt chỉ nhận một **id phiên opaque**. Token
 * sống ở đây (server), có TTL, và xoá được ngay khi logout. Vì vậy module này
 * KHÔNG có hàm nào trả token ra response — người gọi lấy `session.accessToken`
 * để gắn vào request đi **ra core**, không bao giờ để gửi về client.
 *
 * Hai TTL, không phải một:
 *   • tuyệt đối (`sessionTtlSeconds`) — phiên không sống lâu hơn thứ nó bọc;
 *   • idle (`sessionIdleTtlSeconds`) — tab bỏ quên không giữ phiên mãi.
 * TTL thật của bản ghi = min(còn lại tuyệt đối, idle). Redis tự quên khi hết
 * hạn; bản `memory` phải tự kiểm lúc đọc (xem `isExpired`).
 *
 * Vì sao có hai hiện thực: `redis` là đường chạy thật (nhiều replica chia sẻ
 * phiên — `loadConfig` CHẶN `memory` ở production); `memory` để test và chạy
 * một pod ở dev không cần hạ tầng. Một interface, hai hiện thực — không phải
 * hai đường code song song (rules §13.1 canonical path).
 */

import { randomBytes } from 'node:crypto';

import { Redis } from 'ioredis';

import type { BffConfig } from './config.js';
import {
  MemoryIdpSessionLedger,
  RedisIdpSessionLedger,
  type IdpSessionLedger,
} from './idpSessionLedger.js';

/** Hồ sơ người dùng đủ cho FE hiển thị — KHÔNG chứa token. */
export interface SessionUser {
  readonly username: string;
  readonly email?: string | null;
  readonly name?: string | null;
  readonly roles?: readonly string[];
  readonly groups?: readonly string[];
}

/**
 * `unknown` của core → `SessionUser`. **Một** mapper cho mọi đường (đăng nhập
 * mật khẩu, callback OIDC, làm mới token): lọc tường minh từng field thay vì
 * spread cả payload của core vào phiên — payload đó có thể mang field mà ta
 * không muốn giữ, và một ngày nào đó là field ta không muốn trả về FE.
 *
 * `null` khi không có `username` dùng được ⇒ caller tự quyết (từ chối đăng
 * nhập, hoặc giữ hồ sơ cũ khi làm mới token).
 */
export function sessionUserFrom(raw: unknown): SessionUser | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const source = raw as Record<string, unknown>;
  const username = source.username;
  if (typeof username !== 'string' || username === '') return null;
  const stringList = (value: unknown): readonly string[] | undefined =>
    Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : undefined;
  return {
    username,
    email: typeof source.email === 'string' ? source.email : null,
    name: typeof source.name === 'string' ? source.name : null,
    roles: stringList(source.roles),
    groups: stringList(source.groups),
  };
}

export interface BffSession {
  /** Id opaque; cũng là khoá trong store. */
  readonly sid: string;
  /** `password` = ROPC qua core; `oidc` = Authorization Code + PKCE. */
  readonly loginMethod: 'password' | 'oidc';
  /** Token của chính user để gọi core. KHÔNG BAO GIỜ ra response. */
  readonly accessToken: string;
  readonly refreshToken?: string | undefined;
  /** `id_token` — chỉ để dựng URL end-session của Keycloak. */
  readonly idToken?: string | undefined;
  /** Epoch giây; `undefined` = không biết (core không trả `expires_in`). */
  readonly accessTokenExpiresAt?: number | undefined;
  /** Token CSRF double-submit của phiên này. */
  readonly csrfToken: string;
  readonly user: SessionUser;
  /** Epoch ms. */
  readonly createdAt: number;
  readonly lastSeenAt: number;
  /** Hết hạn tuyệt đối, epoch ms — idle không đẩy được mốc này. */
  readonly absoluteExpiresAt: number;
  /** Id bản ghi trong sổ phiên Keycloak (`idpSessionLedger.ts`) — refresh cập nhật theo id này. */
  readonly idpLedgerId?: string | undefined;
}

export interface SessionStore {
  get(sid: string): Promise<BffSession | null>;
  /** Ghi mới hoặc ghi đè, đặt lại TTL theo min(tuyệt đối, idle). */
  put(session: BffSession): Promise<void>;
  destroy(sid: string): Promise<void>;
  /** Giải phóng kết nối khi app đóng. */
  close(): Promise<void>;
  readonly kind: 'memory' | 'redis';
  /** Sổ phiên Keycloak của trình duyệt (T-4b) — cùng backend, cùng client. */
  readonly idpLedger: IdpSessionLedger;
}

/**
 * 32 byte ngẫu nhiên, base64url. Dùng cho CẢ sid và csrf token: cả hai là
 * capability không đoán được, cùng yêu cầu entropy.
 */
export function randomToken(): string {
  return randomBytes(32).toString('base64url');
}

/** TTL (giây) còn lại của một phiên = min(còn lại tuyệt đối, idle). */
export function remainingTtlSeconds(session: BffSession, config: BffConfig, now: number): number {
  const absoluteLeft = Math.ceil((session.absoluteExpiresAt - now) / 1000);
  return Math.min(absoluteLeft, config.sessionIdleTtlSeconds);
}

export function isExpired(session: BffSession, config: BffConfig, now: number): boolean {
  if (now >= session.absoluteExpiresAt) return true;
  return now - session.lastSeenAt >= config.sessionIdleTtlSeconds * 1000;
}

/** Tạo bản ghi phiên mới (chưa ghi store). */
export function newSession(input: {
  readonly loginMethod: BffSession['loginMethod'];
  readonly accessToken: string;
  readonly refreshToken?: string | undefined;
  readonly idToken?: string | undefined;
  readonly accessTokenExpiresAt?: number | undefined;
  readonly idpLedgerId?: string | undefined;
  readonly user: SessionUser;
  readonly now: number;
  readonly config: BffConfig;
}): BffSession {
  const { now, config } = input;
  return {
    sid: randomToken(),
    loginMethod: input.loginMethod,
    accessToken: input.accessToken,
    refreshToken: input.refreshToken,
    idToken: input.idToken,
    accessTokenExpiresAt: input.accessTokenExpiresAt,
    csrfToken: randomToken(),
    user: input.user,
    createdAt: now,
    lastSeenAt: now,
    absoluteExpiresAt: now + config.sessionTtlSeconds * 1000,
    idpLedgerId: input.idpLedgerId,
  };
}

const KEY_PREFIX = 'agentos:bff:sess:';

/** Khoá Redis. Prefix riêng để không giẫm key của core (cùng một Redis). */
export function sessionKey(sid: string): string {
  return `${KEY_PREFIX}${sid}`;
}

class MemorySessionStore implements SessionStore {
  readonly kind = 'memory' as const;
  private readonly entries = new Map<string, BffSession>();
  readonly idpLedger: IdpSessionLedger;

  constructor(private readonly config: BffConfig) {
    this.idpLedger = new MemoryIdpSessionLedger(config);
  }

  async get(sid: string): Promise<BffSession | null> {
    const found = this.entries.get(sid);
    if (found === undefined) return null;
    // Map không có TTL ⇒ phải tự kiểm, nếu không một phiên hết hạn vẫn dùng
    // được ở dev và che đúng cái bug mà TTL tồn tại để chặn.
    if (isExpired(found, this.config, Date.now())) {
      this.entries.delete(sid);
      return null;
    }
    return found;
  }

  async put(session: BffSession): Promise<void> {
    this.entries.set(session.sid, session);
  }

  async destroy(sid: string): Promise<void> {
    this.entries.delete(sid);
  }

  async close(): Promise<void> {
    this.entries.clear();
  }
}

class RedisSessionStore implements SessionStore {
  readonly kind = 'redis' as const;
  readonly idpLedger: IdpSessionLedger;

  constructor(
    private readonly client: Redis,
    private readonly config: BffConfig,
  ) {
    this.idpLedger = new RedisIdpSessionLedger(client, config);
  }

  async get(sid: string): Promise<BffSession | null> {
    const raw = await this.client.get(sessionKey(sid));
    if (raw === null) return null;
    let parsed: BffSession;
    try {
      parsed = JSON.parse(raw) as BffSession;
    } catch {
      // Bản ghi rác (đổi format, ai đó ghi tay) — bỏ phiên, buộc đăng nhập
      // lại. Không đoán nội dung một credential.
      await this.destroy(sid);
      return null;
    }
    if (isExpired(parsed, this.config, Date.now())) {
      await this.destroy(sid);
      return null;
    }
    return parsed;
  }

  async put(session: BffSession): Promise<void> {
    const ttl = remainingTtlSeconds(session, this.config, Date.now());
    if (ttl <= 0) {
      await this.destroy(session.sid);
      return;
    }
    await this.client.set(sessionKey(session.sid), JSON.stringify(session), 'EX', ttl);
  }

  async destroy(sid: string): Promise<void> {
    await this.client.del(sessionKey(sid));
  }

  async close(): Promise<void> {
    await this.client.quit();
  }
}

export interface SessionStoreDeps {
  /** Cho test tiêm client giả mà không cần Redis thật. */
  readonly redisClient?: Redis;
  /** Nhận lỗi kết nối Redis (log). Không có ⇒ lỗi bị bỏ qua im lặng. */
  readonly onError?: (error: Error) => void;
}

/**
 * Chọn hiện thực theo config. Lỗi kết nối Redis KHÔNG làm process chết: đẩy
 * qua `onError` để log, còn mỗi lệnh sẽ tự fail và route trả 503 — một pod
 * sống mà nói rõ "phiên đang hỏng" dễ xử hơn một crash-loop.
 */
export function createSessionStore(config: BffConfig, deps: SessionStoreDeps = {}): SessionStore {
  if (config.sessionStore === 'memory') return new MemorySessionStore(config);

  const client =
    deps.redisClient ??
    new Redis(config.redisUrl, {
      lazyConnect: false,
      // Không xếp hàng vô hạn khi Redis chết: lệnh fail nhanh để route trả 503
      // thay vì treo request của user.
      maxRetriesPerRequest: 2,
      enableOfflineQueue: false,
    });
  if (deps.onError !== undefined) {
    const handler = deps.onError;
    client.on('error', (error: Error) => handler(error));
  }
  return new RedisSessionStore(client, config);
}
