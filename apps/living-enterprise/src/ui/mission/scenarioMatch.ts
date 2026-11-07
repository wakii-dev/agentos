/**
 * Demo Mode cannot read a free-text mission. This maps the words to the closest scripted scenario by
 * plain keyword overlap and reports exactly how it decided, so the screen can say so honestly: it is
 * a lookup, never understanding. Pure and tested.
 */
import type { Mission } from "@/domain/types";

export type ScenarioMatchKind = "template" | "keywords" | "none";

export interface ScenarioMatch {
  mission: Mission;
  kind: ScenarioMatchKind;
  /** The shared keywords behind a "keywords" match. */
  words: string[];
}

/** Lowercase, no diacritics: people type Vietnamese with or without them. */
export function normalizeText(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d").replace(/Đ/g, "d").toLowerCase();
}

/** Words too common to tell scenarios apart, in both languages (normalized form). */
const STOP = new Set(["cac", "cho", "cua", "hay", "hom", "mot", "nay", "nhung", "roi", "tai", "theo", "thanh", "trong", "tren", "tung", "voi", "and", "for", "from", "the", "this", "that", "with", "into", "all", "each", "today"]);

function keywords(s: string): Set<string> {
  return new Set(normalizeText(s).split(/[^\p{L}\p{N}]+/u).filter((w) => w.length >= 3 && !STOP.has(w)));
}

export function matchScenario(text: string, missions: readonly Mission[], current: Mission): ScenarioMatch {
  const typed = text.trim();
  const exact = missions.find((m) => m.prompt.vi.trim() === typed || m.prompt.en.trim() === typed);
  if (exact) return { mission: exact, kind: "template", words: [] };
  const asked = keywords(typed);
  let best: ScenarioMatch = { mission: current, kind: "none", words: [] };
  for (const m of missions) {
    const known = keywords(`${m.title.vi} ${m.title.en} ${m.prompt.vi} ${m.prompt.en}`);
    const words = [...asked].filter((w) => known.has(w));
    if (words.length > best.words.length) best = { mission: m, kind: "keywords", words };
  }
  return best;
}
