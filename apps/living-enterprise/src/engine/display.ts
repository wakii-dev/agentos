/**
 * What is on screen. Owner (2026-11-07): "bình thường nhìn các DW làm việc thôi, hiển thị nhiều bị
 * loạn, có option cần hiển thị thông tin gì". Calm by default: the office and the people at work;
 * details only on hover or when the visitor asks for them. ONE type read by the scene (names, team
 * banners, work flow, badges) and the shell (KPI strip, team strip, timeline, HUD), so a toggle
 * means the same thing everywhere. The choice is kept in localStorage (`DISPLAY_KEY`).
 */
import { defineMessages, type Message } from "@/i18n";

export interface DisplayOptions {
  /** Name tags over heads: "hover" = only for the worker under the pointer, selected or followed. */
  names: "off" | "hover" | "always";
  /** The role icon on a digital worker's uniform: on the shoulder patch and the staff badge (figureShaderBadge.ts). */
  emblems: boolean;
  /** Team banners and pod floor markers. */
  teams: boolean;
  /** Work packets, routes and handoff bubbles between colleagues. */
  workFlow: boolean;
  /** Headline KPI strip. */
  kpis: boolean;
  /** Team strip and legend under the KPIs. */
  teamStrip: boolean;
  /** Mission timeline bar at the bottom. */
  timeline: boolean;
  /** Mission HUD (cost, beat, caption). */
  missionHud: boolean;
}

export type DisplayPreset = "watch" | "lead" | "detail";
export const DISPLAY_PRESET_IDS: readonly DisplayPreset[] = ["watch", "lead", "detail"];

export const DISPLAY_PRESETS: Record<DisplayPreset, DisplayOptions> = {
  /** Just watch the workforce: no strips, names on hover. */
  watch: { names: "hover", emblems: true, teams: false, workFlow: true, kpis: false, teamStrip: false, timeline: false, missionHud: false },
  /** The executive's view: headline numbers, teams and the mission. */
  lead: { names: "hover", emblems: true, teams: true, workFlow: true, kpis: true, teamStrip: true, timeline: true, missionHud: true },
  /** Everything. */
  detail: { names: "always", emblems: true, teams: true, workFlow: true, kpis: true, teamStrip: true, timeline: true, missionHud: true },
};

export const DISPLAY_PRESET_LABEL = defineMessages({
  watch: { vi: "Ngắm văn phòng", en: "Just watch" },
  lead: { vi: "Điều hành", en: "Lead" },
  detail: { vi: "Đầy đủ thông tin", en: "Full detail" },
});

export const DISPLAY_PRESET_HINT = defineMessages({
  watch: { vi: "Chỉ văn phòng và mọi người đang làm việc", en: "Only the office and people at work" },
  lead: { vi: "Chỉ số, các nhóm và nhiệm vụ đang chạy", en: "Headline numbers, teams and the mission" },
  detail: { vi: "Mọi lớp thông tin, bảng tên luôn hiện", en: "Every layer, name tags always on" },
});

export type DisplayToggle = Exclude<keyof DisplayOptions, "names">;
export const DISPLAY_TOGGLES: readonly DisplayToggle[] = ["emblems", "teams", "workFlow", "kpis", "teamStrip", "timeline", "missionHud"];
export const NAME_MODES: readonly DisplayOptions["names"][] = ["off", "hover", "always"];

export const DISPLAY_LAYER_LABEL: Record<keyof DisplayOptions, Message> = defineMessages({
  names: { vi: "Bảng tên", en: "Name tags" },
  emblems: { vi: "Biểu tượng nhân viên số", en: "Digital worker emblems" },
  teams: { vi: "Biển tên nhóm", en: "Team banners" },
  workFlow: { vi: "Luồng công việc", en: "Work flow" },
  kpis: { vi: "Chỉ số chính", en: "Headline numbers" },
  teamStrip: { vi: "Dải các nhóm", en: "Team strip" },
  timeline: { vi: "Dòng thời gian", en: "Timeline" },
  missionHud: { vi: "Bảng nhiệm vụ", en: "Mission card" },
});

export const NAME_MODE_LABEL: Record<DisplayOptions["names"], Message> = defineMessages({
  off: { vi: "Tắt", en: "Off" },
  hover: { vi: "Khi rê chuột", en: "On hover" },
  always: { vi: "Luôn hiện", en: "Always" },
});

/** The preset a set of options is exactly, else "custom" (a toggle that lands back on a preset names it). */
export function presetOf(d: DisplayOptions): DisplayPreset | "custom" {
  for (const id of DISPLAY_PRESET_IDS) {
    const p = DISPLAY_PRESETS[id];
    if (p.names === d.names && DISPLAY_TOGGLES.every((k) => p[k] === d[k])) return id;
  }
  return "custom";
}

/** localStorage key of the visitor's display choice. */
export const DISPLAY_KEY = "living-enterprise.display";

export interface StoredDisplay { display: DisplayOptions; preset: DisplayPreset | "custom" }

const isPreset = (v: unknown): v is DisplayPreset => typeof v === "string" && (DISPLAY_PRESET_IDS as readonly string[]).includes(v);

/**
 * Reads a stored choice; anything malformed falls back to the calm default, field by field, so a
 * stale or hand-edited entry can never leave a layer in an undefined state.
 */
export function parseStoredDisplay(raw: string | null): StoredDisplay {
  const fallback: StoredDisplay = { display: DISPLAY_PRESETS.watch, preset: "watch" };
  if (!raw) return fallback;
  let v: unknown;
  try { v = JSON.parse(raw); } catch { return fallback; }
  if (!v || typeof v !== "object") return fallback;
  const o = v as { preset?: unknown; display?: unknown };
  if (isPreset(o.preset)) return { display: DISPLAY_PRESETS[o.preset], preset: o.preset };
  if (o.preset !== "custom" || !o.display || typeof o.display !== "object") return fallback;
  const d = o.display as Record<string, unknown>;
  const base = DISPLAY_PRESETS.watch;
  const names = NAME_MODES.includes(d.names as DisplayOptions["names"]) ? (d.names as DisplayOptions["names"]) : base.names;
  const out: DisplayOptions = { ...base, names };
  for (const k of DISPLAY_TOGGLES) out[k] = typeof d[k] === "boolean" ? (d[k] as boolean) : base[k];
  return { display: out, preset: "custom" };
}

export function serializeDisplay(s: StoredDisplay): string {
  return JSON.stringify(s.preset === "custom" ? s : { preset: s.preset });
}

export function loadDisplay(): StoredDisplay {
  try {
    return parseStoredDisplay(typeof localStorage === "undefined" ? null : localStorage.getItem(DISPLAY_KEY));
  } catch {
    return parseStoredDisplay(null);
  }
}

export function saveDisplay(s: StoredDisplay): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(DISPLAY_KEY, serializeDisplay(s));
  } catch (err) {
    // Private mode or a full quota: the choice still applies for this visit.
    console.warn("display: could not persist the display choice", err);
  }
}

/** The shell's optional layers. */
export type ShellLayer = "kpis" | "teamStrip" | "timeline" | "missionHud";

export interface LayerContext {
  /**
   * The executive gave a mission from the command bar and it is still on: briefing … running, or
   * done while its Value Reveal is on the stage. Dismissing the reveal ends it.
   */
  commissionActive: boolean;
  /** Presentation Mode tells the story with the executive's layers. */
  presenting: boolean;
}

/** The commission context from its phase and whether the reveal is up. */
export function commissionLifts(phase: string, revealOpen: boolean): boolean {
  if (phase === "idle") return false;
  return phase !== "done" || revealOpen;
}

/**
 * Whether a shell layer shows. A mission the executive gives lifts the timeline and the mission card
 * even in "watch", until its Value Reveal is dismissed; the show uses at least the "lead" layers.
 */
export function layerVisible(d: DisplayOptions, layer: ShellLayer, ctx: LayerContext): boolean {
  if (d[layer]) return true;
  if (ctx.presenting) return DISPLAY_PRESETS.lead[layer];
  return (layer === "timeline" || layer === "missionHud") && ctx.commissionActive;
}
