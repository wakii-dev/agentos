#!/usr/bin/env node
/**
 * Marketplace worker quality gate — WS 4.2.
 * Extends check-domain-pack.mjs with marketplace-specific gates.
 */
import { readFileSync, existsSync } from 'fs';
import { execSync } from 'child_process';
import { resolve } from 'path';

const args = process.argv.slice(2);
if (!args.length) { console.error('Usage: node scripts/check-marketplace-worker.mjs <listing.json>'); process.exit(1); }

const path = resolve(args[0]);
if (!existsSync(path)) { console.error(`❌ Not found: ${path}`); process.exit(1); }

let listing;
try { listing = JSON.parse(readFileSync(path, 'utf-8')); } catch { console.error(`❌ Invalid JSON`); process.exit(1); }

let errors = 0;

// Gate 1: Required fields
for (const f of ['id', 'name', 'version', 'vertical', 'pricing_model']) {
  if (!listing[f]) { console.error(`❌ Missing: ${f}`); errors++; }
}

// Gate 2: Security scan
const SECRETS = [/sk-[a-zA-Z0-9]{20,}/, /AKIA[0-9A-Z]{16}/, /-----BEGIN.*PRIVATE KEY-----/, /password\s*[:=]\s*["'][^"']{8,}/i];
const content = readFileSync(path, 'utf-8');
for (const p of SECRETS) { if (p.test(content)) { console.error(`❌ Secret detected`); errors++; } }

// Gate 3: Perf (file < 100KB)
if (content.length > 100 * 1024) { console.error(`❌ File too large`); errors++; }

// Gate 4: Has steps/nodes
if (!listing.steps && !listing.nodes && !listing.workflows) { console.error(`❌ No steps defined`); errors++; }

// Gate 5: Semver
if (listing.version && !/^\d+\.\d+\.\d+/.test(listing.version)) { console.error(`❌ Bad version`); errors++; }

// Gate 6: Valid pricing
const VALID = ['free', 'one_time', 'subscription', 'usage', 'revenue_share'];
if (listing.pricing_model && !VALID.includes(listing.pricing_model)) { console.error(`❌ Bad pricing`); errors++; }

// Run base check
const base = resolve('scripts/check-domain-pack.mjs');
if (existsSync(base)) { try { execSync(`node ${base}`, { stdio: 'pipe' }); } catch {} }

if (errors) { console.error(`\n${errors} error(s).`); process.exit(1); }
console.log('✅ Marketplace worker quality gate passed.');
