/**
 * Chữ của `teachDraftModel.ts` (bản nháp Dạy việc: loại bước, hệ thống, chạy thử, cổng kích
 * hoạt) — message descriptor, dịch lúc gọi qua `t()` (spec ui-i18n-en T-8). Tách file riêng
 * để mô hình không vượt ngân sách kích thước.
 */
import { defineMessages } from "@/lib/i18n";

export const KIND_MSG = defineMessages({
  fetch: { id: "teach.draft-model.kind.fetch", defaultMessage: "Lấy dữ liệu", description: "Loại bước (loại kỹ năng fetch): lấy dữ liệu" },
  upload: { id: "teach.draft-model.kind.upload", defaultMessage: "Nhận file", description: "Loại bước: nhận file người dùng tải lên" },
  api: { id: "teach.draft-model.kind.api", defaultMessage: "Gọi hệ thống", description: "Loại bước: gọi hệ thống khác" },
  transform: { id: "teach.draft-model.kind.transform", defaultMessage: "Xử lý dữ liệu", description: "Loại bước: xử lý dữ liệu" },
  reconcile: { id: "teach.draft-model.kind.reconcile", defaultMessage: "Đối soát", description: "Loại bước: đối soát" },
  report: { id: "teach.draft-model.kind.report", defaultMessage: "Lập báo cáo", description: "Loại bước: lập báo cáo" },
  approval: { id: "teach.draft-model.kind.approval", defaultMessage: "Chờ duyệt", description: "Loại bước: chờ người duyệt" },
  notify: { id: "teach.draft-model.kind.notify", defaultMessage: "Thông báo", description: "Loại bước: gửi thông báo" },
  write: { id: "teach.draft-model.kind.write", defaultMessage: "Ghi vào hệ thống", description: "Loại bước: ghi vào hệ thống (db_insert, action)" },
  map: { id: "teach.draft-model.kind.map", defaultMessage: "Chạy lặp", description: "Loại bước: chạy lặp theo danh sách" },
  other: { id: "teach.draft-model.kind.other", defaultMessage: "Việc khác", description: "Loại bước chưa biết / không có" },
});

export const DRAFT_MSG = defineMessages({
  effectsRead: { id: "teach.draft-model.system.read", defaultMessage: "Chỉ đọc", description: "Công cụ hệ thống của bước chỉ đọc dữ liệu" },
  effectsWrite: { id: "teach.draft-model.system.write", defaultMessage: "Ghi — cần duyệt trước", description: "Công cụ hệ thống của bước ghi dữ liệu, cần duyệt" },
  mapName: { id: "teach.draft-model.map.name", defaultMessage: "Lặp theo danh sách", description: "Tên mặc định của bước lặp" },
  mapMission: { id: "teach.draft-model.map.mission", defaultMessage: "Chạy bước bên trong một lần cho mỗi dòng của danh sách tham số.", description: "Nhiệm vụ của bước lặp" },
  trialDone: { id: "teach.draft-model.trial.done", defaultMessage: "Đã chạy thử", description: "Nhãn chạy thử khi trạng thái lạ" },
  deviceStepFallback: { id: "teach.draft-model.device.step-fallback", defaultMessage: "làm trên máy", description: "Tên thay thế cho bước làm trên máy chưa có tên (chèn vào câu)" },
  deviceStale: { id: "teach.draft-model.device.stale", defaultMessage: "Bước “{name}” đã đổi sau lần chạy thử — bấm “Chạy thử bước này” rồi chạy thử lại quy trình.", description: "Lý do chưa kích hoạt: bước trên máy đổi sau lần chạy thử" },
  deviceUntested: { id: "teach.draft-model.device.untested", defaultMessage: "Bước “{name}” chưa chạy thử — bấm “Chạy thử bước này” trên máy, rồi chạy thử lại quy trình.", description: "Lý do chưa kích hoạt: bước trên máy chưa chạy thử" },
  noDraft: { id: "teach.draft-model.ready.no-draft", defaultMessage: "Hãy mô tả việc cần làm để bắt đầu.", description: "Lý do chưa kích hoạt: chưa có bản nháp" },
  noSteps: { id: "teach.draft-model.ready.no-steps", defaultMessage: "Chưa có bước nào — hãy mô tả thêm để hệ thống dựng các bước.", description: "Lý do chưa kích hoạt: chưa có bước" },
  waiting: { id: "teach.draft-model.ready.waiting", defaultMessage: "Còn {waiting} bước đang chờ bạn trả lời — trả lời câu hỏi trong hội thoại rồi mới kích hoạt được.", description: "Lý do chưa kích hoạt: còn bước đang chờ; {waiting} = số bước" },
  held: { id: "teach.draft-model.ready.held", defaultMessage: "Còn {held} câu hỏi về quy tắc chưa trả lời.", description: "Lý do chưa kích hoạt: còn câu hỏi quy tắc; {held} = số câu" },
  noTrial: { id: "teach.draft-model.ready.no-trial", defaultMessage: "Hãy chạy thử một lần trước khi kích hoạt.", description: "Lý do chưa kích hoạt: chưa chạy thử" },
  trialStale: { id: "teach.draft-model.ready.trial-stale", defaultMessage: "Bản nháp vừa thay đổi — hãy chạy thử lại.", description: "Lý do chưa kích hoạt: bản nháp đổi sau chạy thử" },
  trialUnreadable: { id: "teach.draft-model.ready.trial-unreadable", defaultMessage: "Chưa đọc được kết quả lần chạy thử gần nhất — hãy chạy thử lại.", description: "Lý do chưa kích hoạt: trạng thái chạy thử lạ" },
  realPassRequired: { id: "teach.draft-model.ready.real-pass-required", defaultMessage: "Cần một lần chạy thử THẬT đạt yêu cầu trước khi kích hoạt.", description: "Lý do chưa kích hoạt: cổng xuất bản đòi chạy thử thật" },
  simulated: { id: "teach.draft-model.ready.simulated", defaultMessage: "Chạy thử còn bước mô phỏng (chưa dùng dữ liệu thật) — kích hoạt được, kết quả thật có khi quy trình chạy.", description: "Ghi chú khi kích hoạt được nhưng chạy thử còn mô phỏng" },
});

export const TRIAL_MSG = defineMessages({
  pass: { id: "teach.draft-model.trial.pass", defaultMessage: "Chạy thử đạt", description: "Kết quả chạy thử quy trình: đạt" },
  error: { id: "teach.draft-model.trial.error", defaultMessage: "Chạy thử có bước lỗi", description: "Kết quả chạy thử: có bước lỗi" },
  simulated: { id: "teach.draft-model.trial.simulated", defaultMessage: "Chạy thử chưa dùng dữ liệu thật", description: "Kết quả chạy thử: còn mô phỏng" },
  partial: { id: "teach.draft-model.trial.partial", defaultMessage: "Chạy thử chưa trọn vẹn", description: "Kết quả chạy thử: chưa trọn vẹn" },
  not_ready: { id: "teach.draft-model.trial.not-ready", defaultMessage: "Chưa đủ điều kiện chạy thử", description: "Kết quả chạy thử: chưa đủ điều kiện" },
});

export const ROW_STATUS_MSG = defineMessages({
  pass: { id: "teach.draft-model.row.pass", defaultMessage: "Đạt", description: "Trạng thái một bước trong chạy thử: đạt" },
  error: { id: "teach.draft-model.row.error", defaultMessage: "Lỗi", description: "Trạng thái bước chạy thử: lỗi" },
  warning: { id: "teach.draft-model.row.warning", defaultMessage: "Cảnh báo", description: "Trạng thái bước chạy thử: cảnh báo" },
  skipped: { id: "teach.draft-model.row.skipped", defaultMessage: "Chưa chạy", description: "Trạng thái bước chạy thử: bị bỏ qua" },
  simulated: { id: "teach.draft-model.row.simulated", defaultMessage: "Chưa dùng dữ liệu thật", description: "Trạng thái bước chạy thử: mô phỏng" },
  unknown: { id: "teach.draft-model.row.unknown", defaultMessage: "Chưa rõ", description: "Trạng thái bước chạy thử: chưa rõ" },
});

export const TRIAL_BLOCK_MSG = defineMessages({
  not_ready: { id: "teach.draft-model.block.not-ready", defaultMessage: "Lần chạy thử gần nhất báo chưa đủ điều kiện — xem chi tiết bên dưới.", description: "Lý do chưa kích hoạt: chạy thử chưa đủ điều kiện" },
  error: { id: "teach.draft-model.block.error", defaultMessage: "Lần chạy thử gần nhất có bước lỗi — sửa rồi chạy lại.", description: "Lý do chưa kích hoạt: chạy thử có bước lỗi" },
  partial: { id: "teach.draft-model.block.partial", defaultMessage: "Lần chạy thử gần nhất có bước chưa chạy được — xem chi tiết bên dưới.", description: "Lý do chưa kích hoạt: chạy thử chưa trọn vẹn" },
});
