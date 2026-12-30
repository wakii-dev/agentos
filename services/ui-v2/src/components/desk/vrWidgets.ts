import { GRID_SNAP_PX, snapToGrid } from "./vrDeskTools";
import type { VirtualWorkspaceId } from "./vrMultiScreen";

export type DeskWidgetType =
  | "kpi_sla"
  | "clock_focus"
  | "todo_list"
  | "sticky_note"
  | "quick_prompts"
  | "focus_audio"
  | "agent_pulse"
  | "priority_feed"
  | "bulk_launcher"
  | "jira_mcp_sync"
  | "ba_dev_chat"
  | "custom_addon";

export type CustomAddonKind = "metric_card" | "link_board" | "embed_frame" | "checklist_custom";

export interface CustomLinkItem {
  id: string;
  label: string;
  url: string;
}

export interface CustomChecklistItem {
  id: string;
  text: string;
  done: boolean;
}

export interface CustomWidgetDefinition {
  id: string;
  kind: CustomAddonKind;
  title: string;
  description?: string;
  metricValue?: number;
  metricTarget?: number;
  metricUnit?: string;
  links?: CustomLinkItem[];
  embedUrl?: string;
  items?: CustomChecklistItem[];
}

export type WidgetGroup = "core" | "addon";

export interface WidgetCatalogEntry {
  type: DeskWidgetType;
  title: string;
  shortDesc: string;
  group: WidgetGroup;
  defaultWidth: number;
  defaultHeight: number;
  minWidth: number;
  minHeight: number;
}

export type WidgetDisplayMode = "full" | "minimal";

/** Default and allowed number of widgets shown in full expanded mode per workspace. */
export const MAX_FULL_WIDGET_SLOTS = 3;
export const MIN_FULL_WIDGET_SLOTS = 2;
export const MAX_FULL_WIDGET_SLOTS_LIMIT = 5;
/** Storage/sync caps enforced consistently in UI and server. */
export const MAX_WIDGET_INSTANCES = 24;
export const MAX_CUSTOM_WIDGET_DEFS = 32;
/** Z-index ceiling for full widgets so they never cover the minimal strip or modals. */
export const WIDGET_Z_BASE = 10;
export const WIDGET_Z_CEIL = 60;

export interface DeskWidgetInstance {
  id: string;
  type: DeskWidgetType;
  customDefId?: string;
  workspaceId: VirtualWorkspaceId;
  x: number;
  y: number;
  width: number;
  height: number;
  z: number;
  locked?: boolean;
  pinnedAcrossWorkspaces?: boolean;
  displayMode?: WidgetDisplayMode;
}

export const WIDGET_REGISTRY: WidgetCatalogEntry[] = [
  {
    type: "agent_pulse",
    title: "Trạng thái Agent",
    shortDesc: "Theo dõi nhanh bot đang chạy, bị chặn hoặc rảnh để mở tức thì.",
    group: "core",
    defaultWidth: 288,
    defaultHeight: 224,
    minWidth: 224,
    minHeight: 160,
  },
  {
    type: "priority_feed",
    title: "Việc khẩn & Gate",
    shortDesc: "Hiển thị mục ưu tiên cao nhất và duyệt/từ chối gate ngay trên bàn.",
    group: "core",
    defaultWidth: 304,
    defaultHeight: 240,
    minWidth: 240,
    minHeight: 168,
  },
  {
    type: "bulk_launcher",
    title: "Bulk Command Launcher",
    shortDesc: "Chạy lệnh hàng loạt cho nhiều AI agent, duyệt gate & xử lý task lỗi ngay trên bàn.",
    group: "core",
    defaultWidth: 320,
    defaultHeight: 296,
    minWidth: 256,
    minHeight: 208,
  },
  {
    type: "ba_dev_chat",
    title: "BA ↔ DEV Live (Firebase)",
    shortDesc: "Kênh hỏi đáp Blocker/Non-blocker & Decision Log thời gian thực ngay trên bàn.",
    group: "core",
    defaultWidth: 336,
    defaultHeight: 368,
    minWidth: 272,
    minHeight: 248,
  },
  {
    type: "kpi_sla",
    title: "Chỉ số KPI & SLA",
    shortDesc: "Đếm số bot chạy, task lỗi, gate chờ và cảnh báo SLA trực tiếp.",
    group: "addon",
    defaultWidth: 288,
    defaultHeight: 144,
    minWidth: 224,
    minHeight: 112,
  },
  {
    type: "clock_focus",
    title: "Đồng hồ & Pomodoro",
    shortDesc: "Đồng hồ trực tiếp kèm nút bắt đầu/tạm dừng phiên tập trung.",
    group: "addon",
    defaultWidth: 256,
    defaultHeight: 144,
    minWidth: 208,
    minHeight: 120,
  },
  {
    type: "todo_list",
    title: "Checklist hôm nay",
    shortDesc: "Thêm và đánh dấu việc cần làm đồng bộ trực tiếp với tài khoản.",
    group: "addon",
    defaultWidth: 272,
    defaultHeight: 240,
    minWidth: 208,
    minHeight: 160,
  },
  {
    type: "sticky_note",
    title: "Quick Notes (Markdown)",
    shortDesc: "Giấy ghi chú Markdown tùy chỉnh màu, cỡ chữ, xem trước & tự lưu cục bộ.",
    group: "addon",
    defaultWidth: 304,
    defaultHeight: 272,
    minWidth: 224,
    minHeight: 168,
  },
  {
    type: "quick_prompts",
    title: "Phím tắt lệnh mẫu",
    shortDesc: "Chèn nhanh lệnh cá nhân (hỗ trợ {bot}, {task}, {date}) vào màn chính.",
    group: "addon",
    defaultWidth: 272,
    defaultHeight: 192,
    minWidth: 208,
    minHeight: 128,
  },
  {
    type: "focus_audio",
    title: "Âm thanh tập trung",
    shortDesc: "Bật nhanh tiếng mưa, brown noise hoặc gió kèm thanh âm lượng.",
    group: "addon",
    defaultWidth: 256,
    defaultHeight: 144,
    minWidth: 208,
    minHeight: 120,
  },
  {
    type: "jira_mcp_sync",
    title: "Jira Sync (RAI MCP)",
    shortDesc: "Tự động lấy task Jira qua RAI MCP theo JQL, đẩy vào Ticket & giao thẳng cho AI.",
    group: "addon",
    defaultWidth: 320,
    defaultHeight: 288,
    minWidth: 256,
    minHeight: 200,
  },
];

const CUSTOM_KIND_SIZES: Record<CustomAddonKind, { w: number; h: number; minW: number; minH: number }> = {
  metric_card: { w: 256, h: 160, minW: 192, minH: 128 },
  link_board: { w: 272, h: 208, minW: 208, minH: 144 },
  embed_frame: { w: 400, h: 320, minW: 260, minH: 200 },
  checklist_custom: { w: 272, h: 240, minW: 208, minH: 160 },
};

const VALID_TYPES = new Set<DeskWidgetType>([...WIDGET_REGISTRY.map((w) => w.type), "custom_addon"]);

export function sanitizeSafeHttpUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const u = new URL(trimmed);
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
    return u.toString();
  } catch {
    return null;
  }
}

export function getWidgetMeta(type: DeskWidgetType, customDef?: CustomWidgetDefinition | null): WidgetCatalogEntry {
  if (type === "custom_addon") {
    const sz = CUSTOM_KIND_SIZES[customDef?.kind ?? "metric_card"];
    return {
      type: "custom_addon",
      title: customDef?.title || "Widget tùy chỉnh",
      shortDesc: customDef?.description || "Widget Add-on do bạn tự tạo.",
      group: "addon",
      defaultWidth: sz.w,
      defaultHeight: sz.h,
      minWidth: sz.minW,
      minHeight: sz.minH,
    };
  }
  return WIDGET_REGISTRY.find((w) => w.type === type) ?? WIDGET_REGISTRY[0];
}

function widgetStorageKey(userKey?: string | null): string {
  return `agentos.vr_desk.widgets.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

function customDefStorageKey(userKey?: string | null): string {
  return `agentos.vr_desk.custom_widgets.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

function maxFullSlotsStorageKey(userKey?: string | null): string {
  return `agentos.vr_desk.max_full_slots.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

export function clampMaxFullSlots(value: unknown): number {
  const num = typeof value === "number" ? Math.round(value) : MAX_FULL_WIDGET_SLOTS;
  if (!Number.isFinite(num)) return MAX_FULL_WIDGET_SLOTS;
  return Math.max(MIN_FULL_WIDGET_SLOTS, Math.min(MAX_FULL_WIDGET_SLOTS_LIMIT, num));
}

export function loadMaxFullSlots(userKey?: string | null): number {
  try {
    const raw = window.localStorage.getItem(maxFullSlotsStorageKey(userKey));
    if (!raw) return MAX_FULL_WIDGET_SLOTS;
    return clampMaxFullSlots(Number(raw));
  } catch {
    return MAX_FULL_WIDGET_SLOTS;
  }
}

export function saveMaxFullSlots(userKey: string | null | undefined, slots: number): void {
  try {
    window.localStorage.setItem(maxFullSlotsStorageKey(userKey), String(clampMaxFullSlots(slots)));
  } catch {
    /* ignore storage quota */
  }
}

export function sanitizeCustomWidgetDefs(raw: unknown): CustomWidgetDefinition[] {
  if (!Array.isArray(raw)) return [];
  const validKinds = new Set<CustomAddonKind>(["metric_card", "link_board", "embed_frame", "checklist_custom"]);
  const out: CustomWidgetDefinition[] = [];
  for (const item of raw.slice(0, MAX_CUSTOM_WIDGET_DEFS)) {
    if (!item || typeof item !== "object") continue;
    const d = item as Partial<CustomWidgetDefinition>;
    if (typeof d.id !== "string" || typeof d.title !== "string" || !d.kind || !validKinds.has(d.kind)) continue;
    const safeLinks = Array.isArray(d.links)
      ? d.links
          .map((l) => {
            if (!l || typeof l.label !== "string" || typeof l.url !== "string") return null;
            const url = sanitizeSafeHttpUrl(l.url);
            if (!url) return null;
            return { id: typeof l.id === "string" ? l.id : `lnk_${Math.random()}`, label: l.label.trim().slice(0, 40), url };
          })
          .filter((x): x is CustomLinkItem => Boolean(x))
      : undefined;
    const safeItems = Array.isArray(d.items)
      ? d.items
          .filter((it): it is CustomChecklistItem => Boolean(it && typeof it.id === "string" && typeof it.text === "string"))
          .map((it) => ({ id: it.id, text: it.text.slice(0, 120), done: Boolean(it.done) }))
      : undefined;
    out.push({
      id: d.id,
      kind: d.kind,
      title: d.title.trim().slice(0, 40) || "Widget riêng",
      description: typeof d.description === "string" ? d.description.slice(0, 120) : undefined,
      metricValue: typeof d.metricValue === "number" && Number.isFinite(d.metricValue) ? d.metricValue : 0,
      metricTarget: typeof d.metricTarget === "number" && Number.isFinite(d.metricTarget) ? d.metricTarget : undefined,
      metricUnit: typeof d.metricUnit === "string" ? d.metricUnit.slice(0, 16) : undefined,
      links: safeLinks,
      embedUrl: typeof d.embedUrl === "string" ? sanitizeSafeHttpUrl(d.embedUrl) ?? undefined : undefined,
      items: safeItems,
    });
  }
  return out;
}

export function loadCustomWidgetDefs(userKey?: string | null): CustomWidgetDefinition[] {
  try {
    const raw = window.localStorage.getItem(customDefStorageKey(userKey));
    if (!raw) return [];
    return sanitizeCustomWidgetDefs(JSON.parse(raw));
  } catch {
    return [];
  }
}

export function saveCustomWidgetDefs(userKey: string | null | undefined, defs: CustomWidgetDefinition[]): void {
  try {
    window.localStorage.setItem(customDefStorageKey(userKey), JSON.stringify(defs));
  } catch {
    /* ignore storage quota */
  }
}

export function sanitizeDeskWidgets(raw: unknown): DeskWidgetInstance[] {
  if (!Array.isArray(raw)) return [];
  const out: DeskWidgetInstance[] = [];
  for (const item of raw.slice(0, MAX_WIDGET_INSTANCES)) {
    if (!item || typeof item !== "object") continue;
    const w = item as Partial<DeskWidgetInstance>;
    if (
      typeof w.id !== "string" ||
      !w.type ||
      !VALID_TYPES.has(w.type) ||
      typeof w.x !== "number" ||
      typeof w.y !== "number" ||
      typeof w.width !== "number" ||
      typeof w.height !== "number" ||
      typeof w.z !== "number"
    ) {
      continue;
    }
    const workspaceId: VirtualWorkspaceId =
      w.workspaceId === "ws2" || w.workspaceId === "ws3" ? w.workspaceId : "ws1";
    out.push({
      id: w.id,
      type: w.type,
      customDefId: typeof w.customDefId === "string" ? w.customDefId : undefined,
      workspaceId,
      x: Math.round(w.x),
      y: Math.round(w.y),
      width: Math.round(w.width),
      height: Math.round(w.height),
      z: Math.round(w.z),
      locked: Boolean(w.locked),
      pinnedAcrossWorkspaces: Boolean(w.pinnedAcrossWorkspaces),
      displayMode: w.displayMode === "minimal" ? "minimal" : w.displayMode === "full" ? "full" : undefined,
    });
  }
  return out;
}

export function loadDeskWidgets(userKey?: string | null): DeskWidgetInstance[] {
  try {
    const raw = window.localStorage.getItem(widgetStorageKey(userKey));
    if (!raw) return [];
    return sanitizeDeskWidgets(JSON.parse(raw));
  } catch {
    return [];
  }
}

export function saveDeskWidgets(userKey: string | null | undefined, widgets: DeskWidgetInstance[]): void {
  try {
    window.localStorage.setItem(widgetStorageKey(userKey), JSON.stringify(widgets));
  } catch {
    /* ignore storage quota */
  }
}

export function getVisibleWidgets(widgets: DeskWidgetInstance[], workspaceId: VirtualWorkspaceId): DeskWidgetInstance[] {
  return widgets.filter((w) => w.workspaceId === workspaceId || w.pinnedAcrossWorkspaces);
}

/**
 * Splits visible workspace widgets into `full` (up to `maxFullSlots`) and `minimal`.
 * Widgets explicitly marked `"full"` take priority (highest z first); remaining slots
 * can be filled by legacy widgets without an explicit `displayMode`.
 */
export function partitionWorkspaceWidgets(
  widgets: DeskWidgetInstance[],
  workspaceId: VirtualWorkspaceId,
  maxFullSlots = MAX_FULL_WIDGET_SLOTS,
): {
  full: DeskWidgetInstance[];
  minimal: DeskWidgetInstance[];
  fullIds: Set<string>;
  maxFullSlots: number;
} {
  const visible = getVisibleWidgets(widgets, workspaceId);
  const fullCandidates = visible
    .filter((w) => w.displayMode !== "minimal")
    .sort((a, b) => {
      const aExp = a.displayMode === "full" ? 1 : 0;
      const bExp = b.displayMode === "full" ? 1 : 0;
      if (aExp !== bExp) return bExp - aExp;
      return b.z - a.z;
    });

  const fullIds = new Set<string>(fullCandidates.slice(0, Math.max(1, maxFullSlots)).map((w) => w.id));
  const full = visible.filter((w) => fullIds.has(w.id));
  const minimal = visible.filter((w) => !fullIds.has(w.id));
  return { full, minimal, fullIds, maxFullSlots: Math.max(1, maxFullSlots) };
}

export function minimizeWidget(widgets: DeskWidgetInstance[], id: string): DeskWidgetInstance[] {
  return widgets.map((w) => (w.id === id ? { ...w, displayMode: "minimal" } : w));
}

/**
 * Keeps widget z-order bounded inside [WIDGET_Z_BASE..WIDGET_Z_CEIL] so repeated
 * clicks can never raise a floating widget above the minimal strip or modals.
 */
export function normalizeWidgetZIndices(widgets: DeskWidgetInstance[], frontId?: string): DeskWidgetInstance[] {
  if (widgets.length === 0) return widgets;
  const maxZ = widgets.reduce((acc, w) => Math.max(acc, w.z), WIDGET_Z_BASE);
  if (!frontId && maxZ <= WIDGET_Z_CEIL) return widgets;
  const target = frontId ? widgets.find((w) => w.id === frontId) : undefined;
  if (frontId && (!target || (target.z === maxZ && maxZ <= WIDGET_Z_CEIL))) return widgets;

  if (maxZ + 1 <= WIDGET_Z_CEIL && frontId) {
    return widgets.map((w) => (w.id === frontId ? { ...w, z: maxZ + 1 } : w));
  }

  // Re-pack relative z order starting from WIDGET_Z_BASE + 1
  const ordered = [...widgets]
    .filter((w) => w.id !== frontId)
    .sort((a, b) => a.z - b.z);
  const zById = new Map<string, number>();
  ordered.forEach((w, idx) => {
    const clamped = Math.min(WIDGET_Z_CEIL - 1, WIDGET_Z_BASE + 1 + idx);
    zById.set(w.id, clamped);
  });
  if (frontId) {
    zById.set(frontId, Math.min(WIDGET_Z_CEIL, WIDGET_Z_BASE + 1 + ordered.length));
  }
  return widgets.map((w) => {
    const nextZ = zById.get(w.id);
    return nextZ !== undefined && nextZ !== w.z ? { ...w, z: nextZ } : w;
  });
}

export function promoteWidgetToFull(
  widgets: DeskWidgetInstance[],
  id: string,
  workspaceId: VirtualWorkspaceId,
  maxFullSlots = MAX_FULL_WIDGET_SLOTS,
): {
  widgets: DeskWidgetInstance[];
  swappedOutId: string | null;
  blockedByLocked: boolean;
} {
  const target = widgets.find((w) => w.id === id);
  if (!target) return { widgets, swappedOutId: null, blockedByLocked: false };

  const safeSlots = clampMaxFullSlots(maxFullSlots);
  const visible = getVisibleWidgets(widgets, workspaceId);
  const visibleIds = new Set(visible.map((w) => w.id));
  const { full, fullIds } = partitionWorkspaceWidgets(widgets, workspaceId, safeSlots);

  if (fullIds.has(id)) {
    const bumped = normalizeWidgetZIndices(
      widgets.map((w) => (w.id === id ? { ...w, displayMode: "full" as const } : w)),
      id,
    );
    return { widgets: bumped, swappedOutId: null, blockedByLocked: false };
  }

  let swappedOutId: string | null = null;
  if (full.length >= safeSlots) {
    const unlockedFull = full.filter((w) => !w.locked).sort((a, b) => a.z - b.z);
    if (unlockedFull.length === 0) {
      return { widgets, swappedOutId: null, blockedByLocked: true };
    }
    swappedOutId = unlockedFull[0].id;
  }

  // Only update displayMode for widgets visible in the active workspace so other
  // workspaces (ws2/ws3) keep their own Full/Minimal arrangement untouched.
  const updated = widgets.map((w) => {
    if (!visibleIds.has(w.id)) return w;
    if (w.id === id) return { ...w, displayMode: "full" as const };
    if (swappedOutId && w.id === swappedOutId) return { ...w, displayMode: "minimal" as const };
    return fullIds.has(w.id) ? { ...w, displayMode: "full" as const } : { ...w, displayMode: "minimal" as const };
  });

  return {
    widgets: normalizeWidgetZIndices(updated, id),
    swappedOutId,
    blockedByLocked: false,
  };
}

export function clampWidgetRect(
  widget: DeskWidgetInstance,
  stageWidth: number,
  stageHeight: number,
  customDef?: CustomWidgetDefinition | null,
): DeskWidgetInstance {
  const meta = getWidgetMeta(widget.type, customDef);
  const safeW = Math.max(320, stageWidth);
  const usableH = Math.max(300, stageHeight - 68);
  const minW = Math.min(meta.minWidth, safeW - 16);
  const minH = Math.min(meta.minHeight, usableH - 16);
  const width = Math.max(minW, Math.min(safeW - 16, widget.width));
  const height = Math.max(minH, Math.min(usableH - 16, widget.height));
  const x = Math.max(0, Math.min(Math.max(0, safeW - width), widget.x));
  const y = Math.max(0, Math.min(Math.max(0, usableH - 48), widget.y));
  return {
    ...widget,
    x: Math.round(x),
    y: Math.round(y),
    width: Math.round(width),
    height: Math.round(height),
  };
}

function computeOverlapArea(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
): number {
  const ox = Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x));
  const oy = Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));
  return ox * oy;
}

export function spawnDeskWidget(
  widgets: DeskWidgetInstance[],
  type: DeskWidgetType,
  workspaceId: VirtualWorkspaceId,
  stageWidth = 1360,
  stageHeight = 700,
  snapEnabled = true,
  customDef?: CustomWidgetDefinition | null,
  maxFullSlots = MAX_FULL_WIDGET_SLOTS,
): { widgets: DeskWidgetInstance[]; created: DeskWidgetInstance } {
  const meta = getWidgetMeta(type, customDef);
  const safeSlots = clampMaxFullSlots(maxFullSlots);
  const { full } = partitionWorkspaceWidgets(widgets, workspaceId, safeSlots);
  const initialMode: WidgetDisplayMode = full.length < safeSlots ? "full" : "minimal";

  const w = snapToGrid(meta.defaultWidth, snapEnabled, GRID_SNAP_PX);
  const h = snapToGrid(meta.defaultHeight, snapEnabled, GRID_SNAP_PX);
  const usableH = Math.max(300, stageHeight - 124);

  // Pick the least-overlapping edge slot so new full widgets avoid piling directly on top of existing ones.
  const rightX = Math.max(16, stageWidth - w - 24);
  const leftX = 24;
  const rowStep = Math.max(128, Math.min(h + 16, Math.floor(usableH / 2)));
  const candidates: Array<{ x: number; y: number }> = [
    { x: rightX, y: 24 },
    { x: rightX, y: Math.min(usableH - h, 24 + rowStep) },
    { x: leftX, y: 24 },
    { x: leftX, y: Math.min(usableH - h, 24 + rowStep) },
    { x: Math.max(16, rightX - w - 20), y: 24 },
    { x: leftX + w + 20, y: 24 },
  ];

  let best = candidates[0];
  let bestScore = Number.POSITIVE_INFINITY;
  for (const cand of candidates) {
    const sx = snapToGrid(cand.x, snapEnabled, GRID_SNAP_PX);
    const sy = snapToGrid(Math.max(16, cand.y), snapEnabled, GRID_SNAP_PX);
    const rect = { x: sx, y: sy, width: w, height: h };
    const overlap = full.reduce((sum, existing) => sum + computeOverlapArea(rect, existing), 0);
    if (overlap < bestScore) {
      bestScore = overlap;
      best = { x: sx, y: sy };
      if (overlap === 0) break;
    }
  }

  const created = clampWidgetRect(
    {
      id: `wdg_${Date.now()}_${Math.floor(Math.random() * 999)}`,
      type,
      customDefId: customDef?.id,
      workspaceId,
      x: best.x,
      y: best.y,
      width: w,
      height: h,
      z: WIDGET_Z_BASE + 1,
      locked: false,
      pinnedAcrossWorkspaces: false,
      displayMode: initialMode,
    },
    stageWidth,
    stageHeight,
    customDef,
  );

  return {
    widgets: normalizeWidgetZIndices([...widgets, created], created.id),
    created,
  };
}
