// Copy người dùng qua defineMessages; label dữ liệu (status/task) để nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { fetchBotTasks, fetchChatHistory, getChat, type ChatInfo } from "@/lib/session";
import type { BotBubble, BotTask, HistoryMessage } from "@/lib/companyTypes";
import { ChatMessage } from "@/components/company/ChatMessage";
import type { Msg } from "@/components/company/SessionPanel";

/**
 * Chi tiết bot (B 2026-12-22 — tương tác mọi thông tin của bot): 3 tab.
 * - Tổng quan: info session live (poll /chat)
 * - Tasks:    task orca của bot (taskList + dispatch_contexts)
 * - Lịch sử:  provider transcript gốc (read-only, full session)
 */
const msgs = defineMessages({
  detail: { id: "shell.botd.detail", defaultMessage: "Chi tiết bot", description: "Tiêu đề modal chi tiết bot" },
  tabOverview: { id: "shell.botd.tab-overview", defaultMessage: "Tổng quan", description: "Tab tổng quan" },
  tabTasks: { id: "shell.botd.tab-tasks", defaultMessage: "Tasks", description: "Tab tasks" },
  tabHistory: { id: "shell.botd.tab-history", defaultMessage: "Lịch sử chat", description: "Tab lịch sử chat" },
  kind: { id: "shell.botd.kind", defaultMessage: "Loại", description: "Nhãn loại session" },
  repo: { id: "shell.botd.repo", defaultMessage: "Repo/Workspace", description: "Nhãn repo" },
  state: { id: "shell.botd.state", defaultMessage: "Trạng thái", description: "Nhãn trạng thái" },
  lastMsg: { id: "shell.botd.last-msg", defaultMessage: "Tin nhắn cuối", description: "Nhãn tin nhắn cuối" },
  noTasks: { id: "shell.botd.no-tasks", defaultMessage: "Chưa có task orca nào gắn với bot này", description: "Empty state tasks" },
  noHistory: { id: "shell.botd.no-history", defaultMessage: "Chưa đọc được lịch sử (session mới hoặc provider chưa hỗ trợ)", description: "Empty state history" },
  taskResult: { id: "shell.botd.task-result", defaultMessage: "kết quả", description: "Nhãn kết quả task" },
  chatNote: { id: "shell.botd.chat-note", defaultMessage: "Chat trực tiếp trong panel phiên (click bubble).", description: "Ghi chú chat" },
  terminal: { id: "shell.botd.terminal", defaultMessage: "Worker terminal — chỉ xem (orca giới hạn nhắn theo ID).", description: "Ghi chú terminal" },
  openChat: { id: "shell.botd.open-chat", defaultMessage: "Mở Chat →", description: "Nút mở chat với bot từ modal chi tiết" },
  retryTask: { id: "shell.botd.retry", defaultMessage: "Thử lại", description: "Nút thử lại task lỗi trong BotDetail" },
});

type Tab = "overview" | "tasks" | "history";

export function BotDetail({ bot, botId, onClose, onOpenChat }: {
  botId: string;
  bot: BotBubble | null;
  onClose: () => void;
  onOpenChat?: (botId: string) => void;
}) {
  const [tab, setTab] = useState<Tab>("overview");
  const [live, setLive] = useState<ChatInfo | null>(null);
  const [tasks, setTasks] = useState<BotTask[] | null>(null);
  const [history, setHistory] = useState<HistoryMessage[] | null>(null);

  useEffect(() => {
    const tick = () => {
      getChat(botId).then(setLive).catch(() => undefined);
    };
    tick();
    const iv = setInterval(tick, 3000);
    return () => clearInterval(iv);
  }, [botId]);

  useEffect(() => {
    if (tab === "tasks" && tasks === null) {
      fetchBotTasks(botId).then(setTasks).catch(() => setTasks([]));
    }
    if (tab === "history" && history === null) {
      fetchChatHistory(botId).then(setHistory).catch(() => setHistory([]));
    }
  }, [tab, tasks, history, botId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const name = live?.title ?? bot?.name ?? botId;
  const kind = live?.kind ?? bot?.kind ?? "chat";

  const tabs: { key: Tab; label: string }[] = [
    { key: "overview", label: t(msgs.tabOverview) },
    { key: "tasks", label: t(msgs.tabTasks) },
    { key: "history", label: t(msgs.tabHistory) },
  ];

  return (
    <div className="bbgo-modal-backdrop" onClick={onClose}
         onPointerDown={(e) => e.stopPropagation()}>
      <div className="bbgo-modal bbgo-modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold bbgo-text">{name}</h2>
          <span className="bbgo-muted text-xs">· {t(msgs.detail)}</span>
          {onOpenChat && (
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenChat(botId);
              }}
              className="bbgo-task-mini-btn is-accent ml-2"
              data-testid="bot-detail-open-chat"
            >
              {t(msgs.openChat)}
            </button>
          )}
          <button onClick={onClose} aria-label="close" className="bbgo-muted ml-auto text-lg hover:text-white">×</button>
        </div>
        <div className="mt-2 flex gap-1" role="tablist">
          {tabs.map((x) => (
            <button key={x.key} role="tab" aria-selected={tab === x.key}
                    className={`bbgo-chip ${tab === x.key ? "is-active" : ""}`}
                    onClick={() => setTab(x.key)}>
              {x.label}
            </button>
          ))}
        </div>

        <div className="bbgo-modal-body mt-3">
        {tab === "overview" && (
          <dl className="flex flex-col gap-2 text-sm">
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.kind)}</dt>
              <dd className="bbgo-text font-mono text-xs">{kind}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.state)}</dt>
              <dd className="bbgo-text font-mono text-xs">{live?.state ?? bot?.status ?? "…"}</dd>
            </div>
            {(bot?.repo ?? "") !== "" && (
              <div className="flex justify-between gap-4">
                <dt className="bbgo-muted">{t(msgs.repo)}</dt>
                <dd className="bbgo-text font-mono text-xs">{bot?.repo}</dd>
              </div>
            )}
            {live?.lastAssistantMessage && (
              <div className="flex flex-col gap-1">
                <dt className="bbgo-muted">{t(msgs.lastMsg)}</dt>
                <dd className="bbgo-card-row px-2 py-1.5 text-xs bbgo-text">{live.lastAssistantMessage}</dd>
              </div>
            )}
          </dl>
        )}

        {tab === "tasks" && (
          <div className="bbgo-botd-list" data-testid="bot-tasks">
            {tasks === null && <p className="bbgo-muted text-xs">…</p>}
            {tasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noTasks)}</p>}
            {tasks?.map((task) => (
              <div key={task.taskId} className="bbgo-botd-task" data-status={task.status}>
                <div className="flex items-center gap-2">
                  <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
                  <span className="bbgo-text text-xs font-semibold">{task.title}</span>
                  {task.status === "failed" && (
                    <button
                      type="button"
                      onClick={() => {
                        import("@/lib/session").then(({ retryTask }) => {
                          retryTask(task.taskId, botId)
                            .then(() => fetchBotTasks(botId).then(setTasks))
                            .catch(() => undefined);
                        });
                      }}
                      className="bbgo-task-mini-btn is-accent ml-auto"
                      data-testid={`bot-detail-retry-${task.taskId}`}
                    >
                      {t(msgs.retryTask)}
                    </button>
                  )}
                </div>
                {task.spec && task.spec !== task.title && (
                  <p className="bbgo-muted mt-1 text-xs">{task.spec.length > 200 ? `${task.spec.slice(0, 200)}…` : task.spec}</p>
                )}
                {task.result && (
                  <p className="bbgo-muted mt-1 text-xs">{t(msgs.taskResult)}: {task.result}</p>
                )}
              </div>
            ))}
          </div>
        )}

        {tab === "history" && (
          <div className="bbgo-botd-list" data-testid="bot-history">
            {history === null && <p className="bbgo-muted text-xs">…</p>}
            {history?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noHistory)}</p>}
            {history?.map((m, i) => (
              <ChatMessage key={`${m.ts ?? ""}-${i}`}
                           msg={{ who: m.who, text: m.text, kind: "text" } satisfies Msg}
                           botName={name} />
            ))}
          </div>
        )}

        <p className="mt-3 text-xs bbgo-muted">
          {kind === "terminal" ? t(msgs.terminal) : t(msgs.chatNote)}
        </p>
        </div>
      </div>
    </div>
  );
}
