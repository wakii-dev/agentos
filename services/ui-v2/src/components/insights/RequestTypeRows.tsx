/**
 * Phần "Top 5 loại yêu cầu" của khối dự án + loại yêu cầu (spec insights-ticket-dashboard §Design 2, 3, 7). Mỗi dòng
 * theo mockup: hàng 1 = mã + tên (cắt bớt, đủ chữ ở `title`) bên trái; bên phải số kỳ này đậm, "kỳ trước N" nhạt và
 * nhãn chênh TUYỆT ĐỐI "▲ 16" ("mới" viền khi kỳ trước 0, không nhãn khi bằng nhau); hàng 2 = thanh trên nền nhạt
 * cả bề ngang. Top 5 và thứ tự do backend chọn; dòng "x / y ticket đã phân loại" + nút "N chưa phân loại".
 */
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine } from "@/components/insights/OverviewCard";
import { openAria } from "@/components/insights/OverviewPanel.messages";
import {
  Bar, DeltaPill, MSG as PARTS, MutedNumber, absoluteDelta, periodTip, type Open, type PeriodLabels,
} from "@/components/insights/ProjectsAndTypes.parts";
import { pct } from "@/components/insights/format";
import { UNCLASSIFIED, type RequestTypeCount, type RequestTypesBlock, type TicketPeriod } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  heading: { id: "misc.insights.tickets.types.heading", defaultMessage: "Top 5 loại yêu cầu", description: "Tiêu đề phần loại yêu cầu" },
  typeTip: { id: "misc.insights.tickets.types.tip", defaultMessage: "{name} · Kỳ này: {now} · Kỳ trước: {before}", description: "Tooltip một loại yêu cầu; {name} = mã và tên đầy đủ" },
  noName: { id: "misc.insights.tickets.types.no-name", defaultMessage: "{code} · chưa có tên", description: "Loại yêu cầu không có tên đầy đủ; {code} = mã loại" },
  classified: { id: "misc.insights.tickets.types.classified", defaultMessage: "{x} / {y} ticket đã phân loại", description: "Số ticket đã phân loại trên tổng" },
  unclassified: { id: "misc.insights.tickets.types.unclassified", defaultMessage: "{n} chưa phân loại", description: "Nút: số ticket chưa phân loại" },
  unclassifiedTip: { id: "misc.insights.tickets.types.unclassified-tip", defaultMessage: "Chưa phân loại · {n} ticket · {pct}", description: "Tooltip ticket chưa phân loại" },
});

/**
 * Nhãn của một loại: `name` là tên quy trình (qua `workflowDisplayName` — một đường cho chữ "tên quy trình") và có
 * thể đã chứa mã (vd "SR-08.1 - Xuất data") ⇒ không lặp mã; chưa chứa ⇒ "mã tên"; không có tên ⇒ chỉ mã.
 */
export function requestTypeLabel(r: Pick<RequestTypeCount, "code" | "name">): string {
  if (!(r.name ?? "").trim()) return r.code;
  const name = workflowDisplayName(r.name).text;
  return name.includes(r.code) ? name : `${r.code} ${name}`;
}

export function TypesHeading() {
  return <h4 className="text-xs font-medium uppercase tracking-wide text-muted">{t(MSG.heading)}</h4>;
}

export function RequestTypeRows({ block, labels, onOpen }: { block: RequestTypesBlock; labels: PeriodLabels; onOpen: Open }) {
  const all = block.classified + block.unclassified;
  const max = Math.max(0, ...block.top.map((r) => r.count));
  const open = (code: string, period: TicketPeriod) => onOpen({ metric: "request_type", value: code, period });
  const unTip = t(MSG.unclassifiedTip, { n: fmtNumber(block.unclassified), pct: pct(all > 0 ? block.unclassified / all : null) });
  return (
    <div className="flex flex-col gap-2">
      {block.top.length === 0 ? (
        <EmptyLine />
      ) : (
        <ul className="flex flex-col gap-1">
          {block.top.map((r) => {
            const label = requestTypeLabel(r);
            const full = (r.name ?? "").trim() ? label : t(MSG.noName, { code: r.code });
            const tip = t(MSG.typeTip, { name: full, now: fmtNumber(r.count), before: fmtNumber(r.previous) });
            const beforeTip = periodTip(full, "previous", labels, r.previous);
            const delta = absoluteDelta(r.count, r.previous);
            return (
              <li key={r.code} className="flex flex-col" data-testid={`type-${r.code}`}>
                <div className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-sm text-ink" title={label} data-i18n="user-content" data-testid={`type-label-${r.code}`}>
                    {label}
                  </span>
                  <HoverTip
                    tip={tip}
                    label={openAria(tip)}
                    onClick={() => open(r.code, "current")}
                    testId={`type-count-${r.code}`}
                    className="rounded-lg px-1 text-sm font-bold text-ink hover:text-accent"
                  >
                    {fmtNumber(r.count)}
                  </HoverTip>
                  <MutedNumber tip={beforeTip} onClick={() => open(r.code, "previous")} testId={`type-previous-${r.code}`}>
                    {t(PARTS.previous, { n: fmtNumber(r.previous) })}
                  </MutedNumber>
                  {delta && (
                    <DeltaPill
                      delta={delta}
                      subject={label}
                      now={r.count}
                      before={r.previous}
                      tone="bg-card-2 text-ink"
                      onClick={() => open(r.code, "current")}
                      testId={`type-delta-${r.code}`}
                    />
                  )}
                </div>
                <div className="relative flex items-center">
                  <span aria-hidden="true" className="absolute inset-x-0 h-2.5 rounded-sm bg-card-2" />
                  <Bar tip={tip} n={r.count} max={max} tone="bg-accent" onClick={() => open(r.code, "current")} testId={`type-bar-${r.code}`} />
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span>{t(MSG.classified, { x: fmtNumber(block.classified), y: fmtNumber(all) })}</span>
        <HoverTip
          tip={unTip}
          label={openAria(unTip)}
          onClick={() => onOpen({ metric: "request_type", value: UNCLASSIFIED, period: "current" })}
          testId="type-unclassified"
          className="rounded-lg px-1 font-semibold text-ink underline hover:text-accent"
        >
          {t(MSG.unclassified, { n: fmtNumber(block.unclassified) })}
        </HoverTip>
      </p>
    </div>
  );
}
