/**
 * Khối "Trạng thái Jira" (spec insights-ticket-dashboard R-17, §Design 9a): số ticket của kỳ theo từng trạng thái TRÊN
 * JIRA, đọc từ Jira lúc dựng màn, cộng dòng "Không đọc được" (Jira không trả — không lấy trạng thái cũ thay vào) và
 * dòng "Đọc lúc HH:mm" để người đọc biết số này mới đến đâu. Mỗi dòng là một nút mở danh sách `jira_status` với
 * `value` = tên trạng thái hoặc `__unread__`. Tên trạng thái là dữ liệu của Jira, không dịch. `null` ⇒ "Chưa cấu hình".
 * Trên danh sách có thanh xếp chồng dùng chung (`StackedBar`) chia theo cùng các dòng đó.
 */
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { MSG as SHARED, fmtClock, openAria } from "@/components/insights/OverviewPanel.messages";
import { NEUTRAL_SWATCH, StackedBar, seriesSwatch, type StackSegment } from "@/components/insights/StackedBar";
import { pct } from "@/components/insights/format";
import { JIRA_UNREAD, type JiraStatusBlock, type TicketListTarget } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.jira.title", defaultMessage: "Trạng thái Jira", description: "Tiêu đề khối số ticket theo trạng thái trên Jira" },
  readAt: { id: "misc.insights.tickets.jira.read-at", defaultMessage: "Đọc lúc {time}", description: "Giờ:phút đọc trạng thái từ Jira; {time} = HH:mm" },
  tip: { id: "misc.insights.tickets.jira.tip", defaultMessage: "{status} · {n} ticket · {pct}", description: "Tooltip một trạng thái Jira; {pct} = tỉ lệ trên số ticket của kỳ" },
  list: { id: "misc.insights.tickets.jira.list", defaultMessage: "Số ticket theo trạng thái Jira", description: "Nhãn a11y danh sách trạng thái Jira" },
  bar: { id: "misc.insights.tickets.jira.bar", defaultMessage: "Tỉ lệ ticket theo trạng thái Jira", description: "Nhãn a11y thanh xếp chồng tỉ lệ ticket theo trạng thái Jira" },
});

type Open = (target: TicketListTarget) => void;

export function JiraStatusCard({ block, onOpen }: { block: JiraStatusBlock | null | undefined; onOpen: Open }) {
  const total = block ? block.groups.reduce((sum, g) => sum + g.count, 0) + block.unread : 0;
  const time = fmtClock(block?.read_at);
  const rows = [
    ...(block?.groups ?? []).map((g, i) => ({ id: g.status, label: g.status, count: g.count, unread: false, swatch: seriesSwatch(i) })),
    ...(block ? [{ id: JIRA_UNREAD, label: t(SHARED.jiraUnread), count: block.unread, unread: true, swatch: NEUTRAL_SWATCH }] : []),
  ].map((r) => ({ ...r, tip: t(MSG.tip, { status: r.label, n: fmtNumber(r.count), pct: pct(total > 0 ? r.count / total : null) }) }));
  const open = (id: string) => onOpen({ metric: "jira_status", value: id, period: "current" });
  const segments: StackSegment[] = rows.map((r) => ({
    id: r.id, weight: r.count, text: fmtNumber(r.count), swatch: r.swatch, tip: r.tip, label: r.tip,
    onClick: () => open(r.id), testId: r.unread ? "jira-seg-unread" : `jira-seg-${r.id}`,
  }));
  return (
    <OverviewCard
      title={t(MSG.title)}
      configured={block != null}
      testId="block-jira"
      aside={time ? <span className="text-xs text-muted" data-testid="jira-read-at">{t(MSG.readAt, { time })}</span> : undefined}
    >
      {total === 0 ? (
        <EmptyLine />
      ) : (
        <>
          <StackedBar segments={segments} total={total} testId="jira-bar" ariaLabel={t(MSG.bar)} />
          <ul className="flex flex-col gap-0.5" aria-label={t(MSG.list)}>
            {rows.map((r) => (
              <li key={r.id}>
                <HoverTip
                  tip={r.tip}
                  label={openAria(r.tip)}
                  onClick={() => open(r.id)}
                  testId={r.unread ? "jira-unread" : `jira-status-${r.id}`}
                  className="flex w-full items-center gap-2 rounded-lg px-1 py-1 text-left text-sm hover:bg-card-2"
                >
                  <span aria-hidden="true" className={`h-2.5 w-2.5 shrink-0 rounded-sm ${r.swatch}`} />
                  <span className={`min-w-0 flex-1 break-words [overflow-wrap:anywhere] ${r.unread ? "text-muted" : "text-ink"}`} data-i18n={r.unread ? undefined : "user-content"}>{r.label}</span>
                  <span className="font-semibold text-ink">{fmtNumber(r.count)}</span>
                </HoverTip>
              </li>
            ))}
          </ul>
        </>
      )}
    </OverviewCard>
  );
}
