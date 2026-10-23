/**
 * Lịch chạy có cấu trúc cho bước "Chạy khi nào" (spec cowork-teach-activate-wizard).
 *
 * Thuần — không I/O, test được. Dựng `TeachScheduleSpec` từ lựa chọn của người dùng
 * (tần suất + thứ/ngày + giờ) và câu xem trước tiếng Việt; host build cron
 * deterministic từ spec này (không đoán từ chữ).
 */
/** Structured schedule choice sent to activate (cowork-teach-activate-wizard).
 * Owned here; `ipc.ts` re-imports it for the `teachActivate` param. */
export type TeachScheduleSpec = {
  readonly freq: Freq;
  readonly time: string;
  readonly dayOfWeek?: number;
  readonly dayOfMonth?: number | "first" | "last";
};

export type Freq = "daily" | "weekly" | "monthly";
export type DayOfMonthChoice = number | "first" | "last";

/** Chế độ chạy người dùng chọn ở bước 3. */
export type RunMode = "manual" | "auto";

/** Trạng thái lựa chọn lịch (do stepper giữ). */
export type ScheduleChoice = {
  readonly mode: RunMode;
  readonly freq: Freq;
  readonly time: string; // "HH:MM"
  readonly dayOfWeek: number; // 0=CN … 6=Thứ Bảy (cho weekly)
  readonly dayOfMonth: DayOfMonthChoice; // cho monthly
};

export const DEFAULT_SCHEDULE_CHOICE: ScheduleChoice = {
  mode: "manual",
  freq: "daily",
  time: "08:00",
  dayOfWeek: 1, // Thứ Hai
  dayOfMonth: 1,
};

/** Nhãn thứ trong tuần (0=CN … 6=Thứ Bảy, khớp `_DAYS` của BE). */
export const WEEKDAY_LABELS: readonly string[] = [
  "Chủ Nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy",
];

export const FREQ_LABELS: Record<Freq, string> = {
  daily: "Mỗi ngày",
  weekly: "Mỗi tuần",
  monthly: "Mỗi tháng",
};

/** `HH:MM` hợp lệ? */
export function isValidTime(time: string): boolean {
  const m = /^(\d{1,2}):(\d{2})$/.exec(time.trim());
  if (!m) return false;
  const h = Number(m[1]);
  const mi = Number(m[2]);
  return h >= 0 && h <= 23 && mi >= 0 && mi <= 59;
}

/**
 * `TeachScheduleSpec` để gửi host — hoặc `undefined` khi chạy thủ công (không
 * có lịch) hoặc lựa chọn chưa hợp lệ (stepper chặn start trước khi tới đây).
 */
export function toScheduleSpec(c: ScheduleChoice): TeachScheduleSpec | undefined {
  if (c.mode !== "auto" || !isValidTime(c.time)) return undefined;
  if (c.freq === "daily") return { freq: "daily", time: c.time };
  if (c.freq === "weekly") return { freq: "weekly", time: c.time, dayOfWeek: c.dayOfWeek };
  return { freq: "monthly", time: c.time, dayOfMonth: c.dayOfMonth };
}

/** Câu xem trước tiếng Việt cho lựa chọn hiện tại (hiện cạnh bước 3). */
export function describeSchedule(c: ScheduleChoice): string {
  if (c.mode === "manual") return "Chỉ chạy khi anh chị bấm gọi.";
  if (!isValidTime(c.time)) return "Hãy chọn giờ chạy.";
  const at = `lúc ${c.time}`;
  if (c.freq === "daily") return `Tự động mỗi ngày ${at}.`;
  if (c.freq === "weekly") return `Tự động mỗi tuần vào ${WEEKDAY_LABELS[c.dayOfWeek]} ${at}.`;
  const dom =
    c.dayOfMonth === "first" ? "đầu tháng" :
    c.dayOfMonth === "last" ? "cuối tháng" :
    `ngày ${c.dayOfMonth}`;
  return `Tự động mỗi tháng vào ${dom} ${at}.`;
}

/** Bước 3 đã chọn xong chưa (để mở bước kích hoạt). */
export function scheduleChosen(c: ScheduleChoice): boolean {
  return c.mode === "manual" || isValidTime(c.time);
}
