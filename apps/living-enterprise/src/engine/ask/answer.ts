/**
 * "Hỏi là bay tới" (spec R-19): a question in, one deterministic answer out, computed from the one WorkFeed
 * (R-28). No model writes the words or the numbers (§Design autonomous decision 2); the same text, feed,
 * roster, clock and context always give the same answer.
 *
 *   answerQuestion(text, feed, roster, now, ctx) → AskAnswer
 *     intent   the worker the text names ⇒ worker-status; else the catalogue intent with the most keywords
 *     unknown  no intent ⇒ "Chưa trả lời được câu này", three suggestions, no target (the camera stays)
 *     answer   the intent's answerer (answerWork.ts, answerValue.ts): text with its numbers, the big figure,
 *              where the camera goes, the "Nguồn" line; `asOf` = feed.asOf; provenance Demo "simulated",
 *              Live "measured", or "assumed" when the assumption table was used (R-32)
 *     follow   two follow-up questions of the intent
 */
import type { Answer, AskIntent, WorkFeed, Worker } from "@/domain/types";
import { provenanceOf } from "@/domain/assumptions";
import type { Message } from "@/i18n";
import { CATALOG, UNKNOWN_SUGGESTIONS } from "./catalog";
import { bestIntent, namedWorker } from "./route";
import { wordLine } from "./normalize";
import { fill } from "./format";
import { ASK } from "./messages";
import type { Answerer, AskAnswer, AskContext } from "./types";
import { answerBusiest, answerFailures, answerLongestApproval, answerSlow, answerWorkerStatus } from "./answerWork";
import { answerCost, answerDoneToday, answerHoursSaved, answerSlaRisk, answerWaitingCost } from "./answerValue";

const ANSWERERS: Record<AskIntent, Answerer> = {
  slow: answerSlow,
  "longest-approval": answerLongestApproval,
  busiest: answerBusiest,
  "done-today": answerDoneToday,
  "hours-saved": answerHoursSaved,
  failures: answerFailures,
  cost: answerCost,
  "sla-risk": answerSlaRisk,
  "waiting-cost": answerWaitingCost,
  "worker-status": answerWorkerStatus,
};

/** The sample question of an intent; worker-status names the first digital worker of the roster. */
export function sampleQuestion(intent: AskIntent, roster: readonly Pick<Worker, "name" | "baseName">[] = []): Message {
  const w = roster[0];
  return fill(CATALOG[intent].sample, { name: w ? w.baseName ?? w.name : "" });
}

/** What the text asks: a named worker first, then the catalogue. */
export function intentOf(text: string, roster: readonly Worker[]): { intent: AskIntent; workerId: string | null } | null {
  const line = wordLine(text);
  const workerId = namedWorker(line, roster);
  if (workerId) return { intent: "worker-status", workerId };
  const best = bestIntent(line);
  return best ? { intent: best.intent, workerId: null } : null;
}

/** "Not understood" (or, in Live, "only questions here"): no target, three suggestions. */
export function unknownAnswer(feed: WorkFeed, text: Message = ASK.unknown): AskAnswer {
  return {
    kind: "unknown", text, target: null, source: null, asOf: feed.asOf, provenance: provenanceOf(feed.mode, false),
    suggestions: UNKNOWN_SUGGESTIONS.map((i) => sampleQuestion(i)), mode: feed.mode, figure: null, figureLabel: null, numbers: {}, assumption: null,
  };
}

export function answerQuestion(text: string, feed: WorkFeed, roster: readonly Worker[], now: number, ctx: AskContext): AskAnswer {
  const asked = intentOf(text, roster);
  if (!asked) return unknownAnswer(feed);
  const body = ANSWERERS[asked.intent]({ intent: asked.intent, feed, roster, now, ctx, workerId: asked.workerId });
  if (body.target === null && asked.intent === "worker-status") return unknownAnswer(feed);
  const assumed = feed.mode === "live" && body.assumed === true && feed.assumptions !== null;
  return {
    kind: asked.intent, text: body.text, target: body.target, source: body.source, asOf: feed.asOf,
    provenance: provenanceOf(feed.mode, assumed), suggestions: CATALOG[asked.intent].follow.map((i) => sampleQuestion(i, roster)),
    mode: feed.mode, figure: body.figure, figureLabel: body.figureLabel, numbers: body.numbers,
    assumption: assumed && feed.assumptions ? { version: feed.assumptions.version, savedAt: feed.assumptions.savedAt } : null,
  };
}

/** The extra fields of an answer this module wrote; null for an `Answer` written by someone else. */
export function askAnswerOf(a: Answer | null): AskAnswer | null {
  return a && "figure" in a && "numbers" in a && "mode" in a ? (a as AskAnswer) : null;
}
