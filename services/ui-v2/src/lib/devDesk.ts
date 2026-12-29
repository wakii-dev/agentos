import type { BotBubble, BotTask } from "@/lib/companyTypes";
import type { GatePriorityFilter } from "@/lib/gatePriority";

export type DeskLayoutMode = "1" | "2" | "3" | "4";
export type DeskScope = "personal" | "all";
export type DeskStatusFilter = "all" | "active" | "queued" | "gate" | "failed" | "done";

export const MAX_DESK_PANELS = 4;
export const MAX_LAYOUT_PRESETS = 8;
const STORAGE_PREFIX = "agentos.dev_desk.v1.";

export type DeskLayoutPresetPanel = {
  botId: string;
  sessionId: string | null;
  focusTaskId: string | null;
  ticketId: string | null;
  pinned: boolean;
  paused?: boolean;
  scrollTop?: number;
};

export type DeskLayoutPreset = {
  id: string;
  name: string;
  layoutMode: DeskLayoutMode;
  sidebarCollapsed: boolean;
  splitRatio?: number;
  panels: DeskLayoutPresetPanel[];
  savedAt: number;
};

export type DeskPanelItem = {
  panelId: string;
  botId: string;
  sessionId: string | null;
  focusTaskId: string | null;
  ticketId: string | null;
  pinned: boolean;
  paused: boolean;
  draftText?: string;
  scrollTop?: number;
  prefillVersion?: number;
};

export type DeskState = {
  scope: DeskScope;
  sidebarCollapsed: boolean;
  pinnedBotIds: string[];
  pinnedRepos: string[];
  gatePriority: GatePriorityFilter;
  statusFilter: DeskStatusFilter;
  repoFilter: string;
  layoutMode: DeskLayoutMode;
  splitRatio?: number;
  activePanelId: string | null;
  maximizedPanelId: string | null;
  panels: DeskPanelItem[];
  layoutPresets?: DeskLayoutPreset[];
  defaultLayoutPresetId?: string | null;
};

export function clampSplitRatio(ratio: number): number {
  if (!Number.isFinite(ratio)) return 0.5;
  return Math.max(0.28, Math.min(0.72, Math.round(ratio * 1000) / 1000));
}

export function defaultSplitRatioForMode(mode: DeskLayoutMode): number {
  return mode === "3" ? 0.57 : 0.5;
}

export const DEFAULT_DESK_STATE: DeskState = {
  scope: "personal",
  sidebarCollapsed: false,
  pinnedBotIds: [],
  pinnedRepos: [],
  gatePriority: "all",
  statusFilter: "all",
  repoFilter: "all",
  layoutMode: "2",
  splitRatio: 0.5,
  activePanelId: null,
  maximizedPanelId: null,
  panels: [],
  layoutPresets: [],
  defaultLayoutPresetId: null,
};

function storageKeyForUser(userKey: string | null | undefined): string {
  const safe = (userKey || "anon").trim().toLowerCase().replace(/[^a-z0-9@._-]/g, "_");
  return `${STORAGE_PREFIX}${safe}`;
}

function parseLayoutMode(value: unknown): DeskLayoutMode | null {
  return value === "1" || value === "2" || value === "3" || value === "4" ? value : null;
}

function parsePresets(raw: unknown): DeskLayoutPreset[] {
  if (!Array.isArray(raw)) return [];
  const out: DeskLayoutPreset[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const obj = item as Partial<DeskLayoutPreset>;
    const mode = parseLayoutMode(obj.layoutMode);
    if (typeof obj.id !== "string" || !obj.id.trim() || typeof obj.name !== "string" || !obj.name.trim() || !mode) {
      continue;
    }
    const panels: DeskLayoutPresetPanel[] = Array.isArray(obj.panels)
      ? obj.panels
          .filter((p): p is DeskLayoutPresetPanel => Boolean(p && typeof p.botId === "string" && p.botId.trim()))
          .slice(0, MAX_DESK_PANELS)
          .map((p) => ({
            botId: p.botId,
            sessionId: typeof p.sessionId === "string" ? p.sessionId : null,
            focusTaskId: typeof p.focusTaskId === "string" ? p.focusTaskId : null,
            ticketId: typeof p.ticketId === "string" ? p.ticketId : null,
            pinned: Boolean(p.pinned),
            paused: Boolean(p.paused),
            scrollTop: typeof p.scrollTop === "number" && Number.isFinite(p.scrollTop) && p.scrollTop >= 0 ? Math.round(p.scrollTop) : 0,
          }))
      : [];
    out.push({
      id: obj.id,
      name: obj.name.trim().slice(0, 60),
      layoutMode: mode,
      sidebarCollapsed: Boolean(obj.sidebarCollapsed),
      splitRatio: typeof obj.splitRatio === "number" ? clampSplitRatio(obj.splitRatio) : undefined,
      panels,
      savedAt: typeof obj.savedAt === "number" && Number.isFinite(obj.savedAt) ? obj.savedAt : Date.now(),
    });
    if (out.length >= MAX_LAYOUT_PRESETS) break;
  }
  return out;
}

export function loadDeskState(userKey: string | null | undefined): DeskState {
  try {
    const raw = window.localStorage.getItem(storageKeyForUser(userKey));
    if (!raw) return { ...DEFAULT_DESK_STATE };
    const parsed = JSON.parse(raw) as Partial<DeskState>;
    const layoutPresets = parsePresets(parsed.layoutPresets);
    const defaultLayoutPresetId =
      typeof parsed.defaultLayoutPresetId === "string" &&
      layoutPresets.some((p) => p.id === parsed.defaultLayoutPresetId)
        ? parsed.defaultLayoutPresetId
        : null;
    const defaultPreset = defaultLayoutPresetId
      ? layoutPresets.find((p) => p.id === defaultLayoutPresetId) ?? null
      : null;

    let panels: DeskPanelItem[] = Array.isArray(parsed.panels)
      ? parsed.panels
          .filter(
            (p): p is DeskPanelItem =>
              Boolean(p && typeof p.panelId === "string" && typeof p.botId === "string"),
          )
          .slice(0, MAX_DESK_PANELS)
          .map((p) => ({
            panelId: p.panelId,
            botId: p.botId,
            sessionId: typeof p.sessionId === "string" ? p.sessionId : null,
            focusTaskId: typeof p.focusTaskId === "string" ? p.focusTaskId : null,
            ticketId: typeof p.ticketId === "string" ? p.ticketId : null,
            pinned: Boolean(p.pinned),
            paused: Boolean(p.paused),
            draftText: typeof p.draftText === "string" ? p.draftText : "",
            scrollTop: typeof p.scrollTop === "number" && Number.isFinite(p.scrollTop) && p.scrollTop >= 0 ? Math.round(p.scrollTop) : 0,
          }))
      : [];

    // Restore default preset panels when starting a session with no open panels
    if (panels.length === 0 && defaultPreset && defaultPreset.panels.length > 0) {
      panels = defaultPreset.panels.slice(0, MAX_DESK_PANELS).map((p) => ({
        panelId: makePanelId(),
        botId: p.botId,
        sessionId: p.sessionId,
        focusTaskId: p.focusTaskId,
        ticketId: p.ticketId,
        pinned: p.pinned,
        paused: Boolean(p.paused),
        draftText: "",
        scrollTop: typeof p.scrollTop === "number" ? p.scrollTop : 0,
      }));
    }

    const parsedMode = parseLayoutMode(parsed.layoutMode);
    const layoutMode: DeskLayoutMode = defaultPreset
      ? defaultPreset.layoutMode
      : parsedMode ??
        (panels.length >= 4
          ? "4"
          : panels.length === 3
            ? "3"
            : panels.length === 2
              ? "2"
              : "1");
    const sidebarCollapsed = defaultPreset
      ? defaultPreset.sidebarCollapsed
      : Boolean(parsed.sidebarCollapsed);
    const splitRatio =
      typeof defaultPreset?.splitRatio === "number"
        ? clampSplitRatio(defaultPreset.splitRatio)
        : typeof parsed.splitRatio === "number"
          ? clampSplitRatio(parsed.splitRatio)
          : defaultSplitRatioForMode(layoutMode);

    const activePanelId =
      typeof parsed.activePanelId === "string" && panels.some((p) => p.panelId === parsed.activePanelId)
        ? parsed.activePanelId
        : panels[0]?.panelId ?? null;
    const maximizedPanelId =
      typeof parsed.maximizedPanelId === "string" && panels.some((p) => p.panelId === parsed.maximizedPanelId)
        ? parsed.maximizedPanelId
        : null;
    return {
      scope: parsed.scope === "all" ? "all" : "personal",
      sidebarCollapsed,
      pinnedBotIds: Array.isArray(parsed.pinnedBotIds)
        ? parsed.pinnedBotIds.filter((x): x is string => typeof x === "string")
        : [],
      pinnedRepos: Array.isArray(parsed.pinnedRepos)
        ? parsed.pinnedRepos.filter((x): x is string => typeof x === "string")
        : [],
      gatePriority:
        parsed.gatePriority === "urgent" ||
        parsed.gatePriority === "high" ||
        parsed.gatePriority === "normal"
          ? parsed.gatePriority
          : "all",
      statusFilter:
        parsed.statusFilter === "active" ||
        parsed.statusFilter === "queued" ||
        parsed.statusFilter === "gate" ||
        parsed.statusFilter === "failed" ||
        parsed.statusFilter === "done"
          ? parsed.statusFilter
          : "all",
      repoFilter: typeof parsed.repoFilter === "string" ? parsed.repoFilter : "all",
      layoutMode,
      splitRatio,
      activePanelId,
      maximizedPanelId,
      panels,
      layoutPresets,
      defaultLayoutPresetId,
    };
  } catch {
    return { ...DEFAULT_DESK_STATE };
  }
}

export function saveDeskState(userKey: string | null | undefined, state: DeskState): void {
  try {
    window.localStorage.setItem(storageKeyForUser(userKey), JSON.stringify(state));
  } catch {
    /* ignore storage quota failures */
  }
}

export function toggleDeskPin(list: string[], id: string): string[] {
  const clean = id.trim();
  if (!clean) return list;
  return list.includes(clean) ? list.filter((x) => x !== clean) : [clean, ...list];
}

export function layoutForPanelCount(count: number, current: DeskLayoutMode): DeskLayoutMode {
  if (count <= 0) return current;
  const curNum = Number(current);
  if (count <= curNum) return current;
  if (count === 2) return "2";
  if (count === 3) return "3";
  return "4";
}

function makePanelId(): string {
  return `p-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function makePresetId(): string {
  return `lp-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

export function saveLayoutPreset(
  state: DeskState,
  name: string,
  setAsDefault = true,
): { state: DeskState; preset: DeskLayoutPreset } {
  const cleanName = name.trim().slice(0, 60) || state.layoutMode;
  const currentPresets = state.layoutPresets ?? [];
  const existingIdx = currentPresets.findIndex(
    (p) => p.name.trim().toLowerCase() === cleanName.toLowerCase(),
  );
  const preset: DeskLayoutPreset = {
    id: existingIdx >= 0 ? currentPresets[existingIdx].id : makePresetId(),
    name: cleanName,
    layoutMode: state.layoutMode,
    sidebarCollapsed: state.sidebarCollapsed,
    splitRatio: typeof state.splitRatio === "number" ? clampSplitRatio(state.splitRatio) : defaultSplitRatioForMode(state.layoutMode),
    panels: state.panels.slice(0, MAX_DESK_PANELS).map((p) => ({
      botId: p.botId,
      sessionId: p.sessionId,
      focusTaskId: p.focusTaskId,
      ticketId: p.ticketId,
      pinned: p.pinned,
      paused: p.paused,
      scrollTop: typeof p.scrollTop === "number" ? p.scrollTop : 0,
    })),
    savedAt: Date.now(),
  };
  const nextPresets =
    existingIdx >= 0
      ? currentPresets.map((p, idx) => (idx === existingIdx ? preset : p))
      : [preset, ...currentPresets].slice(0, MAX_LAYOUT_PRESETS);

  return {
    state: {
      ...state,
      layoutPresets: nextPresets,
      defaultLayoutPresetId: setAsDefault ? preset.id : state.defaultLayoutPresetId ?? null,
    },
    preset,
  };
}

export function applyLayoutPreset(state: DeskState, preset: DeskLayoutPreset): DeskState {
  const panels: DeskPanelItem[] = preset.panels.slice(0, MAX_DESK_PANELS).map((p) => ({
    panelId: makePanelId(),
    botId: p.botId,
    sessionId: p.sessionId,
    focusTaskId: p.focusTaskId,
    ticketId: p.ticketId,
    pinned: p.pinned,
    paused: Boolean(p.paused),
    draftText: "",
    scrollTop: typeof p.scrollTop === "number" ? p.scrollTop : 0,
  }));
  return {
    ...state,
    layoutMode: preset.layoutMode,
    sidebarCollapsed: preset.sidebarCollapsed,
    splitRatio:
      typeof preset.splitRatio === "number"
        ? clampSplitRatio(preset.splitRatio)
        : defaultSplitRatioForMode(preset.layoutMode),
    panels,
    activePanelId: panels[0]?.panelId ?? null,
    maximizedPanelId: null,
  };
}

export function deleteLayoutPreset(state: DeskState, presetId: string): DeskState {
  const nextPresets = (state.layoutPresets ?? []).filter((p) => p.id !== presetId);
  return {
    ...state,
    layoutPresets: nextPresets,
    defaultLayoutPresetId:
      state.defaultLayoutPresetId === presetId ? null : state.defaultLayoutPresetId ?? null,
  };
}

export function toggleDefaultLayoutPreset(state: DeskState, presetId: string): DeskState {
  return {
    ...state,
    defaultLayoutPresetId: state.defaultLayoutPresetId === presetId ? null : presetId,
  };
}

export type JumpTarget = {
  botId: string;
  sessionId?: string | null;
  focusTaskId?: string | null;
  ticketId?: string | null;
};

export type JumpResult = {
  state: DeskState;
  panelId: string | null;
  full: boolean;
  reused: boolean;
};

/**
 * Resolves a Jump to Bot/Worker into the Multi-Panel stage:
 * 1. Dedupe: if the same bot (and session, if specified) is already open, focus it.
 * 2. If openInNew and below cap (4), open a new panel and expand layoutMode.
 * 3. Else replace the active unpinned panel (preserving pinned panels!).
 * 4. Else replace the first unpinned panel.
 * 5. Else if below cap (4), append a new panel.
 * 6. Else report full=true so UI warns without silently overwriting pinned work.
 */
export function jumpToDeskPanel(
  state: DeskState,
  target: JumpTarget,
  opts?: { openInNew?: boolean; prefillText?: string },
): JumpResult {
  const sessionId = target.sessionId ?? null;
  const existing = state.panels.find((p) => {
    if (p.botId !== target.botId) return false;
    if (!sessionId) return true;
    return !p.sessionId || p.sessionId === sessionId;
  });

  if (existing) {
    const nextPanels = state.panels.map((p) =>
      p.panelId === existing.panelId
        ? {
            ...p,
            sessionId: sessionId ?? p.sessionId,
            focusTaskId: target.focusTaskId !== undefined ? target.focusTaskId : p.focusTaskId,
            ticketId: target.ticketId !== undefined ? target.ticketId : p.ticketId,
            ...(opts?.prefillText
              ? { draftText: opts.prefillText, prefillVersion: (p.prefillVersion ?? 0) + 1 }
              : {}),
          }
        : p,
    );
    return {
      state: {
        ...state,
        panels: nextPanels,
        activePanelId: existing.panelId,
        maximizedPanelId:
          state.maximizedPanelId && state.maximizedPanelId !== existing.panelId
            ? existing.panelId
            : state.maximizedPanelId,
      },
      panelId: existing.panelId,
      full: false,
      reused: true,
    };
  }

  const createNew = (): JumpResult => {
    const panelId = makePanelId();
    const newPanel: DeskPanelItem = {
      panelId,
      botId: target.botId,
      sessionId,
      focusTaskId: target.focusTaskId ?? null,
      ticketId: target.ticketId ?? null,
      pinned: false,
      paused: false,
      draftText: opts?.prefillText ?? "",
      prefillVersion: opts?.prefillText ? 1 : 0,
    };
    const nextPanels = [...state.panels, newPanel];
    return {
      state: {
        ...state,
        panels: nextPanels,
        layoutMode: layoutForPanelCount(nextPanels.length, state.layoutMode),
        activePanelId: panelId,
        maximizedPanelId: state.maximizedPanelId ? panelId : null,
      },
      panelId,
      full: false,
      reused: false,
    };
  };

  if (opts?.openInNew) {
    if (state.panels.length < MAX_DESK_PANELS) {
      return createNew();
    }
    return { state, panelId: null, full: true, reused: false };
  }

  const active = state.panels.find((p) => p.panelId === state.activePanelId && !p.pinned);
  const replacementTarget = active ?? state.panels.find((p) => !p.pinned) ?? null;

  if (replacementTarget) {
    const nextPanels = state.panels.map((p) =>
      p.panelId === replacementTarget.panelId
        ? {
            ...p,
            botId: target.botId,
            sessionId,
            focusTaskId: target.focusTaskId ?? null,
            ticketId: target.ticketId ?? null,
            paused: false,
            draftText: opts?.prefillText ?? "",
            prefillVersion: opts?.prefillText ? (p.prefillVersion ?? 0) + 1 : p.prefillVersion,
          }
        : p,
    );
    return {
      state: {
        ...state,
        panels: nextPanels,
        activePanelId: replacementTarget.panelId,
      },
      panelId: replacementTarget.panelId,
      full: false,
      reused: false,
    };
  }

  if (state.panels.length < MAX_DESK_PANELS) {
    return createNew();
  }

  return { state, panelId: null, full: true, reused: false };
}

export function closeDeskPanel(state: DeskState, panelId: string): DeskState {
  const idx = state.panels.findIndex((p) => p.panelId === panelId);
  if (idx === -1) return state;
  const nextPanels = state.panels.filter((p) => p.panelId !== panelId);
  let nextActive = state.activePanelId;
  if (nextActive === panelId) {
    nextActive = nextPanels[idx]?.panelId ?? nextPanels[idx - 1]?.panelId ?? null;
  }
  const nextMaximized = state.maximizedPanelId === panelId ? null : state.maximizedPanelId;
  const nextLayout =
    nextPanels.length <= 1 ? "1" : layoutForPanelCount(nextPanels.length, state.layoutMode);
  return {
    ...state,
    panels: nextPanels,
    activePanelId: nextActive,
    maximizedPanelId: nextMaximized,
    layoutMode: nextLayout,
  };
}

export function swapDeskPanels(state: DeskState, fromId: string, toId: string): DeskState {
  if (fromId === toId) return state;
  const i = state.panels.findIndex((p) => p.panelId === fromId);
  const j = state.panels.findIndex((p) => p.panelId === toId);
  if (i === -1 || j === -1) return state;
  const nextPanels = [...state.panels];
  const tmp = nextPanels[i];
  nextPanels[i] = nextPanels[j];
  nextPanels[j] = tmp;
  return { ...state, panels: nextPanels };
}

export function pickBestSessionForTask(
  bot: BotBubble | undefined,
  taskId: string | null | undefined,
  tasks: BotTask[],
): string | null {
  if (!bot) return null;
  if (taskId) {
    const match = tasks.find((tk) => tk.taskId === taskId);
    if (match?.botId && bot.sessions?.some((s) => s.sessionId === match.botId)) {
      return match.botId;
    }
  }
  if (bot.sessions && bot.sessions.length > 0) {
    const active = bot.sessions.find((s) => s.status === "working" || s.status === "blocked");
    return (active ?? bot.sessions[0]).sessionId;
  }
  return bot.id;
}

export function matchesPersonalScope(
  opts: {
    createdBy?: string | null;
    botId?: string | null;
    repo?: string | null;
  },
  userEmail: string | null | undefined,
  pinnedBotIds: string[],
  pinnedRepos: string[],
): boolean {
  const email = (userEmail || "").trim().toLowerCase();
  if (email && opts.createdBy && opts.createdBy.trim().toLowerCase() === email) {
    return true;
  }
  if (opts.botId && pinnedBotIds.includes(opts.botId)) {
    return true;
  }
  if (opts.repo && pinnedRepos.includes(opts.repo)) {
    return true;
  }
  return false;
}

export function normalizeDeskTaskBucket(status: string): Exclude<DeskStatusFilter, "all" | "gate"> {
  const s = (status || "").trim().toLowerCase();
  if (s === "failed" || s === "error" || s === "escalated" || s === "blocked") return "failed";
  if (s === "running" || s === "active" || s === "in_progress" || s === "dispatched" || s === "working") return "active";
  if (s === "queued" || s === "pending" || s === "ready" || s === "waiting" || s === "todo") return "queued";
  return "done";
}

export type RiskyCommandCheck = {
  risky: boolean;
  code: "rm" | "git_force" | "db_destructive" | "process_kill" | "system_destructive" | null;
};

const RISKY_PATTERNS: Array<{ code: NonNullable<RiskyCommandCheck["code"]>; re: RegExp }> = [
  { code: "rm", re: /(^|[;&|\s])(sudo\s+)?rm\s+(-[a-z]*[rf][a-z]*\s+|--recursive\b|--force\b)/i },
  { code: "git_force", re: /\bgit\s+(push\s+.*(--force|-f\b|--force-with-lease)|reset\s+--hard|clean\s+-[a-z]*f)/i },
  { code: "db_destructive", re: /\b(drop\s+(table|database|schema)|truncate\s+table|delete\s+from\s+\S+\s*(;|$))/i },
  { code: "process_kill", re: /(^|[;&|\s])(kill\s+-9|killall\b|pkill\s+-9)/i },
  { code: "system_destructive", re: /(^|[;&|\s])(mkfs|dd\s+if=|shutdown\b|reboot\b|chmod\s+-R\s+777)/i },
];

export function isRiskyTerminalCommand(command: string): RiskyCommandCheck {
  const text = command.trim();
  if (!text) return { risky: false, code: null };
  for (const item of RISKY_PATTERNS) {
    if (item.re.test(text)) {
      return { risky: true, code: item.code };
    }
  }
  return { risky: false, code: null };
}
