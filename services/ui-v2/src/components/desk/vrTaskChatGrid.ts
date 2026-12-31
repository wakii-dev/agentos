import type { PendingGate } from "@/lib/companyTypes";

export const MAX_VISIBLE_TASK_CHATS = 6;

export type TaskChatSource = "firebase" | "jira" | "ai";
export type TaskChatTabId = "team" | "ai";

export interface TaskChatPanelItem {
  id: string;
  source: TaskChatSource;
  title: string;
  jiraKey?: string;
  threadId?: string;
  botId?: string;
  activeTab?: TaskChatTabId;
  openBlockers?: number;
  minimized: boolean;
  lastActiveAt: number;
}

export interface GateDiscussionPayload {
  kind: "question";
  severity: "blocker";
  text: string;
  optionA: string;
  optionB: string;
  suggestedTitle: string;
  suggestedJiraKey?: string;
}

export interface DynamicSlotPlacement {
  rows: 1 | 2;
  /** Tailwind grid-cols-6 column span per visible panel index. */
  colSpans: number[];
  label: string;
}

export function getTaskPanelTab(panel: Pick<TaskChatPanelItem, "activeTab" | "source" | "threadId">): TaskChatTabId {
  if (panel.activeTab === "team" || panel.activeTab === "ai") return panel.activeTab;
  return panel.source === "ai" && !panel.threadId ? "ai" : "team";
}

/**
 * Exact dynamic grid placement for 1..6 simultaneous chat panels:
 * - 1: full screen (6)
 * - 2: 50 / 50 (3, 3)
 * - 3: 3 equal columns (2, 2, 2)
 * - 4: 2 rows — 3 on top, 1 wide bottom (2, 2, 2, 6)
 * - 5: 2 rows — 3 on top, 2 on bottom (2, 2, 2, 3, 3)
 * - 6: 2 rows — 3 on top, 3 on bottom (2, 2, 2, 2, 2, 2)
 */
export function computeDynamicChatGridSlots(visibleCount: number): DynamicSlotPlacement {
  const count = Math.max(0, Math.min(MAX_VISIBLE_TASK_CHATS, Math.floor(visibleCount)));
  switch (count) {
    case 0:
      return { rows: 1, colSpans: [], label: "0/6" };
    case 1:
      return { rows: 1, colSpans: [6], label: "1/6 · Full" };
    case 2:
      return { rows: 1, colSpans: [3, 3], label: "2/6 · 50/50" };
    case 3:
      return { rows: 1, colSpans: [2, 2, 2], label: "3/6 · 3 cột" };
    case 4:
      return { rows: 2, colSpans: [2, 2, 2, 6], label: "4/6 · 3+1" };
    case 5:
      return { rows: 2, colSpans: [2, 2, 2, 3, 3], label: "5/6 · 3+2" };
    default:
      return { rows: 2, colSpans: [2, 2, 2, 2, 2, 2], label: "6/6 · 3+3" };
  }
}

export function getColSpanClass(span: number): string {
  switch (span) {
    case 2:
      return "col-span-6 md:col-span-2";
    case 3:
      return "col-span-6 md:col-span-3";
    default:
      return "col-span-6";
  }
}

function enforceVisibleCap(panels: TaskChatPanelItem[], protectedId: string): TaskChatPanelItem[] {
  const visible = panels.filter((p) => !p.minimized);
  if (visible.length <= MAX_VISIBLE_TASK_CHATS) return panels;
  const overflow = visible.length - MAX_VISIBLE_TASK_CHATS;
  const candidates = visible
    .filter((p) => p.id !== protectedId)
    .sort((a, b) => a.lastActiveAt - b.lastActiveAt)
    .slice(0, overflow);
  const toMinimize = new Set(candidates.map((c) => c.id));
  return panels.map((p) => (toMinimize.has(p.id) ? { ...p, minimized: true } : p));
}

export function openTaskChatPanel(
  panels: TaskChatPanelItem[],
  incoming: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">,
  now = Date.now(),
): TaskChatPanelItem[] {
  const existing = panels.find((p) => p.id === incoming.id);
  const updated = existing
    ? panels.map((p) =>
        p.id === incoming.id
          ? {
              ...p,
              ...incoming,
              activeTab: incoming.activeTab ?? p.activeTab,
              botId: incoming.botId ?? p.botId,
              threadId: incoming.threadId ?? p.threadId,
              jiraKey: incoming.jiraKey ?? p.jiraKey,
              minimized: false,
              lastActiveAt: now,
            }
          : p,
      )
    : [...panels, { ...incoming, minimized: false, lastActiveAt: now }];
  return enforceVisibleCap(updated, incoming.id);
}

export function setTaskPanelTab(
  panels: TaskChatPanelItem[],
  id: string,
  tab: TaskChatTabId,
  now = Date.now(),
): TaskChatPanelItem[] {
  return panels.map((p) => (p.id === id ? { ...p, activeTab: tab, lastActiveAt: now } : p));
}

export function linkTaskPanelBot(
  panels: TaskChatPanelItem[],
  id: string,
  botId: string | undefined,
): TaskChatPanelItem[] {
  return panels.map((p) => (p.id === id ? { ...p, botId: botId || undefined } : p));
}

export function linkTaskPanelThread(
  panels: TaskChatPanelItem[],
  id: string,
  threadId: string,
  title?: string,
  jiraKey?: string,
): TaskChatPanelItem[] {
  return panels.map((p) =>
    p.id === id
      ? {
          ...p,
          threadId,
          title: title ? title.slice(0, 120) : p.title,
          jiraKey: jiraKey ? jiraKey.slice(0, 32) : p.jiraKey,
        }
      : p,
  );
}

export function minimizeTaskChatPanel(
  panels: TaskChatPanelItem[],
  id: string,
): TaskChatPanelItem[] {
  return panels.map((p) => (p.id === id ? { ...p, minimized: true } : p));
}

export function restoreTaskChatPanel(
  panels: TaskChatPanelItem[],
  id: string,
  now = Date.now(),
): TaskChatPanelItem[] {
  const exists = panels.some((p) => p.id === id);
  if (!exists) return panels;
  const updated = panels.map((p) =>
    p.id === id ? { ...p, minimized: false, lastActiveAt: now } : p,
  );
  return enforceVisibleCap(updated, id);
}

export function closeTaskChatPanel(
  panels: TaskChatPanelItem[],
  id: string,
): TaskChatPanelItem[] {
  return panels.filter((p) => p.id !== id);
}

export function partitionTaskChatPanels(panels: TaskChatPanelItem[]): {
  visible: TaskChatPanelItem[];
  minimized: TaskChatPanelItem[];
  placement: DynamicSlotPlacement;
} {
  const visible = panels.filter((p) => !p.minimized).slice(0, MAX_VISIBLE_TASK_CHATS);
  const visibleIds = new Set(visible.map((v) => v.id));
  const minimized = panels.filter((p) => !visibleIds.has(p.id));
  return {
    visible,
    minimized,
    placement: computeDynamicChatGridSlots(visible.length),
  };
}

export function buildGateDiscussionPayload(
  gate: Pick<PendingGate, "gateId" | "question" | "options" | "ticketId" | "botName">,
): GateDiscussionPayload {
  const cleanQuestion = gate.question.trim() || `Gate ${gate.gateId}`;
  const headerParts = [
    gate.ticketId ? `[${gate.ticketId}]` : null,
    gate.botName ? `Bot ${gate.botName}` : null,
    `Gate ${gate.gateId}`,
  ].filter(Boolean);
  const optionA = gate.options[0] || "approve";
  const optionB = gate.options[1] || "reject";
  const text = `${headerParts.join(" · ")} đang chờ chốt với BA:\n${cleanQuestion}`;
  return {
    kind: "question",
    severity: "blocker",
    text,
    optionA,
    optionB,
    suggestedTitle: gate.ticketId ? `Gate ${gate.ticketId}` : cleanQuestion.slice(0, 60),
    suggestedJiraKey: gate.ticketId ?? undefined,
  };
}

function panelsStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.panels.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

function modeStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.mode.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

function homeDesktopStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.home.v2.${(userKey || "anon").trim().toLowerCase()}`;
}

export function loadTaskChatPanels(userKey?: string | null): TaskChatPanelItem[] {
  try {
    const raw = window.localStorage.getItem(panelsStorageKey(userKey));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((x): x is TaskChatPanelItem => Boolean(x && typeof x.id === "string" && typeof x.title === "string"))
      .slice(0, 18)
      .map((x) => ({
        id: x.id,
        source: x.source === "jira" || x.source === "ai" ? x.source : "firebase",
        title: x.title.slice(0, 120),
        jiraKey: typeof x.jiraKey === "string" ? x.jiraKey.slice(0, 32) : undefined,
        threadId: typeof x.threadId === "string" ? x.threadId.slice(0, 64) : undefined,
        botId: typeof x.botId === "string" ? x.botId.slice(0, 64) : undefined,
        activeTab: x.activeTab === "ai" || x.activeTab === "team" ? x.activeTab : undefined,
        openBlockers: typeof x.openBlockers === "number" ? Math.max(0, x.openBlockers) : 0,
        minimized: Boolean(x.minimized),
        lastActiveAt: typeof x.lastActiveAt === "number" ? x.lastActiveAt : 0,
      }));
  } catch {
    return [];
  }
}

export function saveTaskChatPanels(userKey: string | null | undefined, panels: TaskChatPanelItem[]): void {
  try {
    window.localStorage.setItem(panelsStorageKey(userKey), JSON.stringify(panels.slice(0, 18)));
  } catch {
    /* ignore quota errors */
  }
}

export type DeskViewMode = "os" | "vr3d";

export function loadDeskViewMode(userKey?: string | null): DeskViewMode {
  try {
    const raw = window.localStorage.getItem(modeStorageKey(userKey));
    return raw === "vr3d" ? "vr3d" : "os";
  } catch {
    return "os";
  }
}

export function saveDeskViewMode(userKey: string | null | undefined, mode: DeskViewMode): void {
  try {
    window.localStorage.setItem(modeStorageKey(userKey), mode);
  } catch {
    /* ignore quota errors */
  }
}

/* -------------------------------------------------------------------------- */
/* macOS Sonoma-style Home Screen Widget Desktop Configuration                */
/* -------------------------------------------------------------------------- */

export type HomeWidgetSize = "S" | "M" | "L";

export type HomeBuiltInWidgetId =
  | "jira"
  | "pomodoro"
  | "kpi"
  | "checklist"
  | "notes"
  | "sessions";

export type HomeWallpaperId = "sonoma" | "sequoia" | "midnight" | "slate";

export interface HomePinnedWidget {
  id: string;
  kind: "builtin" | "custom";
  builtInId?: HomeBuiltInWidgetId;
  customDefId?: string;
  size: HomeWidgetSize;
}

export interface HomeDesktopConfig {
  wallpaper: HomeWallpaperId;
  widgets: HomePinnedWidget[];
}

export const HOME_WALLPAPERS: Array<{
  id: HomeWallpaperId;
  label: string;
  previewClass: string;
  backdropClass: string;
}> = [
  {
    id: "sonoma",
    label: "Sonoma Twilight",
    previewClass: "from-sky-500/70 via-indigo-900 to-emerald-500/60",
    backdropClass:
      "bg-[radial-gradient(ellipse_at_top_left,_rgba(56,189,248,0.18),_transparent_52%),radial-gradient(ellipse_at_bottom_right,_rgba(16,185,129,0.14),_transparent_55%),linear-gradient(180deg,#081020_0%,#050912_100%)]",
  },
  {
    id: "sequoia",
    label: "Sequoia Night",
    previewClass: "from-emerald-500/70 via-teal-950 to-amber-500/50",
    backdropClass:
      "bg-[radial-gradient(ellipse_at_top_right,_rgba(16,185,129,0.18),_transparent_50%),radial-gradient(ellipse_at_bottom_left,_rgba(245,158,11,0.11),_transparent_55%),linear-gradient(180deg,#061316_0%,#04090c_100%)]",
  },
  {
    id: "midnight",
    label: "Midnight Studio",
    previewClass: "from-violet-500/70 via-slate-900 to-blue-600/60",
    backdropClass:
      "bg-[radial-gradient(ellipse_at_top,_rgba(139,92,246,0.20),_transparent_54%),radial-gradient(ellipse_at_bottom_right,_rgba(59,130,246,0.14),_transparent_55%),linear-gradient(180deg,#0b0c1c_0%,#05060f_100%)]",
  },
  {
    id: "slate",
    label: "Graphite Pro",
    previewClass: "from-slate-500/60 via-slate-900 to-slate-800",
    backdropClass:
      "bg-[radial-gradient(ellipse_at_top,_rgba(148,163,184,0.13),_transparent_55%),linear-gradient(180deg,#0a0f18_0%,#06080f_100%)]",
  },
];

export const HOME_WIDGET_CATALOG: Array<{
  builtInId: HomeBuiltInWidgetId;
  title: string;
  subtitle: string;
  defaultSize: HomeWidgetSize;
  category: string;
}> = [
  {
    builtInId: "jira",
    title: "Jira Sync (RAI MCP)",
    subtitle: "Chọn issue để mở thẳng vào lưới Task Chat",
    defaultSize: "L",
    category: "Công việc",
  },
  {
    builtInId: "kpi",
    title: "Chỉ số công việc",
    subtitle: "Agent chạy, Gate chờ, Task & SLA thời gian thực",
    defaultSize: "S",
    category: "Theo dõi",
  },
  {
    builtInId: "pomodoro",
    title: "Pomodoro & Tập trung",
    subtitle: "Đồng hồ đếm ngược 25p / 50p đồng bộ cả OS",
    defaultSize: "S",
    category: "Tập trung",
  },
  {
    builtInId: "checklist",
    title: "Checklist hôm nay",
    subtitle: "Đầu việc cá nhân trong ca làm việc",
    defaultSize: "M",
    category: "Ghi nhớ",
  },
  {
    builtInId: "notes",
    title: "Quick Notes",
    subtitle: "Ghi chú nhanh spec, câu hỏi BA & lệnh nháp",
    defaultSize: "M",
    category: "Ghi nhớ",
  },
  {
    builtInId: "sessions",
    title: "AI & Luồng Task Chat",
    subtitle: "Mở nhanh phiên AI hoặc luồng BA ↔ DEV gần đây",
    defaultSize: "S",
    category: "Điều phối",
  },
];

export const DEFAULT_HOME_DESKTOP_CONFIG: HomeDesktopConfig = {
  wallpaper: "sonoma",
  widgets: [
    { id: "hw_jira", kind: "builtin", builtInId: "jira", size: "L" },
    { id: "hw_kpi", kind: "builtin", builtInId: "kpi", size: "S" },
    { id: "hw_checklist", kind: "builtin", builtInId: "checklist", size: "M" },
    { id: "hw_pomodoro", kind: "builtin", builtInId: "pomodoro", size: "S" },
    { id: "hw_notes", kind: "builtin", builtInId: "notes", size: "M" },
  ],
};

const VALID_WALLPAPERS = new Set<HomeWallpaperId>(HOME_WALLPAPERS.map((w) => w.id));
const VALID_BUILTINS = new Set<HomeBuiltInWidgetId>(HOME_WIDGET_CATALOG.map((w) => w.builtInId));
const VALID_SIZES = new Set<HomeWidgetSize>(["S", "M", "L"]);

export function getHomeWidgetSpanClass(size: HomeWidgetSize): string {
  switch (size) {
    case "S":
      return "col-span-12 md:col-span-6 xl:col-span-4";
    case "L":
      return "col-span-12 xl:col-span-8";
    default:
      return "col-span-12 md:col-span-6 xl:col-span-6";
  }
}

export function pinHomeBuiltInWidget(
  config: HomeDesktopConfig,
  builtInId: HomeBuiltInWidgetId,
): HomeDesktopConfig {
  if (config.widgets.some((w) => w.kind === "builtin" && w.builtInId === builtInId)) {
    return config;
  }
  const meta = HOME_WIDGET_CATALOG.find((item) => item.builtInId === builtInId);
  return {
    ...config,
    widgets: [
      ...config.widgets,
      {
        id: `hw_${builtInId}`,
        kind: "builtin",
        builtInId,
        size: meta?.defaultSize ?? "M",
      },
    ],
  };
}

export function pinHomeCustomWidget(
  config: HomeDesktopConfig,
  customDefId: string,
  size: HomeWidgetSize = "S",
): HomeDesktopConfig {
  if (!customDefId.trim()) return config;
  if (config.widgets.some((w) => w.kind === "custom" && w.customDefId === customDefId)) {
    return config;
  }
  return {
    ...config,
    widgets: [
      ...config.widgets,
      {
        id: `hw_custom_${customDefId}`,
        kind: "custom",
        customDefId,
        size,
      },
    ],
  };
}

export function removeHomeWidget(config: HomeDesktopConfig, widgetId: string): HomeDesktopConfig {
  return {
    ...config,
    widgets: config.widgets.filter((w) => w.id !== widgetId),
  };
}

export function resizeHomeWidget(
  config: HomeDesktopConfig,
  widgetId: string,
  size: HomeWidgetSize,
): HomeDesktopConfig {
  return {
    ...config,
    widgets: config.widgets.map((w) => (w.id === widgetId ? { ...w, size } : w)),
  };
}

export function moveHomeWidget(
  config: HomeDesktopConfig,
  widgetId: string,
  direction: -1 | 1,
): HomeDesktopConfig {
  const index = config.widgets.findIndex((w) => w.id === widgetId);
  if (index === -1) return config;
  const nextIndex = index + direction;
  if (nextIndex < 0 || nextIndex >= config.widgets.length) return config;
  const copy = [...config.widgets];
  const [item] = copy.splice(index, 1);
  copy.splice(nextIndex, 0, item);
  return {
    ...config,
    widgets: copy,
  };
}

export function setHomeWallpaper(
  config: HomeDesktopConfig,
  wallpaper: HomeWallpaperId,
): HomeDesktopConfig {
  return {
    ...config,
    wallpaper,
  };
}

export function loadHomeDesktopConfig(userKey?: string | null): HomeDesktopConfig {
  try {
    const raw = window.localStorage.getItem(homeDesktopStorageKey(userKey));
    if (!raw) return DEFAULT_HOME_DESKTOP_CONFIG;
    const parsed = JSON.parse(raw) as Partial<HomeDesktopConfig> | null;
    if (!parsed || typeof parsed !== "object") return DEFAULT_HOME_DESKTOP_CONFIG;
    const wallpaper: HomeWallpaperId =
      parsed.wallpaper && VALID_WALLPAPERS.has(parsed.wallpaper) ? parsed.wallpaper : "sonoma";
    if (!Array.isArray(parsed.widgets)) {
      return { wallpaper, widgets: DEFAULT_HOME_DESKTOP_CONFIG.widgets };
    }
    const seen = new Set<string>();
    const cleanWidgets: HomePinnedWidget[] = [];
    for (const item of parsed.widgets) {
      if (!item || typeof item !== "object" || typeof item.id !== "string") continue;
      if (seen.has(item.id)) continue;
      const size: HomeWidgetSize = item.size && VALID_SIZES.has(item.size) ? item.size : "M";
      if (item.kind === "builtin" && item.builtInId && VALID_BUILTINS.has(item.builtInId)) {
        seen.add(item.id);
        cleanWidgets.push({ id: item.id, kind: "builtin", builtInId: item.builtInId, size });
      } else if (item.kind === "custom" && typeof item.customDefId === "string" && item.customDefId.trim()) {
        seen.add(item.id);
        cleanWidgets.push({ id: item.id, kind: "custom", customDefId: item.customDefId, size });
      }
    }
    return { wallpaper, widgets: cleanWidgets };
  } catch {
    return DEFAULT_HOME_DESKTOP_CONFIG;
  }
}

export function saveHomeDesktopConfig(
  userKey: string | null | undefined,
  config: HomeDesktopConfig,
): void {
  try {
    window.localStorage.setItem(homeDesktopStorageKey(userKey), JSON.stringify(config));
  } catch {
    /* ignore quota errors */
  }
}
