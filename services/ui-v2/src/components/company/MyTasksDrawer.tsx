// Copy người dùng qua defineMessages; label dữ liệu (status) để nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { approveCheckpoint, closeTicket, fetchMyTasks, fetchTickets, retryTicket, type MyTask, type TicketRow } from "@/lib/session";

/**
 * "Việc của tôi" — nhân viên portal thao tác task của mình (B chốt 2026-12-22:
 * yêu cầu task nào thì thấy task đó; người khác không đụng). Status live từ
 * orca; chủ task từ portal.
 */
const msgs = defineMessages({
  title: { id: "shell.mytasks.title", defaultMessage: "Việc của tôi", description: "Tiêu đề drawer việc của tôi" },
  empty: { id: "shell.mytasks.empty", defaultMessage: "Chưa yêu cầu task nào — giao việc từ panel bot hoặc tab Tasks", description: "Empty state việc của tôi" },
  by: { id: "shell.mytasks.by", defaultMessage: "yêu cầu bởi", description: "Nhãn người yêu cầu (admin thấy)" },
  ticketsTitle: { id: "shell.mytickets.title", defaultMessage: "Tickets (harness)", description: "Mục tickets trong drawer" },
  emptyTickets: { id: "shell.mytickets.empty", defaultMessage: "Chưa có ticket nào trong dự án này", description: "Empty tickets" },
  closeWork: { id: "shell.mytickets.close", defaultMessage: "Đóng việc", description: "Nút xác nhận nghiệm thu ticket done" },
  retryWork: { id: "shell.mytickets.retry", defaultMessage: "Giao lại", description: "Nút giao lại phase failed của ticket" },
  approveWork: { id: "shell.mytickets.approve", defaultMessage: "Duyệt", description: "Nút duyệt checkpoint (review/proposal) của ticket" },
});

export function MyTasksDrawer({ onClose, orgId }: { onClose: () => void; orgId?: string }) {
  const [tasks, setTasks] = useState<MyTask[] | null>(null);
  const [tickets, setTickets] = useState<TicketRow[]>([]);
  const [err, setErr] = useState("");
  const load = () => {
    fetchMyTasks().then(setTasks).catch(() => setTasks([]));
    if (orgId) fetchTickets(orgId).then(setTickets).catch(() => setTickets([]));
  };
  useEffect(load, [orgId]);

  return (
    <div className="bbgo-modal-backdrop" onClick={onClose}
         onPointerDown={(e) => e.stopPropagation()}>
      <div className="bbgo-modal bbgo-modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center">
          <h2 className="text-base font-semibold bbgo-text">{t(msgs.title)}</h2>
          <button onClick={onClose} aria-label="close" className="bbgo-muted ml-auto text-lg hover:text-white">×</button>
        </div>
        <div className="bbgo-modal-body mt-3">
        <div className="bbgo-botd-list" data-testid="my-tasks">
          {tasks === null && <p className="bbgo-muted text-xs">…</p>}
          {tasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.empty)}</p>}
          {tasks?.map((task) => (
            <div key={task.taskId} className="bbgo-botd-task" data-status={task.status}>
              <div className="flex items-center gap-2">
                <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
                <span className="bbgo-text text-xs font-semibold">{task.title}</span>
              </div>
              <p className="bbgo-muted mt-1 text-xs">
                {t(msgs.by)}: {task.createdBy}
                {task.result ? ` · ${task.result}` : ""}
              </p>
            </div>
          ))}
        </div>
        {orgId && (
          <>
            <div className="bbgo-card-head mt-4"><h2 className="bbgo-text">{t(msgs.ticketsTitle)}</h2>
              <span className="bbgo-count-chip">{tickets.length}</span></div>
            <div className="bbgo-botd-list" data-testid="my-tickets">
              {tickets.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.emptyTickets)}</p>}
              {tickets.map((tk) => (
                <div key={tk.id} className="bbgo-botd-task" data-status={tk.status}>
                  <div className="flex items-center gap-2">
                    <span className={`bbgo-task-pill st-${tk.status}`}>{tk.status}</span>
                    <span className="bbgo-text text-xs font-semibold">{tk.title}</span>
                    <span className="bbgo-muted text-xs ml-auto">{tk.route}</span>
                    {tk.status === "done" && (
                      <button className="bbgo-chip" data-testid={`ticket-close-${tk.id}`}
                              onClick={() => void (async () => {
                                setErr("");
                                try {
                                  await closeTicket(tk.id);
                                  load();
                                } catch (e) {
                                  setErr(e instanceof Error ? e.message : String(e));
                                }
                              })()}>
                        {t(msgs.closeWork)}
                      </button>
                    )}
                    {tk.status === "failed" && (
                      <button className="bbgo-chip" data-testid={`ticket-retry-${tk.id}`}
                              onClick={() => void (async () => {
                                setErr("");
                                try {
                                  await retryTicket(tk.id);
                                  load();
                                } catch (e) {
                                  setErr(e instanceof Error ? e.message : String(e));
                                }
                              })()}>
                        {t(msgs.retryWork)}
                      </button>
                    )}
                    {tk.status === "running" && (tk.route === "fullflow" || tk.route === "discovery") && (
                      <button className="bbgo-chip" data-testid={`ticket-approve-${tk.id}`}
                              onClick={() => void (async () => {
                                setErr("");
                                try {
                                  await approveCheckpoint(tk.id);
                                  load();
                                } catch (e) {
                                  setErr(e instanceof Error ? e.message : String(e));
                                }
                              })()}>
                        {t(msgs.approveWork)}
                      </button>
                    )}
                  </div>
                  <p className="bbgo-muted mt-1 text-xs">{tk.created_by}</p>
                </div>
              ))}
            </div>
            {err && <p className="bbgo-gates-error mt-2" role="alert">{err}</p>}
          </>
        )}
        </div>
      </div>
    </div>
  );
}
