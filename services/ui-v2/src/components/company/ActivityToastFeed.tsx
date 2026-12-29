import { useCallback, useEffect, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { fetchCompanyTasks, type WatchFinding } from "@/lib/session";
import type { BotBubble, PendingGate } from "@/lib/companyTypes";
import { playAlertChime } from "@/lib/soundAlerts";
import type { ActivityItem } from "@/components/company/ActivityInboxModal";

const msgs = defineMessages({
  newGateTitle: { id: "shell.toast.new-gate", defaultMessage: "Gate mới cần duyệt", description: "Tiêu đề thông báo live khi có gate mới" },
  newFindingTitle: { id: "shell.toast.new-finding", defaultMessage: "Cảnh báo Watchdog", description: "Tiêu đề thông báo live khi có watchdog finding mới" },
  botBlockedTitle: { id: "shell.toast.bot-blocked", defaultMessage: "Bot bị chặn", description: "Tiêu đề thông báo live khi bot chuyển sang blocked" },
  taskFailedTitle: { id: "shell.toast.task-failed", defaultMessage: "Task thất bại", description: "Tiêu đề thông báo live khi task vừa thất bại" },
  taskDoneTitle: { id: "shell.toast.task-done", defaultMessage: "Task hoàn thành", description: "Tiêu đề thông báo live khi task vừa hoàn thành" },
  dismiss: { id: "shell.toast.dismiss", defaultMessage: "Đóng", description: "Nút đóng thông báo live" },
});

type ToastTone = "warn" | "danger" | "ok";

type LiveToast = {
  id: string;
  tone: ToastTone;
  type: ActivityItem["type"];
  title: string;
  detail: string;
  botId?: string | null;
  taskId?: string | null;
  ticketId?: string | null;
  onClick?: () => void;
};

export function ActivityToastFeed({
  bots,
  gates,
  findings,
  enabled,
  sessionToBotId,
  onSelectBot,
  onSelectTicket,
  onCaptureItem,
}: {
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  enabled: boolean;
  sessionToBotId: Map<string, string>;
  onSelectBot: (botId: string, opts?: { focusTaskId?: string | null }) => void;
  onSelectTicket: (ticketId: string) => void;
  onCaptureItem?: (item: ActivityItem) => void;
}) {
  const [toasts, setToasts] = useState<LiveToast[]>([]);
  const timersRef = useRef<Map<string, number>>(new Map());
  const gatesSeenRef = useRef<Set<string> | null>(null);
  const findingsSeenRef = useRef<Set<string> | null>(null);
  const botStatusSeenRef = useRef<Map<string, string> | null>(null);
  const taskStatusSeenRef = useRef<Map<string, string> | null>(null);

  const dismiss = useCallback((id: string) => {
    const timer = timersRef.current.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const pushToast = useCallback((toast: Omit<LiveToast, "id">) => {
    playAlertChime(toast.tone === "danger" ? "error" : toast.tone === "warn" ? "warning" : "success");
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [{ ...toast, id }, ...prev].slice(0, 4));
    onCaptureItem?.({
      id,
      type: toast.type,
      title: toast.title,
      detail: toast.detail,
      timestamp: Date.now(),
      read: false,
      botId: toast.botId ?? null,
      taskId: toast.taskId ?? null,
      ticketId: toast.ticketId ?? null,
    });
    const timer = window.setTimeout(() => {
      timersRef.current.delete(id);
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 6500);
    timersRef.current.set(id, timer);
  }, [onCaptureItem]);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) window.clearTimeout(timer);
      timers.clear();
    };
  }, []);

  // Diff pending gates
  useEffect(() => {
    if (!enabled) return;
    const currentIds = new Set(gates.map((g) => g.gateId));
    if (gatesSeenRef.current === null) {
      gatesSeenRef.current = currentIds;
      return;
    }
    for (const g of gates) {
      if (!gatesSeenRef.current.has(g.gateId)) {
        const botId = g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null;
        pushToast({
          tone: "warn",
          type: "gate",
          title: `${t(msgs.newGateTitle)}${g.botName ? ` · ${g.botName}` : ""}`,
          detail: g.question,
          botId,
          ticketId: g.ticketId ?? null,
          onClick: botId
            ? () => onSelectBot(botId)
            : g.ticketId
              ? () => onSelectTicket(g.ticketId!)
              : undefined,
        });
      }
    }
    gatesSeenRef.current = currentIds;
  }, [enabled, gates, onSelectBot, onSelectTicket, pushToast, sessionToBotId]);

  // Diff watchdog findings
  useEffect(() => {
    if (!enabled) return;
    const keyOf = (f: WatchFinding) => `${f.kind}:${f.ticketId ?? f.repo ?? ""}:${f.message}`;
    const currentKeys = new Set(findings.map(keyOf));
    if (findingsSeenRef.current === null) {
      findingsSeenRef.current = currentKeys;
      return;
    }
    for (const f of findings) {
      if (!findingsSeenRef.current.has(keyOf(f))) {
        pushToast({
          tone: "danger",
          type: "finding",
          title: `${t(msgs.newFindingTitle)}${f.ticketId ? ` · ${f.ticketId}` : ""}`,
          detail: f.message,
          ticketId: f.ticketId ?? null,
          onClick: f.ticketId ? () => onSelectTicket(f.ticketId!) : undefined,
        });
      }
    }
    findingsSeenRef.current = currentKeys;
  }, [enabled, findings, onSelectTicket, pushToast]);

  // Diff bot statuses (alert only when transitioning into blocked)
  useEffect(() => {
    if (!enabled || bots.length === 0) return;
    const nextMap = new Map(bots.map((b) => [b.id, b.status]));
    if (botStatusSeenRef.current === null) {
      botStatusSeenRef.current = nextMap;
      return;
    }
    for (const b of bots) {
      const prev = botStatusSeenRef.current.get(b.id);
      if (prev !== undefined && prev !== "blocked" && b.status === "blocked") {
        pushToast({
          tone: "danger",
          type: "finding",
          title: `${t(msgs.botBlockedTitle)} · ${b.name}`,
          detail: b.activeTask?.title || b.repo,
          botId: b.id,
          onClick: () => onSelectBot(b.id),
        });
      }
    }
    botStatusSeenRef.current = nextMap;
  }, [bots, enabled, onSelectBot, pushToast]);

  // Poll tasks every 6s to detect newly failed / completed tasks
  useEffect(() => {
    if (!enabled) return undefined;
    let alive = true;
    const tick = () => {
      fetchCompanyTasks(true)
        .then((list) => {
          if (!alive) return;
          const nextMap = new Map(list.map((tk) => [tk.taskId, tk.status]));
          if (taskStatusSeenRef.current === null) {
            taskStatusSeenRef.current = nextMap;
            return;
          }
          for (const tk of list) {
            const prev = taskStatusSeenRef.current.get(tk.taskId);
            if (prev === undefined || prev === tk.status) continue;
            const targetBot = tk.botId ? (sessionToBotId.get(tk.botId) ?? tk.botId) : null;
            if (tk.status === "failed") {
              pushToast({
                tone: "danger",
                type: "task",
                title: t(msgs.taskFailedTitle),
                detail: `${tk.title}${tk.lastFailure ? ` — ${tk.lastFailure}` : ""}`,
                botId: targetBot,
                taskId: tk.taskId,
                onClick: targetBot ? () => onSelectBot(targetBot, { focusTaskId: tk.taskId }) : undefined,
              });
            } else if (tk.status === "completed") {
              pushToast({
                tone: "ok",
                type: "task",
                title: t(msgs.taskDoneTitle),
                detail: tk.title,
                botId: targetBot,
                taskId: tk.taskId,
                onClick: targetBot ? () => onSelectBot(targetBot, { focusTaskId: tk.taskId }) : undefined,
              });
            }
          }
          taskStatusSeenRef.current = nextMap;
        })
        .catch(() => undefined);
    };
    tick();
    const iv = window.setInterval(tick, 6000);
    return () => {
      alive = false;
      window.clearInterval(iv);
    };
  }, [enabled, onSelectBot, pushToast, sessionToBotId]);

  if (!enabled || toasts.length === 0) return null;

  return (
    <div
      className="bbgo-toast-feed pointer-events-none fixed bottom-4 right-4 z-40 flex w-[min(92vw,340px)] flex-col gap-2"
      data-testid="activity-toast-feed"
      aria-live="polite"
    >
      {toasts.map((item) => (
        <div
          key={item.id}
          className={`bbgo-toast-card pointer-events-auto tone-${item.tone}`}
          data-testid="activity-toast-item"
        >
          <div className="flex items-start justify-between gap-2">
            <button
              type="button"
              onClick={() => {
                item.onClick?.();
                dismiss(item.id);
              }}
              className="min-w-0 flex-1 text-left"
            >
              <p className="truncate text-xs font-semibold text-white">{item.title}</p>
              <p className="mt-0.5 line-clamp-2 text-[11px] bbgo-muted">{item.detail}</p>
            </button>
            <button
              type="button"
              onClick={() => dismiss(item.id)}
              aria-label={t(msgs.dismiss)}
              className="bbgo-muted shrink-0 px-1 text-sm leading-none hover:text-white"
            >
              {"×"}
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
