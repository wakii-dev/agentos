import { useCallback, useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  approveCheckpoint,
  closeTicket,
  fetchCompanyTasks,
  fetchMyTasks,
  fetchTicketBoard,
  fetchTickets,
  retryTicket,
  type MyTask,
  type TicketRow,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.mytasks.title", defaultMessage: "Việc của tôi", description: "Tiêu đề drawer việc của tôi" },
  empty: { id: "shell.mytasks.empty", defaultMessage: "Chưa yêu cầu task nào — giao việc từ panel bot hoặc tab Tasks", description: "Empty state việc của tôi" },
  by: { id: "shell.mytasks.by", defaultMessage: "yêu cầu bởi", description: "Nhãn người yêu cầu (admin thấy)" },
  openChat: { id: "shell.mytasks.open-chat", defaultMessage: "Mở chat →", description: "Nút mở chat với bot thực hiện task" },
  ticketsTitle: { id: "shell.mytickets.title", defaultMessage: "Tickets (harness)", description: "Mục tickets trong drawer" },
  emptyTickets: { id: "shell.mytickets.empty", defaultMessage: "Chưa có ticket nào trong dự án này", description: "Empty tickets" },
  closeWork: { id: "shell.mytickets.close", defaultMessage: "Đóng việc", description: "Nút xác nhận nghiệm thu ticket done" },
  retryWork: { id: "shell.mytickets.retry", defaultMessage: "Giao lại", description: "Nút giao lại phase failed của ticket" },
  approveWork: { id: "shell.mytickets.approve", defaultMessage: "Duyệt", description: "Nút duyệt checkpoint (review/proposal) của ticket" },
  openBoard: { id: "shell.mytickets.open-board", defaultMessage: "Mở Board →", description: "Nút mở ticket trực tiếp trên Ticket Board" },
  closeModal: { id: "shell.mytasks.close", defaultMessage: "Đóng", description: "Nút đóng hộp thoại Việc của tôi" },
});

export function MyTasksDrawer({
  onClose,
  orgId,
  onOpenBotChat,
  onSelectTicket,
}: {
  onClose: () => void;
  orgId?: string;
  onOpenBotChat?: (botId: string, opts?: { focusTaskId?: string | null }) => void;
  onSelectTicket?: (ticketId: string) => void;
}) {
  const [tasks, setTasks] = useState<MyTask[] | null>(null);
  const [tickets, setTickets] = useState<TicketRow[]>([]);
  const [taskBotMap, setTaskBotMap] = useState<Record<string, string>>({});
  const [ticketBotMap, setTicketBotMap] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");

  const load = useCallback(() => {
    fetchMyTasks().then(setTasks).catch(() => setTasks([]));
    fetchCompanyTasks(true)
      .then((all) => {
        const next: Record<string, string> = {};
        for (const item of all) {
          if (item.taskId && item.botId) next[item.taskId] = item.botId;
        }
        setTaskBotMap(next);
      })
      .catch(() => undefined);
    if (orgId) {
      fetchTickets(orgId).then(setTickets).catch(() => setTickets([]));
      fetchTicketBoard(orgId)
        .then((rows) => {
          const next: Record<string, string> = {};
          for (const row of rows) {
            if (row.id && row.botId) next[row.id] = row.botId;
          }
          setTicketBotMap(next);
        })
        .catch(() => undefined);
    }
  }, [orgId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="bbgo-modal-backdrop" onClick={onClose}
         onPointerDown={(e) => e.stopPropagation()} data-testid="my-tasks-modal">
      <div className="bbgo-modal bbgo-modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center">
          <h2 className="text-base font-semibold bbgo-text">{t(msgs.title)}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t(msgs.closeModal)}
            className="bbgo-muted ml-auto cursor-pointer text-lg hover:text-white"
          >
            {"×"}
          </button>
        </div>
        <div className="bbgo-modal-body mt-3">
          <div className="bbgo-botd-list" data-testid="my-tasks">
            {tasks === null && <p className="bbgo-muted text-xs">{"…"}</p>}
            {tasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.empty)}</p>}
            {tasks?.map((task) => {
              const targetBotId = taskBotMap[task.taskId];
              return (
                <div key={task.taskId} className="bbgo-botd-task" data-status={task.status}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
                    <span className="bbgo-text min-w-0 flex-1 truncate text-xs font-semibold">{task.title}</span>
                    {targetBotId && onOpenBotChat && (
                      <button
                        type="button"
                        onClick={() => {
                          onClose();
                          onOpenBotChat(targetBotId, { focusTaskId: task.taskId });
                        }}
                        className="bbgo-task-mini-btn is-accent ml-auto"
                        data-testid={`mytask-open-chat-${task.taskId}`}
                      >
                        {t(msgs.openChat)}
                      </button>
                    )}
                  </div>
                  <p className="bbgo-muted mt-1 text-xs">
                    {t(msgs.by)}{": "}{task.createdBy}
                    {task.result ? ` · ${task.result}` : ""}
                  </p>
                </div>
              );
            })}
          </div>
          {orgId && (
            <>
              <div className="bbgo-card-head mt-4">
                <h2 className="bbgo-text">{t(msgs.ticketsTitle)}</h2>
                <span className="bbgo-count-chip">{tickets.length}</span>
              </div>
              <div className="bbgo-botd-list" data-testid="my-tickets">
                {tickets.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.emptyTickets)}</p>}
                {tickets.map((tk) => {
                  const ticketBotId = ticketBotMap[tk.id];
                  return (
                  <div key={tk.id} className="bbgo-botd-task" data-status={tk.status}>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`bbgo-task-pill st-${tk.status}`}>{tk.status}</span>
                      <span className="bbgo-text min-w-0 flex-1 truncate text-xs font-semibold">{tk.title}</span>
                      <span className="bbgo-muted text-xs">{tk.route}</span>
                      {onSelectTicket && (
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onSelectTicket(tk.id);
                          }}
                          className="bbgo-task-mini-btn is-accent"
                          data-testid={`myticket-open-board-${tk.id}`}
                        >
                          {t(msgs.openBoard)}
                        </button>
                      )}
                      {ticketBotId && onOpenBotChat && (
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onOpenBotChat(ticketBotId);
                          }}
                          className="bbgo-task-mini-btn"
                          data-testid={`myticket-open-chat-${tk.id}`}
                        >
                          {t(msgs.openChat)}
                        </button>
                      )}
                      {tk.status === "done" && (
                        <button
                          type="button"
                          className="bbgo-chip"
                          data-testid={`ticket-close-${tk.id}`}
                          onClick={() => void (async () => {
                            setErr("");
                            try {
                              await closeTicket(tk.id);
                              load();
                            } catch (e) {
                              setErr(e instanceof Error ? e.message : String(e));
                            }
                          })()}
                        >
                          {t(msgs.closeWork)}
                        </button>
                      )}
                      {tk.status === "failed" && (
                        <button
                          type="button"
                          className="bbgo-chip"
                          data-testid={`ticket-retry-${tk.id}`}
                          onClick={() => void (async () => {
                            setErr("");
                            try {
                              await retryTicket(tk.id);
                              load();
                            } catch (e) {
                              setErr(e instanceof Error ? e.message : String(e));
                            }
                          })()}
                        >
                          {t(msgs.retryWork)}
                        </button>
                      )}
                      {tk.status === "running" && (tk.route === "fullflow" || tk.route === "discovery") && (
                        <button
                          type="button"
                          className="bbgo-chip"
                          data-testid={`ticket-approve-${tk.id}`}
                          onClick={() => void (async () => {
                            setErr("");
                            try {
                              await approveCheckpoint(tk.id);
                              load();
                            } catch (e) {
                              setErr(e instanceof Error ? e.message : String(e));
                            }
                          })()}
                        >
                          {t(msgs.approveWork)}
                        </button>
                      )}
                    </div>
                    <p className="bbgo-muted mt-1 text-xs">{tk.created_by}</p>
                  </div>
                  );
                })}
              </div>
              {err && <p className="bbgo-gates-error mt-2" role="alert">{err}</p>}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
