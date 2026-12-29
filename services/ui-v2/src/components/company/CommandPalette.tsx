import { useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  fetchCompanyTasks,
  fetchTicketBoard,
  type TicketBoardRow,
  type WatchFinding,
} from "@/lib/session";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";

const msgs = defineMessages({
  placeholder: { id: "shell.cmdk.placeholder", defaultMessage: "Tìm bot, task, gate, ticket hoặc chuyển màn…", description: "Placeholder ô tìm kiếm trong Command Palette Ctrl+K" },
  empty: { id: "shell.cmdk.empty", defaultMessage: "Không tìm thấy kết quả khớp", description: "Trống kết quả tìm kiếm Command Palette" },
  hintNav: { id: "shell.cmdk.hint-nav", defaultMessage: "↑↓ chọn · Enter mở · Esc đóng", description: "Hướng dẫn phím tắt dưới chân Command Palette" },
  kindGate: { id: "shell.cmdk.kind-gate", defaultMessage: "Cần bạn", description: "Nhãn kết quả Gate chờ duyệt" },
  kindAlert: { id: "shell.cmdk.kind-alert", defaultMessage: "Cảnh báo", description: "Nhãn kết quả Watchdog finding" },
  kindBot: { id: "shell.cmdk.kind-bot", defaultMessage: "Bot", description: "Nhãn kết quả Bot" },
  kindTask: { id: "shell.cmdk.kind-task", defaultMessage: "Task", description: "Nhãn kết quả Task" },
  kindTicket: { id: "shell.cmdk.kind-ticket", defaultMessage: "Ticket", description: "Nhãn kết quả Ticket" },
  kindView: { id: "shell.cmdk.kind-view", defaultMessage: "Điều hướng", description: "Nhãn kết quả điều hướng màn hình" },
  viewOffice: { id: "shell.cmdk.view-office", defaultMessage: "Mở Văn phòng 3D", description: "Lệnh chuyển sang Văn phòng 3D" },
  viewMap: { id: "shell.cmdk.view-map", defaultMessage: "Mở Bản đồ 2D", description: "Lệnh chuyển sang Bản đồ 2D" },
  viewTickets: { id: "shell.cmdk.view-tickets", defaultMessage: "Mở Ticket Board", description: "Lệnh chuyển sang Ticket Board" },
  viewAnalytics: { id: "shell.cmdk.view-analytics", defaultMessage: "Mở Analytics Fleet", description: "Lệnh chuyển sang bảng thống kê Analytics" },
  viewSettings: { id: "shell.cmdk.view-settings", defaultMessage: "Mở Cài đặt", description: "Lệnh chuyển sang Cài đặt" },
  viewWebhooks: { id: "shell.cmdk.view-webhooks", defaultMessage: "Mở Cài đặt Webhooks", description: "Lệnh mở thẳng mục Webhook trong Cài đặt" },
  actSelfHeal: { id: "shell.cmdk.act-self-heal", defaultMessage: "Mở Watchdog & Self-Heal", description: "Lệnh mở hộp thoại tự phục hồi Watchdog" },
  actTelemetry: { id: "shell.cmdk.act-telemetry", defaultMessage: "Bật / Tắt Telemetry Live", description: "Lệnh bật tắt thẻ thông số hệ thống" },
  actSimulation: { id: "shell.cmdk.act-simulation", defaultMessage: "Điều phối / Chạy thử DAG", description: "Lệnh mở trình giao task kiểm thử DAG" },
  actNewTicket: { id: "shell.cmdk.act-new-ticket", defaultMessage: "Tạo ticket mới", description: "Lệnh mở form tạo ticket" },
  actMyTasks: { id: "shell.cmdk.act-my-tasks", defaultMessage: "Xem Việc của tôi", description: "Lệnh mở drawer Việc của tôi" },
  botGateBadge: { id: "shell.cmdk.bot-gate-badge", defaultMessage: "{n} Cần bạn", description: "Nhãn báo gate chờ trên dòng bot trong Command Palette" },
});

const KEYCAP_CMDK = "⌘K";
const KEYCAP_ESC = "Esc";

type PaletteItem = {
  id: string;
  badge: string;
  tone: "gate" | "alert" | "bot" | "task" | "ticket" | "view";
  title: string;
  subtitle?: string;
  shortcut?: string;
  gateBadge?: string;
  searchText: string;
  onSelect: () => void;
};

function normalize(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d");
}

export function CommandPalette({
  open,
  onClose,
  bots,
  gates,
  findings,
  gateCounts = {},
  orgId,
  sessionToBotId,
  onSelectBot,
  onSelectTicket,
  onNavigateView,
  onOpenWebhooks,
  onOpenSelfHeal,
  onToggleTelemetry,
  onOpenSimulation,
  onOpenNewTicket,
  onOpenMyTasks,
}: {
  open: boolean;
  onClose: () => void;
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  gateCounts?: Record<string, number>;
  orgId?: string;
  sessionToBotId: Map<string, string>;
  onSelectBot: (botId: string, opts?: { composerMode?: "chat" | "task"; focusTaskId?: string | null }) => void;
  onSelectTicket: (ticketId: string) => void;
  onNavigateView: (view: "office" | "map" | "tickets" | "analytics" | "settings") => void;
  onOpenWebhooks?: () => void;
  onOpenSelfHeal?: () => void;
  onToggleTelemetry?: () => void;
  onOpenSimulation?: () => void;
  onOpenNewTicket?: () => void;
  onOpenMyTasks?: () => void;
}) {
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const [tasks, setTasks] = useState<BotTask[]>([]);
  const [tickets, setTickets] = useState<TicketBoardRow[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setCursor(0);
    const raf = requestAnimationFrame(() => inputRef.current?.focus());
    let alive = true;
    fetchCompanyTasks(true)
      .then((list) => {
        if (alive) setTasks(list);
      })
      .catch(() => undefined);
    if (orgId) {
      fetchTicketBoard(orgId)
        .then((list) => {
          if (alive) setTickets(list);
        })
        .catch(() => undefined);
    }
    return () => {
      alive = false;
      cancelAnimationFrame(raf);
    };
  }, [open, orgId]);

  const allItems = useMemo<PaletteItem[]>(() => {
    const out: PaletteItem[] = [];

    for (const g of gates) {
      const botId = g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null;
      out.push({
        id: `gate:${g.gateId}`,
        badge: t(msgs.kindGate),
        tone: "gate",
        title: g.question,
        subtitle: [g.botName ?? g.botId, g.ticketId, g.phase].filter(Boolean).join(" · "),
        searchText: normalize(`gate can ban ${g.question} ${g.botName ?? ""} ${g.botId ?? ""} ${g.ticketId ?? ""} ${g.phase ?? ""}`),
        onSelect: () => {
          onClose();
          if (botId) onSelectBot(botId);
          else if (g.ticketId) onSelectTicket(g.ticketId);
        },
      });
    }

    for (const [idx, f] of findings.entries()) {
      out.push({
        id: `finding:${f.kind}:${f.ticketId ?? idx}`,
        badge: t(msgs.kindAlert),
        tone: "alert",
        title: f.message,
        subtitle: [f.ticketId, f.repo].filter(Boolean).join(" · "),
        searchText: normalize(`alert watchdog ${f.message} ${f.ticketId ?? ""} ${f.repo ?? ""}`),
        onSelect: () => {
          onClose();
          if (f.ticketId) onSelectTicket(f.ticketId);
          else if (onOpenSelfHeal) onOpenSelfHeal();
          else onNavigateView("tickets");
        },
      });
    }

    const sortedBots = [...bots].sort((a, b) => (gateCounts[b.id] ?? 0) - (gateCounts[a.id] ?? 0));
    for (const b of sortedBots) {
      const gCount = gateCounts[b.id] ?? 0;
      out.push({
        id: `bot:${b.id}`,
        badge: t(msgs.kindBot),
        tone: "bot",
        title: b.name,
        subtitle: [b.status, b.repo, b.activeTask?.title].filter(Boolean).join(" · "),
        gateBadge: gCount > 0 ? t(msgs.botGateBadge, { n: gCount }) : undefined,
        searchText: normalize(`bot ${b.name} ${b.id} ${b.repo} ${b.status} ${b.activeTask?.title ?? ""} ${gCount > 0 ? "can ban gate" : ""}`),
        onSelect: () => {
          onClose();
          onSelectBot(b.id);
        },
      });
    }

    for (const tk of tickets) {
      out.push({
        id: `ticket:${tk.id}`,
        badge: t(msgs.kindTicket),
        tone: "ticket",
        title: `${tk.id} · ${tk.title}`,
        subtitle: [tk.route, tk.currentPhase, tk.botName].filter(Boolean).join(" · "),
        searchText: normalize(`ticket ${tk.id} ${tk.title} ${tk.route} ${tk.currentPhase} ${tk.botName ?? ""}`),
        onSelect: () => {
          onClose();
          onSelectTicket(tk.id);
        },
      });
    }

    for (const tk of tasks) {
      const targetBot = tk.botId ? (sessionToBotId.get(tk.botId) ?? tk.botId) : null;
      if (!targetBot) continue;
      out.push({
        id: `task:${tk.taskId}`,
        badge: t(msgs.kindTask),
        tone: "task",
        title: tk.title,
        subtitle: [tk.status, tk.taskId, targetBot].filter(Boolean).join(" · "),
        searchText: normalize(`task ${tk.title} ${tk.taskId} ${tk.status} ${targetBot} ${tk.spec}`),
        onSelect: () => {
          onClose();
          onSelectBot(targetBot, { focusTaskId: tk.taskId });
        },
      });
    }

    out.push(
      {
        id: "view:office",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.viewOffice),
        shortcut: "M",
        searchText: normalize(`office 3d van phong ${t(msgs.viewOffice)}`),
        onSelect: () => {
          onClose();
          onNavigateView("office");
        },
      },
      {
        id: "view:map",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.viewMap),
        shortcut: "M",
        searchText: normalize(`map 2d ban do ${t(msgs.viewMap)}`),
        onSelect: () => {
          onClose();
          onNavigateView("map");
        },
      },
      {
        id: "view:tickets",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.viewTickets),
        shortcut: "B",
        searchText: normalize(`tickets board ${t(msgs.viewTickets)}`),
        onSelect: () => {
          onClose();
          onNavigateView("tickets");
        },
      },
      {
        id: "view:analytics",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.viewAnalytics),
        searchText: normalize(`analytics dashboard thong ke fleet ${t(msgs.viewAnalytics)}`),
        onSelect: () => {
          onClose();
          onNavigateView("analytics");
        },
      },
      {
        id: "view:settings",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.viewSettings),
        shortcut: "G",
        searchText: normalize(`settings cai dat ${t(msgs.viewSettings)}`),
        onSelect: () => {
          onClose();
          onNavigateView("settings");
        },
      },
    );

    if (onOpenWebhooks) {
      out.push({
        id: "act:webhooks",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.viewWebhooks),
        searchText: normalize(`webhooks ci cd github slack ${t(msgs.viewWebhooks)}`),
        onSelect: () => {
          onClose();
          onOpenWebhooks();
        },
      });
    }
    if (onOpenSelfHeal) {
      out.push({
        id: "act:self-heal",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.actSelfHeal),
        searchText: normalize(`self heal watchdog phuc hoi ${t(msgs.actSelfHeal)}`),
        onSelect: () => {
          onClose();
          onOpenSelfHeal();
        },
      });
    }
    if (onToggleTelemetry) {
      out.push({
        id: "act:telemetry",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.actTelemetry),
        searchText: normalize(`telemetry cpu ram live pip ${t(msgs.actTelemetry)}`),
        onSelect: () => {
          onClose();
          onToggleTelemetry();
        },
      });
    }
    if (onOpenSimulation) {
      out.push({
        id: "act:simulation",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.actSimulation),
        searchText: normalize(`simulation dag dieu phoi chay thu ${t(msgs.actSimulation)}`),
        onSelect: () => {
          onClose();
          onOpenSimulation();
        },
      });
    }
    if (onOpenNewTicket) {
      out.push({
        id: "act:new-ticket",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.actNewTicket),
        searchText: normalize(`new ticket tao ${t(msgs.actNewTicket)}`),
        onSelect: () => {
          onClose();
          onOpenNewTicket();
        },
      });
    }
    if (onOpenMyTasks) {
      out.push({
        id: "act:my-tasks",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.actMyTasks),
        searchText: normalize(`my tasks viec cua toi ${t(msgs.actMyTasks)}`),
        onSelect: () => {
          onClose();
          onOpenMyTasks();
        },
      });
    }

    return out;
  }, [
    bots,
    findings,
    gateCounts,
    gates,
    onClose,
    onNavigateView,
    onOpenMyTasks,
    onOpenNewTicket,
    onOpenSelfHeal,
    onOpenSimulation,
    onOpenWebhooks,
    onSelectBot,
    onSelectTicket,
    onToggleTelemetry,
    sessionToBotId,
    tasks,
    tickets,
  ]);

  const filtered = useMemo(() => {
    const q = normalize(query.trim());
    if (!q) return allItems.slice(0, 18);
    const terms = q.split(/\s+/).filter(Boolean);
    return allItems.filter((item) => terms.every((term) => item.searchText.includes(term))).slice(0, 22);
  }, [allItems, query]);

  useEffect(() => {
    setCursor((c) => (filtered.length === 0 ? 0 : Math.min(c, filtered.length - 1)));
  }, [filtered.length]);

  if (!open) return null;

  return (
    <div
      className="bbgo-modal-backdrop fixed inset-0 z-50 flex items-start justify-center bg-black/60 px-4 pt-[12vh] backdrop-blur-sm"
      data-testid="command-palette"
      onClick={onClose}
    >
      <div
        className="bbgo-cmdk-dialog w-full max-w-xl overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            onClose();
          } else if (e.key === "ArrowDown") {
            e.preventDefault();
            if (filtered.length > 0) setCursor((c) => (c + 1) % filtered.length);
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            if (filtered.length > 0) setCursor((c) => (c - 1 + filtered.length) % filtered.length);
          } else if (e.key === "Enter") {
            e.preventDefault();
            const picked = filtered[cursor] ?? filtered[0];
            picked?.onSelect();
          }
        }}
      >
        <div className="flex items-center gap-2.5 border-b border-white/10 px-4 py-3">
          <span className="font-mono text-xs text-cyan-300" aria-hidden>{KEYCAP_CMDK}</span>
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setCursor(0);
            }}
            placeholder={t(msgs.placeholder)}
            className="min-w-0 flex-1 bg-transparent text-sm text-white placeholder-slate-400 outline-none"
            data-testid="cmdk-input"
          />
          <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-slate-400" aria-hidden>
            {KEYCAP_ESC}
          </kbd>
        </div>

        <div className="max-h-[54vh] divide-y divide-white/5 overflow-y-auto" role="listbox">
          {filtered.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs bbgo-muted" data-testid="cmdk-empty">
              {t(msgs.empty)}
            </div>
          ) : (
            filtered.map((item, idx) => {
              const isSelected = idx === cursor;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  onMouseEnter={() => setCursor(idx)}
                  onClick={item.onSelect}
                  data-testid={`cmdk-item-${item.id}`}
                  className={`flex w-full cursor-pointer items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors ${
                    isSelected ? "bg-cyan-500/15" : "hover:bg-white/5"
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    <span className={`bbgo-cmdk-tag tone-${item.tone}`}>
                      {item.badge}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-xs font-semibold text-white">{item.title}</p>
                      {item.subtitle && (
                        <p className="truncate text-[11px] tabular-nums bbgo-muted">{item.subtitle}</p>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {item.gateBadge && (
                      <span className="inline-flex items-center gap-1 rounded border border-rose-400/60 bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-bold text-rose-200">
                        <span className="h-1.5 w-1.5 rounded-full bg-rose-400" aria-hidden />
                        {item.gateBadge}
                      </span>
                    )}
                    {item.shortcut && (
                      <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                        {item.shortcut}
                      </kbd>
                    )}
                  </div>
                </button>
              );
            })
          )}
        </div>

        <div className="flex items-center justify-between border-t border-white/10 px-4 py-2 text-[11px] bbgo-muted">
          <span>{t(msgs.hintNav)}</span>
          <span className="font-mono tabular-nums">{filtered.length}</span>
        </div>
      </div>
    </div>
  );
}
