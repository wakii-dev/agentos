/**
 * Vòng "Kết quả lượt chạy" của dashboard nền tảng (spec platform-overview-dashboard R-4, R-9): bốn nhóm cộng lại bằng
 * tổng số lượt trong kỳ (mỗi lượt đúng một nhóm). Vẽ bằng vòng tròn + `stroke-dasharray` (một nhóm chiếm 100% vẫn đúng,
 * không như cung `A` suy biến). Ở giữa là tỉ lệ trọn luồng; bên cạnh là chú thích có số lượt và tỉ lệ từng nhóm.
 * Màu chỉ là phụ: tên nhóm và con số luôn có chữ.
 */
import { cn, fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { OUTCOMES } from "@/components/insights/platform/chartParts";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { fmtPct, shareOf } from "@/components/insights/platform/platformFormat";
import type { PlatformOutcomes } from "@/lib/insightsPlatformApi";

const R = 52;
const STROKE = 18;
const SIZE = 140;
const C = 2 * Math.PI * R;

export function OutcomeDonut({ outcomes }: { outcomes: PlatformOutcomes }) {
  const total = outcomes.full_auto + outcomes.human + outcomes.running + outcomes.failed;
  const title = t(MSG.donutTitle);
  const lines = OUTCOMES.map((o) => ({
    o,
    count: outcomes[o.key],
    pct: fmtPct(shareOf(outcomes[o.key], total)),
    label: t(o.label),
  }));
  const aria = `${title}: ${lines.map((l) => t(MSG.outcomeLine, { label: l.label, count: fmtNumber(l.count), pct: l.pct })).join(", ")}`;
  const arcs = lines.reduce<{ len: number; at: number }[]>((acc, { count }) => {
    const prev = acc[acc.length - 1];
    acc.push({ len: total ? (count / total) * C : 0, at: prev ? prev.at + prev.len : 0 });
    return acc;
  }, []);
  return (
    <OverviewCard title={title} testId="platform-outcomes" className="h-full">
      {total === 0 ? (
        <EmptyLine text={t(MSG.chartEmpty)} />
      ) : (
        <div className="my-auto flex flex-wrap items-center justify-center gap-x-6 gap-y-4">
          <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="img" aria-label={aria} className="h-36 w-36 shrink-0" data-testid="platform-donut">
            <g transform={`rotate(-90 ${SIZE / 2} ${SIZE / 2})`}>
              {lines.map(({ o }, i) => {
                const { len, at } = arcs[i];
                return len > 0 ? (
                  <circle
                    key={o.key} cx={SIZE / 2} cy={SIZE / 2} r={R} fill="none" strokeWidth={STROKE}
                    strokeDasharray={`${len} ${C - len}`} strokeDashoffset={-at} className={o.stroke}
                  />
                ) : null;
              })}
            </g>
            <text x={SIZE / 2} y={SIZE / 2 + 2} textAnchor="middle" fontSize={20} fontWeight={700} className="fill-ink">
              {fmtPct(shareOf(outcomes.full_auto, total))}
            </text>
            <text x={SIZE / 2} y={SIZE / 2 + 16} textAnchor="middle" fontSize={9} className="fill-muted">{t(MSG.donutCenter)}</text>
          </svg>
          <ul className="flex min-w-0 flex-1 flex-col gap-2 text-xs text-muted">
            {lines.map(({ o, count, pct, label }) => (
              <li key={o.key} data-testid={`platform-outcome-${o.key}`} className="flex items-start gap-2">
                <span aria-hidden="true" className={cn("mt-1 inline-block h-2.5 w-2.5 shrink-0 rounded-sm", o.bg)} />
                <span className="min-w-0">
                  {label}
                  <span className="block text-sm font-bold tabular-nums text-ink">
                    {pct} <span className="text-xs font-normal text-muted">({fmtNumber(count)})</span>
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </OverviewCard>
  );
}
