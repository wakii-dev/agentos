#!/usr/bin/env node
/**
 * check-be-auth.mjs — BE auth lint (W4.1 mandatory).
 *
 * Scans `services/api/app.py` for FastAPI route decorators
 * (`@app.get|post|put|patch|delete(...)`) and flags decorated functions
 * whose signature lacks `Depends(current_principal)` /
 * `Depends(current_principal_or_token)` / `Depends(require_role(...))`.
 *
 * Allowlist (W4.1): `scripts/.be-checks-allowlist.json`. Each entry must
 * carry {file, rule, endpoint, reason, adr_ref, expires}. An endpoint
 * with an unexpired allowlist entry is reported as INFO and does NOT
 * exit non-zero. Expired allowlist entries always FAIL CI (force
 * re-evaluation per docs/conventions/README.md §Allowlist policy).
 *
 * Flags:
 *   --show-allowlist   Print active allowlist entries with days-until-expiry
 *                      and exit 0 without scanning sources.
 *
 * Exit: 0 if no NEW (non-allowlisted) unauth route and no expired entries;
 *       1 otherwise. (W4.1 hardened from warn-only W2.2.)
 *
 * Env:
 *   AGENTOPS_BE_AUTH_TEST_FAKE_ENDPOINT="METHOD /path"  (test hook;
 *     inserts a synthetic unauth endpoint at scan time so self-tests can
 *     verify mandatory-mode failure without modifying app.py.)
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
const RULE = 'be-auth/missing-depends';

const DECORATOR_RE = /^@app\.(get|post|put|patch|delete)\(\s*["']([^"']+)["']/;
// Recognised auth dependencies:
//   - current_principal              — JWT bearer (user)
//   - current_principal_or_token     — JWT via header OR ?t= (download GETs)
//   - require_role(...)              — role-gated JWT
//   - verify_internal_token          — internal worker callbacks (W1-A)
const AUTH_HINT_RE = /Depends\(\s*(current_principal|current_principal_or_token|require_role|verify_internal_token)\b/;
// Routes whose health/utility nature legitimately bypasses auth.
const PUBLIC_PATHS = new Set([
  '/health',
  '/healthz',
  '/auth/login', // login endpoint is by definition pre-auth
]);

const args = new Set(process.argv.slice(2));
const SHOW_ALLOWLIST = args.has('--show-allowlist');

function loadAllowlist() {
  if (!existsSync(ALLOWLIST_FILE)) {
    return { version: 1, entries: [] };
  }
  try {
    const raw = readFileSync(ALLOWLIST_FILE, 'utf8');
    const data = JSON.parse(raw);
    if (!Array.isArray(data.entries)) throw new Error('entries must be an array');
    return data;
  } catch (err) {
    console.error(`[be-auth] FATAL — failed to parse ${ALLOWLIST_FILE}: ${err.message}`);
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

// Validate shape — only entries that target THIS rule.
// Other rules (e.g. be-pagination/forbidden-param) use a different field set
// (`param` + `lineno` instead of `endpoint`) and have their own validator in
// the corresponding check-*.mjs script. Filtering here keeps each gate's
// invariants narrow + composable in the shared allowlist file.
const requiredKeys = ['file', 'rule', 'endpoint', 'reason', 'adr_ref', 'expires'];
const invalid = [];
for (const [i, entry] of allowlist.entries.entries()) {
  if (entry.rule !== RULE) continue;
  for (const k of requiredKeys) if (!entry[k]) invalid.push({ index: i, missing: k });
}
if (invalid.length) {
  console.error('[be-auth] FATAL — invalid allowlist entries:');
  for (const v of invalid) console.error(`  entry[${v.index}] missing "${v.missing}"`);
  process.exit(1);
}

// Index by endpoint string (only entries matching THIS rule).
const allowIndex = new Map();
for (const e of allowlist.entries) {
  if (e.rule !== RULE) continue;
  allowIndex.set(e.endpoint, e);
}

const expiredEntries = [...allowIndex.values()].filter((e) => daysUntil(e.expires) < 0);

if (SHOW_ALLOWLIST) {
  console.log(`[be-auth] Active allowlist entries for rule "${RULE}" (${allowIndex.size}):`);
  if (allowIndex.size === 0) console.log('  (none)');
  for (const e of allowIndex.values()) {
    const d = daysUntil(e.expires);
    const status = d < 0 ? `EXPIRED ${-d}d ago` : `${d}d left`;
    console.log(`  • ${e.endpoint}  ${status}  expires=${e.expires}  adr=${e.adr_ref}`);
    console.log(`      reason: ${e.reason}`);
  }
  process.exit(0);
}

if (!existsSync(APP_PY)) {
  console.warn(`[be-auth] ${APP_PY} not found — skipping (nothing to lint).`);
  process.exit(0);
}

const src = readFileSync(APP_PY, 'utf8');
const lines = src.split('\n');

const findings = []; // {method, path, lineno, reason}
const allowlistedHits = []; // {method, path, lineno, entry}

function recordEndpoint(method, path, lineno) {
  const key = `${method} ${path}`;
  if (PUBLIC_PATHS.has(path)) return;
  const entry = allowIndex.get(key);
  if (entry) {
    allowlistedHits.push({ method, path, lineno, entry });
  } else {
    findings.push({ method, path, lineno, reason: 'no Depends(current_principal | require_role) in signature' });
  }
}

for (let i = 0; i < lines.length; i++) {
  const m = DECORATOR_RE.exec(lines[i]);
  if (!m) continue;
  const method = m[1].toUpperCase();
  const path = m[2];

  // Find the function signature: scan forward until the first line ending with `):` or `) -> ... :`.
  let sigBuf = '';
  let endIdx = -1;
  for (let j = i + 1; j < Math.min(lines.length, i + 31); j++) {
    const ln = lines[j];
    if (ln.trim().startsWith('@')) continue; // stacked decorators
    sigBuf += ln + '\n';
    if (/\)\s*(->[^:]*)?:\s*$/.test(ln)) {
      endIdx = j;
      break;
    }
  }

  const hasAuth = AUTH_HINT_RE.test(sigBuf);
  if (hasAuth) continue;

  recordEndpoint(method, path, i + 1);
}

// Test hook: inject a synthetic endpoint without touching app.py.
const fakeEndpoint = process.env.AGENTOPS_BE_AUTH_TEST_FAKE_ENDPOINT;
if (fakeEndpoint) {
  const parts = fakeEndpoint.trim().split(/\s+/);
  if (parts.length === 2) {
    const [method, path] = parts;
    console.log(`[be-auth] TEST HOOK — synthetic unauth endpoint injected: ${method} ${path}`);
    recordEndpoint(method.toUpperCase(), path, -1);
  } else {
    console.warn('[be-auth] AGENTOPS_BE_AUTH_TEST_FAKE_ENDPOINT must be "METHOD /path"; ignoring.');
  }
}

console.log('[be-auth] Scanning services/api/app.py for routes without auth dependency…');
console.log(`[be-auth] Lines scanned: ${lines.length}.`);

if (allowlistedHits.length) {
  console.log('');
  console.log(`[be-auth] Known unauth endpoints (allowlisted, ${allowlistedHits.length}):`);
  for (const h of allowlistedHits) {
    const d = daysUntil(h.entry.expires);
    const where = h.lineno > 0 ? `${h.entry.file}:${h.lineno}` : `${h.entry.file}`;
    console.log(`  INFO  ${h.method} ${h.path}  (${where})  expires=${h.entry.expires} (${d}d left)  adr=${h.entry.adr_ref}`);
  }
}

if (expiredEntries.length) {
  console.log('');
  console.log(`[be-auth] ✗ ${expiredEntries.length} allowlist entry/entries EXPIRED — re-evaluate or update ADR:`);
  for (const e of expiredEntries) {
    console.log(`  • ${e.endpoint}  expired ${-daysUntil(e.expires)}d ago (expires=${e.expires}, adr=${e.adr_ref})`);
  }
}

if (findings.length === 0 && expiredEntries.length === 0) {
  console.log('');
  console.log('[be-auth] OK — no NEW routes missing auth, no expired allowlist entries.');
  process.exit(0);
}

if (findings.length) {
  console.log('');
  console.log(`[be-auth] ✗ ${findings.length} NEW route(s) missing auth dependency (not in allowlist):`);
  for (const f of findings) {
    const where = f.lineno > 0 ? `services/api/app.py:${f.lineno}` : '(test hook)';
    console.log(`  ✗ ${f.method} ${f.path}  (${where}) — ${f.reason}`);
  }
  console.log('');
  console.log('  Add `p: Principal = Depends(current_principal)` or `Depends(require_role(...))`');
  console.log('  to the route signature, OR add an entry to scripts/.be-checks-allowlist.json with an ADR.');
  console.log('  See docs/conventions/backend-architecture.md §RBAC and docs/conventions/README.md §Allowlist policy.');
}

process.exit(1);
