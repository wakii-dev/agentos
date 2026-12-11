import type { QueryClient } from "@tanstack/react-query";

/**
 * Những gì một lần nạp văn bản xong làm cũ đi (TD-0288): danh sách văn bản, FAQ tự
 * sinh từ văn bản đó và nhật ký cổng xuất bản ghi quyết định cho FAQ ấy. Chỉ làm mới
 * `["kb","documents"]` thì tab FAQ vẫn hiện bản cũ tới khi tải lại trang.
 */
export const KB_INGEST_STALE_KEYS = [
  ["kb", "documents"], ["kb", "faq"], ["kb", "gate-log"],
  // v2 R-48: chip "Cần xử lý" của tab Văn bản đọc `/kb/warnings` — văn bản mới đổi số đó.
  ["kb", "warnings"],
  // #3123: badge tab Văn bản + chip "Chờ duyệt OCR" đọc `/kb/worklist/counts`.
  ["kb", "worklist"],
] as const;

export function refreshAfterIngest(qc: QueryClient): void {
  for (const queryKey of KB_INGEST_STALE_KEYS) qc.invalidateQueries({ queryKey: [...queryKey] });
}
