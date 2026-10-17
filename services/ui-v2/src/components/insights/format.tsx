/**
 * Thẻ số đo + hàm định dạng dùng chung cho 3 tab của màn "Giá trị & điểm nghẽn".
 *
 * Mọi số do backend tính; ở đây chỉ định dạng. `null` luôn hiện "—" (không bịa 0 —
 * "chưa có số" và "bằng 0" là hai chuyện khác nhau).
 */
import { type ReactNode } from "react";
import { Card } from "@/components/ui";

export function pct(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

export function secs(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  if (v < 60) return `${v.toFixed(1)} giây`;
  if (v < 3600) return `${Math.round(v / 60)} phút`;
  return `${(v / 3600).toFixed(1)} giờ`;
}

export function ms(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return secs(v / 1000);
}

export function usd(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${v.toFixed(2)} USD`;
}

export function num(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return v.toLocaleString("vi-VN");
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
      return v == null ? "—" : `${v.toFixed(1)} giờ`;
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
