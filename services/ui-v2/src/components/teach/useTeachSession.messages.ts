/**
 * Chữ của `useTeachSession.ts` (phiên Dạy việc: tạo phiên, chạy thử, kích hoạt) — message
 * descriptor, dịch lúc gọi qua `t()` (spec ui-i18n-en T-8). Tách file riêng để hook dưới ngân sách.
 */
import { defineMessages } from "@/lib/i18n";

export const USE_TEACH_SESSION_MSG = defineMessages({
  newWorkflow: { id: "teach.use-teach-session.new-workflow", defaultMessage: "Quy trình mới", description: "Tên gợi ý cho quy trình khi người dùng chưa mô tả gì" },
  createFailed: { id: "teach.use-teach-session.create-failed", defaultMessage: "Chưa tạo được phiên dạy việc. Thử lại sau ít phút.", description: "Lỗi tạo phiên Dạy việc" },
  readingData: { id: "teach.use-teach-session.reading-data", defaultMessage: "Đang đọc dữ liệu thật…", description: "Trạng thái khi hệ thống gọi công cụ đọc dữ liệu (không có mô tả riêng)" },
  undoFailed: { id: "teach.use-teach-session.undo-failed", defaultMessage: "Không hoàn tác được thay đổi vừa rồi.", description: "Lỗi hoàn tác" },
  sampleFailed: { id: "teach.use-teach-session.sample-failed", defaultMessage: "Không đọc được file mẫu. Kiểm tra định dạng rồi thử lại.", description: "Lỗi đọc file mẫu tải lên" },
  trialFailed: { id: "teach.use-teach-session.trial-failed", defaultMessage: "Không chạy thử được. Thử lại sau ít phút.", description: "Lỗi chạy thử quy trình" },
  draftStale: { id: "teach.use-teach-session.draft-stale", defaultMessage: "Bản nháp vừa được sửa ở nơi khác — đã nạp lại, xem lại rồi bấm kích hoạt lần nữa.", description: "Lỗi kích hoạt: bản nháp đã cũ (409), đã nạp lại" },
  activateFailed: { id: "teach.use-teach-session.activate-failed", defaultMessage: "Không kích hoạt được. Kiểm tra thông tin rồi thử lại.", description: "Lỗi kích hoạt quy trình" },
  publishFailed: { id: "teach.use-teach-session.publish-failed", defaultMessage: "Chưa phát hành được — kiểm tra kết nối của từng bước rồi thử lại.", description: "Lỗi phát hành quy trình đang bị giữ" },
  openFailed: { id: "teach.use-teach-session.open-failed", defaultMessage: "Không mở được bản nháp của phiên này.", description: "Lỗi mở bản nháp của phiên" },
});
