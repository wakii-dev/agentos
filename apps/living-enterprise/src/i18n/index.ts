/**
 * Minimal bilingual copy layer (vi-first, EN overlay) for the prototype.
 *
 * Mirrors the portal's pattern (services/ui-v2/src/lib/i18n.ts, ADR-0100): each module declares
 * its own messages with `defineMessages` (Vietnamese is the source, English alongside) and renders
 * with `t(msg)`. Locale is module state shared through a tiny external store so React re-renders
 * on change without a provider. Keeping both languages in ONE descriptor guarantees `en == vi`
 * balance by construction (no separate catalog to drift).
 */
import { useSyncExternalStore } from "react";

export type Locale = "vi" | "en";
export interface Message { vi: string; en: string }
export type MessageValues = Record<string, string | number>;

export const LOCALE_KEY = "living-enterprise.locale";
const listeners = new Set<() => void>();
let current: Locale = readInitial();

function readInitial(): Locale {
  try {
    const v = typeof localStorage !== "undefined" ? localStorage.getItem(LOCALE_KEY) : null;
    return v === "en" ? "en" : "vi";
  } catch {
    return "vi";
  }
}

export function defineMessages<T extends Record<string, Message>>(m: T): T {
  return m;
}

/** Translate; `{name}` placeholders are substituted from `values`. */
export function t(msg: Message, values?: MessageValues): string {
  const raw = msg[current] ?? msg.vi;
  if (!values) return raw;
  return raw.replace(/\{(\w+)\}/g, (_, k: string) => (k in values ? String(values[k]) : `{${k}}`));
}

export function getLocale(): Locale {
  return current;
}

export function setLocale(l: Locale): void {
  if (l === current) return;
  current = l;
  try { localStorage.setItem(LOCALE_KEY, l); } catch { /* storage unavailable — keep in memory */ }
  if (typeof document !== "undefined") document.documentElement.lang = l;
  listeners.forEach((fn) => fn());
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Hook: re-render on locale change; returns the active locale. */
export function useLocale(): Locale {
  return useSyncExternalStore(subscribe, getLocale, getLocale);
}

/** BCP 47 tag for Intl.* (en-GB keeps day/month order + 24h clock). */
export function intlTag(l: Locale = current): string {
  return l === "en" ? "en-GB" : "vi-VN";
}

/** Shared formatters — one place so numbers look identical across panels. */
export const fmt = {
  int(n: number): string { return new Intl.NumberFormat(intlTag(), { maximumFractionDigits: 0 }).format(n); },
  num(n: number, digits = 1): string { return new Intl.NumberFormat(intlTag(), { maximumFractionDigits: digits }).format(n); },
  /**
   * USD with the active language's separators and the dollar sign in front in both ("$26.551" in vi, "$26,551" in en), so an amount reads
   * like the counts and percentages beside it. `locale` for text stored in both languages at once. The one money formatter (R-29).
   */
  usd(n: number, digits = 2, locale: Locale = current): string {
    const parts = new Intl.NumberFormat(intlTag(locale), { style: "currency", currency: "USD", currencyDisplay: "narrowSymbol", maximumFractionDigits: digits, minimumFractionDigits: Math.min(digits, 2) }).formatToParts(Math.abs(n));
    const amount = parts.filter((p) => p.type !== "currency" && p.type !== "literal").map((p) => p.value).join("");
    return `${n < 0 ? "-" : ""}$${amount}`;
  },
  /** `minDigits`: for a column, where every row should show the same decimals. */
  pct(ratio: number, digits = 1, minDigits = 0): string { return `${new Intl.NumberFormat(intlTag(), { minimumFractionDigits: minDigits, maximumFractionDigits: digits }).format(ratio * 100)}%`; },
  tokens(n: number): string {
    if (n >= 1_000_000) return `${fmt.num(n / 1_000_000, 2)}M`;
    if (n >= 1_000) return `${fmt.num(n / 1_000, 1)}K`;
    return fmt.int(n);
  },
  /** ms → "1m 23s" / "850ms" */
  duration(ms: number): string {
    if (ms < 1000) return `${Math.round(ms)}ms`;
    const s = Math.round(ms / 1000);
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    const r = s % 60;
    if (m < 60) return r ? `${m}m ${r}s` : `${m}m`;
    const h = Math.floor(m / 60);
    return `${h}h ${m % 60}m`;
  },
  /** ms offset from a wall-clock start → "09:03:15" */
  clock(startIso: string, offsetMs: number): string {
    const d = new Date(new Date(startIso).getTime() + offsetMs);
    return new Intl.DateTimeFormat(intlTag(), { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(d);
  },
  hours(h: number): string { return `${fmt.num(h, 1)}h`; },
  /** An ISO day ("2026-11-07") as the language writes it: 07/11/2026. */
  day(iso: string): string { return new Intl.DateTimeFormat(intlTag(), { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(`${iso}T00:00:00Z`)); },
};

/** Shared copy used by many panels. */
export const COMMON = defineMessages({
  na: { vi: "N/A", en: "N/A" },
  demo: { vi: "DEMO", en: "DEMO" },
  demoData: { vi: "Dữ liệu mô phỏng (DEMO)", en: "Simulated data (DEMO)" },
  measured: { vi: "Đo được", en: "Measured" },
  estimated: { vi: "Ước tính", en: "Estimated" },
  simulated: { vi: "Mô phỏng", en: "Simulated" },
  live: { vi: "Trực tiếp", en: "Live" },
  close: { vi: "Đóng", en: "Close" },
  back: { vi: "Quay lại", en: "Back" },
  aiWorker: { vi: "Nhân viên AI", en: "AI worker" },
  automationWorker: { vi: "Nhân viên tự động hoá", en: "Automation worker" },
  tokens: { vi: "Token", en: "Tokens" },
  cost: { vi: "Chi phí", en: "Cost" },
  value: { vi: "Giá trị", en: "Value" },
  unavailable: { vi: "Chưa có dữ liệu", en: "Not available" },
});
