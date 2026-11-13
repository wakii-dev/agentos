/** Copy of the Value Reveal and the KPI landing. Vietnamese is the source, English alongside. */
import { defineMessages } from "@/i18n";

export const REVEAL_MSG = defineMessages({
  region: { vi: "Kết quả nhiệm vụ", en: "Mission result" },
  complete: { vi: "Nhiệm vụ hoàn tất", en: "Mission complete" },
  converted: { vi: "Giá trị quy đổi", en: "Converted value" },
  /** The reporting period's value with this session's runs in it: never "today" (review of the film: $343.395 beside a day's total). */
  periodTotal: { vi: "Cộng dồn từ {from}: {value}", en: "Running total since {from}: {value}" },
  /** The clock from start to end beside the sum of the steps: what lies between them is waiting and handing over. */
  runTime: { vi: "Cả lượt {run} · các bước {work}, còn lại là chờ và bàn giao", en: "Whole run {run} · steps {work}, the rest is waiting and handing over" },
  /** The contrast the headline is read against: what it cost beside what it brought. */
  multipleLead: { vi: "Chi phí {cost} → giá trị {value}", en: "Cost {cost} → value {value}" },
  multipleTimes: { vi: "×{n}", en: "×{n}" },
  saved: { vi: "Thời gian tiết kiệm", en: "Time saved" },
  cost: { vi: "Chi phí thực hiện", en: "Cost of execution" },
  costIncurred: { vi: "Chi phí đã phát sinh", en: "Cost incurred" },
  costAi: { vi: "AI", en: "AI" },
  costInfra: { vi: "hạ tầng", en: "infrastructure" },
  steps: { vi: "Bước thành công", en: "Steps succeeded" },
  stepsOf: { vi: "{done}/{total}", en: "{done}/{total}" },
  approvedBy: { vi: "Phê duyệt bởi", en: "Approved by" },
  noApproval: { vi: "Không cần phê duyệt", en: "No approval needed" },
  evidence: { vi: "Bằng chứng công việc", en: "Evidence of work" },
  evidenceCount: { vi: "{n} bước đã chạy", en: "{n} steps ran" },
  continue: { vi: "Tiếp tục", en: "Continue" },
  stopped: { vi: "Đã dừng", en: "Stopped" },
  stoppedAt: { vi: "Dừng ở bước {i}/{n}: {step}", en: "Stopped at step {i}/{n}: {step}" },
  stoppedBy: { vi: "Người thực hiện: {name}", en: "Performed by: {name}" },
  noValue: { vi: "Không ghi nhận giá trị vì nhiệm vụ chưa hoàn thành.", en: "No value is recorded because the mission did not finish." },
  stepN: { vi: "Bước {i}", en: "Step {i}" },
  tokens: { vi: "Token", en: "Tokens" },
  duration: { vi: "Thời lượng", en: "Duration" },
  noOutput: { vi: "Chưa có kết quả ghi lại", en: "No recorded output" },
  openProfile: { vi: "Mở hồ sơ {name}", en: "Open profile of {name}" },
  scrollBack: { vi: "Xem các bước trước", en: "Show earlier steps" },
  scrollForward: { vi: "Xem các bước tiếp", en: "Show more steps" },
  statusSucceeded: { vi: "Thành công", en: "Succeeded" },
  statusFailed: { vi: "Lỗi", en: "Failed" },
  statusRunning: { vi: "Chưa xong", en: "Unfinished" },
  landing: { vi: "+{value} vừa ghi nhận", en: "+{value} just recorded" },
});
