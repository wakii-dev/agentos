/**
 * Guard cho session/draft ID lấy từ URL (React Router là source-of-truth cho ID).
 * Validate TRƯỚC khi render wizard / gọi API, để ID thiếu/rác không lọt xuống backend.
 *
 * Chỉ chặn rác rõ ràng — KHÔNG đoán format nội bộ của backend. ID do BFF sinh dạng
 * uuid / nanoid (chữ, số, '-', '_'); ký tự ngoài tập này (dấu chấm, '/', khoảng trắng…)
 * hoặc độ dài bất thường bị từ chối để tránh path-traversal / gọi API vô nghĩa.
 */
export function isValidSessionId(id: string | undefined | null): id is string {
  if (typeof id !== "string") return false;
  if (id.length < 1 || id.length > 128) return false;
  return /^[A-Za-z0-9_-]+$/.test(id);
}
