/**
 * Bảng dòng gốc của ngăn nguồn (spec insights-ticket-dashboard R-6, R-16, R-17, R-21): mã ticket mở Jira ở tab mới
 * (`rel="noopener noreferrer"`), tiêu đề (chữ thuần; thiếu ⇒ "Chưa có tiêu đề"), thời điểm, "Kết quả" (kết quả xử lý
 * của Nhân viên số) + nguyên nhân (nhãn qua `failedReasonLabel`, cùng bảng nhãn với tab Cần xử lý), link ca làm
 * `/runs/<id>` hoặc tab Phiếu duyệt lọc theo mã ticket. Backend trả `run_id`/`approval_id` = `null` khi người xem
 * không mở được ⇒ không hiện link.
 *
 * Dòng ticket (`TICKET_ROW_METRICS`) có thêm Ngày tạo, Monitor ("Chưa gắn" khi chưa có) và Trạng thái Jira
 * ("Không đọc được" khi Jira không trả, không lấy trạng thái cũ); danh sách `timing` có thêm Tổng thời gian,
 * Trạng thái tới và Chờ duyệt (giờ:phút). Dòng nhắc / phiếu không có các trường ticket nên không dựng cột đó.
 */
import { Link } from "react-router-dom";
import { ExternalLink } from "lucide-react";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";
import { failedReasonLabel } from "@/components/approvals/FailedRunsPanel.messages";
import { MSG as SHARED, fmtHm, moveStatusLabel, reasonLabel, stateLabel } from "@/components/insights/OverviewPanel.messages";
import { TICKET_ROW_METRICS, type TicketItem, type TicketMetric } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  caption: { id: "misc.insights.tickets.rows.caption", defaultMessage: "Dòng gốc của số này", description: "Caption (sr-only) bảng dòng nguồn" },
  colTicket: { id: "misc.insights.tickets.rows.col-ticket", defaultMessage: "Ticket", description: "Cột mã ticket" },
  colTitle: { id: "misc.insights.tickets.rows.col-title", defaultMessage: "Tiêu đề", description: "Cột tiêu đề ticket" },
  colAt: { id: "misc.insights.tickets.rows.col-at", defaultMessage: "Thời điểm", description: "Cột thời điểm của dòng" },
  colState: { id: "misc.insights.tickets.rows.col-state", defaultMessage: "Kết quả", description: "Cột kết quả xử lý / nguyên nhân (trước đây là 'Trạng thái')" },
  colOpen: { id: "misc.insights.tickets.rows.col-open", defaultMessage: "Mở", description: "Cột liên kết ca làm / phiếu duyệt" },
  colCreated: { id: "misc.insights.tickets.rows.col-created", defaultMessage: "Ngày tạo", description: "Cột ngày tạo ticket trên Jira" },
  colMonitor: { id: "misc.insights.tickets.rows.col-monitor", defaultMessage: "Monitor", description: "Cột Monitor (người phụ trách) của ticket" },
  colJira: { id: "misc.insights.tickets.rows.col-jira", defaultMessage: "Trạng thái Jira", description: "Cột trạng thái của ticket trên Jira, đọc lúc mở danh sách" },
  colTotal: { id: "misc.insights.tickets.rows.col-total", defaultMessage: "Tổng thời gian", description: "Cột thời gian từ lúc hệ thống thấy ticket đến lần chuyển trạng thái cuối, giờ:phút" },
  colLast: { id: "misc.insights.tickets.rows.col-last", defaultMessage: "Trạng thái tới", description: "Cột trạng thái mà hệ thống đã chuyển ticket tới ở lần cuối" },
  colWait: { id: "misc.insights.tickets.rows.col-wait", defaultMessage: "Chờ duyệt", description: "Cột thời gian chờ người duyệt trong tổng thời gian, giờ:phút" },
  createdUnknown: { id: "misc.insights.tickets.rows.created-unknown", defaultMessage: "Không rõ ngày tạo", description: "Không đọc được ngày tạo của ticket trên Jira" },
  noWorkerMove: { id: "misc.insights.tickets.rows.no-worker-move", defaultMessage: "Chưa có Nhân viên số chuyển", description: "Ticket chưa được hệ thống tự chuyển trạng thái (gồm ticket do người tự chuyển)" },
  resultNote: { id: "misc.insights.tickets.rows.result-note", defaultMessage: "Kết quả = kết quả xử lý của Nhân viên số.", description: "Chú thích cột Kết quả của danh sách ticket" },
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
  if (item.reason) parts.push(reasonLabel(item.reason));
  if (item.reason_code) parts.push(failedReasonLabel(item.reason_code));
  if (item.workflow_name) parts.push(workflowDisplayName(item.workflow_name).text);
  if (item.step) parts.push(item.step);
  if (item.decided_by) parts.push(t(MSG.decidedBy, { who: item.decided_by }));
  return parts.join(" · ");
}

function createdCell(item: TicketItem) {
  if (item.created_at) return <span className="text-ink">{fmtDateTime(item.created_at)}</span>;
  return <span className="text-muted">{item.created_unknown ? t(MSG.createdUnknown) : "—"}</span>;
}

/** Ô tổng thời gian: có lần chuyển của hệ thống ⇒ giờ:phút; chưa có ⇒ nói rõ, không để trống không lời. */
function totalCell(item: TicketItem) {
  if (!item.moved_by_worker) return <span className="text-muted">{t(MSG.noWorkerMove)}</span>;
  return <span className="text-ink">{fmtHm(item.total_seconds)}</span>;
}

export function SourceRows({ items, metric }: { items: TicketItem[]; metric: TicketMetric }) {
  const ticketRows = TICKET_ROW_METRICS.includes(metric);
  const timing = metric === "timing";
  return (
    <div className="flex flex-col gap-2">
      {ticketRows && <p className="text-xs text-muted" data-testid="rows-result-note">{t(MSG.resultNote)}</p>}
      <div className="scrollbar-ui overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{t(MSG.caption)}</caption>
          <thead className="text-xs uppercase tracking-wide text-muted">
            <tr>
              <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colTicket)}</th>
              <th scope="col" className="px-2 py-2">{t(MSG.colTitle)}</th>
              {ticketRows && <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colCreated)}</th>}
              {ticketRows && <th scope="col" className="px-2 py-2">{t(MSG.colMonitor)}</th>}
              {ticketRows && <th scope="col" className="px-2 py-2">{t(MSG.colJira)}</th>}
              <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colAt)}</th>
              <th scope="col" className="px-2 py-2">{t(MSG.colState)}</th>
              {timing && <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colTotal)}</th>}
              {timing && <th scope="col" className="px-2 py-2">{t(MSG.colLast)}</th>}
              {timing && <th scope="col" className="whitespace-nowrap px-2 py-2">{t(MSG.colWait)}</th>}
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
                  {ticketRows && <td className="whitespace-nowrap px-2 py-2" data-testid="cell-created">{createdCell(item)}</td>}
                  {ticketRows && (
                    <td className="px-2 py-2 break-words [overflow-wrap:anywhere]" data-testid="cell-monitor">
                      {item.monitor
                        ? <span className="text-ink" data-i18n="user-content">{item.monitor}</span>
                        : <span className="text-muted">{t(SHARED.noMonitor)}</span>}
                    </td>
                  )}
                  {ticketRows && (
                    <td className="px-2 py-2" data-testid="cell-jira">
                      {item.jira_status
                        ? <span className="text-ink" data-i18n="user-content">{item.jira_status}</span>
                        : <span className="text-muted" title={item.jira_error ?? undefined}>{t(SHARED.jiraUnread)}</span>}
                    </td>
                  )}
                  <td className="whitespace-nowrap px-2 py-2 text-muted">{fmtDateTime(item.at)}</td>
                  <td className="px-2 py-2">
                    <span className="text-ink">{stateLabel(item.state)}</span>
                    {detail && <span className="block text-xs text-muted break-words [overflow-wrap:anywhere]">{detail}</span>}
                  </td>
                  {timing && <td className="whitespace-nowrap px-2 py-2" data-testid="cell-total">{totalCell(item)}</td>}
                  {timing && (
                    <td className="px-2 py-2" data-testid="cell-last">
                      <span className="text-ink" data-i18n="user-content">{item.moved_by_worker ? moveStatusLabel(item.last_status) : "—"}</span>
                    </td>
                  )}
                  {timing && <td className="whitespace-nowrap px-2 py-2 text-ink" data-testid="cell-wait">{item.moved_by_worker ? fmtHm(item.waiting_seconds) : "—"}</td>}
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
    </div>
  );
}
