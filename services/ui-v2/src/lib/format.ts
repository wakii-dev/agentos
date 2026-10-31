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

/** Escape 1 ô CSV (chống injection + quote khi có ,"\n). */
export function csvCell(v: string): string {
  const s = v ?? "";
  const needsQuote = /[",\n]/.test(s);
  const inj = /^[=+\-@]/.test(s) ? `'${s}` : s; // neutralize formula-trigger
  return needsQuote ? `"${inj.replace(/"/g, '""')}"` : inj;
}

/** Short version label ("v3") — one descriptor for every screen. */
export function fmtVersion(n: number | string): string {
  return t(FORMAT_MSG.version, { n: String(n) });
}
