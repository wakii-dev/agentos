import { defineMessages } from "@/lib/i18n";

/** Chữ của nút + hộp thoại xem trước / tải file (issue #1727, mẫu đã lưu R-10) — gom một chỗ. */
export const PREVIEW_MSG = defineMessages({
  open: { id: "work.artifact-preview.open", defaultMessage: "Xem trước", description: "Nút mở hộp thoại xem trước một file kết quả" },
  openLabel: { id: "work.artifact-preview.open-label", defaultMessage: "Xem trước {name}", description: "Nhãn đọc màn hình của nút xem trước; {name} = tên file" },
  title: { id: "work.artifact-preview.title", defaultMessage: "Xem trước: {name}", description: "Tiêu đề hộp thoại xem trước; {name} = tên file" },
  unsupported: { id: "work.artifact-preview.unsupported", defaultMessage: "Không xem trước được loại file này — bấm Tải về để mở bằng ứng dụng trên máy.", description: "Chú thích cạnh nút Tải về khi loại file không hỗ trợ xem trước" },
  download: { id: "work.artifact-preview.download", defaultMessage: "Tải về", description: "Nút tải file trong hộp thoại xem trước" },
  close: { id: "work.artifact-preview.close", defaultMessage: "Đóng", description: "Nút đóng hộp thoại xem trước" },
  loading: { id: "work.artifact-preview.loading", defaultMessage: "Đang mở file…", description: "Đang tải và đọc file để xem trước" },
  retry: { id: "work.artifact-preview.retry", defaultMessage: "Thử lại", description: "Nút thử lại khi không mở được file xem trước" },
  errorDownload: { id: "work.artifact-preview.error-download", defaultMessage: "Không lấy được file để xem trước. Kiểm tra mạng rồi bấm Thử lại, hoặc bấm Tải về để mở trên máy.", description: "Lỗi tải file xem trước" },
  errorTooLarge: { id: "work.artifact-preview.error-too-large", defaultMessage: "File lớn hơn {limit} nên không xem trước trong trang được. Bấm Tải về để mở trên máy.", description: "File quá lớn để xem trước; {limit} = ngưỡng, ví dụ 20 MB" },
  errorUnzipTooLarge: { id: "work.artifact-preview.error-unzip-too-large", defaultMessage: "Nội dung file quá lớn khi giải nén nên không xem trước được. Bấm Tải về để mở trên máy.", description: "File nén (docx/xlsx) vượt ngưỡng giải nén" },
  errorInvalid: { id: "work.artifact-preview.error-invalid", defaultMessage: "File bị hỏng hoặc không đúng định dạng nên không xem trước được. Bấm Tải về để kiểm tra trên máy.", description: "File không đọc được" },
  emptyDoc: { id: "work.artifact-preview.empty-doc", defaultMessage: "File không có nội dung để hiển thị. Bấm Tải về nếu cần kiểm tra bản gốc.", description: "Tài liệu rỗng" },
  emptySheet: { id: "work.artifact-preview.empty-sheet", defaultMessage: "Trang tính này không có dữ liệu.", description: "Sheet rỗng" },
  sheetTabs: { id: "work.artifact-preview.sheet-tabs", defaultMessage: "Các trang tính", description: "Nhãn danh sách tab trang tính" },
  hiddenRows: { id: "work.artifact-preview.hidden-rows", defaultMessage: "Còn {count, number} dòng chưa hiện — tải về để xem đủ.", description: "Đã cắt bớt dòng; {count} = số dòng còn lại" },
  hiddenCols: { id: "work.artifact-preview.hidden-cols", defaultMessage: "Còn {count, number} cột chưa hiện — tải về để xem đủ.", description: "Đã cắt bớt cột; {count} = số cột còn lại" },
  hiddenSheets: { id: "work.artifact-preview.hidden-sheets", defaultMessage: "Còn {count, number} trang tính chưa hiện — tải về để xem đủ.", description: "Đã cắt bớt sheet; {count} = số sheet còn lại" },
  hiddenPages: { id: "work.artifact-preview.hidden-pages", defaultMessage: "Còn {count, number} trang chưa hiện — tải về để xem đủ.", description: "PDF cắt bớt trang; {count} = số trang còn lại" },
  pdfPage: { id: "work.artifact-preview.pdf-page", defaultMessage: "Trang {page, number} / {total, number}", description: "Nhãn một trang PDF; {page} = số trang, {total} = tổng" },
  downloadLabel: { id: "work.artifact-preview.download-label", defaultMessage: "Tải về {name}", description: "Nhãn đọc màn hình + tooltip của nút biểu tượng tải file; {name} = tên file" },
  downloadError: { id: "work.artifact-preview.download-error", defaultMessage: "Không lấy được link tải file — thử lại.", description: "Lỗi xin link tải file trong hộp thoại xem trước" },
});
