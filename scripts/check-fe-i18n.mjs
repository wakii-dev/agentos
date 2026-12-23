#!/usr/bin/env node
/**
 * check-fe-i18n.mjs — cổng i18n của Portal `services/ui-v2` (spec ui-i18n-en T-4, R-4/R-5,
 * ADR-0100). Mẫu: scripts/check-fe-tokens.mjs (ratchet hold-or-shrink).
 *
 * Bốn kiểm tra (tất định, không mạng):
 *   (a) EXTRACT  — `formatjs extract` (t / tNode / defineMessages) trên src ⇒ phải BẰNG
 *                  `services/ui-v2/src/i18n/vi.json` đã commit (file sinh, không sửa tay).
 *   (b) EN       — gộp `src/i18n/en/*.json` ⇒ `formatjs verify --source-locale vi
 *                  --missing-keys --extra-keys --structural-equality`; mỗi file nhóm chỉ chứa
 *                  id thuộc nhóm đó (bảng `areas` trong scripts/fe-i18n-rules.json); không
 *                  trùng id giữa hai file.
 *   (c) RATCHET  — số chuỗi literal có dấu tiếng Việt mỗi file chỉ được giữ hoặc giảm so với
 *                  scripts/.fe-i18n-baseline.tsv; file mới phải bằng 0. Luật đếm (một chỗ:
 *                  `countLiterals`): string literal, template literal và text JSX chứa ký tự có
 *                  dấu tiếng Việt, tính trên AST TypeScript (nên comment không bị đếm); KHÔNG
 *                  đếm giá trị của thuộc tính `defaultMessage` / `description` (đó là bản gốc
 *                  của message); dòng chứa `i18n-ignore: <lý do>` được miễn. File test
 *                  (*.test.*, *.spec.*, __tests__/, __fixtures__/, src/test/) không quét.
 *   (d) GLOSSARY — bản EN không dùng từ cấm (copy_jargon.banned của contracts/naming-map.json
 *                  + glossary.banned_en của rules), và câu vi có thuật ngữ trong
 *                  naming-map `i18n_terms` thì bản EN phải dùng đúng bản dịch của thuật ngữ đó.
 *
 * Chế độ:
 *   (mặc định)     cả cây; fail khi (a)–(d) hỏng hoặc baseline cũ (file mất / số giảm).
 *   --staged       chụp nội dung INDEX của src + baseline + rules ra thư mục tạm rồi kiểm như
 *                  trên; ratchet chỉ xét file ui-v2 đang staged (pre-commit bước B4).
 *   --area <a>     CHỈ ĐỌC (không ghi file): id có tiền tố của nhóm <a> phải đủ/không thừa
 *                  trong en/<a>.json, cùng cấu trúc ICU, sạch glossary; ratchet không được
 *                  tăng ở file nào (giảm thì được — orchestrator ghi lại baseline).
 *   --update       ghi `src/i18n/vi.json` + baseline từ cây hiện tại (npm run i18n:extract).
 *   --selftest     tự kiểm các luật trên dữ liệu mẫu trong RAM (không đọc cây nguồn).
 *   --root <dir>   gốc repo cần quét (mặc định: cha của thư mục script) — cho test.
 *   --verbose      in từng chuỗi cứng.
 *
 * Exit: 0 sạch · 1 vi phạm · 2 lỗi dùng/IO/thiếu công cụ (fail-loud).
 * Công cụ: typescript + @formatjs/cli lấy từ services/ui-v2/node_modules của repo chứa script.
 */
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync, mkdirSync } from 'node:fs';
import { execFileSync, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const UI_REL = 'services/ui-v2';
const SRC_REL = `${UI_REL}/src`;
const VI_REL = `${SRC_REL}/i18n/vi.json`;
const EN_DIR_REL = `${SRC_REL}/i18n/en`;
const BASELINE_REL = 'scripts/.fe-i18n-baseline.tsv';
const RULES_REL = 'scripts/fe-i18n-rules.json';
const NAMING_MAP_REL = 'contracts/naming-map.json';
const FUNCTION_NAMES = 't,tNode';

const SRC_EXT_RE = /\.(ts|tsx)$/;
const TEST_RE = /(\.(test|spec)\.(ts|tsx)$)|(^|\/)__tests__\/|(^|\/)__fixtures__\/|^services\/ui-v2\/src\/test\//;
// Chữ cái có dấu dùng trong tiếng Việt (Latin-1 + Latin Extended-A/B + Latin Extended Additional).
export const VI_CHAR_RE = /[À-ÃÈ-ÊÌÍÒ-ÕÙÚÝà-ãè-êìíò-õùúýĂăĐđĨĩŨũƠơƯưẠ-ỹ]/;
const MESSAGE_SOURCE_PROPS = new Set(['defaultMessage', 'description']);

const toPosix = (p) => p.split(sep).join('/');
const inScope = (rel) => rel.startsWith(`${SRC_REL}/`) && SRC_EXT_RE.test(rel) && !TEST_RE.test(rel);
const log = (msg) => console.log(`[fe-i18n] ${msg}`);
function fatal(msg) {
  console.error(`[fe-i18n] FATAL — ${msg}`);
  process.exit(2);
}

// ── tools ────────────────────────────────────────────────────────────────────
let tsModule = null;
function ts() {
  if (tsModule) return tsModule;
  try {
    tsModule = createRequire(resolve(SCRIPT_ROOT, UI_REL, 'package.json'))('typescript');
  } catch {
    fatal(`typescript not found under ${UI_REL}/node_modules — run npm ci in ${UI_REL}`);
  }
  return tsModule;
}

function formatjsBin() {
  const bin = resolve(SCRIPT_ROOT, UI_REL, 'node_modules/@formatjs/cli/bin/formatjs');
  if (!existsSync(bin)) fatal(`@formatjs/cli not found (${bin}) — run npm ci in ${UI_REL}`);
  return bin;
}

// ── (c) literal counting — the ONE counting rule ─────────────────────────────
/** Chuỗi literal có dấu tiếng Việt trong một file nguồn; `[{line, text}]`. */
export function countLiterals(content, fileName = 'x.tsx', marker = 'i18n-ignore:') {
  const T = ts();
  const kind = fileName.endsWith('.tsx') ? T.ScriptKind.TSX : T.ScriptKind.TS;
  const sf = T.createSourceFile(fileName, content, T.ScriptTarget.Latest, true, kind);
  const lines = content.split('\n');
  const hits = [];
  const push = (node, text) => {
    if (!VI_CHAR_RE.test(text)) return;
    const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line;
    if (lines[line]?.includes(marker)) return;
    hits.push({ line: line + 1, text: text.trim().slice(0, 80) });
  };
  const isMessageSource = (node) =>
    node.parent && T.isPropertyAssignment(node.parent) && node.parent.initializer === node &&
    MESSAGE_SOURCE_PROPS.has(node.parent.name.getText(sf).replace(/['"]/g, ''));
  const visit = (node) => {
    if (T.isStringLiteral(node) || T.isNoSubstitutionTemplateLiteral(node)) {
      if (!isMessageSource(node)) push(node, node.text);
    } else if (T.isTemplateExpression(node)) {
      if (!isMessageSource(node)) push(node, [node.head.text, ...node.templateSpans.map((s) => s.literal.text)].join(' '));
    } else if (T.isJsxText(node)) {
      if (node.text.trim()) push(node, node.text);
    }
    T.forEachChild(node, visit);
  };
  visit(sf);
  return hits;
}

// ── (d) glossary ─────────────────────────────────────────────────────────────
const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
function pluralPattern(en) {
  const words = en.trim().split(/\s+/).map(escapeRe);
  const last = words.pop();
  const tail = /y$/i.test(last) ? `${last.slice(0, -1)}(?:y|ies)` : `${last}(?:s|es)?`;
  // Biên từ theo Unicode (chữ/số/_ của mọi ngôn ngữ), không theo \b ASCII: thuật ngữ tận cùng bằng chữ có dấu
  // (vd "Oshin số") không bao giờ khớp \b vì "ố" không phải \w ⇒ cổng (d) đỏ oan. Regex dựng với cờ `iu`.
  const W = '[\\p{L}\\p{N}_]';
  return `(?<!${W})${[...words, tail].join('\\s+')}(?!${W})`;
}

export function buildGlossary(rules, namingMap) {
  const g = rules.glossary ?? {};
  const jargon = namingMap.copy_jargon ?? {};
  const keep = (Array.isArray(namingMap.keep) ? namingMap.keep : [])
    .map((k) => (typeof k === 'string' ? k : k.token))
    .filter((k) => typeof k === 'string' && k.length >= 3)
    .sort((a, b) => b.length - a.length);
  const banned = [
    ...(jargon.banned ?? []).map((b) => ({ term: b.term, re: new RegExp(b.pattern, 'iu'), replacement: b.replacement })),
    ...(g.banned_en ?? []).map((b) => ({ term: b.term, re: new RegExp(b.pattern, 'iu'), replacement: b.replacement })),
  ];
  const skip = new Set(g.required_skip ?? []);
  const required = [
    ...Object.entries(namingMap.i18n_terms ?? {})
      .filter(([key, v]) => !skip.has(key) && v.vi && v.en && !v.vi.includes('/'))
      .map(([key, v]) => ({ term: key, vi: v.vi.toLowerCase(), en: new RegExp(pluralPattern(v.en), 'iu'), want: v.en })),
    ...(g.required_extra ?? []).map((r) => ({ term: r.vi, vi: r.vi.toLowerCase(), en: new RegExp(r.en, 'iu'), want: r.en })),
  ];
  return { banned, required, keep, allow: g.allow ?? {} };
}

/** Lỗi thuật ngữ cho từng cặp (id, vi, en); `[{id, msg}]`. */
export function glossaryFindings(pairs, glossary) {
  const out = [];
  for (const { id, vi, en } of pairs) {
    if (en === undefined || glossary.allow[id]) continue;
    let scrubbed = en;
    for (const k of glossary.keep) scrubbed = scrubbed.split(k).join(' ');
    scrubbed = scrubbed.replace(/<\/?[a-zA-Z0-9_-]+>/g, ' ');
    for (const b of glossary.banned) {
      if (b.re.test(scrubbed)) out.push({ id, msg: `banned term "${b.term}" in EN "${en}" — use ${b.replacement}` });
    }
    const viLower = (vi ?? '').toLowerCase();
    for (const r of glossary.required) {
      if (viLower.includes(r.vi) && !r.en.test(en)) {
        out.push({ id, msg: `vi has "${r.vi}" ⇒ EN must use "${r.want}" (glossary) — got "${en}"` });
      }
    }
  }
  return out;
}

// ── IO helpers ───────────────────────────────────────────────────────────────
function walk(dir, out = []) {
  if (!existsSync(dir)) return out;
  for (const name of readdirSync(dir)) {
    if (name === 'node_modules') continue;
    const full = resolve(dir, name);
    if (statSync(full).isDirectory()) walk(full, out);
    else out.push(full);
  }
  return out;
}

function readJson(path, what) {
  try {
    return JSON.parse(readFileSync(path, 'utf8'));
  } catch (err) {
    fatal(`${what} unreadable (${path}): ${err.message}`);
  }
}

function loadBaseline(path) {
  const rows = new Map();
  if (!existsSync(path)) return rows;
  readFileSync(path, 'utf8').split('\n').forEach((line, idx) => {
    if (!line.trim() || line.startsWith('#')) return;
    const parts = line.split('\t');
    const n = Number(parts[1]);
    if (parts.length !== 2 || !Number.isInteger(n) || n < 1) fatal(`malformed baseline row ${idx + 1}: ${JSON.stringify(line)}`);
    if (rows.has(parts[0])) fatal(`duplicate baseline path: ${parts[0]}`);
    rows.set(parts[0], n);
  });
  return rows;
}

const sortObj = (o) => Object.fromEntries(Object.keys(o).sort().map((k) => [k, o[k]]));

/** `formatjs extract` trên danh sách file ⇒ `{id: {defaultMessage, description}}`. */
function extract(files, work) {
  const inFile = join(work, 'files.txt');
  const outFile = join(work, 'extracted.json');
  writeFileSync(inFile, files.join('\n'));
  const res = spawnSync(process.execPath, [
    formatjsBin(), 'extract', '--in-file', inFile, '--out-file', outFile, '--additional-function-names', FUNCTION_NAMES,
    '--preserve-whitespace', '--throws',
  ], { encoding: 'utf8' });
  if (res.status !== 0) {
    console.log(res.stdout + res.stderr);
    return { error: 'formatjs extract failed (duplicate id with different text, or unparseable file?)' };
  }
  return { messages: sortObj(readJson(outFile, 'extract output')) };
}

/** `formatjs verify` (thiếu/thừa khoá + cấu trúc ICU) trên vi (đơn giản) và en. */
function verify(viSimple, en, work) {
  const dir = join(work, `verify-${Math.random().toString(36).slice(2)}`);
  mkdirSync(dir);
  writeFileSync(join(dir, 'vi.json'), JSON.stringify(viSimple));
  writeFileSync(join(dir, 'en.json'), JSON.stringify(en));
  const res = spawnSync(process.execPath, [
    formatjsBin(), 'verify', '--source-locale', 'vi', '--missing-keys', '--extra-keys', '--structural-equality',
    ...['vi.json', 'en.json'].map((f) => join(dir, f).split(sep).join('/')),
  ], { encoding: 'utf8' });
  return { ok: res.status === 0, output: (res.stdout + res.stderr).trim() };
}

function loadEn(root, areas) {
  const dir = resolve(root, EN_DIR_REL);
  const merged = {};
  const byFile = {};
  const problems = [];
  for (const full of walk(dir).filter((f) => f.endsWith('.json')).sort()) {
    const area = full.slice(dir.length + 1).replace(/\.json$/, '');
    const data = readJson(full, `EN catalog ${area}`);
    byFile[area] = data;
    if (!areas[area]) {
      problems.push(`en/${area}.json: unknown area (add it to ${RULES_REL} "areas")`);
      continue;
    }
    for (const [id, text] of Object.entries(data)) {
      if (typeof text !== 'string') problems.push(`en/${area}.json: ${id} is not a string`);
      if (!areas[area].includes(id.split('.')[0])) problems.push(`en/${area}.json: id ${id} does not belong to area "${area}" (prefixes ${areas[area].join(', ')})`);
      if (id in merged) problems.push(`en/${area}.json: duplicate id ${id} (also in another area file)`);
      merged[id] = text;
    }
  }
  return { merged, byFile, problems };
}

// ── main check ───────────────────────────────────────────────────────────────
function runCheck({ root, mode, area, ratchetScope, verbose }) {
  const rules = readJson(resolve(root, RULES_REL), 'rules');
  const namingMap = readJson(resolve(root, NAMING_MAP_REL), 'naming map');
  const areas = rules.areas ?? {};
  const marker = rules.ignore_marker ?? 'i18n-ignore:';
  if (area && !areas[area]) fatal(`unknown area "${area}" (known: ${Object.keys(areas).join(', ')})`);
  const srcDir = resolve(root, SRC_REL);
  if (!existsSync(srcDir)) fatal(`source dir not found: ${srcDir}`);
  const files = walk(srcDir).map((f) => toPosix(relative(root, f))).filter(inScope).sort();
  const work = mkdtempSync(join(tmpdir(), 'fe-i18n-'));
  const failures = [];
  try {
    // (a) extract
    const ex = extract(files.map((f) => resolve(root, f)), work);
    if (ex.error) return { failures: [ex.error] };
    const extracted = ex.messages;
    const viSimple = Object.fromEntries(Object.entries(extracted).map(([id, m]) => [id, m.defaultMessage ?? '']));

    // (c) literal counts
    const counts = new Map();
    for (const rel of files) {
      const hits = countLiterals(readFileSync(resolve(root, rel), 'utf8'), rel, marker);
      if (hits.length) counts.set(rel, hits);
    }

    if (mode === 'update') {
      writeFileSync(resolve(root, VI_REL), `${JSON.stringify(extracted, null, 2)}\n`);
      const rows = [...counts.entries()].sort(([a], [b]) => (a < b ? -1 : 1));
      const body = [
        '# Vietnamese hardcoded-literal ratchet (spec ui-i18n-en T-4, ADR-0100) — path<TAB>count. Hold-or-shrink only.',
        '# Regenerate: npm run i18n:extract (= node scripts/check-fe-i18n.mjs --update), only after REMOVING literals.',
        ...rows.map(([p, h]) => `${p}\t${h.length}`),
      ].join('\n');
      writeFileSync(resolve(root, BASELINE_REL), `${body}\n`);
      const total = rows.reduce((s, [, h]) => s + h.length, 0);
      log(`wrote ${VI_REL} (${Object.keys(extracted).length} ids) + ${BASELINE_REL} (${rows.length} files, ${total} literals)`);
      return { failures: [], written: true };
    }

    // (a) committed vi.json == fresh extract (not in --area: only the orchestrator writes vi.json)
    if (!area) {
      const viPath = resolve(root, VI_REL);
      const committed = existsSync(viPath) ? sortObj(readJson(viPath, 'vi.json')) : {};
      if (JSON.stringify(committed) !== JSON.stringify(extracted)) {
        const a = new Set(Object.keys(committed));
        const b = new Set(Object.keys(extracted));
        const added = [...b].filter((k) => !a.has(k));
        const removed = [...a].filter((k) => !b.has(k));
        const changed = [...b].filter((k) => a.has(k) && JSON.stringify(committed[k]) !== JSON.stringify(extracted[k]));
        failures.push(`(a) ${VI_REL} is stale vs extract: +${added.length} -${removed.length} ~${changed.length} ` +
          `(${[...added, ...removed, ...changed].slice(0, 5).join(', ')}) — run npm run i18n:extract`);
      }
    }

    // (b) EN catalogs
    const en = loadEn(root, areas);
    const prefixes = area ? areas[area] : null;
    const inArea = (id) => !prefixes || prefixes.includes(id.split('.')[0]);
    for (const [id, m] of Object.entries(extracted)) {
      if (inArea(id) && !m.description) failures.push(`(a) ${id}: missing description (translators need context)`);
      const known = Object.values(areas).some((list) => list.includes(id.split('.')[0]));
      if (inArea(id) && !known) failures.push(`(a) ${id}: id prefix "${id.split('.')[0]}" belongs to no area in ${RULES_REL}`);
    }
    for (const p of en.problems) if (!area || p.startsWith(`en/${area}.json`)) failures.push(`(b) ${p}`);
    const viSubset = Object.fromEntries(Object.entries(viSimple).filter(([id]) => inArea(id)));
    const enSubset = area ? (en.byFile[area] ?? {}) : en.merged;
    if (area && !en.byFile[area] && Object.keys(viSubset).length) failures.push(`(b) ${EN_DIR_REL}/${area}.json missing`);
    const v = verify(viSubset, enSubset, work);
    if (!v.ok) failures.push(`(b) formatjs verify failed:\n${v.output}`);

    // (d) glossary
    const glossary = buildGlossary(rules, namingMap);
    const pairs = Object.entries(enSubset).map(([id, text]) => ({ id, vi: viSimple[id], en: text }));
    for (const f of glossaryFindings(pairs, glossary)) failures.push(`(d) ${f.id}: ${f.msg}`);

    // (c) ratchet
    const baseline = loadBaseline(resolve(root, BASELINE_REL));
    for (const [rel, hits] of counts) {
      if (ratchetScope && !ratchetScope.has(rel)) continue;
      const allowed = baseline.get(rel);
      const show = hits.map((h) => `       ${rel}:${h.line}  ${h.text}`).join('\n');
      if (allowed === undefined) failures.push(`(c) ${rel}: NEW ${hits.length} hardcoded Vietnamese literal(s) (not in baseline)\n${show}`);
      else if (hits.length > allowed) failures.push(`(c) ${rel}: GREW ${allowed} -> ${hits.length}\n${show}`);
      else if (verbose) console.log(show);
    }
    if (mode !== 'area') {
      for (const [rel, allowed] of baseline) {
        if (ratchetScope && !ratchetScope.has(rel)) continue;
        const current = counts.get(rel)?.length ?? 0;
        if (!ratchetScope && !existsSync(resolve(root, rel))) failures.push(`(c) ${rel}: STALE baseline row (file gone) — run npm run i18n:extract`);
        else if (current < allowed) failures.push(`(c) ${rel}: STALE baseline ${allowed} -> ${current} (shrank) — ratchet down with npm run i18n:extract`);
      }
    }

    const total = [...counts.values()].reduce((s, h) => s + h.length, 0);
    log(`mode=${mode}${area ? ` area=${area}` : ''} files=${files.length} ids=${Object.keys(viSubset).length} ` +
      `en=${Object.keys(enSubset).length} literals=${total} in ${counts.size} file(s) baseline=${[...baseline.values()].reduce((s, n) => s + n, 0)} ` +
      `failures=${failures.length}`);
    return { failures };
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
}

// ── --staged: snapshot the index into a temp root ────────────────────────────
function stagedSnapshot(root) {
  const git = (args, opts = {}) => execFileSync('git', args, { cwd: root, encoding: 'utf8', maxBuffer: 64 << 20, ...opts });
  const staged = git(['diff', '--cached', '--name-only', '--diff-filter=ACMR']).split('\n').filter(Boolean);
  const relevant = staged.filter((p) => p.startsWith(`${SRC_REL}/`) || p === BASELINE_REL || p === RULES_REL || p === NAMING_MAP_REL);
  if (!relevant.length) return null;
  const snap = mkdtempSync(join(tmpdir(), 'fe-i18n-index-'));
  const paths = git(['ls-files', '--', SRC_REL, BASELINE_REL, RULES_REL, NAMING_MAP_REL]).split('\n').filter(Boolean);
  execFileSync('git', ['checkout-index', `--prefix=${snap}/`, '--stdin'], { cwd: root, input: paths.join('\n') });
  return { snap, scope: new Set(staged.filter(inScope)) };
}

// ── --selftest ───────────────────────────────────────────────────────────────
function selftest() {
  const results = [];
  const expect = (name, cond) => results.push({ name, ok: !!cond });
  const sample = [
    'import { defineMessages, t } from "@/lib/i18n";',
    'const M = defineMessages({ a: { id: "x.a", defaultMessage: "Giữ nguyên", description: "Mô tả" } });',
    '// "Bình luận" không bị đếm',
    'export const one = "Một chuỗi cứng";',
    'export const two = `Mẫu ${1} có dấu`;',
    'export const ok = "plain ascii";',
    'export const skip = "Bỏ qua"; // i18n-ignore: dữ liệu mẫu',
    'export const El = () => <p title="Tiêu đề">Xin chào {t(M.a)}</p>;',
  ].join('\n');
  const hits = countLiterals(sample, 'sample.tsx');
  expect('counts string, template, JSX attribute and JSX text (4)', hits.length === 4);
  expect('defaultMessage/description not counted', !hits.some((h) => /Giữ nguyên|Mô tả/.test(h.text)));
  expect('comments not counted', !hits.some((h) => /Bình luận/.test(h.text)));
  expect('i18n-ignore line exempt', !hits.some((h) => /Bỏ qua/.test(h.text)));

  const glossary = buildGlossary(
    { glossary: { banned_en: [{ term: 'tenant', pattern: '\\btenants?\\b', replacement: 'Legal entity' }], required_skip: [] } },
    { copy_jargon: { banned: [{ term: 'agent', pattern: '\\bagents?\\b', replacement: 'Digital worker' }] },
      keep: ['Agent Card'], i18n_terms: { run: { vi: 'Ca làm', en: 'Shift' }, tenant: { vi: 'Pháp nhân', en: 'Legal entity' } } },
  );
  const g = (vi, en) => glossaryFindings([{ id: 'x', vi, en }], glossary).length;
  expect('banned naming-map jargon caught', g('Nhân viên số', 'Agents') > 0);
  expect('banned rules term caught', g('Đơn vị', 'Tenant') > 0);
  expect('keep token not flagged', g('Thẻ', 'Agent Card') === 0);
  expect('required term: Ca làm ⇒ Shift', g('Ca làm', 'Runs') > 0 && g('Ca làm', 'Shifts') === 0);
  expect('required term plural y→ies', g('Pháp nhân', 'Legal entities') === 0);
  const gu = (vi, en) => glossaryFindings([{ id: 'x', vi, en }],
    buildGlossary({ glossary: {} }, { i18n_terms: { oshin_so: { vi: 'Oshin số', en: 'Oshin số' } } })).length;
  expect('required term ending in a non-ASCII letter (Oshin số)', gu('Gửi cho Oshin số', 'Send to Oshin số') === 0
    && gu('Oshin số hỏi lại', 'Oshin số asks back') === 0 && gu('Gửi cho Oshin số', 'Send to Oshin') > 0
    && gu('Gửi cho Oshin số', 'Send to Oshin sốx') > 0);

  const work = mkdtempSync(join(tmpdir(), 'fe-i18n-self-'));
  try {
    expect('ICU equal passes', verify({ a: 'Xin {n}' }, { a: 'Hi {n}' }, work).ok);
    expect('ICU variable mismatch fails', !verify({ a: 'Xin {n}' }, { a: 'Hi {m}' }, work).ok);
    expect('missing key fails', !verify({ a: 'x', b: 'y' }, { a: 'x' }, work).ok);
    expect('extra key fails', !verify({ a: 'x' }, { a: 'x', c: 'z' }, work).ok);
    expect('rich-text tag mismatch fails', !verify({ a: '<b>x</b>' }, { a: 'x' }, work).ok);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
  for (const r of results) console.log(`  ${r.ok ? 'ok  ' : 'FAIL'} ${r.name}`);
  const bad = results.filter((r) => !r.ok).length;
  log(`selftest ${results.length - bad}/${results.length} passed`);
  process.exit(bad ? 1 : 0);
}

// ── CLI ──────────────────────────────────────────────────────────────────────
function parseArgs(argv) {
  const opts = { root: null, mode: 'tree', area: null, verbose: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--root') opts.root = argv[++i];
    else if (a === '--staged') opts.mode = 'staged';
    else if (a === '--update') opts.mode = 'update';
    else if (a === '--selftest') opts.mode = 'selftest';
    else if (a === '--area') { opts.mode = 'area'; opts.area = argv[++i]; }
    else if (a === '--verbose') opts.verbose = true;
    else { console.error(`[fe-i18n] unknown argument: ${a}`); process.exit(2); }
  }
  if (opts.root === undefined || opts.root === '') fatal('--root needs a directory');
  if (opts.mode === 'area' && !opts.area) fatal('--area needs an area name');
  return opts;
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.mode === 'selftest') return selftest();
  const root = resolve(opts.root ?? SCRIPT_ROOT);
  let checkRoot = root;
  let scope = null;
  let snap = null;
  if (opts.mode === 'staged') {
    snap = stagedSnapshot(root);
    if (!snap) { log('no staged ui-v2 src / i18n rules — skipped'); return; }
    checkRoot = snap.snap;
    scope = snap.scope;
  }
  try {
    const { failures, written } = runCheck({ root: checkRoot, mode: opts.mode, area: opts.area, ratchetScope: scope, verbose: opts.verbose });
    if (written) return;
    for (const f of failures) console.log(`  FAIL ${f}`);
    if (failures.length) {
      log('FAILED — copy goes through t()/tNode() from @/lib/i18n with an English entry in src/i18n/en/<area>.json (ADR-0100).');
      process.exit(1);
    }
    log('OK');
  } finally {
    if (snap) rmSync(snap.snap, { recursive: true, force: true });
  }
}

main();
