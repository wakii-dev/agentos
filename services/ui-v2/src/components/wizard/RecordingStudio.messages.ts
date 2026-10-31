/** Chữ của `RecordingStudio.tsx` — tách ra để component giữ dưới 300 LOC (guardrail). */
import { defineMessages } from "@/lib/i18n";

export const RECORDING_STUDIO_MSG = defineMessages({
  invalidUrl: { id: "teach.recording-studio.invalid-url", defaultMessage: "URL cổng không hợp lệ. Nhập dạng https://ten-cong.vn/login.", description: "Lỗi bắt đầu ghi: URL sai dạng" },
  forbidden: { id: "teach.recording-studio.forbidden", defaultMessage: "Bạn không có quyền ghi thao tác (recording.manage) cho kỹ năng này.", description: "Lỗi bắt đầu ghi: thiếu quyền recording.manage" },
  navFailed: { id: "teach.recording-studio.nav-failed", defaultMessage: "Không mở được trang cổng — kiểm tra lại URL rồi thử lại.", description: "Lỗi bắt đầu ghi: không mở được trang" },
  generic: { id: "teach.recording-studio.generic", defaultMessage: "Không bắt đầu ghi được. Vui lòng thử lại.", description: "Lỗi bắt đầu ghi chung" },
  recording: { id: "teach.recording-studio.status-recording", defaultMessage: "Đang ghi…", description: "Trạng thái luồng: đang ghi" },
  connecting: { id: "teach.recording-studio.status-connecting", defaultMessage: "Đang kết nối…", description: "Trạng thái luồng: đang kết nối" },
  stopped: { id: "teach.recording-studio.status-stopped", defaultMessage: "Đã dừng", description: "Trạng thái luồng: đã dừng" },
  title: { id: "teach.recording-studio.title", defaultMessage: "Dạy portal (ghi thao tác)", description: "Tiêu đề màn ghi thao tác trên cổng" },
  desc: { id: "teach.recording-studio.desc", defaultMessage: "Mở cổng web và ghi lại thao tác của bạn để nhân viên số học cách lấy dữ liệu.", description: "Mô tả màn ghi thao tác" },
  back: { id: "teach.recording-studio.back", defaultMessage: "← Quay lại", description: "Nút quay lại (hủy bản ghi dở)" },
  canvasAria: { id: "teach.recording-studio.canvas-aria", defaultMessage: "Khung ghi thao tác trên cổng — dùng chuột và bàn phím để tương tác", description: "aria-label khung trình duyệt ghi thao tác" },
  opening: { id: "teach.recording-studio.opening", defaultMessage: "Đang mở trình duyệt ghi hình…", description: "Đang mở trình duyệt ghi" },
  lostTitle: { id: "teach.recording-studio.lost-title", defaultMessage: "Phiên ghi hình đã mất", description: "Tiêu đề khi phiên ghi mất do khởi động lại" },
  lostDesc: { id: "teach.recording-studio.lost-desc", defaultMessage: "Hệ thống vừa khởi động lại nên phiên ghi trước không còn. Vui lòng ghi lại.", description: "Giải thích phiên ghi mất" },
  reRecord: { id: "teach.recording-studio.re-record", defaultMessage: "Ghi lại", description: "Nút ghi lại từ đầu" },
  discard: { id: "teach.recording-studio.discard", defaultMessage: "Hủy", description: "Nút hủy bản ghi" },
});
