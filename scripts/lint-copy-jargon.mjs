#!/usr/bin/env node
/**
 * lint-copy-jargon.mjs — cổng R-1: KHÔNG có jargon kỹ thuật trong chuỗi HIỂN THỊ của FE.
 *
 * Từ cấm (vi + en) và danh sách chừa KHÔNG hardcode ở đây: đọc từ
 * `contracts/naming-map.json` (`copy_jargon.banned` + `keep`) — một nguồn duy nhất
 * dùng chung với codemod (T-33) và glossary (docs/conventions/digital-workforce-glossary.md).
 *
 * Phạm vi quét = `copy_jargon.scan_roots` của map (mặc định `services/ui-v2/src`).
 * Chỉ xét CHUỖI HIỂN THỊ: string literal dạng câu + text node JSX. Định danh
 * (`agentId`, `agent_spec`), path/URL (`/agents/{id}`), comment và file test bị bỏ qua.
 *
 * Cách dùng:
 *   node scripts/lint-copy-jargon.mjs                 # quét scan_roots của map
 *   node scripts/lint-copy-jargon.mjs <path…>         # quét file/thư mục cụ thể (pre-commit)
 *   node scripts/lint-copy-jargon.mjs --selftest      # tự kiểm (positive + negative), không đọc cây nguồn
 *
 * Bỏ qua một dòng: thêm marker `lint-copy-jargon-ignore` kèm lý do trên chính dòng đó.
 *
 * Exit: 0 = sạch · 1 = có vi phạm, map lỗi/thiếu, hoặc selftest trượt (fail-loud).
 */
import { readFileSync, existsSync, statSync } from 'node:fs';
import { readdir } from 'node:fs/promises';
import { relative, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '..');
const MAP_FILE = resolve(ROOT, 'contracts/naming-map.json');
const GLOSSARY = 'docs/conventions/digital-workforce-glossary.md';

const SRC_EXT_RE = /\.(ts|tsx|js|jsx)$/;
const TEST_PATH_RE = /(\.test\.|\.spec\.|\/test\/|\/tests\/|\/__tests__\/|\/e2e\/)/;
const CODE_PUNCT_RE = /[=;(){}[\]]|=>/;
const STRING_RE = /"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g;
const PATHY_RE = /^(https?:|wss?:|mailto:|\/|\.\/|\.\.\/|#)/;
const TOKEN_RE = /^[a-z0-9_.\-/@:]+$/;
const UPPER_FIRST_RE = /^[A-Z\u00C0-\u1EF9]/;

// ── map (fail-loud) ─────────────────────────────────────────────────────────
function loadMap() {
  if (!existsSync(MAP_FILE)) {
    console.error(`[copy-jargon] FATAL — thiếu ${relative(ROOT, MAP_FILE)} (T-0 phải tạo trước).`);
    process.exit(1);
  }
  let data;
  try {
    data = JSON.parse(readFileSync(MAP_FILE, 'utf8'));
  } catch (err) {
    console.error(`[copy-jargon] FATAL — ${relative(ROOT, MAP_FILE)} không parse được: ${err.message}`);
    process.exit(1);
  }
  const cfg = data.copy_jargon;
  if (!cfg || !Array.isArray(cfg.banned) || !cfg.banned.length) {
    console.error('[copy-jargon] FATAL — naming-map.json thiếu copy_jargon.banned.');
    process.exit(1);
  }
  const banned = cfg.banned.map((b, i) => {
    if (!b.term || !b.pattern) {
      console.error(`[copy-jargon] FATAL — copy_jargon.banned[${i}] thiếu term/pattern.`);
      process.exit(1);
    }
    try {
      return { term: b.term, replacement: b.replacement || '', re: new RegExp(b.pattern, 'giu') };
    } catch (err) {
      console.error(`[copy-jargon] FATAL — pattern của "${b.term}" không hợp lệ: ${err.message}`);
      process.exit(1);
    }
  });
  const keep = (Array.isArray(data.keep) ? data.keep : [])
    .map((k) => (typeof k === 'string' ? k : k.token))
    .filter((t) => typeof t === 'string' && t.length >= 3)
    .sort((a, b) => b.length - a.length); // dài trước: "Agent Card" phải chừa trước "agent"
  return {
    banned,
    keep,
    scanRoots: Array.isArray(cfg.scan_roots) && cfg.scan_roots.length ? cfg.scan_roots : ['services/ui-v2/src'],
    ignoreMarker: cfg.ignore_marker || 'lint-copy-jargon-ignore',
  };
}

// ── tách chuỗi hiển thị ra khỏi mã ──────────────────────────────────────────
function stripComments(line) {
  return line
    .replace(/\{\s*\/\*[\s\S]*?\*\/\s*\}/g, ' ') // {/* JSX comment */}
    .replace(/\/\*[\s\S]*?\*\//g, ' ') //          /* block */
    .replace(/(^|[^:])\/\/.*$/, '$1'); //          // trailing (không cắt "https://")
}

function isCommentOnly(line) {
  const t = line.trim();
  return t.startsWith('//') || t.startsWith('*') || t.startsWith('/*') || t.startsWith('*/');
}

/** Chuỗi literal có phải CÂU hiển thị không (không phải định danh/path/key)? */
function isCopyLike(raw) {
  const s = raw.replace(/\$\{[^}]*\}/g, ' ').trim();
  if (!s) return false;
  if (PATHY_RE.test(s)) return false;
  if (TOKEN_RE.test(s)) return false; // agents · agent_spec · recording.manage · a/b
  if (!/\s/.test(s) && !UPPER_FIRST_RE.test(s)) return false; // token lẻ viết thường
  return true;
}

function extractStrings(line) {
  const out = [];
  STRING_RE.lastIndex = 0;
  let m;
  while ((m = STRING_RE.exec(line)) !== null) {
    const raw = m[1] ?? m[2] ?? m[3] ?? '';
    if (isCopyLike(raw)) out.push(raw.replace(/\$\{[^}]*\}/g, ' '));
  }
  return out;
}

/** Text node JSX / dòng văn xuôi tiếp nối: bỏ string, tag, biểu thức {…}; loại dòng còn dấu mã. */
function extractJsxText(line) {
  let s = line.replace(STRING_RE, ' ');
  for (let i = 0; i < 4; i++) s = s.replace(/\{[^{}]*\}/g, ' ');
  s = s.replace(/<[^<>]*>/g, ' ').replace(/[<>]/g, ' ');
  if (CODE_PUNCT_RE.test(s)) return '';
  s = s.trim();
  return s.length >= 3 ? s : '';
}

function maskKeep(text, keep) {
  let out = text;
  for (const token of keep) {
    out = out.split(new RegExp(token.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi')).join(' ');
  }
  return out;
}

// ── quét ────────────────────────────────────────────────────────────────────
function scanLine(cfg, line) {
  if (isCommentOnly(line)) return [];
  if (line.includes(cfg.ignoreMarker)) return [];
  const clean = stripComments(line);
  const candidates = [...extractStrings(clean)];
  const jsx = extractJsxText(clean);
  if (jsx) candidates.push(jsx);

  const hits = new Map();
  for (const candidate of candidates) {
    const masked = maskKeep(candidate, cfg.keep);
    for (const b of cfg.banned) {
      b.re.lastIndex = 0;
      const m = b.re.exec(masked);
      if (m && !hits.has(b.term)) hits.set(b.term, { term: b.term, hit: m[0], replacement: b.replacement });
    }
  }
  return [...hits.values()];
}

function scanFile(cfg, absPath) {
  const rel = relative(ROOT, absPath);
  const lines = readFileSync(absPath, 'utf8').split('\n');
  const found = [];
  for (let i = 0; i < lines.length; i++) {
    for (const v of scanLine(cfg, lines[i])) {
      found.push({ file: rel, line: i + 1, text: lines[i].trim(), ...v });
    }
  }
  return found;
}

async function collectFiles(targets) {
  const files = [];
  for (const target of targets) {
    const abs = resolve(ROOT, target);
    if (!existsSync(abs)) {
      console.error(`[copy-jargon] FATAL — không tồn tại: ${target}`);
      process.exit(1);
    }
    if (statSync(abs).isFile()) {
      if (SRC_EXT_RE.test(abs) && !TEST_PATH_RE.test(abs.replace(/\\/g, '/'))) files.push(abs);
      continue;
    }
    for (const entry of await readdir(abs, { recursive: true })) {
      const p = `${abs}/${String(entry).replace(/\\/g, '/')}`;
      if (SRC_EXT_RE.test(p) && !TEST_PATH_RE.test(p)) files.push(p);
    }
  }
  return [...new Set(files)];
}

// ── selftest ────────────────────────────────────────────────────────────────
const SELFTEST_CASES = [
  // [nhãn, dòng, số vi phạm mong đợi]
  ['JSX text vi', '        <p>Kích hoạt trợ lý →</p>', 1],
  ['string literal vi', '  const label = "Danh sách agent đang chạy";', 1],
  ['attribute title', '      title="Chọn archetype cho bước này"', 1],
  ['jsx text op-chain', '          Sửa op-chain của bước này', 1],
  ['aria-label', '  <button aria-label="Thêm agent">+</button>', 1],
  ['template literal', '  const t = `Có ${n} agents đang chạy`;', 1],
  ['văn xuôi tiếp nối', '        Mỗi lần trợ lý không đủ căn cứ, câu hỏi sẽ hiện ở đây.', 1],
  ['english copy', '  <span>No agents found</span>', 1],
  ['op chain (khoảng trắng)', '        <p>Các op chain đã lưu</p>', 1],
  ['brand AgentOS', '  <div>AgentOS</div>', 0],
  ['brand AgentOps (v2)', '  <div>AgentOps</div>', 0],
  ['A2A Agent Card', '  <p>Agent Card theo chuẩn A2A</p>', 0],
  ['định danh', '  const agentId = spec.agent_id;', 0],
  ['api path', '  await api.get("/agents/" + id);', 0],
  ['comment //', '  // TODO: đổi nhãn trợ lý sang nhân viên số', 0],
  ['comment JSX', '  {/* dấu hiệu "trợ lý", giữ mascot */}', 0],
  ['type decl', '  type Props = { agents: string[] };', 0],
  ['import', '  import { AgentCard } from "./a2a";', 0],
  ['marker bỏ qua', '  const label = "Danh sách agent"; // lint-copy-jargon-ignore: nhãn tạm', 0],
  ['copy đã đúng', '  <p>Danh sách nhân viên số của bộ phận</p>', 0],
];

function selftest(cfg) {
  let failed = 0;
  for (const [label, line, expected] of SELFTEST_CASES) {
    const got = scanLine(cfg, line).length;
    const ok = got === expected;
    if (!ok) {
      failed++;
      console.error(`  FAIL  ${label}: mong đợi ${expected} vi phạm, nhận ${got}`);
      console.error(`        ${line.trim()}`);
    }
  }
  const total = SELFTEST_CASES.length;
  if (failed) {
    console.error(`[copy-jargon] SELFTEST FAIL — ${failed}/${total} ca trượt.`);
    return 1;
  }
  console.log(`[copy-jargon] SELFTEST OK — ${total}/${total} ca đạt ` +
    `(${cfg.banned.length} từ cấm: ${cfg.banned.map((b) => b.term).join(', ')}; ${cfg.keep.length} token chừa).`);
  return 0;
}

// ── main ────────────────────────────────────────────────────────────────────
const argv = process.argv.slice(2);
const cfg = loadMap();

if (argv.includes('--selftest')) {
  process.exit(selftest(cfg));
}

const targets = argv.filter((a) => !a.startsWith('--'));
const files = await collectFiles(targets.length ? targets : cfg.scanRoots);
const violations = files.flatMap((f) => scanFile(cfg, f));

console.log(`[copy-jargon] quét ${files.length} file (${(targets.length ? targets : cfg.scanRoots).join(', ')})`);
if (!violations.length) {
  console.log('[copy-jargon] OK — 0 chuỗi hiển thị chứa jargon.');
  process.exit(0);
}
for (const v of violations) {
  console.log(`  ${v.file}:${v.line}  [${v.term}] → ${v.replacement}`);
  console.log(`      ${v.text}`);
}
const terms = [...new Set(violations.map((v) => v.term))];
const filesHit = new Set(violations.map((v) => v.file)).size;
console.error(`[copy-jargon] FAIL — ${violations.length} vi phạm · ${terms.length} từ cấm (${terms.join(', ')}) · ` +
  `${filesHit} file. Từ vựng đúng: ${GLOSSARY} §2–§3.`);
process.exit(1);
