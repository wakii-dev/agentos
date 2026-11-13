/**
 * Mô hình thuần của **lịch là dữ liệu** (spec teach-recorded-workflow-e2e R-12 / D-10):
 * một lịch = `{cron, timezone}` (5 trường cron + tên múi giờ IANA). Chat (composer) hay
 * form đều ra CÙNG giá trị này; kích hoạt gửi `schedule: cron` (parse_schedule nhận
 * nguyên một cron 5 trường) và Temporal Schedule bắn theo múi giờ.
 *
 * Ở đây chỉ: dựng cron từ ô form, đọc ngược cron thành ô form, mô tả tiếng Việt, kiểm
 * dạng cron (phản chiếu `routes_workflows_schedule._validate_cron`). Ngày bắn kế tiếp
 * + ngày tương đối đã giải KHÔNG tính ở FE — server tính (`preview-dates`, một resolver).
 */
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import type { ScheduleFiring, SchedulePreview } from "@/lib/types";

export interface ScheduleValue {
  cron: string;
  timezone: string;
}

export const DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh";
export const DEFAULT_SCHEDULE: ScheduleValue = { cron: "0 7 * * *", timezone: DEFAULT_TIMEZONE };
export const TIMEZONES = ["Asia/Ho_Chi_Minh", "Asia/Bangkok", "Asia/Singapore", "Asia/Tokyo", "UTC"] as const;

const MSG = defineMessages({
  kindDaily: { id: "teach.schedule-model.kind-daily", defaultMessage: "Mỗi ngày", description: "Kiểu lịch: hằng ngày" },
  kindWeekly: { id: "teach.schedule-model.kind-weekly", defaultMessage: "Mỗi tuần", description: "Kiểu lịch: hằng tuần" },
  kindMonthly: { id: "teach.schedule-model.kind-monthly", defaultMessage: "Mỗi tháng", description: "Kiểu lịch: hằng tháng" },
  kindCustom: { id: "teach.schedule-model.kind-custom", defaultMessage: "Biểu thức cron", description: "Kiểu lịch: người dùng tự gõ cron" },
  sun: { id: "teach.schedule-model.weekday-sun", defaultMessage: "Chủ nhật", description: "Tên thứ: Chủ nhật" },
  mon: { id: "teach.schedule-model.weekday-mon", defaultMessage: "Thứ Hai", description: "Tên thứ: thứ Hai" },
  tue: { id: "teach.schedule-model.weekday-tue", defaultMessage: "Thứ Ba", description: "Tên thứ: thứ Ba" },
  wed: { id: "teach.schedule-model.weekday-wed", defaultMessage: "Thứ Tư", description: "Tên thứ: thứ Tư" },
  thu: { id: "teach.schedule-model.weekday-thu", defaultMessage: "Thứ Năm", description: "Tên thứ: thứ Năm" },
  fri: { id: "teach.schedule-model.weekday-fri", defaultMessage: "Thứ Sáu", description: "Tên thứ: thứ Sáu" },
  sat: { id: "teach.schedule-model.weekday-sat", defaultMessage: "Thứ Bảy", description: "Tên thứ: thứ Bảy" },
  invalid: { id: "teach.schedule-model.invalid-cron", defaultMessage: "Biểu thức cron chưa hợp lệ (cần 5 phần: phút giờ ngày tháng thứ).", description: "Mô tả lịch khi cron sai dạng" },
  daily: { id: "teach.schedule-model.describe-daily", defaultMessage: "Mỗi ngày lúc {time}", description: "Mô tả lịch hằng ngày; {time} = HH:mm" },
  weekly: { id: "teach.schedule-model.describe-weekly", defaultMessage: "{weekday} hằng tuần lúc {time}", description: "Mô tả lịch hằng tuần; {weekday} = tên thứ, {time} = HH:mm" },
  monthly: { id: "teach.schedule-model.describe-monthly", defaultMessage: "Mùng {day} hằng tháng lúc {time}", description: "Mô tả lịch hằng tháng; {day} = ngày trong tháng, {time} = HH:mm" },
  custom: { id: "teach.schedule-model.describe-custom", defaultMessage: "Theo cron {cron}", description: "Mô tả lịch cron tự gõ; {cron} = biểu thức" },
  withTimezone: { id: "teach.schedule-model.describe-with-timezone", defaultMessage: "{head} ({timezone})", description: "Mô tả lịch kèm múi giờ IANA trong ngoặc" },
  firing: { id: "teach.schedule-model.firing", defaultMessage: "{weekday}, {date} {time}", description: "Một lần bắn lịch; {date} = dd/mm/yyyy, {time} = HH:mm" },
});

export type ScheduleKind = "daily" | "weekly" | "monthly" | "custom";
/** Nhãn kiểu lịch — descriptor, dịch lúc render bằng `t()`. */
export const KIND_LABELS: Record<ScheduleKind, MessageDescriptor> = {
  daily: MSG.kindDaily, weekly: MSG.kindWeekly, monthly: MSG.kindMonthly, custom: MSG.kindCustom,
};
/** Tên thứ, chỉ số 0 = Chủ nhật (như `Date.getDay()`) — descriptor, dịch lúc render. */
export const WEEKDAY_LABELS: readonly MessageDescriptor[] = [MSG.sun, MSG.mon, MSG.tue, MSG.wed, MSG.thu, MSG.fri, MSG.sat];

export interface ScheduleFields {
  kind: ScheduleKind;
  time: string; // HH:mm
  weekday: number; // 0 = Chủ nhật
  day: number; // 1..31
}

const FIELD_RE = /^(\*|[0-9]+(-[0-9]+)?(,[0-9]+(-[0-9]+)?)*)(\/[0-9]+)?$/;
const RANGES: [number, number][] = [[0, 59], [0, 23], [1, 31], [1, 12], [0, 7]];

/** Cron 5 trường hợp lệ (cùng luật `_validate_cron` của server). */
export function isValidCron(cron: string): boolean {
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return false;
  return parts.every((part, i) => FIELD_RE.test(part)
    && (part.match(/\d+/g) ?? []).every((n) => Number(n) >= RANGES[i][0] && Number(n) <= RANGES[i][1]));
}

const pad = (n: number) => String(n).padStart(2, "0");
const isNum = (s: string | undefined) => !!s && /^\d+$/.test(s);

/** Đọc cron thành ô form; dạng không thuộc ba kiểu đơn giản ⇒ `custom`. */
export function fieldsFromCron(cron: string): ScheduleFields {
  const [minute, hour, day, month, weekday] = cron.trim().split(/\s+/);
  const base: ScheduleFields = { kind: "custom", time: "07:00", weekday: 1, day: 1 };
  if (!isValidCron(cron) || !isNum(minute) || !isNum(hour) || month !== "*") return base;
  const time = `${pad(Number(hour))}:${pad(Number(minute))}`;
  if (day === "*" && weekday === "*") return { ...base, kind: "daily", time };
  if (day === "*" && isNum(weekday)) return { ...base, kind: "weekly", time, weekday: Number(weekday) % 7 };
  if (isNum(day) && weekday === "*") return { ...base, kind: "monthly", time, day: Number(day) };
  return base;
}

/** Dựng cron từ ô form (`custom` không đi qua đây — người dùng gõ cron). */
export function cronFromFields(fields: ScheduleFields): string {
  const [h, m] = (fields.time || "07:00").split(":").map((x) => Number(x) || 0);
  if (fields.kind === "weekly") return `${m} ${h} * * ${fields.weekday}`;
  if (fields.kind === "monthly") return `${m} ${h} ${fields.day} * *`;
  return `${m} ${h} * * *`;
}

/** Câu tiếng Việt cho một lịch ("Mùng 3 hằng tháng lúc 08:00 (Asia/Ho_Chi_Minh)"). */
export function describeSchedule(value: ScheduleValue): string {
  if (!isValidCron(value.cron)) return t(MSG.invalid);
  const f = fieldsFromCron(value.cron);
  const head = f.kind === "daily" ? t(MSG.daily, { time: f.time })
    : f.kind === "weekly" ? t(MSG.weekly, { weekday: t(WEEKDAY_LABELS[f.weekday]), time: f.time })
    : f.kind === "monthly" ? t(MSG.monthly, { day: String(f.day), time: f.time })
    : t(MSG.custom, { cron: value.cron.trim() });
  return t(MSG.withTimezone, { head, timezone: value.timezone });
}

export type { ScheduleFiring, SchedulePreview };

/** Các lần bắn server đã giải. Không tự suy các lần sau ở FE (không resolver thứ hai). */
export function firingsFromPreview(preview: SchedulePreview): ScheduleFiring[] {
  return preview.firings.map((f) => ({ at: f.at, resolved: f.resolved ?? {} }));
}

/** "Thứ Sáu, 03/11/2026 08:00" từ ISO có offset — hiển thị đúng giờ địa phương của lịch. */
export function formatFiring(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (!m) return iso;
  const weekday = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay();
  return t(MSG.firing, { weekday: t(WEEKDAY_LABELS[weekday]), date: `${m[3]}/${m[2]}/${m[1]}`, time: `${m[4]}:${m[5]}` });
}
