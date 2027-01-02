import { useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  dispatchTask,
  fetchCompanyTasks,
  fetchTicketBoard,
  sendChat,
  type TicketBoardRow,
  type WatchFinding,
} from "@/lib/session";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { DeskLayoutPreset } from "@/lib/devDesk";

const msgs = defineMessages({
  placeholder: { id: "shell.cmdk.placeholder", defaultMessage: "Tìm bot, task, gate hoặc gõ lệnh tự nhiên (@bot nội dung)…", description: "Placeholder ô tìm kiếm trong Command Palette Ctrl+K" },
  empty: { id: "shell.cmdk.empty", defaultMessage: "Không tìm thấy kết quả khớp", description: "Trống kết quả tìm kiếm Command Palette" },
  hintNav: { id: "shell.cmdk.hint-nav", defaultMessage: "↑↓ chọn · Enter mở / gửi · Esc đóng", description: "Hướng dẫn phím tắt dưới chân Command Palette" },
  kindGate: { id: "shell.cmdk.kind-gate", defaultMessage: "Cần bạn", description: "Nhãn kết quả Gate chờ duyệt" },
  kindAlert: { id: "shell.cmdk.kind-alert", defaultMessage: "Cảnh báo", description: "Nhãn kết quả Watchdog finding" },
  kindBot: { id: "shell.cmdk.kind-bot", defaultMessage: "Bot", description: "Nhãn kết quả Bot" },
  kindTask: { id: "shell.cmdk.kind-task", defaultMessage: "Task", description: "Nhãn kết quả Task" },
  kindTicket: { id: "shell.cmdk.kind-ticket", defaultMessage: "Ticket", description: "Nhãn kết quả Ticket" },
  kindView: { id: "shell.cmdk.kind-view", defaultMessage: "Điều hướng", description: "Nhãn kết quả điều hướng màn hình" },
  kindPrompt: { id: "shell.cmdk.kind-prompt", defaultMessage: "Lệnh AI", description: "Nhãn kết quả thực thi ngôn ngữ tự nhiên" },
  kindDesk: { id: "shell.cmdk.kind-desk", defaultMessage: "Bàn làm việc", description: "Nhãn hành động nhanh Bàn làm việc Dev" },
  deskOpenNew: { id: "shell.cmdk.desk-open-new", defaultMessage: "Mở panel mới: {bot}", description: "Hành động mở bot trong một panel mới tại Bàn làm việc Dev" },
  deskPresetApply: { id: "shell.cmdk.desk-preset-apply", defaultMessage: "Áp dụng preset: {name}", description: "Hành động áp dụng preset bố cục Bàn làm việc Dev" },
  deskPresetSub: { id: "shell.cmdk.desk-preset-sub", defaultMessage: "Bố cục {mode} · {n} panel", description: "Phụ đề preset bố cục trong Command Palette" },
  viewOffice: { id: "shell.cmdk.view-office", defaultMessage: "Mở Văn phòng 3D", description: "Lệnh chuyển sang Văn phòng 3D" },
  viewDesk: { id: "shell.cmdk.view-desk", defaultMessage: "Mở Bàn làm việc Dev", description: "Lệnh chuyển sang Bàn làm việc Dev" },
  viewMap: { id: "shell.cmdk.view-map", defaultMessage: "Mở Bản đồ 2D", description: "Lệnh chuyển sang Bản đồ 2D" },
  viewTickets: { id: "shell.cmdk.view-tickets", defaultMessage: "Mở Ticket Board", description: "Lệnh chuyển sang Ticket Board" },
  viewAnalytics: { id: "shell.cmdk.view-analytics", defaultMessage: "Mở Analytics Fleet", description: "Lệnh chuyển sang bảng thống kê Analytics" },
  viewSettings: { id: "shell.cmdk.view-settings", defaultMessage: "Mở Cài đặt", description: "Lệnh chuyển sang Cài đặt" },
  viewWebhooks: { id: "shell.cmdk.view-webhooks", defaultMessage: "Mở Cài đặt Webhooks", description: "Lệnh mở thẳng mục Webhook trong Cài đặt" },
  actSelfHeal: { id: "shell.cmdk.act-self-heal", defaultMessage: "Mở Watchdog & Self-Heal", description: "Lệnh mở hộp thoại tự phục hồi Watchdog" },
  actTelemetry: { id: "shell.cmdk.act-telemetry", defaultMessage: "Bật / Tắt Telemetry Live", description: "Lệnh bật tắt thẻ thông số hệ thống" },
  actSimulation: { id: "shell.cmdk.act-simulation", defaultMessage: "Điều phối / Chạy thử DAG", description: "Lệnh mở trình giao task kiểm thử DAG" },
  actNewTicket: { id: "shell.cmdk.act-new-ticket", defaultMessage: "Tạo ticket mới", description: "Lệnh mở form tạo ticket" },
  actQuickMr: { id: "shell.cmdk.act-quick-mr", defaultMessage: "Mở nhanh Review GitLab MR", description: "Lệnh mở Review Workbench trực tiếp không cần ticket" },
  actQuickMrDirect: { id: "shell.cmdk.act-quick-mr-direct", defaultMessage: "Mở nhanh GitLab MR: {ref}", description: "Lệnh mở thẳng MR từ URL hoặc !IID gõ trong Command Palette" },
  actMyTasks: { id: "shell.cmdk.act-my-tasks", defaultMessage: "Xem Việc của tôi", description: "Lệnh mở drawer Việc của tôi" },
  actInbox: { id: "shell.cmdk.act-inbox", defaultMessage: "Mở Hộp cảnh báo & Lịch sử", description: "Lệnh mở hộp thông báo" },
  actMuteSound: { id: "shell.cmdk.act-mute-sound", defaultMessage: "Tắt âm cảnh báo", description: "Lệnh tắt âm báo Gate/Watchdog" },
  actUnmuteSound: { id: "shell.cmdk.act-unmute-sound", defaultMessage: "Bật âm cảnh báo", description: "Lệnh bật âm báo Gate/Watchdog" },
  botGateBadge: { id: "shell.cmdk.bot-gate-badge", defaultMessage: "{n} Cần bạn", description: "Nhãn báo gate chờ trên dòng bot trong Command Palette" },
  nlDispatchTitle: { id: "shell.cmdk.nl-dispatch", defaultMessage: "Giao task cho {bot}: “{prompt}”", description: "Tiêu đề hành động giao task ngôn ngữ tự nhiên" },
  nlDispatchSub: { id: "shell.cmdk.nl-dispatch-sub", defaultMessage: "Điều phối task mới qua hàng đợi và mở khung chat bot", description: "Phụ đề hành động giao task ngôn ngữ tự nhiên" },
  nlChatTitle: { id: "shell.cmdk.nl-chat", defaultMessage: "Gửi tin nhắn tới {bot}: “{prompt}”", description: "Tiêu đề hành động gửi chat ngôn ngữ tự nhiên" },
  nlChatSub: { id: "shell.cmdk.nl-chat-sub", defaultMessage: "Gửi trực tiếp vào phiên chat đang hoạt động", description: "Phụ đề hành động gửi chat ngôn ngữ tự nhiên" },
  nlDispatchError: { id: "shell.cmdk.nl-error", defaultMessage: "Không thực thi được lệnh tới bot", description: "Lỗi thực thi ngôn ngữ tự nhiên trong Command Palette" },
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

function parseNaturalPrompt(
  rawQuery: string,
  bots: BotBubble[],
  selectedBotId?: string | null,
): { targetBot: BotBubble; promptText: string } | null {
  const trimmed = rawQuery.trim();
  if (trimmed.length < 4) return null;

  const chatBots = bots.filter((b) => b.kind !== "terminal");
  if (chatBots.length === 0) return null;

  const mentionMatch = trimmed.match(/^@([^\s:]+)\s*:?\s*(.+)$/);
  if (mentionMatch) {
    const targetToken = normalize(mentionMatch[1]);
    const promptBody = mentionMatch[2].trim();
    if (!promptBody) return null;
    const matchedBot =
      chatBots.find((b) => normalize(b.id) === targetToken || normalize(b.name) === targetToken) ??
      chatBots.find((b) => normalize(b.name).includes(targetToken) || normalize(b.id).includes(targetToken));
    if (matchedBot) {
      return { targetBot: matchedBot, promptText: promptBody };
    }
  }

  const preferredBot =
    (selectedBotId ? chatBots.find((b) => b.id === selectedBotId) : undefined) ?? chatBots[0];
  if (!preferredBot) return null;
  return { targetBot: preferredBot, promptText: trimmed };
}

export function CommandPalette({
  open,
  onClose,
  bots,
  gates,
  findings,
  gateCounts = {},
  orgId,
  selectedBotId,
  sessionToBotId,
  onSelectBot,
  onSelectTicket,
  onNavigateView,
  onOpenWebhooks,
  onOpenSelfHeal,
  onToggleTelemetry,
  onOpenSimulation,
  onOpenNewTicket,
  onOpenQuickMrReview,
  onOpenMyTasks,
  onOpenInbox,
  soundMuted = false,
  onToggleSound,
  deskPresets,
  onOpenBotInDeskPanel,
  onApplyDeskPreset,
}: {
  open: boolean;
  onClose: () => void;
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  gateCounts?: Record<string, number>;
  orgId?: string;
  selectedBotId?: string | null;
  sessionToBotId: Map<string, string>;
  onSelectBot: (botId: string, opts?: { composerMode?: "chat" | "task"; focusTaskId?: string | null }) => void;
  onSelectTicket: (ticketId: string) => void;
  onNavigateView: (view: "office" | "desk" | "map" | "tickets" | "analytics" | "settings") => void;
  onOpenWebhooks?: () => void;
  onOpenSelfHeal?: () => void;
  onToggleTelemetry?: () => void;
  onOpenSimulation?: () => void;
  onOpenNewTicket?: () => void;
  onOpenQuickMrReview?: (mrRef?: string) => void;
  onOpenMyTasks?: () => void;
  onOpenInbox?: () => void;
  soundMuted?: boolean;
  onToggleSound?: () => void;
  deskPresets?: DeskLayoutPreset[];
  onOpenBotInDeskPanel?: (botId: string) => void;
  onApplyDeskPreset?: (preset: DeskLayoutPreset) => void;
}) {
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const [tasks, setTasks] = useState<BotTask[]>([]);
  const [tickets, setTickets] = useState<TicketBoardRow[]>([]);
  const [nlBusy, setNlBusy] = useState(false);
  const [nlError, setNlError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setCursor(0);
    setNlBusy(false);
    setNlError(null);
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
      if (onOpenBotInDeskPanel) {
        out.push({
          id: `desk:new:${b.id}`,
          badge: t(msgs.kindDesk),
          tone: "view",
          title: t(msgs.deskOpenNew, { bot: b.name }),
          subtitle: [b.repo, b.kind, b.status].filter(Boolean).join(" · "),
          searchText: normalize(`desk panel ban lam viec moi open new ${b.name} ${b.id} ${b.repo} ${b.status}`),
          onSelect: () => {
            onClose();
            onOpenBotInDeskPanel(b.id);
          },
        });
      }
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
        id: "view:desk",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.viewDesk),
        searchText: normalize(`desk ban lam viec dev multi panel chat terminal ${t(msgs.viewDesk)}`),
        onSelect: () => {
          onClose();
          onNavigateView("desk");
        },
      },
      ...(onApplyDeskPreset && deskPresets
        ? deskPresets.map((preset) => ({
            id: `desk:preset:${preset.id}`,
            badge: t(msgs.kindDesk),
            tone: "view" as const,
            title: t(msgs.deskPresetApply, { name: preset.name }),
            subtitle: t(msgs.deskPresetSub, { mode: preset.layoutMode, n: preset.panels.length }),
            searchText: normalize(`desk preset bo cuc ban lam viec layout ${preset.name} ${preset.layoutMode}`),
            onSelect: () => {
              onClose();
              onApplyDeskPreset(preset);
            },
          }))
        : []),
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
    if (onOpenInbox) {
      out.push({
        id: "act:inbox",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.actInbox),
        searchText: normalize(`inbox alert bell canh bao lich su ${t(msgs.actInbox)}`),
        onSelect: () => {
          onClose();
          onOpenInbox();
        },
      });
    }
    if (onToggleSound) {
      const soundTitle = t(soundMuted ? msgs.actUnmuteSound : msgs.actMuteSound);
      out.push({
        id: "act:sound-toggle",
        badge: t(msgs.kindView),
        tone: "view",
        title: soundTitle,
        searchText: normalize(`sound mute unmute am thanh chuong ${soundTitle}`),
        onSelect: () => {
          onToggleSound();
          onClose();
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
    if (onOpenQuickMrReview) {
      out.push({
        id: "act:quick-mr",
        badge: t(msgs.kindView),
        tone: "view",
        title: t(msgs.actQuickMr),
        searchText: normalize(`mr merge request gitlab review workbench diff pr ${t(msgs.actQuickMr)}`),
        onSelect: () => {
          onClose();
          onOpenQuickMrReview();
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
    deskPresets,
    findings,
    gateCounts,
    gates,
    onApplyDeskPreset,
    onClose,
    onNavigateView,
    onOpenBotInDeskPanel,
    onOpenInbox,
    onOpenMyTasks,
    onOpenNewTicket,
    onOpenQuickMrReview,
    onOpenSelfHeal,
    onOpenSimulation,
    onOpenWebhooks,
    onSelectBot,
    onSelectTicket,
    onToggleSound,
    onToggleTelemetry,
    sessionToBotId,
    soundMuted,
    tasks,
    tickets,
  ]);

  const filtered = useMemo(() => {
    const trimmed = query.trim();
    const q = normalize(trimmed);
    const directMrMatch =
      onOpenQuickMrReview && (/^!\d+$/.test(trimmed) || /\/-\/merge_requests\/\d+/i.test(trimmed))
        ? trimmed
        : null;
    const directMrItems: PaletteItem[] = directMrMatch
      ? [
          {
            id: "act:quick-mr-direct",
            badge: t(msgs.kindView),
            tone: "view",
            title: t(msgs.actQuickMrDirect, { ref: directMrMatch }),
            searchText: q,
            onSelect: () => {
              onClose();
              onOpenQuickMrReview?.(directMrMatch);
            },
          },
        ]
      : [];

    const base = !q
      ? allItems.slice(0, 18)
      : allItems
          .filter((item) => q.split(/\s+/).filter(Boolean).every((term) => item.searchText.includes(term)))
          .slice(0, 20);

    const parsedNl = directMrMatch ? null : parseNaturalPrompt(query, bots, selectedBotId);
    if (!parsedNl) return [...directMrItems, ...base];

    const { targetBot, promptText } = parsedNl;
    const nlItems: PaletteItem[] = [
      {
        id: "nl:dispatch-task",
        badge: t(msgs.kindPrompt),
        tone: "task",
        title: t(msgs.nlDispatchTitle, { bot: targetBot.name, prompt: promptText }),
        subtitle: t(msgs.nlDispatchSub),
        searchText: normalize(query),
        onSelect: () => {
          if (nlBusy) return;
          setNlBusy(true);
          setNlError(null);
          dispatchTask({
            title: promptText.slice(0, 80),
            spec: promptText,
            botId: targetBot.id,
            orgId,
          })
            .then((created) => {
              onClose();
              onSelectBot(targetBot.id, { focusTaskId: created.taskId });
            })
            .catch((err) => {
              setNlError(err instanceof Error ? err.message : t(msgs.nlDispatchError));
            })
            .finally(() => setNlBusy(false));
        },
      },
      {
        id: "nl:send-chat",
        badge: t(msgs.kindPrompt),
        tone: "bot",
        title: t(msgs.nlChatTitle, { bot: targetBot.name, prompt: promptText }),
        subtitle: t(msgs.nlChatSub),
        searchText: normalize(query),
        onSelect: () => {
          if (nlBusy) return;
          setNlBusy(true);
          setNlError(null);
          sendChat(targetBot.id, promptText)
            .then(() => {
              onClose();
              onSelectBot(targetBot.id, { composerMode: "chat" });
            })
            .catch((err) => {
              setNlError(err instanceof Error ? err.message : t(msgs.nlDispatchError));
            })
            .finally(() => setNlBusy(false));
        },
      },
    ];

    return [...directMrItems, ...base, ...nlItems];
  }, [allItems, bots, nlBusy, onClose, onOpenQuickMrReview, onSelectBot, orgId, query, selectedBotId]);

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
              setNlError(null);
            }}
            placeholder={t(msgs.placeholder)}
            className="min-w-0 flex-1 bg-transparent text-sm text-white placeholder-slate-400 outline-none"
            data-testid="cmdk-input"
          />
          <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-slate-400" aria-hidden>
            {KEYCAP_ESC}
          </kbd>
        </div>

        {nlError && (
          <div className="border-b border-rose-500/30 bg-rose-500/15 px-4 py-2 text-xs text-rose-200">
            {nlError}
          </div>
        )}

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
                  disabled={nlBusy && item.id.startsWith("nl:")}
                  onMouseEnter={() => setCursor(idx)}
                  onClick={item.onSelect}
                  data-testid={`cmdk-item-${item.id}`}
                  className={`flex w-full cursor-pointer items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors disabled:opacity-50 ${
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
