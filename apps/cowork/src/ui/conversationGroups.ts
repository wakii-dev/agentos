/**
 * Pure helpers for the conversation sidebar (spec cowork-chat-sessions R-6):
 * time groups, the open/collapsed default, and the title rule. No rendering.
 */
import type { CoworkConversationBrief } from "../conversationsTransport";

export type ConversationGroupKey = "today" | "week" | "older";

export const GROUP_LABEL: Readonly<Record<ConversationGroupKey, string>> = {
  today: "Hôm nay",
  week: "7 ngày qua",
  older: "Cũ hơn",
};

export interface ConversationGroup {
  readonly key: ConversationGroupKey;
  readonly label: string;
  readonly items: readonly CoworkConversationBrief[];
}

const DAY_MS = 24 * 60 * 60 * 1000;

/** Which group a `last_turn_at` falls in, by the reader's local calendar day. */
export function groupOf(iso: string, now: Date = new Date()): ConversationGroupKey {
  const at = Date.parse(iso);
  if (Number.isNaN(at)) return "older";
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (at >= startOfToday) return "today";
  if (at >= startOfToday - 7 * DAY_MS) return "week";
  return "older";
}

/** Groups the list (already newest first from the server); empty groups are left out. */
export function groupConversations(
  items: readonly CoworkConversationBrief[],
  now: Date = new Date(),
): ConversationGroup[] {
  const buckets: Record<ConversationGroupKey, CoworkConversationBrief[]> = { today: [], week: [], older: [] };
  for (const item of items) buckets[groupOf(item.last_turn_at, now)].push(item);
  return (Object.keys(buckets) as ConversationGroupKey[])
    .filter((key) => buckets[key].length > 0)
    .map((key) => ({ key, label: GROUP_LABEL[key], items: buckets[key] }));
}

/** OQ-1 (B, 2026-10-25): open by default on a window at least this wide, collapsed below. */
export const SIDEBAR_WIDE_PX = 1280;
/** The person's own choice on this device (localStorage; a per-viewer convenience). */
export const SIDEBAR_OPEN_KEY = "cowork.sidebar.open";

/** Below this the list, the chat and the side column do not fit beside each other (#3306). */
export const SIDEBAR_FITS = 1140;

export function readSidebarOpen(width: number): boolean {
  if (width < SIDEBAR_FITS) return false;
  try {
    const saved = localStorage.getItem(SIDEBAR_OPEN_KEY);
    if (saved === "1") return true;
    if (saved === "0") return false;
  } catch {
    /* storage unavailable (private mode) — fall back to the width default */
  }
  return width >= SIDEBAR_WIDE_PX;
}

export function writeSidebarOpen(open: boolean): void {
  try {
    localStorage.setItem(SIDEBAR_OPEN_KEY, open ? "1" : "0");
  } catch {
    /* storage unavailable — the choice just isn't remembered */
  }
}

/** Same rule as the server (`PATCH` title): whitespace collapsed, 1..120 characters. */
export const TITLE_MAX = 120;

export function normalizeTitle(raw: string): string | null {
  const title = raw.replace(/\s+/g, " ").trim();
  return title.length >= 1 && title.length <= TITLE_MAX ? title : null;
}
