/**
 * Xem trước file kết quả (issue #1727) — loại file nào xem được và các giới hạn cứng.
 *
 * Một chỗ quyết định: nút "Xem trước", hộp thoại và bộ đọc đều dùng `previewKind` + các hằng
 * này, nên không bề mặt nào tự đoán loại file hay tự đặt ngưỡng riêng.
 */

export type PreviewKind = "pdf" | "docx" | "xlsx" | "csv" | "image";

/**
 * Ảnh raster xem được (spec run-form-inputs-image-preview R-4) — loại MIME của `<img>`. SVG cố ý
 * KHÔNG có (có thể chứa mã chạy được).
 */
export const IMAGE_MIME_BY_EXTENSION: Readonly<Record<string, string>> = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
};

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
  png: "image",
  jpg: "image",
  jpeg: "image",
  webp: "image",
};

const BY_CONTENT_TYPE: Record<string, PreviewKind> = {
  "application/pdf": "pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
  "text/csv": "csv",
  "image/png": "image",
  "image/jpeg": "image",
  "image/webp": "image",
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

/**
 * Loại MIME của ảnh để dựng `<img>`: Content-Type khai báo khi là ảnh hỗ trợ, không thì theo đuôi
 * tên file. Không xác định được ⇒ `null` (bộ đọc báo `invalid_file`).
 */
export function imageMime(name: string | null | undefined, contentType?: string | null): string | null {
  const type = (contentType ?? "").split(";")[0].trim().toLowerCase();
  if (Object.values(IMAGE_MIME_BY_EXTENSION).includes(type)) return type;
  const ext = /\.([A-Za-z0-9]+)$/.exec((name ?? "").trim())?.[1]?.toLowerCase() ?? "";
  return Object.prototype.hasOwnProperty.call(IMAGE_MIME_BY_EXTENSION, ext) ? IMAGE_MIME_BY_EXTENSION[ext] : null;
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
