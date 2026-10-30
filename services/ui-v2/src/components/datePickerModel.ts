/**
 * Model thuần cho DatePicker (spec run-form-options-datepicker R-4): lưới tháng (tuần bắt
 * đầu Thứ 2), parse/format `dd/MM/yyyy` ↔ ISO `yyyy-MM-dd`, điều hướng bàn phím, min/max.
 * Mọi ngày là chuỗi ISO `yyyy-MM-dd`; tính toán qua UTC để không lệch múi giờ. Không DOM,
 * không React — Cowork port y hệt file này (OQ-5).
 */

export const WEEKDAY_SHORT = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"] as const;

/** Tên thứ đầy đủ theo `Date.getUTCDay()` (0 = Chủ nhật). */
const WEEKDAY_LONG = [
  "Chủ nhật", "Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy",
] as const;

const ISO_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const DISPLAY_RE = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/;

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
  if (!p) throw new Error(`ISO date không hợp lệ: ${iso}`);
  return Date.UTC(p.y, p.m0, p.d);
}

export function isValidIso(iso: string): boolean {
  return partsOf(iso) !== null;
}

/** `dd/MM/yyyy` (chấp nhận d/M/yyyy) → ISO; null nếu không phải ngày có thật. */
export function parseDisplay(text: string): string | null {
  const m = DISPLAY_RE.exec(text.trim());
  if (!m) return null;
  const iso = toIso(Number(m[3]), Number(m[2]) - 1, Number(m[1]));
  return isValidIso(iso) ? iso : null;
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
  if (!p) throw new Error(`ISO date không hợp lệ: ${iso}`);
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
  if (!p) throw new Error(`ISO date không hợp lệ: ${iso}`);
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

/** Nhãn header: "Tháng 10 năm 2026". */
export function monthLabel(iso: string): string {
  const p = partsOf(iso);
  return p ? `Tháng ${p.m0 + 1} năm ${p.y}` : "";
}

/** Nhãn đọc màn hình cho ô ngày: "Thứ ba, 20/10/2026". */
export function dayAriaLabel(iso: string): string {
  return `${WEEKDAY_LONG[new Date(utcOf(iso)).getUTCDay()]}, ${formatDisplay(iso)}`;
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
