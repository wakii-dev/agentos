/**
 * Tiện ích lịch chạy cho wizard bước 4 (client-side).
 *
 * QUAN TRỌNG: workflow chưa tồn tại trước khi activate → không gọi được
 * /workflows/{id}/schedule/preview-dates. Nên "2 ca làm kế tiếp" ở đây là DỰ KIẾN
 * tính client-side (giống prototype). Lịch THẬT do engine chốt khi activate: FE gửi
 * chuỗi ngôn ngữ tự nhiên (buildScheduleNL) + schedule_mode qua ActivateBody; engine
 * parse thành cron. Không tự tính cron ở FE.
 */
import { WEEKDAY_LABELS } from "@/components/wizard/schedule/scheduleModel";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

export type ScheduleFreq = "daily" | "weekly" | "monthly" | "mtd" | "wtd";

const MSG = defineMessages({
  freqDaily: { id: "teach.schedule.freq-daily", defaultMessage: "Mỗi ngày", description: "Tần suất lịch: hằng ngày" },
  freqWeekly: { id: "teach.schedule.freq-weekly", defaultMessage: "Mỗi tuần", description: "Tần suất lịch: hằng tuần" },
  freqMonthly: { id: "teach.schedule.freq-monthly", defaultMessage: "Mỗi tháng", description: "Tần suất lịch: hằng tháng" },
  freqMtd: { id: "teach.schedule.freq-mtd", defaultMessage: "Lũy kế đầu tháng (mỗi ngày)", description: "Tần suất lịch: lũy kế từ đầu tháng, chạy mỗi ngày" },
  freqWtd: { id: "teach.schedule.freq-wtd", defaultMessage: "Lũy kế đầu tuần (mỗi ngày)", description: "Tần suất lịch: lũy kế từ đầu tuần, chạy mỗi ngày" },
  manual: { id: "teach.schedule.summary-manual", defaultMessage: "Chạy thủ công — bạn tự bấm chạy khi cần.", description: "Tóm tắt lịch sau kích hoạt: chế độ thủ công" },
  notLoaded: { id: "teach.schedule.summary-not-loaded", defaultMessage: "Chưa tải được lịch tự động đã kích hoạt.", description: "Tóm tắt lịch: không đọc được lịch tự động" },
  byCron: { id: "teach.schedule.summary-by-cron", defaultMessage: "Theo lịch {cron}", description: "Mô tả lịch theo biểu thức cron thô; {cron} = biểu thức" },
  daily: { id: "teach.schedule.summary-daily", defaultMessage: "Mỗi ngày lúc {time}", description: "Mô tả lịch hằng ngày; {time} = HH:mm" },
  monday: { id: "teach.schedule.summary-monday", defaultMessage: "Mỗi thứ Hai lúc {time}", description: "Mô tả lịch thứ Hai hằng tuần; {time} = HH:mm" },
  firstOfMonth: { id: "teach.schedule.summary-first-of-month", defaultMessage: "Ngày 1 hằng tháng lúc {time}", description: "Mô tả lịch ngày 1 hằng tháng; {time} = HH:mm" },
  withTimezone: { id: "teach.schedule.summary-with-timezone", defaultMessage: "{description}, múi giờ {timezone}.", description: "Câu tóm tắt lịch kèm múi giờ IANA" },
  nextRun: { id: "teach.schedule.next-run", defaultMessage: "{weekday}, {date} lúc {time}", description: "Một ca làm dự kiến; {date} = dd/mm/yyyy, {time} = HH:mm" },
});

export const FREQ_LABELS: Record<ScheduleFreq, MessageDescriptor> = {
  daily: MSG.freqDaily,
  weekly: MSG.freqWeekly,
  monthly: MSG.freqMonthly,
  mtd: MSG.freqMtd,
  wtd: MSG.freqWtd,
};

/** Chuỗi mô tả lịch (tiếng Việt) để engine parse_schedule → cron. mtd/wtd chạy hằng ngày. */
export function buildScheduleNL(freq: ScheduleFreq, time: string): string {
  const clock = (time || "07:00").trim();
  // Câu này là DỮ LIỆU gửi engine parse_schedule (luôn tiếng Việt), không phải nhãn UI.
  if (freq === "weekly") return `mỗi tuần lúc ${clock}`; // i18n-ignore: engine parse_schedule input
  if (freq === "monthly") return `mỗi tháng lúc ${clock}`; // i18n-ignore: engine parse_schedule input
  // daily / mtd / wtd đều chạy mỗi ngày (lũy kế là cách tổng hợp, không đổi tần suất chạy).
  return `mỗi ngày lúc ${clock}`; // i18n-ignore: engine parse_schedule input
}

/** Prefill bộ chọn lịch từ cron 5 trường mà backend trả về. */
export function scheduleFieldsFromCron(cron?: string): { freq: ScheduleFreq; time: string } {
  const natural = (cron || "").trim().toLowerCase();
  const clock = natural.match(/(?:lúc\s+)(\d{1,2}):(\d{2})/); // i18n-ignore: engine NL keyword
  if (clock) {
    const time = `${clock[1].padStart(2, "0")}:${clock[2]}`;
    const freq: ScheduleFreq = natural.includes("mỗi tuần") ? "weekly" // i18n-ignore: engine NL keyword
      : natural.includes("mỗi tháng") ? "monthly" : "daily"; // i18n-ignore: engine NL keyword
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
  if (activationMode === "manual") return t(MSG.manual);
  if (!schedule || !schedule.enabled) return t(MSG.notLoaded);
  const cron = schedule.cron_expression.trim();
  const [minute, hour, day, month, weekday] = cron.split(/\s+/);
  let description = t(MSG.byCron, { cron });
  if (/^\d+$/.test(minute ?? "") && /^\d+$/.test(hour ?? "") && month === "*") {
    const time = `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}`;
    if (day === "*" && weekday === "*") description = t(MSG.daily, { time });
    else if (day === "*" && weekday === "1") description = t(MSG.monday, { time });
    else if (day === "1" && weekday === "*") description = t(MSG.firstOfMonth, { time });
  }
  return t(MSG.withTimezone, { description, timezone: schedule.timezone });
}

function fmt(dt: Date, time: string): string {
  const dd = String(dt.getDate()).padStart(2, "0");
  const mo = String(dt.getMonth() + 1).padStart(2, "0");
  return t(MSG.nextRun, { weekday: t(WEEKDAY_LABELS[dt.getDay()]), date: `${dd}/${mo}/${dt.getFullYear()}`, time });
}

/** 2 ca làm kế tiếp (DỰ KIẾN) — tính client-side để user xem trước, không phải nguồn chân lý. */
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
