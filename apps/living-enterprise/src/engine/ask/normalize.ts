/**
 * Text folding shared by the question router and the scenario match (ui/mission/scenarioMatch.ts re-exports
 * it): people type Vietnamese with or without diacritics, in any case. Pure.
 */

/** Lowercase, no diacritics ("Đội nào?" → "doi nao?"). */
export function normalizeText(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d").replace(/Đ/g, "d").toLowerCase();
}

/** The folded text as one line of words separated by single spaces, padded so " phrase " finds whole words. */
export function wordLine(s: string): string {
  const words = normalizeText(s).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  return ` ${words.join(" ")} `;
}

/** Does the folded line hold this phrase as whole words? `phrase` is already folded ("bao nhieu"). */
export function hasPhrase(line: string, phrase: string): boolean {
  return line.includes(` ${phrase} `);
}
