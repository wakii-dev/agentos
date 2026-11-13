/**
 * The store side of "Hỏi là bay tới" (R-19): read the one feed (selectFeed), answer, keep the answer in the
 * store (setAskText, setAnswer), then fly the camera through the store's existing actions and mark the target
 * with the existing marker. No new camera path and nothing sent anywhere: Live stays GET-only.
 *
 *   worker      followWorker(id) (camera only, no profile) + hoverWorker(id) (its lit name card)
 *   department  focusDepartment(id) (fit the zone; the department chip shows pressed)
 *   overview    focusDepartment(null) (the executive overview)
 *   none        unknown: the camera stays where it is
 */
import type { AskTarget, WorkFeed } from "@/domain/types";
import { selectFeed } from "@/engine/feed";
import { selectMission, useStore, type AppState } from "@/engine/store";
import { answerQuestion, askAnswerOf, unknownAnswer } from "./answer";
import { ASK } from "./messages";
import { routeText, type AskRoute } from "./route";
import type { AskAnswer, AskContext } from "./types";

export function askContextOf(s: AppState): AskContext {
  const demo = s.mode === "demo";
  return {
    mission: demo ? selectMission(s) : null, summary: s.liveSummary, states: demo ? s.snapshot.workerStates : s.liveStates,
    humans: s.humans, departments: s.departments,
  };
}

/** Demo: the script's clock (the feed is at it); Live: the wall clock. */
export const askNow = (feed: WorkFeed, wallMs: number): number => (feed.mode === "demo" ? feed.asOf : wallMs);

/** Question or mission, for the words in the bar (the scripted prompts stay missions). */
export function routeOf(s: Pick<AppState, "workers" | "missions">, text: string): AskRoute {
  return routeText(text, s.workers, s.missions.flatMap((m) => [m.prompt.vi, m.prompt.en]));
}

export const targetKey = (t: AskTarget | null): string => (t === null ? "none" : t.kind === "overview" ? "overview" : `${t.kind}:${t.id}`);

/** Lift the marker of the answer being replaced or closed, if it is still the one shown. */
function unmark(s: AppState): void {
  const prev = askAnswerOf(s.ask.answer)?.target;
  if (prev?.kind === "worker" && s.hoveredWorkerId === prev.id) s.hoverWorker(null);
}

export function flyTo(target: AskTarget | null): void {
  const s = useStore.getState();
  if (!target) return;
  if (target.kind === "worker") { s.followWorker(target.id); s.hoverWorker(target.id); }
  else if (target.kind === "department") s.focusDepartment(target.id);
  else s.focusDepartment(null);
}

/** Show an answer: replaces the one on screen, flies to its target. */
export function showAnswer(answer: AskAnswer, text: string): void {
  const s = useStore.getState();
  unmark(s);
  s.setAskText(text);
  s.setAnswer(answer);
  flyTo(answer.target);
}

/** Ask the question now, against the store's current feed. */
export function ask(text: string, wallMs: number = Date.now()): AskAnswer {
  const s = useStore.getState();
  const feed = selectFeed(s);
  const answer = answerQuestion(text, feed, s.workers, askNow(feed, wallMs), askContextOf(s));
  showAnswer(answer, text);
  return answer;
}

/** Live and the words are not a question: say so, and suggest questions. Nothing is given to anyone. */
export function askOnlyHere(text: string): AskAnswer {
  const s = useStore.getState();
  const answer = unknownAnswer(selectFeed(s), ASK.liveAskOnly);
  showAnswer(answer, text);
  return answer;
}

/** Close the card: the marker goes, the camera stays where the answer put it. */
export function closeAnswer(): void {
  const s = useStore.getState();
  if (!s.ask.answer) return;
  unmark(s);
  s.setAnswer(null);
}
