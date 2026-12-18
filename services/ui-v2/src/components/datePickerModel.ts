/**
 * Model thuần cho DatePicker (spec run-form-options-datepicker R-4): lưới tháng (tuần bắt
 * đầu Thứ 2), parse/format `dd/MM/yyyy` ↔ ISO `yyyy-MM-dd`, điều hướng bàn phím, min/max.
 * Mọi ngày là chuỗi ISO `yyyy-MM-dd`; tính toán qua UTC để không lệch múi giờ. Không DOM,
 * không React — Cowork port y hệt file này (OQ-5). Chữ (thứ, tháng, nhãn đọc màn hình) đi
 * qua `t()` của `lib/i18n.ts` lúc gọi (spec ui-i18n-en T-3).
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  mon: { id: "shell.date-picker.weekday-short.mon", defaultMessage: "T2", description: "Tiêu đề cột Thứ hai (viết tắt) trong lưới lịch" },
  tue: { id: "shell.date-picker.weekday-short.tue", defaultMessage: "T3", description: "Tiêu đề cột Thứ ba (viết tắt)" },
  wed: { id: "shell.date-picker.weekday-short.wed", defaultMessage: "T4", description: "Tiêu đề cột Thứ tư (viết tắt)" },
  thu: { id: "shell.date-picker.weekday-short.thu", defaultMessage: "T5", description: "Tiêu đề cột Thứ năm (viết tắt)" },
  fri: { id: "shell.date-picker.weekday-short.fri", defaultMessage: "T6", description: "Tiêu đề cột Thứ sáu (viết tắt)" },
  sat: { id: "shell.date-picker.weekday-short.sat", defaultMessage: "T7", description: "Tiêu đề cột Thứ bảy (viết tắt)" },
  sun: { id: "shell.date-picker.weekday-short.sun", defaultMessage: "CN", description: "Tiêu đề cột Chủ nhật (viết tắt)" },
  sunLong: { id: "shell.date-picker.weekday.sun", defaultMessage: "Chủ nhật", description: "Tên thứ đầy đủ, dùng trong nhãn đọc màn hình của ô ngày" },
  monLong: { id: "shell.date-picker.weekday.mon", defaultMessage: "Thứ hai", description: "Tên thứ đầy đủ" },
  tueLong: { id: "shell.date-picker.weekday.tue", defaultMessage: "Thứ ba", description: "Tên thứ đầy đủ" },
  wedLong: { id: "shell.date-picker.weekday.wed", defaultMessage: "Thứ tư", description: "Tên thứ đầy đủ" },
  thuLong: { id: "shell.date-picker.weekday.thu", defaultMessage: "Thứ năm", description: "Tên thứ đầy đủ" },
  friLong: { id: "shell.date-picker.weekday.fri", defaultMessage: "Thứ sáu", description: "Tên thứ đầy đủ" },
  satLong: { id: "shell.date-picker.weekday.sat", defaultMessage: "Thứ bảy", description: "Tên thứ đầy đủ" },
  month: { id: "shell.date-picker.month-label", defaultMessage: "Tháng {month} năm {year}", description: "Tiêu đề lịch; {month} = số tháng 1–12, {year} = năm (số, không phân cách hàng nghìn)" },
  dayAria: { id: "shell.date-picker.day-aria", defaultMessage: "{weekday}, {date}", description: "Nhãn đọc màn hình của ô ngày; {weekday} = tên thứ, {date} = dd/MM/yyyy" },
  m1: { id: "shell.date-picker.month-name.1", defaultMessage: "Tháng 1", description: "Tên tháng 1 trong ô chọn tháng của lịch" },
  m2: { id: "shell.date-picker.month-name.2", defaultMessage: "Tháng 2", description: "Tên tháng 2 trong ô chọn tháng của lịch" },
  m3: { id: "shell.date-picker.month-name.3", defaultMessage: "Tháng 3", description: "Tên tháng 3 trong ô chọn tháng của lịch" },
  m4: { id: "shell.date-picker.month-name.4", defaultMessage: "Tháng 4", description: "Tên tháng 4 trong ô chọn tháng của lịch" },
  m5: { id: "shell.date-picker.month-name.5", defaultMessage: "Tháng 5", description: "Tên tháng 5 trong ô chọn tháng của lịch" },
  m6: { id: "shell.date-picker.month-name.6", defaultMessage: "Tháng 6", description: "Tên tháng 6 trong ô chọn tháng của lịch" },
  m7: { id: "shell.date-picker.month-name.7", defaultMessage: "Tháng 7", description: "Tên tháng 7 trong ô chọn tháng của lịch" },
  m8: { id: "shell.date-picker.month-name.8", defaultMessage: "Tháng 8", description: "Tên tháng 8 trong ô chọn tháng của lịch" },
  m9: { id: "shell.date-picker.month-name.9", defaultMessage: "Tháng 9", description: "Tên tháng 9 trong ô chọn tháng của lịch" },
  m10: { id: "shell.date-picker.month-name.10", defaultMessage: "Tháng 10", description: "Tên tháng 10 trong ô chọn tháng của lịch" },
  m11: { id: "shell.date-picker.month-name.11", defaultMessage: "Tháng 11", description: "Tên tháng 11 trong ô chọn tháng của lịch" },
  m12: { id: "shell.date-picker.month-name.12", defaultMessage: "Tháng 12", description: "Tên tháng 12 trong ô chọn tháng của lịch" },
});

/** Tên tháng 1 → 12 (descriptor — dịch lúc render bằng `t()`). */
export const MONTH_NAMES = [
  MSG.m1, MSG.m2, MSG.m3, MSG.m4, MSG.m5, MSG.m6, MSG.m7, MSG.m8, MSG.m9, MSG.m10, MSG.m11, MSG.m12,
] as const;

/** Tiêu đề cột Thứ 2 → Chủ nhật (descriptor — dịch lúc render bằng `t()`). */
export const WEEKDAY_SHORT = [MSG.mon, MSG.tue, MSG.wed, MSG.thu, MSG.fri, MSG.sat, MSG.sun] as const;

/** Tên thứ đầy đủ theo `Date.getUTCDay()` (0 = Chủ nhật). */
const WEEKDAY_LONG = [MSG.sunLong, MSG.monLong, MSG.tueLong, MSG.wedLong, MSG.thuLong, MSG.friLong, MSG.satLong] as const;

const ISO_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
// d/M/yyyy với dấu phân cách "/", "-" hoặc "." (cùng một loại cả hai chỗ), hoặc 8 chữ số liền.
const DISPLAY_RE = /^(\d{1,2})([/.-])(\d{1,2})\2(\d{4})$/;
const COMPACT_RE = /^(\d{2})(\d{2})(\d{4})$/;
const SEPARATOR_RE = /[/.-]/;
// Độ dài tối đa của ngày, tháng, năm khi gõ.
const SEGMENT_MAX = [2, 2, 4] as const;

const pad2 = (n: number) => String(n).padStart(2, "0");

function toIso(y: number, m0: number, d: number): string {
  return `${String(y).padStart(4, "0")}-${pad2(m0 + 1)}-${pad2(d)}`;
}

function daysInMonth(y: number, m0: number): number {
  return new Date(Date.UTC(y, m0 + 1, 0)).getUTCDate();
}

/** Tách ISO thành {y, m0, d}; null nếu sai định dạng hoặc không phải ngày có thật. */
function partsOf(iso: string): { y: number; m0: number; d: number } | null {
  const m = ISO_RE.exec(iso);
  if (!m) return null;
  const y = Number(m[1]);
  const m0 = Number(m[2]) - 1;
  const d = Number(m[3]);
  if (m0 < 0 || m0 > 11 || d < 1 || d > daysInMonth(y, m0)) return null;
  return { y, m0, d };
}

function fromUtc(t: number): string {
  const dt = new Date(t);
  return toIso(dt.getUTCFullYear(), dt.getUTCMonth(), dt.getUTCDate());
}

function utcOf(iso: string): number {
  const p = partsOf(iso);
  if (!p) throw new Error(`invalid ISO date: ${iso}`);
  return Date.UTC(p.y, p.m0, p.d);
}

export function isValidIso(iso: string): boolean {
  return partsOf(iso) !== null;
}

/**
 * `dd/MM/yyyy` → ISO; null nếu không phải ngày có thật. Chấp nhận d/M/yyyy, dấu phân cách
 * "/", "-" hoặc ".", và 8 chữ số liền `ddMMyyyy`.
 */
export function parseDisplay(text: string): string | null {
  const s = text.trim();
  let d: number;
  let mo: number;
  let y: number;
  const m = DISPLAY_RE.exec(s);
  if (m) {
    [d, mo, y] = [Number(m[1]), Number(m[3]), Number(m[4])];
  } else {
    const c = COMPACT_RE.exec(s);
    if (!c) return null;
    [d, mo, y] = [Number(c[1]), Number(c[2]), Number(c[3])];
  }
  const iso = toIso(y, mo - 1, d);
  return isValidIso(iso) ? iso : null;
}

/**
 * Mặt nạ khi gõ: giữ chữ số, tự thêm "/" giữa ngày–tháng–năm (tối đa `dd/mm/yyyy`, 10 ký
 * tự). "/" được chèn LÚC có chữ số kế tiếp (không chèn ngay sau 2 chữ số) để xoá lùi qua
 * dấu "/" không bị chèn lại. Dấu "/", "-", "." người dùng gõ sau 1–2 chữ số được giữ làm dấu
 * tách ("1/2/2026" không bị gộp thành "12/20/26"); ký tự khác bị bỏ.
 */
export function maskDisplay(raw: string): string {
  const seg = [""];
  for (const ch of raw) {
    let i = seg.length - 1;
    if (ch >= "0" && ch <= "9") {
      if (seg[i].length >= SEGMENT_MAX[i]) {
        if (i === 2) continue;
        seg.push("");
        i += 1;
      }
      seg[i] += ch;
    } else if (SEPARATOR_RE.test(ch) && seg[i] !== "" && i < 2) {
      seg.push("");
    }
  }
  return seg.join("/");
}

/**
 * Mặt nạ kèm vị trí con trỏ: `caret` là offset con trỏ trong `raw` (trước khi áp mặt nạ). Trả về
 * chuỗi đã mặt nạ và offset con trỏ tương ứng trong chuỗi đó = độ dài mặt nạ của phần `raw`
 * đứng TRƯỚC con trỏ (mặt nạ là tiền tố-nhất quán nên đúng cả khi gõ/dán/xoá giữa chuỗi).
 * Nhờ vậy ô text ghi lại giá trị đã mặt nạ mà con trỏ không bị nhảy về cuối/đầu.
 */
export function maskDisplayWithCaret(raw: string, caret: number): { text: string; caret: number } {
  const text = maskDisplay(raw);
  const at = Math.max(0, Math.min(caret, raw.length));
  return { text, caret: Math.min(maskDisplay(raw.slice(0, at)).length, text.length) };
}

/** Tháng (0–11) và năm của ISO hợp lệ; null nếu không hợp lệ. */
export function monthYearOf(iso: string): { year: number; month0: number } | null {
  const p = partsOf(iso);
  return p ? { year: p.y, month0: p.m0 } : null;
}

/**
 * Chuyển lịch sang (year, month0) giữ nguyên ngày trong tháng (kẹp cuối tháng đích), rồi
 * kẹp min/max. ISO không hợp lệ ⇒ trả lại nguyên `iso`.
 */
export function withMonthYear(iso: string, year: number, month0: number, min?: string, max?: string): string {
  const p = partsOf(iso);
  if (!p) return iso;
  return clampIso(toIso(year, month0, Math.min(p.d, daysInMonth(year, month0))), min, max);
}

/**
 * Danh sách năm cho ô chọn năm: từ năm của `min` (không có: năm hiện tại − 10) đến năm của
 * `max` (không có: năm hiện tại + 5); luôn chứa năm của `focusIso`. Tăng dần.
 */
export function yearOptions(focusIso: string, today: string, min?: string, max?: string): number[] {
  const cur = monthYearOf(today)?.year ?? new Date().getFullYear();
  const focus = monthYearOf(focusIso)?.year ?? cur;
  const lo = Math.min((min && monthYearOf(min)?.year) || cur - 10, focus);
  const hi = Math.max((max && monthYearOf(max)?.year) || cur + 5, focus);
  const years: number[] = [];
  for (let y = lo; y <= hi; y++) years.push(y);
  return years;
}

/** ISO → `dd/MM/yyyy`; chuỗi rỗng nếu ISO rỗng/không hợp lệ. */
export function formatDisplay(iso: string): string {
  const p = partsOf(iso);
  return p ? `${pad2(p.d)}/${pad2(p.m0 + 1)}/${String(p.y).padStart(4, "0")}` : "";
}

/** Ngày hôm nay theo giờ máy người dùng. */
export function todayIso(now: Date = new Date()): string {
  return toIso(now.getFullYear(), now.getMonth(), now.getDate());
}

export function addDays(iso: string, n: number): string {
  return fromUtc(utcOf(iso) + n * 86_400_000);
}

/** ±n tháng, giữ ngày nhưng kẹp về cuối tháng đích (31/01 + 1 tháng → 28|29/02). */
export function addMonths(iso: string, n: number): string {
  const p = partsOf(iso);
  if (!p) throw new Error(`invalid ISO date: ${iso}`);
  const total = p.y * 12 + p.m0 + n;
  const y = Math.floor(total / 12);
  const m0 = total - y * 12;
  return toIso(y, m0, Math.min(p.d, daysInMonth(y, m0)));
}

/** Chỉ số thứ trong tuần bắt đầu Thứ 2: 0 = Thứ 2 … 6 = Chủ nhật. */
function mondayIndex(iso: string): number {
  return (new Date(utcOf(iso)).getUTCDay() + 6) % 7;
}

export function startOfWeek(iso: string): string {
  return addDays(iso, -mondayIndex(iso));
}

export function endOfWeek(iso: string): string {
  return addDays(iso, 6 - mondayIndex(iso));
}

/** Ngoài khoảng [min, max] (biên rỗng = không giới hạn). ISO so sánh được bằng chuỗi. */
export function isOutOfRange(iso: string, min?: string, max?: string): boolean {
  return (!!min && iso < min) || (!!max && iso > max);
}

export function clampIso(iso: string, min?: string, max?: string): string {
  if (min && iso < min) return min;
  if (max && iso > max) return max;
  return iso;
}

export interface DayCell {
  iso: string;
  day: number;
  inMonth: boolean;
}

/** Lưới 6 tuần × 7 ngày (Thứ 2 → Chủ nhật) chứa tháng của `iso`. */
export function monthGrid(iso: string): DayCell[][] {
  const p = partsOf(iso);
  if (!p) throw new Error(`invalid ISO date: ${iso}`);
  let cur = startOfWeek(toIso(p.y, p.m0, 1));
  const weeks: DayCell[][] = [];
  for (let w = 0; w < 6; w++) {
    const week: DayCell[] = [];
    for (let i = 0; i < 7; i++) {
      const c = partsOf(cur)!;
      week.push({ iso: cur, day: c.d, inMonth: c.y === p.y && c.m0 === p.m0 });
      cur = addDays(cur, 1);
    }
    weeks.push(week);
  }
  return weeks;
}

/** Nhãn header: "Tháng 10 năm 2026" (vi) / "October 2026"-kiểu theo bản EN. */
export function monthLabel(iso: string): string {
  const p = partsOf(iso);
  return p ? t(MSG.month, { month: p.m0 + 1, year: String(p.y) }) : "";
}

/** Nhãn đọc màn hình cho ô ngày: "Thứ ba, 20/10/2026". */
export function dayAriaLabel(iso: string): string {
  return t(MSG.dayAria, { weekday: t(WEEKDAY_LONG[new Date(utcOf(iso)).getUTCDay()]), date: formatDisplay(iso) });
}

/**
 * Phím điều hướng lưới → ngày được focus mới (đã kẹp min/max); null nếu phím không thuộc
 * điều hướng. ←→ ±1 ngày, ↑↓ ±7, PageUp/PageDown ±1 tháng, Home/End đầu/cuối tuần.
 */
export function navigateKey(key: string, iso: string, min?: string, max?: string): string | null {
  let next: string;
  switch (key) {
    case "ArrowLeft": next = addDays(iso, -1); break;
    case "ArrowRight": next = addDays(iso, 1); break;
    case "ArrowUp": next = addDays(iso, -7); break;
    case "ArrowDown": next = addDays(iso, 7); break;
    case "PageUp": next = addMonths(iso, -1); break;
    case "PageDown": next = addMonths(iso, 1); break;
    case "Home": next = startOfWeek(iso); break;
    case "End": next = endOfWeek(iso); break;
    default: return null;
  }
  return clampIso(next, min, max);
}

/** Ngày focus khi mở lịch: giá trị hiện tại nếu hợp lệ, không thì hôm nay — kẹp min/max. */
export function initialFocus(value: string, today: string, min?: string, max?: string): string {
  return clampIso(isValidIso(value) ? value : today, min, max);
}
