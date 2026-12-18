/**
 * "Một việc = một khối" (spec cowork-chat-sessions R-2): which chat cards belong
 * to the same task, and where that task's block stands in the feed.
 *
 * Pure data → data, no rendering: the cards stay the typed contract cards and are
 * drawn by their existing views (`CardView`); this only GROUPS them.
 *
 * Group key: the run when there is one (`run_id` of a status / result / recovery),
 * otherwise the assistant turn that produced the task's first card. A later turn
 * joins an existing block when it carries the same run, or when it answers a card
 * of that block (`confirm` / `form` → `ofTurn` = the plan's `plan_id` or a card's
 * `turn_id`). A block holds at most one run: a retry that starts a second run gets
 * its own block. The block is drawn right after the turn that opened it — never
 * pinned to the bottom; only a run with no originating turn in this chat (one
 * resumed from the inbox) is drawn after the last turn.
 */
import type {
  ApprovalCard,
  ChatCard,
  ErrorRecoveryCard,
  PermissionRequestCard,
  RunResultCard,
  RunStatusCard,
  SheetPreviewCard,
  WorkPlanCard,
} from "../cards";
import { isTerminal, isWaitingForPerson } from "../runStatus";
import type { LateRun, Turn } from "./useCoworkChat";

/** The card kinds a task block owns, in the order the block draws them. */
export const TASK_CARD_KINDS = [
  "sheet_preview",
  "work_plan",
  "permission_request",
  "approval",
  "run_result",
  "error_recovery",
] as const;

export type TaskCard = SheetPreviewCard | WorkPlanCard | PermissionRequestCard | ApprovalCard | RunResultCard | ErrorRecoveryCard;

export function isTaskCard(card: ChatCard): card is TaskCard {
  return (TASK_CARD_KINDS as readonly string[]).includes(card.card);
}

export interface TaskBlockData {
  readonly key: string;
  /** The assistant turn the block stands after; `null` ⇒ drawn after the last turn. */
  readonly anchorTurnId: string | null;
  /** The confirm card that started it: the process, in the person's words. */
  readonly title: string | null;
  sheet: SheetPreviewCard | null;
  plan: WorkPlanCard | null;
  permission: PermissionRequestCard | null;
  /** The run's newest ticket: drawn inside the block, only while the run waits for it. */
  approval: ApprovalCard | null;
  runId: string | null;
  status: RunStatusCard | null;
  result: RunResultCard | null;
  recovery: ErrorRecoveryCard | null;
  /** A turn of this block is still streaming (the chat relay is still talking). */
  streaming: boolean;
  /** When the block's first turn started (epoch ms), if known. */
  at: number | null;
}

export interface TaskFeed {
  readonly blocks: ReadonlyMap<string, TaskBlockData>;
  /** assistant turn id → keys of the blocks drawn right after it, in order. */
  readonly anchoredAt: ReadonlyMap<string, readonly string[]>;
  /** Blocks with no originating turn in this chat — drawn after the last turn. */
  readonly trailing: readonly string[];
}

type Assistant = Extract<Turn, { role: "assistant" }>;

function runOfCard(card: TaskCard): string | null {
  if (card.card === "run_result" || card.card === "approval") return card.run_id;
  if (card.card === "error_recovery") return card.run_id ?? null;
  return null;
}

/** The card asks ("Xác nhận: <quy trình>"); the block that follows is the process itself. */
function processName(title: string): string {
  const name = title.replace(/^Xác nhận:?\s+/, "");
  return name.charAt(0).toUpperCase() + name.slice(1);
}

function emptyBlock(key: string, anchorTurnId: string | null, at: number | null, title: string | null): TaskBlockData {
  return {
    key, anchorTurnId, title, sheet: null, plan: null, permission: null, approval: null, runId: null,
    status: null, result: null, recovery: null, streaming: false, at,
  };
}

function put(block: TaskBlockData, card: TaskCard): void {
  switch (card.card) {
    case "sheet_preview":
      block.sheet = card;
      return;
    case "work_plan":
      block.plan = card;
      return;
    case "permission_request":
      block.permission = card;
      return;
    case "approval":
      block.approval = card;
      return;
    case "run_result":
      block.result = card;
      return;
    case "error_recovery":
      block.recovery = card;
  }
}

export function groupTasks(
  turns: readonly Turn[],
  runs: Readonly<Record<string, RunStatusCard>>,
  runOrigin: Readonly<Record<string, string>>,
  late: Readonly<Record<string, LateRun>> = {},
): TaskFeed {
  const blocks = new Map<string, TaskBlockData>();
  const anchoredAt = new Map<string, string[]>();
  const byRun = new Map<string, string>();
  const byAnchor = new Map<string, string>();
  const trailing: string[] = [];

  const runsByTurn = new Map<string, string[]>();
  for (const runId of Object.keys(runs)) {
    const origin = runOrigin[runId];
    if (origin) runsByTurn.set(origin, [...(runsByTurn.get(origin) ?? []), runId]);
  }

  const confirmed = new Map<string, string>();
  for (const turn of turns) {
    for (const card of turn.role === "assistant" ? turn.cards : []) {
      if (card.card === "confirm") confirmed.set(card.turn_id, processName(card.title));
    }
  }

  const open = (key: string, turn: Assistant | null): TaskBlockData => {
    const block = emptyBlock(key, turn?.id ?? null, turn?.at ?? null, confirmed.get(turn?.ofTurn ?? "") ?? null);
    blocks.set(key, block);
    if (turn) anchoredAt.set(turn.id, [...(anchoredAt.get(turn.id) ?? []), key]);
    else trailing.push(key);
    return block;
  };

  /** The block a turn continues for `runId` (or for its non-run cards), if any. */
  const join = (turn: Assistant, runId: string | null): TaskBlockData | null => {
    const byItsRun = runId ? byRun.get(runId) : undefined;
    if (byItsRun) return blocks.get(byItsRun) ?? null;
    const answered = turn.ofTurn ? byAnchor.get(turn.ofTurn) : undefined;
    const block = answered ? blocks.get(answered) : undefined;
    if (block && (runId === null || block.runId === null || block.runId === runId)) return block;
    return null;
  };

  const claimRun = (block: TaskBlockData, runId: string | null): void => {
    if (runId === null) return;
    block.runId = runId;
    byRun.set(runId, block.key);
  };

  for (const turn of turns) {
    if (turn.role !== "assistant") continue;
    const tasks = turn.cards.filter(isTaskCard);
    const turnRuns = [...(runsByTurn.get(turn.id) ?? [])];
    for (const card of tasks) {
      const runId = runOfCard(card);
      if (runId && !turnRuns.includes(runId)) turnRuns.push(runId);
    }
    if (tasks.length === 0 && turnRuns.length === 0) continue;

    const touched: TaskBlockData[] = [];
    const blockFor = (runId: string | null): TaskBlockData => {
      const block = join(turn, runId) ?? open(runId ? `run:${runId}` : `turn:${turn.id}`, turn);
      claimRun(block, runId);
      if (!touched.includes(block)) touched.push(block);
      return block;
    };
    // Cards with no run of their own (file, plan, permission) go with the turn's first run.
    const first = blockFor(turnRuns[0] ?? null);
    for (const runId of turnRuns.slice(1)) blockFor(runId);
    for (const card of tasks) {
      const runId = runOfCard(card);
      put(runId ? blockFor(runId) : first, card);
    }
    for (const block of touched) {
      block.streaming ||= turn.streaming;
      byAnchor.set(turn.id, byAnchor.get(turn.id) ?? block.key);
      if (block.plan) byAnchor.set(block.plan.plan_id, block.key);
    }
    // A card that names its own turn (confirm, form…) is answered by `of_turn` = that id.
    for (const card of turn.cards) {
      if ("turn_id" in card && typeof card.turn_id === "string") byAnchor.set(card.turn_id, first.key);
    }
  }

  // A run this chat follows but no turn of it started (resumed after a decision).
  for (const runId of Object.keys(runs)) {
    if (!byRun.has(runId)) claimRun(open(`run:${runId}`, null), runId);
  }

  for (const block of blocks.values()) {
    if (block.runId === null) continue;
    const status = runs[block.runId] ?? null;
    const after = late[block.runId];
    block.status = status && after?.phase ? { ...status, phase: after.phase } : status;
    if (block.status && after?.phase === "failed") {  // not the relay's last line about a step
      block.status = { ...block.status, status_text: `Việc chạy không thành công. ${after.failure ?? ""}`.trim() };
    }
    block.result ??= after?.result ?? null;
    block.recovery ??= after?.recovery ?? null;
  }

  return { blocks, anchoredAt, trailing };
}

// ── What the block says about itself (header chip + which part is current) ──

const NUMBER = new Intl.NumberFormat("vi-VN");

export type TaskStage = "understood" | "plan" | "permission" | "running" | "waiting" | "done";

/** The stage the task is in now — the part the block draws open and prominent. */
export function taskStage(block: TaskBlockData): TaskStage {
  const phase = block.status?.phase;
  if (block.result || (phase && isTerminal(phase))) return "done";
  if (phase && isWaitingForPerson(phase)) return "waiting";
  if (phase) return "running";
  if (block.permission) return "permission";
  if (block.plan) return "plan";
  if (block.approval) return "waiting";
  return "understood";
}

/** The block's header: a plain title and, if known, the time it started (`HH:MM`). */
export function taskTitle(block: TaskBlockData): string {
  const file = block.plan?.file.filename ?? block.sheet?.filename;
  const rows = block.plan?.file.rows ?? block.sheet?.row_count;
  if (file) return rows !== undefined ? `${file} · ${NUMBER.format(rows)} dòng` : file;
  return block.title ?? "Ca làm";
}

export function taskTime(block: TaskBlockData): string | null {
  if (block.at === null) return null;
  return new Date(block.at).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}
