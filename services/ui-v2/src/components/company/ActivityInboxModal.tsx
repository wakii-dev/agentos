import { useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { PendingGate } from "@/lib/companyTypes";
import type { WatchFinding } from "@/lib/session";
import {
  GATE_PRIORITY_FILTERS,
  GATE_PRIORITY_ORDER,
  countGatesByPriority,
  gatePriorityMsgs,
  getGatePriority,
  getGatePriorityFilterLabel,
  getGatePriorityLabel,
  type GatePriority,
  type GatePriorityFilter,
} from "@/lib/gatePriority";

const msgs = defineMessages({
  title: { id: "shell.inbox.title", defaultMessage: "Trung tâm cảnh báo & Lịch sử hoạt động", description: "Tiêu đề hộp thông báo hoạt động" },
  summary: { id: "shell.inbox.summary", defaultMessage: "{unread} chưa đọc · {total} tổng số", description: "Tóm tắt số lượng thông báo chưa đọc và tổng số" },
  empty: { id: "shell.inbox.empty", defaultMessage: "Chưa có sự kiện hoặc cảnh báo nào.", description: "Trống thông báo" },
  filterAll: { id: "shell.inbox.all", defaultMessage: "Tất cả", description: "Lọc tất cả thông báo" },
  filterGates: { id: "shell.inbox.gates", defaultMessage: "Gate chờ", description: "Lọc gate chờ duyệt" },
  filterFindings: { id: "shell.inbox.findings", defaultMessage: "Cảnh báo Watchdog", description: "Lọc watchdog finding" },
  filterTasks: { id: "shell.inbox.tasks", defaultMessage: "Tasks", description: "Lọc thông báo task" },
  unknownBot: { id: "shell.inbox.unknown-bot", defaultMessage: "Gate chưa gán bot", description: "Tiêu đề gate trong hộp thông báo khi chưa gán bot" },
  markRead: { id: "shell.inbox.mark-read", defaultMessage: "Đã đọc tất cả", description: "Đánh dấu đã đọc mọi thông báo" },
  close: { id: "shell.inbox.close", defaultMessage: "Đóng", description: "Đóng hộp thông báo" },
  jump: { id: "shell.inbox.jump", defaultMessage: "Xem ngay →", description: "Nút nhảy tới chi tiết sự kiện" },
});

export type ActivityItem = {
  id: string;
  type: "gate" | "finding" | "task" | "system";
  title: string;
  detail: string;
  timestamp: number;
  read: boolean;
  priority?: GatePriority;
  actionUrl?: string;
  botId?: string | null;
  taskId?: string | null;
  ticketId?: string | null;
};

const STORAGE_KEY = "agentos.activity_inbox.v1";

export function loadActivityInbox(): ActivityItem[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveActivityInbox(items: ActivityItem[]) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(0, 60)));
  } catch {
    /* quota error */
  }
}

export function ActivityInboxModal({
  open,
  onClose,
  items = [],
  gates = [],
  findings = [],
  sessionToBotId,
  defaultFilter = "all",
  onMarkAllRead,
  onSelectItem,
  onSelectBot,
  onSelectTicket,
  onOpenQuickMrReview,
}: {
  open: boolean;
  onClose: () => void;
  items?: ActivityItem[];
  gates?: PendingGate[];
  findings?: WatchFinding[];
  sessionToBotId?: Map<string, string>;
  defaultFilter?: "all" | "gate" | "finding" | "task";
  onMarkAllRead: () => void;
  onSelectItem?: (item: ActivityItem) => void;
  onSelectBot?: (botId: string, opts?: { focusTaskId?: string | null }) => void;
  onSelectTicket?: (ticketId: string) => void;
  onOpenQuickMrReview?: (mrRef: string) => void;
}) {
  const [filter, setFilter] = useState<"all" | "gate" | "finding" | "task">(defaultFilter);
  const [priorityFilter, setPriorityFilter] = useState<GatePriorityFilter>("all");
  const [nowMs, setNowMs] = useState(() => Date.now());
  const wasOpenRef = useRef(open);

  useEffect(() => {
    if (open && !wasOpenRef.current) {
      setFilter(defaultFilter);
      setPriorityFilter("all");
      setNowMs(Date.now());
    }
    wasOpenRef.current = open;
  }, [open, defaultFilter]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const mergedItems = useMemo(() => {
    const liveGateItems: ActivityItem[] = gates.map((g) => {
      const parsedTs = g.createdAt ? Date.parse(g.createdAt) : Number.NaN;
      const mappedBotId = g.botId ? (sessionToBotId?.get(g.botId) ?? g.botId) : null;
      return {
        id: `live-gate:${g.gateId}`,
        type: "gate",
        title: g.botName ?? t(msgs.unknownBot),
        detail: g.question,
        timestamp: Number.isNaN(parsedTs) ? nowMs : parsedTs,
        read: false,
        priority: getGatePriority(g, nowMs),
        botId: mappedBotId,
        taskId: g.taskId ?? null,
        ticketId: g.ticketId ?? null,
      };
    });

    const liveFindingItems: ActivityItem[] = findings.map((f, idx) => ({
      id: `live-finding:${f.kind}:${f.ticketId ?? f.repo ?? idx}`,
      type: "finding",
      title: f.ticketId ? `${t(msgs.filterFindings)} · ${f.ticketId}` : t(msgs.filterFindings),
      detail: f.message,
      timestamp: nowMs,
      read: false,
      ticketId: f.ticketId ?? null,
    }));

    const seen = new Set<string>();
    const combined: ActivityItem[] = [];
    for (const entry of [...liveGateItems, ...liveFindingItems, ...items]) {
      if (seen.has(entry.id)) continue;
      seen.add(entry.id);
      combined.push(entry);
    }
    return combined;
  }, [findings, gates, items, nowMs, sessionToBotId]);

  const priorityCounts = useMemo(() => {
    const counts = countGatesByPriority(gates, nowMs);
    const liveIds = new Set(gates.map((g) => `live-gate:${g.gateId}`));
    for (const item of items) {
      if (item.type === "gate" && !liveIds.has(item.id) && item.priority) {
        counts[item.priority] += 1;
      }
    }
    return counts;
  }, [gates, items, nowMs]);

  const totalGateCount = priorityCounts.urgent + priorityCounts.high + priorityCounts.normal;

  if (!open) return null;

  const filtered = mergedItems
    .filter((i) => (filter === "all" ? true : i.type === filter))
    .filter((i) => {
      if (priorityFilter === "all") return true;
      return i.type === "gate" && (i.priority ?? "normal") === priorityFilter;
    })
    .sort((a, b) => {
      const aIsGate = a.type === "gate";
      const bIsGate = b.type === "gate";
      if (aIsGate && bIsGate) {
        const pa = GATE_PRIORITY_ORDER[a.priority ?? "normal"];
        const pb = GATE_PRIORITY_ORDER[b.priority ?? "normal"];
        if (pa !== pb) return pa - pb;
        return b.timestamp - a.timestamp;
      }
      if (aIsGate !== bIsGate) return aIsGate ? -1 : 1;
      return b.timestamp - a.timestamp;
    });

  const unreadCount = mergedItems.filter((i) => !i.read).length;
  const showPriorityFilter = (filter === "all" || filter === "gate") && totalGateCount > 0;

  const handleJump = (item: ActivityItem) => {
    if (item.actionUrl?.startsWith("mr:") && onOpenQuickMrReview) {
      onOpenQuickMrReview(item.actionUrl.replace(/^mr:/, ""));
      onClose();
      return;
    }
    if (onSelectItem && !item.id.startsWith("live-")) {
      onSelectItem(item);
      return;
    }
    if (item.botId && onSelectBot) {
      onSelectBot(item.botId, { focusTaskId: item.taskId ?? null });
      onClose();
      return;
    }
    if (item.ticketId && onSelectTicket) {
      onSelectTicket(item.ticketId);
      onClose();
      return;
    }
    if (onSelectItem) {
      onSelectItem(item);
    }
  };

  return (
    <div
      className="bbgo-modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="activity-inbox-modal"
    >
      <div
        className="bbgo-modal bbgo-modal-wide flex max-h-[82vh] w-[min(94vw,620px)] flex-col overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
              {t(msgs.title)}
            </h2>
            <p className="mt-0.5 text-xs bbgo-muted">
              {t(msgs.summary, { unread: unreadCount, total: mergedItems.length })}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onMarkAllRead}
              className="bbgo-task-mini-btn"
              data-testid="inbox-mark-read"
            >
              {t(msgs.markRead)}
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label={t(msgs.close)}
              className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/15"
            >
              {"×"}
            </button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-b border-white/8 pb-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {(["all", "gate", "finding", "task"] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => {
                  setFilter(f);
                  if (f === "finding" || f === "task") {
                    setPriorityFilter("all");
                  }
                }}
                className={`bbgo-chip ${filter === f ? "is-active" : ""}`}
                data-testid={`inbox-filter-${f}`}
              >
                {f === "all"
                  ? t(msgs.filterAll)
                  : f === "gate"
                    ? t(msgs.filterGates)
                    : f === "finding"
                      ? t(msgs.filterFindings)
                      : t(msgs.filterTasks)}
              </button>
            ))}
          </div>
          {showPriorityFilter && (
            <div
              className="bbgo-priority-filter"
              role="group"
              aria-label={t(gatePriorityMsgs.filterAriaLabel)}
              data-testid="inbox-gate-priority-filter"
            >
              {GATE_PRIORITY_FILTERS.map((level) => {
                const count = level === "all" ? totalGateCount : priorityCounts[level];
                const isActive = priorityFilter === level;
                return (
                  <button
                    key={level}
                    type="button"
                    aria-pressed={isActive}
                    onClick={() => setPriorityFilter(level)}
                    className={`bbgo-priority-btn is-${level} ${isActive ? "is-active" : ""}`}
                    data-testid={`inbox-priority-filter-${level}`}
                  >
                    <span>{getGatePriorityFilterLabel(level)}</span>
                    <span className="font-mono tabular-nums opacity-80">{count}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="bbgo-modal-body mt-2 flex-1 divide-y divide-white/8 overflow-y-auto">
          {filtered.length === 0 ? (
            <div className="px-4 py-12 text-center text-xs bbgo-muted" data-testid="inbox-empty">
              {priorityFilter !== "all" ? t(gatePriorityMsgs.filterEmpty) : t(msgs.empty)}
            </div>
          ) : (
            filtered.map((item) => (
              <div
                key={item.id}
                className={`flex items-start justify-between gap-3 px-3 py-3 transition-colors hover:bg-white/5 ${
                  !item.read ? "bg-sky-500/10" : ""
                }`}
                data-testid={`inbox-item-${item.id}`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {!item.read && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400" aria-hidden />}
                    <span className="truncate text-xs font-semibold text-white">{item.title}</span>
                    {item.type === "gate" && item.priority && (
                      <span
                        className={`bbgo-priority-meta is-${item.priority}`}
                        data-testid={`inbox-item-priority-${item.id}`}
                      >
                        {getGatePriorityLabel(item.priority)}
                      </span>
                    )}
                    <span className="font-mono text-[10px] bbgo-muted tabular-nums">
                      {new Date(item.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-300">{item.detail}</p>
                </div>
                <button
                  type="button"
                  onClick={() => handleJump(item)}
                  className="bbgo-task-mini-btn is-accent shrink-0"
                  data-testid={`inbox-jump-${item.id}`}
                >
                  {t(msgs.jump)}
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
