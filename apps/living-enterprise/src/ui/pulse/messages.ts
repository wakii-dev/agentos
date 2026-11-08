/** Copy of the heartbeat HUD (spec R-23). Plain words for an executive: no jargon. */
import { defineMessages } from "@/i18n";

export const PULSE = defineMessages({
  region: { vi: "Nhịp làm việc của công ty", en: "The company's work rhythm" },
  title: { vi: "Nhịp làm việc", en: "Work rhythm" },
  healthy: { vi: "Khoẻ", en: "Healthy" },
  slow: { vi: "Chậm", en: "Slow" },
  abnormal: { vi: "Bất thường", en: "Unusual" },
  resting: { vi: "Đang nghỉ", en: "Resting" },
  unknown: { vi: "Chưa đủ dữ liệu", en: "Not enough data" },
  // Under the status: what it means, in a sentence (the tooltip and the screen-reader text).
  healthyHint: { vi: "Công việc xong đều đặn.", en: "Work is getting done steadily." },
  slowHint: { vi: "Làm chậm hơn nửa so với thường lệ.", en: "Working at less than half the usual pace." },
  abnormalHint: { vi: "Việc đang chạy mà lâu không xong, hoặc lỗi tăng.", en: "Work is running but not finishing, or errors are rising." },
  restingHint: { vi: "Không có việc nào đang chạy.", en: "Nothing is running." },
  unknownHint: { vi: "Cần ít nhất 30 phút số liệu và kết nối trực tiếp. Không đoán thay.", en: "Needs at least 30 minutes of history and a live connection. Nothing is guessed." },
  perMinute: { vi: "{n} việc/phút", en: "{n} jobs/min" },
  na: { vi: "Chưa có số", en: "No figure yet" },
  company: { vi: "Cả công ty", en: "Whole company" },
  team: { vi: "Đội {name}", en: "Team: {name}" },
  department: { vi: "Khối {name}", en: "{name}" },
});
