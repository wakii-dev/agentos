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
export interface ScheduleValue {
  cron: string;
  timezone: string;
}

export const DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh";
export const DEFAULT_SCHEDULE: ScheduleValue = { cron: "0 7 * * *", timezone: DEFAULT_TIMEZONE };
export const TIMEZONES = ["Asia/Ho_Chi_Minh", "Asia/Bangkok", "Asia/Singapore", "Asia/Tokyo", "UTC"] as const;

export type ScheduleKind = "daily" | "weekly" | "monthly" | "custom";
export const KIND_LABELS: Record<ScheduleKind, string> = {
  daily: "Mỗi ngày", weekly: "Mỗi tuần", monthly: "Mỗi tháng", custom: "Biểu thức cron",
};
export const WEEKDAY_LABELS = ["Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];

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
  if (!isValidCron(value.cron)) return "Biểu thức cron chưa hợp lệ (cần 5 phần: phút giờ ngày tháng thứ).";
  const f = fieldsFromCron(value.cron);
  const head = f.kind === "daily" ? `Mỗi ngày lúc ${f.time}`
    : f.kind === "weekly" ? `${WEEKDAY_LABELS[f.weekday]} hằng tuần lúc ${f.time}`
    : f.kind === "monthly" ? `Mùng ${f.day} hằng tháng lúc ${f.time}`
    : `Theo cron ${value.cron.trim()}`;
  return `${head} (${value.timezone})`;
}

/** Một lần bắn đã xem trước: thời điểm + giá trị ngày tương đối đã giải tại lần đó. */
export interface ScheduleFiring {
  at: string;
  resolved: Record<string, unknown>;
}

/**
 * Đọc kết quả `POST …/schedule/preview-dates`. Hợp đồng hiện tại trả MỘT lần bắn
 * (`next_fire` + `resolved`); nếu server trả `firings[]` (đã đề nghị thêm `count`) thì
 * dùng danh sách đó. Không tự suy các lần sau ở FE (không resolver thứ hai).
 */
export function firingsFromPreview(raw: Record<string, unknown>): ScheduleFiring[] {
  const list = raw.firings;
  if (Array.isArray(list)) {
    return list.filter((f): f is { at: string; resolved?: Record<string, unknown> } => !!f && typeof (f as { at?: unknown }).at === "string")
      .map((f) => ({ at: f.at, resolved: f.resolved ?? {} }));
  }
  return typeof raw.next_fire === "string"
    ? [{ at: raw.next_fire, resolved: (raw.resolved as Record<string, unknown>) ?? {} }] : [];
}

/** "Thứ Sáu, 03/11/2026 08:00" từ ISO có offset — hiển thị đúng giờ địa phương của lịch. */
export function formatFiring(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (!m) return iso;
  const weekday = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay();
  return `${WEEKDAY_LABELS[weekday]}, ${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}`;
}
