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
import type { Turn } from "./useCoworkChat";

export interface RestoredChat {
  readonly turns: Turn[];
  readonly runs: Record<string, RunStatusCard>;
  readonly runOrigin: Record<string, string>;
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
  let lastTurn: string | null = null;
  let answering: string | null = null;

  for (const row of [...stored].sort((a, b) => a.seq - b.seq)) {
    if (row.role === "user") {
      turns.push({ id: row.turn_id, role: "user", text: row.text });
      answering = row.answers_turn_id ?? null;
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
    const ofTurn = answering ?? undefined;
    const at = timeOf(row.created_at);
    turns.push({
      id: row.turn_id, role: "assistant", text: row.text, streaming: false, cards,
      ...(ofTurn ? { ofTurn } : {}), ...(at !== undefined ? { at } : {}),
    });
    answering = null;
  }
  return { turns, runs, runOrigin, lastTurn };
}
