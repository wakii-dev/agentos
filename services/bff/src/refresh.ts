/**
 * Làm mới access token của phiên web — **chủ động**, một-lượt-một-lần (TD-0436).
 *
 * Vấn đề nó đóng: access token của Keycloak sống **5 phút** còn phiên BFF sống
 * **8 giờ**. Không ai gia hạn ⇒ sau ~5 phút `GET /bff/auth/session` vẫn trả
 * `{authenticated:true}` trong khi mọi `GET /bff/api/*` trả 401
 * `Signature has expired`, và FE đẩy người dùng ra `/login`. Đó là
 * **silent-wrong ở biên**: một bề mặt của cùng một BFF khẳng định điều mà bề
 * mặt kia phủ định (rules §0 bất biến 4).
 *
 * Ba quyết định quan trọng:
 *
 *   1. **Chủ động, không đợi 401.** Làm mới khi token còn dưới
 *      `REFRESH_SKEW_SECONDS` là hết hạn. Đợi 401 của core rồi thử lại nghĩa
 *      là mỗi ~5 phút có một request thật của người dùng phải trả giá — và
 *      request đó có thể là một POST đã đi nửa đường (stream body không phát
 *      lại được).
 *   2. **Một lượt một lần theo `sid`.** Một trang mở 10 request song song thì
 *      chỉ lượt đầu gọi `/auth/refresh`, 9 lượt còn lại `await` cùng promise.
 *      Không có cái này thì mỗi lần tải trang là 10 refresh grant — và với
 *      Keycloak bật *Revoke Refresh Token*, 9 lượt sau dùng token đã luân
 *      chuyển ⇒ `invalid_grant` ⇒ đăng xuất oan.
 *   3. **Hết đường thì nói thẳng, lỗi của ta thì giữ phiên.** Refresh bị *từ
 *      chối* (401/403) ⇒ phiên chết thật ⇒ xoá + `dead` (call-site trả 401
 *      `session_refresh_failed`). Core/Keycloak *không gọi được* (mạng, 5xx,
 *      hoặc 404 vì core cũ hơn BFF khi đang roll) ⇒ **không** xoá phiên: một
 *      nhịp lỗi hạ tầng không được làm cả nhà đăng nhập lại; call-site trả
 *      503 nếu token đã chết, hoặc đi tiếp bằng token còn sống.
 *
 * Bất biến giữ nguyên: refresh token **chỉ** đi BFF → Keycloak (client OIDC
 * của BFF, khi đã cấu hình) hoặc BFF → core (dev auth) — server-to-server và **không bao giờ** ra response — module này không trả token cho
 * ai ngoài bản ghi phiên (ADR-0068 §1). Pino `redact` của `server.ts` đã che
 * `refresh_token`/`access_token`; ở đây ta cũng không log chính giá trị đó.
 */

import type { CoreClient } from './coreClient.js';
import type { BffMetrics } from './metrics.js';
import { TokenGrantError, type OidcService } from './oidc.js';
import { sessionUserFrom, type BffSession, type SessionStore } from './session.js';

/**
 * Làm mới khi token còn sống dưới mức này (giây).
 *
 * Hằng số, không phải env: 60 s đủ bù lệch đồng hồ pod↔Keycloak + một chuyến
 * core, và với token 5 phút thì mỗi phiên chỉ refresh ~mỗi 4 phút. Thêm một
 * biến môi trường cho con số này là thêm một thứ phải khai trong `env.ci` và
 * một cách để cấu hình sai (skew ≥ tuổi token ⇒ refresh mỗi request).
 */
export const REFRESH_SKEW_SECONDS = 60;

/** Đường core làm refresh grant. Cố ý KHÔNG proxy được từ trình duyệt. */
export const CORE_REFRESH_PATH = '/auth/refresh';

export interface RefreshDeps {
  readonly store: SessionStore;
  readonly metrics: BffMetrics;
  readonly core: CoreClient;
  /**
   * Có ⇒ refresh grant đi THẲNG Keycloak bằng client OIDC của BFF — cùng client
   * đã phát token ở `/auth/login` (mật khẩu) và `/auth/callback` (SSO). Keycloak
   * gắn refresh token với client phát nó, nên refresh qua một client khác (core
   * `/auth/refresh`, `agentos-web`) = `invalid_grant` ở lượt gia hạn đầu tiên.
   * Không có (chưa cấu hình OIDC — dev auth) ⇒ core `/auth/refresh` như trước.
   */
  readonly oidc?: OidcService | undefined;
}

export type RefreshOutcome =
  /** Dùng được: hoặc token còn tươi, hoặc vừa làm mới xong. */
  | { readonly kind: 'session'; readonly session: BffSession }
  /** Phiên đã chết và **đã bị xoá** — người dùng phải đăng nhập lại. */
  | { readonly kind: 'dead' }
  /** Lỗi của ta (core/Keycloak). Phiên **còn nguyên**, thử lại sau. */
  | { readonly kind: 'unavailable' };

/**
 * Một promise refresh đang bay cho mỗi `sid`, trong **tiến trình này**.
 *
 * Nhiều replica BFF vẫn có thể refresh song song — chống bằng cách đọc lại
 * phiên trước khi kết luận "hết đường" (xem `handleRejected`), không bằng một
 * khoá phân tán (một khoá Redis cho việc 200 ms là đổi một vấn đề nhỏ lấy một
 * vấn đề lớn hơn: khoá treo, TTL sai, phiên kẹt).
 */
const inflight = new Map<string, Promise<RefreshOutcome>>();

/** Số lượt refresh đang bay — chỉ để test chốt "không rò promise". */
export function inflightCount(): number {
  return inflight.size;
}

function expiresAtMs(session: BffSession): number | undefined {
  // `accessTokenExpiresAt` là epoch GIÂY (xem session.ts), `now` là epoch ms.
  return session.accessTokenExpiresAt === undefined
    ? undefined
    : session.accessTokenExpiresAt * 1000;
}

/**
 * Token đã hết hạn **thật** (không tính skew).
 *
 * `undefined` (phiên cũ, hoặc core không trả `expires_in`) ⇒ `false`: không
 * biết thì không được đoán là chết — đó là cách biến một bản deploy thành một
 * lượt đăng xuất toàn bộ.
 */
export function accessTokenExpired(session: BffSession, nowMs: number): boolean {
  const at = expiresAtMs(session);
  return at !== undefined && nowMs >= at;
}

/** Sắp hết hạn (trong khoảng skew) hoặc đã hết hạn ⇒ cần làm mới. */
export function accessTokenStale(session: BffSession, nowMs: number): boolean {
  const at = expiresAtMs(session);
  return at !== undefined && nowMs >= at - REFRESH_SKEW_SECONDS * 1000;
}

/** Phản hồi của core `/auth/refresh` — kiểm từng field, không cast cả body. */
interface RefreshedTokens {
  readonly accessToken: string;
  readonly refreshToken: string | undefined;
  readonly expiresAt: number | undefined;
  readonly user: ReturnType<typeof sessionUserFrom>;
  /** ID token mới (Keycloak trả khi scope có `openid`) — `id_token_hint` lúc đăng xuất. */
  readonly idToken?: string | undefined;
}

function tokensFromCorePayload(raw: unknown, nowMs: number): RefreshedTokens | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const payload = raw as Record<string, unknown>;
  const accessToken = typeof payload.access_token === 'string' ? payload.access_token : '';
  if (accessToken === '') return null;
  const refreshToken = typeof payload.refresh_token === 'string' && payload.refresh_token !== ''
    ? payload.refresh_token
    : undefined;
  const expiresIn = typeof payload.expires_in === 'number' && Number.isFinite(payload.expires_in)
    ? payload.expires_in
    : undefined;
  return {
    accessToken,
    refreshToken,
    expiresAt: expiresIn === undefined ? undefined : Math.floor(nowMs / 1000) + expiresIn,
    user: sessionUserFrom(payload.user),
  };
}

/**
 * Refresh bị **từ chối**. Trước khi kết luận "hết đường", đọc lại phiên: một
 * replica khác (hoặc một lượt trước trong cùng tiến trình) có thể vừa luân
 * chuyển refresh token, và khi đó token ta vừa gửi đi bị từ chối là *đúng* —
 * nhưng phiên thì vẫn sống. Không có bước này, hai replica đua nhau sẽ đăng
 * xuất người dùng ngay khi Keycloak bật *Revoke Refresh Token*.
 */
async function handleRejected(session: BffSession, deps: RefreshDeps): Promise<RefreshOutcome> {
  let current: BffSession | null;
  try {
    current = await deps.store.get(session.sid);
  } catch {
    // Không đọc được store ⇒ KHÔNG xoá phiên dựa trên phỏng đoán.
    return { kind: 'unavailable' };
  }
  if (current !== null && current.accessToken !== session.accessToken) {
    // Ai đó đã làm mới xong; token trong bản ghi là token vừa phát.
    return { kind: 'session', session: current };
  }
  try {
    await deps.store.destroy(session.sid);
  } catch {
    // Phiên vẫn phải bị coi là chết: bản ghi còn sót sẽ hết hạn theo TTL.
  }
  deps.metrics.sessionTotal.inc({ event: 'refresh_failed' });
  return { kind: 'dead' };
}

/** Chỉ phần logger ta dùng — để `resolveAuth` truyền `request.log` vào. */
export interface RefreshLog {
  warn(object: unknown, message?: string): void;
  error(object: unknown, message?: string): void;
}

/**
 * Refresh vừa LUÂN CHUYỂN refresh token ⇒ cập nhật sổ phiên Keycloak (T-4b), nếu
 * không sổ giữ token cũ đã bị Keycloak thu hồi và về sau không kết thúc được phiên.
 * TTL vẫn tính từ lúc đăng nhập (`createdAt`): SSO session max không gia hạn theo refresh.
 */
async function syncIdpLedger(
  before: BffSession,
  after: BffSession,
  deps: RefreshDeps,
  log: RefreshLog,
): Promise<void> {
  const id = after.idpLedgerId;
  if (id === undefined || after.refreshToken === undefined || after.refreshToken === before.refreshToken) return;
  try {
    await deps.store.idpLedger.put(id, {
      refreshToken: after.refreshToken,
      idToken: after.idToken,
      loginAt: after.createdAt,
    });
  } catch (error) {
    deps.metrics.sessionTotal.inc({ event: 'store_error' });
    log.error({ err: error }, 'làm mới token xong nhưng ghi sổ phiên Keycloak thất bại');
  }
}

/** Lưu phiên đã làm mới — chung cho hai nguồn token (Keycloak trực tiếp / core). */
async function commitRefreshed(
  session: BffSession,
  tokens: RefreshedTokens,
  deps: RefreshDeps,
  nowMs: number,
  log: RefreshLog,
): Promise<RefreshOutcome> {
  const next: BffSession = {
    ...session,
    accessToken: tokens.accessToken,
    // Luân chuyển: giữ token mới nếu AS trả, còn không thì token cũ vẫn dùng
    // được (Keycloak chỉ luân chuyển khi bật *Revoke Refresh Token*).
    refreshToken: tokens.refreshToken ?? session.refreshToken,
    idToken: tokens.idToken ?? session.idToken,
    accessTokenExpiresAt: tokens.expiresAt,
    // Hồ sơ theo token mới (vai có thể vừa đổi); không có thì giữ cái cũ.
    user: tokens.user ?? session.user,
    lastSeenAt: nowMs,
  };
  try {
    await deps.store.put(next);
  } catch (error) {
    // Ghi store lỗi: request NÀY vẫn dùng được token mới (không có lý do để
    // làm nó thất bại), request sau sẽ thử lại. Nói to để không im lặng.
    log.error({ err: error }, 'làm mới token xong nhưng ghi phiên thất bại');
  }
  await syncIdpLedger(session, next, deps, log);
  deps.metrics.sessionTotal.inc({ event: 'refreshed' });
  return { kind: 'session', session: next };
}

/** Refresh grant thẳng Keycloak bằng client OIDC của BFF. */
async function runOidcRefresh(
  session: BffSession,
  refreshToken: string,
  oidc: OidcService,
  deps: RefreshDeps,
  nowMs: number,
  log: RefreshLog,
): Promise<RefreshOutcome> {
  try {
    const tokens = await oidc.refresh(refreshToken);
    // Hồ sơ giữ nguyên: nó đến từ core `/auth/me` lúc đăng nhập (một nguồn).
    return commitRefreshed(session, { ...tokens, user: null }, deps, nowMs, log);
  } catch (error) {
    if (error instanceof TokenGrantError && error.failure === 'rejected') {
      return handleRejected(session, deps);
    }
    if (error instanceof TokenGrantError && error.failure === 'misconfigured') {
      // Lỗi cấu hình của TA (client/secret/grant), không phải phiên chết: giữ
      // phiên (503) và nói to — đăng xuất người dùng ở đây là silent-wrong.
      log.error({ oauthError: error.oauthError }, 'cấu hình client OIDC sai khi làm mới token');
      return { kind: 'unavailable' };
    }
    log.warn({ err: error }, 'không gọi được Keycloak để làm mới token');
    return { kind: 'unavailable' };
  }
}

async function runRefresh(
  session: BffSession,
  deps: RefreshDeps,
  nowMs: number,
  log: RefreshLog,
): Promise<RefreshOutcome> {
  if (deps.oidc !== undefined && session.refreshToken !== undefined) {
    return runOidcRefresh(session, session.refreshToken, deps.oidc, deps, nowMs, log);
  }
  let response: Response;
  try {
    response = await deps.core.send({
      method: 'POST',
      pathWithQuery: CORE_REFRESH_PATH,
      headers: { 'content-type': 'application/json', accept: 'application/json' },
      // KHÔNG log body: nó chứa refresh token.
      body: JSON.stringify({ refresh_token: session.refreshToken }),
    });
  } catch (error) {
    log.warn({ err: error }, 'không gọi được core để làm mới token');
    return { kind: 'unavailable' };
  }

  if (response.status === 401 || response.status === 403) return handleRejected(session, deps);
  if (!response.ok) {
    // 404 = core chưa có route (đang roll), 5xx/400 = sự cố. Giữ phiên.
    log.warn({ status: response.status }, 'core từ chối làm mới token (không phải 401)');
    return { kind: 'unavailable' };
  }

  const tokens = tokensFromCorePayload(await response.json().catch(() => null), nowMs);
  if (tokens === null) {
    log.error('core trả 200 nhưng không có access_token dùng được');
    return { kind: 'unavailable' };
  }
  return commitRefreshed(session, tokens, deps, nowMs, log);
}

/**
 * Bảo đảm phiên mang một access token còn dùng được.
 *
 * Gọi từ **một** chỗ duy nhất (`authenticate.resolveAuth`) nên `/auth/session`
 * và `/api/*` không thể nói lệch nhau về "còn phiên".
 */
export async function ensureFreshSession(
  session: BffSession,
  deps: RefreshDeps,
  nowMs: number,
  log: RefreshLog,
): Promise<RefreshOutcome> {
  if (!accessTokenStale(session, nowMs)) return { kind: 'session', session };

  const refreshToken = session.refreshToken;
  if (refreshToken === undefined || refreshToken === '') {
    // Không có gì để làm mới (phiên dev-auth, hoặc core không trả refresh
    // token). Token còn sống ⇒ đi tiếp; đã chết ⇒ phiên chết theo, nói thẳng
    // thay vì gửi một token mà core sẽ từ chối.
    if (!accessTokenExpired(session, nowMs)) return { kind: 'session', session };
    try {
      await deps.store.destroy(session.sid);
    } catch {
      // Như trên: TTL sẽ dọn bản ghi còn sót.
    }
    deps.metrics.sessionTotal.inc({ event: 'refresh_failed' });
    return { kind: 'dead' };
  }

  const existing = inflight.get(session.sid);
  if (existing !== undefined) return existing;

  const task = runRefresh(session, deps, nowMs, log)
    // `runRefresh` không ném (mọi nhánh trả outcome), nhưng nếu một ngày nào
    // đó nó ném thì không được để promise lỗi mắc trong map.
    .catch((error: unknown): RefreshOutcome => {
      log.error({ err: error }, 'làm mới token ném lỗi ngoài dự kiến');
      return { kind: 'unavailable' };
    })
    .finally(() => {
      inflight.delete(session.sid);
    });
  inflight.set(session.sid, task);
  return task;
}
