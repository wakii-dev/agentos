import type { VirtualWorkspaceId } from "./vrMultiScreen";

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

export type DeskWidgetType =
  | "agent_pulse"
  | "priority_feed"
  | "kpi_sla"
  | "clock_focus"
  | "todo_list"
  | "sticky_note"
  | "quick_prompts"
  | "bulk_launcher"
  | "jira_mcp_sync"
  | "ba_dev_chat"
  | "focus_audio"
  | "custom_addon";

export interface DeskWidgetInstance {
  id: string;
  type: DeskWidgetType;
  workspaceId: VirtualWorkspaceId;
  x: number;
  y: number;
  width: number;
  height: number;
  z: number;
  displayMode?: "full" | "minimal";
  customDefId?: string;
  locked?: boolean;
  pinnedAcrossWorkspaces?: boolean;
}

export interface WidgetRegistryEntry {
  type: DeskWidgetType;
  title: string;
  group: "core" | "addon";
  shortDesc: string;
  defaultWidth: number;
  defaultHeight: number;
  minWidth: number;
  minHeight: number;
}

export const MAX_FULL_WIDGET_SLOTS = 3;
export const MAX_WIDGET_INSTANCES = 24;
export const MAX_CUSTOM_WIDGET_DEFS = 32;

export const WIDGET_REGISTRY: WidgetRegistryEntry[] = [
  {
    type: "agent_pulse",
    title: "Nhịp Agent",
    group: "core",
    shortDesc: "Theo dõi trạng thái hoạt động và agent đang bị chặn.",
    defaultWidth: 280,
    defaultHeight: 180,
    minWidth: 220,
    minHeight: 120,
  },
  {
    type: "priority_feed",
    title: "Ưu tiên khẩn",
    group: "core",
    shortDesc: "Luồng cảnh báo SLA, Gate và ticket leo thang.",
    defaultWidth: 320,
    defaultHeight: 240,
    minWidth: 240,
    minHeight: 150,
  },
  {
    type: "kpi_sla",
    title: "KPI & SLA",
    group: "core",
    shortDesc: "Chỉ số Gate chờ duyệt và task hoàn thành.",
    defaultWidth: 288,
    defaultHeight: 144,
    minWidth: 200,
    minHeight: 110,
  },
  {
    type: "clock_focus",
    title: "Đồng hồ & Pomodoro",
    group: "core",
    shortDesc: "Đếm ngược thời gian tập trung và giờ hệ thống.",
    defaultWidth: 256,
    defaultHeight: 144,
    minWidth: 180,
    minHeight: 110,
  },
  {
    type: "todo_list",
    title: "Việc cá nhân",
    group: "core",
    shortDesc: "Đầu việc checklist cần làm nhanh trong ca trực.",
    defaultWidth: 272,
    defaultHeight: 240,
    minWidth: 200,
    minHeight: 150,
  },
  {
    type: "sticky_note",
    title: "Sticky Note",
    group: "addon",
    shortDesc: "Ghi chú màu Markdown dán trên không gian làm việc.",
    defaultWidth: 256,
    defaultHeight: 208,
    minWidth: 180,
    minHeight: 140,
  },
  {
    type: "quick_prompts",
    title: "Lệnh mẫu nhanh",
    group: "addon",
    shortDesc: "Thư viện mẫu prompt gửi lệnh tức thì tới các bot.",
    defaultWidth: 280,
    defaultHeight: 220,
    minWidth: 200,
    minHeight: 140,
  },
  {
    type: "bulk_launcher",
    title: "Chạy lệnh loạt",
    group: "addon",
    shortDesc: "Kích hoạt xử lý nhiều tác vụ và duyệt hàng loạt.",
    defaultWidth: 300,
    defaultHeight: 200,
    minWidth: 220,
    minHeight: 140,
  },
  {
    type: "jira_mcp_sync",
    title: "Đồng bộ Jira MCP",
    group: "addon",
    shortDesc: "Liên kết issue Jira và đồng bộ trạng thái trực tiếp.",
    defaultWidth: 300,
    defaultHeight: 220,
    minWidth: 220,
    minHeight: 150,
  },
  {
    type: "ba_dev_chat",
    title: "BA & Dev Chat",
    group: "addon",
    shortDesc: "Kênh trao đổi nghiệp vụ nhanh giữa BA và Developer.",
    defaultWidth: 320,
    defaultHeight: 260,
    minWidth: 240,
    minHeight: 160,
  },
  {
    type: "focus_audio",
    title: "Âm thanh tập trung",
    group: "addon",
    shortDesc: "Âm thanh nền trắng (mưa, gió) khử ồn khi làm việc.",
    defaultWidth: 260,
    defaultHeight: 150,
    minWidth: 180,
    minHeight: 110,
  },
];

export function getWidgetMeta(
  type: DeskWidgetType,
  customDef?: CustomWidgetDefinition | null,
): WidgetRegistryEntry {
  if (type === "custom_addon") {
    return {
      type: "custom_addon",
      title: customDef?.title || "Widget riêng",
      group: "addon",
      shortDesc: customDef?.description || "Widget tùy biến người dùng định nghĩa.",
      defaultWidth: 280,
      defaultHeight: 180,
      minWidth: 180,
      minHeight: 110,
    };
  }
  const found = WIDGET_REGISTRY.find((e) => e.type === type);
  if (found) return found;
  return {
    type,
    title: "Widget",
    group: "addon",
    shortDesc: "",
    defaultWidth: 260,
    defaultHeight: 180,
    minWidth: 180,
    minHeight: 110,
  };
}

export function partitionWorkspaceWidgets(
  widgets: DeskWidgetInstance[],
  workspaceId: VirtualWorkspaceId,
  maxFullSlotsProp: number = MAX_FULL_WIDGET_SLOTS,
): {
  full: DeskWidgetInstance[];
  minimal: DeskWidgetInstance[];
  fullIds: Set<string>;
  maxFullSlots: number;
} {
  const maxFullSlots = Math.max(1, maxFullSlotsProp);
  const forWorkspace = widgets.filter((w) => w.workspaceId === workspaceId || w.pinnedAcrossWorkspaces);
  const full: DeskWidgetInstance[] = [];
  const minimal: DeskWidgetInstance[] = [];
  const fullIds = new Set<string>();

  for (const w of forWorkspace) {
    if (w.displayMode === "minimal") {
      minimal.push(w);
    } else if (full.length < maxFullSlots) {
      full.push(w);
      fullIds.add(w.id);
    } else {
      minimal.push(w);
    }
  }

  return { full, minimal, fullIds, maxFullSlots };
}

export function clampWidgetRect<T extends { x: number; y: number; width: number; height: number; type: DeskWidgetType }>(
  rect: T,
  stageW: number,
  stageH: number,
  customDef?: CustomWidgetDefinition | null,
): T {
  const meta = getWidgetMeta(rect.type, customDef);
  const minW = meta.minWidth;
  const minH = meta.minHeight;
  const safeW = Math.max(320, stageW);
  const safeH = Math.max(240, stageH);
  const width = Math.max(minW, Math.min(safeW, Math.round(rect.width)));
  const height = Math.max(minH, Math.min(safeH, Math.round(rect.height)));
  const x = Math.max(0, Math.min(Math.max(0, safeW - width), Math.round(rect.x)));
  const y = Math.max(0, Math.min(Math.max(0, safeH - 80), Math.round(rect.y)));
  return {
    ...rect,
    x,
    y,
    width,
    height,
  };
}

export function normalizeWidgetZIndices(
  widgets: DeskWidgetInstance[],
  activeId?: string,
): DeskWidgetInstance[] {
  const baseZ = 10;
  const sorted = [...widgets].sort((a, b) => (a.z ?? 0) - (b.z ?? 0));
  if (activeId) {
    const activeIdx = sorted.findIndex((w) => w.id === activeId);
    if (activeIdx !== -1) {
      const [item] = sorted.splice(activeIdx, 1);
      sorted.push(item);
    }
  }
  return sorted.map((w, index) => ({
    ...w,
    z: baseZ + index,
  }));
}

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

function customDefStorageKey(userKey?: string | null): string {
  return `agentos.vr_desk.custom_widgets.v1.${(userKey || "anon").trim().toLowerCase()}`;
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
