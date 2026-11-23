import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import { currentLocale, defineMessages, INTL_TAG, t } from "@/lib/i18n";

const FORMAT_MSG = defineMessages({
  version: { id: "shell.format.version", defaultMessage: "v{n}", description: "Nhãn số phiên bản ngắn (v3); {n} là số phiên bản" },
});

/** Gộp class Tailwind an toàn (dedupe conflict). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/**
 * Thẻ BCP 47 của ngôn ngữ đang hiển thị cho mọi `Intl.*` / `toLocale*` (spec ui-i18n-en
 * R-3): `vi` → `vi-VN`, `en` → `en-GB` (ngày/tháng/năm, 24 giờ — OQ-4). Đọc lúc gọi nên
 * đổi ngôn ngữ là đổi ngay, không cần nạp lại module.
 */
export function intlLocale(): string {
  return INTL_TAG[currentLocale()];
}

/** Số theo ngôn ngữ đang chọn (`1.234,5` ở vi, `1,234.5` ở en); `—` khi không phải số. */
export function fmtNumber(n: number | null | undefined, options?: Intl.NumberFormatOptions): string {
  if (n == null || Number.isNaN(n)) return "—";
  return n.toLocaleString(intlLocale(), options);
}

/** Định dạng thời gian ISO → chuỗi ngắn theo ngôn ngữ đang chọn (fail-safe). */
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(intlLocale(), {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

/**
 * Thời điểm ISO → `dd/mm/yyyy · hh:mm`: giờ địa phương của trình duyệt, 24 giờ, đệm số 0, không phụ thuộc
 * locale (vi = en). Rỗng / không hợp lệ ⇒ `—`.
 */
export function fmtConversationTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()} · ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/**
 * Ngày (không giờ) theo ngôn ngữ đang chọn: `2026-10-26` → `26/10/2026` (vi-VN và en-GB cùng ngày/tháng/năm).
 * Chuỗi chỉ-ngày (`YYYY-MM-DD`) được đọc theo UTC để múi giờ không làm lệch sang ngày hôm trước; chuỗi
 * không phải ngày đầy đủ (nhãn tuần/tháng tuỳ ý) trả nguyên văn thay vì `—` hay "Invalid Date".
 */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  // Chỉ nhận ngày đầy đủ: nhãn tháng/tuần ("2026-10", "2026-W43") là nhãn khác, V8 vẫn đọc "2026-10" thành ngày 01.
  if (!/^\d{4}-\d{2}-\d{2}/.test(iso)) return iso;
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(iso);
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(intlLocale(), {
    day: "2-digit", month: "2-digit", year: "numeric", ...(dateOnly ? { timeZone: "UTC" } : {}),
  });
}

export function fmtBytes(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export function fmtDuration(ms: number | null | undefined): string {
  if (ms == null || Number.isNaN(ms) || ms < 0) return "—";
  if (ms < 1000) return `${ms}ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60);
  const rem = Math.round(s % 60);
  if (m < 60) return `${m}m ${rem}s`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

/**
 * Escape 1 ô CSV: chống formula injection (rules G8) + đặt trong ngoặc kép khi có `,` `"` xuống dòng.
 * Ô bắt đầu bằng `= + - @` hoặc TAB / CR (bảng tính vẫn coi là công thức) ⇒ thêm tiền tố `'`; ô có CR
 * cũng phải được quote (CR tách dòng CSV).
 */
export function csvCell(v: string): string {
  const s = v ?? "";
  const needsQuote = /[",\r\n]/.test(s);
  const inj = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s; // neutralize formula-trigger
  return needsQuote ? `"${inj.replace(/"/g, '""')}"` : inj;
}

/** Short version label ("v3") — one descriptor for every screen. */
export function fmtVersion(n: number | string): string {
  return t(FORMAT_MSG.version, { n: String(n) });
}
