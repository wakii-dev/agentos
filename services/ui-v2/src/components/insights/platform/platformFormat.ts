/**
 * Định dạng + hình học thuần của dashboard nền tảng (spec platform-overview-dashboard R-9, R-10). Không có DOM, không
 * có state. MỘT chỗ đọc đơn vị của hợp đồng (`lib/insightsPlatformApi.ts`): thời gian là GIÂY, tỉ lệ là PHÂN SỐ 0–1 —
 * đổi quy ước thì chỉ sửa ở đây (`fmtPct`, `pointsOf`, `RATE_SCALE`).
 */
import { fmtNumber } from "@/lib/format";
import { t, type MessageDescriptor } from "@/lib/i18n";
import { niceTicks } from "@/components/insights/reminderGeometry";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import type { PlatformGranularity } from "@/lib/insightsPlatformApi";

/** Nhân phân số tỉ lệ của hợp đồng lên phần trăm. */
const RATE_SCALE = 100;

/** Thiếu số (không có lượt nào để tính) ⇒ "—". */
const DASH = "—";

/** Giây → `4′10″` / `45″` / `2 giờ 5′`; không có số ⇒ "—". */
export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds == null || Number.isNaN(seconds)) return DASH;
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return t(MSG.durSeconds, { s: total });
  if (total < 3600) return t(MSG.durMinutes, { m: Math.floor(total / 60), s: String(total % 60).padStart(2, "0") });
  return t(MSG.durHours, { h: Math.floor(total / 3600), m: Math.floor((total % 3600) / 60) });
}

/** Phân số 0–1 → `71%` / `3,2%` theo ngôn ngữ; không có số ⇒ "—". */
export function fmtPct(fraction: number | null | undefined): string {
  if (fraction == null || Number.isNaN(fraction)) return DASH;
  return `${fmtNumber(fraction * RATE_SCALE, { maximumFractionDigits: 1 })}%`;
}

/** `part / total` (phân số 0–1); tổng 0 ⇒ `null` (không có gì để chia, không vẽ 0%). */
export function shareOf(part: number, total: number): number | null {
  return total > 0 ? part / total : null;
}

/** Chênh của hai tỉ lệ (phân số) tính bằng điểm phần trăm, làm tròn 1 chữ số; thiếu một vế ⇒ `null`. */
export function pointsOf(current: number | null, previous: number | null): number | null {
  if (current == null || previous == null) return null;
  return Math.round((current - previous) * RATE_SCALE * 10) / 10;
}

/** Tên hiển thị của `id` trong danh sách `{id, name}`; không có trong danh sách ⇒ in nguyên giá trị (backend có thể đã trả tên). */
export function nameOf(list: readonly { id: string; name: string }[], id: string): string {
  return list.find((x) => x.id === id)?.name ?? id;
}

/** Số lớn nhất của một dãy (bỏ `null`); dãy rỗng ⇒ 0. */
export function maxOf(values: readonly (number | null | undefined)[]): number {
  return values.reduce<number>((m, v) => (v != null && v > m ? v : m), 0);
}

/** Mốc tròn của trục tung đếm lượt (số nguyên): tái dùng luật của biểu đồ nhắc ticket. */
export function countTicks(max: number): { ticks: number[]; top: number } {
  const ticks = niceTicks(max);
  return { ticks, top: ticks[ticks.length - 1] };
}

/** Mốc tròn của trục tung thời gian (đơn vị bất kỳ, có thể lẻ): 1, 2, 5 × 10^k. */
export function timeTicks(max: number, intervals = 4): { ticks: number[]; top: number } {
  const safe = max > 0 ? max : 1;
  const raw = safe / intervals;
  const base = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * base).find((s) => s >= raw) ?? 10 * base;
  const n = Math.max(1, Math.ceil(safe / step - 1e-9));
  const ticks = Array.from({ length: n + 1 }, (_, i) => Math.round(i * step * 1e6) / 1e6);
  return { ticks, top: ticks[n] };
}

/** `YYYY-MM` → `MM/YY` (đọc thẳng chuỗi, không qua `Date`); không đúng dạng ⇒ nguyên văn. */
export function monthLabel(month: string): string {
  const [y, m] = month.split("-");
  return y && m ? `${m}/${y.slice(-2)}` : month;
}

/** Tiêu đề biểu đồ lượt chạy và phụ đề biểu đồ thời gian theo độ hạt của mốc (R-12 b). */
export const RUNS_TITLE: Record<PlatformGranularity, MessageDescriptor> = {
  hour: MSG.runsTitleHour, day: MSG.runsTitleDay, week: MSG.runsTitleWeek, month: MSG.runsTitleMonth,
};
export const TIMING_SUB: Record<PlatformGranularity, MessageDescriptor> = {
  hour: MSG.timingSubHour, day: MSG.timingSubDay, week: MSG.timingSubWeek, month: MSG.timingSubMonth,
};

/**
 * Nhãn ngắn của một mốc theo độ hạt: giờ `08:00`, ngày `16/12`, tuần `Tuần 14/12` (ngày thứ Hai đầu tuần), tháng
 * `12/2026`. Đọc thẳng chuỗi (không qua `Date`) để khỏi lệch múi giờ; không đúng dạng ⇒ nguyên văn.
 */
export function bucketLabel(bucket: string, granularity: PlatformGranularity): string {
  if (granularity === "hour") return bucket.slice(11, 16) || bucket;
  const [y, m, d] = bucket.split("-");
  if (granularity === "month") return y && m ? `${m}/${y}` : bucket;
  if (!m || !d) return bucket;
  const day = `${d.slice(0, 2)}/${m}`;
  return granularity === "week" ? t(MSG.bucketWeek, { d: day }) : day;
}

/**
 * Độ hạt dùng để thưa nhãn trục ngang (`axisLabelIndexes` của biểu đồ nhắc ticket chỉ biết giờ / ngày): tuần và tháng
 * thưa như ngày — luật đó chọn bước theo bề rộng mỗi mốc nên đủ cho mọi số mốc.
 */
export function axisGranularity(granularity: PlatformGranularity): "hour" | "day" {
  return granularity === "hour" ? "hour" : "day";
}

/** Đoạn đường liền mạch của một dãy có thể thiếu số (toạ độ viewBox); `null` ngắt đoạn — nối thẳng là vẽ số không có. */
export function linePaths(values: readonly (number | null)[], x: (i: number) => number, y: (v: number) => number): string[] {
  const out: string[] = [];
  let cur: string[] = [];
  values.forEach((v, i) => {
    if (v == null) {
      if (cur.length > 1) out.push(cur.join(" "));
      cur = [];
      return;
    }
    cur.push(`${cur.length === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  });
  if (cur.length > 1) out.push(cur.join(" "));
  return out;
}
