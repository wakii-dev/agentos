#!/usr/bin/env node
/**
 * check-proto-drift.mjs — Prototype drift detector (W2.2, Stream D).
 *
 * Computes SHA-256 of every `docs/prototypes/*.html` and compares
 * against `docs/prototypes/.baseline.json`. Used by the CI gate
 * `proto-drift-check` and the local pre-commit hook.
 *
 * Usage:
 *   node scripts/check-proto-drift.mjs            # check (exit 1 on drift)
 *   node scripts/check-proto-drift.mjs --baseline # re-baseline (writes file)
 *   ALLOW_DRIFT=1 node scripts/check-proto-drift.mjs  # skip exit 1 (warn-only)
 *
 * Exit codes:
 *   0 — clean (or baseline created on first run / ALLOW_DRIFT=1)
 *   1 — drift detected and no override flag set
 *
 * No external deps; uses only Node built-ins (fs, crypto, path).
 *
 * Re-baseline workflow:
 *   1. Make the prototype change with an ADR in docs/roadmap/decisions/
 *   2. Run `node scripts/check-proto-drift.mjs --baseline` to refresh the file
 *   3. Commit both the prototype change and the updated `.baseline.json`
 */
import { readFileSync, writeFileSync, readdirSync, existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '..');
const PROTO_DIR = resolve(ROOT, 'docs/prototypes');
const BASELINE_FILE = resolve(PROTO_DIR, '.baseline.json');

const args = new Set(process.argv.slice(2));
const REBASELINE = args.has('--baseline');
const ALLOW_DRIFT = process.env.ALLOW_DRIFT === '1';

function sha256(buf) {
  return createHash('sha256').update(buf).digest('hex');
}

function listPrototypes() {
  return readdirSync(PROTO_DIR)
    .filter((f) => f.endsWith('.html'))
    .sort();
}

function computeCurrent() {
  const entries = {};
  for (const name of listPrototypes()) {
    const full = join(PROTO_DIR, name);
    entries[name] = sha256(readFileSync(full));
  }
  return entries;
}

function writeBaseline(entries) {
  const today = new Date().toISOString().slice(0, 10);
  const payload = {
    version: 1,
    generated: today,
    entries,
  };
  writeFileSync(BASELINE_FILE, JSON.stringify(payload, null, 2) + '\n', 'utf8');
}

function loadBaseline() {
  const raw = readFileSync(BASELINE_FILE, 'utf8');
  return JSON.parse(raw);
}

const current = computeCurrent();

if (REBASELINE) {
  writeBaseline(current);
  console.log(`[proto-drift] Re-baselined ${Object.keys(current).length} prototypes → ${BASELINE_FILE}`);
  process.exit(0);
}

if (!existsSync(BASELINE_FILE)) {
  writeBaseline(current);
  console.warn('[proto-drift] No baseline found — created initial baseline at');
  console.warn(`  ${BASELINE_FILE}`);
  console.warn('  Commit this file. Future runs will diff against it.');
  process.exit(0);
}

const baseline = loadBaseline();
const baselineEntries = baseline.entries || {};

const drifted = [];
const missing = [];
const added = [];

for (const [name, hash] of Object.entries(current)) {
  if (!(name in baselineEntries)) {
    added.push(name);
    continue;
  }
  if (baselineEntries[name] !== hash) {
    drifted.push({ name, expected: baselineEntries[name], actual: hash });
  }
}
for (const name of Object.keys(baselineEntries)) {
  if (!(name in current)) missing.push(name);
}

const totalIssues = drifted.length + missing.length + added.length;

if (totalIssues === 0) {
  console.log(`[proto-drift] OK — ${Object.keys(current).length} prototypes match baseline (v${baseline.version}, ${baseline.generated})`);
  process.exit(0);
}

console.log('[proto-drift] DRIFT DETECTED');
console.log('');
if (drifted.length) {
  console.log(`Modified (${drifted.length}):`);
  console.log('  file                              expected         actual');
  for (const d of drifted) {
    console.log(`  ${d.name.padEnd(34)}${d.expected.slice(0, 12)}…  ${d.actual.slice(0, 12)}…`);
  }
  console.log('');
}
if (added.length) {
  console.log(`New prototypes not in baseline (${added.length}):`);
  for (const a of added) console.log(`  + ${a}`);
  console.log('');
}
if (missing.length) {
  console.log(`Removed prototypes still in baseline (${missing.length}):`);
  for (const m of missing) console.log(`  - ${m}`);
  console.log('');
}
console.log('To accept the drift (after an ADR has been authored in docs/roadmap/decisions/):');
console.log('  node scripts/check-proto-drift.mjs --baseline');
console.log('Or set ALLOW_DRIFT=1 to skip the gate for a single run.');

if (ALLOW_DRIFT) {
  console.log('[proto-drift] ALLOW_DRIFT=1 — exiting 0 despite drift.');
  process.exit(0);
}

process.exit(1);
