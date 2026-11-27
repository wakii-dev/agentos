/**
 * Kiểm gốc API của trang chat nhúng trước khi cài vào `authTransport`.
 *
 * Token của người dùng sẽ được gửi tới ĐÚNG địa chỉ này, nên giá trị chỉ được đến từ cấu hình
 * triển khai (`lib/runtimeConfig.ts::getEmbedApiBase`) và phải qua phép kiểm: một địa chỉ lạ
 * (http, userinfo, query) bị từ chối thay vì "sửa cho đúng". Hàm thuần, không đọc `window`.
 */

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
