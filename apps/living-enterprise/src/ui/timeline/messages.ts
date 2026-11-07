/** Copy for the bottom timeline and the event describer (vi source, en overlay). */
import { defineMessages } from "@/i18n";

export const EVENT_MSG = defineMessages({
  missionStarted: { vi: "Nhiệm vụ bắt đầu", en: "Mission started" },
  stepStarted: { vi: "{worker} bắt đầu: {step}", en: "{worker} started: {step}" },
  handoff: { vi: "{from} chuyển cho {to}: {label}", en: "{from} handed off to {to}: {label}" },
  tokens: { vi: "{worker} dùng {tokens} token ({model}, {latency})", en: "{worker} used {tokens} tokens ({model}, {latency})" },
  output: { vi: "{worker} · {text}", en: "{worker} · {text}" },
  approvalRequested: { vi: "{worker} xin phê duyệt: {title} (rủi ro {risk})", en: "{worker} requested approval: {title} (risk {risk})" },
  approved: { vi: "{by} đã duyệt: {step}", en: "{by} approved: {step}" },
  approvedNow: { vi: "Đã duyệt: {title}. Đang tiếp tục", en: "Approved: {title}. Continuing" },
  rejected: { vi: "{by} đã từ chối: {step}", en: "{by} rejected: {step}" },
  stepFailed: { vi: "{worker} gặp lỗi: {error}", en: "{worker} failed: {error}" },
  stepRetried: { vi: "{worker} thử lại: {step}", en: "{worker} retried: {step}" },
  stepCompleted: { vi: "{worker} hoàn thành: {step}", en: "{worker} completed: {step}" },
  missionCompleted: { vi: "Nhiệm vụ kết thúc · {outcome}", en: "Mission over · {outcome}" },
});

export const RISK_LABEL = defineMessages({
  low: { vi: "thấp", en: "low" },
  med: { vi: "trung bình", en: "medium" },
  high: { vi: "cao", en: "high" },
});

export const TIMELINE_MSG = defineMessages({
  bar: { vi: "Dòng thời gian thực thi", en: "Live execution timeline" },
  play: { vi: "Chạy", en: "Play" },
  pause: { vi: "Tạm dừng", en: "Pause" },
  restart: { vi: "Chạy lại từ đầu", en: "Restart" },
  reset: { vi: "Đặt lại", en: "Reset" },
  speed: { vi: "Tốc độ phát", en: "Playback speed" },
  scrubber: { vi: "Tua dòng thời gian nhiệm vụ", en: "Scrub mission timeline" },
  steps: { vi: "Các bước xử lý", en: "Processing steps" },
  activity: { vi: "Hoạt động gần nhất", en: "Latest activity" },
  stepAria: { vi: "Bước {n}: {step} · {worker} · {status}", en: "Step {n}: {step} · {worker} · {status}" },
  phaseIdle: { vi: "Sẵn sàng", en: "Ready" },
  phaseAwaiting: { vi: "Đang chờ nhiệm vụ mới", en: "Waiting for a new mission" },
  phaseRunning: { vi: "Đang chạy", en: "Running" },
  phasePaused: { vi: "Tạm dừng", en: "Paused" },
  phaseHeld: { vi: "Chờ duyệt", en: "Awaiting approval" },
  phaseFailing: { vi: "Có bước lỗi", en: "Step failed" },
  phaseCompleted: { vi: "Hoàn tất", en: "Completed" },
  phaseStopped: { vi: "Đã dừng", en: "Stopped" },
  bottleneck: { vi: "Nút thắt: {duration}", en: "Bottleneck: {duration}" },
  recovered: { vi: "Đã lỗi và thử lại {n} lần", en: "Failed and retried {n} times" },
  failed: { vi: "Lỗi tại đây", en: "Failed here" },
  autopilot: { vi: "Tự chạy trình diễn", en: "Showcase run" },
  autopilotHint: { vi: "Văn phòng đang tự chạy để trình diễn. Chạm vào điều khiển để tự điều hành.", en: "The office is running by itself as a showcase. Touch any control to take over." },
  liveOnly: { vi: "Dòng thời gian kịch bản chỉ có ở chế độ mô phỏng. Chế độ trực tiếp theo dõi trạng thái nhân viên số từ nền tảng.", en: "The scripted timeline exists in the simulation only. Live Mode follows digital worker states from the platform." },
});
