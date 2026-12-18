/**
 * Hai "Top quy trình" cạnh nhau của dashboard nền tảng (spec platform-overview-dashboard R-7, R-9): "chạy tự động"
 * (`top_workflows_auto`: quy trình có lịch đang bật, chỉ tính lượt chạy theo lịch) và "kích hoạt" (`top_workflows_manual`:
 * lượt do người hoặc sự kiện kích hoạt, ngoài lịch). Mỗi ô tối đa 10 quy trình nhiều lượt nhất (backend chọn và sắp
 * xếp), độ dài thanh = số lượt cùng thang trong ô, màu = kết quả (trọn luồng / có người / lỗi, phần còn lại là đang
 * chạy). Mỗi ô có trạng thái rỗng và testId riêng. Tên phòng và pháp nhân tra từ bảng của chính phản hồi
 * (`departments`, `tenants`). `top_workflows` (gộp cả hai) vẫn nằm trong hợp đồng nhưng không còn khối nào dùng.
 */
import { fmtNumber } from "@/lib/format";
import { t, type MessageDescriptor } from "@/lib/i18n";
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

function TopList({ id, title, sub, empty, listAria, rows, summary }: {
  /** `auto` | `manual`: ghép vào testId (`platform-top-<id>`, hàng `platform-top-<id>-<workflow id>`). */
  id: string;
  title: MessageDescriptor;
  sub: MessageDescriptor;
  empty: MessageDescriptor;
  listAria: MessageDescriptor;
  rows: PlatformTopWorkflow[];
  summary: PlatformSummary;
}) {
  const max = maxOf(rows.map((w) => w.runs));
  return (
    <OverviewCard title={t(title)} aside={<Sub>{t(sub)}</Sub>} testId={`platform-top-${id}`}>
      {rows.length === 0 ? (
        <EmptyLine text={t(empty)} />
      ) : (
        <ol aria-label={t(listAria)} className="flex flex-col gap-2.5">
          {rows.map((w) => {
            const where = [nameOf(summary.departments, w.department), nameOf(summary.tenants, w.tenant)].join(" · ");
            const tip = t(MSG.topRowAria, {
              name: w.name, runs: fmtNumber(w.runs), auto: fmtNumber(w.full_auto), human: fmtNumber(w.human), failed: fmtNumber(w.failed),
            });
            return (
              <li key={w.id} data-testid={`platform-top-${id}-${w.id}`} title={tip} className="flex flex-col gap-1">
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

export function TopWorkflows({ summary }: { summary: PlatformSummary }) {
  return (
    <div className="grid items-stretch gap-4 lg:grid-cols-2" data-testid="platform-row-top">
      <TopList
        id="auto" title={MSG.topAutoTitle} sub={MSG.topAutoSub} empty={MSG.topAutoEmpty} listAria={MSG.topAutoListAria}
        rows={summary.top_workflows_auto} summary={summary}
      />
      <TopList
        id="manual" title={MSG.topManualTitle} sub={MSG.topManualSub} empty={MSG.topManualEmpty} listAria={MSG.topManualListAria}
        rows={summary.top_workflows_manual} summary={summary}
      />
    </div>
  );
}
