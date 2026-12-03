/**
 * Cách một request của FE được xác thực — MỘT chỗ quyết định cho cả `http.ts` và `sse.ts`.
 *
 * Mặc định là **cookie** (portal): phiên `HttpOnly` của BFF + header CSRF double-submit
 * (ADR-0068) — hành vi cũ, không đổi một byte. Trang chat nhúng trong WebView của app di động
 * (`src/embed/`) cài chế độ **bearer**: token do app host đưa vào trang, mỗi request gắn
 * `Authorization: Bearer`, KHÔNG cookie, KHÔNG CSRF (không có phiên cookie nào để chống giả mạo).
 *
 * Vì sao bearer ở trang nhúng không phá ADR-0068: ADR đó cấm token trong `localStorage` của
 * portal vì ui-v2 render nội dung không tin cậy. Trang nhúng chỉ dựng bong bóng chat bằng text
 * React, giữ token trong BIẾN BỘ NHỚ (không storage, không URL) và chạy dưới CSP chặt — xem
 * `docs/specs/kb-chat-mobile-embed.md`. Ngoại lệ này cần đội AgentOS duyệt (ADR-0068 là của họ).
 *
 * Module này không import gì từ `http.ts`/`sse.ts` (tránh vòng phụ thuộc).
 */

/** Chế độ bearer: token do host cấp, API ở một gốc riêng (relay của app). */
export interface BearerTransport {
  readonly kind: "bearer";
  /** Gốc API, KHÔNG có dấu `/` cuối. Path của call-site (`/kb/chat`) được nối vào sau. */
  readonly base: string;
  /** Token hiện còn hạn, hoặc `null` (chưa có / hết hạn). */
  getToken(): string | null;
  /**
   * Xin host một token mới (khi hết hạn hoặc server trả 401). `null` khi host không cấp được.
   * Cài đặt phải gom các lời gọi đồng thời về MỘT lượt xin.
   */
  refreshToken(): Promise<string | null>;
  /** Không có token dùng được — phiên của người dùng coi như hết, host quyết định tiếp. */
  onAuthFailed(): void;
}

export type AuthTransport = { readonly kind: "cookie" } | BearerTransport;

const COOKIE: AuthTransport = { kind: "cookie" };

let current: AuthTransport = COOKIE;

/** Cài chế độ xác thực cho cả trang. Gọi một lần ở entry (`embed/main.tsx`). */
export function installTransport(transport: AuthTransport): void {
  current = transport;
}

/** Về mặc định (cookie). Dùng cho test. */
export function resetTransport(): void {
  current = COOKIE;
}

export function getTransport(): AuthTransport {
  return current;
}

/** `true` khi đang ở chế độ bearer (trang nhúng). */
export function isBearerTransport(): boolean {
  return current.kind === "bearer";
}

/** Request này có phải gắn header CSRF không — chỉ khi dùng cookie. */
export function usesCsrf(): boolean {
  return current.kind === "cookie";
}

function withAuthorization(init: RequestInit, token: string): RequestInit {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  return { ...init, headers, credentials: "omit" };
}

/** Phản hồi 401 tổng hợp khi không có token nào để gửi — để call-site đi đúng nhánh 401 chung. */
function unauthorized(): Response {
  return new Response(null, { status: 401, statusText: "Unauthorized" });
}

async function bearerFetch(transport: BearerTransport, url: string, init: RequestInit): Promise<Response> {
  const token = transport.getToken() ?? (await transport.refreshToken());
  if (!token) {
    transport.onAuthFailed();
    return unauthorized();
  }
  const first = await fetch(url, withAuthorization(init, token));
  if (first.status !== 401) return first;

  // Server từ chối token: xin host token mới ĐÚNG MỘT lần rồi gửi lại. Token trùng token cũ nghĩa
  // là host không có gì mới ⇒ không gửi lại (tránh vòng lặp 401).
  const fresh = await transport.refreshToken();
  if (!fresh || fresh === token) {
    transport.onAuthFailed();
    return first;
  }
  await first.body?.cancel().catch(() => undefined);
  const retried = await fetch(url, withAuthorization(init, fresh));
  if (retried.status === 401) transport.onAuthFailed();
  return retried;
}

/**
 * `fetch` theo chế độ đã cài. Chế độ cookie giữ nguyên `credentials: "include"` như trước;
 * chế độ bearer gắn token, thử lại một lần sau 401 và báo `onAuthFailed` khi hết đường.
 *
 * `init.body` phải dùng lại được (chuỗi / FormData) vì có thể gửi hai lần.
 */
export function transportFetch(url: string, init: RequestInit): Promise<Response> {
  const transport = current;
  if (transport.kind === "cookie") return fetch(url, { ...init, credentials: "include" });
  return bearerFetch(transport, url, init);
}
