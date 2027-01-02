import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { fetchCompanyTasks, type GitLabInboxEvent, type WatchFinding } from "@/lib/session";
import type { BotBubble, PendingGate } from "@/lib/companyTypes";
import { playAlertChime } from "@/lib/soundAlerts";
import type { ActivityItem } from "@/components/company/ActivityInboxModal";
import {
  GATE_PRIORITY_FILTERS,
  GATE_PRIORITY_ORDER,
  gatePriorityMsgs,
  getGatePriority,
  getGatePriorityFilterLabel,
  getGatePriorityLabel,
  type GatePriority,
  type GatePriorityFilter,
} from "@/lib/gatePriority";

const msgs = defineMessages({
  barTitle: { id: "shell.toast.bar-title", defaultMessage: "Thông báo gate chờ duyệt", description: "Nhãn thanh lọc ưu tiên gate trên thông báo nổi" },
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
  priority?: GatePriority;
  title: string;
  detail: string;
  botId?: string | null;
  taskId?: string | null;
  ticketId?: string | null;
  actionUrl?: string;
  onClick?: () => void;
};

export function ActivityToastFeed({
  bots,
  gates,
  findings,
  notifications,
  enabled,
  sessionToBotId,
  onSelectBot,
  onSelectTicket,
  onOpenQuickMrReview,
  onCaptureItem,
}: {
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  notifications?: GitLabInboxEvent[];
  enabled: boolean;
  sessionToBotId: Map<string, string>;
  onSelectBot: (botId: string, opts?: { focusTaskId?: string | null }) => void;
  onSelectTicket: (ticketId: string) => void;
  onOpenQuickMrReview?: (mrRef: string) => void;
  onCaptureItem?: (item: ActivityItem) => void;
}) {
  const [toasts, setToasts] = useState<LiveToast[]>([]);
  const [gatePriorityFilter, setGatePriorityFilter] = useState<GatePriorityFilter>("all");
  const timersRef = useRef<Map<string, number>>(new Map());
  const gatesSeenRef = useRef<Set<string> | null>(null);
  const findingsSeenRef = useRef<Set<string> | null>(null);
  const botStatusSeenRef = useRef<Map<string, string> | null>(null);
  const taskStatusSeenRef = useRef<Map<string, string> | null>(null);
  const glNotifsSeenRef = useRef<Set<string> | null>(null);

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
    setToasts((prev) => [{ ...toast, id }, ...prev].slice(0, 6));
    onCaptureItem?.({
      id,
      type: toast.type,
      priority: toast.priority,
      title: toast.title,
      detail: toast.detail,
      timestamp: Date.now(),
      read: false,
      botId: toast.botId ?? null,
      taskId: toast.taskId ?? null,
      ticketId: toast.ticketId ?? null,
      actionUrl: toast.actionUrl,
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
        const priority = getGatePriority(g);
        pushToast({
          tone: priority === "urgent" ? "danger" : "warn",
          type: "gate",
          priority,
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

  // Diff gitlab review / CI notifications
  useEffect(() => {
    if (!enabled || !notifications) return;
    const currentIds = new Set(notifications.map((n) => n.id));
    if (glNotifsSeenRef.current === null) {
      glNotifsSeenRef.current = currentIds;
      return;
    }
    for (const n of notifications) {
      if (!glNotifsSeenRef.current.has(n.id)) {
        const isUrgent = n.event === "pipeline_failed" || n.event === "conflict";
        const ref = n.mrIid ? `!${n.mrIid}` : n.branch ?? null;
        pushToast({
          tone: isUrgent ? "danger" : "warn",
          type: "system",
          priority: isUrgent ? "urgent" : "high",
          title: n.title,
          detail: n.detail || n.title,
          actionUrl: ref ? `mr:${ref}` : undefined,
          onClick: ref && onOpenQuickMrReview ? () => onOpenQuickMrReview(ref) : undefined,
        });
      }
    }
    glNotifsSeenRef.current = currentIds;
  }, [enabled, notifications, onOpenQuickMrReview, pushToast]);

  const gateToasts = useMemo(() => toasts.filter((item) => item.type === "gate"), [toasts]);

  const gatePriorityCounts = useMemo(() => {
    const counts = { urgent: 0, high: 0, normal: 0 };
    for (const item of gateToasts) {
      counts[item.priority ?? "normal"] += 1;
    }
    return counts;
  }, [gateToasts]);

  const effectiveGateFilter: GatePriorityFilter = gateToasts.length === 0 ? "all" : gatePriorityFilter;

  const visibleToasts = useMemo(() => {
    const filtered = effectiveGateFilter === "all"
      ? toasts
      : toasts.filter((item) => item.type === "gate" && (item.priority ?? "normal") === effectiveGateFilter);
    return [...filtered].sort((a, b) => {
      const aIsGate = a.type === "gate";
      const bIsGate = b.type === "gate";
      if (aIsGate && bIsGate) {
        return GATE_PRIORITY_ORDER[a.priority ?? "normal"] - GATE_PRIORITY_ORDER[b.priority ?? "normal"];
      }
      if (aIsGate !== bIsGate) return aIsGate ? -1 : 1;
      return 0;
    });
  }, [effectiveGateFilter, toasts]);

  if (!enabled || toasts.length === 0) return null;

  return (
    <div
      className="bbgo-toast-feed pointer-events-none fixed bottom-4 right-4 z-40 flex w-[min(92vw,360px)] flex-col gap-2"
      data-testid="activity-toast-feed"
      aria-live="polite"
    >
      {gateToasts.length > 0 && (
        <div
          className="bbgo-toast-filter-bar pointer-events-auto"
          data-testid="toast-gate-priority-bar"
          role="group"
          aria-label={t(gatePriorityMsgs.filterAriaLabel)}
        >
          <span className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-300">
            {t(msgs.barTitle)}
          </span>
          <div className="bbgo-priority-filter">
            {GATE_PRIORITY_FILTERS.map((level) => {
              const count = level === "all" ? gateToasts.length : gatePriorityCounts[level];
              const isActive = effectiveGateFilter === level;
              return (
                <button
                  key={level}
                  type="button"
                  aria-pressed={isActive}
                  onClick={() => setGatePriorityFilter(level)}
                  className={`bbgo-priority-btn is-${level} ${isActive ? "is-active" : ""}`}
                  data-testid={`toast-gate-filter-${level}`}
                >
                  <span>{getGatePriorityFilterLabel(level)}</span>
                  <span className="font-mono tabular-nums opacity-80">{count}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}
      {visibleToasts.length === 0 ? (
        <div className="bbgo-toast-card pointer-events-auto text-[11px] bbgo-muted" data-testid="toast-gate-filter-empty">
          {t(gatePriorityMsgs.filterEmpty)}
        </div>
      ) : (
        visibleToasts.map((item) => (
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
                <div className="flex flex-wrap items-center gap-1.5">
                  <p className="truncate text-xs font-semibold text-white">{item.title}</p>
                  {item.type === "gate" && item.priority && (
                    <span className={`bbgo-priority-meta is-${item.priority}`}>
                      {getGatePriorityLabel(item.priority)}
                    </span>
                  )}
                </div>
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
        ))
      )}
    </div>
  );
}
