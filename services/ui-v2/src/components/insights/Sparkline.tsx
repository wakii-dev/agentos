/**
 * Đường xu hướng bằng **inline SVG + semantic token** — v2 dùng `recharts`, thư viện
 * đó KHÔNG có trong `services/ui-v2/package.json` và spec không cho thêm dep
 * (rules §13.1.6) nên vẽ tay. Màu lấy từ `currentColor` (`text-accent`) để theo theme.
 *
 * Khoảng trống (`value === null`, backend phát ra cho bucket rỗng) được **ngắt đoạn**
 * chứ không nối thẳng — nối thẳng là vẽ ra số liệu không tồn tại.
 */
export interface SparkPoint {
  label: string;
  value: number | null;
}

const W = 600;
const H = 160;
const PAD = 6;

function segments(points: SparkPoint[]): string[] {
  const values = points.map((p) => p.value);
  const known = values.filter((v): v is number => v != null);
  if (known.length === 0) return [];
  const min = Math.min(...known);
  const max = Math.max(...known);
  const span = max - min || Math.abs(max) || 1;
  const stepX = points.length > 1 ? (W - PAD * 2) / (points.length - 1) : 0;

  const paths: string[] = [];
  let current: string[] = [];
  points.forEach((p, i) => {
    if (p.value == null) {
      if (current.length > 1) paths.push(current.join(" "));
      current = [];
      return;
    }
    const x = PAD + stepX * i;
    const y = H - PAD - ((p.value - min) / span) * (H - PAD * 2);
    current.push(`${current.length === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`);
  });
  if (current.length > 1) paths.push(current.join(" "));
  return paths;
}

export function Sparkline({
  points, label, format,
}: {
  points: SparkPoint[];
  /** Mô tả cho người dùng trình đọc màn hình (biểu đồ là ảnh có nghĩa). */
  label: string;
  format?: (v: number) => string;
}) {
  const paths = segments(points);
  const known = points.filter((p): p is { label: string; value: number } => p.value != null);
  const first = known[0];
  const last = known[known.length - 1];
  const fmt = format ?? ((v: number) => String(v));

  if (paths.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-line bg-card-2 px-4 py-10 text-center text-sm text-muted">
        Không có số liệu trong khoảng này.
      </p>
    );
  }

  return (
    <figure className="m-0">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-40 w-full text-accent"
        role="img"
        aria-label={`${label}: từ ${fmt(first.value)} (${first.label}) tới ${fmt(last.value)} (${last.label})`}
        preserveAspectRatio="none"
      >
        {paths.map((d, i) => (
          <path key={i} d={d} fill="none" stroke="currentColor" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        ))}
      </svg>
      <figcaption className="mt-2 flex items-center justify-between text-xs text-muted">
        <span>{first.label}</span>
        <span className="font-semibold text-ink">
          {fmt(last.value)} <span className="font-normal text-muted">({last.label})</span>
        </span>
        <span>{last.label}</span>
      </figcaption>
    </figure>
  );
}
