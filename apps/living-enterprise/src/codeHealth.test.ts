// @vitest-environment node
/**
 * Code health of the whole app (spec R-29, R-31; rules P4, G5), checked on the source text:
 *
 *   tsxLines        a component file (.tsx, not a test) has at most 300 lines
 *   bannedCopy      display copy never says "agent", "op-chain", "archetype" or "trợ lý" (naming-ignore: the banned list itself)
 *   bilingual       every message has both vi and en, neither empty
 *   vnd             money is USD (OQ-5): no VND, VNĐ, ₫ or USD_VND anywhere in src
 *   moneyFormatter  one money formatter, fmt.usd in src/i18n/index.ts: no other Intl currency format and
 *                   no hand-built "$" + number template outside it
 *
 * Display copy = values of `vi` / `en` properties, JSX text, and the aria-label / title / placeholder / alt
 * attributes. Scripted mission lines (positional vi, en arguments) are checked by demo/missions.test.ts.
 *
 * LEGACY lists what was already there when this test landed (2026-11-08). It may only shrink: a file in it
 * may not get worse, and an entry that is clean again fails until it is removed.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

type Rule = "tsxLines" | "bannedCopy" | "bilingual" | "vnd" | "moneyFormatter";

const TSX_MAX_LINES = 300;
const SELF = "src/codeHealth.test.ts";
const FORMATTER_HOME = "src/i18n/index.ts";

/** Per rule, file → the value it had (lines for tsxLines, a count otherwise). Only ever lower these. */
const LEGACY: Record<Rule, Record<string, number>> = {
  tsxLines: {},
  bannedCopy: {},
  bilingual: {},
  vnd: {},
  // `usd()` of the chart panels formats USD in the active locale by hand: a second money formatter to fold into fmt.usd.
  moneyFormatter: { "src/ui/charts/messages.ts": 1 },
};
/** What a file may have when it is not in LEGACY. */
const ALLOWED: Record<Rule, number> = { tsxLines: TSX_MAX_LINES, bannedCopy: 0, bilingual: 0, vnd: 0, moneyFormatter: 0 };

const BANNED = /\bagents?\b|\bop-chains?\b|\barchetypes?\b|trợ lý/i; // naming-ignore: this regex IS the banned-copy check
const VND = /(?<![A-Za-z0-9_])(?:VND|VNĐ)(?![A-Za-z0-9_])|₫|USD_VND/g;
const CURRENCY_STYLE = /style\s*:\s*["'`]currency["'`]/g;
const DOLLAR_TEMPLATE = /\$\$\{/g;
const COPY_ATTRS = new Set(["aria-label", "title", "placeholder", "alt"]);

const root = process.cwd();
const posix = (abs: string) => relative(root, abs).split(sep).join("/");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return sourceFiles(p);
    return /\.(ts|tsx)$/.test(e.name) ? [p] : [];
  });
}

const isTest = (f: string) => /\.(test|spec)\.tsx?$/.test(f);
const count = (text: string, re: RegExp) => [...text.matchAll(re)].length;
const nfc = (s: string) => s.normalize("NFC");

interface Findings { copy: string[]; bilingual: string[] }

const propName = (n: ts.PropertyName): string | null =>
  ts.isIdentifier(n) || ts.isStringLiteral(n) ? n.text : null;
const staticText = (e: ts.Expression): string | null =>
  ts.isStringLiteral(e) || ts.isNoSubstitutionTemplateLiteral(e) ? e.text
    : ts.isTemplateExpression(e) ? [e.head.text, ...e.templateSpans.map((s) => s.literal.text)].join(" ") : null;

/** Display copy of a file and the message objects that miss a language. */
function scan(file: string, text: string): Findings {
  const src = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, false, file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const out: Findings = { copy: [], bilingual: [] };
  const visit = (node: ts.Node): void => {
    if (ts.isObjectLiteralExpression(node)) {
      // A message is an object whose keys are only vi / en; anything else (e.g. { term, vi }) is not copy.
      const langs = new Map<string, ts.Expression>();
      let other = false;
      for (const p of node.properties) {
        const name = ts.isPropertyAssignment(p) ? propName(p.name) : null;
        if (name === "vi" || name === "en") langs.set(name, (p as ts.PropertyAssignment).initializer);
        else other = true;
      }
      if (langs.size > 0 && other) {
        for (const init of langs.values()) {
          const value = staticText(init);
          if (value) out.copy.push(value);
        }
      }
      if (langs.size > 0 && !other) {
        const where = `${file}:${src.getLineAndCharacterOfPosition(node.getStart(src)).line + 1}`;
        const values = new Map(["vi", "en"].map((lang) => {
          const init = langs.get(lang);
          return [lang, init ? staticText(init) : undefined] as const;
        }));
        // Both languages present; one empty beside a non-empty one is a missing translation ({ vi: "", en: "" } is an explicit blank).
        const blank = (v: string | null | undefined) => v !== undefined && v !== null && v.trim() === "";
        const bothBlank = blank(values.get("vi")) && blank(values.get("en"));
        for (const [lang, value] of values) {
          if (value === undefined || (blank(value) && !bothBlank)) out.bilingual.push(`${where} (${lang})`);
          if (value) out.copy.push(value);
        }
      }
    } else if (ts.isJsxText(node)) {
      out.copy.push(node.text);
    } else if (ts.isJsxAttribute(node) && COPY_ATTRS.has(node.name.getText(src)) && node.initializer && ts.isStringLiteral(node.initializer)) {
      out.copy.push(node.initializer.text);
    }
    ts.forEachChild(node, visit);
  };
  visit(src);
  return out;
}

// Read and parse once at collection time, so each test only compares numbers.
const files = sourceFiles(join(root, "src")).map((abs) => ({ path: posix(abs), text: readFileSync(abs, "utf8") }));
const measured: Record<Rule, Record<string, number>> = { tsxLines: {}, bannedCopy: {}, bilingual: {}, vnd: {}, moneyFormatter: {} };
const details: Record<Rule, string[]> = { tsxLines: [], bannedCopy: [], bilingual: [], vnd: [], moneyFormatter: [] };
for (const { path, text } of files) {
  if (path === SELF) continue;
  measured.vnd[path] = count(text, VND);
  if (path !== FORMATTER_HOME) {
    measured.moneyFormatter[path] = count(text, CURRENCY_STYLE) + (isTest(path) ? 0 : count(text, DOLLAR_TEMPLATE));
  }
  if (isTest(path)) continue;
  if (path.endsWith(".tsx")) measured.tsxLines[path] = text.replace(/\r?\n$/, "").split(/\r?\n/).length;
  const found = scan(path, text);
  const banned = found.copy.map(nfc).filter((s) => BANNED.test(s));
  measured.bannedCopy[path] = banned.length;
  measured.bilingual[path] = found.bilingual.length;
  details.bannedCopy.push(...banned.map((s) => `${path}: ${s.trim().slice(0, 80)}`));
  details.bilingual.push(...found.bilingual);
}

/** Files over their limit (LEGACY value, else ALLOWED), and LEGACY entries that are stale (clean or gone). */
function verdict(rule: Rule): { over: string[]; stale: string[] } {
  const over = Object.entries(measured[rule])
    .filter(([f, v]) => v > (LEGACY[rule][f] ?? ALLOWED[rule]))
    .map(([f, v]) => `${f}: ${v} > ${LEGACY[rule][f] ?? ALLOWED[rule]}`);
  const stale = Object.keys(LEGACY[rule]).filter((f) => (measured[rule][f] ?? ALLOWED[rule]) <= ALLOWED[rule]);
  return { over, stale };
}

describe("code health (R-29, R-31)", () => {
  it("reads the whole app", () => {
    expect(files.length).toBeGreaterThan(100);
    expect(files.some((f) => f.path === FORMATTER_HOME)).toBe(true);
    expect(Object.keys(measured.tsxLines).length).toBeGreaterThan(50);
  });

  it.each(Object.keys(LEGACY) as Rule[])("%s: no file over its limit, no stale legacy entry", (rule) => {
    const { over, stale } = verdict(rule);
    expect({ over, stale, details: over.length ? details[rule] : [] }).toEqual({ over: [], stale: [], details: [] });
  });

  it("fmt.usd is the one place with an Intl currency format", () => {
    const home = files.find((f) => f.path === FORMATTER_HOME);
    expect(count(home?.text ?? "", CURRENCY_STYLE)).toBe(1);
  });
});

describe("the checks catch what they are for", () => {
  it("banned words in vi/en values, JSX text and copy attributes; not in other strings or comments", () => {
    const f = scan("x.tsx", [
      "// an agent in a comment", // naming-ignore: fixture for the banned-copy check
      "const M = { a: { vi: 'Trợ lý số', en: 'Digital worker' }, b: { vi: 'Nhân viên', en: 'An agent' } };", // naming-ignore: fixture
      "const id = 'agent-id';", // naming-ignore: fixture for the banned-copy check
      "const el = <div aria-label=\"op-chain view\" data-x=\"archetype\">Archetype</div>;", // naming-ignore: fixture
    ].join("\n"));
    expect(f.copy.map(nfc).filter((s) => BANNED.test(s))).toEqual(["Trợ lý số", "An agent", "op-chain view", "Archetype"]); // naming-ignore: expected fixture hits
  });

  it("a message missing a language or with one empty; an explicit blank and non-message objects pass", () => {
    const f = scan("x.ts", "const M = { a: { vi: 'Có' }, b: { vi: '', en: 'Yes' }, c: { vi: 'Có', en: `Yes ${1}` }, d: { vi: '', en: '' }, e: { term: /x/, vi: 'từ' } };");
    expect(f.bilingual).toEqual(["x.ts:1 (en)", "x.ts:1 (vi)"]);
    expect(f.copy).toContain("từ");
  });

  it("VND tokens and second money formatters", () => {
    expect(count("86,4 triệu VND · 5 ₫ · USD_VND · VNĐ", VND)).toBe(4);
    expect(count("revenueBillionVnd · vnDate · VNDX", VND)).toBe(0);
    expect(count("new Intl.NumberFormat('vi', { style: 'currency', currency: 'VND' })", CURRENCY_STYLE)).toBe(1);
    expect(count("return `$${n}`;", DOLLAR_TEMPLATE)).toBe(1);
  });
});
