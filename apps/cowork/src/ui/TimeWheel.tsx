/**
 * Bánh xe cuộn chọn giờ chạy (spec cowork-teach-activate-wizard R-3): hai cột
 * cuộn — giờ (00–23) và phút (bước 5'). Người dùng cuộn/bấm để chọn, không gõ
 * tay. a11y: mỗi cột là listbox, phím ↑/↓ đổi giá trị.
 *
 * Giá trị ra `HH:MM` (2 chữ số). Thuần trình bày: nhận `value` + `onChange`.
 */
import { useId } from "react";

const HOURS = Array.from({ length: 24 }, (_, i) => i);
const MINUTES = Array.from({ length: 12 }, (_, i) => i * 5); // 0,5,…,55
const pad = (n: number) => String(n).padStart(2, "0");

function splitTime(value: string): [number, number] {
  const m = /^(\d{1,2}):(\d{2})$/.exec(value.trim());
  if (!m) return [8, 0];
  return [Math.min(23, Math.max(0, Number(m[1]))), Math.min(59, Math.max(0, Number(m[2])))];
}

/** Một cột cuộn (giờ hoặc phút). */
function WheelColumn({
  label,
  values,
  selected,
  onSelect,
  testid,
}: {
  label: string;
  values: readonly number[];
  selected: number;
  onSelect: (v: number) => void;
  testid: string;
}) {
  const labelId = useId();
  const step = (delta: number) => {
    const i = values.indexOf(selected);
    const base = i === -1 ? 0 : i;
    const next = (base + delta + values.length) % values.length;
    onSelect(values[next]);
  };
  return (
    <div className="flex flex-col items-center gap-1">
      <span id={labelId} className="text-xs font-medium text-muted">{label}</span>
      <ul
        role="listbox"
        aria-labelledby={labelId}
        tabIndex={0}
        data-testid={testid}
        onKeyDown={(e) => {
          if (e.key === "ArrowUp") { e.preventDefault(); step(-1); }
          else if (e.key === "ArrowDown") { e.preventDefault(); step(1); }
        }}
        className="h-28 w-16 overflow-y-auto rounded-xl border border-line bg-card-2 py-1 text-center focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {values.map((v) => (
          <li
            key={v}
            role="option"
            aria-selected={v === selected}
            data-testid={`${testid}-${pad(v)}`}
            onClick={() => onSelect(v)}
            className={`cursor-pointer rounded-lg py-1 text-sm ${
              v === selected ? "bg-accent/15 font-semibold text-accent" : "text-ink hover:bg-card"
            }`}
          >
            {pad(v)}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function TimeWheel({ value, onChange }: { value: string; onChange: (hhmm: string) => void }) {
  const [h, mi] = splitTime(value);
  // Phút không rơi đúng bội 5 (vd từ lịch cũ) vẫn hiện; khi chọn thì về bội 5.
  const selectedMinute = MINUTES.includes(mi) ? mi : MINUTES.reduce((a, b) => (Math.abs(b - mi) < Math.abs(a - mi) ? b : a), 0);
  return (
    <div className="flex items-end gap-3" data-testid="teach-time-wheel">
      <WheelColumn label="Giờ" values={HOURS} selected={h} onSelect={(v) => onChange(`${pad(v)}:${pad(selectedMinute)}`)} testid="time-wheel-hour" />
      <span className="pb-9 text-lg font-semibold text-muted">:</span>
      <WheelColumn label="Phút" values={MINUTES} selected={selectedMinute} onSelect={(v) => onChange(`${pad(h)}:${pad(v)}`)} testid="time-wheel-minute" />
    </div>
  );
}
