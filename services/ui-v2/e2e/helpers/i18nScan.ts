/**
 * Lane `i18n-en` (spec ui-i18n-en R-6 · T-11): find Vietnamese text that leaked into the
 * Portal's chrome while the UI language is English. Two halves:
 *
 * - `collectUiText` runs IN THE PAGE (passed to `page.evaluate`, so it must be
 *   self-contained): visible text nodes + user-facing attributes under the given roots,
 *   skipping any subtree tagged `data-i18n="user-content"` (data a person typed — a
 *   document title, a worker's name — stays in its own language by design).
 * - `vietnameseOffenders` is pure: which of those chunks still carry a Vietnamese letter
 *   once the proper names kept in English by design are removed.
 *
 * Both are pinned offline by `e2e/i18n-en.selftest.ts` (project `i18n-en-selftest`, no
 * cluster: `page.setContent`), which the lane runs first.
 */
import { readFileSync } from "node:fs";

/**
 * A Vietnamese letter. COPY of `VI_CHAR_RE` in `scripts/check-fe-i18n.mjs` (the
 * hardcoded-literal gate of the same spec) — keep the two identical; the lane and the
 * source gate must agree on what "Vietnamese" means. Not imported: that file is a CLI
 * (.mjs, runs on load) outside the e2e tsconfig.
 */
export const VI_CHAR_RE = /[À-ÃÈ-ÊÌÍÒ-ÕÙÚÝà-ãè-êìíò-õùúýĂăĐđĨĩŨũƠơƯưẠ-ỹ]/;

export interface AllowedToken {
  token: string;
  reason: string;
}

/**
 * Proper names kept as-is in English by design. Exact substrings, case-sensitive.
 * Keep it SMALL: every entry is a hole in R-6. Names that come from DATA (the signed-in
 * user's name) are added per run by the lane and REPORTED, not listed here.
 */
export const EN_ALLOWLIST: readonly AllowedToken[] = [
  { token: "Tím", reason: "assistant persona name (kb_persona PERSONA_NAME) — kept in EN copy, e.g. 'Asking Tím…'" },
  { token: "Long Châu", reason: "company brand name (FPT Long Châu) — a proper noun, never translated" },
];

/** One piece of user-visible copy: its text and where it came from (`text`, `[aria-label]`…). */
export interface UiChunk {
  text: string;
  where: string;
}

export interface Offender {
  where: string;
  snippet: string;
}

const SNIPPET_MAX = 120;

/** `text` with every allowed token removed (so "Hỏi Tím" still fails, "Ask Tím" passes). */
export function stripAllowed(text: string, allow: readonly AllowedToken[]): string {
  let out = text;
  for (const { token } of allow) if (token) out = out.split(token).join(" ");
  return out;
}

/**
 * Chunks that still contain a Vietnamese letter after the allowlist, de-duplicated,
 * at most `limit` (the failure message must stay readable; the count is reported apart).
 */
export function vietnameseOffenders(
  chunks: readonly UiChunk[], allow: readonly AllowedToken[] = EN_ALLOWLIST, limit = Infinity,
): Offender[] {
  const seen = new Set<string>();
  const out: Offender[] = [];
  for (const { text, where } of chunks) {
    const clean = text.replace(/\s+/g, " ").trim();
    if (!clean || !VI_CHAR_RE.test(stripAllowed(clean, allow))) continue;
    const snippet = clean.length > SNIPPET_MAX ? `${clean.slice(0, SNIPPET_MAX)}…` : clean;
    const key = `${where}\u0000${snippet}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ where, snippet });
    if (out.length >= limit) break;
  }
  return out;
}

/** The allowed tokens a set of chunks actually used — reported so data-name holes stay visible. */
export function allowlistHits(chunks: readonly UiChunk[], allow: readonly AllowedToken[]): string[] {
  const hits = new Set<string>();
  for (const { text } of chunks) for (const { token } of allow) if (token && text.includes(token)) hits.add(token);
  return [...hits];
}

/**
 * IN-PAGE. Visible text + user-facing attributes under every element matching one of
 * `rootSelectors`, minus `[data-i18n="user-content"]` subtrees. Hidden elements are skipped
 * (no layout box); `<option>` text counts while its `<select>` is visible (a closed select's
 * options have no box but are still the control's copy).
 */
export function collectUiText(rootSelectors: string[]): UiChunk[] {
  const USER = '[data-i18n="user-content"]';
  const ATTRS = ["aria-label", "title", "placeholder", "alt"];
  const out: UiChunk[] = [];
  const visible = (el: Element): boolean => {
    const box = el.closest("option") ? el.closest("select") : el;
    if (!box) return false;
    const he = box as HTMLElement;
    if (he.closest("[hidden], [aria-hidden='true']")) return false;
    const style = getComputedStyle(he);
    if (style.visibility === "hidden" || style.display === "none") return false;
    return he.getClientRects().length > 0;
  };
  const roots = new Set<Element>();
  for (const sel of rootSelectors) document.querySelectorAll(sel).forEach((r) => roots.add(r));
  // A root nested in another root (a dialog inside main) is walked once, through its outer root.
  const top = [...roots].filter((r) => ![...roots].some((o) => o !== r && o.contains(r)));
  for (const root of top) {
    if (root.closest(USER)) continue;
    const label = root.tagName.toLowerCase() + (root.getAttribute("role") ? `[role=${root.getAttribute("role")}]` : "");
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const parent = n.parentElement;
      const text = n.textContent ?? "";
      if (!parent || !text.trim()) continue;
      if (parent.closest(`${USER}, script, style, noscript, template`)) continue;
      if (!visible(parent)) continue;
      out.push({ text, where: label });
    }
    const withAttr = [root, ...root.querySelectorAll(ATTRS.map((a) => `[${a}]`).join(","))];
    for (const el of withAttr) {
      if (el.closest(USER) || !visible(el)) continue;
      for (const a of ATTRS) {
        const v = el.getAttribute(a);
        if (v && v.trim()) out.push({ text: v, where: `${label} ${el.tagName.toLowerCase()}[${a}]` });
      }
    }
  }
  return out;
}

/** Regions scanned on every page: the sidebar, the page, and any dialog/popover portalled out of them. */
export const SCAN_ROOTS = ["aside", "main", "[role=dialog]", "[role=alertdialog]", "[role=menu]", "[role=listbox]"];

type Catalog = Record<string, string>;

function readJson(rel: string): unknown {
  return JSON.parse(readFileSync(new URL(rel, import.meta.url), "utf-8"));
}

/** The English catalog of the shell area (`src/i18n/en/shell.json`) — expected labels, not retyped. */
export function enShell(): Catalog {
  return readJson("../../src/i18n/en/shell.json") as Catalog;
}

/** Vietnamese source strings (`src/i18n/vi.json`, generated by `formatjs extract`). */
export function viMessages(): Catalog {
  const raw = readJson("../../src/i18n/vi.json") as Record<string, { defaultMessage: string }>;
  return Object.fromEntries(Object.entries(raw).map(([id, m]) => [id, m.defaultMessage]));
}

/** `catalog[id]`, failing loud when the id is missing (a renamed id must break the lane, not skip it). */
export function msg(catalog: Catalog, id: string): string {
  const v = catalog[id];
  if (typeof v !== "string" || !v) throw new Error(`i18n catalog has no message "${id}"`);
  return v;
}
