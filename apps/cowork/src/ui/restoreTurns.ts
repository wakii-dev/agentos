/**
 * Resume a stored Cowork conversation (spec cowork-chat-sessions R-5): rebuild
 * the chat state from the typed rows `GET /cowork/conversations/{id}` returns —
 * never from HTML.
 *
 * Pure data → data. The result has the SAME shape the live stream builds
 * (`useCoworkChat`), so the task blocks group exactly as they did live
 * (`groupTasks`, R-2):
 *
 *  * a stored `run_status` card is NOT a turn card (live, `absorb` keeps it as the
 *    run's one live status): it goes to `runs` (the newest wins) and the turn it
 *    first arrived in becomes the run's `runOrigin` — where its block stands;
 *  * an assistant turn's `at` is its `created_at` (the block header time);
 *  * the assistant turn after a user turn that answered a card gets `ofTurn` =
 *    that user turn's stored `answers_turn_id` (the `of_turn` the `confirm` /
 *    `form` message sent — a plan's `plan_id` or a card's `turn_id`), exactly the
 *    live `ofTurn` — so "Chạy" joins the plan's block again. Data, never the
 *    turn's words;
 *  * `thinking` and unknown card kinds are dropped (they never render).
 */
import type { CoworkTurn } from "../conversationsTransport";
import { type ChatCard, type RunStatusCard, isChatCard } from "../cards";
import type { ConfirmDecision, Turn } from "./useCoworkChat";

/** The line the server stores for an answered confirm card (`_cowork_transcript.user_text`). */
const STORED_DECISION: Readonly<Record<string, ConfirmDecision>> = { "Đồng ý": "approve", "Thôi": "cancel" };

/**
 * The answer to a confirm card that asks for a permission and starts no run: nothing was
 * taken, and the same card is confirmed again once the person allowed it.
 */
export function asksFirst(answer: readonly ChatCard[]): boolean {
  return answer.some((c) => c.card === "permission_request") && !answer.some((c) => c.card === "run_status");
}

export interface RestoredChat {
  readonly turns: Turn[];
  readonly runs: Record<string, RunStatusCard>;
  readonly runOrigin: Record<string, string>;
  /** A confirm card's `turn_id` → the answer it got, so its buttons do not come back. */
  readonly decisions: Record<string, ConfirmDecision>;
  /** The newest card `turn_id` — what a chip answers (`pickChip`). */
  readonly lastTurn: string | null;
}

function timeOf(iso: string): number | undefined {
  const at = Date.parse(iso);
  return Number.isNaN(at) ? undefined : at;
}

export function restoreTurns(stored: readonly CoworkTurn[]): RestoredChat {
  const turns: Turn[] = [];
  const runs: Record<string, RunStatusCard> = {};
  const runOrigin: Record<string, string> = {};
  const decisions: Record<string, ConfirmDecision> = {};
  let lastTurn: string | null = null;
  let answering: string | null = null;

  for (const row of [...stored].sort((a, b) => a.seq - b.seq)) {
    if (row.role === "user") {
      turns.push({ id: row.turn_id, role: "user", text: row.text });
      answering = row.answers_turn_id ?? null;
      const decision = STORED_DECISION[row.text];
      if (answering && decision) decisions[answering] = decision;
      continue;
    }
    if (row.role === "notice") {
      turns.push({ id: row.turn_id, role: "notice", text: row.text, tone: "error" });
      continue;
    }
    const cards: ChatCard[] = [];
    for (const raw of row.cards as readonly unknown[]) {
      if (!isChatCard(raw) || raw.card === "thinking") continue;
      if ("turn_id" in raw && typeof raw.turn_id === "string") lastTurn = raw.turn_id;
      if (raw.card === "run_status") {
        runs[raw.run_id] = raw;
        if (!(raw.run_id in runOrigin)) runOrigin[raw.run_id] = row.turn_id;
        continue;
      }
      cards.push(raw);
    }
    if (answering && asksFirst((row.cards as readonly unknown[]).filter(isChatCard))) delete decisions[answering];
    const ofTurn = answering ?? undefined;
    const at = timeOf(row.created_at);
    turns.push({
      id: row.turn_id, role: "assistant", text: row.text, streaming: false, cards,
      ...(ofTurn ? { ofTurn } : {}), ...(at !== undefined ? { at } : {}),
    });
    answering = null;
  }
  return { turns, runs, runOrigin, decisions, lastTurn };
}
