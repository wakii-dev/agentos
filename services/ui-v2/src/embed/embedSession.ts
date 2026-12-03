/**
 * Phiên của trang chat nhúng: đổi token SSO của app host lấy token Keycloak của AgentOS.
 *
 * App host đưa vào trang token SSO (FRT Identity) qua `hostBridge`; API của AgentOS chỉ nhận token
 * Keycloak. Module này gọi `POST {apiBase}/embed/session {"subject_token": <SSO>}` và cấp
 * `getToken` / `refreshToken` cho transport bearer (`lib/authTransport.ts`) — xem
 * `docs/specs/kb-chat-mobile-embed.html` §5.
 *
 *   • Token Keycloak chỉ nằm trong BIẾN của module: không storage, không cookie, không URL, không log.
 *   • Gọi endpoint bằng `fetch` thẳng (KHÔNG qua `transportFetch`: chính module này là nguồn token
 *     của transport), `credentials: "omit"`.
 *   • 401 `invalid_sso_token` ⇒ xin host token SSO mới ĐÚNG MỘT lần rồi đổi lại; vẫn hỏng, hoặc 403
 *     ⇒ `bridge.reportAuthFailed()`. 429 / 503 / lỗi mạng ⇒ thất bại ngay, không tự thử lại và KHÔNG
 *     báo host `auth_failed` (kể cả qua `onAuthFailed` của transport).
 *   • Lý do thất bại gần nhất (`lastFailure`) để `EmbedApp` hiện đúng trạng thái lỗi.
 */
import { TOKEN_SKEW_MS, type HostBridge } from "@/embed/hostBridge";

/** Mã lỗi backend trả (§5.1) + các lý do phía trang. */
export type EmbedSessionFailure =
  | "invalid_sso_token"
  | "client_not_allowed"
  | "tenant_not_allowed"
  | "account_conflict"
  | "embed_misconfigured"
  | "no_sso_token"
  | "throttled"
  | "unavailable"
  | "network";

const BACKEND_CODES: ReadonlySet<string> = new Set([
  "invalid_sso_token",
  "client_not_allowed",
  "tenant_not_allowed",
  "account_conflict",
  "embed_misconfigured",
]);

export interface EmbedSessionOptions {
  /** Gốc API đã qua `resolveEmbedApiBase` (không `/` cuối). */
  readonly base: string;
  readonly bridge: Pick<HostBridge, "getToken" | "refreshToken" | "reportAuthFailed">;
  /** Tiêm vào để test. */
  readonly fetch?: typeof fetch;
  readonly now?: () => number;
  readonly skewMs?: number;
}

export interface EmbedSession {
  /** Token Keycloak còn hạn hơn `skewMs`, hoặc `null`. */
  getToken(): string | null;
  /** Đổi (lại) token SSO lấy token Keycloak mới. Các lời gọi đồng thời dùng chung một lượt. */
  refreshToken(): Promise<string | null>;
  /** Lý do thất bại của lượt đổi gần nhất; `null` khi lượt gần nhất thành công (hoặc chưa đổi lần nào). */
  lastFailure(): EmbedSessionFailure | null;
  /**
   * `onAuthFailed` của transport: báo host `auth_failed` TRỪ KHI lượt đổi gần nhất hỏng vì lỗi tạm
   * (429 / 503 / mạng) — token SSO của người dùng không có lỗi, host không được đăng xuất họ (§5.5).
   */
  onAuthFailed(): void;
}

/** Lỗi phía máy chủ / mạng: không phải lỗi đăng nhập của người dùng. */
const TRANSIENT: ReadonlySet<EmbedSessionFailure> = new Set<EmbedSessionFailure>([
  "embed_misconfigured",
  "throttled",
  "unavailable",
  "network",
]);

type ExchangeResult =
  | { readonly ok: true; readonly token: string; readonly expiresAtMs: number }
  | { readonly ok: false; readonly reason: EmbedSessionFailure };

/**
 * Mã lỗi trong thân phản hồi — đọc khoan dung vì backend có thể trả `{"error": code}`,
 * `{"error": {"code": …}}`, `{"code": …}` hoặc `{"detail": code | {"code"|"error": …}}`.
 * Chỉ nhận mã có trong danh sách §5.1; còn lại `null`.
 */
export function parseErrorCode(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  const candidates: unknown[] = [b.error, b.code, b.detail];
  for (const nested of [b.error, b.detail]) {
    if (nested && typeof nested === "object") {
      const n = nested as Record<string, unknown>;
      candidates.push(n.code, n.error);
    }
  }
  for (const c of candidates) {
    if (typeof c === "string" && BACKEND_CODES.has(c)) return c;
  }
  return null;
}

function reasonForStatus(status: number, code: string | null): EmbedSessionFailure {
  if (code) return code as EmbedSessionFailure;
  if (status === 401) return "invalid_sso_token";
  if (status === 429) return "throttled";
  // 403 không có mã nhận ra được: coi như app không được phép (thất bại cứng, không thử lại).
  if (status === 403) return "client_not_allowed";
  return "unavailable";
}

export function createEmbedSession(options: EmbedSessionOptions): EmbedSession {
  const { base, bridge } = options;
  const doFetch = options.fetch ?? ((input, init) => fetch(input, init));
  const now = options.now ?? Date.now;
  const skewMs = options.skewMs ?? TOKEN_SKEW_MS;

  let token: string | null = null;
  let expiresAtMs = 0;
  let failure: EmbedSessionFailure | null = null;
  let refreshing: Promise<string | null> | null = null;

  function getToken(): string | null {
    if (token === null || expiresAtMs - now() <= skewMs) return null;
    return token;
  }

  async function exchange(subjectToken: string): Promise<ExchangeResult> {
    let res: Response;
    try {
      res = await doFetch(`${base}/embed/session`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ subject_token: subjectToken }),
        credentials: "omit",
      });
    } catch {
      return { ok: false, reason: "network" };
    }
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      body = null;
    }
    if (res.ok) {
      const b = (body ?? {}) as Record<string, unknown>;
      const accessToken = b.access_token;
      const expiresIn = b.expires_in;
      if (typeof accessToken !== "string" || !accessToken || typeof expiresIn !== "number" || !(expiresIn > 0)) {
        return { ok: false, reason: "unavailable" };
      }
      return { ok: true, token: accessToken, expiresAtMs: now() + expiresIn * 1000 };
    }
    return { ok: false, reason: reasonForStatus(res.status, parseErrorCode(body)) };
  }

  /** Thất bại cứng: không còn đường lấy token ⇒ host quyết định tiếp. */
  function fail(reason: EmbedSessionFailure, notifyHost: boolean): null {
    failure = reason;
    if (notifyHost) bridge.reportAuthFailed();
    return null;
  }

  async function run(): Promise<string | null> {
    // Được gọi khi token hiện tại hết hạn hoặc vừa bị server từ chối ⇒ bỏ nó trước.
    token = null;
    expiresAtMs = 0;
    failure = null;

    let sso = bridge.getToken() ?? (await bridge.refreshToken());
    if (!sso) return fail("no_sso_token", true);

    let result = await exchange(sso);
    if (!result.ok && result.reason === "invalid_sso_token") {
      // Token SSO bị từ chối: xin host token mới đúng một lần. Trùng token cũ ⇒ host không có gì mới.
      const fresh = await bridge.refreshToken();
      if (!fresh || fresh === sso) return fail("invalid_sso_token", true);
      sso = fresh;
      result = await exchange(sso);
    }
    if (!result.ok) {
      const hard =
        result.reason === "invalid_sso_token" ||
        result.reason === "client_not_allowed" ||
        result.reason === "tenant_not_allowed" ||
        result.reason === "account_conflict";
      return fail(result.reason, hard);
    }
    token = result.token;
    expiresAtMs = result.expiresAtMs;
    return getToken();
  }

  return {
    getToken,
    lastFailure: () => failure,
    onAuthFailed(): void {
      if (failure !== null && TRANSIENT.has(failure)) return;
      bridge.reportAuthFailed();
    },
    refreshToken(): Promise<string | null> {
      if (refreshing) return refreshing;
      const pending = run().finally(() => {
        refreshing = null;
      });
      refreshing = pending;
      return pending;
    },
  };
}
