/**
 * Xem trước file kết quả (issue #1727) — loại file nào xem được và các giới hạn cứng.
 *
 * Một chỗ quyết định: nút "Xem trước", hộp thoại và bộ đọc đều dùng `previewKind` + các hằng
 * này, nên không bề mặt nào tự đoán loại file hay tự đặt ngưỡng riêng.
 */

export type PreviewKind = "pdf" | "docx" | "xlsx" | "csv";

/** Quá ngưỡng này (byte) ⇒ không tải về để xem trước, chỉ tải về máy. */
export const MAX_PREVIEW_BYTES = 20 * 1024 * 1024;
/** Tổng dung lượng giải nén tối đa của file nén zip (docx/xlsx) — chặn zip-bomb. */
export const MAX_UNZIPPED_BYTES = 200 * 1024 * 1024;
/** Số dòng / cột tối đa mỗi sheet hiện trên màn hình; phần còn lại báo "tải về để xem đủ". */
export const MAX_PREVIEW_ROWS = 500;
export const MAX_PREVIEW_COLS = 50;
/** Số sheet tối đa hiện thành tab. */
export const MAX_PREVIEW_SHEETS = 20;

const BY_EXTENSION: Record<string, PreviewKind> = {
  pdf: "pdf",
  docx: "docx",
  xlsx: "xlsx",
  csv: "csv",
};

const BY_CONTENT_TYPE: Record<string, PreviewKind> = {
  "application/pdf": "pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
  "text/csv": "csv",
};

/**
 * Loại xem trước của một file: đuôi tên file quyết định (rõ ràng nhất với người dùng); đuôi lạ
 * (.doc/.xls cũ, .zip …) ⇒ `null`. Chỉ khi tên KHÔNG có đuôi mới dùng Content-Type.
 */
export function previewKind(name: string | null | undefined, contentType?: string | null): PreviewKind | null {
  const ext = /\.([A-Za-z0-9]+)$/.exec((name ?? "").trim())?.[1]?.toLowerCase();
  if (ext) return Object.prototype.hasOwnProperty.call(BY_EXTENSION, ext) ? BY_EXTENSION[ext] : null;
  const type = (contentType ?? "").split(";")[0].trim().toLowerCase();
  return Object.prototype.hasOwnProperty.call(BY_CONTENT_TYPE, type) ? BY_CONTENT_TYPE[type] : null;
}

/** Lỗi có mã để hộp thoại chọn lời hướng dẫn (không so chuỗi thông báo). */
export type PreviewErrorCode = "too_large" | "unzip_too_large" | "invalid_file" | "download_failed";

export class PreviewError extends Error {
  readonly code: PreviewErrorCode;
  constructor(code: PreviewErrorCode, message?: string) {
    super(message ?? code);
    this.name = "PreviewError";
    this.code = code;
  }
}
