/**
 * Trạng thái xác thực ở phía trình duyệt — **KHÔNG có token nào ở đây**.
 *
 * Trước T-36 file này lưu bearer trong `localStorage` dưới khoá của v2
 * (naming-ignore: khoá cũ được nhắc tên trong test để CHẶN, không phải để dùng).
 * Đó là lỗ **B-P0-5**: ui-v2 render nội dung không tin cậy (kho văn bản, sổ
 * tay, A2A, MCP), nên một lỗ XSS bất kỳ là lấy được token và dùng ngoài trình
 * duyệt tới khi hết TTL. ADR-0068 đóng lỗ đó bằng cách chuyển token sang BFF:
 * phiên web giờ là **một cookie `HttpOnly` mà JavaScript không đọc được**.
 *
 * Vì vậy module này chỉ còn hai việc:
 *   1. đọc **dấu hiệu có phiên** (cookie CSRF — JS đọc được, không phải
 *      credential) để router biết nên hiện app hay trang đăng nhập;
 *   2. đọc token CSRF để `http.ts`/`sse.ts` gắn vào header double-submit.
 *
 * Vì sao cookie CSRF làm dấu hiệu phiên: nó do BFF phát **cùng lúc** với
 * cookie phiên và bị xoá cùng lúc, nên "có cookie CSRF" ≈ "có phiên", mà
 * không cần thêm một cookie thứ ba. Nếu phiên hết hạn ở server trong khi
 * cookie còn, request kế tiếp trả 401 và `http.ts` đưa về `/login` — hỏng ra
 * ngoài, không hỏng âm thầm.
 *
 * Locale (một tuỳ chọn hiển thị, không phải bí mật) do `lib/i18n.ts` sở hữu —
 * module này chỉ đọc lại để gắn `Accept-Language` (một nguồn, spec ui-i18n-en T-1).
 */
import { currentLocale, LOCALE_KEY } from "@/lib/i18n";

/** Khoá localStorage của locale — re-export từ `lib/i18n.ts` cho caller cũ. */
export { LOCALE_KEY };

/** Tên cookie CSRF do BFF phát. Hai dạng: có/không tiền tố `__Host-`. */
const CSRF_COOKIE_NAMES = ["__Host-agentos_csrf", "agentos_csrf"] as const;

/** Header double-submit mà BFF kiểm (services/bff/src/csrf.ts::CSRF_HEADER). */
export const CSRF_HEADER = "X-CSRF-Token";

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  for (const part of document.cookie.split(";")) {
    const entry = part.trim();
    if (!entry.startsWith(`${name}=`)) continue;
    const raw = entry.slice(name.length + 1);
    try {
      return decodeURIComponent(raw);
    } catch {
      // Cookie không decode được thì trả thô — BFF so sánh byte-for-byte.
      return raw;
    }
  }
  return null;
}

/** Token CSRF của phiên hiện tại, hoặc `null` khi chưa đăng nhập. */
export function csrfToken(): string | null {
  for (const name of CSRF_COOKIE_NAMES) {
    const value = readCookie(name);
    if (value !== null && value !== "") return value;
  }
  return null;
}

/**
 * Có dấu hiệu phiên hay không. **Không** phải lớp bảo vệ — chỉ để router khỏi
 * nháy trang trắng; quyết định truy cập thật ở BFF/core.
 */
export function hasSessionHint(): boolean {
  return csrfToken() !== null;
}

/**
 * Xoá **dấu hiệu** phiên ở phía trình duyệt (cookie CSRF — không `HttpOnly`
 * nên JS hết hạn được nó).
 *
 * Vì sao cần: `api.logout()` là bất đồng bộ, còn `AppShell` điều hướng về
 * `/login` ngay. Nếu không hạ dấu hiệu **đồng bộ**, trong khoảng chờ phản hồi
 * `RequireAuth` vẫn thấy `hasSessionHint() === true` và bấm Back là lọt lại
 * vào app (rồi mới 401). Cookie phiên là `HttpOnly` ⇒ chỉ BFF xoá được, và nó
 * xoá ở nhánh idempotent của `POST /auth/logout`; đây chỉ là dấu hiệu.
 */
export function clearSessionHint(): void {
  if (typeof document === "undefined") return;
  for (const name of CSRF_COOKIE_NAMES) {
    // `Max-Age=0` + cùng `Path=/` với lúc đặt — khác path thì trình duyệt coi
    // là cookie khác và bản cũ sống tiếp.
    document.cookie = `${name}=; Path=/; Max-Age=0; SameSite=Strict`;
  }
}

/**
 * Ngôn ngữ hiển thị cho `Accept-Language` (mặc định `vi`) — đọc từ `lib/i18n.ts`,
 * nguồn DUY NHẤT; đổi bằng `setLocale()`, không ghi thẳng localStorage.
 */
export function locale(): string {
  return currentLocale();
}

/**
 * Token bearer cho trình duyệt — **không còn tồn tại** (ADR-0068 §1).
 *
 * @deprecated Giữ lại CHỈ để ba call-site cũ còn biên dịch
 * (`FullValidatePanel.tsx`, `RecordingReview.tsx`, `RecordingStudio.tsx` nhét
 * token vào URL tải file / WS). Chúng phải chuyển sang tải qua `/bff/api/*`
 * bằng cookie và dùng ticket ngắn hạn cho WS — xem INTEGRATION REQUEST IR-2
 * trong `docs/_handoff/v3-chang1-w1-bff-auth-done.md`.
 *
 * Trả `null` thay vì ném: ném sẽ làm trắng màn hình; `null` làm link tải trả
 * 401 — hỏng nhìn thấy được, không phải dữ liệu sai.
 */
export function authToken(): string | null {
  return null;
}
