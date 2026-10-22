/**
 * Sổ phiên Keycloak của trình duyệt (IdP session ledger) — R-4/D-4, T-4b.
 *
 * Vấn đề nó đóng (spec `v3-identity-access-layer` R-6a ca 5, OPEN-1 stage 3):
 * phiên BFF của người A kết thúc KHÔNG qua logout (hết idle/tuyệt đối, mất
 * cookie) trong khi user session Keycloak của A còn sống. Người B bấm SSO ⇒
 * Keycloak 26 (`AuthenticationProcessor.attachSession`) thấy phiên của A gắn
 * với trình duyệt ⇒ 400 `DIFFERENT_USER_AUTHENTICATED`, kể cả với
 * `prompt=login`. Trước bản này BFF mất refresh token CÙNG phiên của nó, nên
 * không còn cách nào kết thúc phiên Keycloak đó.
 *
 * Gốc rễ: vòng đời phiên Keycloak của một trình duyệt bị buộc vào vòng đời
 * phiên BFF, vốn ngắn hơn. Sửa ở tầng sở hữu: BFF giữ một bản ghi riêng, sống
 * bằng **SSO session max** của Keycloak (`idpSsoSessionMaxSeconds`), khoá bằng
 * một id opaque trong cookie RIÊNG (không phải cookie phiên — xoá cookie phiên
 * không xoá nó). Trước mỗi lượt đăng nhập mới (`/auth/oidc/start`, `/auth/login`)
 * BFF dùng refresh token trong sổ để kết thúc phiên Keycloak cũ phía server
 * (`OidcService.endSessionBackchannel`), rồi mới để Keycloak xác thực người mới.
 *
 * Bất biến:
 *   • sổ chỉ giữ token (refresh/id) — những thứ phiên đã giữ; không hồ sơ người dùng;
 *   • token không bao giờ ra response hay log (chỉ kết cục/mã lỗi);
 *   • lỗi ở đây (store, Keycloak) chỉ log + metric, KHÔNG BAO GIỜ chặn đăng nhập/đăng xuất.
 *
 * Hai hiện thực cùng khuôn `session.ts` (memory cho test/dev, redis dùng CHUNG
 * client của session store — không client/store mới); `createSessionStore` gắn sổ
 * vào `SessionStore.idpLedger`.
 */

import { randomBytes } from 'node:crypto';

import type { FastifyBaseLogger, FastifyReply, FastifyRequest } from 'fastify';
import type { Redis } from 'ioredis';

import type { BffConfig } from './config.js';
import { clearIdpLedgerCookie, idpLedgerCookieName, sessionCookieName, setIdpLedgerCookie } from './cookies.js';
import type { BffMetrics, IdpLogoutReason } from './metrics.js';
import type { OidcService } from './oidc.js';
import type { BffSession, SessionStore } from './session.js';

/** Đủ để kết thúc phiên Keycloak phía server. Không hồ sơ người dùng. */
export interface IdpSessionRecord {
  readonly refreshToken: string;
  readonly idToken?: string | undefined;
  /** Epoch ms của lượt đăng nhập đã tạo phiên Keycloak — TTL tính từ mốc này. */
  readonly loginAt: number;
}

export interface IdpSessionLedger {
  /** Ghi mới / ghi đè; TTL = phần còn lại của SSO session max kể từ `loginAt`. */
  put(id: string, record: IdpSessionRecord): Promise<void>;
  get(id: string): Promise<IdpSessionRecord | null>;
  delete(id: string): Promise<void>;
}

/** TTL (giây) còn lại của một bản ghi; ≤ 0 ⇒ phiên Keycloak đã quá max, bỏ. */
export function ledgerTtlSeconds(record: IdpSessionRecord, config: BffConfig, now: number): number {
  return Math.ceil((record.loginAt + config.idpSsoSessionMaxSeconds * 1000 - now) / 1000);
}

const KEY_PREFIX = 'agentos:bff:idp:';

export function idpLedgerKey(id: string): string {
  return `${KEY_PREFIX}${id}`;
}

export class MemoryIdpSessionLedger implements IdpSessionLedger {
  private readonly entries = new Map<string, IdpSessionRecord>();

  constructor(private readonly config: BffConfig) {}

  async put(id: string, record: IdpSessionRecord): Promise<void> {
    if (ledgerTtlSeconds(record, this.config, Date.now()) <= 0) this.entries.delete(id);
    else this.entries.set(id, record);
  }

  async get(id: string): Promise<IdpSessionRecord | null> {
    const found = this.entries.get(id);
    if (found === undefined) return null;
    // Map không có TTL ⇒ tự kiểm, như `MemorySessionStore`.
    if (ledgerTtlSeconds(found, this.config, Date.now()) <= 0) {
      this.entries.delete(id);
      return null;
    }
    return found;
  }

  async delete(id: string): Promise<void> {
    this.entries.delete(id);
  }
}

export class RedisIdpSessionLedger implements IdpSessionLedger {
  constructor(
    private readonly client: Redis,
    private readonly config: BffConfig,
  ) {}

  async put(id: string, record: IdpSessionRecord): Promise<void> {
    const ttl = ledgerTtlSeconds(record, this.config, Date.now());
    if (ttl <= 0) {
      await this.delete(id);
      return;
    }
    await this.client.set(idpLedgerKey(id), JSON.stringify(record), 'EX', ttl);
  }

  async get(id: string): Promise<IdpSessionRecord | null> {
    const raw = await this.client.get(idpLedgerKey(id));
    if (raw === null) return null;
    try {
      const parsed = JSON.parse(raw) as Partial<IdpSessionRecord>;
      if (typeof parsed.refreshToken === 'string' && typeof parsed.loginAt === 'number') {
        return parsed as IdpSessionRecord;
      }
    } catch {
      // Rơi xuống: bản ghi rác bị bỏ, không đoán nội dung một credential.
    }
    await this.delete(id);
    return null;
  }

  async delete(id: string): Promise<void> {
    await this.client.del(idpLedgerKey(id));
  }
}

export interface IdpLedgerDeps {
  readonly config: BffConfig;
  readonly store: SessionStore;
  readonly metrics: BffMetrics;
  readonly oidc: OidcService;
}

/** Giá trị đã kiểm chữ ký của một cookie `signed`; `null` khi thiếu/sai chữ ký. */
function signedCookie(request: FastifyRequest, reply: FastifyReply, name: string): string | null {
  const raw = request.cookies[name];
  if (raw === undefined || raw === '') return null;
  const unsigned = reply.unsignCookie(raw);
  return unsigned.valid && unsigned.value !== null ? unsigned.value : null;
}

/**
 * Kết thúc MỘT user session Keycloak phía server, đếm + log kết cục. Không ném,
 * không log token. Dùng chung cho đăng xuất (`logoutRoute.ts`) và dọn trước đăng nhập.
 * Trả `true` CHỈ khi Keycloak xác nhận đã kết thúc (caller cần biết để không báo
 * "đã dọn" khi phiên cũ còn sống — `ssoProbe.ts`).
 */
export async function endIdpSession(
  oidc: OidcService,
  refreshToken: string | undefined,
  reason: IdpLogoutReason,
  metrics: BffMetrics,
  log: FastifyBaseLogger,
): Promise<boolean> {
  if (refreshToken === undefined) {
    metrics.idpLogoutTotal.inc({ result: 'no_refresh_token', reason });
    log.warn({ reason }, 'không có refresh token ⇒ không kết thúc được user session Keycloak');
    return false;
  }
  const outcome = await oidc.endSessionBackchannel(refreshToken);
  if (outcome.kind === 'failed') {
    metrics.idpLogoutTotal.inc({ result: outcome.reason, reason });
    log.warn(
      { reason, status: outcome.status, oauthError: outcome.oauthError, err: outcome.cause },
      'back-channel logout Keycloak thất bại',
    );
    return false;
  }
  metrics.idpLogoutTotal.inc({ result: outcome.kind, reason });
  if (outcome.kind === 'unsupported') log.warn('Keycloak không công bố end_session_endpoint');
  return outcome.kind === 'ended';
}

/** Lỗi store của sổ: log + metric, không bao giờ ném lên route. */
async function quietly<T>(metrics: BffMetrics, log: FastifyBaseLogger, task: () => Promise<T>): Promise<T | null> {
  try {
    return await task();
  } catch (error) {
    metrics.sessionTotal.inc({ event: 'store_error' });
    log.error({ err: error }, 'sổ phiên Keycloak (idp ledger) lỗi store');
    return null;
  }
}

/**
 * Trình duyệt sắp đăng nhập (hoặc đăng xuất khi không còn phiên BFF): kết thúc
 * MỌI phiên Keycloak mà BFF biết là của trình duyệt này — bản ghi trong sổ (qua
 * cookie riêng) và phiên BFF còn sống (nếu có) — rồi xoá bản ghi, xoá cookie sổ,
 * huỷ phiên BFF. Không ném; không chặn lượt đăng nhập.
 */
export async function endBrowserIdpSessions(
  request: FastifyRequest,
  reply: FastifyReply,
  deps: IdpLedgerDeps,
  reason: IdpLogoutReason,
): Promise<void> {
  const { config, store, metrics, oidc } = deps;
  const log = request.log;
  const ledgerId = signedCookie(request, reply, idpLedgerCookieName(config));
  const record = ledgerId === null ? null : await quietly(metrics, log, () => store.idpLedger.get(ledgerId));
  const sid = signedCookie(request, reply, sessionCookieName(config));
  const live: BffSession | null = sid === null ? null : await quietly(metrics, log, () => store.get(sid));

  // Cùng một phiên Keycloak có thể nằm ở cả hai chỗ (sổ được cập nhật khi refresh
  // luân chuyển token) ⇒ khử trùng, mỗi refresh token chỉ gọi Keycloak một lần.
  const tokens = new Set<string>();
  if (record !== null) tokens.add(record.refreshToken);
  if (live?.refreshToken !== undefined) tokens.add(live.refreshToken);
  for (const token of tokens) await endIdpSession(oidc, token, reason, metrics, log);

  for (const id of new Set([ledgerId, live?.idpLedgerId])) {
    if (id !== null && id !== undefined) await quietly(metrics, log, () => store.idpLedger.delete(id));
  }
  if (live !== null) await quietly(metrics, log, () => store.destroy(live.sid));
  if (ledgerId !== null || request.cookies[idpLedgerCookieName(config)] !== undefined) {
    clearIdpLedgerCookie(reply, config);
  }
}

/**
 * Đăng nhập thành công bằng client OIDC của BFF ⇒ ghi phiên Keycloak mới vào sổ
 * + đặt cookie sổ. Trả id để gắn vào phiên BFF (refresh cập nhật theo id này);
 * `undefined` khi không ghi được (lỗi store — đã log, đăng nhập vẫn tiếp tục).
 *
 * Bản ghi cũ trong cookie (nếu còn, vd hai tab) bị XOÁ, không back-channel: trong
 * cùng trình duyệt nó là CHÍNH phiên Keycloak vừa đăng nhập lại (hoặc đã chết).
 */
export async function recordIdpSession(
  request: FastifyRequest,
  reply: FastifyReply,
  deps: Omit<IdpLedgerDeps, 'oidc'>,
  tokens: { readonly refreshToken: string; readonly idToken?: string | undefined; readonly loginAt: number },
): Promise<string | undefined> {
  const { config, store, metrics } = deps;
  const log = request.log;
  const previous = signedCookie(request, reply, idpLedgerCookieName(config));
  // Cùng entropy với sid (`session.ts::randomToken`): capability không đoán được.
  const id = randomBytes(32).toString('base64url');
  const written = await quietly(metrics, log, async () => {
    await store.idpLedger.put(id, tokens);
    return true;
  });
  if (previous !== null) await quietly(metrics, log, () => store.idpLedger.delete(previous));
  if (written !== true) return undefined;
  setIdpLedgerCookie(reply, config, id);
  return id;
}

/**
 * Đăng xuất CÓ phiên BFF: phiên Keycloak được kết thúc theo đường của logout
 * (front-/back-channel) ⇒ ở đây chỉ xoá bản ghi + cookie sổ.
 */
export async function forgetIdpSession(
  request: FastifyRequest,
  reply: FastifyReply,
  deps: Omit<IdpLedgerDeps, 'oidc'>,
  session: BffSession,
): Promise<void> {
  const fromCookie = signedCookie(request, reply, idpLedgerCookieName(deps.config));
  for (const id of new Set([fromCookie, session.idpLedgerId])) {
    if (id !== null && id !== undefined) {
      await quietly(deps.metrics, request.log, () => deps.store.idpLedger.delete(id));
    }
  }
  if (request.cookies[idpLedgerCookieName(deps.config)] !== undefined) clearIdpLedgerCookie(reply, deps.config);
}
