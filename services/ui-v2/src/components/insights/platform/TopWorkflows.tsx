/**
 * "Top quy trình" của dashboard nền tảng (spec platform-overview-dashboard R-7, R-9): tối đa 10 quy trình nhiều lượt
 * nhất (backend chọn và sắp xếp), độ dài thanh = số lượt cùng thang với nhau, màu = kết quả (trọn luồng / có người /
 * lỗi, phần còn lại là đang chạy). Tên phòng và pháp nhân tra từ bảng của chính phản hồi (`departments`, `tenants`).
 */
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { OUTCOMES, SegBar, Sub } from "@/components/insights/platform/chartParts";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { maxOf, nameOf } from "@/components/insights/platform/platformFormat";
import type { PlatformSummary, PlatformTopWorkflow } from "@/lib/insightsPlatformApi";

const FILL = Object.fromEntries(OUTCOMES.map((o) => [o.key, o.fill])) as Record<(typeof OUTCOMES)[number]["key"], string>;

function segmentsOf(w: PlatformTopWorkflow) {
  const running = Math.max(0, w.runs - w.full_auto - w.human - w.failed);
  return [
    { value: w.full_auto, fill: FILL.full_auto }, { value: w.human, fill: FILL.human },
    { value: running, fill: FILL.running }, { value: w.failed, fill: FILL.failed },
  ];
}

export function TopWorkflows({ summary }: { summary: PlatformSummary }) {
  const rows = summary.top_workflows;
  const max = maxOf(rows.map((w) => w.runs));
  return (
    <OverviewCard title={t(MSG.topTitle)} aside={<Sub>{t(MSG.topSub)}</Sub>} testId="platform-top">
      {rows.length === 0 ? (
        <EmptyLine text={t(MSG.chartEmpty)} />
      ) : (
        <ol aria-label={t(MSG.topListAria)} className="flex flex-col gap-2.5">
          {rows.map((w) => {
            const where = [nameOf(summary.departments, w.department), nameOf(summary.tenants, w.tenant)].join(" · ");
            const tip = t(MSG.topRowAria, {
              name: w.name, runs: fmtNumber(w.runs), auto: fmtNumber(w.full_auto), human: fmtNumber(w.human), failed: fmtNumber(w.failed),
            });
            return (
              <li key={w.id} data-testid={`platform-top-${w.id}`} title={tip} className="flex flex-col gap-1">
                <div className="flex items-baseline justify-between gap-2 text-xs">
                  <span className="min-w-0 truncate text-ink" data-i18n="user-content">{w.name}</span>
                  <span className="shrink-0 font-bold tabular-nums text-ink">{fmtNumber(w.runs)}</span>
                </div>
                <SegBar max={max} segments={segmentsOf(w)} />
                <span className="truncate text-xs text-muted" data-i18n="user-content">{where}</span>
              </li>
            );
          })}
        </ol>
      )}
    </OverviewCard>
  );
}
