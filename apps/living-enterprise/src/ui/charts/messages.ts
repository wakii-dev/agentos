/** Chart chrome copy (vi source, en overlay). */
import { defineMessages, intlTag } from "@/i18n";

/**
 * USD in the active locale's number format, so "$75.188" reads like "12.254" and "4.149%" beside it.
 * Panels use this, not fmt.usd, which is pinned to en-US.
 */
export function usd(v: number, digits = 2): string {
  const n = new Intl.NumberFormat(intlTag(), { minimumFractionDigits: Math.min(digits, 2), maximumFractionDigits: digits }).format(Math.abs(v));
  return `${v < 0 ? "-" : ""}$${n}`;
}

/** AI cost: sub-dollar figures need 4 decimals to stay distinguishable. One format for every panel. */
export const costUsd = (v: number): string => usd(v, v > 0 && v < 1 ? 4 : 2);


export const CHART = defineMessages({
  tableView: { vi: "Xem dạng bảng", en: "Table view" },
  chartView: { vi: "Xem dạng biểu đồ", en: "Chart view" },
  other: { vi: "Khác", en: "Other" },
  total: { vi: "Tổng", en: "Total" },
  selfHostedWhy: { vi: "$0 mỗi token: mô hình tự vận hành, chi phí nằm ở hạ tầng, nên token có thể tăng mà chi phí giữ nguyên.", en: "$0 per token: the model is self-hosted, its cost sits in infrastructure, so tokens can rise while cost holds." },
  noData: { vi: "Chưa có dữ liệu để vẽ", en: "No data to plot yet" },
  legend: { vi: "Chú giải", en: "Legend" },
  category: { vi: "Hạng mục", en: "Category" },
  value: { vi: "Giá trị", en: "Value" },
  share: { vi: "Tỷ trọng", en: "Share" },
  point: { vi: "Điểm", en: "Point" },
});

/** Furniture colours — CSS tokens only (styles.css). Series colours come from --color-series-n. */
export const INK = {
  text: "var(--color-ink-2)",
  muted: "var(--color-muted)",
  grid: "var(--color-line-soft)",
  axis: "var(--color-line)",
  surface: "var(--color-card-solid)",
  /** De-emphasis fill for "the rest" when one entity is emphasised (choosing-a-form: emphasis). */
  deemphasis: "var(--color-line-strong)",
  accent: "var(--color-accent)",
} as const;

/**
 * Literal on purpose. Tailwind v4 only emits a `@theme` variable when its full name appears in a
 * scanned source file; a computed name is invisible to the scanner, the variable is purged from
 * the build and every SVG mark falls back to black. Guarded by charts.test.tsx.
 */
const SERIES_VARS = ["var(--color-series-1)", "var(--color-series-2)", "var(--color-series-3)"] as const;

export const SERIES_SLOTS = SERIES_VARS.length;

/** Fixed categorical slot n (1-based). Past the ceiling we fold/facet instead of generating hues. */
export function series(n: number): string {
  const v = SERIES_VARS[n - 1];
  if (!v) throw new Error(`series: slot ${n} is outside 1..${SERIES_SLOTS} — fold the tail into "Other" or facet`);
  return v;
}
