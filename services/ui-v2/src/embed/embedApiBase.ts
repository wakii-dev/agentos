/**
 * Kiểm gốc API của trang chat nhúng trước khi cài vào `authTransport`.
 *
 * Token của người dùng sẽ được gửi tới ĐÚNG địa chỉ này, nên giá trị chỉ được đến từ cấu hình
 * triển khai (`lib/runtimeConfig.ts::getEmbedApiBase`) và phải qua phép kiểm: một địa chỉ lạ
 * (http, userinfo, query) bị từ chối thay vì "sửa cho đúng". Hàm thuần, không đọc `window`.
 */

/**
 * Gốc API của trang nhúng từ cấu hình triển khai.
 *
 *   • `configured` có giá trị ⇒ BẮT BUỘC hợp lệ (`safeEmbedApiBase`); sai thì `null` (báo lỗi cấu hình),
 *     KHÔNG lùi về mặc định — một địa chỉ relay gõ sai phải lộ ra, không được âm thầm đổi đích gửi token.
 *   • `configured` trống ⇒ dùng API cùng origin của chính portal (`portalApiBase`, mặc định `/api`),
 *     CHỈ khi nó là đường dẫn tương đối. Token khi đó không rời origin của trang đang chạy, nên không
 *     có đường rò; và deploy chỉ đổi image (CI `deploy-eks` không chạy helm) vẫn dùng được trang này.
 *     Cấu hình `apiBase` tuyệt đối (tách domain) KHÔNG được dùng làm mặc định: gửi token sang domain khác
 *     phải là quyết định tường minh qua `embedApiBase`.
 */
export function resolveEmbedApiBase(configured: string, portalApiBase: string): string | null {
  if (configured.trim()) return safeEmbedApiBase(configured);
  const fallback = portalApiBase.trim();
  return fallback.startsWith("/") ? safeEmbedApiBase(fallback) : null;
}

/** Gốc API đã chuẩn hoá (không `/` cuối), hoặc `null` khi không an toàn / không hợp lệ. */
export function safeEmbedApiBase(raw: string | undefined | null): string | null {
  const value = (raw ?? "").trim();
  if (!value) return null;
  // Ký tự điều khiển và backslash: trình duyệt coi `\` như `/` (`/\evil.example` = `//evil.example`).
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x20 || code === 0x7f || code === 0x5c) return null;
  }
  const trimmed = value.replace(/\/+$/, "");

  // Đường dẫn cùng origin (`/embed-api`): không phải `//host` (protocol-relative = origin khác).
  if (trimmed.startsWith("/")) {
    if (trimmed.startsWith("//") || trimmed.includes("?") || trimmed.includes("#")) return null;
    return trimmed;
  }

  let url: URL;
  try {
    url = new URL(trimmed);
  } catch {
    return null;
  }
  if (url.username || url.password || url.search || url.hash) return null;
  const loopback = url.hostname === "localhost" || url.hostname === "127.0.0.1";
  if (url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) return null;
  return `${url.origin}${url.pathname.replace(/\/+$/, "")}`;
}
