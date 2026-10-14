/**
 * Tiện ích lịch chạy cho wizard bước 4 (client-side).
 *
 * QUAN TRỌNG: workflow chưa tồn tại trước khi activate → không gọi được
 * /workflows/{id}/schedule/preview-dates. Nên "2 lần chạy kế tiếp" ở đây là DỰ KIẾN
 * tính client-side (giống prototype). Lịch THẬT do engine chốt khi activate: FE gửi
 * chuỗi ngôn ngữ tự nhiên (buildScheduleNL) + schedule_mode qua ActivateBody; engine
 * parse thành cron. Không tự tính cron ở FE.
 */
export type ScheduleFreq = "daily" | "weekly" | "monthly" | "mtd" | "wtd";

export const FREQ_LABELS: Record<ScheduleFreq, string> = {
  daily: "Mỗi ngày",
  weekly: "Mỗi tuần",
  monthly: "Mỗi tháng",
  mtd: "Lũy kế đầu tháng (mỗi ngày)",
  wtd: "Lũy kế đầu tuần (mỗi ngày)",
};

const WEEKDAYS_VI = ["Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];

/** Chuỗi mô tả lịch (tiếng Việt) để engine parse_schedule → cron. mtd/wtd chạy hằng ngày. */
export function buildScheduleNL(freq: ScheduleFreq, time: string): string {
  const t = (time || "07:00").trim();
  if (freq === "weekly") return `mỗi tuần lúc ${t}`;
  if (freq === "monthly") return `mỗi tháng lúc ${t}`;
  // daily / mtd / wtd đều chạy mỗi ngày (lũy kế là cách tổng hợp, không đổi tần suất chạy).
  return `mỗi ngày lúc ${t}`;
}

/** Prefill bộ chọn lịch từ cron 5 trường mà backend trả về. */
export function scheduleFieldsFromCron(cron?: string): { freq: ScheduleFreq; time: string } {
  const natural = (cron || "").trim().toLowerCase();
  const clock = natural.match(/(?:lúc\s+)(\d{1,2}):(\d{2})/);
  if (clock) {
    const time = `${clock[1].padStart(2, "0")}:${clock[2]}`;
    const freq: ScheduleFreq = natural.includes("mỗi tuần") ? "weekly"
      : natural.includes("mỗi tháng") ? "monthly" : "daily";
    return { freq, time };
  }
  const [minute, hour, dayOfMonth, , dayOfWeek] = (cron || "").trim().split(/\s+/);
  const validClock = /^\d+$/.test(minute || "") && /^\d+$/.test(hour || "");
  const time = validClock
    ? `${String(Number(hour)).padStart(2, "0")}:${String(Number(minute)).padStart(2, "0")}`
    : "07:00";
  if (dayOfWeek && dayOfWeek !== "*") return { freq: "weekly", time };
  if (dayOfMonth && dayOfMonth !== "*") return { freq: "monthly", time };
  return { freq: "daily", time };
}

/** Describe the schedule returned by the activated workflow, not unsaved form state. */
export function activatedScheduleSummary(
  schedule: { mode: string; enabled: boolean; cron_expression: string; timezone: string } | null,
  activationMode: "manual" | "auto",
): string {
  if (activationMode === "manual") return "Chạy thủ công — bạn tự bấm chạy khi cần.";
  if (!schedule || !schedule.enabled) return "Chưa tải được lịch tự động đã kích hoạt.";
  const cron = schedule.cron_expression.trim();
  const [minute, hour, day, month, weekday] = cron.split(/\s+/);
  let description = `Theo lịch ${cron}`;
  if (/^\d+$/.test(minute ?? "") && /^\d+$/.test(hour ?? "") && month === "*") {
    const time = `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}`;
    if (day === "*" && weekday === "*") description = `Mỗi ngày lúc ${time}`;
    else if (day === "*" && weekday === "1") description = `Mỗi thứ Hai lúc ${time}`;
    else if (day === "1" && weekday === "*") description = `Ngày 1 hằng tháng lúc ${time}`;
  }
  return `${description}, múi giờ ${schedule.timezone}.`;
}

function fmt(dt: Date, time: string): string {
  const dd = String(dt.getDate()).padStart(2, "0");
  const mo = String(dt.getMonth() + 1).padStart(2, "0");
  return `${WEEKDAYS_VI[dt.getDay()]}, ${dd}/${mo}/${dt.getFullYear()} lúc ${time}`;
}

/** 2 lần chạy kế tiếp (DỰ KIẾN) — tính client-side để user xem trước, không phải nguồn chân lý. */
export function nextRunsPreview(freq: ScheduleFreq, time: string, count = 2): string[] {
  const [hh, mm] = (time || "07:00").split(":").map((x) => Number(x));
  const now = new Date();
  const base = new Date(now.getFullYear(), now.getMonth(), now.getDate(), hh || 0, mm || 0);
  const runs: Date[] = [];

  if (freq === "weekly") {
    const w = new Date(base);
    w.setDate(w.getDate() + ((8 - w.getDay()) % 7));
    if (w <= now) w.setDate(w.getDate() + 7);
    for (let i = 0; i < count; i++) {
      runs.push(new Date(w));
      w.setDate(w.getDate() + 7);
    }
  } else if (freq === "monthly") {
    const first = new Date(now.getFullYear(), now.getMonth(), 1, hh || 0, mm || 0);
    const offset = first <= now ? 1 : 0;
    for (let i = 0; i < count; i++) {
      runs.push(new Date(now.getFullYear(), now.getMonth() + offset + i, 1, hh || 0, mm || 0));
    }
  } else {
    const d = new Date(base);
    if (d <= now) d.setDate(d.getDate() + 1);
    for (let i = 0; i < count; i++) {
      runs.push(new Date(d));
      d.setDate(d.getDate() + 1);
    }
  }
  return runs.map((r) => fmt(r, time || "07:00"));
}
