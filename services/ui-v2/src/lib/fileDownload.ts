/**
 * Lưu một tệp xuất (Excel/CSV) đã tải về qua `lib/http.ts::call` — đường tải DUY NHẤT cho các nút
 * "Xuất …" (backlog KB, báo lỗi & góp ý). `call()` trả `Blob` khi `content-type` không phải JSON nên
 * không có fetch thứ hai; header `Content-Disposition` không ra tới đây nên tên tệp được dựng lại theo
 * đúng quy ước của backend: `<prefix>-<YYYYMMDD>.<ext>` (tiếng Anh kebab-case, rules G4.1).
 * Nợ: cho `lib/http.ts` trả kèm header để chỉ còn một nguồn tên tệp.
 */

/** Tệp nhị phân đã tải về + tên tệp để lưu. */
export interface ExportFile {
  blob: Blob;
  filename: string;
}

/** `<prefix>-<YYYYMMDD>.<ext>` theo ngày của máy người dùng. */
export function datedExportFilename(prefix: string, ext: string, now: Date = new Date()): string {
  const stamp = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
  ].join("");
  return `${prefix}-${stamp}.${ext}`;
}

/**
 * Lưu tệp đã tải về. Tách khỏi client HTTP vì đây là việc của DOM — và để test khẳng định được
 * "đã xin đúng tệp" mà không cần dựng `URL.createObjectURL` trong jsdom.
 */
export function saveExportFile(file: ExportFile): void {
  const href = URL.createObjectURL(file.blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = file.filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(href);
}
