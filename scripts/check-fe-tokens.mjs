#!/usr/bin/env node
/**
 * check-fe-tokens.mjs — Governance script to detect FE architecture violations.
 *
 * Allowlist support (W4.1): reads scripts/.fe-checks-allowlist.json. Each
 * entry must be {file, rule, reason, adr_ref, expires}. A violation matching
 * an unexpired allowlist entry is reported as INFO and does NOT exit non-zero.
 * If an allowlist entry's `expires` date has passed, the script exits 1 to
 * force re-evaluation.
 *
 * Flags:
 *   --show-allowlist   Print active allowlist entries with days-until-expiry
 *                      and exit 0 without scanning sources.
 *
 * Exit: 0 if clean (no non-allowlisted violations and no expired entries),
 *       1 if any non-allowlisted violation OR any expired allowlist entry.
 */
import { readFileSync, existsSync } from 'node:fs';
import { readdir } from 'node:fs/promises';
import { relative, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '..');
const UI_SRC = resolve(ROOT, 'services/ui/src');
const ALLOWLIST_FILE = resolve(ROOT, 'scripts/.fe-checks-allowlist.json');
const ALLOWED_FETCH_FILES = ['lib/api.js', 'lib/sse.ts', 'hooks/useSSE.ts', 'lib/offline-inbox.ts'];
const RESTRICTED_DIRS = ['pages-next/', 'components/', 'hooks/'];

const PALETTE_RE = /\b(bg|text|border|ring|from|to|via|outline|divide|placeholder|caret|fill|stroke|shadow|decoration)-(red|green|blue|amber|yellow|orange|zinc|gray|slate|emerald|rose|sky|indigo|purple|pink|cyan|teal|violet|fuchsia|lime|stone|neutral)-\d+\b/;
const LOCATION_RE = /window\.location\.href\s*=\s*['"`]\/(?!api\/auth\/sso)/;
const RAW_FETCH_RE = /fetch\(\s*['"`]\/api\//;
const AS_ANY_RE = /\bas\s+any\b/;
const HEX_LITERAL_RE = /#[0-9a-fA-F]{3,8}\b/;
const INLINE_STYLE_COLOR_RE = /style=\{\{[^}]*(color|background|borderColor|border)\s*:\s*['"`][^v][^}]*/;
const VIET_DIACRITICS_RE = /[àáảãạăắằẳẵặâấầẩẫậèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵđÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴĐ]/;

// Phase B: New detection patterns (ui-design-language.md §13/§14.4)
const EMOJI_RE = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}\u{1F000}-\u{1F0FF}\u{1F100}-\u{1F1FF}\u{1F200}-\u{1F2FF}]/gu;
const NATIVE_SELECT_RE = /<select[\s>]/;
const INLINE_TRANSITION_RE = /transition[^:]*:\s*[^;]*\d+ms/;
const INLINE_TRANSITION_DUR_RE = /transitionDuration\s*:\s*['"`]\d+ms['"`]/;
const HARDCODED_ENGLISH_RE = /[A-Z][a-z]{2,}\s+[a-z]{3,}/;

// Map detector → canonical rule name used in the allowlist.
const RULE_NAME = {
  palette: 'raw-tailwind-palette',
  location: 'window-location-href-intra-app',
  fetch: 'raw-fetch-in-component',
  asAny: 'as-any-in-restricted',
  hexLiteral: 'hex-color-literal',
  inlineStyleColor: 'inline-style-raw-color',
  vietDiacritics: 'vietnamese-diacritic-in-jsx',
  emoji: 'emoji-in-jsx',
  nativeSelect: 'native-select-element',
  inlineTransition: 'inline-transition-non-token',
  hardcodedEnglish: 'hardcoded-english-text',
};

const args = new Set(process.argv.slice(2));
const SHOW_ALLOWLIST = args.has('--show-allowlist');

function loadAllowlist() {
  if (!existsSync(ALLOWLIST_FILE)) {
    return { version: 1, entries: [] };
  }
  try {
    const raw = readFileSync(ALLOWLIST_FILE, 'utf8');
    const data = JSON.parse(raw);
    if (!Array.isArray(data.entries)) {
      throw new Error('entries must be an array');
    }
    return data;
  } catch (err) {
    console.error(`[fe-tokens] FATAL — failed to parse ${ALLOWLIST_FILE}: ${err.message}`);
    process.exit(1);
  }
}

function daysUntil(dateStr) {
  const today = new Date();
  today.setUTCHours(0, 0, 0, 0);
  const target = new Date(dateStr + 'T00:00:00Z');
  return Math.round((target.getTime() - today.getTime()) / (24 * 3600 * 1000));
}

function normaliseFile(p) {
  // Always compare against repo-root-relative path with forward slashes.
  return p.replace(/\\/g, '/');
}

const allowlist = loadAllowlist();

// Validate every entry has the mandatory fields.
const requiredKeys = ['file', 'rule', 'reason', 'adr_ref', 'expires'];
const invalid = [];
for (const [i, entry] of allowlist.entries.entries()) {
  for (const k of requiredKeys) {
    if (!entry[k]) invalid.push({ index: i, missing: k });
  }
}
if (invalid.length) {
  console.error('[fe-tokens] FATAL — invalid allowlist entries:');
  for (const v of invalid) console.error(`  entry[${v.index}] missing "${v.missing}"`);
  process.exit(1);
}

// Detect expired entries up-front; they always fail.
const expiredEntries = allowlist.entries.filter((e) => daysUntil(e.expires) < 0);

if (SHOW_ALLOWLIST) {
  console.log(`[fe-tokens] Active FE allowlist (${allowlist.entries.length} entries):`);
  if (!allowlist.entries.length) {
    console.log('  (none)');
  }
  for (const e of allowlist.entries) {
    const d = daysUntil(e.expires);
    const status = d < 0 ? `EXPIRED ${-d}d ago` : `${d}d left`;
    console.log(`  • ${e.file}  [${e.rule}]  ${status}  expires=${e.expires}  adr=${e.adr_ref}`);
    console.log(`      reason: ${e.reason}`);
  }
  process.exit(0);
}

// Build O(1) lookup keyed by `${file}|${rule}`.
const allowIndex = new Map();
for (const e of allowlist.entries) {
  allowIndex.set(`${normaliseFile(e.file)}|${e.rule}`, e);
}

let violations = 0;
let allowlistedHits = 0;

function check(relPathFromRoot, line, lineNum, rule) {
  const key = `${normaliseFile(relPathFromRoot)}|${rule}`;
  const entry = allowIndex.get(key);
  if (entry && daysUntil(entry.expires) >= 0) {
    console.log(`  INFO  ${relPathFromRoot}:${lineNum}  ${rule} — allowlisted (expires ${entry.expires}, adr=${entry.adr_ref})`);
    allowlistedHits++;
    return;
  }
  console.log(`  ${relPathFromRoot}:${lineNum}  ${rule}`);
  console.log(`    ${line.trim()}`);
  violations++;
}

// Recursive readdir (stable since Node 18.17/20) instead of fs/promises `glob`
// (Node 22-only) — the CI image is node:20, where the `glob` export does not exist.
const files = [];
const SRC_EXT_RE = /\.(ts|tsx|js|jsx)$/;
for (const entry of await readdir(UI_SRC, { recursive: true })) {
  if (SRC_EXT_RE.test(entry)) files.push(resolve(UI_SRC, entry));
}

for (const file of files) {
  const relFromSrc = relative(UI_SRC, file);
  const relFromRoot = relative(ROOT, file);
  const content = readFileSync(file, 'utf8');
  const lines = content.split('\n');

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const num = i + 1;

    // a) Raw palette
    if (PALETTE_RE.test(line)) {
      check(relFromRoot, line, num, RULE_NAME.palette);
    }

    // b) window.location.href intra-app
    if (LOCATION_RE.test(line)) {
      check(relFromRoot, line, num, RULE_NAME.location);
    }

    // c) Raw fetch in non-allowed files
    if (RAW_FETCH_RE.test(line)) {
      const isAllowed = ALLOWED_FETCH_FILES.some((af) => relFromSrc.endsWith(af) || relFromSrc === af);
      if (!isAllowed) {
        check(relFromRoot, line, num, RULE_NAME.fetch);
      }
    }

    // d) `as any` in restricted dirs
    if (AS_ANY_RE.test(line)) {
      const inRestricted = RESTRICTED_DIRS.some((d) => relFromSrc.startsWith(d) || relFromSrc.includes(`/${d}`));
      if (inRestricted) {
        check(relFromRoot, line, num, RULE_NAME.asAny);
      }
    }

    // e) Hex color literal in pages-next/ and components/ (exclude test files, comments, .jsx canvas files)
    if (HEX_LITERAL_RE.test(line)) {
      const inScope = relFromSrc.startsWith('pages-next/') || relFromSrc.startsWith('components/');
      const isTest = /\.(test|spec)\.(ts|tsx)$/.test(relFromSrc);
      const isComment = line.trimStart().startsWith('//') || line.trimStart().startsWith('*');
      const isJsx = relFromSrc.endsWith('.jsx');
      if (inScope && !isTest && !isComment && !isJsx) {
        check(relFromRoot, line, num, RULE_NAME.hexLiteral);
      }
    }

    // f) Inline style with raw color (not var())
    if (INLINE_STYLE_COLOR_RE.test(line)) {
      const inScope = relFromSrc.startsWith('pages-next/') || relFromSrc.startsWith('components/');
      const isTest = /\.(test|spec)\.(ts|tsx)$/.test(relFromSrc);
      if (inScope && !isTest) {
        check(relFromRoot, line, num, RULE_NAME.inlineStyleColor);
      }
    }

    // g) Vietnamese diacritics in JSX string literals (not i18n defaultMessage, not comments, not tests, not .jsx)
    if (VIET_DIACRITICS_RE.test(line)) {
      const inScope = relFromSrc.startsWith('pages-next/') || relFromSrc.startsWith('components/');
      const isTest = /\.(test|spec)\.(ts|tsx)$/.test(relFromSrc);
      const isComment = line.trimStart().startsWith('//') || line.trimStart().startsWith('*');
      const isJson = relFromSrc.endsWith('.json');
      const isJsx = relFromSrc.endsWith('.jsx');
      const isDefaultMessage = /defaultMessage\s*[:=]/.test(line);
      const isIntlFallback = /formatMessage\(/.test(line) && /defaultMessage/.test(line);
      const isIntlCall = /intl\.formatMessage\(/.test(line);
      const isToastCall = /toast\.\w+\(/.test(line);
      const isAriaLabel = /aria-label[=]/.test(line);
      if (inScope && !isTest && !isComment && !isJson && !isJsx && !isDefaultMessage && !isIntlFallback && !isIntlCall && !isToastCall && !isAriaLabel) {
        // Only flag if it's in a string literal (between quotes)
        const stringContent = line.match(/['"`][^'"`]*[àáảãạăắằẳẵặâấầẩẫậèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵđÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴĐ][^'"`]*['"`]/);
        if (stringContent) {
          check(relFromRoot, line, num, RULE_NAME.vietDiacritics);
        }
      }
    }

    // h) Emoji in JSX text/attributes (P0)
    if (EMOJI_RE.test(line)) {
      EMOJI_RE.lastIndex = 0; // reset regex state
      const inScope = relFromSrc.startsWith('pages-next/') || relFromSrc.startsWith('components/');
      const isTest = /\.(test|spec)\.(ts|tsx)$/.test(relFromSrc);
      const isComment = line.trimStart().startsWith('//') || line.trimStart().startsWith('*');
      if (inScope && !isTest && !isComment) {
        check(relFromRoot, line, num, RULE_NAME.emoji);
      }
    }

    // i) Native <select> element (P0) — allowlist: components/ui/select.tsx
    if (NATIVE_SELECT_RE.test(line)) {
      const inScope = relFromSrc.startsWith('pages-next/') || relFromSrc.startsWith('components/');
      const isSelectImpl = relFromSrc === 'components/ui/select.tsx' || relFromSrc.endsWith('/ui/select.tsx');
      const isTest = /\.(test|spec)\.(ts|tsx)$/.test(relFromSrc);
      const isComment = line.trimStart().startsWith('//') || line.trimStart().startsWith('*');
      if (inScope && !isSelectImpl && !isTest && !isComment) {
        check(relFromRoot, line, num, RULE_NAME.nativeSelect);
      }
    }

    // j) Inline transition with non-token ms value (P1)
    if (INLINE_TRANSITION_RE.test(line) || INLINE_TRANSITION_DUR_RE.test(line)) {
      const inScope = relFromSrc.startsWith('pages-next/') || relFromSrc.startsWith('components/');
      const isTest = /\.(test|spec)\.(ts|tsx)$/.test(relFromSrc);
      const isComment = line.trimStart().startsWith('//') || line.trimStart().startsWith('*');
      const usesToken = /var\(--t-/.test(line);
      if (inScope && !isTest && !isComment && !usesToken) {
        check(relFromRoot, line, num, RULE_NAME.inlineTransition);
      }
    }

    // k) Hardcoded English text heuristic (P2) — 2+ Latin words in JSXText
    if (HARDCODED_ENGLISH_RE.test(line)) {
      const inScope = relFromSrc.startsWith('pages-next/') || relFromSrc.startsWith('components/');
      const isTest = /\.(test|spec)\.(ts|tsx)$/.test(relFromSrc);
      const isComment = /^\s*(\/\/|\/\*|\*|{\s*\/\*)/.test(line);
      const isImport = /^import\s/.test(line.trim());
      const isIntlCall = /intl\.formatMessage|formatMessage\(|useIntl|FormattedMessage/.test(line);
      const isTypeDecl = /\b(interface|type|extends|implements)\b/.test(line);
      // Only flag if it looks like JSX text content (not in a prop assignment or import)
      const isJsxText = !/<\w/.test(line.trim()) || />\s*[A-Z]/.test(line);
      if (inScope && !isTest && !isComment && !isImport && !isIntlCall && !isTypeDecl && isJsxText) {
        check(relFromRoot, line, num, RULE_NAME.hardcodedEnglish);
      }
    }
  }
}

if (expiredEntries.length) {
  console.log('');
  console.log(`✗ ${expiredEntries.length} allowlist entry/entries EXPIRED — re-evaluate or update ADR:`);
  for (const e of expiredEntries) {
    console.log(`  • ${e.file}  [${e.rule}]  expired ${-daysUntil(e.expires)}d ago (expires=${e.expires}, adr=${e.adr_ref})`);
  }
}

if (allowlistedHits) {
  console.log('');
  console.log(`(${allowlistedHits} allowlisted finding(s) printed as INFO above — not counted as violations.)`);
}

if (violations > 0 || expiredEntries.length > 0) {
  console.log('');
  if (violations > 0) console.log(`✗ ${violations} violation(s) found.`);
  if (expiredEntries.length > 0) console.log(`✗ ${expiredEntries.length} expired allowlist entry/entries.`);
  process.exit(1);
} else {
  console.log('✓ No token/architecture violations found.');
  process.exit(0);
}
