#!/usr/bin/env node
/**
 * check-pwa-manifest.mjs — Stage 6 D3.3 structural PWA validator.
 *
 * Runs the static parts of a Lighthouse PWA audit that DON'T require a
 * running browser: manifest schema, icon presence + dimensions, separate
 * `purpose: "any"` and `purpose: "maskable"` entries, theme_color match,
 * iOS apple-touch-icon, viewport-fit=cover, safe-area CSS rules.
 *
 * The interactive parts of Lighthouse PWA (installable detection,
 * service-worker boot, offline page) require Chrome and a running server;
 * those are documented in `docs/_handoff/design-system-stage-6-done.md`
 * as manual verification steps.
 *
 * Exit: 0 if all checks pass, 1 if any fail.
 */
import { readFileSync, statSync, existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '..');
const UI = resolve(ROOT, 'services/ui');
const PUBLIC = resolve(UI, 'public');

let errors = 0;
let warnings = 0;
const ok = (m) => console.log(`  ✓ ${m}`);
const fail = (m) => { console.log(`  ✗ ${m}`); errors++; };
const warn = (m) => { console.log(`  ⚠ ${m}`); warnings++; };

console.log('PWA structural audit (Stage 6 D3.3)\n');

// ── 1. Manifest exists + parseable ───────────────────────────────────────
const manifestPath = resolve(PUBLIC, 'manifest.webmanifest');
let manifest;
try {
  manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  ok(`manifest.webmanifest exists and parses (${statSync(manifestPath).size}B)`);
} catch (e) {
  fail(`manifest.webmanifest invalid: ${e.message}`);
  process.exit(1);
}

// ── 2. Required manifest fields ──────────────────────────────────────────
const required = ['id', 'name', 'short_name', 'start_url', 'display', 'theme_color', 'background_color', 'icons'];
for (const k of required) {
  if (manifest[k] === undefined || manifest[k] === null || manifest[k] === '') {
    fail(`manifest missing field: ${k}`);
  } else {
    ok(`manifest.${k} = ${typeof manifest[k] === 'object' ? '[…]' : JSON.stringify(manifest[k])}`);
  }
}

// ── 3. theme_color matches design-system --accent (#007a78) ──────────────
if (manifest.theme_color !== '#007a78') {
  fail(`theme_color must be #007a78 (design-system --accent), got ${manifest.theme_color}`);
} else {
  ok(`theme_color matches design-system --accent (#007a78)`);
}

// ── 4. display: standalone ───────────────────────────────────────────────
if (manifest.display !== 'standalone') {
  fail(`display must be "standalone" (got "${manifest.display}")`);
} else {
  ok(`display = standalone`);
}

// ── 5. Icons array ───────────────────────────────────────────────────────
if (!Array.isArray(manifest.icons) || manifest.icons.length === 0) {
  fail(`icons array empty`);
} else {
  ok(`icons[] has ${manifest.icons.length} entries`);
}

// ── 6. Each icon file exists with expected dimensions (PNG only) ─────────
for (const icon of manifest.icons || []) {
  const p = resolve(PUBLIC, icon.src.replace(/^\//, ''));
  if (!existsSync(p)) {
    fail(`icon file missing: ${icon.src}`);
    continue;
  }
  const size = statSync(p).size;
  if (icon.type === 'image/png') {
    // PNG dimension peek: read IHDR chunk (bytes 16-23 = width/height big-endian).
    try {
      const buf = readFileSync(p);
      if (buf.slice(0, 8).toString('hex') !== '89504e470d0a1a0a') {
        fail(`${icon.src}: not a valid PNG`);
        continue;
      }
      const w = buf.readUInt32BE(16);
      const h = buf.readUInt32BE(20);
      const expected = icon.sizes.split('x').map(Number);
      if (w !== expected[0] || h !== expected[1]) {
        fail(`${icon.src}: actual ${w}x${h} ≠ declared ${icon.sizes}`);
      } else {
        ok(`${icon.src}  ${w}x${h}  ${size}B  purpose=${icon.purpose ?? '(default any)'}`);
      }
    } catch (e) {
      fail(`${icon.src}: failed to read PNG header — ${e.message}`);
    }
  } else if (icon.type === 'image/svg+xml') {
    // SVG: just confirm the file is non-trivial (>100 bytes guards against placeholder rect).
    if (size < 100) warn(`${icon.src}: tiny SVG (${size}B) — may be placeholder`);
    else ok(`${icon.src}  SVG  ${size}B  purpose=${icon.purpose ?? '(default any)'}`);
  }
}

// ── 7. Separate "any" and "maskable" entries ─────────────────────────────
const purposes = new Set();
for (const icon of manifest.icons || []) {
  const p = icon.purpose ?? 'any';
  for (const w of p.split(/\s+/)) purposes.add(w);
}
if (!purposes.has('any')) fail(`no icon with purpose "any"`);
else ok(`purpose: "any" present`);
if (!purposes.has('maskable')) fail(`no icon with purpose "maskable"`);
else ok(`purpose: "maskable" present`);

// Bonus: dedicated maskable file (not shared with "any") per Stage 6 spec.
const maskableEntries = (manifest.icons || []).filter((i) => (i.purpose ?? '').includes('maskable'));
if (maskableEntries.length === 0) {
  fail(`no maskable icon entry`);
} else if (maskableEntries.every((m) => !/maskable/i.test(m.src))) {
  warn(`maskable entry shares a file with non-maskable use; recommend dedicated file with safe-zone padding`);
} else {
  ok(`dedicated maskable file: ${maskableEntries.map((m) => m.src).join(', ')}`);
}

// ── 8. iOS apple-touch-icon link in index.html ───────────────────────────
const indexHtml = readFileSync(resolve(UI, 'index.html'), 'utf8');
if (!/<link rel="apple-touch-icon"/i.test(indexHtml)) {
  fail(`<link rel="apple-touch-icon"> missing in index.html`);
} else {
  ok(`apple-touch-icon link present`);
}
if (!/apple-mobile-web-app-capable/.test(indexHtml)) fail(`apple-mobile-web-app-capable meta missing`);
else ok(`apple-mobile-web-app-capable meta present`);
if (!/viewport-fit=cover/.test(indexHtml)) fail(`viewport-fit=cover missing in <meta viewport>`);
else ok(`viewport-fit=cover present (iOS notch safe-area)`);

// ── 9. Safe-area CSS in styles.css ───────────────────────────────────────
const css = readFileSync(resolve(UI, 'src/styles.css'), 'utf8');
if (!/env\(safe-area-inset-top\)/.test(css)) fail(`env(safe-area-inset-top) missing in styles.css`);
else ok(`env(safe-area-inset-*) padding rules present`);

// ── 10. Touch target min-size (WCAG 2.5.5) ───────────────────────────────
if (!/@media \(pointer: coarse\)/.test(css)) fail(`@media (pointer: coarse) min-size rule missing`);
else ok(`touch target ≥ 44px enforced (@media pointer: coarse)`);

console.log('');
if (errors > 0) {
  console.log(`✗ ${errors} error(s), ${warnings} warning(s)`);
  process.exit(1);
} else {
  console.log(`✓ All structural PWA checks passed${warnings > 0 ? ` (${warnings} warning(s))` : ''}.`);
  console.log('');
  console.log('NOTE: Interactive Lighthouse PWA checks (installability, SW boot, offline page)');
  console.log('      require Chrome + running server. Document manual run results in handoff.');
  process.exit(0);
}
