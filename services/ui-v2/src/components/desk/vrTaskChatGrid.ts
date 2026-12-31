import type { BotBubble, PendingGate } from "@/lib/companyTypes";
import type { BaDevMessage } from "./vrBaDevSync";

export const MAX_VISIBLE_TASK_CHATS = 6;

export type TaskChatSource = "firebase" | "jira" | "ai";
export type TaskChatTabId = "team" | "ai";
export type TaskWorkType = "bugfix" | "feature" | "test" | "review" | "refactor";
export type TaskPanelMainTab = "chat" | "context" | "diff";

export const VALID_TASK_WORK_TYPES: TaskWorkType[] = [
  "bugfix",
  "feature",
  "test",
  "review",
  "refactor",
];

export interface TaskSubtaskItem {
  id: string;
  text: string;
  done: boolean;
}

export interface TaskChatPanelItem {
  id: string;
  source: TaskChatSource;
  title: string;
  jiraKey?: string;
  threadId?: string;
  botId?: string;
  sessionId?: string;
  linkedGateId?: string;
  linkedGateQuestionId?: string;
  linkedGateQuestion?: string;
  activeTab?: TaskChatTabId;
  panelTab?: TaskPanelMainTab;
  repo?: string;
  branch?: string;
  prUrl?: string;
  taskType?: TaskWorkType;
  scratchpad?: string;
  openBlockers?: number;
  subtasks?: TaskSubtaskItem[];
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
              sessionId: incoming.sessionId ?? p.sessionId,
              threadId: incoming.threadId ?? p.threadId,
              jiraKey: incoming.jiraKey ?? p.jiraKey,
              linkedGateId: incoming.linkedGateId ?? p.linkedGateId,
              linkedGateQuestionId: incoming.linkedGateQuestionId ?? p.linkedGateQuestionId,
              linkedGateQuestion: incoming.linkedGateQuestion ?? p.linkedGateQuestion,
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

export function sanitizeHttpsUrlField(raw: unknown): string | undefined {
  if (typeof raw !== "string") return undefined;
  const trimmed = raw.trim().slice(0, 500);
  if (!trimmed) return undefined;
  return trimmed.startsWith("https://") ? trimmed : undefined;
}

export function updateTaskPanelContext(
  panels: TaskChatPanelItem[],
  id: string,
  patch: Partial<Pick<TaskChatPanelItem, "repo" | "branch" | "prUrl" | "taskType" | "scratchpad" | "panelTab">>,
): TaskChatPanelItem[] {
  return panels.map((p) => {
    if (p.id !== id) return p;
    const next: TaskChatPanelItem = { ...p };
    if ("repo" in patch) {
      const clean = typeof patch.repo === "string" ? patch.repo.trim().slice(0, 128) : "";
      next.repo = clean || undefined;
    }
    if ("branch" in patch) {
      const clean = typeof patch.branch === "string" ? patch.branch.trim().slice(0, 128) : "";
      next.branch = clean || undefined;
    }
    if ("prUrl" in patch) {
      next.prUrl = sanitizeHttpsUrlField(patch.prUrl);
    }
    if ("taskType" in patch) {
      next.taskType =
        patch.taskType && VALID_TASK_WORK_TYPES.includes(patch.taskType)
          ? patch.taskType
          : undefined;
    }
    if ("scratchpad" in patch) {
      const clean = typeof patch.scratchpad === "string" ? patch.scratchpad.slice(0, 2000) : "";
      next.scratchpad = clean || undefined;
    }
    if ("panelTab" in patch) {
      next.panelTab =
        patch.panelTab === "context" || patch.panelTab === "diff" || patch.panelTab === "chat"
          ? patch.panelTab
          : undefined;
    }
    return next;
  });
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

export function addTaskPanelSubtask(
  panels: TaskChatPanelItem[],
  panelId: string,
  text: string,
): TaskChatPanelItem[] {
  const clean = text.replace(/\s+/g, " ").trim().slice(0, 160);
  if (!clean) return panels;
  const subId = `sub_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
  return panels.map((p) => {
    if (p.id !== panelId) return p;
    const prev = p.subtasks ?? [];
    if (prev.length >= 30) return p;
    return {
      ...p,
      subtasks: [...prev, { id: subId, text: clean, done: false }],
    };
  });
}

export function toggleTaskPanelSubtask(
  panels: TaskChatPanelItem[],
  panelId: string,
  subtaskId: string,
): TaskChatPanelItem[] {
  return panels.map((p) =>
    p.id === panelId
      ? {
          ...p,
          subtasks: (p.subtasks ?? []).map((s) =>
            s.id === subtaskId ? { ...s, done: !s.done } : s,
          ),
        }
      : p,
  );
}

export function removeTaskPanelSubtask(
  panels: TaskChatPanelItem[],
  panelId: string,
  subtaskId: string,
): TaskChatPanelItem[] {
  return panels.map((p) =>
    p.id === panelId
      ? {
          ...p,
          subtasks: (p.subtasks ?? []).filter((s) => s.id !== subtaskId),
        }
      : p,
  );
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

function homeDesktopStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.home.v2.${(userKey || "anon").trim().toLowerCase()}`;
}

export function sanitizePanelSubtasks(raw: unknown): TaskSubtaskItem[] | undefined {
  if (!Array.isArray(raw) || raw.length === 0) return undefined;
  const seen = new Set<string>();
  const out: TaskSubtaskItem[] = [];
  for (let idx = 0; idx < raw.length; idx += 1) {
    if (out.length >= 30) break;
    const item = raw[idx];
    if (!item || typeof item !== "object") continue;
    const rec = item as Partial<TaskSubtaskItem>;
    const text = typeof rec.text === "string" ? rec.text.replace(/\s+/g, " ").trim().slice(0, 160) : "";
    if (!text) continue;
    const id = typeof rec.id === "string" && rec.id.trim() ? rec.id.trim().slice(0, 64) : `sub_${idx}`;
    if (seen.has(id)) continue;
    seen.add(id);
    out.push({ id, text, done: Boolean(rec.done) });
  }
  return out.length > 0 ? out : undefined;
}

export function sanitizeTaskChatPanels(raw: unknown): TaskChatPanelItem[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((x): x is TaskChatPanelItem => Boolean(x && typeof x.id === "string" && typeof x.title === "string"))
    .slice(0, 18)
    .map((x) => {
      const subtasks = sanitizePanelSubtasks(x.subtasks);
      return {
        id: x.id,
        source: x.source === "jira" || x.source === "ai" ? x.source : "firebase",
        title: x.title.slice(0, 120),
        jiraKey: typeof x.jiraKey === "string" ? x.jiraKey.slice(0, 32) : undefined,
        threadId: typeof x.threadId === "string" ? x.threadId.slice(0, 64) : undefined,
        botId: typeof x.botId === "string" ? x.botId.slice(0, 64) : undefined,
        sessionId: typeof x.sessionId === "string" ? x.sessionId.slice(0, 64) : undefined,
        linkedGateId: typeof x.linkedGateId === "string" ? x.linkedGateId.slice(0, 64) : undefined,
        linkedGateQuestionId: typeof x.linkedGateQuestionId === "string" ? x.linkedGateQuestionId.slice(0, 64) : undefined,
        linkedGateQuestion: typeof x.linkedGateQuestion === "string" ? x.linkedGateQuestion.slice(0, 500) : undefined,
        activeTab: x.activeTab === "ai" || x.activeTab === "team" ? x.activeTab : undefined,
        panelTab:
          x.panelTab === "chat" || x.panelTab === "context" || x.panelTab === "diff"
            ? x.panelTab
            : undefined,
        repo: typeof x.repo === "string" && x.repo.trim() ? x.repo.trim().slice(0, 128) : undefined,
        branch: typeof x.branch === "string" && x.branch.trim() ? x.branch.trim().slice(0, 128) : undefined,
        prUrl: sanitizeHttpsUrlField(x.prUrl),
        taskType:
          x.taskType && VALID_TASK_WORK_TYPES.includes(x.taskType) ? x.taskType : undefined,
        scratchpad:
          typeof x.scratchpad === "string" && x.scratchpad.length > 0
            ? x.scratchpad.slice(0, 2000)
            : undefined,
        openBlockers: typeof x.openBlockers === "number" ? Math.max(0, x.openBlockers) : 0,
        ...(subtasks ? { subtasks } : {}),
        minimized: Boolean(x.minimized),
        lastActiveAt: typeof x.lastActiveAt === "number" ? x.lastActiveAt : 0,
      };
    });
}

export function loadTaskChatPanels(userKey?: string | null): TaskChatPanelItem[] {
  try {
    const raw = window.localStorage.getItem(panelsStorageKey(userKey));
    if (!raw) return [];
    return sanitizeTaskChatPanels(JSON.parse(raw));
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

export function reorderTaskChatPanels(
  panels: TaskChatPanelItem[],
  sourceId: string,
  targetId: string,
): TaskChatPanelItem[] {
  if (!sourceId || !targetId || sourceId === targetId) return panels;
  const fromIdx = panels.findIndex((p) => p.id === sourceId);
  const toIdx = panels.findIndex((p) => p.id === targetId);
  if (fromIdx === -1 || toIdx === -1) return panels;
  const copy = [...panels];
  const [moved] = copy.splice(fromIdx, 1);
  copy.splice(toIdx, 0, moved);
  return copy;
}

export const MAX_TASK_CHAT_PRESETS = 12;

export interface TaskChatPreset {
  id: string;
  name: string;
  panels: TaskChatPanelItem[];
  updatedAt: string;
  isDefault?: boolean;
}

function presetsStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.presets.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

export function sanitizeTaskChatPresets(raw: unknown): TaskChatPreset[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: TaskChatPreset[] = [];
  let hasDefault = false;
  for (const item of raw) {
    if (out.length >= MAX_TASK_CHAT_PRESETS) break;
    if (!item || typeof item !== "object") continue;
    const rec = item as Partial<TaskChatPreset>;
    const id = typeof rec.id === "string" ? rec.id.trim().slice(0, 64) : "";
    const name = typeof rec.name === "string" ? rec.name.trim().slice(0, 60) : "";
    if (!id || !name || seen.has(id)) continue;
    seen.add(id);
    const panels = sanitizeTaskChatPanels(rec.panels)
      .slice(0, MAX_VISIBLE_TASK_CHATS)
      .map((p) => ({ ...p, minimized: false }));
    const updatedAt =
      typeof rec.updatedAt === "string" && rec.updatedAt.trim()
        ? rec.updatedAt.trim().slice(0, 40)
        : new Date().toISOString();
    const isDefault = rec.isDefault === true && !hasDefault;
    if (isDefault) hasDefault = true;
    out.push({
      id,
      name,
      panels,
      updatedAt,
      ...(isDefault ? { isDefault: true } : {}),
    });
  }
  return out;
}

export function loadTaskChatPresets(userKey?: string | null): TaskChatPreset[] {
  try {
    const raw = window.localStorage.getItem(presetsStorageKey(userKey));
    if (!raw) return [];
    return sanitizeTaskChatPresets(JSON.parse(raw));
  } catch {
    return [];
  }
}

export function saveTaskChatPresets(
  userKey: string | null | undefined,
  presets: TaskChatPreset[],
): void {
  try {
    window.localStorage.setItem(
      presetsStorageKey(userKey),
      JSON.stringify(sanitizeTaskChatPresets(presets)),
    );
  } catch {
    /* ignore quota errors */
  }
}

export function renameTaskChatPreset(
  presets: TaskChatPreset[],
  presetId: string,
  name: string,
  updatedAt = new Date().toISOString(),
): TaskChatPreset[] {
  const cleanName = name.trim().slice(0, 60);
  if (!cleanName) return presets;
  return presets.map((p) =>
    p.id === presetId ? { ...p, name: cleanName, updatedAt: updatedAt.slice(0, 40) } : p,
  );
}

export function overwriteTaskChatPreset(
  presets: TaskChatPreset[],
  presetId: string,
  panels: TaskChatPanelItem[],
  updatedAt = new Date().toISOString(),
): TaskChatPreset[] {
  const cleanPanels = sanitizeTaskChatPanels(panels)
    .slice(0, MAX_VISIBLE_TASK_CHATS)
    .map((p) => ({ ...p, minimized: false }));
  return presets.map((p) =>
    p.id === presetId
      ? { ...p, panels: cleanPanels, updatedAt: updatedAt.slice(0, 40) }
      : p,
  );
}

export function setDefaultTaskChatPreset(
  presets: TaskChatPreset[],
  presetId: string | null,
): TaskChatPreset[] {
  return presets.map((p) => {
    if (presetId && p.id === presetId) {
      return { ...p, isDefault: true };
    }
    const copy = { ...p };
    delete copy.isDefault;
    return copy;
  });
}

/* -------------------------------------------------------------------------- */
/* macOS Sonoma-style Home Screen Widget Desktop Configuration                */
/* -------------------------------------------------------------------------- */

export type HomeWidgetSize = "S" | "M" | "L";

export type HomeBuiltInWidgetId =
  | "jira"
  | "priority_queue"
  | "pomodoro"
  | "kpi"
  | "checklist"
  | "notes"
  | "sessions"
  | "git_commits"
  | "snippets"
  | "standup";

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
  defaultSize: HomeWidgetSize;
}> = [
  { builtInId: "standup", defaultSize: "M" },
  { builtInId: "snippets", defaultSize: "M" },
  { builtInId: "jira", defaultSize: "L" },
  { builtInId: "priority_queue", defaultSize: "M" },
  { builtInId: "kpi", defaultSize: "S" },
  { builtInId: "git_commits", defaultSize: "M" },
  { builtInId: "sessions", defaultSize: "S" },
  { builtInId: "pomodoro", defaultSize: "S" },
  { builtInId: "checklist", defaultSize: "M" },
  { builtInId: "notes", defaultSize: "M" },
];

export const DEFAULT_HOME_DESKTOP_CONFIG: HomeDesktopConfig = {
  wallpaper: "sonoma",
  widgets: [
    { id: "hw_standup", kind: "builtin", builtInId: "standup", size: "M" },
    { id: "hw_snippets", kind: "builtin", builtInId: "snippets", size: "M" },
    { id: "hw_jira", kind: "builtin", builtInId: "jira", size: "L" },
    { id: "hw_priority_queue", kind: "builtin", builtInId: "priority_queue", size: "M" },
    { id: "hw_git_commits", kind: "builtin", builtInId: "git_commits", size: "M" },
    { id: "hw_sessions", kind: "builtin", builtInId: "sessions", size: "S" },
    { id: "hw_checklist", kind: "builtin", builtInId: "checklist", size: "S" },
    { id: "hw_notes", kind: "builtin", builtInId: "notes", size: "S" },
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

export function reorderHomeWidget(
  config: HomeDesktopConfig,
  sourceId: string,
  targetId: string,
): HomeDesktopConfig {
  if (!sourceId || !targetId || sourceId === targetId) return config;
  const fromIdx = config.widgets.findIndex((w) => w.id === sourceId);
  const toIdx = config.widgets.findIndex((w) => w.id === targetId);
  if (fromIdx === -1 || toIdx === -1) return config;
  const copy = [...config.widgets];
  const [moved] = copy.splice(fromIdx, 1);
  copy.splice(toIdx, 0, moved);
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

export function sanitizeHomeDesktopConfig(raw: unknown): HomeDesktopConfig {
  if (!raw || typeof raw !== "object") return DEFAULT_HOME_DESKTOP_CONFIG;
  const parsed = raw as Partial<HomeDesktopConfig>;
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
}

export function loadHomeDesktopConfig(userKey?: string | null): HomeDesktopConfig {
  try {
    const raw = window.localStorage.getItem(homeDesktopStorageKey(userKey));
    if (!raw) return DEFAULT_HOME_DESKTOP_CONFIG;
    return sanitizeHomeDesktopConfig(JSON.parse(raw));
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

export function pickSessionForTaskPanel(
  bot: BotBubble | undefined | null,
  panels: TaskChatPanelItem[],
  currentPanelId?: string,
): string | undefined {
  if (!bot || !bot.sessions || bot.sessions.length === 0) return undefined;
  const currentPanel = panels.find((p) => p.id === currentPanelId);
  if (currentPanel?.sessionId) {
    const existing = bot.sessions.find((s) => s.sessionId === currentPanel.sessionId);
    if (existing) return existing.sessionId;
  }
  const claimedSessions = new Set<string>();
  for (const p of panels) {
    if (p.id !== currentPanelId && p.botId === bot.id && p.sessionId) {
      claimedSessions.add(p.sessionId);
    }
  }
  const unclaimed = bot.sessions.find((s) => !claimedSessions.has(s.sessionId));
  if (unclaimed) return unclaimed.sessionId;
  return bot.sessions[0]?.sessionId;
}

export function resolvePanelGateSuggestion(
  gate: PendingGate | undefined | null,
  messages: BaDevMessage[],
  questionMessageId?: string,
): {
  gateId: string;
  messageId: string;
  resolution: string;
  note: string;
  decidedBy: string;
  decisionSummary: string;
} | null {
  if (!gate) return null;
  const targetMsg = messages.find((m) =>
    questionMessageId ? m.id === questionMessageId : m.body?.includes(gate.gateId),
  );
  if (!targetMsg || targetMsg.resolutionStatus !== "resolved") return null;

  let resolution: string = targetMsg.selectedOption ?? "";
  if (targetMsg.selectedOption === "A" && targetMsg.optionA) {
    resolution = targetMsg.optionA;
  } else if (targetMsg.selectedOption === "B" && targetMsg.optionB) {
    resolution = targetMsg.optionB;
  }

  const decidedBy = targetMsg.resolvedByName || "BA";
  const note = targetMsg.decisionNote ? `[BA ${decidedBy}]: ${targetMsg.decisionNote}` : `[BA ${decidedBy}]`;
  const decisionSummary = `${resolution} — ${targetMsg.decisionNote || ""}`.trim();

  return {
    gateId: gate.gateId,
    messageId: targetMsg.id,
    resolution,
    note,
    decidedBy,
    decisionSummary,
  };
}
