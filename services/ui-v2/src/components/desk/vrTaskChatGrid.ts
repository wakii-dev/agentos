export const MAX_VISIBLE_TASK_CHATS = 6;

export type TaskChatSource = "firebase" | "jira" | "ai";

export interface TaskChatPanelItem {
  id: string;
  source: TaskChatSource;
  title: string;
  jiraKey?: string;
  threadId?: string;
  botId?: string;
  openBlockers?: number;
  minimized: boolean;
  lastActiveAt: number;
}

export interface DynamicSlotPlacement {
  rows: 1 | 2;
  /** Tailwind grid-cols-6 column span per visible panel index. */
  colSpans: number[];
  label: string;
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
          ? { ...p, ...incoming, minimized: false, lastActiveAt: now }
          : p,
      )
    : [...panels, { ...incoming, minimized: false, lastActiveAt: now }];
  return enforceVisibleCap(updated, incoming.id);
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

function panelsStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.panels.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

function modeStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.mode.v1.${(userKey || "anon").trim().toLowerCase()}`;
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
