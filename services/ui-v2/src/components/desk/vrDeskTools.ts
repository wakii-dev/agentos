import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { TicketBoardRow, WatchFinding } from "@/lib/session";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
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
    label: "Tóm tắt",
    category: "Báo cáo",
    prompt: "Hãy tóm tắt ngắn gọn tiến độ hiện tại của {bot} cho task {task} ngày {date}.",
  },
  {
    id: "debug",
    label: "Kiểm lỗi",
    category: "Kỹ thuật",
    prompt: "Hãy kiểm tra các lỗi gần nhất, nêu nguyên nhân gốc và đề xuất cách sửa cụ thể.",
  },
  {
    id: "test",
    label: "Chạy test",
    category: "Kỹ thuật",
    prompt: "Hãy chạy lại bộ kiểm thử liên quan và báo cáo kết quả chi tiết.",
  },
  {
    id: "review",
    label: "Review code",
    category: "Chất lượng",
    prompt: "Hãy rà soát các thay đổi vừa thực hiện để tìm rủi ro bảo mật hoặc lỗi logic.",
  },
  {
    id: "report",
    label: "Báo cáo",
    category: "Báo cáo",
    prompt: "Hãy viết báo cáo ngắn gọn cho quản lý về kết quả công việc hôm nay ({date}).",
  },
];

export const DEFAULT_PROMPT_CATEGORIES = ["Chung", "Báo cáo", "Kỹ thuật", "Chất lượng", "Hỗ trợ"];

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
        category: typeof x.category === "string" ? x.category : "Chung",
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
    .replaceAll("{task}", ctx.taskTitle || "task hiện tại")
    .replaceAll("{user}", ctx.userName || "tôi")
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
          category: typeof x.category === "string" ? x.category.slice(0, 40) : "Chung",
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

  saveUserPreferences(userKey, userPrefs);
  saveQuickPrompts(userKey, quickPrompts.length > 0 ? quickPrompts : [...DEFAULT_QUICK_PROMPTS]);
  saveCustomWidgetDefs(userKey, customWidgets);
  saveHomeDesktopConfig(userKey, homeConfig);
  saveTaskChatPanels(userKey, taskChatPanels);
  saveTaskChatPresets(userKey, taskChatPresets);
  saveDeskTodos(userKey, todos);
  saveDeskNotes(userKey, notes);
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
      title: `${b.name} đang bị chặn`,
      subtitle: b.activeTask?.title || b.repo || undefined,
      ageMin: null,
      slaRemainingMin: null,
      bot: b,
    });
  }

  for (const t of args.tickets) {
    if (!t.escalated && t.boardStatus !== "escalated") continue;
    const ageMin = Math.max(0, Math.floor((args.nowMs - t.updatedAtMs) / 60000));
    items.push({
      id: `ticket-${t.id}`,
      kind: "urgent_ticket",
      severity: "urgent",
      score: 96 + Math.min(20, ageMin * 0.1),
      title: t.title || t.id,
      subtitle: t.botName ? `Escalated · ${t.botName}` : "Ticket leo thang",
      ageMin,
      slaRemainingMin: null,
      ticket: t,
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
  const who = args.userName.trim() || "Nhân viên";

  const workingBots = args.bots.filter((b) => b.status === "working");
  const blockedBots = args.bots.filter((b) => b.status === "blocked");
  const failedTasks = args.companyTasks.filter((t) => normalizeDeskTaskBucket(t.status) === "failed");
  const doneTasks = args.companyTasks.filter((t) => normalizeDeskTaskBucket(t.status) === "done");
  const activeTasks = args.companyTasks.filter((t) => normalizeDeskTaskBucket(t.status) === "active");
  const escalatedTickets = args.tickets.filter((t) => t.escalated || t.boardStatus === "escalated");
  const pendingTodos = args.todos.filter((t) => !t.done);
  const doneTodos = args.todos.filter((t) => t.done);

  if (args.mode === "start") {
    const lines = [
      `# Tóm tắt đầu ca (${dateStr} · ${timeStr})`,
      `Người trực: ${who}`,
      "",
      "## Tình trạng hiện tại",
      `- Agent hoạt động: ${workingBots.length}/${args.bots.length} (bị chặn: ${blockedBots.length})`,
      `- Gate chờ duyệt: ${args.gates.length}`,
      `- Task đang chạy: ${activeTasks.length} · Task lỗi: ${failedTasks.length}`,
      `- Ticket leo thang: ${escalatedTickets.length}/${args.tickets.length}`,
    ];
    if (args.gates.length > 0) {
      lines.push("", "## Gate cần ưu tiên duyệt");
      args.gates.slice(0, 6).forEach((g, i) => lines.push(`${i + 1}. ${g.question}${g.botName ? ` (${g.botName})` : ""}`));
    }
    if (failedTasks.length > 0 || blockedBots.length > 0) {
      lines.push("", "## Vấn đề cần xử lý sớm");
      blockedBots.forEach((b) => lines.push(`- [Bot bị chặn] ${b.name}`));
      failedTasks.slice(0, 5).forEach((t) => lines.push(`- [Task lỗi] ${t.title || t.taskId}`));
    }
    if (pendingTodos.length > 0) {
      lines.push("", "## Danh sách việc hôm nay");
      pendingTodos.slice(0, 8).forEach((t) => lines.push(`- [ ] ${t.text}`));
    }
    return lines.join("\n");
  }

  const lines = [
    `# Báo cáo cuối ngày (${dateStr} · ${timeStr})`,
    `Người báo cáo: ${who}`,
    "",
    "## Kết quả chính",
    `- Task hoàn thành: ${doneTasks.length}/${args.companyTasks.length}`,
    `- Việc cá nhân xong: ${doneTodos.length}/${args.todos.length}`,
    `- Task lỗi còn tồn: ${failedTasks.length}`,
    `- Gate còn chờ bàn giao: ${args.gates.length}`,
    `- Ticket leo thang còn mở: ${escalatedTickets.length}`,
  ];
  if (doneTodos.length > 0) {
    lines.push("", "## Đầu việc đã xong");
    doneTodos.slice(0, 10).forEach((t) => lines.push(`- [x] ${t.text}`));
  }
  if (pendingTodos.length > 0 || args.gates.length > 0) {
    lines.push("", "## Bàn giao ca tiếp theo");
    args.gates.slice(0, 5).forEach((g) => lines.push(`- [Gate chờ] ${g.question}`));
    pendingTodos.slice(0, 5).forEach((t) => lines.push(`- [ ] ${t.text}`));
  }
  if (args.notes.trim()) {
    lines.push("", "## Ghi chú trong ca", args.notes.trim().slice(0, 800));
  }
  return lines.join("\n");
}
