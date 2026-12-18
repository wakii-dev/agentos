/**
 * Hình học thuần của biểu đồ "Nhắc ticket im lặng" (spec insights-ticket-dashboard R-13, §Design 5b): mốc tròn của
 * trục tung, vị trí điểm, cột bấm của từng điểm, mốc chữ trục ngang, nhãn số, chế độ hiện chấm. Không có DOM, không
 * có state — `ReminderPlot` chỉ đặt các con số này lên màn. Toạ độ x, y tính bằng % của vùng vẽ (y từ mép TRÊN).
 */
import type { ReminderPoint, RemindersBlock } from "@/lib/insightsTicketsApi";

export type Granularity = RemindersBlock["granularity"];

/** Mỗi điểm rộng tối thiểu từng này px; không đủ chỗ thì khối cuộn ngang (§Design 5b). */
export const MIN_POINT_PX = 8;
/** Tới ngần này điểm thì chấm luôn hiện; quá thì chỉ hiện ở mốc đang rê / focus. */
export const DOTS_ALWAYS_MAX = 31;
/** Quá ngần này điểm thì chấm ẩn ở màn hẹp (dưới `sm`). */
export const DOTS_NARROW_MAX = 14;
/** Bề rộng tối thiểu một nhãn số / nhãn ngày (px) để hai nhãn cạnh nhau không chồng chữ. */
const NUMBER_LABEL_PX = 32;
/** Khoảng cách tối thiểu giữa hai nhãn ngày kề nhau (px): ~56 — 7 mốc × 7,9px (bước hẹp nhất của kỳ 90 ngày) = 55,4. */
const AXIS_LABEL_PX = 55;
/** Trục giờ (neo từ 0 giờ): nhãn cuối căn phải nên chỉ cần chừa chỗ cho nhãn liền trước (px). */
const AXIS_TAIL_PX = 48;
/** Điểm cách đáy vùng vẽ không quá ngần này % thì nhãn số không đặt dưới điểm (hết chỗ). */
const LABEL_BOTTOM_PCT = 12;
/** Số khoảng tối đa của trục tung. */
const MAX_INTERVALS = 4;

/** Nhãn ngắn của một mốc: ngày `16/12`, giờ `08:00`. Đọc thẳng chuỗi (không qua `Date`) để khỏi lệch múi giờ. */
export function pointLabel(at: string, granularity: Granularity): string {
  if (granularity === "hour") return at.slice(11, 16) || at;
  const [, m, d] = at.split("-");
  return d && m ? `${d.slice(0, 2)}/${m}` : at;
}

/** Các mốc tròn của trục tung: 0, s, 2s… tới mốc đầu tiên ≥ `max` (s = 1, 2, 5 × 10^k, số nguyên vì đếm ticket). */
export function niceTicks(max: number): number[] {
  const top = Math.max(1, max);
  const raw = top / MAX_INTERVALS;
  const magnitude = 10 ** Math.max(0, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? 10 * magnitude;
  const ticks = [0];
  while (ticks[ticks.length - 1] < top) ticks.push(ticks[ticks.length - 1] + step);
  return ticks;
}

export interface Placed {
  point: ReminderPoint;
  index: number;
  /** % bề rộng vùng vẽ. */
  x: number;
  /** % bề cao vùng vẽ, từ mép trên; `null` = không có lượt quét ⇒ để trống. */
  y: number | null;
}

/** Điểm thứ i ở i/(n-1) bề rộng; một điểm duy nhất ở giữa. `top` = giá trị của mốc cao nhất trên trục tung. */
export function place(points: ReminderPoint[], top: number): Placed[] {
  const n = points.length;
  return points.map((point, index) => ({
    point,
    index,
    x: n > 1 ? (index / (n - 1)) * 100 : 50,
    y: point.tickets == null ? null : (1 - point.tickets / top) * 100,
  }));
}

/**
 * Vị trí dọc (CSS `top`) của chấm trong cột bấm. Cột bắt đầu ở mép TRÊN vùng vẽ (`top-6`) và kéo xuống tận đáy khối
 * (`bottom-0`), còn vùng vẽ chừa 1,5rem ở đáy cho mốc ngày ⇒ vùng vẽ cao `100% − 1.5rem` của cột; `y` là % từ mép trên.
 */
export function dotTop(y: number): string {
  return `calc((100% - 1.5rem) * ${(y / 100).toFixed(4)})`;
}

export type LabelSide = "above" | "below";

/**
 * Nhãn số nằm trên hay dưới điểm thứ `index`: mặc định trên. Có điểm liền kề CÓ số mà cao hơn thì đường kẻ đi lên
 * qua đúng chỗ nhãn ⇒ đặt dưới điểm — trừ khi điểm đã cách đáy vùng vẽ ≤ 12% (dưới không còn chỗ) thì giữ trên.
 */
export function labelSide(placed: Placed[], index: number): LabelSide {
  const yAt = (i: number): number | null => (i >= 0 && i < placed.length ? placed[i].y : null);
  const own = yAt(index);
  if (own == null || 100 - own <= LABEL_BOTTOM_PCT) return "above";
  const higher = [yAt(index - 1), yAt(index + 1)].some((y) => y != null && y < own);
  return higher ? "below" : "above";
}

/**
 * Cột rê / bấm của điểm thứ i: rộng bằng khoảng cách hai điểm, tâm ở điểm; cột đầu và cột cuối bị cắt ở mép vùng
 * vẽ. Cột kề nhau liền mép (`left` của cột sau = `left + width` của cột trước) nên không bao giờ đè nhau.
 */
export function columnSpan(index: number, n: number): { left: number; width: number } {
  if (n <= 1) return { left: 0, width: 100 };
  const step = 100 / (n - 1);
  const left = Math.max(0, (index - 0.5) * step);
  const right = Math.min(100, (index + 0.5) * step);
  return { left, width: right - left };
}

/** Đoạn đường liền mạch (toạ độ %); `null` ngắt đoạn (nối thẳng qua là vẽ ra số không tồn tại). */
export function paths(placed: Placed[]): string[] {
  const out: string[] = [];
  let cur: string[] = [];
  for (const p of placed) {
    if (p.y == null) {
      if (cur.length > 1) out.push(cur.join(" "));
      cur = [];
      continue;
    }
    cur.push(`${cur.length === 0 ? "M" : "L"}${p.x.toFixed(2)},${p.y.toFixed(2)}`);
  }
  if (cur.length > 1) out.push(cur.join(" "));
  return out;
}

export type DotMode = "always" | "wide" | "hover";

/**
 * Chế độ hiện chấm theo SỐ MỐC của kỳ: ≤14 luôn hiện; 15–31 ẩn ở màn hẹp; quá 31 chỉ hiện khi rê / focus. Chỉ có
 * một điểm có số thì không có đường nối, chấm là thứ duy nhất nhìn thấy ⇒ luôn hiện.
 */
export function dotMode(total: number, known: number): DotMode {
  if (known === 1) return "always";
  if (total > DOTS_ALWAYS_MAX) return "hover";
  return total > DOTS_NARROW_MAX ? "wide" : "always";
}

export type Align = "start" | "center" | "end";

/** Nhãn ở điểm đầu thì dóng trái, điểm cuối dóng phải — nhãn căn giữa sẽ tràn ra ngoài vùng cuộn và bị cắt. */
export function alignOf(index: number, n: number): Align {
  if (n <= 1) return "center";
  if (index === 0) return "start";
  return index === n - 1 ? "end" : "center";
}

/**
 * Mốc có nhãn số nhìn thấy: điểm có quét cuối cùng, cao nhất (gặp trước nếu hoà) và đầu tiên — theo thứ tự ưu
 * tiên đó. Hai nhãn cách nhau dưới ~32px (`stepPx` × số mốc) thì nhãn ưu tiên thấp hơn bị bỏ, không chồng chữ —
 * trừ khi một nhãn nằm trên, một nhãn nằm dưới điểm (`labelSide`).
 */
export function labelledPoints(points: ReminderPoint[], stepPx = Number.POSITIVE_INFINITY): Set<string> {
  const known = points.flatMap((p, i) => (p.tickets == null ? [] : [i]));
  if (known.length === 0) return new Set();
  const top = known.reduce((best, i) => ((points[i].tickets ?? 0) > (points[best].tickets ?? 0) ? i : best), known[0]);
  const placed = place(points, Math.max(1, points[top].tickets ?? 0));
  const clash = (i: number, k: number) =>
    Math.abs(i - k) * stepPx < NUMBER_LABEL_PX && labelSide(placed, i) === labelSide(placed, k);
  const kept: number[] = [];
  for (const i of [known[known.length - 1], top, known[0]]) {
    if (kept.includes(i) || kept.some((k) => clash(i, k))) continue;
    kept.push(i);
  }
  return new Set(kept.map((i) => points[i].at));
}

/** Khoảng cách (số mốc) cơ bản giữa hai nhãn trục ngang: 7 ngày ghi hết, 30 ngày thưa, 90 ngày theo tuần, "Hôm nay" mỗi 3 giờ. */
function baseStride(n: number, granularity: Granularity): number {
  if (granularity === "hour") return 3;
  if (n <= 7) return 1;
  return n <= DOTS_ALWAYS_MAX ? 3 : 7;
}

const STRIDES: Record<Granularity, number[]> = { day: [1, 2, 3, 5, 7, 14, 30], hour: [1, 2, 3, 4, 6, 12] };

/**
 * Chỉ số các mốc có chữ ở trục ngang (tăng dần). Bước cơ bản theo kỳ, nới ra nếu khung hẹp (`stepPx` nhỏ) để hai
 * nhãn kề nhau cách ≥ ~56px (nhãn cuối căn phải, nhãn đầu căn trái nên không chữ nào chồng chữ nào). Mốc cuối LUÔN
 * có chữ. Trục ngày đếm LÙI từ mốc cuối theo bước (kỳ 90 ngày: … 03/12, 10/12, 17/12); trục giờ neo từ 0 giờ để
 * chữ rơi vào giờ tròn (00:00, 03:00…), mốc cuối thêm vào và nhãn liền trước bị bỏ nếu chạm vào nó.
 */
export function axisLabelIndexes(n: number, granularity: Granularity, stepPx: number): number[] {
  if (n === 0) return [];
  const need = Math.max(baseStride(n, granularity), Math.ceil(AXIS_LABEL_PX / Math.max(stepPx, 1)));
  const stride = STRIDES[granularity].find((s) => s >= need) ?? need;
  const last = n - 1;
  const indexes: number[] = [];
  if (granularity === "hour") {
    for (let i = 0; i < last; i += stride) {
      if ((last - i) * stepPx >= AXIS_TAIL_PX) indexes.push(i);
    }
    return [...indexes, last];
  }
  for (let i = last; i >= 0; i -= stride) indexes.push(i);
  return indexes.reverse();
}
