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

/** Storage/sync cap enforced consistently in UI and server. */
export const MAX_CUSTOM_WIDGET_DEFS = 32;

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
