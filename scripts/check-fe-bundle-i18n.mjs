#!/usr/bin/env node
/**
 * check-fe-bundle-i18n.mjs — guard on the BUILT Portal bundle (spec ui-i18n-en Rev 2 / R-10,
 * ADR-0100 "Build-time compilation"). Runs as the last step of `npm run build`.
 *
 * The source keeps readable ids, Vietnamese `defaultMessage` and `description`; the build
 * (`scripts/build-fe-i18n.mjs`) must strip all three. This proves it on the emitted JS, so a
 * descriptor the transform missed (unknown call site, plugin not applied) cannot ship silently:
 *
 *   (a) READABLE ID   — no id of `src/i18n/vi.json` appears as a quoted string in any chunk.
 *   (b) DESCRIPTION   — no `description` text (≥ MIN_LEN chars) appears in any code chunk.
 *   (c) DEFAULT TEXT  — no Vietnamese message text (literal-only, ≥ MIN_LEN chars) appears in any
 *                       code chunk; the vi catalog, loaded as a module, holds one compiled message
 *                       per vi.json id and every one of those texts (the catalog is really there).
 *                       Three samples are printed.
 *   (d) SHAPE         — no `defaultMessage:` / `description:` property with a NON-EMPTY literal
 *                       string value (a descriptor that kept its source text) in any code chunk.
 *                       An empty literal (`description:""`) carries no source text, so it is not a
 *                       leak — third-party code ships it (pdf.js signature editor, #1747).
 *   (e) CATALOGS      — exactly one `i18n-vi-*.js` and one `enMessages-*.js` chunk, each an array
 *                       with one entry per vi.json id.
 * "Code chunk" = every emitted JS file except the two catalogs (which are data: checked by (a)
 * and by loading them, not by substring).
 *
 * Why not a bare `grep description:`: the minified app legitimately has `description:` keys
 * (API objects, e.g. step descriptions); (b)+(d) target descriptor text/shape instead.
 * \uXXXX escapes in the JS are decoded before matching, so escaping cannot hide a string.
 *
 * Usage: node scripts/check-fe-bundle-i18n.mjs [--dist <dir>] [--ui <services/ui-v2 dir>]
 * Exit: 0 clean · 1 violation · 2 usage/IO.
 */
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const MIN_LEN = 16;
const VI_CHUNK_RE = /^i18n-vi-.*\.js$/;
const EN_CHUNK_RE = /^enMessages-.*\.js$/;

const decode = (s) => s.replace(/\\u([0-9a-fA-F]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
const literalOnly = (t) => !/[{}<>']/.test(t);

/** Load a catalog chunk (`const x = JSON.parse(…); export { x as … }`) and return its one export. */
async function loadCatalog(code) {
  const mod = await import(`data:text/javascript;charset=utf-8,${encodeURIComponent(code)}`);
  const values = Object.values(mod);
  if (values.length !== 1 || !Array.isArray(values[0])) throw new Error('catalog chunk does not export one array');
  return values[0];
}

export async function checkBundle({ dist, ui }) {
  const failures = [];
  const assets = join(dist, 'assets');
  if (!existsSync(assets)) return { failures: [`no ${assets} — run vite build first`], usage: true };
  const files = readdirSync(assets).filter((f) => f.endsWith('.js'));
  const chunks = new Map(files.map((f) => [f, decode(readFileSync(join(assets, f), 'utf8'))]));
  const viChunks = files.filter((f) => VI_CHUNK_RE.test(f));
  const enChunks = files.filter((f) => EN_CHUNK_RE.test(f));
  if (viChunks.length !== 1 || enChunks.length !== 1) {
    failures.push(`(e) expected one i18n-vi-*.js and one enMessages-*.js chunk, found ${viChunks.length} / ${enChunks.length}`);
  }
  const catalogs = new Set([...viChunks, ...enChunks]);
  const vi = JSON.parse(readFileSync(join(ui, 'src/i18n/vi.json'), 'utf8'));

  const ids = Object.keys(vi);
  for (const [f, code] of chunks) {
    const hits = ids.filter((id) => code.includes(`"${id}"`) || code.includes(`'${id}'`) || code.includes(`\`${id}\``));
    if (hits.length) failures.push(`(a) ${f}: ${hits.length} readable id(s), e.g. ${hits.slice(0, 3).join(', ')}`);
  }

  const codeChunks = [...chunks].filter(([f]) => !catalogs.has(f));
  const descriptions = [...new Set(Object.values(vi).map((m) => m.description).filter((d) => typeof d === 'string' && d.length >= MIN_LEN))];
  for (const [f, code] of codeChunks) {
    const hits = descriptions.filter((d) => code.includes(d));
    if (hits.length) failures.push(`(b) ${f}: ${hits.length} description(s), e.g. "${hits[0]}"`);
  }

  const texts = [...new Set(Object.values(vi).map((m) => m.defaultMessage).filter((t) => t.length >= MIN_LEN && literalOnly(t)))];
  for (const [f, code] of codeChunks) {
    const hits = texts.filter((t) => code.includes(t));
    if (hits.length) failures.push(`(c) ${f}: ${hits.length} Vietnamese message text(s) outside the catalogs, e.g. "${hits[0]}"`);
  }
  for (const f of [...viChunks, ...enChunks]) {
    let catalog;
    try {
      catalog = await loadCatalog(chunks.get(f));
    } catch (err) {
      failures.push(`(e) ${f}: ${err.message}`);
      continue;
    }
    if (catalog.length !== ids.length) failures.push(`(e) ${f}: ${catalog.length} messages, vi.json has ${ids.length}`);
    if (!viChunks.includes(f)) continue;
    const have = new Set(catalog.filter((m) => Array.isArray(m) && m.length === 1 && m[0].type === 0).map((m) => m[0].value));
    const absent = texts.filter((t) => !have.has(t));
    if (absent.length) failures.push(`(c) ${f}: ${absent.length} vi text(s) missing from the vi catalog, e.g. "${absent[0]}"`);
  }
  const step = Math.max(1, Math.floor(texts.length / 3));
  const samples = [texts[0], texts[step], texts[2 * step]].filter(Boolean);

  // Non-empty literal only: the quote must not be followed by the same quote (empty string).
  const SHAPE = /\b(defaultMessage|description)\s*:\s*(?:"(?!")|'(?!')|`(?!`))/g;
  for (const [f, code] of codeChunks) {
    const n = (code.match(SHAPE) || []).length;
    if (n) failures.push(`(d) ${f}: ${n} descriptor property(ies) with literal text (defaultMessage:/description:)`);
  }
  return { failures, files: files.length, ids: ids.length, descriptions: descriptions.length, texts: texts.length, samples };
}

async function main(argv) {
  let dist = resolve(SCRIPT_ROOT, 'services/ui-v2/dist');
  let ui = resolve(SCRIPT_ROOT, 'services/ui-v2');
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === '--dist' && argv[i + 1]) dist = resolve(argv[(i += 1)]);
    else if (argv[i] === '--ui' && argv[i + 1]) ui = resolve(argv[(i += 1)]);
    else {
      console.error(`[fe-bundle-i18n] unknown argument ${argv[i]}`);
      return 2;
    }
  }
  let r;
  try {
    r = await checkBundle({ dist, ui });
  } catch (err) {
    console.error(`[fe-bundle-i18n] FATAL — ${err.message}`);
    return 2;
  }
  if (r.usage) {
    console.error(`[fe-bundle-i18n] FATAL — ${r.failures[0]}`);
    return 2;
  }
  console.log(`[fe-bundle-i18n] chunks=${r.files} ids=${r.ids} descriptions=${r.descriptions} vi-texts=${r.texts} failures=${r.failures.length}`);
  for (const s of r.samples) console.log(`  sample vi text (only in the vi catalog): "${s}"`);
  for (const f of r.failures) console.log(`  FAIL ${f}`);
  if (r.failures.length) {
    console.log('[fe-bundle-i18n] FAILED — the shipped bundle carries readable i18n source (ADR-0100 "Build-time compilation")');
    return 1;
  }
  console.log('[fe-bundle-i18n] OK');
  return 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exit(await main(process.argv.slice(2)));
}
