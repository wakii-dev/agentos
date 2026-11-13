/**
 * Thẻ số đo + hàm định dạng dùng chung cho 3 tab của màn "Giá trị & điểm nghẽn".
 *
 * Mọi số do backend tính; ở đây chỉ định dạng. `null` luôn hiện "—" (không bịa 0 —
 * "chưa có số" và "bằng 0" là hai chuyện khác nhau).
 */
import { type ReactNode } from "react";
import { Card } from "@/components/ui";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  seconds: { id: "misc.insights.unit.seconds", defaultMessage: "{n} giây", description: "Thời lượng theo giây; {n} = số đã định dạng (1 chữ số thập phân)" },
  minutes: { id: "misc.insights.unit.minutes", defaultMessage: "{n} phút", description: "Thời lượng theo phút; {n} = số phút" },
  hours: { id: "misc.insights.unit.hours", defaultMessage: "{n} giờ", description: "Thời lượng theo giờ; {n} = số đã định dạng (1 chữ số thập phân)" },
});

/** Một chữ số thập phân theo ngôn ngữ đang chọn (`5,5` ở vi, `5.5` ở en) — KHÔNG dùng `toFixed` (luôn dấu chấm). */
const ONE_DECIMAL: Intl.NumberFormatOptions = { minimumFractionDigits: 1, maximumFractionDigits: 1 };
const TWO_DECIMALS: Intl.NumberFormatOptions = { minimumFractionDigits: 2, maximumFractionDigits: 2 };

export function pct(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${fmtNumber(v * 100, ONE_DECIMAL)}%`;
}

export function secs(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  if (v < 60) return t(MSG.seconds, { n: fmtNumber(v, ONE_DECIMAL) });
  if (v < 3600) return t(MSG.minutes, { n: fmtNumber(Math.round(v / 60)) });
  return t(MSG.hours, { n: fmtNumber(v / 3600, ONE_DECIMAL) });
}

export function ms(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return secs(v / 1000);
}

export function usd(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${fmtNumber(v, TWO_DECIMALS)} USD`;
}

export function num(v: number | null | undefined): string {
  return fmtNumber(v);
}

/** Định dạng theo `unit` của catalog số đo (`ratio|seconds|usd|hours|count`). */
export function byUnit(unit: string | null | undefined, v: number | null | undefined): string {
  switch (unit) {
    case "ratio":
      return pct(v);
    case "seconds":
      return secs(v);
    case "usd":
      return usd(v);
    case "hours":
      return v == null ? "—" : t(MSG.hours, { n: fmtNumber(v, ONE_DECIMAL) });
    default:
      return num(v);
  }
}

export function MetricCard({
  label, value, hint, tone,
}: {
  label: string;
  value: string;
  hint?: ReactNode;
  tone?: string;
}) {
  return (
    <Card className="flex flex-col gap-1">
      <span className="text-xs font-medium uppercase tracking-wide text-muted">{label}</span>
      <span className={`text-2xl font-semibold ${tone ?? "text-ink"}`}>{value}</span>
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </Card>
  );
}
