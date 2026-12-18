/**
 * Khối "Trạng thái Jira" (spec insights-ticket-dashboard R-17, §Design 9a): số ticket của kỳ theo từng trạng thái TRÊN
 * JIRA, đọc từ Jira lúc dựng màn, cộng dòng "Không đọc được" (Jira không trả — không lấy trạng thái cũ thay vào) và
 * dòng "Đọc lúc HH:mm" để người đọc biết số này mới đến đâu. Mỗi dòng là một nút mở danh sách `jira_status` với
 * `value` = tên trạng thái hoặc `__unread__`. Tên trạng thái là dữ liệu của Jira, không dịch. `null` ⇒ "Chưa cấu hình".
 */
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { MSG as SHARED, fmtClock, openAria } from "@/components/insights/OverviewPanel.messages";
import { pct } from "@/components/insights/format";
import { JIRA_UNREAD, type JiraStatusBlock, type TicketListTarget } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.jira.title", defaultMessage: "Trạng thái Jira", description: "Tiêu đề khối số ticket theo trạng thái trên Jira" },
  readAt: { id: "misc.insights.tickets.jira.read-at", defaultMessage: "Đọc lúc {time}", description: "Giờ:phút đọc trạng thái từ Jira; {time} = HH:mm" },
  tip: { id: "misc.insights.tickets.jira.tip", defaultMessage: "{status} · {n} ticket · {pct}", description: "Tooltip một trạng thái Jira; {pct} = tỉ lệ trên số ticket của kỳ" },
  list: { id: "misc.insights.tickets.jira.list", defaultMessage: "Số ticket theo trạng thái Jira", description: "Nhãn a11y danh sách trạng thái Jira" },
});

type Open = (target: TicketListTarget) => void;

export function JiraStatusCard({ block, onOpen }: { block: JiraStatusBlock | null | undefined; onOpen: Open }) {
  const total = block ? block.groups.reduce((sum, g) => sum + g.count, 0) + block.unread : 0;
  const time = fmtClock(block?.read_at);
  const rows = [
    ...(block?.groups ?? []).map((g) => ({ id: g.status, label: g.status, count: g.count, unread: false })),
    ...(block ? [{ id: JIRA_UNREAD, label: t(SHARED.jiraUnread), count: block.unread, unread: true }] : []),
  ];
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
        <ul className="flex flex-col gap-0.5" aria-label={t(MSG.list)}>
          {rows.map((r) => {
            const tip = t(MSG.tip, { status: r.label, n: fmtNumber(r.count), pct: pct(total > 0 ? r.count / total : null) });
            return (
              <li key={r.id}>
                <HoverTip
                  tip={tip}
                  label={openAria(tip)}
                  onClick={() => onOpen({ metric: "jira_status", value: r.id, period: "current" })}
                  testId={r.unread ? "jira-unread" : `jira-status-${r.id}`}
                  className="flex w-full items-center gap-2 rounded-lg px-1 py-1 text-left text-sm hover:bg-card-2"
                >
                  <span className={`min-w-0 flex-1 break-words [overflow-wrap:anywhere] ${r.unread ? "text-muted" : "text-ink"}`} data-i18n={r.unread ? undefined : "user-content"}>{r.label}</span>
                  <span className="font-semibold text-ink">{fmtNumber(r.count)}</span>
                </HoverTip>
              </li>
            );
          })}
        </ul>
      )}
    </OverviewCard>
  );
}
