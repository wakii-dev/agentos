/**
 * Phần "Theo dự án" của khối dự án + loại yêu cầu (spec insights-ticket-dashboard §Design 2, 3, 7). Mỗi dòng theo
 * mockup: tên · hai thanh xếp chồng (kỳ này / kỳ trước) · số kỳ này đậm + nhãn "▲ 45%" cùng hàng, dưới là
 * "kỳ trước 172". Số kỳ này và "kỳ trước N" là hai nút mở danh sách của đúng kỳ đó. Chỉ dự án tăng nhanh nhất có
 * nhãn đậm, còn lại trung tính (tăng ticket không tốt cũng không xấu — §Design 7). Danh sách dự án lấy từ dữ liệu.
 */
import { cn, fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine } from "@/components/insights/OverviewCard";
import { MSG as SHARED, openAria } from "@/components/insights/OverviewPanel.messages";
import {
  Bar, DeltaPill, MSG as PARTS, MutedNumber, percentDelta, periodTip, type Open, type PeriodLabels,
} from "@/components/insights/ProjectsAndTypes.parts";
import type { ProjectCount, TicketPeriod } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  heading: { id: "misc.insights.tickets.projects.heading", defaultMessage: "Theo dự án", description: "Tiêu đề phần dự án khi chưa cấu hình (không có tổng)" },
  headingTotal: { id: "misc.insights.tickets.projects.heading-total", defaultMessage: "Theo dự án · tổng {total}, kỳ trước {previous}", description: "Tiêu đề phần dự án; {total}/{previous} = tổng ticket các dự án kỳ này / kỳ trước" },
});

/** Dự án tăng nhanh nhất (theo tỉ lệ, chỉ dự án có kỳ trước > 0 và đang tăng); hoà ⇒ dự án đứng trước. */
export function fastestGrower(projects: ProjectCount[]): string | null {
  let best: { key: string; ratio: number } | null = null;
  for (const p of projects) {
    if (p.previous <= 0 || p.count <= p.previous) continue;
    const ratio = (p.count - p.previous) / p.previous;
    if (best === null || ratio > best.ratio) best = { key: p.key, ratio };
  }
  return best?.key ?? null;
}

/**
 * Tiêu đề phần dự án; tổng = cộng các dòng backend trả (mỗi ticket thuộc đúng một dự án — §Design 2). Phần chưa
 * cấu hình (`null`) không ghi tổng: "Chưa cấu hình" không phải 0 (R-10).
 */
export function ProjectsHeading({ projects }: { projects: ProjectCount[] | null }) {
  const sum = (rows: ProjectCount[], pick: (p: ProjectCount) => number) => rows.reduce((acc, p) => acc + pick(p), 0);
  return (
    <h4 className="text-xs font-medium uppercase tracking-wide text-muted" data-testid="projects-heading">
      {projects === null
        ? t(MSG.heading)
        : t(MSG.headingTotal, { total: fmtNumber(sum(projects, (p) => p.count)), previous: fmtNumber(sum(projects, (p) => p.previous)) })}
    </h4>
  );
}

function Legend() {
  const items = [
    { label: t(SHARED.current), tone: "bg-accent" },
    { label: t(SHARED.previous), tone: "bg-line-field" },
  ];
  return (
    <ul className="flex flex-wrap gap-4 text-xs text-muted" data-testid="projects-legend">
      {items.map((it) => (
        <li key={it.label} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={cn("h-2.5 w-2.5 rounded-sm", it.tone)} />
          {it.label}
        </li>
      ))}
    </ul>
  );
}

export function ProjectRows({ projects, labels, onOpen }: { projects: ProjectCount[]; labels: PeriodLabels; onOpen: Open }) {
  if (projects.length === 0) return <EmptyLine />;
  const max = Math.max(...projects.map((p) => Math.max(p.count, p.previous)));
  const fastest = fastestGrower(projects);
  const open = (key: string, period: TicketPeriod) => onOpen({ metric: "project", value: key, period });
  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col gap-2">
        {projects.map((p) => {
          const delta = percentDelta(p.count, p.previous);
          const nowTip = periodTip(p.key, "current", labels, p.count);
          const beforeTip = periodTip(p.key, "previous", labels, p.previous);
          return (
            <li key={p.key} className="grid grid-cols-[4rem_minmax(0,1fr)_auto] items-center gap-3" data-testid={`project-${p.key}`}>
              <span className="truncate text-sm font-semibold text-ink" title={p.key} data-i18n="user-content">{p.key}</span>
              <div className="flex min-w-0 flex-col">
                <Bar tip={nowTip} n={p.count} max={max} tone="bg-accent" onClick={() => open(p.key, "current")} />
                <Bar tip={beforeTip} n={p.previous} max={max} tone="bg-line-field" onClick={() => open(p.key, "previous")} />
              </div>
              <div className="flex flex-col items-end">
                <div className="flex items-center gap-2">
                  <HoverTip
                    tip={nowTip}
                    label={openAria(nowTip)}
                    onClick={() => open(p.key, "current")}
                    testId={`project-count-${p.key}`}
                    className="rounded-lg px-1 text-xl font-bold leading-tight text-ink hover:text-accent"
                  >
                    {fmtNumber(p.count)}
                  </HoverTip>
                  {delta && (
                    <DeltaPill
                      delta={delta}
                      subject={p.key}
                      now={p.count}
                      before={p.previous}
                      tone={p.key === fastest ? "bg-ink text-card" : "bg-card-2 text-muted"}
                      onClick={() => open(p.key, "current")}
                      testId={`project-delta-${p.key}`}
                    />
                  )}
                </div>
                <MutedNumber tip={beforeTip} onClick={() => open(p.key, "previous")} testId={`project-previous-${p.key}`}>
                  {t(PARTS.previous, { n: fmtNumber(p.previous) })}
                </MutedNumber>
              </div>
            </li>
          );
        })}
      </ul>
      <Legend />
    </div>
  );
}
