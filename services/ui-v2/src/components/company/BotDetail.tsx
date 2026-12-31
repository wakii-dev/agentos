// Copy người dùng qua defineMessages; label dữ liệu (status/task) để nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { fetchBotTasks, fetchChatHistory, getChat, updateTask, type ChatInfo } from "@/lib/session";
import type { BotBubble, BotTask, HistoryMessage } from "@/lib/companyTypes";
import { ChatMessage } from "@/components/company/ChatMessage";
import type { Msg } from "@/components/company/SessionPanel";
import {
  TASK_SPEC_OVERRIDES_EVENT,
  TaskProgressBar,
  appendMarkdownChecklistItem,
  computeTaskSubtaskProgress,
  extractNonChecklistSummary,
  loadTaskSpecOverrides,
  parseMarkdownChecklistItems,
  removeMarkdownChecklistItem,
  setTaskSpecOverride,
  toggleMarkdownChecklistItem,
} from "@/components/company/TaskProgressBar";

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
  subtaskAdd: { id: "shell.botd.subtask-add", defaultMessage: "+ Subtask", description: "Nút thêm subtask trong chi tiết bot" },
  subtaskPh: { id: "shell.botd.subtask-ph", defaultMessage: "Tên subtask mới…", description: "Placeholder nhập subtask mới" },
  subtaskSave: { id: "shell.botd.subtask-save", defaultMessage: "Thêm", description: "Nút lưu subtask" },
  subtaskDeleteAria: { id: "shell.botd.subtask-del", defaultMessage: "Xoá subtask", description: "Aria label xoá subtask" },
});

type Tab = "overview" | "tasks" | "history";
const QUEUED_STATUSES = new Set(["ready", "pending", "blocked", "waiting"]);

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
  const [specOverrides, setSpecOverrides] = useState<Record<string, string>>(() => loadTaskSpecOverrides());
  const [addingTaskId, setAddingTaskId] = useState<string | null>(null);
  const [subtaskDraft, setSubtaskDraft] = useState("");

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
    const onSync = (ev: Event) => {
      const detail = (ev as CustomEvent<Record<string, string> | undefined>).detail;
      setSpecOverrides(detail ?? loadTaskSpecOverrides());
    };
    window.addEventListener(TASK_SPEC_OVERRIDES_EVENT, onSync);
    return () => window.removeEventListener(TASK_SPEC_OVERRIDES_EVENT, onSync);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const effectiveTasks = useMemo(
    () =>
      tasks
        ? tasks.map((tk) => (specOverrides[tk.taskId] !== undefined ? { ...tk, spec: specOverrides[tk.taskId] } : tk))
        : null,
    [specOverrides, tasks],
  );

  const applyTaskChecklistSpec = useCallback((task: BotTask, nextSpec: string) => {
    setSpecOverrides(setTaskSpecOverride(task.taskId, nextSpec));
    setTasks((prev) =>
      prev ? prev.map((tk) => (tk.taskId === task.taskId ? { ...tk, spec: nextSpec } : tk)) : prev,
    );
    if (QUEUED_STATUSES.has(task.status)) {
      void updateTask(task.taskId, { spec: nextSpec }).catch(() => undefined);
    }
  }, []);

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
            {effectiveTasks === null && <p className="bbgo-muted text-xs">…</p>}
            {effectiveTasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noTasks)}</p>}
            {effectiveTasks?.map((task) => {
              const checklist = parseMarkdownChecklistItems(task.spec);
              const summarySpec = extractNonChecklistSummary(task.spec);
              const progress = computeTaskSubtaskProgress(task, effectiveTasks);
              const isAddingHere = addingTaskId === task.taskId;
              return (
                <div key={task.taskId} className="bbgo-botd-task" data-status={task.status}>
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
                      <span className="bbgo-text truncate text-xs font-semibold">{task.title}</span>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {progress && (
                        <TaskProgressBar
                          completed={progress.completed}
                          total={progress.total}
                          percent={progress.percent}
                          hasFailure={progress.hasFailure}
                          compact
                          testId={`botd-task-progress-${task.taskId}`}
                        />
                      )}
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
                          className="bbgo-task-mini-btn is-accent"
                          data-testid={`bot-detail-retry-${task.taskId}`}
                        >
                          {t(msgs.retryTask)}
                        </button>
                      )}
                    </div>
                  </div>
                  {summarySpec && summarySpec !== task.title && (
                    <p className="bbgo-muted mt-1 text-xs">
                      {summarySpec.length > 200 ? `${summarySpec.slice(0, 200)}…` : summarySpec}
                    </p>
                  )}
                  {checklist.length > 0 && (
                    <div className="mt-1.5 space-y-1 rounded-md border border-white/10 bg-black/20 p-1.5" data-testid={`botd-task-subtasks-${task.taskId}`}>
                      {checklist.map((item) => (
                        <div
                          key={item.index}
                          className="flex items-center justify-between gap-1.5 rounded px-1 py-0.5 text-[11px] hover:bg-white/[0.05]"
                        >
                          <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={item.checked}
                              onChange={() =>
                                applyTaskChecklistSpec(task, toggleMarkdownChecklistItem(task.spec || "", item.index))
                              }
                              data-testid={`botd-task-subtask-check-${task.taskId}-${item.index}`}
                              className="h-3.5 w-3.5 shrink-0 cursor-pointer accent-sky-400"
                            />
                            <span className={item.checked ? "text-slate-500 line-through" : "text-slate-200"}>
                              {item.text}
                            </span>
                          </label>
                          <button
                            type="button"
                            aria-label={t(msgs.subtaskDeleteAria)}
                            onClick={() =>
                              applyTaskChecklistSpec(task, removeMarkdownChecklistItem(task.spec || "", item.index))
                            }
                            className="shrink-0 rounded px-1 text-[11px] text-slate-500 hover:bg-rose-500/20 hover:text-rose-200"
                          >
                            {"×"}
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                  {isAddingHere ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const clean = subtaskDraft.trim();
                        if (!clean) return;
                        applyTaskChecklistSpec(task, appendMarkdownChecklistItem(task.spec || "", clean));
                        setSubtaskDraft("");
                        setAddingTaskId(null);
                      }}
                      className="mt-1.5 flex items-center gap-1"
                    >
                      <input
                        value={subtaskDraft}
                        onChange={(e) => setSubtaskDraft(e.target.value)}
                        placeholder={t(msgs.subtaskPh)}
                        className="min-w-0 flex-1 rounded border border-white/15 bg-black/30 px-2 py-0.5 text-[11px] text-slate-100 outline-none focus:border-sky-400/60"
                      />
                      <button
                        type="submit"
                        disabled={!subtaskDraft.trim()}
                        className="bbgo-task-mini-btn is-accent"
                      >
                        {t(msgs.subtaskSave)}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setAddingTaskId(null);
                          setSubtaskDraft("");
                        }}
                        className="bbgo-task-mini-btn"
                      >
                        {"×"}
                      </button>
                    </form>
                  ) : (
                    <div className="mt-1.5 flex justify-end">
                      <button
                        type="button"
                        onClick={() => {
                          setAddingTaskId(task.taskId);
                          setSubtaskDraft("");
                        }}
                        className="bbgo-task-mini-btn"
                      >
                        {t(msgs.subtaskAdd)}
                      </button>
                    </div>
                  )}
                  {task.result && (
                    <p className="bbgo-muted mt-1 text-xs">{t(msgs.taskResult)}: {task.result}</p>
                  )}
                </div>
              );
            })}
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
