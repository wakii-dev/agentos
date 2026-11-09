/** Copy of the intro overlay (vi + en). Few and short: the tour's captions sit in the letterbox bar, never over the picture. */
import { defineMessages } from "@/i18n";

export const INTRO_MSG = defineMessages({
  overlay: { vi: "Đoạn mở đầu", en: "Intro sequence" },
  skip: { vi: "Bỏ qua intro", en: "Skip intro" },
  entry: { vi: "Bước vào văn phòng số", en: "Step into the digital office" },
  glide: { vi: "Người và nhân viên số cùng làm việc", en: "People and digital workers, side by side" },
  arrival: { vi: "Việc mới đến: {title}", en: "New work arrives: {title}" },
  approval: { vi: "{role} duyệt, công việc đi tiếp", en: "{role} approves, the work moves on" },
  approvalAnyone: { vi: "Người phụ trách duyệt, công việc đi tiếp", en: "A person approves, the work moves on" },
  resultValue: { vi: "Hoàn tất · {value} giá trị tạo ra", en: "Done · {value} of value created" },
  resultSteps: { vi: "Kết thúc · {done}/{total} bước hoàn tất", en: "Finished · {done} of {total} steps done" },
});
