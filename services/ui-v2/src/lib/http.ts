/**
 * HTTP client mỏng cho UI-V2. Mọi request đi qua đây (rules §3.7: cấm raw fetch
 * trong page/component — gọi qua `lib/api`).
 *
 * T-36 (ADR-0068) đổi hai thứ ở tầng này:
 *   1. **Đích**: không gọi core trực tiếp nữa mà gọi **BFF** (`/bff/...`). Core
 *      chỉ còn được chạm qua proxy `/bff/api/*`, nơi BFF gắn Bearer ở phía
 *      server.
 *   2. **Credential**: không còn `Authorization` từ `localStorage`. Phiên là
 *      cookie `HttpOnly` ⇒ chỉ cần `credentials: 'include'`, cộng header CSRF
 *      double-submit cho request đổi trạng thái.
 *
 * `credentials: 'include'` là bắt buộc dù cùng origin: mặc định của `fetch` là
 * `same-origin` (đã gửi cookie), nhưng khai tường minh để một ngày đổi sang
 * host khác không mất phiên một cách khó hiểu.
 */
import { clearSessionHint, CSRF_HEADER, csrfToken, locale } from "@/lib/authToken";
import { getTransport, isBearerTransport, transportFetch, usesCsrf } from "@/lib/authTransport";
import { queryClient } from "@/lib/queryClient";
import { defineMessages, t } from "@/lib/i18n";

/**
 * Base của BFF. Ưu tiên cấu hình runtime (`window.__APP_CONFIG__.bffBase`,
 * inject bởi entrypoint container) rồi tới build-time, rồi same-origin `/bff`.
 *
 * TODO(IR-1): chỗ đúng của hàm này là cạnh `getApiBase()` trong
 * `lib/runtimeConfig.ts`; file đó ngoài ranh giới của T-36 nên tạm đặt ở đây
 * (xem INTEGRATION REQUEST IR-1 trong handoff).
 */
function resolveBffBase(): string {
  const injected =
    typeof window === "undefined"
      ? undefined
      : (window as unknown as { __APP_CONFIG__?: { bffBase?: string } }).__APP_CONFIG__?.bffBase;
  const buildTime = import.meta.env.VITE_BFF_BASE as string | undefined;
  for (const candidate of [injected, buildTime, "/bff"]) {
    if (candidate && candidate.trim()) return candidate.trim().replace(/\/+$/, "");
  }
  return "/bff";
}

/** Gốc của BFF (route phiên của chính nó: `/auth/login`, `/auth/logout`…). */
export const BFF_ROOT = resolveBffBase();

/**
 * Base cho request **dữ liệu**: proxy của BFF tới core.
 *
 * Giữ đúng nghĩa cũ của `BASE` ("nơi core sống", trước đây `/api`) nên mọi
 * call-site hiện có — `lib/api.ts`, `lib/kbApi.ts` — không phải đổi path. Chỉ
 * có đích là khác: `/bff/api/...` thay vì `/api/...`, và BFF gắn Bearer ở giữa.
 */
export const BASE = `${BFF_ROOT}/api`;

/**
 * Ba nhóm route, ba base — nhưng MỘT hàm `call`.
 *   • `core` (mặc định) → `BASE` = `/bff/api` → proxy sang core.
 *   • `session` → `BFF_ROOT` = `/bff` → route phiên của chính BFF.
 *   • `origin` → không base: tài nguyên tĩnh cùng origin NGOÀI BFF (feed cập nhật
 *     Cowork `/cowork/updates/…` do service `cowork-updates` phục vụ — spec
 *     cowork-windows R-13). `path` khi đó là đường dẫn tuyệt đối từ gốc origin.
 */
export type CallScope = "core" | "session" | "origin";

/**
 * Gốc URL cho một request theo scope VÀ theo chế độ xác thực (`authTransport.ts`).
 * Chế độ cookie: như trước (`BASE` / `BFF_ROOT` / không base). Chế độ bearer (trang chat nhúng
 * trong app di động): mọi request dữ liệu đi tới gốc relay của host; hai scope kia không tồn tại
 * ở đó (không có BFF, không có origin tĩnh) nên gọi vào là lỗi lập trình — ném, không đoán.
 */
export function dataBase(scope: CallScope = "core"): string {
  const transport = getTransport();
  if (transport.kind === "bearer") {
    if (scope !== "core") throw new Error(`scope "${scope}" is not available with the bearer transport`);
    return transport.base;
  }
  return scope === "session" ? BFF_ROOT : scope === "origin" ? "" : BASE;
}

/**
 * Câu DUY NHẤT cho "có đơn vị nhưng thiếu quyền" (spec v3-identity-access-layer
 * R-5 / D-6) — khung `components/NoPermission.tsx` và lỗi 403 của cổng quyền dùng
 * chung câu này để người dùng không gặp hai lời giải thích khác nhau.
 */
const HTTP_MESSAGES = defineMessages({
  noPermission: {
    id: "shell.http.noPermission",
    defaultMessage: "Tài khoản chưa có quyền dùng chức năng này — liên hệ quản trị",
    description: "Câu chung khi tài khoản có đơn vị nhưng thiếu quyền (403 cổng quyền + khung NoPermission)",
  },
});

/** Câu "thiếu quyền" theo ngôn ngữ đang chọn — gọi lúc hiển thị, không giữ trong hằng số. */
export function noPermissionMessage(): string {
  return t(HTTP_MESSAGES.noPermission);
}

/** Bản tiếng Việt gốc của câu trên — chỉ để test và so sánh; giao diện dùng `noPermissionMessage()`. */
// eslint-disable-next-line no-restricted-syntax -- test-only Vietnamese reference (undefined in the prod build, never rendered)
export const NO_PERMISSION_MESSAGE = HTTP_MESSAGES.noPermission.defaultMessage as string;

/**
 * 403 của CỔNG QUYỀN core (T-5b): `require_permission` (`services/api/auth.py`) và
 * cổng SSE (`routes_streams.py`) ném problem canonical qua
 * `services/api/errors.py::permission_denied` — body `application/problem+json`
 * `{code: "PERMISSION_DENIED", permission: "<key>", detail, …}` (hợp đồng
 * `PermissionDeniedProblem`, `contracts/openapi/agentos-core.yaml`). Nhận diện bằng
 * CẤU TRÚC (`code` + `permission`), không đọc câu chữ.
 *
 * `permission` là thứ phân biệt cổng quyền với `PERMISSION_DENIED` nghiệp vụ (việc
 * thuộc nhân viên số chưa được giao, không phải chủ sở hữu… — mang `reason`, KHÔNG
 * mang `permission`): những lỗi đó và 403 khác (CSRF của BFF, "tự duyệt việc của
 * mình", legacy `{detail}`) giữ nguyên lời riêng — gộp vào "chưa có quyền" là nói
 * sai lý do.
 */
function isPermissionGateProblem(body: string): boolean {
  try {
    const parsed = JSON.parse(body) as { code?: unknown; permission?: unknown };
    return parsed?.code === "PERMISSION_DENIED" && typeof parsed.permission === "string" && parsed.permission !== "";
  } catch {
    return false; // body không phải JSON ⇒ không phải problem của cổng quyền
  }
}

export class ApiError extends Error {
  status: number;
  body: string;
  /** `true` khi đây là 403 của cổng quyền (thiếu permission) — xem `isPermissionGateProblem`. */
  readonly permissionDenied: boolean;
  constructor(status: number, statusText: string, body: string) {
    const permissionDenied = status === 403 && isPermissionGateProblem(body);
    // Thiếu quyền ⇒ `message` chính là câu cho người dùng: chỗ nào lỡ hiện
    // thông điệp của lỗi cũng ra câu rõ ràng thay vì "403 Forbidden".
    super(permissionDenied ? noPermissionMessage() : `${status} ${statusText}`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
    this.permissionDenied = permissionDenied;
  }
}

/** Lỗi này có phải 403 "thiếu quyền" của cổng quyền core không. */
export function isPermissionDenied(error: unknown): boolean {
  return error instanceof ApiError && error.permissionDenied;
}

/** Dựng querystring từ params đã định nghĩa (bỏ undefined/null/""). */
export function qs(params: Record<string, unknown>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, String(x)));
    else sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

/** Method đổi trạng thái ⇒ phải gắn header CSRF (BFF kiểm, trả 403 nếu thiếu). */
export function needsCsrf(method: string): boolean {
  return !["GET", "HEAD", "OPTIONS"].includes(method.toUpperCase());
}

function redirectToLogin(reason: string): void {
  // 401 nghĩa là phiên ở server đã chết (hết hạn / bị huỷ) trong khi cookie
  // dấu hiệu còn sót. Không hạ dấu hiệu ở đây thì `RequireAuth` vẫn cho vào
  // app ở lần điều hướng sau và người dùng quay vòng 401 → /login.
  clearSessionHint();
  queryClient.clear();
  if (typeof window === "undefined") return;
  if (window.location.pathname === "/login") return;
  const next = window.location.pathname + window.location.search;
  // External-ish redirect ra trang login (không phải nav nội bộ trong 1 route) —
  // dùng assign vì cần reset toàn app state. rules §3.7 cho phép kèm comment.
  window.location.assign(`/login?next=${encodeURIComponent(next)}&reason=${encodeURIComponent(reason)}`);
}

export interface CallOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  /** Ném ApiError 401 thay vì bounce về /login (cho caller xử lý inline). */
  noAuthRedirect?: boolean;
  /** `"session"` cho route phiên của BFF, `"origin"` cho tài nguyên cùng origin ngoài BFF; mặc định `"core"`. */
  scope?: CallScope;
}

export async function call<T = unknown>(path: string, opts: CallOptions = {}): Promise<T> {
  const { noAuthRedirect, scope = "core", ...rest } = opts;
  const method = (rest.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { ...(rest.headers as Record<string, string>) };
  headers["Accept-Language"] = locale();

  // Double-submit: giá trị lấy từ cookie CSRF (JS đọc được), BFF so với token
  // của phiên ở server. Không có phiên ⇒ không có header ⇒ BFF trả 401/403.
  // Chế độ bearer (trang nhúng) không có phiên cookie ⇒ không có gì để chống giả mạo.
  if (usesCsrf() && needsCsrf(method)) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }

  let body: BodyInit | undefined;
  if (rest.body && !(rest.body instanceof FormData) && typeof rest.body !== "string") {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(rest.body);
  } else {
    body = rest.body as BodyInit | undefined;
  }

  const base = dataBase(scope);
  const res = await transportFetch(`${base}${path}`, { ...rest, headers, body });

  if (res.status === 401) {
    // Bearer: trang nhúng không có `/login` để quay về — `transportFetch` đã báo host
    // (`onAuthFailed`), ở đây chỉ trả lỗi 401 như mọi lỗi HTTP khác.
    if (noAuthRedirect || isBearerTransport()) {
      const raw = await res.text().catch(() => "");
      throw new ApiError(401, res.statusText, raw);
    }
    redirectToLogin("expired");
    throw new ApiError(401, "Unauthorized", "");
  }
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new ApiError(res.status, res.statusText, text);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}
