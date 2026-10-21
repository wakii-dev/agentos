/**
 * Guard cho session/draft ID lấy từ URL (React Router là source-of-truth cho ID).
 * Validate TRƯỚC khi render wizard / gọi API, để ID thiếu/rác không lọt xuống backend.
 *
 * Chỉ chặn rác rõ ràng — KHÔNG đoán format nội bộ của backend. ID do BFF sinh dạng
 * uuid / nanoid (chữ, số, '-', '_'); ký tự ngoài tập này (dấu chấm, '/', khoảng trắng…)
 * hoặc độ dài bất thường bị từ chối để tránh path-traversal / gọi API vô nghĩa.
 */
/**
 * Đoạn đường dẫn mà router đã dùng làm route con của `/workflows/*` (`App.tsx`):
 * `/workflows/:id/run`, `/workflows/new`, `/workflows/drafts`,
 * `/workflows/:workflowId/detail`. Một "mã phiên" trùng tên một đoạn này (vd
 * `/workflows/new/run`) là URL mơ hồ — khớp cùng lúc hai route — nên coi là rác,
 * không bao giờ gửi xuống backend (TD-0535). So khớp KHÔNG phân biệt hoa thường.
 */
const RESERVED_ROUTE_SEGMENTS: ReadonlySet<string> = new Set(["run", "detail", "new", "drafts"]);

export function isValidSessionId(id: string | undefined | null): id is string {
  if (typeof id !== "string") return false;
  if (id.length < 1 || id.length > 128) return false;
  if (RESERVED_ROUTE_SEGMENTS.has(id.toLowerCase())) return false;
  return /^[A-Za-z0-9_-]+$/.test(id);
}
