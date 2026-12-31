import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GitCommitItem, TicketBoardRow, WatchFinding } from "@/lib/session";
import { t } from "@/lib/i18n";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import { deskToolMsgs } from "./deskLogicMessages";
import type { FocusSoundId } from "./vrFocusAudio";
import {
  loadHomeDesktopConfig,
  loadTaskChatPanels,
  loadTaskChatPresets,
  sanitizeHomeDesktopConfig,
  sanitizeTaskChatPanels,
  sanitizeTaskChatPresets,
  saveHomeDesktopConfig,
  saveTaskChatPanels,
  saveTaskChatPresets,
  type HomeDesktopConfig,
  type TaskChatPanelItem,
  type TaskChatPreset,
} from "./vrTaskChatGrid";
import {
  loadCustomWidgetDefs,
  sanitizeCustomWidgetDefs,
  saveCustomWidgetDefs,
  type CustomWidgetDefinition,
} from "./vrWidgets";

export interface DeskTodoItem {
  id: string;
  text: string;
  done: boolean;
}

export interface DeskQuickPrompt {
  id: string;
  label: string;
  category?: string;
  prompt: string;
}

export interface DeskUserPreferences {
  displayName: string;
  gateWarnMin: number;
  gateSlaMin: number;
  breakIntervalMin: number;
  focusSound: FocusSoundId;
  focusVolume: number;
  chimeEnabled: boolean;
}

export type CommandSnippetGroup = "git" | "docker" | "test" | "api" | "other";

export const COMMAND_SNIPPET_GROUPS: CommandSnippetGroup[] = [
  "git",
  "docker",
  "test",
  "api",
  "other",
];

export const MAX_COMMAND_SNIPPETS = 40;
export const MAX_STANDUP_NOTE_LEN = 2000;

export interface CommandSnippet {
  id: string;
  label: string;
  group: CommandSnippetGroup;
  command: string;
}

export interface StandupNotes {
  dateKey: string;
  text: string;
}

export const DEFAULT_USER_PREFS: DeskUserPreferences = {
  displayName: "",
  gateWarnMin: 15,
  gateSlaMin: 30,
  breakIntervalMin: 50,
  focusSound: "off",
  focusVolume: 0.3,
  chimeEnabled: true,
};

export const DEFAULT_QUICK_PROMPTS: DeskQuickPrompt[] = [
  {
    id: "summary",
    label: t(deskToolMsgs.qpSummaryLabel),
    category: t(deskToolMsgs.qpSummaryCat),
    prompt: t(deskToolMsgs.qpSummaryBody, { bot: "{bot}", task: "{task}", date: "{date}" }),
  },
  {
    id: "debug",
    label: t(deskToolMsgs.qpDebugLabel),
    category: t(deskToolMsgs.qpDebugCat),
    prompt: t(deskToolMsgs.qpDebugBody),
  },
  {
    id: "test",
    label: t(deskToolMsgs.qpTestLabel),
    category: t(deskToolMsgs.qpDebugCat),
    prompt: t(deskToolMsgs.qpTestBody),
  },
  {
    id: "review",
    label: t(deskToolMsgs.qpReviewLabel),
    category: t(deskToolMsgs.qpReviewCat),
    prompt: t(deskToolMsgs.qpReviewBody),
  },
  {
    id: "report",
    label: t(deskToolMsgs.qpReportLabel),
    category: t(deskToolMsgs.qpSummaryCat),
    prompt: t(deskToolMsgs.qpReportBody, { date: "{date}" }),
  },
];

export const DEFAULT_PROMPT_CATEGORIES = [
  t(deskToolMsgs.catGeneral),
  t(deskToolMsgs.qpSummaryCat),
  t(deskToolMsgs.qpDebugCat),
  t(deskToolMsgs.qpReviewCat),
  t(deskToolMsgs.catSupport),
];

export const GRID_SNAP_PX = 16;

export function snapToGrid(value: number, enabled = true, grid: number = GRID_SNAP_PX): number {
  if (!enabled || grid <= 1) return Math.round(value);
  return Math.round(value / grid) * grid;
}

function storageKey(prefix: string, userKey?: string | null): string {
  return `agentos.vr_desk.${prefix}.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

export function loadDeskNotes(userKey?: string | null): string {
  try {
    return window.localStorage.getItem(storageKey("notes", userKey)) ?? "";
  } catch {
    return "";
  }
}

export function saveDeskNotes(userKey: string | null | undefined, notes: string) {
  try {
    window.localStorage.setItem(storageKey("notes", userKey), notes);
  } catch {
    /* ignore storage quota */
  }
}

export function loadDeskTodos(userKey?: string | null): DeskTodoItem[] {
  try {
    const raw = window.localStorage.getItem(storageKey("todos", userKey));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((x): x is DeskTodoItem => Boolean(x && typeof x.id === "string" && typeof x.text === "string"))
      .map((x) => ({ id: x.id, text: x.text, done: Boolean(x.done) }));
  } catch {
    return [];
  }
}

export function saveDeskTodos(userKey: string | null | undefined, todos: DeskTodoItem[]) {
  try {
    window.localStorage.setItem(storageKey("todos", userKey), JSON.stringify(todos));
  } catch {
    /* ignore storage quota */
  }
}

export function loadQuickPrompts(userKey?: string | null): DeskQuickPrompt[] {
  try {
    const raw = window.localStorage.getItem(storageKey("prompts", userKey));
    if (!raw) return [...DEFAULT_QUICK_PROMPTS];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed) || parsed.length === 0) return [...DEFAULT_QUICK_PROMPTS];
    return parsed
      .filter(
        (x): x is DeskQuickPrompt =>
          Boolean(x && typeof x.id === "string" && typeof x.label === "string" && typeof x.prompt === "string"),
      )
      .map((x) => ({
        id: x.id,
        label: x.label,
        category: typeof x.category === "string" ? x.category : t(deskToolMsgs.catGeneral),
        prompt: x.prompt,
      }));
  } catch {
    return [...DEFAULT_QUICK_PROMPTS];
  }
}

export function saveQuickPrompts(userKey: string | null | undefined, prompts: DeskQuickPrompt[]) {
  try {
    window.localStorage.setItem(storageKey("prompts", userKey), JSON.stringify(prompts));
  } catch {
    /* ignore storage quota */
  }
}

export function expandQuickPrompt(
  template: string,
  ctx: { botName?: string; taskTitle?: string; userName?: string },
): string {
  const now = new Date();
  const dateStr = `${String(now.getDate()).padStart(2, "0")}/${String(now.getMonth() + 1).padStart(2, "0")}/${now.getFullYear()}`;
  const timeStr = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  return template
    .replaceAll("{bot}", ctx.botName || "agent")
    .replaceAll("{task}", ctx.taskTitle || t(deskToolMsgs.varTaskFallback))
    .replaceAll("{user}", ctx.userName || t(deskToolMsgs.varUserFallback))
    .replaceAll("{date}", dateStr)
    .replaceAll("{time}", timeStr);
}


export function loadUserPreferences(userKey?: string | null): DeskUserPreferences {
  try {
    const raw = window.localStorage.getItem(storageKey("user_prefs", userKey));
    if (!raw) return { ...DEFAULT_USER_PREFS };
    const p = JSON.parse(raw) as Partial<DeskUserPreferences>;
    const sound: FocusSoundId =
      p.focusSound === "rain" || p.focusSound === "brown" || p.focusSound === "breeze" ? p.focusSound : "off";
    return {
      displayName: typeof p.displayName === "string" ? p.displayName.slice(0, 60) : "",
      gateWarnMin:
        typeof p.gateWarnMin === "number" && Number.isFinite(p.gateWarnMin)
          ? Math.max(1, Math.min(240, Math.round(p.gateWarnMin)))
          : DEFAULT_USER_PREFS.gateWarnMin,
      gateSlaMin:
        typeof p.gateSlaMin === "number" && Number.isFinite(p.gateSlaMin)
          ? Math.max(5, Math.min(480, Math.round(p.gateSlaMin)))
          : DEFAULT_USER_PREFS.gateSlaMin,
      breakIntervalMin:
        typeof p.breakIntervalMin === "number" && Number.isFinite(p.breakIntervalMin)
          ? Math.max(15, Math.min(180, Math.round(p.breakIntervalMin)))
          : DEFAULT_USER_PREFS.breakIntervalMin,
      focusSound: sound,
      focusVolume:
        typeof p.focusVolume === "number" && Number.isFinite(p.focusVolume)
          ? Math.max(0, Math.min(1, p.focusVolume))
          : DEFAULT_USER_PREFS.focusVolume,
      chimeEnabled: p.chimeEnabled !== false,
    };
  } catch {
    return { ...DEFAULT_USER_PREFS };
  }
}

export function saveUserPreferences(userKey: string | null | undefined, prefs: DeskUserPreferences) {
  try {
    window.localStorage.setItem(storageKey("user_prefs", userKey), JSON.stringify(prefs));
  } catch {
    /* ignore storage quota */
  }
}

export interface DeskUserProfileBundle {
  version: 1;
  exportedAt: string;
  updatedAt?: string;
  userKey: string;
  /** Optional legacy fields preserved for backward compatibility with older server payloads. */
  vrConfig?: unknown;
  userPrefs: DeskUserPreferences;
  quickPrompts: DeskQuickPrompt[];
  presets?: unknown;
  windowLayout?: unknown;
  multiScreen?: unknown;
  widgets?: unknown;
  customWidgets?: CustomWidgetDefinition[];
  homeConfig?: HomeDesktopConfig;
  taskChatPanels?: TaskChatPanelItem[];
  taskChatPresets?: TaskChatPreset[];
  todos: DeskTodoItem[];
  notes: string;
  commandSnippets?: CommandSnippet[];
  standupNotes?: StandupNotes;
}

export function getTodayDateKey(now = new Date()): string {
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function sanitizeCommandSnippets(raw: unknown): CommandSnippet[] {
  if (!Array.isArray(raw)) return [];
  const validGroups = new Set<CommandSnippetGroup>(COMMAND_SNIPPET_GROUPS);
  const seen = new Set<string>();
  const out: CommandSnippet[] = [];
  for (const item of raw) {
    if (out.length >= MAX_COMMAND_SNIPPETS) break;
    if (!item || typeof item !== "object") continue;
    const rec = item as Partial<CommandSnippet>;
    const id = typeof rec.id === "string" ? rec.id.trim().slice(0, 64) : "";
    const label = typeof rec.label === "string" ? rec.label.trim().slice(0, 60) : "";
    const command = typeof rec.command === "string" ? rec.command.trim().slice(0, 1000) : "";
    if (!id || !label || !command || seen.has(id)) continue;
    const group: CommandSnippetGroup =
      rec.group && validGroups.has(rec.group) ? rec.group : "other";
    seen.add(id);
    out.push({ id, label, group, command });
  }
  return out;
}

export function loadCommandSnippets(userKey?: string | null): CommandSnippet[] {
  try {
    const raw = window.localStorage.getItem(storageKey("snippets", userKey));
    if (!raw) return [];
    return sanitizeCommandSnippets(JSON.parse(raw));
  } catch {
    return [];
  }
}

export function saveCommandSnippets(
  userKey: string | null | undefined,
  snippets: CommandSnippet[],
): void {
  try {
    window.localStorage.setItem(
      storageKey("snippets", userKey),
      JSON.stringify(sanitizeCommandSnippets(snippets)),
    );
  } catch {
    /* ignore storage quota */
  }
}

export function sanitizeStandupNotes(raw: unknown): StandupNotes {
  const today = getTodayDateKey();
  if (!raw || typeof raw !== "object") return { dateKey: today, text: "" };
  const rec = raw as Partial<StandupNotes>;
  const dateKey =
    typeof rec.dateKey === "string" && rec.dateKey.trim()
      ? rec.dateKey.trim().slice(0, 16)
      : today;
  const text =
    typeof rec.text === "string" ? rec.text.slice(0, MAX_STANDUP_NOTE_LEN) : "";
  return { dateKey, text };
}

export function loadStandupNotes(userKey?: string | null): StandupNotes {
  try {
    const raw = window.localStorage.getItem(storageKey("standup", userKey));
    if (!raw) return { dateKey: getTodayDateKey(), text: "" };
    return sanitizeStandupNotes(JSON.parse(raw));
  } catch {
    return { dateKey: getTodayDateKey(), text: "" };
  }
}

export function saveStandupNotes(
  userKey: string | null | undefined,
  notes: StandupNotes,
): void {
  try {
    window.localStorage.setItem(
      storageKey("standup", userKey),
      JSON.stringify(sanitizeStandupNotes(notes)),
    );
  } catch {
    /* ignore storage quota */
  }
}

export function sanitizeUserPreferences(raw: unknown): DeskUserPreferences {
  if (!raw || typeof raw !== "object") return { ...DEFAULT_USER_PREFS };
  const p = raw as Partial<DeskUserPreferences>;
  const sound: FocusSoundId =
    p.focusSound === "rain" || p.focusSound === "brown" || p.focusSound === "breeze" ? p.focusSound : "off";
  return {
    displayName: typeof p.displayName === "string" ? p.displayName.slice(0, 60) : "",
    gateWarnMin:
      typeof p.gateWarnMin === "number" && Number.isFinite(p.gateWarnMin)
        ? Math.max(1, Math.min(240, Math.round(p.gateWarnMin)))
        : DEFAULT_USER_PREFS.gateWarnMin,
    gateSlaMin:
      typeof p.gateSlaMin === "number" && Number.isFinite(p.gateSlaMin)
        ? Math.max(5, Math.min(480, Math.round(p.gateSlaMin)))
        : DEFAULT_USER_PREFS.gateSlaMin,
    breakIntervalMin:
      typeof p.breakIntervalMin === "number" && Number.isFinite(p.breakIntervalMin)
        ? Math.max(15, Math.min(180, Math.round(p.breakIntervalMin)))
        : DEFAULT_USER_PREFS.breakIntervalMin,
    focusSound: sound,
    focusVolume:
      typeof p.focusVolume === "number" && Number.isFinite(p.focusVolume)
        ? Math.max(0, Math.min(1, p.focusVolume))
        : DEFAULT_USER_PREFS.focusVolume,
    chimeEnabled: p.chimeEnabled !== false,
  };
}

export function exportDeskProfileBackup(userKey?: string | null): DeskUserProfileBundle {
  const nowIso = new Date().toISOString();
  return {
    version: 1,
    exportedAt: nowIso,
    updatedAt: loadLocalProfileUpdatedAt(userKey) ?? nowIso,
    userKey: (userKey || "anon").trim().toLowerCase(),
    userPrefs: loadUserPreferences(userKey),
    quickPrompts: loadQuickPrompts(userKey),
    customWidgets: loadCustomWidgetDefs(userKey),
    homeConfig: loadHomeDesktopConfig(userKey),
    taskChatPanels: loadTaskChatPanels(userKey),
    taskChatPresets: loadTaskChatPresets(userKey),
    todos: loadDeskTodos(userKey),
    notes: loadDeskNotes(userKey),
    commandSnippets: loadCommandSnippets(userKey),
    standupNotes: loadStandupNotes(userKey),
  };
}

export function importDeskProfileBackup(
  userKey: string | null | undefined,
  rawJson: string,
): { ok: true; bundle: DeskUserProfileBundle } | { ok: false; error: "invalid_json" | "invalid_version" | "invalid_payload" } {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch {
    return { ok: false, error: "invalid_json" };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return { ok: false, error: "invalid_payload" };
  }
  const src = parsed as Partial<DeskUserProfileBundle>;
  if (src.version !== 1) {
    return { ok: false, error: "invalid_version" };
  }

  const nowIso = new Date().toISOString();
  const userPrefs = sanitizeUserPreferences(src.userPrefs);
  const quickPrompts = Array.isArray(src.quickPrompts)
    ? src.quickPrompts
        .filter(
          (x): x is DeskQuickPrompt =>
            Boolean(x && typeof x.id === "string" && typeof x.label === "string" && typeof x.prompt === "string"),
        )
        .slice(0, 60)
        .map((x) => ({
          id: x.id.slice(0, 64),
          label: x.label.slice(0, 80),
          category: typeof x.category === "string" ? x.category.slice(0, 40) : t(deskToolMsgs.catGeneral),
          prompt: x.prompt.slice(0, 4000),
        }))
    : loadQuickPrompts(userKey);
  const customWidgets = Array.isArray(src.customWidgets)
    ? sanitizeCustomWidgetDefs(src.customWidgets)
    : loadCustomWidgetDefs(userKey);
  const homeConfig = src.homeConfig && typeof src.homeConfig === "object"
    ? sanitizeHomeDesktopConfig(src.homeConfig)
    : loadHomeDesktopConfig(userKey);
  const taskChatPanels = Array.isArray(src.taskChatPanels)
    ? sanitizeTaskChatPanels(src.taskChatPanels)
    : loadTaskChatPanels(userKey);
  const taskChatPresets = Array.isArray(src.taskChatPresets)
    ? sanitizeTaskChatPresets(src.taskChatPresets)
    : loadTaskChatPresets(userKey);
  const todos = Array.isArray(src.todos)
    ? src.todos
        .filter((x): x is DeskTodoItem => Boolean(x && typeof x.id === "string" && typeof x.text === "string"))
        .slice(0, 200)
        .map((x) => ({ id: x.id.slice(0, 64), text: x.text.slice(0, 500), done: Boolean(x.done) }))
    : loadDeskTodos(userKey);
  const notes = typeof src.notes === "string" ? src.notes.slice(0, 50000) : loadDeskNotes(userKey);
  const commandSnippets = Array.isArray(src.commandSnippets)
    ? sanitizeCommandSnippets(src.commandSnippets)
    : loadCommandSnippets(userKey);
  const standupNotes = src.standupNotes && typeof src.standupNotes === "object"
    ? sanitizeStandupNotes(src.standupNotes)
    : loadStandupNotes(userKey);

  saveUserPreferences(userKey, userPrefs);
  saveQuickPrompts(userKey, quickPrompts.length > 0 ? quickPrompts : [...DEFAULT_QUICK_PROMPTS]);
  saveCustomWidgetDefs(userKey, customWidgets);
  saveHomeDesktopConfig(userKey, homeConfig);
  saveTaskChatPanels(userKey, taskChatPanels);
  saveTaskChatPresets(userKey, taskChatPresets);
  saveDeskTodos(userKey, todos);
  saveDeskNotes(userKey, notes);
  saveCommandSnippets(userKey, commandSnippets);
  saveStandupNotes(userKey, standupNotes);
  saveLocalProfileUpdatedAt(userKey, nowIso);

  const bundle: DeskUserProfileBundle = {
    version: 1,
    exportedAt: typeof src.exportedAt === "string" ? src.exportedAt : nowIso,
    updatedAt: nowIso,
    userKey: (userKey || "anon").trim().toLowerCase(),
    userPrefs,
    quickPrompts: quickPrompts.length > 0 ? quickPrompts : [...DEFAULT_QUICK_PROMPTS],
    customWidgets,
    homeConfig,
    taskChatPanels,
    taskChatPresets,
    todos,
    notes,
    commandSnippets,
    standupNotes,
  };
  return { ok: true, bundle };
}

export function loadLocalProfileUpdatedAt(userKey?: string | null): string | null {
  try {
    return window.localStorage.getItem(storageKey("updated_at", userKey));
  } catch {
    return null;
  }
}

export function saveLocalProfileUpdatedAt(userKey: string | null | undefined, iso: string) {
  try {
    window.localStorage.setItem(storageKey("updated_at", userKey), iso);
  } catch {
    /* ignore storage quota */
  }
}

export async function fetchRemoteDeskProfile(): Promise<{
  ok: boolean;
  profile: Partial<DeskUserProfileBundle> | null;
  status: number;
}> {
  try {
    const res = await fetch("/api/vr-desk/profile", {
      method: "GET",
      credentials: "include",
      headers: { accept: "application/json" },
    });
    if (!res.ok) return { ok: false, profile: null, status: res.status };
    const data = (await res.json()) as { profile?: Partial<DeskUserProfileBundle> | null };
    return { ok: true, profile: data?.profile ?? null, status: res.status };
  } catch {
    return { ok: false, profile: null, status: 0 };
  }
}

export async function pushRemoteDeskProfile(bundle: DeskUserProfileBundle): Promise<{
  ok: boolean;
  updatedAt: string | null;
  status: number;
}> {
  try {
    const res = await fetch("/api/vr-desk/profile", {
      method: "PUT",
      credentials: "include",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(bundle),
    });
    if (!res.ok) return { ok: false, updatedAt: null, status: res.status };
    const data = (await res.json()) as { updatedAt?: string };
    return { ok: true, updatedAt: data?.updatedAt ?? bundle.updatedAt ?? bundle.exportedAt, status: res.status };
  } catch {
    return { ok: false, updatedAt: null, status: 0 };
  }
}

export async function deleteRemoteDeskProfile(): Promise<boolean> {
  try {
    const res = await fetch("/api/vr-desk/profile", {
      method: "DELETE",
      credentials: "include",
    });
    return res.ok;
  } catch {
    return false;
  }
}


export function formatCountdown(totalSec: number): string {
  const safe = Math.max(0, Math.floor(totalSec));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function getAgeMinutes(iso: string | null | undefined, nowMs: number): number | null {
  if (!iso) return null;
  const parsed = Date.parse(iso);
  if (!Number.isFinite(parsed)) return null;
  return Math.max(0, Math.floor((nowMs - parsed) / 60000));
}

export function formatElapsedCompact(minutes: number): string {
  if (minutes < 1) return "<1p";
  if (minutes < 60) return `${minutes}p`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m > 0 ? `${h}g${m}p` : `${h}g`;
}

export type AlertSeverity = "urgent" | "high" | "normal";

export interface PriorityAlertItem {
  id: string;
  kind: "gate" | "failed_task" | "blocked_bot" | "finding" | "urgent_ticket";
  severity: AlertSeverity;
  score: number;
  title: string;
  subtitle?: string;
  ageMin: number | null;
  slaRemainingMin: number | null;
  gate?: PendingGate;
  task?: BotTask;
  bot?: BotBubble;
  finding?: WatchFinding;
  ticket?: TicketBoardRow;
}

function gateSeverityScore(priority: PendingGate["priority"], ageMin: number | null, warnMin: number, limitMin: number): {
  severity: AlertSeverity;
  score: number;
} {
  const raw = typeof priority === "string" ? priority.toLowerCase() : String(priority ?? "");
  const isOverSla = ageMin !== null && ageMin >= limitMin;
  const isWarnSla = ageMin !== null && ageMin >= warnMin;
  if (raw === "urgent" || raw === "1" || isOverSla) return { severity: "urgent", score: 100 + (ageMin ?? 0) };
  if (raw === "high" || raw === "2" || isWarnSla) return { severity: "high", score: 70 + (ageMin ?? 0) };
  return { severity: "normal", score: 45 + (ageMin ?? 0) * 0.5 };
}

export function buildPriorityQueue(args: {
  gates: PendingGate[];
  failedTasks: BotTask[];
  blockedBots: BotBubble[];
  findings: WatchFinding[];
  tickets: TicketBoardRow[];
  nowMs: number;
  warnMin: number;
  slaMin: number;
}): PriorityAlertItem[] {
  const items: PriorityAlertItem[] = [];

  for (const g of args.gates) {
    const ageMin = getAgeMinutes(g.createdAt, args.nowMs);
    const slaRemainingMin = ageMin !== null ? args.slaMin - ageMin : null;
    const { severity, score } = gateSeverityScore(g.priority, ageMin, args.warnMin, args.slaMin);
    items.push({
      id: `gate-${g.gateId}`,
      kind: "gate",
      severity,
      score,
      title: g.question,
      subtitle: g.botName ?? undefined,
      ageMin,
      slaRemainingMin,
      gate: g,
    });
  }

  for (const tk of args.failedTasks) {
    const ageMin = getAgeMinutes(tk.completedAt ?? tk.dispatchedAt ?? tk.createdAt, args.nowMs);
    items.push({
      id: `task-${tk.taskId}`,
      kind: "failed_task",
      severity: "high",
      score: 82 + (ageMin ?? 0) * 0.2,
      title: tk.title || tk.taskId,
      subtitle: tk.lastFailure || tk.botName || undefined,
      ageMin,
      slaRemainingMin: null,
      task: tk,
    });
  }

  for (const b of args.blockedBots) {
    items.push({
      id: `bot-${b.id}`,
      kind: "blocked_bot",
      severity: "urgent",
      score: 94,
      title: t(deskToolMsgs.blockedBotTitle, { name: b.name }),
      subtitle: b.activeTask?.title || b.repo || undefined,
      ageMin: null,
      slaRemainingMin: null,
      bot: b,
    });
  }

  for (const tkt of args.tickets) {
    if (!tkt.escalated && tkt.boardStatus !== "escalated") continue;
    const ageMin = Math.max(0, Math.floor((args.nowMs - tkt.updatedAtMs) / 60000));
    items.push({
      id: `ticket-${tkt.id}`,
      kind: "urgent_ticket",
      severity: "urgent",
      score: 96 + Math.min(20, ageMin * 0.1),
      title: tkt.title || tkt.id,
      subtitle: tkt.botName ? `Escalated · ${tkt.botName}` : t(deskToolMsgs.escalatedTicketSub),
      ageMin,
      slaRemainingMin: null,
      ticket: tkt,
    });
  }

  args.findings.forEach((f, idx) => {
    const sev: AlertSeverity =
      f.severity === "error" || f.severity === "critical" ? "urgent" : f.severity === "warn" ? "high" : "normal";
    items.push({
      id: `finding-${f.kind}-${f.taskId ?? f.ticketId ?? idx}`,
      kind: "finding",
      severity: sev,
      score: sev === "urgent" ? 88 : sev === "high" ? 65 : 35,
      title: f.message,
      subtitle: f.kind,
      ageMin: null,
      slaRemainingMin: null,
      finding: f,
    });
  });

  return items.sort((a, b) => b.score - a.score);
}

export function buildShiftBriefingText(args: {
  mode: "start" | "end";
  userName: string;
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  tickets: TicketBoardRow[];
  todos: DeskTodoItem[];
  notes: string;
}): string {
  const now = new Date();
  const dateStr = `${String(now.getDate()).padStart(2, "0")}/${String(now.getMonth() + 1).padStart(2, "0")}/${now.getFullYear()}`;
  const timeStr = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  const who = args.userName.trim() || t(deskToolMsgs.staffFallback);

  const workingBots = args.bots.filter((b) => b.status === "working");
  const blockedBots = args.bots.filter((b) => b.status === "blocked");
  const failedTasks = args.companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed");
  const doneTasks = args.companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "done");
  const activeTasks = args.companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "active");
  const escalatedTickets = args.tickets.filter((tk) => tk.escalated || tk.boardStatus === "escalated");
  const pendingTodos = args.todos.filter((td) => !td.done);
  const doneTodos = args.todos.filter((td) => td.done);

  if (args.mode === "start") {
    const lines = [
      t(deskToolMsgs.briefStartHead, { date: dateStr, time: timeStr }),
      t(deskToolMsgs.briefStartWho, { who }),
      "",
      t(deskToolMsgs.briefStartStatus),
      t(deskToolMsgs.briefStartAgents, { active: workingBots.length, total: args.bots.length, blocked: blockedBots.length }),
      t(deskToolMsgs.briefStartGates, { n: args.gates.length }),
      t(deskToolMsgs.briefStartTasks, { active: activeTasks.length, failed: failedTasks.length }),
      t(deskToolMsgs.briefStartTickets, { esc: escalatedTickets.length, total: args.tickets.length }),
    ];
    if (args.gates.length > 0) {
      lines.push("", t(deskToolMsgs.briefStartPrioGates));
      args.gates.slice(0, 6).forEach((g, i) => lines.push(`${i + 1}. ${g.question}${g.botName ? ` (${g.botName})` : ""}`));
    }
    if (failedTasks.length > 0 || blockedBots.length > 0) {
      lines.push("", t(deskToolMsgs.briefStartIssues));
      blockedBots.forEach((b) => lines.push(t(deskToolMsgs.briefTagBlocked, { name: b.name })));
      failedTasks.slice(0, 5).forEach((tk) => lines.push(t(deskToolMsgs.briefTagFailed, { title: tk.title || tk.taskId })));
    }
    if (pendingTodos.length > 0) {
      lines.push("", t(deskToolMsgs.briefStartTodos));
      pendingTodos.slice(0, 8).forEach((td) => lines.push(`- [ ] ${td.text}`));
    }
    return lines.join("\n");
  }

  const lines = [
    t(deskToolMsgs.briefEndHead, { date: dateStr, time: timeStr }),
    t(deskToolMsgs.briefEndWho, { who }),
    "",
    t(deskToolMsgs.briefEndResults),
    t(deskToolMsgs.briefEndTasks, { done: doneTasks.length, total: args.companyTasks.length }),
    t(deskToolMsgs.briefEndTodos, { done: doneTodos.length, total: args.todos.length }),
    t(deskToolMsgs.briefEndFailed, { n: failedTasks.length }),
    t(deskToolMsgs.briefEndGates, { n: args.gates.length }),
    t(deskToolMsgs.briefEndTickets, { n: escalatedTickets.length }),
  ];
  if (doneTodos.length > 0) {
    lines.push("", t(deskToolMsgs.briefEndDoneTodos));
    doneTodos.slice(0, 10).forEach((td) => lines.push(`- [x] ${td.text}`));
  }
  if (pendingTodos.length > 0 || args.gates.length > 0) {
    lines.push("", t(deskToolMsgs.briefEndHandover));
    args.gates.slice(0, 5).forEach((g) => lines.push(t(deskToolMsgs.briefTagGate, { question: g.question })));
    pendingTodos.slice(0, 5).forEach((td) => lines.push(`- [ ] ${td.text}`));
  }
  if (args.notes.trim()) {
    lines.push("", t(deskToolMsgs.briefEndNotes), args.notes.trim().slice(0, 800));
  }
  return lines.join("\n");
}

export function buildDailyStandupMarkdown(args: {
  dateKey: string;
  userName: string;
  companyTasks: BotTask[];
  gates: PendingGate[];
  commits: GitCommitItem[];
  standupNote: string;
}): string {
  const doneTasks = args.companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "done");
  const activeTasks = args.companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "active");
  const failedTasks = args.companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed");

  const lines: string[] = [
    `## Standup ${args.dateKey}${args.userName.trim() ? ` · ${args.userName.trim()}` : ""}`,
    "",
    "### Done",
  ];
  if (doneTasks.length === 0 && args.commits.length === 0) {
    lines.push("- (none yet)");
  } else {
    doneTasks.slice(0, 8).forEach((tk) => {
      lines.push(`- ${tk.title || tk.taskId}`);
    });
    args.commits.slice(0, 8).forEach((c) => {
      lines.push(`- \`${c.shortHash}\` ${c.subject}`);
    });
  }

  lines.push("", "### In Progress");
  if (activeTasks.length === 0) {
    lines.push("- (none)");
  } else {
    activeTasks.slice(0, 8).forEach((tk) => {
      lines.push(`- ${tk.title || tk.taskId}`);
    });
  }

  lines.push("", "### Blockers / Pending");
  if (args.gates.length === 0 && failedTasks.length === 0) {
    lines.push("- None");
  } else {
    args.gates.slice(0, 6).forEach((g) => {
      lines.push(`- [Gate] ${g.question}${g.botName ? ` (${g.botName})` : ""}`);
    });
    failedTasks.slice(0, 6).forEach((tk) => {
      lines.push(`- [Failed] ${tk.title || tk.taskId}`);
    });
  }

  if (args.standupNote.trim()) {
    lines.push("", "### Notes", args.standupNote.trim());
  }

  return lines.join("\n");
}
