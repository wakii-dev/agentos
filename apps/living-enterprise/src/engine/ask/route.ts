/**
 * One input for asking and for giving work (spec §Design "Định tuyến", autonomous decision 3). Pure.
 *
 *   question  ⇔ the text ends with "?", or holds a question word (gì, nào, ai, bao nhiêu, bao lâu, đâu, sao,
 *               what, which, who, how many, how much, where, why), or holds ≥ 2 keywords of one intent
 *   mission   ⇔ anything else, or the exact words of a scripted mission's prompt (Demo: matchScenario)
 *   intent    = a digital worker named in the text ⇒ worker-status; else the intent with the most keyword
 *               hits (ties: catalogue order); none ⇒ null, answered as "unknown"
 */
import type { AskIntent } from "@/domain/types";
import { ASK_INTENTS, CATALOG, QUESTION_WORDS } from "./catalog";
import { hasPhrase, normalizeText, wordLine } from "./normalize";

/** The part of a digital worker the router reads. */
export interface NamedWorker { id: string; name: string; baseName?: string }

export type AskRoute =
  | { kind: "question"; intent: AskIntent | null; workerId: string | null }
  | { kind: "mission" };

/** Keyword hits of one intent; a phrase inside a longer matched phrase counts once. */
export function intentScore(line: string, intent: AskIntent): number {
  const hits = CATALOG[intent].keywords.filter((k) => hasPhrase(line, k)).sort((a, b) => b.length - a.length);
  const counted: string[] = [];
  for (const k of hits) if (!counted.some((c) => hasPhrase(` ${c} `, k))) counted.push(k);
  return counted.length;
}

/** The intent with the most hits; null when none has any. */
export function bestIntent(line: string): { intent: AskIntent; score: number } | null {
  let best: { intent: AskIntent; score: number } | null = null;
  for (const intent of ASK_INTENTS) {
    if (intent === "worker-status") continue;
    const score = intentScore(line, intent);
    if (score > 0 && (!best || score > best.score)) best = { intent, score };
  }
  return best;
}

/**
 * The digital worker the text names: its own name or its base name (parallel runs), or that name without its
 * first word when at least two words remain ("Truy Vết Thao Tác" for "An Truy Vết Thao Tác"). Longest wins;
 * among runs of one worker, the first in the roster.
 */
export function namedWorker(line: string, roster: readonly NamedWorker[]): string | null {
  let best: { id: string; len: number } | null = null;
  for (const w of roster) {
    for (const name of new Set([w.name, w.baseName ?? w.name])) {
      const full = wordLine(name).trim();
      const rest = full.split(" ").slice(1);
      const forms = rest.length >= 2 ? [full, rest.join(" ")] : [full];
      for (const f of forms) if (f && hasPhrase(line, f) && (!best || f.length > best.len)) best = { id: w.id, len: f.length };
    }
  }
  return best?.id ?? null;
}

export function isQuestion(text: string): boolean {
  const typed = text.trim();
  if (!typed) return false;
  if (typed.endsWith("?")) return true;
  const line = wordLine(typed);
  if (QUESTION_WORDS.some((w) => hasPhrase(line, w))) return true;
  return ASK_INTENTS.some((i) => i !== "worker-status" && intentScore(line, i) >= 2);
}

/**
 * Question or mission. `templates` are the scripted missions' prompts (both languages): typed exactly, they
 * stay a mission even when they read like a question.
 */
export function routeText(text: string, roster: readonly NamedWorker[], templates: readonly string[] = []): AskRoute {
  const typed = text.trim();
  if (templates.some((p) => p.trim() === typed) || !isQuestion(typed)) return { kind: "mission" };
  const line = wordLine(typed);
  const workerId = namedWorker(line, roster);
  if (workerId) return { kind: "question", intent: "worker-status", workerId };
  return { kind: "question", intent: bestIntent(line)?.intent ?? null, workerId: null };
}

export { normalizeText };
