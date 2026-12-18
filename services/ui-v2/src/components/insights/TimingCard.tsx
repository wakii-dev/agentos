/**
 * Khối "Thời gian xử lý tự động" (spec insights-ticket-dashboard R-21, §Design 9d): thời gian TRUNG BÌNH (giờ:phút) từ
 * lúc hệ thống thấy ticket đến lần Nhân viên số chuyển trạng thái, và số ticket làm nên số đó — cho "Tổng" (tới lần
 * chuyển cuối) và từng trạng thái đích. Ticket người tự chuyển trên Jira không tính (Jira không trả lịch sử). Mỗi
 * dòng là một nút mở danh sách `timing` với `value` = `total` hoặc tên trạng thái. Danh sách nào cũng do backend
 * trả; FE không tính lại trung bình. `timing = null` ⇒ phòng chưa khai việc chuyển trạng thái ⇒ "Chưa cấu hình".
 * Trên danh sách có thanh xếp chồng dùng chung (`StackedBar`): mỗi trạng thái đích một đoạn, rộng theo thời gian trung bình.
 */
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { fmtHm, moveStatusLabel, openAria } from "@/components/insights/OverviewPanel.messages";
import { NEUTRAL_SWATCH, StackedBar, seriesSwatch, type StackSegment } from "@/components/insights/StackedBar";
import { TIMING_TOTAL, UNKNOWN_MOVE_STATUS, type TicketListTarget, type TimingBlock } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.timing.title", defaultMessage: "Thời gian xử lý tự động", description: "Tiêu đề khối thời gian trung bình Nhân viên số chuyển trạng thái ticket" },
  hint: { id: "misc.insights.tickets.timing.hint", defaultMessage: "Trung bình, ghi giờ:phút, từ lúc hệ thống thấy ticket đến lần Nhân viên số chuyển trạng thái. Ticket người tự chuyển không tính.", description: "Giải thích cách tính của khối thời gian xử lý tự động" },
  total: { id: "misc.insights.tickets.timing.total", defaultMessage: "Tổng (tới lần chuyển cuối)", description: "Dòng tổng thời gian tới lần chuyển trạng thái cuối cùng" },
  tickets: { id: "misc.insights.tickets.timing.tickets", defaultMessage: "{n} ticket", description: "Số ticket làm nên một số trung bình; {n} = số" },
  tip: { id: "misc.insights.tickets.timing.tip", defaultMessage: "{label} · trung bình {avg} (giờ:phút) · {n} ticket", description: "Tooltip một dòng thời gian trung bình; {avg} = giờ:phút" },
  empty: { id: "misc.insights.tickets.timing.empty", defaultMessage: "Chưa có ticket nào được Nhân viên số chuyển trạng thái trong kỳ này.", description: "Khối thời gian xử lý tự động khi chưa ticket nào được chuyển" },
  list: { id: "misc.insights.tickets.timing.list", defaultMessage: "Thời gian trung bình theo trạng thái", description: "Nhãn a11y danh sách thời gian trung bình theo trạng thái" },
  bar: { id: "misc.insights.tickets.timing.bar", defaultMessage: "Thời gian trung bình theo trạng thái được chuyển tới", description: "Nhãn a11y thanh xếp chồng thời gian trung bình theo trạng thái Nhân viên số chuyển tới" },
});

type Open = (target: TicketListTarget) => void;

export function TimingCard({ block, onOpen }: { block: TimingBlock | null | undefined; onOpen: Open }) {
  const rows = block
    ? [
        { id: TIMING_TOTAL, label: t(MSG.total), stat: block.total, total: true, swatch: null as string | null },
        ...block.statuses.map((s, i) => ({
          id: s.status, label: moveStatusLabel(s.status), stat: s, total: false,
          swatch: s.status === UNKNOWN_MOVE_STATUS ? NEUTRAL_SWATCH : seriesSwatch(i),
        })),
      ].map((r) => ({ ...r, avg: fmtHm(r.stat.avg_seconds), n: fmtNumber(r.stat.count) }))
    : [];
  const tipOf = (r: (typeof rows)[number]) => t(MSG.tip, { label: r.label, avg: r.avg, n: r.n });
  const open = (id: string) => onOpen({ metric: "timing", value: id, period: "current" });
  // Thanh = các trạng thái đích, rộng theo số giây trung bình (dòng Tổng không có đoạn: nó không phải một trạng thái).
  const segments: StackSegment[] = rows.filter((r) => !r.total && r.swatch).map((r) => ({
    id: r.id, weight: r.stat.avg_seconds ?? 0, text: r.avg, swatch: r.swatch as string, tip: tipOf(r), label: tipOf(r),
    onClick: () => open(r.id), testId: `timing-seg-${r.id}`,
  }));
  return (
    <OverviewCard title={t(MSG.title)} configured={block != null} testId="block-timing">
      {block && block.total.count === 0 && block.statuses.length === 0 ? (
        <EmptyLine text={t(MSG.empty)} />
      ) : (
        <>
          <p className="text-xs text-muted">{t(MSG.hint)}</p>
          <StackedBar segments={segments} testId="timing-bar" ariaLabel={t(MSG.bar)} />
          <ul className="flex flex-col gap-0.5" aria-label={t(MSG.list)}>
            {rows.map((r) => {
              const tip = tipOf(r);
              return (
                <li key={r.id}>
                  <HoverTip
                    tip={tip}
                    label={openAria(tip)}
                    onClick={() => open(r.id)}
                    testId={r.total ? "timing-total" : `timing-status-${r.id}`}
                    className="grid w-full grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-3 rounded-lg px-1 py-1 text-left text-sm hover:bg-card-2"
                  >
                    <span className={`min-w-0 break-words [overflow-wrap:anywhere] ${r.total ? "font-semibold text-ink" : "text-ink"}`} data-i18n={r.total ? undefined : "user-content"}>
                      {r.swatch && <span aria-hidden="true" className={`mr-2 inline-block h-2.5 w-2.5 rounded-sm ${r.swatch}`} />}
                      {r.label}
                    </span>
                    <span className="font-semibold text-ink" data-testid={`${r.total ? "timing-total" : `timing-status-${r.id}`}-avg`}>{r.avg}</span>
                    <span className="min-w-[4.5rem] text-right text-xs text-muted">{t(MSG.tickets, { n: r.n })}</span>
                  </HoverTip>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </OverviewCard>
  );
}
