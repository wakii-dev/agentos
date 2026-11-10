/**
 * Shapes of "Hỏi là bay tới" (R-19). `AskAnswer` is the store's `Answer` (domain/types.ts) plus what the card
 * shows and the tests check: the big figure, every number the text uses, and the assumption table version.
 * It is stored through `setAnswer` as an `Answer`; `askAnswerOf` reads the extra fields back.
 */
import type { Answer, AskIntent, AskTarget, Department, HumanColleague, Mission, WorkFeed, Worker, WorkerState } from "@/domain/types";
import type { LiveSummary } from "@/engine/store";
import type { Message } from "@/i18n";

export interface AskContext {
  /** Demo: the mission on the floor (its step names and its failure reason). Null in Live. */
  mission: Mission | null;
  /** Live: GET /metrics/value/summary as last read; null = not read (N/A). Demo ignores it. */
  summary: LiveSummary | null;
  /** Worker states right now: Demo the snapshot's, Live the adapter's. */
  states: Readonly<Record<string, WorkerState>>;
  /** Demo approvers, by role only. */
  humans: readonly HumanColleague[];
  departments: readonly Department[];
}

/** What an answerer returns; answerQuestion adds the common fields. */
export interface AnswerBody {
  text: Message;
  figure: Message | null;
  figureLabel: Message | null;
  target: AskTarget | null;
  source: Message | null;
  /** Live: true when an input came from the assumption table (provenance "assumed"). */
  assumed?: boolean;
  /** Every number the text shows, by name (null = shown as N/A). */
  numbers: Record<string, number | null>;
}

export interface AskAnswer extends Answer {
  mode: WorkFeed["mode"];
  figure: Message | null;
  figureLabel: Message | null;
  numbers: Record<string, number | null>;
  /** The assumption table behind an "assumed" answer (its tag "theo giả định · bản n · ngày"). */
  assumption: { version: number; savedAt: string } | null;
}

/** What one answerer reads. `now`: Demo the script's clock (feed.asOf), Live the wall clock. */
export interface AskInput {
  intent: AskIntent;
  feed: WorkFeed;
  roster: readonly Worker[];
  now: number;
  ctx: AskContext;
  /** worker-status: the worker the question names. */
  workerId: string | null;
}

export type Answerer = (input: AskInput) => AnswerBody;
