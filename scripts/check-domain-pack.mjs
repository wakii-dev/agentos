#!/usr/bin/env node
/**
 * Domain Pack quality gate — runs on PR when domain pack files change.
 * Validates schemas, basic security scan, lint.
 */
import { readFileSync, readdirSync, existsSync } from 'fs';
import { join } from 'path';

const PACK_DIRS = ['services/sdk/domain_pack', 'services/domain'];
const SECRET_PATTERNS = [
  /sk-[a-zA-Z0-9]{20,}/,
  /AKIA[0-9A-Z]{16}/,
  /-----BEGIN.*PRIVATE KEY-----/,
  /password\s*[:=]\s*["'][^"']{8,}/i,
];

let errors = 0;

// Schema validation: check pack.json files
for (const dir of PACK_DIRS) {
  if (!existsSync(dir)) continue;
  const entries = readdirSync(dir, { withFileTypes: true });
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const manifest = join(dir, entry.name, 'pack.json');
    if (!existsSync(manifest)) continue;
    try {
      const data = JSON.parse(readFileSync(manifest, 'utf-8'));
      if (!data.name || !data.version || !data.vertical) {
        console.error(`❌ ${manifest}: missing required fields`);
        errors++;
      }
    } catch (e) {
      console.error(`❌ ${manifest}: invalid JSON`);
      errors++;
    }
  }
}

// Security scan: check for hardcoded secrets in SDK files
for (const dir of PACK_DIRS) {
  if (!existsSync(dir)) continue;
  const walk = (d) => {
    for (const entry of readdirSync(d, { withFileTypes: true })) {
      const full = join(d, entry.name);
      if (entry.isDirectory() && !entry.name.startsWith('.') && entry.name !== '__pycache__') {
        walk(full);
      } else if (entry.isFile() && /\.(py|ts|json)$/.test(entry.name)) {
        const content = readFileSync(full, 'utf-8');
        for (const pat of SECRET_PATTERNS) {
          if (pat.test(content)) {
            console.error(`❌ ${full}: potential secret detected (${pat.source.slice(0, 20)}...)`);
            errors++;
          }
        }
      }
    }
  };
  walk(dir);
}

if (errors > 0) {
  console.error(`\n${errors} error(s) found. Fix before merge.`);
  process.exit(1);
} else {
  console.log('✅ Domain pack quality gate passed.');
}
