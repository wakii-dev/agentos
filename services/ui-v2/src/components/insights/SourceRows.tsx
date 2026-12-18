/**
 * Bảng dòng gốc của ngăn nguồn (spec insights-ticket-dashboard R-6): mã ticket mở Jira ở tab mới
 * (`rel="noopener noreferrer"`), tiêu đề (chữ thuần; thiếu ⇒ "Chưa có tiêu đề"), thời điểm, trạng thái + nguyên nhân
 * (nhãn qua `failedReasonLabel`, cùng bảng nhãn với tab Cần xử lý), link ca làm `/runs/<id>` hoặc tab Phiếu duyệt
 * lọc theo mã ticket. Backend trả `run_id`/`approval_id` = `null` khi người xem không mở được ⇒ không hiện link.
 */
import { Link } from "react-router-dom";
import { ExternalLink } from "lucide-react";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";
import { failedReasonLabel } from "@/components/approvals/FailedRunsPanel.messages";
import { stateLabel } from "@/components/insights/OverviewPanel.messages";
import type { TicketItem } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  caption: { id: "misc.insights.tickets.rows.caption", defaultMessage: "Dòng gốc của số này", description: "Caption (sr-only) bảng dòng nguồn" },
  colTicket: { id: "misc.insights.tickets.rows.col-ticket", defaultMessage: "Ticket", description: "Cột mã ticket" },
  colTitle: { id: "misc.insights.tickets.rows.col-title", defaultMessage: "Tiêu đề", description: "Cột tiêu đề ticket" },
  colAt: { id: "misc.insights.tickets.rows.col-at", defaultMessage: "Thời điểm", description: "Cột thời điểm của dòng" },
  colState: { id: "misc.insights.tickets.rows.col-state", defaultMessage: "Trạng thái", description: "Cột trạng thái / nguyên nhân" },
  colOpen: { id: "misc.insights.tickets.rows.col-open", defaultMessage: "Mở", description: "Cột liên kết ca làm / phiếu duyệt" },
  noTitle: { id: "misc.insights.tickets.rows.no-title", defaultMessage: "Chưa có tiêu đề", description: "Ticket chưa đọc được tiêu đề" },
  noKey: { id: "misc.insights.tickets.rows.no-key", defaultMessage: "Không có mã", description: "Dòng không gắn mã ticket" },
  jiraAria: { id: "misc.insights.tickets.rows.jira-aria", defaultMessage: "Mở ticket {key} trên Jira (tab mới)", description: "aria-label link Jira" },
  run: { id: "misc.insights.tickets.rows.run", defaultMessage: "Ca làm", description: "Link mở ca làm" },
  runAria: { id: "misc.insights.tickets.rows.run-aria", defaultMessage: "Mở ca làm của ticket {key}", description: "aria-label link ca làm" },
  approval: { id: "misc.insights.tickets.rows.approval", defaultMessage: "Phiếu duyệt", description: "Link mở danh sách phiếu duyệt của ticket" },
  approvalAria: { id: "misc.insights.tickets.rows.approval-aria", defaultMessage: "Mở phiếu duyệt của ticket {key}", description: "aria-label link phiếu duyệt" },
  decidedBy: { id: "misc.insights.tickets.rows.decided-by", defaultMessage: "người quyết {who}", description: "Người quyết phiếu; {who} = định danh" },
});

const LINK = "rounded text-accent underline hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Tab Phiếu duyệt theo kết quả của dòng, lọc theo mã ticket (`?q=` → bộ lọc `ticket` của `useApprovalFilters`). */
export function approvalHref(item: TicketItem): string {
  const tab = item.state === "rejected" ? "rejected" : item.state === "approved" ? "approved" : "all";
  const p = new URLSearchParams({ tab });
  if (item.ticket_key) p.set("q", item.ticket_key);
  return `/approvals?${p.toString()}`;
}

function detailOf(item: TicketItem): string {
  const parts: string[] = [];
  if (item.reason_code) parts.push(failedReasonLabel(item.reason_code));
  if (item.workflow_name) parts.push(workflowDisplayName(item.workflow_name).text);
  if (item.step) parts.push(item.step);
  if (item.decided_by) parts.push(t(MSG.decidedBy, { who: item.decided_by }));
  return parts.join(" · ");
}

export function SourceRows({ items }: { items: TicketItem[] }) {
  return (
    <div className="scrollbar-ui overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">{t(MSG.caption)}</caption>
        <thead className="text-xs uppercase tracking-wide text-muted">
          <tr>
            <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colTicket)}</th>
            <th scope="col" className="px-2 py-2">{t(MSG.colTitle)}</th>
            <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colAt)}</th>
            <th scope="col" className="px-2 py-2">{t(MSG.colState)}</th>
            <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colOpen)}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item, i) => {
            const key = item.ticket_key ?? t(MSG.noKey);
            const detail = detailOf(item);
            return (
              <tr key={`${item.ticket_key ?? ""}-${item.at}-${i}`} className="border-t border-line align-top" data-testid="source-row">
                <td className="whitespace-nowrap px-2 py-2 font-semibold">
                  {item.ticket_url && item.ticket_key ? (
                    <a href={item.ticket_url} target="_blank" rel="noopener noreferrer" aria-label={t(MSG.jiraAria, { key })} className={`inline-flex items-center gap-1 ${LINK}`}>
                      <span data-i18n="user-content">{key}</span>
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    </a>
                  ) : (
                    <span className="text-ink" data-i18n="user-content">{key}</span>
                  )}
                </td>
                <td className="px-2 py-2 break-words [overflow-wrap:anywhere]">
                  {item.title ? <span className="text-ink" data-i18n="user-content">{item.title}</span> : <span className="text-muted">{t(MSG.noTitle)}</span>}
                </td>
                <td className="whitespace-nowrap px-2 py-2 text-muted">{fmtDateTime(item.at)}</td>
                <td className="px-2 py-2">
                  <span className="text-ink">{stateLabel(item.state)}</span>
                  {detail && <span className="block text-xs text-muted break-words [overflow-wrap:anywhere]">{detail}</span>}
                </td>
                <td className="whitespace-nowrap px-2 py-2">
                  <span className="flex flex-col gap-1">
                    {item.run_id && (
                      <Link to={`/runs/${encodeURIComponent(item.run_id)}`} aria-label={t(MSG.runAria, { key })} className={LINK}>{t(MSG.run)}</Link>
                    )}
                    {item.approval_id && (
                      <Link to={approvalHref(item)} aria-label={t(MSG.approvalAria, { key })} className={LINK}>{t(MSG.approval)}</Link>
                    )}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
