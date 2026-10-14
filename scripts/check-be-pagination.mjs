#!/usr/bin/env node
/**
 * check-be-pagination.mjs — BE pagination lint (W4.1 mandatory).
 *
 * Per `docs/conventions/api-contract.md` §3 (Pagination): query
 * parameter names `page`, `offset`, and `per_page` are reserved /
 * forbidden — new routes must use cursor-based `?cursor=…&limit=…`.
 *
 * This script scans `services/api/app.py` for any `Query(...)` argument
 * named `page`, `offset`, or `per_page` and flags each.
 *
 * Allowlist (W4.1): `scripts/.be-checks-allowlist.json`. Each entry must
 * carry {file, rule="be-pagination/forbidden-param", reason, adr_ref, expires}.
 * Additionally an entry MAY include {param, lineno} to scope the allowance
 * (default: any forbidden param in the listed file matches).
 *
 * Flags:
 *   --show-allowlist   Print active allowlist entries for this rule and
 *                      exit 0 without scanning sources.
 *
 * Exit: 0 if no NEW forbidden param hits and no expired allowlist entries;
 *       1 otherwise. (W4.1 hardened from warn-only W2.2.)
 *
 * No external deps; uses only Node built-ins.
 */
import { readFileSync, existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '..');
const APP_PY = resolve(ROOT, 'services/api/app.py');
const ALLOWLIST_FILE = resolve(ROOT, 'scripts/.be-checks-allowlist.json');
const RULE = 'be-pagination/forbidden-param';

const FORBIDDEN = ['page', 'offset', 'per_page'];

function buildParamRegex(name) {
  return new RegExp(`(?:^|[,(\\s])${name}\\s*(?::[^=,)]+)?\\s*=`);
}

const args = new Set(process.argv.slice(2));
const SHOW_ALLOWLIST = args.has('--show-allowlist');

function loadAllowlist() {
  if (!existsSync(ALLOWLIST_FILE)) return { version: 1, entries: [] };
  try {
    const raw = readFileSync(ALLOWLIST_FILE, 'utf8');
    const data = JSON.parse(raw);
    if (!Array.isArray(data.entries)) throw new Error('entries must be an array');
    return data;
  } catch (err) {
    console.error(`[be-pagination] FATAL — failed to parse ${ALLOWLIST_FILE}: ${err.message}`);
    process.exit(1);
  }
}

function daysUntil(dateStr) {
  const today = new Date();
  today.setUTCHours(0, 0, 0, 0);
  const target = new Date(dateStr + 'T00:00:00Z');
  return Math.round((target.getTime() - today.getTime()) / (24 * 3600 * 1000));
}

const allowlist = loadAllowlist();

const requiredKeys = ['file', 'rule', 'reason', 'adr_ref', 'expires'];
const invalid = [];
for (const [i, entry] of allowlist.entries.entries()) {
  for (const k of requiredKeys) if (!entry[k]) invalid.push({ index: i, missing: k });
}
if (invalid.length) {
  console.error('[be-pagination] FATAL — invalid allowlist entries:');
  for (const v of invalid) console.error(`  entry[${v.index}] missing "${v.missing}"`);
  process.exit(1);
}

const ruleEntries = allowlist.entries.filter((e) => e.rule === RULE);
const expiredEntries = ruleEntries.filter((e) => daysUntil(e.expires) < 0);

if (SHOW_ALLOWLIST) {
  console.log(`[be-pagination] Active allowlist entries for rule "${RULE}" (${ruleEntries.length}):`);
  if (ruleEntries.length === 0) console.log('  (none)');
  for (const e of ruleEntries) {
    const d = daysUntil(e.expires);
    const status = d < 0 ? `EXPIRED ${-d}d ago` : `${d}d left`;
    console.log(`  • ${e.file}${e.param ? ` param=${e.param}` : ''}${e.lineno ? `:${e.lineno}` : ''}  ${status}  expires=${e.expires}  adr=${e.adr_ref}`);
    console.log(`      reason: ${e.reason}`);
  }
  process.exit(0);
}

if (!existsSync(APP_PY)) {
  console.warn(`[be-pagination] ${APP_PY} not found — skipping (nothing to lint).`);
  process.exit(0);
}

const src = readFileSync(APP_PY, 'utf8');
const lines = src.split('\n');

const findings = [];
const allowlistedHits = [];

function matchAllowlist(file, param, lineno) {
  for (const e of ruleEntries) {
    if (e.file !== file) continue;
    if (e.param && e.param !== param) continue;
    if (e.lineno && e.lineno !== lineno) continue;
    if (daysUntil(e.expires) < 0) continue;
    return e;
  }
  return null;
}

const fileRel = 'services/api/app.py';

for (let i = 0; i < lines.length; i++) {
  const ln = lines[i];
  for (const name of FORBIDDEN) {
    const re = buildParamRegex(name);
    if (re.test(ln) && /Query\(|: *int|: *str|: *Optional/.test(ln)) {
      const idRe = new RegExp(`\\b${name}\\b`);
      if (!idRe.test(ln)) continue;
      const entry = matchAllowlist(fileRel, name, i + 1);
      if (entry) {
        allowlistedHits.push({ name, lineno: i + 1, text: ln.trim(), entry });
      } else {
        findings.push({ name, lineno: i + 1, text: ln.trim() });
      }
    }
  }
}

console.log('[be-pagination] Scanning services/api/app.py for forbidden pagination params…');
console.log('[be-pagination] Forbidden: ?page= / ?offset= / ?per_page=  (use ?cursor= + ?limit=).');

if (allowlistedHits.length) {
  console.log('');
  console.log(`[be-pagination] Allowlisted hits (${allowlistedHits.length}):`);
  for (const h of allowlistedHits) {
    const d = daysUntil(h.entry.expires);
    console.log(`  INFO  services/api/app.py:${h.lineno}  param "${h.name}"  expires=${h.entry.expires} (${d}d left)  adr=${h.entry.adr_ref}`);
  }
}

if (expiredEntries.length) {
  console.log('');
  console.log(`[be-pagination] ✗ ${expiredEntries.length} allowlist entry/entries EXPIRED:`);
  for (const e of expiredEntries) {
    console.log(`  • ${e.file}${e.param ? ` param=${e.param}` : ''}  expired ${-daysUntil(e.expires)}d ago (expires=${e.expires}, adr=${e.adr_ref})`);
  }
}

if (findings.length === 0 && expiredEntries.length === 0) {
  console.log('[be-pagination] OK — no forbidden pagination params detected and no expired allowlist entries.');
  process.exit(0);
}

if (findings.length) {
  console.log('');
  console.log(`[be-pagination] ✗ ${findings.length} NEW occurrence(s) not in allowlist:`);
  for (const f of findings) {
    console.log(`  ✗ services/api/app.py:${f.lineno}  param "${f.name}"`);
    console.log(`      ${f.text}`);
  }
  console.log('');
  console.log('  See docs/conventions/api-contract.md §3 — use cursor-based pagination.');
  console.log('  Or add an entry to scripts/.be-checks-allowlist.json with rule="be-pagination/forbidden-param" and an ADR.');
}

process.exit(1);
