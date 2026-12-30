export type StickyPadColor = "amber" | "slate" | "emerald" | "sky" | "rose" | "violet";
export type StickyPadFontSize = "sm" | "md" | "lg";
export type StickyPadViewMode = "edit" | "split" | "preview";

export interface StickyPadState {
  title: string;
  content: string;
  color: StickyPadColor;
  fontSize: StickyPadFontSize;
  viewMode: StickyPadViewMode;
  updatedAt: string;
}

export interface StickyPadTheme {
  id: StickyPadColor;
  label: string;
  surface: string;
  border: string;
  headerBg: string;
  dotClass: string;
  swatchClass: string;
  accentTextClass: string;
}

export const STICKY_PAD_THEMES: Record<StickyPadColor, StickyPadTheme> = {
  amber: {
    id: "amber",
    label: "Amber",
    surface: "rgba(38, 28, 12, 0.91)",
    border: "rgba(251, 191, 36, 0.34)",
    headerBg: "rgba(251, 191, 36, 0.08)",
    dotClass: "bg-amber-300",
    swatchClass: "bg-amber-400",
    accentTextClass: "text-amber-200",
  },
  slate: {
    id: "slate",
    label: "Slate",
    surface: "rgba(11, 18, 34, 0.92)",
    border: "rgba(148, 163, 184, 0.24)",
    headerBg: "rgba(255, 255, 255, 0.03)",
    dotClass: "bg-slate-300",
    swatchClass: "bg-slate-400",
    accentTextClass: "text-slate-200",
  },
  emerald: {
    id: "emerald",
    label: "Emerald",
    surface: "rgba(9, 31, 24, 0.91)",
    border: "rgba(52, 211, 153, 0.32)",
    headerBg: "rgba(52, 211, 153, 0.08)",
    dotClass: "bg-emerald-300",
    swatchClass: "bg-emerald-400",
    accentTextClass: "text-emerald-200",
  },
  sky: {
    id: "sky",
    label: "Sky",
    surface: "rgba(10, 27, 44, 0.91)",
    border: "rgba(56, 189, 248, 0.32)",
    headerBg: "rgba(56, 189, 248, 0.08)",
    dotClass: "bg-sky-300",
    swatchClass: "bg-sky-400",
    accentTextClass: "text-sky-200",
  },
  rose: {
    id: "rose",
    label: "Rose",
    surface: "rgba(38, 14, 24, 0.91)",
    border: "rgba(251, 113, 133, 0.32)",
    headerBg: "rgba(251, 113, 133, 0.08)",
    dotClass: "bg-rose-300",
    swatchClass: "bg-rose-400",
    accentTextClass: "text-rose-200",
  },
  violet: {
    id: "violet",
    label: "Violet",
    surface: "rgba(26, 16, 42, 0.91)",
    border: "rgba(167, 139, 250, 0.32)",
    headerBg: "rgba(167, 139, 250, 0.08)",
    dotClass: "bg-violet-300",
    swatchClass: "bg-violet-400",
    accentTextClass: "text-violet-200",
  },
};

export const STICKY_PAD_COLOR_LIST: StickyPadTheme[] = [
  STICKY_PAD_THEMES.amber,
  STICKY_PAD_THEMES.sky,
  STICKY_PAD_THEMES.emerald,
  STICKY_PAD_THEMES.rose,
  STICKY_PAD_THEMES.violet,
  STICKY_PAD_THEMES.slate,
];

const VALID_COLORS = new Set<StickyPadColor>(["amber", "slate", "emerald", "sky", "rose", "violet"]);
const VALID_FONT_SIZES = new Set<StickyPadFontSize>(["sm", "md", "lg"]);
const VALID_VIEW_MODES = new Set<StickyPadViewMode>(["edit", "split", "preview"]);
const MAX_PAD_CONTENT_LENGTH = 50000;

export function stickyPadsStorageKey(userKey?: string | null): string {
  return `agentos.vr_desk.sticky_pads.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

export function createDefaultStickyPad(fallbackContent = ""): StickyPadState {
  return {
    title: "Quick Notes",
    content: fallbackContent,
    color: "amber",
    fontSize: "sm",
    viewMode: "edit",
    updatedAt: "",
  };
}

export function sanitizeStickyPadState(raw: unknown): StickyPadState | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Partial<StickyPadState>;
  const color: StickyPadColor = r.color && VALID_COLORS.has(r.color) ? r.color : "amber";
  const fontSize: StickyPadFontSize = r.fontSize && VALID_FONT_SIZES.has(r.fontSize) ? r.fontSize : "sm";
  const viewMode: StickyPadViewMode = r.viewMode && VALID_VIEW_MODES.has(r.viewMode) ? r.viewMode : "edit";
  return {
    title: typeof r.title === "string" && r.title.trim() ? r.title.trim().slice(0, 40) : "Quick Notes",
    content: typeof r.content === "string" ? r.content.slice(0, MAX_PAD_CONTENT_LENGTH) : "",
    color,
    fontSize,
    viewMode,
    updatedAt: typeof r.updatedAt === "string" ? r.updatedAt : "",
  };
}

export function loadStickyPads(userKey?: string | null): Record<string, StickyPadState> {
  try {
    const raw = window.localStorage.getItem(stickyPadsStorageKey(userKey));
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Record<string, StickyPadState> = {};
    for (const [id, entry] of Object.entries(parsed as Record<string, unknown>)) {
      const clean = sanitizeStickyPadState(entry);
      if (clean) out[id] = clean;
    }
    return out;
  } catch {
    return {};
  }
}

export function saveStickyPads(userKey: string | null | undefined, pads: Record<string, StickyPadState>): void {
  try {
    window.localStorage.setItem(stickyPadsStorageKey(userKey), JSON.stringify(pads));
  } catch {
    /* ignore storage quota */
  }
}

export function saveStickyPadEntry(
  userKey: string | null | undefined,
  widgetId: string,
  state: StickyPadState,
): Record<string, StickyPadState> {
  const current = loadStickyPads(userKey);
  const next = {
    ...current,
    [widgetId]: {
      ...state,
      content: state.content.slice(0, MAX_PAD_CONTENT_LENGTH),
    },
  };
  saveStickyPads(userKey, next);
  return next;
}

export function removeStickyPadEntry(userKey: string | null | undefined, widgetId: string): void {
  const current = loadStickyPads(userKey);
  if (!(widgetId in current)) return;
  const next = { ...current };
  delete next[widgetId];
  saveStickyPads(userKey, next);
}

export function summarizeStickyPadMarkdown(content: string, maxLen = 18): string {
  const lines = content.split("\n");
  for (const rawLine of lines) {
    const cleaned = rawLine
      .trim()
      .replace(/^#{1,6}\s+/, "")
      .replace(/^[-*+]\s+\[[ xX]\]\s+/, "")
      .replace(/^[-*+]\s+/, "")
      .replace(/^\d+\.\s+/, "")
      .replace(/^>\s+/, "")
      .replace(/[`*_~]/g, "")
      .trim();
    if (cleaned) {
      return cleaned.length > maxLen ? `${cleaned.slice(0, maxLen)}…` : cleaned;
    }
  }
  return "Trống";
}

export function countWordsAndChars(content: string): { words: number; chars: number } {
  const trimmed = content.trim();
  return {
    words: trimmed ? trimmed.split(/\s+/).length : 0,
    chars: content.length,
  };
}

export function toggleMarkdownCheckboxAtLine(content: string, lineIndex: number): string {
  const lines = content.split("\n");
  if (lineIndex < 0 || lineIndex >= lines.length) return content;
  const line = lines[lineIndex];
  if (/^(\s*[-*+]\s+)\[ \](\s.*|$)/.test(line)) {
    lines[lineIndex] = line.replace(/^(\s*[-*+]\s+)\[ \]/, "$1[x]");
  } else if (/^(\s*[-*+]\s+)\[[xX]\](\s.*|$)/.test(line)) {
    lines[lineIndex] = line.replace(/^(\s*[-*+]\s+)\[[xX]\]/, "$1[ ]");
  }
  return lines.join("\n");
}

export type MarkdownFormatAction = "bold" | "italic" | "heading" | "bullet" | "todo" | "code";

export function applyMarkdownSnippet(
  content: string,
  selectionStart: number,
  selectionEnd: number,
  action: MarkdownFormatAction,
): { value: string; cursorStart: number; cursorEnd: number } {
  const start = Math.max(0, Math.min(content.length, selectionStart));
  const end = Math.max(start, Math.min(content.length, selectionEnd));
  const selected = content.slice(start, end);
  const before = content.slice(0, start);
  const after = content.slice(end);

  const wrap = (left: string, right: string, placeholder: string) => {
    const inner = selected || placeholder;
    const value = `${before}${left}${inner}${right}${after}`;
    return {
      value,
      cursorStart: start + left.length,
      cursorEnd: start + left.length + inner.length,
    };
  };

  const prefixLine = (prefix: string) => {
    const lineStart = before.lastIndexOf("\n") + 1;
    const value = `${content.slice(0, lineStart)}${prefix}${content.slice(lineStart)}`;
    const shift = prefix.length;
    return { value, cursorStart: start + shift, cursorEnd: end + shift };
  };

  switch (action) {
    case "bold":
      return wrap("**", "**", "bold");
    case "italic":
      return wrap("*", "*", "italic");
    case "code":
      return selected.includes("\n")
        ? wrap("```\n", "\n```", "code")
        : wrap("`", "`", "code");
    case "heading":
      return prefixLine("## ");
    case "bullet":
      return prefixLine("- ");
    case "todo":
      return prefixLine("- [ ] ");
  }
}

export function formatSavedTime(iso: string): string {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}
