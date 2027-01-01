import type { User } from "firebase/auth";
import {
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  limit,
  onSnapshot,
  orderBy,
  query,
  serverTimestamp,
  setDoc,
  Timestamp,
  updateDoc,
  type Unsubscribe,
} from "firebase/firestore";
import { db, handleFirestoreError, OperationType } from "@/lib/firebase";
import {
  DEFAULT_USER_PREFS,
  getTodayDateKey,
  sanitizeCommandSnippets,
  sanitizeStandupNotes,
  saveCommandSnippets,
  saveDeskNotes,
  saveDeskTodos,
  saveQuickPrompts,
  saveStandupNotes,
  saveUserPreferences,
  type CommandSnippet,
  type DeskQuickPrompt,
  type DeskTodoItem,
  type DeskUserPreferences,
  type StandupNotes,
} from "./vrDeskTools";
import type { FocusSoundId } from "./vrFocusAudio";
import {
  DEFAULT_HOME_DESKTOP_CONFIG,
  HOME_WALLPAPERS,
  HOME_WIDGET_CATALOG,
  saveHomeDesktopConfig,
  saveTaskChatPanels,
  saveTaskChatPresets,
  sanitizePanelSubtasks,
  sanitizeTaskChatPresets,
  VALID_TASK_WORK_TYPES,
  type HomeBuiltInWidgetId,
  type HomeDesktopConfig,
  type HomePinnedWidget,
  type HomeWallpaperId,
  type HomeWidgetSize,
  type TaskChatPanelItem,
  type TaskChatPreset,
  type TaskChatSource,
  type TaskChatTabId,
  type TaskPanelMainTab,
  type TaskWorkType,
} from "./vrTaskChatGrid";
import { saveCustomWidgetDefs, type CustomAddonKind, type CustomWidgetDefinition } from "./vrWidgets";
import {
  sanitizeBotDomainOverrides,
  saveBotDomainOverrides,
  type TechDomain,
} from "@/lib/taskAutoAssign";

const VALID_WALLPAPERS = new Set<HomeWallpaperId>(HOME_WALLPAPERS.map((w) => w.id));
const VALID_BUILTINS = new Set<HomeBuiltInWidgetId>(HOME_WIDGET_CATALOG.map((w) => w.builtInId));
const VALID_SIZES = new Set<HomeWidgetSize>(["S", "M", "L"]);
const VALID_CUSTOM_KINDS = new Set<CustomAddonKind>([
  "metric_card",
  "link_board",
  "embed_frame",
  "checklist_custom",
]);
const VALID_PANEL_SOURCES = new Set<TaskChatSource>(["firebase", "jira", "ai"]);
const VALID_FOCUS_SOUNDS = new Set<FocusSoundId>(["off", "rain", "brown", "breeze"]);

export const MAX_CLOUD_BACKUPS = 10;
export const PRESET_BACKUP_THROTTLE_MS = 30_000;
export const AUTO_BACKUP_THROTTLE_MS = 5 * 60_000;

export type DeskBackupReason = "auto" | "preset" | "manual";
export type DeskScope = "personal" | "all";

export interface SyncedDeskWorkspacePayload {
  homeConfig: HomeDesktopConfig;
  customWidgets: CustomWidgetDefinition[];
  panels: TaskChatPanelItem[];
  taskChatPresets: TaskChatPreset[];
  userPrefs: DeskUserPreferences;
  todos: DeskTodoItem[];
  notes: string;
  quickPrompts: DeskQuickPrompt[];
  pinnedBotIds?: string[];
  pinnedRepos?: string[];
  deskScope?: DeskScope;
  commandSnippets?: CommandSnippet[];
  standupNotes?: StandupNotes;
  botDomainOverrides?: Record<string, TechDomain[]>;
}

export interface RemoteDeskWorkspaceMeta {
  hasTaskChatPresets: boolean;
  hasUserPrefs: boolean;
  hasTodos: boolean;
  hasNotes: boolean;
  hasQuickPrompts: boolean;
  hasPinnedBotIds: boolean;
  hasPinnedRepos: boolean;
  hasDeskScope: boolean;
  hasCommandSnippets: boolean;
  hasStandupNotes: boolean;
  hasBotDomainOverrides: boolean;
}

export interface DeskWorkspaceBackupRecord {
  id: string;
  reason: DeskBackupReason;
  createdAtMs: number;
  presetCount: number;
  widgetCount: number;
  panelCount: number;
  todoCount: number;
  payload: SyncedDeskWorkspacePayload;
}

export interface CloudBackupMeta {
  lastHash: string;
  lastBackupAtMs: number;
}

function cleanStr(val: unknown, maxLen: number): string {
  return typeof val === "string" ? val.trim().slice(0, maxLen) : "";
}

function cleanHttpsOrEmpty(val: unknown): string {
  const s = cleanStr(val, 500);
  return s.startsWith("https://") ? s : "";
}

function storageUserKey(userKey?: string | null): string {
  return (userKey || "anon").trim().toLowerCase();
}

export function sanitizeHomeConfigForSync(raw: unknown): HomeDesktopConfig {
  if (!raw || typeof raw !== "object") return DEFAULT_HOME_DESKTOP_CONFIG;
  const parsed = raw as Partial<HomeDesktopConfig>;
  const wallpaper: HomeWallpaperId =
    parsed.wallpaper && VALID_WALLPAPERS.has(parsed.wallpaper) ? parsed.wallpaper : "sonoma";
  if (!Array.isArray(parsed.widgets)) {
    return { wallpaper, widgets: DEFAULT_HOME_DESKTOP_CONFIG.widgets };
  }
  const seen = new Set<string>();
  const widgets: HomePinnedWidget[] = [];
  for (const item of parsed.widgets) {
    if (widgets.length >= 24) break;
    if (!item || typeof item !== "object") continue;
    const id = cleanStr(item.id, 64);
    if (!id || seen.has(id)) continue;
    const size: HomeWidgetSize = item.size && VALID_SIZES.has(item.size) ? item.size : "M";
    if (item.kind === "builtin" && item.builtInId && VALID_BUILTINS.has(item.builtInId)) {
      seen.add(id);
      widgets.push({
        id,
        kind: "builtin",
        builtInId: item.builtInId,
        size,
      });
    } else if (item.kind === "custom") {
      const customDefId = cleanStr(item.customDefId, 64);
      if (!customDefId) continue;
      seen.add(id);
      widgets.push({
        id,
        kind: "custom",
        customDefId,
        size,
      });
    }
  }
  return { wallpaper, widgets };
}

export function sanitizeCustomWidgetsForSync(raw: unknown): CustomWidgetDefinition[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: CustomWidgetDefinition[] = [];
  for (const item of raw) {
    if (out.length >= 24) break;
    if (!item || typeof item !== "object") continue;
    const d = item as Partial<CustomWidgetDefinition>;
    const id = cleanStr(d.id, 64);
    const title = cleanStr(d.title, 80);
    if (!id || !title || seen.has(id)) continue;
    const kind: CustomAddonKind = d.kind && VALID_CUSTOM_KINDS.has(d.kind) ? d.kind : "metric_card";
    seen.add(id);
    const normalized: CustomWidgetDefinition = {
      id,
      kind,
      title,
    };
    const desc = cleanStr(d.description, 200);
    if (desc) normalized.description = desc;
    if (typeof d.metricValue === "number" && Number.isFinite(d.metricValue)) {
      normalized.metricValue = d.metricValue;
    }
    if (typeof d.metricTarget === "number" && Number.isFinite(d.metricTarget)) {
      normalized.metricTarget = d.metricTarget;
    }
    const unit = cleanStr(d.metricUnit, 24);
    if (unit) normalized.metricUnit = unit;
    const embedUrl = cleanHttpsOrEmpty(d.embedUrl);
    if (embedUrl) normalized.embedUrl = embedUrl;
    if (Array.isArray(d.links) && d.links.length > 0) {
      normalized.links = d.links
        .slice(0, 20)
        .filter((l): l is NonNullable<CustomWidgetDefinition["links"]>[number] => Boolean(l && typeof l === "object"))
        .map((l, idx) => ({
          id: cleanStr(l.id, 64) || `lnk_${idx}`,
          label: cleanStr(l.label, 80) || "Link",
          url: cleanHttpsOrEmpty(l.url),
        }))
        .filter((l) => Boolean(l.url));
    }
    if (Array.isArray(d.items) && d.items.length > 0) {
      normalized.items = d.items
        .slice(0, 30)
        .filter((it): it is NonNullable<CustomWidgetDefinition["items"]>[number] => Boolean(it && typeof it === "object"))
        .map((it, idx) => ({
          id: cleanStr(it.id, 64) || `chk_${idx}`,
          text: cleanStr(it.text, 160),
          done: Boolean(it.done),
        }))
        .filter((it) => Boolean(it.text));
    }
    out.push(normalized);
  }
  return out;
}

export function sanitizePanelsForSync(raw: unknown): TaskChatPanelItem[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: TaskChatPanelItem[] = [];
  for (const item of raw) {
    if (out.length >= 18) break;
    if (!item || typeof item !== "object") continue;
    const p = item as Partial<TaskChatPanelItem>;
    const id = cleanStr(p.id, 64);
    const title = cleanStr(p.title, 120);
    if (!id || !title || seen.has(id)) continue;
    seen.add(id);
    const source: TaskChatSource = p.source && VALID_PANEL_SOURCES.has(p.source) ? p.source : "firebase";
    const normalized: TaskChatPanelItem = {
      id,
      source,
      title,
      minimized: Boolean(p.minimized),
      lastActiveAt:
        typeof p.lastActiveAt === "number" && Number.isFinite(p.lastActiveAt) && p.lastActiveAt >= 0
          ? Math.floor(p.lastActiveAt)
          : 0,
    };
    const jiraKey = cleanStr(p.jiraKey, 32);
    if (jiraKey) normalized.jiraKey = jiraKey;
    const threadId = cleanStr(p.threadId, 64);
    if (threadId) normalized.threadId = threadId;
    const botId = cleanStr(p.botId, 64);
    if (botId) normalized.botId = botId;
    const sessionId = cleanStr(p.sessionId, 64);
    if (sessionId) normalized.sessionId = sessionId;
    if (p.activeTab === "team" || p.activeTab === "ai") {
      normalized.activeTab = p.activeTab as TaskChatTabId;
    }
    if (p.panelTab === "chat" || p.panelTab === "context" || p.panelTab === "diff") {
      normalized.panelTab = p.panelTab as TaskPanelMainTab;
    }
    const repo = cleanStr(p.repo, 128);
    if (repo) normalized.repo = repo;
    const branch = cleanStr(p.branch, 128);
    if (branch) normalized.branch = branch;
    const prUrl = cleanHttpsOrEmpty(p.prUrl);
    if (prUrl) normalized.prUrl = prUrl;
    if (p.taskType && VALID_TASK_WORK_TYPES.includes(p.taskType)) {
      normalized.taskType = p.taskType as TaskWorkType;
    }
    if (typeof p.scratchpad === "string" && p.scratchpad.length > 0) {
      normalized.scratchpad = p.scratchpad.slice(0, 2000);
    }
    const linkedGateId = cleanStr(p.linkedGateId, 64);
    if (linkedGateId) normalized.linkedGateId = linkedGateId;
    const linkedGateQuestionId = cleanStr(p.linkedGateQuestionId, 64);
    if (linkedGateQuestionId) normalized.linkedGateQuestionId = linkedGateQuestionId;
    const linkedGateQuestion = cleanStr(p.linkedGateQuestion, 300);
    if (linkedGateQuestion) normalized.linkedGateQuestion = linkedGateQuestion;
    if (typeof p.openBlockers === "number" && Number.isFinite(p.openBlockers)) {
      normalized.openBlockers = Math.max(0, Math.min(500, Math.floor(p.openBlockers)));
    }
    const subtasks = sanitizePanelSubtasks(p.subtasks);
    if (subtasks) {
      normalized.subtasks = subtasks;
    }
    out.push(normalized);
  }
  return out;
}

export function sanitizePresetsForSync(raw: unknown): TaskChatPreset[] {
  const sanitized = sanitizeTaskChatPresets(raw);
  return sanitized.map((preset) => ({
    id: preset.id,
    name: preset.name,
    panels: sanitizePanelsForSync(preset.panels).slice(0, 6).map((p) => ({ ...p, minimized: false })),
    updatedAt: preset.updatedAt.slice(0, 40),
    ...(preset.isDefault === true ? { isDefault: true } : {}),
  }));
}

export function sanitizeUserPrefsForSync(raw: unknown): DeskUserPreferences {
  if (!raw || typeof raw !== "object") return { ...DEFAULT_USER_PREFS };
  const p = raw as Partial<DeskUserPreferences>;
  const focusSound: FocusSoundId =
    p.focusSound && VALID_FOCUS_SOUNDS.has(p.focusSound) ? p.focusSound : "off";
  const gateWarnMin =
    typeof p.gateWarnMin === "number" && Number.isFinite(p.gateWarnMin)
      ? Math.max(1, Math.min(240, Math.round(p.gateWarnMin)))
      : DEFAULT_USER_PREFS.gateWarnMin;
  const gateSlaMin =
    typeof p.gateSlaMin === "number" && Number.isFinite(p.gateSlaMin)
      ? Math.max(5, Math.min(480, Math.round(p.gateSlaMin)))
      : DEFAULT_USER_PREFS.gateSlaMin;
  const breakIntervalMin =
    typeof p.breakIntervalMin === "number" && Number.isFinite(p.breakIntervalMin)
      ? Math.max(15, Math.min(180, Math.round(p.breakIntervalMin)))
      : DEFAULT_USER_PREFS.breakIntervalMin;
  const focusVolume =
    typeof p.focusVolume === "number" && Number.isFinite(p.focusVolume)
      ? Math.max(0, Math.min(1, p.focusVolume))
      : DEFAULT_USER_PREFS.focusVolume;
  return {
    displayName: cleanStr(p.displayName, 60),
    gateWarnMin,
    gateSlaMin,
    breakIntervalMin,
    focusSound,
    focusVolume,
    chimeEnabled: p.chimeEnabled !== false,
  };
}

export function sanitizeTodosForSync(raw: unknown): DeskTodoItem[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: DeskTodoItem[] = [];
  for (const item of raw) {
    if (out.length >= 50) break;
    if (!item || typeof item !== "object") continue;
    const t = item as Partial<DeskTodoItem>;
    const id = cleanStr(t.id, 64);
    const text = cleanStr(t.text, 500);
    if (!id || !text || seen.has(id)) continue;
    seen.add(id);
    out.push({ id, text, done: Boolean(t.done) });
  }
  return out;
}

export function sanitizeNotesForSync(raw: unknown): string {
  return typeof raw === "string" ? raw.slice(0, 10_000) : "";
}

export function sanitizeQuickPromptsForSync(raw: unknown): DeskQuickPrompt[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: DeskQuickPrompt[] = [];
  for (const item of raw) {
    if (out.length >= 30) break;
    if (!item || typeof item !== "object") continue;
    const q = item as Partial<DeskQuickPrompt>;
    const id = cleanStr(q.id, 64);
    const label = cleanStr(q.label, 80);
    const prompt = typeof q.prompt === "string" ? q.prompt.trim().slice(0, 4000) : "";
    if (!id || !label || !prompt || seen.has(id)) continue;
    seen.add(id);
    const category = cleanStr(q.category, 40);
    out.push({
      id,
      label,
      prompt,
      ...(category ? { category } : {}),
    });
  }
  return out;
}

export function sanitizeStringListForSync(
  raw: unknown,
  maxItems = 20,
  maxLen = 64,
): string[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of raw) {
    if (out.length >= maxItems) break;
    const s = cleanStr(item, maxLen);
    if (!s || seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out;
}

function sanitizeDeskScope(raw: unknown): DeskScope | undefined {
  return raw === "personal" || raw === "all" ? raw : undefined;
}

export function sanitizeBotDomainOverridesForSync(raw: unknown): Record<string, TechDomain[]> {
  return sanitizeBotDomainOverrides(raw);
}

function sanitizePayload(payload: SyncedDeskWorkspacePayload): SyncedDeskWorkspacePayload {
  const deskScope = sanitizeDeskScope(payload.deskScope);
  return {
    homeConfig: sanitizeHomeConfigForSync(payload.homeConfig),
    customWidgets: sanitizeCustomWidgetsForSync(payload.customWidgets),
    panels: sanitizePanelsForSync(payload.panels),
    taskChatPresets: sanitizePresetsForSync(payload.taskChatPresets),
    userPrefs: sanitizeUserPrefsForSync(payload.userPrefs),
    todos: sanitizeTodosForSync(payload.todos),
    notes: sanitizeNotesForSync(payload.notes),
    quickPrompts: sanitizeQuickPromptsForSync(payload.quickPrompts),
    ...(payload.pinnedBotIds !== undefined
      ? { pinnedBotIds: sanitizeStringListForSync(payload.pinnedBotIds, 20, 64) }
      : {}),
    ...(payload.pinnedRepos !== undefined
      ? { pinnedRepos: sanitizeStringListForSync(payload.pinnedRepos, 20, 128) }
      : {}),
    ...(deskScope ? { deskScope } : {}),
    ...(payload.commandSnippets !== undefined
      ? { commandSnippets: sanitizeCommandSnippets(payload.commandSnippets) }
      : {}),
    ...(payload.standupNotes !== undefined
      ? { standupNotes: sanitizeStandupNotes(payload.standupNotes) }
      : {}),
    ...(payload.botDomainOverrides !== undefined
      ? { botDomainOverrides: sanitizeBotDomainOverridesForSync(payload.botDomainOverrides) }
      : {}),
  };
}

export function parseRemoteDeskWorkspace(raw: unknown): {
  payload: SyncedDeskWorkspacePayload;
  meta: RemoteDeskWorkspaceMeta;
} {
  const data = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const hasTaskChatPresets = Array.isArray(data.taskChatPresets);
  const hasUserPrefs = Boolean(data.userPrefs && typeof data.userPrefs === "object");
  const hasTodos = Array.isArray(data.todos);
  const hasNotes = typeof data.notes === "string";
  const hasQuickPrompts = Array.isArray(data.quickPrompts);
  const hasPinnedBotIds = Array.isArray(data.pinnedBotIds);
  const hasPinnedRepos = Array.isArray(data.pinnedRepos);
  const deskScope = sanitizeDeskScope(data.deskScope);
  const hasDeskScope = deskScope !== undefined;
  const hasCommandSnippets = Array.isArray(data.commandSnippets);
  const hasStandupNotes = Boolean(data.standupNotes && typeof data.standupNotes === "object");
  const hasBotDomainOverrides = Boolean(
    data.botDomainOverrides &&
      typeof data.botDomainOverrides === "object" &&
      !Array.isArray(data.botDomainOverrides),
  );

  return {
    payload: {
      homeConfig: sanitizeHomeConfigForSync(data.homeConfig),
      customWidgets: sanitizeCustomWidgetsForSync(data.customWidgets),
      panels: sanitizePanelsForSync(data.panels),
      taskChatPresets: hasTaskChatPresets ? sanitizePresetsForSync(data.taskChatPresets) : [],
      userPrefs: hasUserPrefs ? sanitizeUserPrefsForSync(data.userPrefs) : { ...DEFAULT_USER_PREFS },
      todos: hasTodos ? sanitizeTodosForSync(data.todos) : [],
      notes: hasNotes ? sanitizeNotesForSync(data.notes) : "",
      quickPrompts: hasQuickPrompts ? sanitizeQuickPromptsForSync(data.quickPrompts) : [],
      ...(hasPinnedBotIds
        ? { pinnedBotIds: sanitizeStringListForSync(data.pinnedBotIds, 20, 64) }
        : {}),
      ...(hasPinnedRepos
        ? { pinnedRepos: sanitizeStringListForSync(data.pinnedRepos, 20, 128) }
        : {}),
      ...(hasDeskScope ? { deskScope } : {}),
      ...(hasCommandSnippets
        ? { commandSnippets: sanitizeCommandSnippets(data.commandSnippets) }
        : {}),
      ...(hasStandupNotes
        ? { standupNotes: sanitizeStandupNotes(data.standupNotes) }
        : {}),
      ...(hasBotDomainOverrides
        ? { botDomainOverrides: sanitizeBotDomainOverridesForSync(data.botDomainOverrides) }
        : {}),
    },
    meta: {
      hasTaskChatPresets,
      hasUserPrefs,
      hasTodos,
      hasNotes,
      hasQuickPrompts,
      hasPinnedBotIds,
      hasPinnedRepos,
      hasDeskScope,
      hasCommandSnippets,
      hasStandupNotes,
      hasBotDomainOverrides,
    },
  };
}

export function mergeRemoteDeskWorkspace(
  local: SyncedDeskWorkspacePayload,
  remotePayload: SyncedDeskWorkspacePayload,
  meta: RemoteDeskWorkspaceMeta,
): SyncedDeskWorkspacePayload {
  return {
    homeConfig: remotePayload.homeConfig,
    customWidgets: remotePayload.customWidgets,
    panels: remotePayload.panels,
    taskChatPresets: meta.hasTaskChatPresets ? remotePayload.taskChatPresets : local.taskChatPresets,
    userPrefs: meta.hasUserPrefs ? remotePayload.userPrefs : local.userPrefs,
    todos: meta.hasTodos ? remotePayload.todos : local.todos,
    notes: meta.hasNotes ? remotePayload.notes : local.notes,
    quickPrompts: meta.hasQuickPrompts ? remotePayload.quickPrompts : local.quickPrompts,
    pinnedBotIds: meta.hasPinnedBotIds ? (remotePayload.pinnedBotIds ?? []) : local.pinnedBotIds,
    pinnedRepos: meta.hasPinnedRepos ? (remotePayload.pinnedRepos ?? []) : local.pinnedRepos,
    deskScope: meta.hasDeskScope ? remotePayload.deskScope : local.deskScope,
    commandSnippets: meta.hasCommandSnippets
      ? (remotePayload.commandSnippets ?? [])
      : local.commandSnippets,
    standupNotes: meta.hasStandupNotes ? remotePayload.standupNotes : local.standupNotes,
    botDomainOverrides: meta.hasBotDomainOverrides
      ? (remotePayload.botDomainOverrides ?? {})
      : local.botDomainOverrides,
  };
}

export function serializeDeskSyncSnapshot(payload: SyncedDeskWorkspacePayload): string {
  const clean = sanitizePayload(payload);
  return JSON.stringify({
    homeConfig: clean.homeConfig,
    customWidgets: clean.customWidgets,
    panels: clean.panels,
    taskChatPresets: clean.taskChatPresets,
    userPrefs: clean.userPrefs,
    todos: clean.todos,
    notes: clean.notes,
    quickPrompts: clean.quickPrompts,
    pinnedBotIds: clean.pinnedBotIds ?? [],
    pinnedRepos: clean.pinnedRepos ?? [],
    deskScope: clean.deskScope ?? "personal",
    commandSnippets: clean.commandSnippets ?? [],
    standupNotes: clean.standupNotes ?? { dateKey: "", text: "" },
    botDomainOverrides: clean.botDomainOverrides ?? {},
  });
}

export function buildBackupHash(payload: SyncedDeskWorkspacePayload): string {
  const input = serializeDeskSyncSnapshot(payload);
  let hash = 0x811c9dc5;
  for (let i = 0; i < input.length; i += 1) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function hasMeaningfulDeskData(payload: SyncedDeskWorkspacePayload): boolean {
  const clean = sanitizePayload(payload);
  if (clean.taskChatPresets.length > 0) return true;
  if (clean.customWidgets.length > 0) return true;
  if (clean.panels.length > 0) return true;
  if (clean.todos.length > 0) return true;
  if (clean.notes.trim().length > 0) return true;
  if (clean.quickPrompts.length > 0) return true;
  if ((clean.pinnedBotIds?.length ?? 0) > 0) return true;
  if ((clean.pinnedRepos?.length ?? 0) > 0) return true;
  if ((clean.commandSnippets?.length ?? 0) > 0) return true;
  if (clean.standupNotes?.text.trim()) return true;
  if (Object.keys(clean.botDomainOverrides ?? {}).length > 0) return true;
  if (clean.deskScope === "all") return true;
  if (clean.homeConfig.wallpaper !== DEFAULT_HOME_DESKTOP_CONFIG.wallpaper) return true;
  if (JSON.stringify(clean.homeConfig.widgets) !== JSON.stringify(DEFAULT_HOME_DESKTOP_CONFIG.widgets)) {
    return true;
  }
  if (
    clean.userPrefs.displayName !== DEFAULT_USER_PREFS.displayName ||
    clean.userPrefs.gateWarnMin !== DEFAULT_USER_PREFS.gateWarnMin ||
    clean.userPrefs.gateSlaMin !== DEFAULT_USER_PREFS.gateSlaMin ||
    clean.userPrefs.breakIntervalMin !== DEFAULT_USER_PREFS.breakIntervalMin ||
    clean.userPrefs.focusSound !== DEFAULT_USER_PREFS.focusSound ||
    clean.userPrefs.focusVolume !== DEFAULT_USER_PREFS.focusVolume ||
    clean.userPrefs.chimeEnabled !== DEFAULT_USER_PREFS.chimeEnabled
  ) {
    return true;
  }
  return false;
}

export function shouldAutoBackup(args: {
  payload: SyncedDeskWorkspacePayload;
  reason: DeskBackupReason;
  lastHash: string;
  lastBackupAtMs: number;
  nowMs?: number;
}): boolean {
  const { payload, reason, lastHash, lastBackupAtMs, nowMs = Date.now() } = args;
  if (!hasMeaningfulDeskData(payload)) return false;
  if (reason === "manual") return true;
  const hash = buildBackupHash(payload);
  if (lastHash && hash === lastHash) return false;
  const throttle = reason === "preset" ? PRESET_BACKUP_THROTTLE_MS : AUTO_BACKUP_THROTTLE_MS;
  if (lastBackupAtMs > 0 && nowMs - lastBackupAtMs < throttle) return false;
  return true;
}

function seededStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.cloud_seeded.v1.${storageUserKey(userKey)}`;
}

function backupMetaStorageKey(userKey?: string | null): string {
  return `agentos.desk_os.cloud_backup_meta.v1.${storageUserKey(userKey)}`;
}

export function hasSeededCloudWorkspace(userKey?: string | null): boolean {
  try {
    return window.localStorage.getItem(seededStorageKey(userKey)) === "1";
  } catch {
    return false;
  }
}

export function markSeededCloudWorkspace(userKey?: string | null): void {
  try {
    window.localStorage.setItem(seededStorageKey(userKey), "1");
  } catch {
    /* ignore quota errors */
  }
}

export function loadCloudBackupMeta(userKey?: string | null): CloudBackupMeta {
  try {
    const raw = window.localStorage.getItem(backupMetaStorageKey(userKey));
    if (!raw) return { lastHash: "", lastBackupAtMs: 0 };
    const parsed = JSON.parse(raw) as Partial<CloudBackupMeta>;
    return {
      lastHash: typeof parsed.lastHash === "string" ? parsed.lastHash : "",
      lastBackupAtMs:
        typeof parsed.lastBackupAtMs === "number" && Number.isFinite(parsed.lastBackupAtMs)
          ? parsed.lastBackupAtMs
          : 0,
    };
  } catch {
    return { lastHash: "", lastBackupAtMs: 0 };
  }
}

export function saveCloudBackupMeta(
  userKey: string | null | undefined,
  meta: CloudBackupMeta,
): void {
  try {
    window.localStorage.setItem(backupMetaStorageKey(userKey), JSON.stringify(meta));
  } catch {
    /* ignore quota errors */
  }
}

export function restoreDeskBackupToLocal(
  userKey: string | null | undefined,
  payload: SyncedDeskWorkspacePayload,
  mode: "full" | "presets",
): SyncedDeskWorkspacePayload {
  const clean = sanitizePayload(payload);
  saveTaskChatPresets(userKey, clean.taskChatPresets);
  if (mode === "full") {
    saveHomeDesktopConfig(userKey, clean.homeConfig);
    saveCustomWidgetDefs(userKey, clean.customWidgets);
    saveTaskChatPanels(userKey, clean.panels);
    saveUserPreferences(userKey, clean.userPrefs);
    saveDeskTodos(userKey, clean.todos);
    saveDeskNotes(userKey, clean.notes);
    saveQuickPrompts(userKey, clean.quickPrompts);
    if (clean.commandSnippets) {
      saveCommandSnippets(userKey, clean.commandSnippets);
    }
    if (clean.standupNotes) {
      saveStandupNotes(userKey, clean.standupNotes);
    }
    if (clean.botDomainOverrides !== undefined) {
      saveBotDomainOverrides(clean.botDomainOverrides);
    }
  }
  return clean;
}

const EMPTY_META: RemoteDeskWorkspaceMeta = {
  hasTaskChatPresets: false,
  hasUserPrefs: false,
  hasTodos: false,
  hasNotes: false,
  hasQuickPrompts: false,
  hasPinnedBotIds: false,
  hasPinnedRepos: false,
  hasDeskScope: false,
  hasCommandSnippets: false,
  hasStandupNotes: false,
  hasBotDomainOverrides: false,
};

export function subscribeUserDeskWorkspace(
  uid: string,
  onRemoteState: (
    payload: SyncedDeskWorkspacePayload,
    exists: boolean,
    meta: RemoteDeskWorkspaceMeta,
  ) => void,
  onError?: (err: unknown) => void,
): Unsubscribe {
  const path = `users/${uid}/deskState/workspace`;
  const ref = doc(db, "users", uid, "deskState", "workspace");
  return onSnapshot(
    ref,
    (snap) => {
      if (!snap.exists()) {
        onRemoteState(
          {
            homeConfig: DEFAULT_HOME_DESKTOP_CONFIG,
            customWidgets: [],
            panels: [],
            taskChatPresets: [],
            userPrefs: { ...DEFAULT_USER_PREFS },
            todos: [],
            notes: "",
            quickPrompts: [],
            commandSnippets: [],
            standupNotes: { dateKey: getTodayDateKey(), text: "" },
            botDomainOverrides: {},
          },
          false,
          EMPTY_META,
        );
        return;
      }
      const { payload, meta } = parseRemoteDeskWorkspace(snap.data());
      onRemoteState(payload, true, meta);
    },
    (error) => {
      if (onError) {
        onError(error);
      } else {
        handleFirestoreError(error, OperationType.GET, path);
      }
    },
  );
}

function buildWorkspaceFirestoreFields(payload: SyncedDeskWorkspacePayload) {
  const clean = sanitizePayload(payload);
  return {
    homeConfig: clean.homeConfig,
    customWidgets: clean.customWidgets,
    panels: clean.panels,
    taskChatPresets: clean.taskChatPresets,
    userPrefs: clean.userPrefs,
    todos: clean.todos,
    notes: clean.notes,
    quickPrompts: clean.quickPrompts,
    ...(clean.pinnedBotIds !== undefined ? { pinnedBotIds: clean.pinnedBotIds } : {}),
    ...(clean.pinnedRepos !== undefined ? { pinnedRepos: clean.pinnedRepos } : {}),
    ...(clean.deskScope !== undefined ? { deskScope: clean.deskScope } : {}),
    ...(clean.commandSnippets !== undefined ? { commandSnippets: clean.commandSnippets } : {}),
    ...(clean.standupNotes !== undefined ? { standupNotes: clean.standupNotes } : {}),
    ...(clean.botDomainOverrides !== undefined ? { botDomainOverrides: clean.botDomainOverrides } : {}),
  };
}

export async function saveUserDeskWorkspace(
  user: User,
  payload: SyncedDeskWorkspacePayload,
  knownExists?: boolean,
): Promise<boolean> {
  if (!user.uid || !user.emailVerified) return false;
  const path = `users/${user.uid}/deskState/workspace`;
  const ref = doc(db, "users", user.uid, "deskState", "workspace");
  const fields = buildWorkspaceFirestoreFields(payload);

  try {
    let exists = knownExists;
    if (exists === undefined) {
      const snap = await getDoc(ref);
      exists = snap.exists();
    }
    if (exists) {
      await updateDoc(ref, {
        ...fields,
        updatedAt: serverTimestamp(),
      });
    } else {
      await setDoc(ref, {
        uid: user.uid,
        ...fields,
        createdAt: serverTimestamp(),
        updatedAt: serverTimestamp(),
      });
    }
    return true;
  } catch (error) {
    handleFirestoreError(error, OperationType.WRITE, path);
  }
}

function generateBackupId(): string {
  const ts = Date.now().toString(36);
  const rand = Math.random().toString(36).slice(2, 8);
  return `bk_${ts}_${rand}`.slice(0, 64);
}

export async function createUserDeskBackup(
  user: User,
  payload: SyncedDeskWorkspacePayload,
  reason: DeskBackupReason,
): Promise<DeskWorkspaceBackupRecord | null> {
  if (!user.uid || !user.emailVerified) return null;
  const clean = sanitizePayload(payload);
  const backupId = generateBackupId();
  const path = `users/${user.uid}/deskBackups/${backupId}`;
  const ref = doc(db, "users", user.uid, "deskBackups", backupId);
  const fields = buildWorkspaceFirestoreFields(clean);
  const presetCount = clean.taskChatPresets.length;
  const widgetCount = Math.min(48, clean.homeConfig.widgets.length + clean.customWidgets.length);
  const panelCount = clean.panels.length;
  const todoCount = clean.todos.length;
  const nowMs = Date.now();

  try {
    await setDoc(ref, {
      id: backupId,
      uid: user.uid,
      reason,
      presetCount,
      widgetCount,
      panelCount,
      todoCount,
      ...fields,
      createdAt: serverTimestamp(),
      updatedAt: serverTimestamp(),
    });
    // Best-effort retention pruning past MAX_CLOUD_BACKUPS
    void (async () => {
      try {
        const colRef = collection(db, "users", user.uid, "deskBackups");
        const snap = await getDocs(query(colRef, orderBy("createdAt", "desc"), limit(MAX_CLOUD_BACKUPS + 10)));
        if (snap.docs.length > MAX_CLOUD_BACKUPS) {
          const toDelete = snap.docs.slice(MAX_CLOUD_BACKUPS);
          await Promise.all(toDelete.map((d) => deleteDoc(d.ref)));
        }
      } catch {
        /* ignore pruning failure */
      }
    })();
    return {
      id: backupId,
      reason,
      createdAtMs: nowMs,
      presetCount,
      widgetCount,
      panelCount,
      todoCount,
      payload: clean,
    };
  } catch (error) {
    handleFirestoreError(error, OperationType.WRITE, path);
  }
}

export async function listUserDeskBackups(
  uid: string,
  maxItems = MAX_CLOUD_BACKUPS,
): Promise<DeskWorkspaceBackupRecord[]> {
  if (!uid) return [];
  const path = `users/${uid}/deskBackups`;
  const colRef = collection(db, "users", uid, "deskBackups");
  try {
    const snap = await getDocs(query(colRef, orderBy("createdAt", "desc"), limit(Math.max(1, maxItems))));
    return snap.docs.map((docSnap) => {
      const data = docSnap.data() as Record<string, unknown>;
      const { payload } = parseRemoteDeskWorkspace(data);
      const rawCreated = data.createdAt;
      const createdAtMs =
        rawCreated instanceof Timestamp
          ? rawCreated.toMillis()
          : typeof rawCreated === "number" && Number.isFinite(rawCreated)
            ? rawCreated
            : Date.now();
      const reason: DeskBackupReason =
        data.reason === "preset" || data.reason === "manual" ? data.reason : "auto";
      return {
        id: typeof data.id === "string" ? data.id : docSnap.id,
        reason,
        createdAtMs,
        presetCount:
          typeof data.presetCount === "number" && Number.isFinite(data.presetCount)
            ? data.presetCount
            : payload.taskChatPresets.length,
        widgetCount:
          typeof data.widgetCount === "number" && Number.isFinite(data.widgetCount)
            ? data.widgetCount
            : payload.homeConfig.widgets.length + payload.customWidgets.length,
        panelCount:
          typeof data.panelCount === "number" && Number.isFinite(data.panelCount)
            ? data.panelCount
            : payload.panels.length,
        todoCount:
          typeof data.todoCount === "number" && Number.isFinite(data.todoCount)
            ? data.todoCount
            : payload.todos.length,
        payload,
      };
    });
  } catch (error) {
    handleFirestoreError(error, OperationType.LIST, path);
  }
}

export async function deleteUserDeskBackup(
  user: User,
  backupId: string,
): Promise<boolean> {
  if (!user.uid || !user.emailVerified || !backupId) return false;
  const path = `users/${user.uid}/deskBackups/${backupId}`;
  try {
    await deleteDoc(doc(db, "users", user.uid, "deskBackups", backupId));
    return true;
  } catch (error) {
    handleFirestoreError(error, OperationType.DELETE, path);
  }
}
