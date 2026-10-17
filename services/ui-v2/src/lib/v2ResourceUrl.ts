import { BASE } from "@/lib/http";
import { buildWsUrl } from "@/lib/runtimeConfig";

/** Only BFF-relative resource paths may reach browser network APIs. */
export function requireV2Path(value: string): string {
  const rawPath = value.split("?", 1)[0];
  const canonical = new URL(value, "https://portal.invalid");
  if (!value.startsWith("/v2/") || canonical.origin !== "https://portal.invalid"
    || canonical.pathname !== rawPath || value.includes("\\") || value.includes("#")
    || /%(?:25|2e|2f|5c)/i.test(rawPath) || /[\r\n]/.test(value)) {
    throw new Error("Invalid Portal v2 resource URL");
  }
  return value;
}

export function v2WebSocketUrl(value: string): string {
  // WS **không** đi qua BFF: proxy `/api/*` chỉ nói HTTP và tước header
  // `upgrade` (services/bff/src/proxy.ts::STRIPPED_REQUEST_HEADERS). Đường WS
  // vẫn tới core trực tiếp và xác thực bằng **ticket ngắn hạn**, không bằng
  // token trong URL (ADR-0068 §6 / IR-2).
  return buildWsUrl(requireV2Path(value));
}

/**
 * Link tải một artifact `/v2/...` — đi qua **BFF** (`/bff/api/...`).
 *
 * Trước T-36 link này trỏ thẳng core (`/api/...`) kèm `?t=<bearer>` lấy từ
 * `localStorage`. ADR-0068 bỏ token khỏi trình duyệt, nên `authToken()` trả
 * `null` ⇒ URL mất luôn `?t=` và core trả **401 `missing bearer token`** (đo
 * thật qua ingress, review Pass 5): hai nút tải ("Tải kết quả" ở
 * `FullValidatePanel`, link file ở `RecordingReview`) hỏng im lặng.
 *
 * Chữa ở **đúng tầng**: dùng chung base dữ liệu của `lib/http` — cookie phiên
 * `HttpOnly` được gửi kèm vì cùng origin, và BFF gắn Bearer ở phía server. Tải
 * là `GET` (safe method) nên không cần header CSRF, tức một `<a href>` click
 * được như cũ. KHÔNG còn tham số token: một tham số luôn `null` chỉ là cái bẫy
 * cho người đọc sau.
 */
export function v2DownloadUrl(value: string): string {
  return `${BASE}${requireV2Path(value)}`;
}

export function safeV2DownloadUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    return v2DownloadUrl(value);
  } catch {
    return null;
  }
}
