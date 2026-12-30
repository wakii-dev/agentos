import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";

export type BulkTargetPreset = "all" | "working" | "attention" | "idle" | "chat";

export type BulkLauncherMode = "chat" | "task";

export interface BulkLauncherPosition {
  x: number;
  y: number;
}

export interface BulkCountsSummary {
  failedTasks: BotTask[];
  queuedTasks: BotTask[];
  pendingGates: PendingGate[];
  workingBots: BotBubble[];
  attentionBots: BotBubble[];
  idleBots: BotBubble[];
  chatBots: BotBubble[];
  actionableTotal: number;
}

export interface BulkRunResultItem {
  id: string;
  label: string;
  ok: boolean;
  error?: string;
}

export interface BulkRunSummary {
  actionLabel: string;
  timestamp: string;
  total: number;
  succeeded: number;
  failed: number;
  items: BulkRunResultItem[];
}

export const DEFAULT_LAUNCHER_OFFSET = { right: 20, bottom: 78 };

function launcherPosKey(userKey?: string | null): string {
  return `agentos.vr_desk.bulk_launcher_pos.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

export function loadLauncherPosition(userKey?: string | null): BulkLauncherPosition | null {
  try {
    const raw = window.localStorage.getItem(launcherPosKey(userKey));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<BulkLauncherPosition>;
    if (typeof parsed?.x !== "number" || typeof parsed?.y !== "number") return null;
    if (!Number.isFinite(parsed.x) || !Number.isFinite(parsed.y)) return null;
    return { x: Math.round(parsed.x), y: Math.round(parsed.y) };
  } catch {
    return null;
  }
}

export function saveLauncherPosition(userKey: string | null | undefined, pos: BulkLauncherPosition | null): void {
  try {
    const key = launcherPosKey(userKey);
    if (!pos) {
      window.localStorage.removeItem(key);
      return;
    }
    window.localStorage.setItem(key, JSON.stringify({ x: Math.round(pos.x), y: Math.round(pos.y) }));
  } catch {
    /* ignore storage quota */
  }
}

export function clampLauncherPosition(
  pos: BulkLauncherPosition,
  stageWidth: number,
  stageHeight: number,
  panelWidth: number,
  panelHeight: number,
): BulkLauncherPosition {
  const pad = 12;
  const maxX = Math.max(pad, stageWidth - panelWidth - pad);
  const maxY = Math.max(52, stageHeight - panelHeight - 16);
  return {
    x: Math.round(Math.max(pad, Math.min(maxX, pos.x))),
    y: Math.round(Math.max(52, Math.min(maxY, pos.y))),
  };
}

export function filterBotsByPreset(bots: BotBubble[], preset: BulkTargetPreset): BotBubble[] {
  switch (preset) {
    case "working":
      return bots.filter((b) => b.status === "working");
    case "attention":
      return bots.filter((b) => b.status === "blocked" || b.status === "waiting");
    case "idle":
      return bots.filter((b) => b.status === "idle" || b.status === "done");
    case "chat":
      return bots.filter((b) => b.kind === "chat");
    case "all":
    default:
      return bots;
  }
}

export function summarizeBulkCounts(
  companyTasks: BotTask[],
  gates: PendingGate[],
  bots: BotBubble[],
): BulkCountsSummary {
  const failedTasks = companyTasks.filter((t) => normalizeDeskTaskBucket(t.status) === "failed");
  const queuedTasks = companyTasks.filter((t) => normalizeDeskTaskBucket(t.status) === "queued");
  const workingBots = bots.filter((b) => b.status === "working");
  const attentionBots = bots.filter((b) => b.status === "blocked" || b.status === "waiting");
  const idleBots = bots.filter((b) => b.status === "idle" || b.status === "done");
  const chatBots = bots.filter((b) => b.kind === "chat");
  return {
    failedTasks,
    queuedTasks,
    pendingGates: gates,
    workingBots,
    attentionBots,
    idleBots,
    chatBots,
    actionableTotal: failedTasks.length + queuedTasks.length + gates.length,
  };
}

export async function executeBulkTargets<T>(
  actionLabel: string,
  targets: T[],
  getMeta: (item: T) => { id: string; label: string },
  worker: (item: T) => Promise<void>,
): Promise<BulkRunSummary> {
  const items: BulkRunResultItem[] = await Promise.all(
    targets.map(async (target) => {
      const meta = getMeta(target);
      try {
        await worker(target);
        return { id: meta.id, label: meta.label, ok: true };
      } catch (err: unknown) {
        return {
          id: meta.id,
          label: meta.label,
          ok: false,
          error: err instanceof Error ? err.message : String(err),
        };
      }
    }),
  );

  const succeeded = items.filter((r) => r.ok).length;
  const failed = items.length - succeeded;
  const now = new Date();
  const timestamp = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}:${String(now.getSeconds()).padStart(2, "0")}`;

  return {
    actionLabel,
    timestamp,
    total: items.length,
    succeeded,
    failed,
    items,
  };
}
